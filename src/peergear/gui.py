"""Trilingual (EN default / RU / HY) desktop GUI (GTK3 with Tkinter fallback) for peergear.

Features:
- Live `EN | RU | HY` switcher.
- 1-click presets (including **Armath Lab**, Recommended, Student Pi, Host PC, All Tools).
- 3-layer grouped checkboxes (Layer 0 pre-checked with live honest warning when unchecked;
  Layer 1 Local Network — Wi-Fi & Ethernet; Layer 2 Optional Tools + any `pack.json` extras).
- Auto-detects Offline USB Pack vs. Online HTTPS APT Repo.
- `[ Check Again ]` and `"Something didn't work?"` privacy-sanitized report drawer.
"""

import atexit
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from typing import Dict, List, Optional, Tuple

from . import BUNDLE_CLI_BYTES, BUNDLE_PATH, __version__
from .catalog import inspect_installed_apps, load_catalog
from .cli import auto_detect_offline_dir, run_doctor
from .i18n import LANG_BUTTON_LABELS, SUPPORTED_LANGS, load_saved_lang, normalize_lang, save_lang, tr
from .report import build_diagnostic_report, save_diagnostic_report
from .selfinstall import inspect_installed


class PeerGearController(object):
    def __init__(self, root_dir="/", offline_dir="", pack_path=""):
        # type: (str, str, str) -> None
        self.root_dir = root_dir
        self.explicit_offline_dir = offline_dir
        self.pack_path = pack_path
        self._nopasswd_sudo = None  # type: Optional[bool]
        self._temp_cli = None  # type: Optional[str]

    def has_passwordless_sudo(self):
        # type: () -> bool
        if self._nopasswd_sudo is not None:
            return self._nopasswd_sudo
        if self.root_dir != "/" or (hasattr(os, "geteuid") and os.geteuid() == 0):
            self._nopasswd_sudo = True
        elif shutil.which("sudo"):
            try:
                proc = subprocess.run(["sudo", "-n", "true"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=3)
                self._nopasswd_sudo = proc.returncode == 0
            except (OSError, subprocess.SubprocessError):
                self._nopasswd_sudo = False
        else:
            self._nopasswd_sudo = False
        return self._nopasswd_sudo

    def cli_executable(self):
        # type: () -> List[str]
        if BUNDLE_PATH and os.path.isfile(str(BUNDLE_PATH)):
            return [sys.executable, "-B", str(BUNDLE_PATH)]
        if BUNDLE_CLI_BYTES:
            if not self._temp_cli or not os.path.isfile(self._temp_cli):
                fd, tmp = tempfile.mkstemp(prefix="peergear-cli-", suffix=".sh")
                with os.fdopen(fd, "wb") as fh:
                    fh.write(BUNDLE_CLI_BYTES)
                os.chmod(tmp, 0o700)
                self._temp_cli = tmp
                atexit.register(self._cleanup_temp_cli)
            return [sys.executable, "-B", self._temp_cli]
        for cand in (
            os.path.join(self.root_dir, "usr", "local", "bin", "peergear"),
            os.path.join(self.root_dir, "usr", "bin", "peergear"),
        ):
            if os.path.isfile(cand):
                return [sys.executable, "-B", cand]
        here = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
        src_launcher = os.path.join(here, "peergear")
        if os.path.isfile(src_launcher):
            return [sys.executable, "-B", src_launcher]
        return [sys.executable, "-B", os.path.realpath(sys.argv[0])]

    def _cleanup_temp_cli(self):
        if self._temp_cli and os.path.isfile(self._temp_cli):
            try:
                os.unlink(self._temp_cli)
            except OSError:
                pass
            self._temp_cli = None

    def wrap_privileged(self, cmd):
        # type: (List[str]) -> List[str]
        if self.root_dir != "/" or (hasattr(os, "geteuid") and os.geteuid() == 0):
            return cmd
        if self.has_passwordless_sudo():
            return ["sudo", "-n"] + cmd
        if shutil.which("pkexec"):
            return ["pkexec"] + cmd
        if shutil.which("sudo"):
            return ["sudo", "-n"] + cmd
        return cmd

    def get_state(self):
        # type: () -> Dict[str, object]
        eff_off = auto_detect_offline_dir(explicit=self.explicit_offline_dir, online=False)
        search = [d for d in (eff_off, os.path.dirname(os.path.abspath(str(BUNDLE_PATH))) if BUNDLE_PATH else "", os.getcwd()) if d]
        catalog = load_catalog(pack_path=self.pack_path, search_dirs=search)
        installed = inspect_installed_apps(catalog, root_dir=self.root_dir)
        inst_self = inspect_installed("peergear", root_dir=self.root_dir)
        return {
            "catalog": catalog,
            "installed": installed,
            "offline_dir": eff_off,
            "repo_url": str(catalog.get("repo_url", "")),
            "layout": str(inst_self.get("layout", "none")),
            "installed_version": str(inst_self.get("version", "")),
            "bundled_version": __version__,
            "has_bundle": bool(BUNDLE_PATH or BUNDLE_CLI_BYTES),
        }

    def get_recovery_bundle(self, user_note=""):
        # type: (str) -> Tuple[Dict[str, object], str, str]
        doc = run_doctor(root_dir=self.root_dir, offline_dir=self.explicit_offline_dir, pack_path=self.pack_path)
        md, url = build_diagnostic_report(doc, user_note=user_note, root_dir=self.root_dir)
        return doc, md, url

    def run_cli(self, sub_args, privileged=False, timeout=300):
        # type: (List[str], bool, int) -> Tuple[bool, str, str]
        cmd = self.cli_executable() + ["--no-color"] + sub_args
        if self.root_dir != "/":
            cmd.extend(["--root", self.root_dir])
        full = self.wrap_privileged(cmd) if privileged else cmd
        used_pkexec = bool(full and full[0] == "pkexec")
        env = os.environ.copy()
        env["NO_COLOR"] = "1"
        try:
            proc = subprocess.run(full, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True, timeout=timeout, env=env)
        except subprocess.TimeoutExpired:
            return False, "timeout", "Command timed out."
        except OSError as exc:
            return False, "oserror", str(exc)
        out = (proc.stdout or "").strip()
        if used_pkexec and proc.returncode in (126, 127):
            return False, "cancelled", out
        return proc.returncode == 0, ("ok" if proc.returncode == 0 else "error"), out


def _layer0_warning_text(lang, selected_ids, installed_map):
    # type: (str, List[str], Dict[str, Dict[str, object]]) -> str
    missing = [
        aid
        for aid in ("https-time-sync", "apt-repo-guard")
        if aid not in selected_ids and not installed_map.get(aid, {}).get("installed")
    ]
    if not missing:
        return ""
    return tr(lang, "warn_layer0_unchecked", tools=", ".join(missing))


def _run_gtk(controller, initial_lang):
    # type: (PeerGearController, str) -> int
    import gi

    gi.require_version("Gtk", "3.0")
    from gi.repository import Gdk, GLib, Gtk

    class AppWindow(Gtk.Window):
        def __init__(self):
            Gtk.Window.__init__(self, title=tr(initial_lang, "app_title"))
            self.set_default_size(700, 680)
            self.set_border_width(14)
            self.set_position(Gtk.WindowPosition.CENTER)
            self.lang = normalize_lang(initial_lang)
            self.busy = False
            self.state = controller.get_state()
            self.lang_buttons = {}  # type: Dict[str, Gtk.ToggleButton]
            self.app_checks = {}  # type: Dict[str, Gtk.CheckButton]
            self.layer_frames = {}  # type: Dict[int, Gtk.Frame]
            self.preset_buttons = {}  # type: Dict[str, Gtk.Button]

            root_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            self.add(root_box)

            hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            tbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            self.lbl_title = Gtk.Label(xalign=0)
            self.lbl_sub = Gtk.Label(xalign=0)
            self.lbl_sub.set_line_wrap(True)
            tbox.pack_start(self.lbl_title, False, False, 0)
            tbox.pack_start(self.lbl_sub, False, False, 0)
            hdr.pack_start(tbox, True, True, 0)

            lbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
            lbox.get_style_context().add_class("linked")
            for code in SUPPORTED_LANGS:
                btn = Gtk.ToggleButton(label=code.upper())
                btn.set_tooltip_text(LANG_BUTTON_LABELS[code])
                btn.set_active(code == self.lang)
                btn.connect("toggled", self._on_lang_toggled, code)
                lbox.pack_start(btn, False, False, 0)
                self.lang_buttons[code] = btn
            hdr.pack_end(lbox, False, False, 0)
            root_box.pack_start(hdr, False, False, 0)

            self.lbl_source = Gtk.Label(xalign=0)
            self.lbl_source.set_line_wrap(True)
            root_box.pack_start(self.lbl_source, False, False, 0)

            self.preset_frame = Gtk.Frame()
            pbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            pbox.set_border_width(8)
            for pid, key in (
                ("default", "preset_default"),
                ("armath", "preset_armath"),
                ("client-pi", "preset_client_pi"),
                ("host-pc", "preset_host_pc"),
                ("all", "preset_all"),
            ):
                b = Gtk.Button()
                b.connect("clicked", self._on_preset, pid)
                pbox.pack_start(b, True, True, 0)
                self.preset_buttons[pid] = b
            self.preset_frame.add(pbox)
            root_box.pack_start(self.preset_frame, False, False, 0)

            catalog = self.state["catalog"]  # type: ignore
            for layer_num in (0, 1, 2):
                layer_apps = [a for a in catalog["apps"] if int(a["layer"]) == layer_num]
                if not layer_apps:
                    continue
                fr = Gtk.Frame()
                vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                vbox.set_border_width(8)
                for app in layer_apps:
                    aid = str(app["id"])
                    cb = Gtk.CheckButton()
                    cb.set_active(bool(app["default_selected"]))
                    cb.set_tooltip_text(str(app["summary"]))
                    cb.connect("toggled", lambda _b: self._update_selection_ui())
                    vbox.pack_start(cb, False, False, 0)
                    self.app_checks[aid] = cb
                fr.add(vbox)
                root_box.pack_start(fr, False, False, 0)
                self.layer_frames[layer_num] = fr

            self.lbl_warn = Gtk.Label(xalign=0)
            self.lbl_warn.set_line_wrap(True)
            root_box.pack_start(self.lbl_warn, False, False, 0)

            self.btn_primary = Gtk.Button()
            self.btn_primary.set_size_request(-1, 44)
            self.btn_primary.get_style_context().add_class("suggested-action")
            self.btn_primary.connect("clicked", self._on_install_clicked)
            root_box.pack_start(self.btn_primary, False, False, 0)

            fbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            self.lbl_feedback = Gtk.Label(xalign=0)
            self.lbl_feedback.set_line_wrap(True)
            self.btn_check_again = Gtk.Button()
            self.btn_check_again.connect("clicked", lambda _b: self._refresh_state())
            self.btn_help_sheet = Gtk.Button()
            self.btn_help_sheet.connect("clicked", self._on_something_wrong)
            fbar.pack_start(self.lbl_feedback, True, True, 0)
            fbar.pack_end(self.btn_help_sheet, False, False, 0)
            fbar.pack_end(self.btn_check_again, False, False, 0)
            root_box.pack_start(fbar, False, False, 0)

            self.more_expander = Gtk.Expander()
            self.more_expander.set_expanded(False)
            mrow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            mrow.set_margin_top(6)
            self.btn_preview = Gtk.Button()
            self.btn_preview.connect("clicked", self._on_preview_clicked)
            self.btn_add_repo = Gtk.Button()
            self.btn_add_repo.connect("clicked", lambda _b: self._run_bg(lambda: controller.run_cli(["repo", "add"], privileged=True)))
            self.btn_remove = Gtk.Button()
            self.btn_remove.connect("clicked", self._on_remove_clicked)
            self.btn_install_cli = Gtk.Button()
            self.btn_install_cli.connect("clicked", lambda _b: self._run_bg(lambda: controller.run_cli(["install-cli", "--yes"], privileged=True)))
            for b in (self.btn_preview, self.btn_add_repo, self.btn_remove, self.btn_install_cli):
                mrow.pack_start(b, True, True, 0)
            self.more_expander.add(mrow)
            root_box.pack_start(self.more_expander, False, False, 0)

            self.expander = Gtk.Expander()
            self.expander.set_expanded(False)
            sw = Gtk.ScrolledWindow()
            sw.set_min_content_height(120)
            self.log_view = Gtk.TextView()
            self.log_view.set_editable(False)
            self.log_view.set_monospace(True)
            sw.add(self.log_view)
            self.expander.add(sw)
            root_box.pack_start(self.expander, True, True, 0)

            self.connect("destroy", Gtk.main_quit)
            self._apply_language()
            self._refresh_state()

        def _selected_ids(self):
            # type: () -> List[str]
            return [aid for aid, cb in self.app_checks.items() if cb.get_active()]

        def _on_lang_toggled(self, btn, code):
            if not btn.get_active():
                if self.lang == code:
                    btn.set_active(True)
                return
            self.lang = save_lang(code)
            for other, obtn in self.lang_buttons.items():
                if other != code and obtn.get_active():
                    obtn.set_active(False)
            self._apply_language()
            self._refresh_state()

        def _on_preset(self, _btn, pid):
            presets = self.state["catalog"]["presets"]  # type: ignore
            wanted = set(presets.get(pid, {}).get("apps", []))
            for aid, cb in self.app_checks.items():
                cb.set_active(aid in wanted)
            self._update_selection_ui()

        def _apply_language(self):
            L = self.lang
            self.set_title("{} v{}".format(tr(L, "app_title"), __version__))
            self.lbl_title.set_markup("<b><big>{}</big></b>  <small>v{}</small>".format(tr(L, "app_title"), __version__))
            self.lbl_sub.set_text(tr(L, "app_subtitle"))
            self.preset_frame.set_label(" " + tr(L, "presets_heading") + " ")
            for pid, key in (("default", "preset_default"), ("armath", "preset_armath"), ("client-pi", "preset_client_pi"), ("host-pc", "preset_host_pc"), ("all", "preset_all")):
                self.preset_buttons[pid].set_label(tr(L, key))
            for lnum, fr in self.layer_frames.items():
                fr.set_label(" " + tr(L, "layer_" + str(lnum)) + " ")
            self.btn_check_again.set_label(tr(L, "btn_check_again"))
            self.btn_help_sheet.set_label(tr(L, "btn_something_wrong"))
            self.more_expander.set_label(tr(L, "more_options"))
            self.btn_preview.set_label(tr(L, "btn_preview_plan"))
            self.btn_add_repo.set_label(tr(L, "btn_add_repo"))
            self.btn_remove.set_label(tr(L, "btn_remove_selected"))
            self.expander.set_label(tr(L, "details_title"))
            if not self.busy:
                self.lbl_feedback.set_text(tr(L, "ready_hint"))

        def _refresh_state(self):
            L = self.lang
            st = controller.get_state()
            self.state = st
            if st["offline_dir"]:
                self.lbl_source.set_text(tr(L, "source_offline", path=st["offline_dir"]))
            else:
                self.lbl_source.set_text(tr(L, "source_online", url=st["repo_url"]))
            inst = st["installed"]  # type: ignore
            for app in st["catalog"]["apps"]:  # type: ignore
                aid = str(app["id"])
                cb = self.app_checks.get(aid)
                if cb is not None:
                    badge = tr(L, "status_installed") if inst.get(aid, {}).get("installed") else tr(L, "status_not_installed")
                    cb.set_label("{} ({}) — {}  {}".format(app["name"], aid, app["summary"], badge))
            self.btn_install_cli.set_label(tr(L, "btn_install_cli", ver=st["bundled_version"]))
            self.btn_install_cli.set_visible(bool(st["has_bundle"]) and st["layout"] != "deb")
            self._update_selection_ui()

        def _update_selection_ui(self):
            L = self.lang
            sel = self._selected_ids()
            self.btn_primary.set_label(tr(L, "btn_install_selected", count=len(sel)))
            w = _layer0_warning_text(L, sel, self.state["installed"])  # type: ignore
            self.lbl_warn.set_markup("<b>{}</b>".format(w) if w else "")
            self.lbl_warn.set_visible(bool(w))

        def _build_selection_args(self, cmd_name):
            # type: (str) -> List[str]
            sel = self._selected_ids()
            args = [cmd_name, "--apps", ",".join(sel)]
            if self.state.get("offline_dir"):
                args.extend(["--offline-dir", str(self.state["offline_dir"])])
            if controller.pack_path:
                args.extend(["--pack", controller.pack_path])
            return args

        def _on_preview_clicked(self, _btn):
            if not self._selected_ids():
                self.lbl_feedback.set_text(tr(self.lang, "no_selection"))
                return
            self.expander.set_expanded(True)
            self._run_bg(lambda: controller.run_cli(self._build_selection_args("plan"), privileged=False))

        def _on_install_clicked(self, _btn):
            if not self._selected_ids():
                self.lbl_feedback.set_text(tr(self.lang, "no_selection"))
                return
            self.expander.set_expanded(True)
            args = self._build_selection_args("install") + ["--yes"]
            self._run_bg(lambda: controller.run_cli(args, privileged=True))

        def _on_remove_clicked(self, _btn):
            sel = self._selected_ids()
            if not sel:
                self.lbl_feedback.set_text(tr(self.lang, "no_selection"))
                return
            dlg = Gtk.MessageDialog(transient_for=self, flags=0, message_type=Gtk.MessageType.QUESTION, buttons=Gtk.ButtonsType.NONE, text=tr(self.lang, "confirm_remove_title"))
            dlg.format_secondary_text(tr(self.lang, "confirm_remove_msg", tools=", ".join(sel)))
            dlg.add_button(tr(self.lang, "btn_cancel"), Gtk.ResponseType.CANCEL)
            dlg.add_button(tr(self.lang, "btn_yes"), Gtk.ResponseType.OK)
            ok = dlg.run() == Gtk.ResponseType.OK
            dlg.destroy()
            if ok:
                self.expander.set_expanded(True)
                self._run_bg(lambda: controller.run_cli(["remove", "--apps", ",".join(sel), "--yes"], privileged=True))

        def _run_bg(self, fn):
            self.busy = True
            self.lbl_feedback.set_text(tr(self.lang, "working"))

            def worker():
                ok, status, output = fn()
                GLib.idle_add(self._on_done, ok, status, output)

            threading.Thread(target=worker, daemon=True).start()

        def _on_done(self, ok, status, output):
            self.busy = False
            self.log_view.get_buffer().set_text(output or "")
            self.lbl_feedback.set_text(tr(self.lang, "auth_cancelled" if status == "cancelled" else ("done_ok" if ok else "done_err")))
            self._refresh_state()

        def _on_something_wrong(self, _btn):
            L = self.lang
            dlg = Gtk.Dialog(title=tr(L, "help_dlg_title"), transient_for=self, flags=0)
            dlg.set_default_size(620, 440)
            box = dlg.get_content_area()
            box.set_border_width(12)
            box.set_spacing(8)
            intro = Gtk.Label(label=tr(L, "help_dlg_intro"), xalign=0)
            intro.set_line_wrap(True)
            box.pack_start(intro, False, False, 0)
            sw = Gtk.ScrolledWindow()
            sw.set_min_content_height(250)
            tv = Gtk.TextView()
            tv.set_editable(False)
            tv.set_monospace(True)
            sw.add(tv)
            box.pack_start(sw, True, True, 0)
            status_lbl = Gtk.Label(xalign=0)
            status_lbl.set_line_wrap(True)
            box.pack_start(status_lbl, False, False, 0)
            holder = [""]

            def load_now(_b=None):
                _, md, _ = controller.get_recovery_bundle()
                holder[0] = md
                tv.get_buffer().set_text(md)
                self._refresh_state()

            brow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            for lbl, cb_fn in (
                (tr(L, "btn_check_again"), load_now),
                (tr(L, "btn_save_report"), lambda _b: status_lbl.set_text(tr(L, "report_saved", path=save_diagnostic_report(holder[0])))),
                (tr(L, "btn_copy_report"), lambda _b: (Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(holder[0], -1), status_lbl.set_text(tr(L, "report_copied")))),
            ):
                b = Gtk.Button(label=lbl)
                b.connect("clicked", cb_fn)
                brow.pack_start(b, False, False, 0)
            b_cls = Gtk.Button(label=tr(L, "btn_close"))
            b_cls.connect("clicked", lambda _b: dlg.response(Gtk.ResponseType.CLOSE))
            brow.pack_end(b_cls, False, False, 0)
            box.pack_start(brow, False, False, 0)
            load_now()
            dlg.show_all()
            dlg.run()
            dlg.destroy()

    win = AppWindow()
    win.show_all()
    win._refresh_state()
    Gtk.main()
    return 0


def _run_tk(controller, initial_lang):
    # type: (PeerGearController, str) -> int
    import tkinter as tk
    from tkinter import messagebox, scrolledtext, ttk

    root = tk.Tk()
    root.geometry("720x700")
    lang_var = tk.StringVar(value=normalize_lang(initial_lang))
    state_holder = [controller.get_state()]
    more_open = [False]
    app_vars = {}  # type: Dict[str, tk.BooleanVar]
    app_cbs = {}  # type: Dict[str, ttk.Checkbutton]
    layer_frames = {}  # type: Dict[int, ttk.LabelFrame]
    preset_btns = {}  # type: Dict[str, ttk.Button]

    top = ttk.Frame(root, padding=12)
    top.pack(fill="both", expand=True)

    hdr = ttk.Frame(top)
    hdr.pack(fill="x", pady=(0, 4))
    tcol = ttk.Frame(hdr)
    tcol.pack(side="left", fill="x", expand=True)
    lbl_title = ttk.Label(tcol, font=("TkDefaultFont", 13, "bold"))
    lbl_title.pack(anchor="w")
    lbl_sub = ttk.Label(tcol, wraplength=480)
    lbl_sub.pack(anchor="w")
    lcol = ttk.Frame(hdr)
    lcol.pack(side="right")

    lbl_source = ttk.Label(top, wraplength=660)
    lbl_source.pack(anchor="w", pady=(0, 6))

    pframe = ttk.LabelFrame(top, padding=6)
    pframe.pack(fill="x", pady=(0, 6))
    for pid in ("default", "armath", "client-pi", "host-pc", "all"):
        b = ttk.Button(pframe)
        b.pack(side="left", fill="x", expand=True, padx=2)
        preset_btns[pid] = b

    for lnum in (0, 1, 2):
        layer_apps = [a for a in state_holder[0]["catalog"]["apps"] if int(a["layer"]) == lnum]  # type: ignore
        if not layer_apps:
            continue
        lf = ttk.LabelFrame(top, padding=6)
        lf.pack(fill="x", pady=(0, 5))
        layer_frames[lnum] = lf
        for app in layer_apps:
            aid = str(app["id"])
            v = tk.BooleanVar(value=bool(app["default_selected"]))
            cb = ttk.Checkbutton(lf, variable=v)
            cb.pack(anchor="w", pady=1)
            app_vars[aid] = v
            app_cbs[aid] = cb

    lbl_warn = ttk.Label(top, wraplength=660, foreground="#b45309")
    lbl_warn.pack(anchor="w", pady=(0, 4))

    btn_primary = tk.Button(top, font=("TkDefaultFont", 10, "bold"), bg="#1976d2", fg="white", pady=8, cursor="hand2")
    btn_primary.pack(fill="x", pady=(2, 4))

    fbar = ttk.Frame(top)
    fbar.pack(fill="x", pady=(2, 4))
    lbl_feedback = ttk.Label(fbar, wraplength=340)
    lbl_feedback.pack(side="left", fill="x", expand=True)
    btn_help = ttk.Button(fbar)
    btn_help.pack(side="right", padx=(4, 0))
    btn_check = ttk.Button(fbar)
    btn_check.pack(side="right", padx=(4, 0))

    more_wrap = ttk.Frame(top)
    more_wrap.pack(fill="x", pady=(0, 4))
    btn_more = ttk.Button(more_wrap)
    btn_more.pack(anchor="w")
    more_inner = ttk.Frame(more_wrap)
    btn_preview = ttk.Button(more_inner)
    btn_add_repo = ttk.Button(more_inner)
    btn_remove = ttk.Button(more_inner)
    btn_install_cli = ttk.Button(more_inner)
    btn_preview.pack(side="left", fill="x", expand=True, padx=(0, 4))
    btn_add_repo.pack(side="left", fill="x", expand=True, padx=(0, 4))
    btn_remove.pack(side="right", padx=(4, 0))

    log_box = scrolledtext.ScrolledText(top, height=7, state="disabled")
    log_box.pack(fill="both", expand=True, pady=(4, 0))

    def selected_ids():
        return [aid for aid, v in app_vars.items() if v.get()]

    def update_sel_ui():
        L = lang_var.get()
        sel = selected_ids()
        btn_primary.configure(text=tr(L, "btn_install_selected", count=len(sel)))
        lbl_warn.configure(text=_layer0_warning_text(L, sel, state_holder[0]["installed"]))  # type: ignore

    for cb in app_cbs.values():
        cb.configure(command=update_sel_ui)

    def apply_preset(pid):
        wanted = set(state_holder[0]["catalog"]["presets"].get(pid, {}).get("apps", []))  # type: ignore
        for aid, v in app_vars.items():
            v.set(aid in wanted)
        update_sel_ui()

    for pid, b in preset_btns.items():
        b.configure(command=lambda p=pid: apply_preset(p))

    def apply_lang():
        L = lang_var.get()
        root.title("{} v{}".format(tr(L, "app_title"), __version__))
        lbl_title.configure(text="{} v{}".format(tr(L, "app_title"), __version__))
        lbl_sub.configure(text=tr(L, "app_subtitle"))
        pframe.configure(text=tr(L, "presets_heading"))
        for pid, key in (("default", "preset_default"), ("armath", "preset_armath"), ("client-pi", "preset_client_pi"), ("host-pc", "preset_host_pc"), ("all", "preset_all")):
            preset_btns[pid].configure(text=tr(L, key))
        for lnum, lf in layer_frames.items():
            lf.configure(text=tr(L, "layer_" + str(lnum)))
        btn_check.configure(text=tr(L, "btn_check_again"))
        btn_help.configure(text=tr(L, "btn_something_wrong"))
        btn_more.configure(text=tr(L, "more_options_open" if more_open[0] else "more_options_closed"))
        btn_preview.configure(text=tr(L, "btn_preview_plan"))
        btn_add_repo.configure(text=tr(L, "btn_add_repo"))
        btn_remove.configure(text=tr(L, "btn_remove_selected"))
        lbl_feedback.configure(text=tr(L, "ready_hint"))

    def refresh_state():
        L = lang_var.get()
        st = controller.get_state()
        state_holder[0] = st
        lbl_source.configure(text=tr(L, "source_offline", path=st["offline_dir"]) if st["offline_dir"] else tr(L, "source_online", url=st["repo_url"]))
        inst = st["installed"]  # type: ignore
        for app in st["catalog"]["apps"]:  # type: ignore
            aid = str(app["id"])
            if aid in app_cbs:
                badge = tr(L, "status_installed") if inst.get(aid, {}).get("installed") else tr(L, "status_not_installed")
                app_cbs[aid].configure(text="{} ({}) — {}".format(app["name"], aid, badge))
        if bool(st["has_bundle"]) and st["layout"] != "deb":
            btn_install_cli.configure(text=tr(L, "btn_install_cli", ver=st["bundled_version"]))
            btn_install_cli.pack(side="left", fill="x", expand=True, padx=4)
        else:
            btn_install_cli.pack_forget()
        update_sel_ui()

    def set_lang(code):
        lang_var.set(save_lang(code))
        apply_lang()
        refresh_state()

    for code in SUPPORTED_LANGS:
        ttk.Button(lcol, text=code.upper(), width=4, command=lambda c=code: set_lang(c)).pack(side="left", padx=2)

    def run_bg(fn):
        lbl_feedback.configure(text=tr(lang_var.get(), "working"))

        def finish(ok, status, output):
            log_box.configure(state="normal")
            log_box.delete("1.0", "end")
            log_box.insert("1.0", output or "")
            log_box.configure(state="disabled")
            lbl_feedback.configure(text=tr(lang_var.get(), "auth_cancelled" if status == "cancelled" else ("done_ok" if ok else "done_err")))
            refresh_state()

        def worker():
            ok, status, output = fn()
            root.after(0, lambda: finish(ok, status, output))

        threading.Thread(target=worker, daemon=True).start()

    def sel_args(cmd_name):
        args = [cmd_name, "--apps", ",".join(selected_ids())]
        if state_holder[0].get("offline_dir"):
            args.extend(["--offline-dir", str(state_holder[0]["offline_dir"])])
        if controller.pack_path:
            args.extend(["--pack", controller.pack_path])
        return args

    def toggle_more():
        more_open[0] = not more_open[0]
        if more_open[0]:
            more_inner.pack(fill="x", pady=(4, 0))
        else:
            more_inner.pack_forget()
        btn_more.configure(text=tr(lang_var.get(), "more_options_open" if more_open[0] else "more_options_closed"))

    def on_something_wrong():
        L = lang_var.get()
        win = tk.Toplevel(root)
        win.title(tr(L, "help_dlg_title"))
        win.geometry("620x440")
        frm = ttk.Frame(win, padding=10)
        frm.pack(fill="both", expand=True)
        ttk.Label(frm, text=tr(L, "help_dlg_intro"), wraplength=580).pack(anchor="w", pady=(0, 6))
        txt = scrolledtext.ScrolledText(frm, height=15)
        txt.pack(fill="both", expand=True)
        msg_lbl = ttk.Label(frm, wraplength=580)
        msg_lbl.pack(anchor="w", pady=4)
        holder = [""]

        def load_now():
            _, md, _ = controller.get_recovery_bundle()
            holder[0] = md
            txt.configure(state="normal")
            txt.delete("1.0", "end")
            txt.insert("1.0", md)
            txt.configure(state="disabled")
            refresh_state()

        brow = ttk.Frame(frm)
        brow.pack(fill="x", pady=(4, 0))
        ttk.Button(brow, text=tr(L, "btn_check_again"), command=load_now).pack(side="left", padx=(0, 4))
        ttk.Button(brow, text=tr(L, "btn_save_report"), command=lambda: msg_lbl.configure(text=tr(L, "report_saved", path=save_diagnostic_report(holder[0])))).pack(side="left", padx=(0, 4))
        ttk.Button(brow, text=tr(L, "btn_copy_report"), command=lambda: (root.clipboard_clear(), root.clipboard_append(holder[0]), msg_lbl.configure(text=tr(L, "report_copied")))).pack(side="left", padx=(0, 4))
        ttk.Button(brow, text=tr(L, "btn_close"), command=win.destroy).pack(side="right")
        load_now()

    btn_more.configure(command=toggle_more)
    btn_primary.configure(command=lambda: selected_ids() and run_bg(lambda: controller.run_cli(sel_args("install") + ["--yes"], privileged=True)))
    btn_preview.configure(command=lambda: selected_ids() and run_bg(lambda: controller.run_cli(sel_args("plan"), privileged=False)))
    btn_add_repo.configure(command=lambda: run_bg(lambda: controller.run_cli(["repo", "add"], privileged=True)))
    btn_remove.configure(command=lambda: selected_ids() and messagebox.askyesno(tr(lang_var.get(), "confirm_remove_title"), tr(lang_var.get(), "confirm_remove_msg", tools=", ".join(selected_ids()))) and run_bg(lambda: controller.run_cli(["remove", "--apps", ",".join(selected_ids()), "--yes"], privileged=True)))
    btn_install_cli.configure(command=lambda: run_bg(lambda: controller.run_cli(["install-cli", "--yes"], privileged=True)))
    btn_check.configure(command=refresh_state)
    btn_help.configure(command=on_something_wrong)

    apply_lang()
    refresh_state()
    root.mainloop()
    return 0


def launch_gui(lang=None, root_dir="/", offline_dir="", pack_path=""):
    # type: (Optional[str], str, str, str) -> int
    chosen = normalize_lang(lang) if lang else load_saved_lang()
    ctrl = PeerGearController(root_dir=root_dir, offline_dir=offline_dir, pack_path=pack_path)
    if os.name == "posix" and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        sys.stderr.write("ERROR: No graphical display ($DISPLAY) detected. Use `peergear` in the terminal instead.\n")
        return 1
    try:
        return _run_gtk(ctrl, chosen)
    except Exception:
        try:
            return _run_tk(ctrl, chosen)
        except Exception as exc:
            sys.stderr.write("ERROR: Could not open GTK3 or Tkinter GUI: {}\n".format(exc))
            return 1
