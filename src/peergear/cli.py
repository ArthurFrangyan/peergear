"""English `git`-style CLI + interactive Terminal Control Panel for peergear.

Conventions (`RES-036`):
- Flags accepted before or after subcommands; concise `Did you mean:` typo hints (exit 2).
- Read-only & builder commands (`list`, `plan`, `repo status`, `repo build`, `usb-pack`, `doctor`) run with ZERO sudo!
- Root-requiring commands (`install`, `remove`, `repo add`, `repo remove`, `install-cli`, `uninstall`)
  fail fast upfront (`exit 3`) with exact flag-preserving sudo command + interactive TTY re-run offer.
- First-class `--armath` flag & Armath Lab preset + optional drop-in `pack.json` (`--pack`).
"""

import argparse
import difflib
import json
import os
import shlex
import shutil
import subprocess
import sys
from typing import Dict, List, Optional, Tuple

from . import BUNDLE_BAKED, BUNDLE_EMBEDDED_DEBS, BUNDLE_PATH, __version__
from .apt_repo import build_apt_repo, build_usb_pack
from .catalog import (
    DEFAULT_REPO_URL,
    LAYERS,
    find_latest_workspace_debs,
    inspect_installed_apps,
    load_catalog,
    plan_selection,
)
from .craft import craft_custom_bundle, inspect_bundle_file
from .installer import (
    add_apt_repo,
    execute_install_plan,
    inspect_apt_repo,
    remove_apt_repo,
    remove_packages,
)
from .report import build_diagnostic_report, save_diagnostic_report
from .selfinstall import install_self_cli, uninstall_cli_files
from .tui import (
    EXIT_ERROR,
    EXIT_INTERRUPT,
    EXIT_OK,
    EXIT_PERMISSION,
    EXIT_USAGE,
    Console,
    bash_completion_script,
)

SUBCOMMANDS = (
    "list",
    "plan",
    "install",
    "remove",
    "craft",
    "inspect",
    "repo",
    "usb-pack",
    "doctor",
    "gui",
    "install-cli",
    "uninstall",
    "help",
    "completion",
)

COMMAND_SUMMARIES = {
    "list": "Show all 3 layers of tools, installed status, and built-in/custom presets",
    "plan": "Preview exact Layer 0 -> 1 -> 2 install plan & warnings (zero changes)",
    "install": "Install checked tools offline (1-file embedded / USB) or online via HTTPS APT (needs sudo)",
    "remove": "Uninstall selected suite tools cleanly (needs sudo)",
    "craft": "Build a NEW self-contained 1-file `.sh`/`.desktop` installer with baked defaults & `.deb`s",
    "inspect": "Inspect embedded `.deb` packages, baked defaults & provenance diff of a 1-file installer",
    "repo": "Manage local HTTPS APT repo (`status`/`add`/`remove`) or build GitHub Pages repo (`build`)",
    "usb-pack": "Build a folder-based Offline USB Pack with `.deb` files + manifest",
    "doctor": "Inspect installed tools, embedded `.deb`s, APT source & generate sanitized report (`--report`)",
    "gui": "Open the trilingual (EN/RU/HY) desktop installer with checkboxes, presets & reset",
    "install-cli": "Install single-file `peergear` command + menu icon + Bash completion (needs sudo)",
    "uninstall": "Remove installed `/usr/local/bin/peergear` CLI/menu/completion files (needs sudo)",
    "help": "Show usage help (`help <command>`)",
    "completion": "Print shell tab-completion script (`completion bash`)",
}


def auto_detect_offline_dir(explicit="", online=False):
    # type: (str, bool) -> str
    if online:
        return ""
    if explicit:
        return os.path.abspath(explicit)
    search = []  # type: List[str]
    if BUNDLE_PATH:
        search.append(os.path.dirname(os.path.abspath(str(BUNDLE_PATH))))
    search.append(os.getcwd())
    for d in search:
        pdir = os.path.join(d, "packages")
        if os.path.isdir(pdir):
            try:
                if any(fn.endswith(".deb") for fn in os.listdir(pdir)):
                    return d
            except OSError:
                pass
    return ""


def _default_pack_search_dirs(offline_dir=""):
    # type: (str) -> List[str]
    dirs = []  # type: List[str]
    if offline_dir:
        dirs.append(offline_dir)
    if BUNDLE_PATH:
        dirs.append(os.path.dirname(os.path.abspath(str(BUNDLE_PATH))))
    dirs.append(os.getcwd())
    return dirs


def run_doctor(root_dir="/", offline_dir="", pack_path=""):
    # type: (str, str, str) -> Dict[str, object]
    eff_off = auto_detect_offline_dir(explicit=offline_dir, online=False)
    baked_pack = BUNDLE_BAKED.get("pack") if isinstance(BUNDLE_BAKED, dict) else None
    baked_repo = str(BUNDLE_BAKED.get("repo_url", "")) if isinstance(BUNDLE_BAKED, dict) else ""
    catalog = load_catalog(pack_path=pack_path, search_dirs=_default_pack_search_dirs(eff_off), repo_url=baked_repo, baked_pack=baked_pack)
    installed = inspect_installed_apps(catalog, root_dir=root_dir)
    repo = inspect_apt_repo(root_dir=root_dir)

    checks = []  # type: List[Dict[str, str]]
    l0_installed = [aid for aid in ("https-time-sync", "apt-repo-guard") if installed.get(aid, {}).get("installed")]
    if len(l0_installed) == 2:
        checks.append({"name": "layer0_foundation", "status": "OK", "detail": "Both Layer 0 repair tools (`https-time-sync`, `apt-repo-guard`) are installed."})
    else:
        missing_l0 = [aid for aid in ("https-time-sync", "apt-repo-guard") if aid not in l0_installed]
        checks.append({"name": "layer0_foundation", "status": "WARN", "detail": "Layer 0 tool(s) not installed yet: {}".format(", ".join(missing_l0))})

    pg_ok = bool(installed.get("peergrid", {}).get("installed"))
    checks.append(
        {
            "name": "layer1_network",
            "status": "OK" if pg_ok else "WARN",
            "detail": "PeerGrid (Local Network — Wi-Fi & Ethernet) is {}.".format("installed" if pg_ok else "not installed yet"),
        }
    )

    if BUNDLE_EMBEDDED_DEBS:
        checks.append({"name": "embedded_bundle", "status": "OK", "detail": "Self-contained 1-file bundle embeds {} offline `.deb` package(s).".format(len(BUNDLE_EMBEDDED_DEBS))})
    elif eff_off:
        checks.append({"name": "offline_usb_pack", "status": "OK", "detail": "Offline USB packages detected at {}".format(eff_off)})
    elif repo["configured"]:
        checks.append({"name": "apt_repository", "status": "OK", "detail": "HTTPS APT repository configured: {}".format(repo["source_line"])})
    else:
        checks.append({"name": "delivery_source", "status": "WARN", "detail": "Neither embedded `.deb`s, an Offline USB folder, nor the HTTPS APT repo is configured yet."})

    return {
        "ok": all(c["status"] != "FAIL" for c in checks),
        "pack_name": str(catalog.get("pack_name", "")),
        "pack_path": str(catalog.get("pack_path", "")),
        "repo_url": str(catalog.get("repo_url", DEFAULT_REPO_URL)),
        "offline_dir": eff_off,
        "embedded_deb_count": len(BUNDLE_EMBEDDED_DEBS),
        "crafted": bool(BUNDLE_BAKED.get("crafted")) if isinstance(BUNDLE_BAKED, dict) else False,
        "apt_repo": repo,
        "installed": installed,
        "checks": checks,
    }


def _reconstruct_sudo_cmd(raw_argv):
    # type: (List[str]) -> str
    prog = os.path.basename(sys.argv[0]) if sys.argv else "peergear"
    return "sudo " + " ".join(shlex.quote(p) for p in ([prog] + list(raw_argv)))


def _ensure_root_or_exit(raw_argv, console, root_dir="/", dry_run=False, assume_yes=False, json_mode=False):
    # type: (List[str], Console, str, bool, bool, bool) -> Optional[int]
    if dry_run or root_dir != "/" or (hasattr(os, "geteuid") and os.geteuid() == 0) or os.name != "posix":
        return None
    fix_cmd = _reconstruct_sudo_cmd(raw_argv)
    if json_mode:
        console.out(json.dumps({"ok": False, "error_code": "permission_denied", "error": "Administrator privileges required.", "fix": fix_cmd}, indent=2))
        return EXIT_PERMISSION
    console.error_card(
        "Administrator privileges required.",
        "Installing/removing packages or configuring `/etc/apt` needs root access.",
        "{}   (or preview safely with `-n` / `--dry-run`)".format(fix_cmd),
    )
    can_prompt = console.stdout_tty and not assume_yes and not console.quiet and bool(shutil.which("sudo"))
    if can_prompt and console.confirm("Re-run this command with sudo now?", default_yes=True):
        cmd = ["sudo", sys.executable, "-B", os.path.realpath(sys.argv[0])] + list(raw_argv)
        try:
            return subprocess.call(cmd)
        except OSError:
            return EXIT_PERMISSION
    return EXIT_PERMISSION


def _extract_global_flags(argv):
    # type: (List[str]) -> Tuple[Dict[str, object], List[str]]
    g = {
        "color": "auto",
        "quiet": False,
        "verbose": False,
        "yes": False,
        "json": False,
        "dry_run": False,
        "root_dir": "/",
        "version": False,
    }  # type: Dict[str, object]
    rest = []  # type: List[str]
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--no-color":
            g["color"] = "never"
        elif a == "--color" and i + 1 < len(argv):
            g["color"] = argv[i + 1]
            i += 1
        elif a.startswith("--color="):
            g["color"] = a.split("=", 1)[1]
        elif a in ("-q", "--quiet"):
            g["quiet"] = True
        elif a in ("-v", "--verbose"):
            g["verbose"] = True
        elif a in ("-y", "--yes"):
            g["yes"] = True
        elif a == "--json":
            g["json"] = True
        elif a in ("-n", "--dry-run"):
            g["dry_run"] = True
        elif a == "--root" and i + 1 < len(argv):
            g["root_dir"] = argv[i + 1]
            i += 1
        elif a.startswith("--root="):
            g["root_dir"] = a.split("=", 1)[1]
        elif a in ("-V", "--version"):
            g["version"] = True
        else:
            rest.append(a)
        i += 1
    return g, rest


def _print_main_help(console):
    # type: (Console) -> None
    console.out("usage: peergear [GLOBAL FLAGS] <command> [args...]")
    console.out("")
    console.out("PeerGear v{} — Unified Linux Suite Installer, Offline USB Pack & GitHub Pages APT Repo Builder.".format(__version__))
    console.out("")
    console.out("Commands:")
    for c in SUBCOMMANDS:
        console.out("  {:<13} {}".format(c, COMMAND_SUMMARIES.get(c, "")))
    console.out("")
    console.out("Global flags (before or after command): -n/--dry-run, -y/--yes, --json, --no-color, -q, -V, -h")


def _print_cmd_help(console, cmd):
    # type: (Console, str) -> int
    if cmd not in COMMAND_SUMMARIES:
        close = difflib.get_close_matches(cmd, SUBCOMMANDS, n=2, cutoff=0.5)
        hint = "Did you mean: {}?".format(", ".join(close)) if close else "Run `peergear --help` to see all commands."
        console.error_card("Unknown command '{}'.".format(cmd), "No such peergear subcommand.", hint)
        return EXIT_USAGE
    console.out("peergear {} — {}".format(cmd, COMMAND_SUMMARIES[cmd]))
    examples = {
        "list": ["peergear list", "peergear list --pack /media/usb/pack.json --json"],
        "plan": ["peergear plan --armath", "peergear plan --preset client-pi --skip apt-repo-guard"],
        "install": [
            "sudo peergear install --armath --offline-dir /media/usb/peergear-usb",
            "sudo peergear install --preset host-pc --online",
            "peergear install --armath --dry-run",
        ],
        "remove": ["sudo peergear remove --apps sharewifi routermate", "peergear remove --all --dry-run"],
        "craft": [
            "peergear craft --armath --from-workspace .. --out ./Armath-PeerGear.desktop",
            "peergear craft --armath --skip routermate --default-lang hy --from-workspace .. --out ./usb-custom/",
        ],
        "inspect": ["peergear inspect", "peergear inspect ./Armath-PeerGear.desktop --json"],
        "repo": [
            "peergear repo status",
            "sudo peergear repo add",
            "peergear repo build --from-workspace .. --out /tmp/gh-pages-apt --gpg-key YOUR_KEY_ID",
        ],
        "usb-pack": ["peergear usb-pack --from-workspace .. --out /tmp/peergear-usb"],
        "doctor": ["peergear doctor", "peergear doctor --report --save-report"],
        "gui": ["peergear gui", "peergear gui --lang hy"],
        "install-cli": ["sudo peergear install-cli", "peergear install-cli -n"],
        "uninstall": ["sudo peergear uninstall", "peergear uninstall -n"],
        "completion": ["peergear completion bash"],
    }.get(cmd, ["peergear " + cmd])
    console.out("\nExamples:")
    for ex in examples:
        console.out("  " + ex)
    return EXIT_OK


def _parse_csv_or_multi(values):
    # type: (Optional[List[str]]) -> List[str]
    out = []  # type: List[str]
    for item in (values or []):
        for part in str(item).split(","):
            p = part.strip().lower()
            if p and p not in out:
                out.append(p)
    return out


def _interactive_menu(console, g):
    # type: (Console, Dict[str, object]) -> int
    root_dir = str(g["root_dir"])
    while True:
        doc = run_doctor(root_dir=root_dir)
        inst_cnt = sum(1 for v in doc["installed"].values() if v.get("installed"))  # type: ignore
        src_txt = "Offline USB ({})".format(doc["offline_dir"]) if doc["offline_dir"] else ("Online APT ({})".format(doc["repo_url"]))
        console.header(
            "PeerGear v{} — Unified Linux Tool Suite".format(__version__),
            "Installed: {}/{} | Source: {}".format(inst_cnt, len(doc["installed"]), src_txt),  # type: ignore
        )
        console.out("  1) List all tools & presets (Layer 0 / 1 / 2)")
        console.out("  2) Preview Armath Lab install plan (`--armath`)")
        console.out("  3) Preview Recommended Standard install plan")
        console.out("  4) Install Armath Lab preset (dry-run preview first)")
        console.out("  5) Check APT repository & installed health (`doctor`)")
        console.out("  d) Something didn't work? (Diagnostics + sanitized report)")
        console.out("  h/?) Help  (type `h <cmd>` for details)")
        console.out("  0/q) Exit")

        choice = console.prompt("\nChoose an option", default="1").strip()
        low = choice.lower()
        if low in ("0", "q", "quit", "exit"):
            return EXIT_OK
        if low in ("h", "?", "help"):
            _print_main_help(console)
            continue
        if low.startswith("h ") or low.startswith("help "):
            _print_cmd_help(console, choice.split(None, 1)[1].strip())
            continue
        if low == "1":
            _dispatch(["list"], console, g, ["list"])
        elif low == "2":
            _dispatch(["plan", "--armath"], console, g, ["plan", "--armath"])
        elif low == "3":
            _dispatch(["plan", "--preset", "default"], console, g, ["plan", "--preset", "default"])
        elif low == "4":
            _dispatch(["plan", "--armath"], console, g, ["plan", "--armath"])
            if console.confirm("Proceed to install the Armath Lab preset now?", default_yes=False):
                _dispatch(["install", "--armath"], console, g, ["install", "--armath"])
        elif low == "5":
            _dispatch(["doctor"], console, g, ["doctor"])
        elif low == "d":
            _dispatch(["doctor", "--report"], console, g, ["doctor", "--report"])
        else:
            console.warn("Unknown choice '{}'. Enter 1-5, d, h/?, or 0/q.".format(choice))


def _dispatch(rest, console, g, raw_argv):
    # type: (List[str], Console, Dict[str, object], List[str]) -> int
    cmd = rest[0]
    args = rest[1:]
    root_dir = str(g["root_dir"])
    json_mode = bool(g["json"])
    dry_run = bool(g["dry_run"])
    assume_yes = bool(g["yes"])

    if cmd in ("-h", "--help"):
        _print_main_help(console)
        return EXIT_OK
    if cmd == "help":
        return _print_cmd_help(console, args[0]) if args else (_print_main_help(console) or EXIT_OK)
    if cmd not in SUBCOMMANDS:
        close = difflib.get_close_matches(cmd, SUBCOMMANDS, n=2, cutoff=0.5)
        hint = "Did you mean: {}?".format(", ".join(close)) if close else "Run `peergear --help`."
        console.error_card("Unknown command '{}'.".format(cmd), "peergear does not recognize that subcommand.", hint)
        return EXIT_USAGE
    if "-h" in args or "--help" in args:
        return _print_cmd_help(console, cmd)

    if cmd == "completion":
        if not args or args[0] == "bash":
            console.out(bash_completion_script())
            return EXIT_OK
        console.error_card("Unsupported shell '{}'.".format(args[0]), "Only `bash` completion is supported.", "Run: peergear completion bash")
        return EXIT_USAGE

    if cmd == "list":
        p = argparse.ArgumentParser(prog="peergear list", add_help=False)
        p.add_argument("--pack", default="")
        p.add_argument("--offline-dir", default="")
        ns, _ = p.parse_known_args(args)
        eff_off = auto_detect_offline_dir(explicit=ns.offline_dir)
        baked_pack = BUNDLE_BAKED.get("pack") if isinstance(BUNDLE_BAKED, dict) else None
        baked_repo = str(BUNDLE_BAKED.get("repo_url", "")) if isinstance(BUNDLE_BAKED, dict) else ""
        try:
            catalog = load_catalog(pack_path=ns.pack, search_dirs=_default_pack_search_dirs(eff_off), repo_url=baked_repo, baked_pack=baked_pack)
        except ValueError as exc:
            console.error_card("Could not load catalog/pack.", str(exc), "Verify your `pack.json` syntax.")
            return EXIT_USAGE
        installed = inspect_installed_apps(catalog, root_dir=root_dir)
        payload = {
            "ok": True,
            "pack_name": catalog["pack_name"],
            "repo_url": catalog["repo_url"],
            "offline_dir": eff_off,
            "apps": [dict(a, status=installed[str(a["id"])]) for a in catalog["apps"]],  # type: ignore
            "presets": catalog["presets"],
        }
        if json_mode:
            console.out(json.dumps(payload, indent=2, sort_keys=True))
            return EXIT_OK
        subtitle = "Pack: {}".format(catalog["pack_name"]) if catalog["pack_name"] else "3-Layer General Linux Suite (+ built-in --armath preset)"
        console.header("PeerGear Tool Catalog", subtitle)
        for layer_num in (0, 1, 2):
            layer_apps = [a for a in catalog["apps"] if int(a["layer"]) == layer_num]  # type: ignore
            if not layer_apps:
                continue
            console.out("\n" + console.bold(LAYERS[layer_num]))
            rows = []
            for a in layer_apps:
                st = installed[str(a["id"])]
                st_str = "installed ({})".format(st["version"] or st["source"]) if st["installed"] else "not installed"
                dft = "yes" if a["default_selected"] else "opt"
                rows.append([str(a["id"]), dft, st_str, str(a["summary"])])
            console.table(["Tool", "Default", "Status", "Description"], rows)
        console.out("\n" + console.bold("Presets (--preset <id> or --armath):"))
        for pid, prec in catalog["presets"].items():  # type: ignore
            console.out("  {:<14} {}  ({})".format(pid, prec["label"], ", ".join(prec["apps"])))
        return EXIT_OK

    if cmd in ("plan", "install"):
        p = argparse.ArgumentParser(prog="peergear " + cmd, add_help=False)
        p.add_argument("--armath", action="store_true")
        p.add_argument("--preset", default="")
        p.add_argument("--apps", action="append", default=[])
        p.add_argument("--skip", action="append", default=[])
        p.add_argument("--offline-dir", default="")
        p.add_argument("--online", action="store_true")
        p.add_argument("--repo-url", default="")
        p.add_argument("--pack", default="")
        p.add_argument("--bootstrap", action="store_true")
        p.add_argument("--allow-unsigned", action="store_true")
        ns, _ = p.parse_known_args(args)

        eff_off = auto_detect_offline_dir(explicit=ns.offline_dir, online=bool(ns.online))
        baked_pack = BUNDLE_BAKED.get("pack") if isinstance(BUNDLE_BAKED, dict) else None
        eff_repo = ns.repo_url or (str(BUNDLE_BAKED.get("repo_url", "")) if isinstance(BUNDLE_BAKED, dict) else "")
        try:
            catalog = load_catalog(pack_path=ns.pack, search_dirs=_default_pack_search_dirs(eff_off), repo_url=eff_repo, baked_pack=baked_pack)
            plan = plan_selection(
                catalog,
                preset=ns.preset,
                apps=_parse_csv_or_multi(ns.apps),
                skip=_parse_csv_or_multi(ns.skip),
                armath=bool(ns.armath),
                root_dir=root_dir,
                offline_dir=eff_off,
                baked=BUNDLE_BAKED,
                embedded_debs=BUNDLE_EMBEDDED_DEBS,
                force_online=bool(ns.online),
            )
        except ValueError as exc:
            console.error_card("Invalid selection.", str(exc), "Run `peergear list` to inspect valid tools and presets.")
            return EXIT_USAGE

        if cmd == "plan":
            if json_mode:
                console.out(json.dumps(plan, indent=2, sort_keys=True))
                return EXIT_OK
            prov = plan.get("provenance", {})  # type: ignore
            console.header(
                "PeerGear Install Plan — {}".format(prov.get("summary") or plan["preset"]),
                "Mode: {} | Tools: {}".format(plan["mode"], len(plan["steps"])),  # type: ignore
            )
            for w in plan["warnings"]:  # type: ignore
                console.warn(str(w))
            rows = []
            for idx, s in enumerate(plan["steps"], 1):  # type: ignore
                if s.get("embedded_deb"):
                    src = "embedded ({})".format(s.get("embedded_filename") or s["package"])
                elif s.get("offline_deb"):
                    src = os.path.basename(str(s["offline_deb"]))
                else:
                    src = "MISSING" if plan["mode"] in ("offline", "embedded-offline") else "HTTPS APT"
                rows.append([str(idx), "L{}".format(s["layer"]), str(s["id"]), "installed" if s["already_installed"] else "install", src])
            console.table(["#", "Layer", "Tool", "Action", "Source"], rows)
            return EXIT_OK

        # `install` requires root unless --dry-run or fake --root
        perm = _ensure_root_or_exit(raw_argv, console, root_dir=root_dir, dry_run=dry_run, assume_yes=assume_yes, json_mode=json_mode)
        if perm is not None:
            return perm

        eff_bootstrap = bool(ns.bootstrap) or (bool(BUNDLE_BAKED.get("default_bootstrap")) if isinstance(BUNDLE_BAKED, dict) else False)
        if not json_mode:
            prov = plan.get("provenance", {})  # type: ignore
            if prov.get("is_customized"):
                console.info("Selection: {}".format(prov.get("summary")))
            for w in plan["warnings"]:  # type: ignore
                console.warn(str(w))
            if not dry_run and not assume_yes and console.stdout_tty:
                if not console.confirm("Install {} tool(s) ({}) in Layer 0 -> 1 -> 2 order?".format(len(plan["steps"]), ", ".join(plan["selected"])), default_yes=True):  # type: ignore
                    console.info("Cancelled.")
                    return EXIT_OK

        try:
            res = execute_install_plan(
                plan,
                root_dir=root_dir,
                dry_run=dry_run,
                run_bootstrap=eff_bootstrap,
                allow_unsigned=bool(ns.allow_unsigned),
                embedded_debs=BUNDLE_EMBEDDED_DEBS,
            )
        except RuntimeError as exc:
            if json_mode:
                console.out(json.dumps({"ok": False, "error": str(exc)}, indent=2))
            else:
                console.error_card("Installation failed.", str(exc), "Run `peergear doctor --report` for recovery steps.")
            return EXIT_ERROR

        if json_mode:
            console.out(json.dumps(res, indent=2, sort_keys=True))
            return EXIT_OK if res.get("ok") else EXIT_ERROR
        if not res.get("ok"):
            console.error_card(str(res.get("error")), "Could not finish installation.", str(res.get("hint", "Run `peergear doctor --report`.")))
            return EXIT_ERROR
        for act in res.get("actions", []):  # type: ignore
            console.ok(str(act))
        return EXIT_OK

    if cmd == "remove":
        perm = _ensure_root_or_exit(raw_argv, console, root_dir=root_dir, dry_run=dry_run, assume_yes=assume_yes, json_mode=json_mode)
        if perm is not None:
            return perm
        p = argparse.ArgumentParser(prog="peergear remove", add_help=False)
        p.add_argument("--apps", action="append", default=[])
        p.add_argument("--all", action="store_true")
        ns, _ = p.parse_known_args(args)
        catalog = load_catalog(search_dirs=_default_pack_search_dirs())
        pkgs = [str(a["package"]) for a in catalog["apps"]] if ns.all else _parse_csv_or_multi(ns.apps)  # type: ignore
        if not pkgs:
            console.error_card("No tools specified.", "Pass `--apps <name,...>` or `--all`.", "Example: sudo peergear remove --apps sharewifi")
            return EXIT_USAGE
        res = remove_packages(pkgs, dry_run=dry_run)
        if json_mode:
            console.out(json.dumps(res, indent=2, sort_keys=True))
            return EXIT_OK if res.get("ok") else EXIT_ERROR
        if not res.get("ok"):
            console.error_card(str(res.get("error")), "Removal command failed.", "Check `dpkg -l`.")
            return EXIT_ERROR
        for act in res.get("actions", []):  # type: ignore
            console.ok(str(act))
        return EXIT_OK

    if cmd == "craft":
        p = argparse.ArgumentParser(prog="peergear craft", add_help=False)
        p.add_argument("--out", required=True)
        p.add_argument("--armath", action="store_true")
        p.add_argument("--preset", default="")
        p.add_argument("--apps", action="append", default=[])
        p.add_argument("--skip", action="append", default=[])
        p.add_argument("--from-workspace", default="")
        p.add_argument("--deb", action="append", default=[])
        p.add_argument("--offline-dir", default="")
        p.add_argument("--pack", default="")
        p.add_argument("--default-lang", choices=["en", "ru", "hy", ""], default="")
        p.add_argument("--bootstrap", action="store_true")
        p.add_argument("--repo-url", default="")
        p.add_argument("--label", default="")
        p.add_argument("--selected-debs-only", action="store_true")
        p.add_argument("--force", action="store_true")
        try:
            ns = p.parse_args(args)
        except SystemExit:
            console.error_card("Missing `--out` destination.", "Provide `--out <file.desktop|file.sh|dir>`.", "Run `peergear help craft`.")
            return EXIT_USAGE
        try:
            res = craft_custom_bundle(
                out_path=ns.out,
                base_preset=ns.preset or ("armath" if ns.armath else "default"),
                apps=_parse_csv_or_multi(ns.apps) or None,
                skip=_parse_csv_or_multi(ns.skip) or None,
                armath=bool(ns.armath),
                workspace_dir=ns.from_workspace,
                deb_paths=ns.deb,
                offline_dir=ns.offline_dir,
                pack_path=ns.pack,
                default_lang=ns.default_lang,
                default_bootstrap=bool(ns.bootstrap),
                repo_url=ns.repo_url,
                label=ns.label,
                selected_debs_only=bool(ns.selected_debs_only),
                force=bool(ns.force),
            )
        except (ValueError, RuntimeError) as exc:
            if json_mode:
                console.out(json.dumps({"ok": False, "error": str(exc)}, indent=2))
            else:
                console.error_card("Could not craft custom installer.", str(exc), "Verify `--out`, `--from-workspace`, or pass `--force` to replace an existing file.")
            return EXIT_ERROR
        if json_mode:
            console.out(json.dumps(res, indent=2, sort_keys=True))
            return EXIT_OK
        prov = res["provenance"]  # type: ignore
        console.header("Crafted Self-Contained 1-File Installer", str(prov["summary"]))
        for f in res["files"]:  # type: ignore
            console.ok("Created {} ({} bytes) -> {}".format(f["kind"], f["size"], f["path"]))
        console.info("Embedded offline `.deb` packages: {} ({})".format(res["embedded_deb_count"], ", ".join(res["embedded_packages"]) or "none"))  # type: ignore
        return EXIT_OK

    if cmd == "inspect":
        target = args[0] if (args and not args[0].startswith("-")) else None
        try:
            info = inspect_bundle_file(target)
        except (ValueError, RuntimeError) as exc:
            if json_mode:
                console.out(json.dumps({"ok": False, "error": str(exc)}, indent=2))
            else:
                console.error_card("Could not inspect bundle.", str(exc), "Pass a valid PeerGear `.sh` or `.desktop` file.")
            return EXIT_ERROR
        if json_mode:
            console.out(json.dumps(info, indent=2, sort_keys=True))
            return EXIT_OK
        console.header("PeerGear Bundle Inspector", "{} ({}, v{})".format(info["origin"], info["kind"], info["version"]))
        console.out("  Crafted Custom : {}".format("yes" if info["crafted"] else "no (standard release)"))
        prov = info.get("provenance")  # type: ignore
        if prov:
            console.out("  Selection      : {}".format(prov["summary"]))
        baked = info.get("baked") or {}  # type: ignore
        if baked.get("default_lang"):
            console.out("  Default Lang   : {}".format(baked["default_lang"]))
        if baked.get("pack"):
            console.out("  Embedded Pack  : {}".format(baked["pack"].get("pack_name") or "(custom pack.json)"))
        edebs = info.get("embedded_debs", [])  # type: ignore
        console.out("  Embedded .debs : {}".format(len(edebs)))
        if edebs:
            rows = [[str(d["package"]), str(d["version"]), str(d["architecture"]), "{} B".format(d["size"]), str(d["filename"])] for d in edebs]
            console.table(["Package", "Version", "Arch", "Size", "File"], rows)
        return EXIT_OK

    if cmd == "repo":
        sub = args[0] if args else "status"
        sub_args = args[1:] if args else []
        if sub == "status":
            st = inspect_apt_repo(root_dir=root_dir)
            if json_mode:
                console.out(json.dumps({"ok": True, "repo": st}, indent=2, sort_keys=True))
                return EXIT_OK
            console.header("PeerGear HTTPS APT Repository Status")
            console.out("  Configured : {}".format("yes" if st["configured"] else "no"))
            console.out("  Source     : {}".format(st["source_line"] or "(not configured)"))
            console.out("  Keyring    : {}".format(st["keyring_path"] if st["keyring_present"] else "(not installed)"))
            return EXIT_OK

        if sub == "add":
            perm = _ensure_root_or_exit(raw_argv, console, root_dir=root_dir, dry_run=dry_run, assume_yes=assume_yes, json_mode=json_mode)
            if perm is not None:
                return perm
            p = argparse.ArgumentParser(prog="peergear repo add", add_help=False)
            p.add_argument("--repo-url", default=DEFAULT_REPO_URL)
            p.add_argument("--allow-unsigned", action="store_true")
            ns, _ = p.parse_known_args(sub_args)
            try:
                res = add_apt_repo(repo_url=ns.repo_url, root_dir=root_dir, dry_run=dry_run, allow_unsigned=bool(ns.allow_unsigned))
            except RuntimeError as exc:
                if json_mode:
                    console.out(json.dumps({"ok": False, "error": str(exc)}, indent=2))
                else:
                    console.error_card("Could not add HTTPS APT repo.", str(exc), "Verify internet connectivity or check clock with `https-time-sync`.")
                return EXIT_ERROR
            if json_mode:
                console.out(json.dumps(res, indent=2, sort_keys=True))
            else:
                for n in res.get("notes", []):  # type: ignore
                    console.ok(str(n))
            return EXIT_OK

        if sub == "remove":
            perm = _ensure_root_or_exit(raw_argv, console, root_dir=root_dir, dry_run=dry_run, assume_yes=assume_yes, json_mode=json_mode)
            if perm is not None:
                return perm
            res = remove_apt_repo(root_dir=root_dir, dry_run=dry_run)
            if json_mode:
                console.out(json.dumps(res, indent=2, sort_keys=True))
            else:
                for n in res.get("notes", []):  # type: ignore
                    console.ok(str(n))
            return EXIT_OK

        if sub == "build":
            p = argparse.ArgumentParser(prog="peergear repo build", add_help=False)
            p.add_argument("--from-workspace", default="")
            p.add_argument("--deb", action="append", default=[])
            p.add_argument("--out", required=True)
            p.add_argument("--repo-url", default=DEFAULT_REPO_URL)
            p.add_argument("--gpg-key", default="")
            try:
                ns = p.parse_args(sub_args)
            except SystemExit:
                console.error_card("Missing `--out` directory.", "Specify `--out <dir>` plus `--from-workspace <dir>` or `--deb <file>`.", "Run `peergear help repo`.")
                return EXIT_USAGE
            debs = list(ns.deb)
            if ns.from_workspace:
                for found in find_latest_workspace_debs(ns.from_workspace):
                    if found not in debs:
                        debs.append(found)
            try:
                res = build_apt_repo(debs, out_dir=ns.out, repo_url=ns.repo_url, gpg_key=ns.gpg_key)
            except (ValueError, RuntimeError) as exc:
                if json_mode:
                    console.out(json.dumps({"ok": False, "error": str(exc)}, indent=2))
                else:
                    console.error_card("Could not build APT repository.", str(exc), "Verify `.deb` paths and optional `--gpg-key`.")
                return EXIT_ERROR
            if json_mode:
                console.out(json.dumps(res, indent=2, sort_keys=True))
            else:
                console.ok("Built GitHub Pages APT repository ({} packages) at {}".format(len(res["packages"]), res["out_dir"]))  # type: ignore
                console.info("  " + str(res["sign_note"]))
            return EXIT_OK

        return _print_cmd_help(console, "repo")

    if cmd == "usb-pack":
        p = argparse.ArgumentParser(prog="peergear usb-pack", add_help=False)
        p.add_argument("--from-workspace", default="")
        p.add_argument("--deb", action="append", default=[])
        p.add_argument("--out", required=True)
        p.add_argument("--pack", default="")
        p.add_argument("--dist-dir", default="")
        try:
            ns = p.parse_args(args)
        except SystemExit:
            console.error_card("Missing `--out` directory.", "Specify `--out <dir>` plus `--from-workspace <dir>` or `--deb <file>`.", "Run `peergear help usb-pack`.")
            return EXIT_USAGE
        try:
            res = build_usb_pack(
                out_dir=ns.out,
                workspace_dir=ns.from_workspace,
                deb_paths=ns.deb,
                pack_json_path=ns.pack,
                include_peergear_dist=ns.dist_dir,
            )
        except (ValueError, RuntimeError) as exc:
            if json_mode:
                console.out(json.dumps({"ok": False, "error": str(exc)}, indent=2))
            else:
                console.error_card("Could not build Offline USB Pack.", str(exc), "Pass `--from-workspace ..` or `--deb <file.deb>`.")
            return EXIT_ERROR
        if json_mode:
            console.out(json.dumps(res, indent=2, sort_keys=True))
        else:
            console.ok("Built Offline USB Pack ({} packages) at {}".format(res["package_count"], res["out_dir"]))
        return EXIT_OK

    if cmd == "doctor":
        p = argparse.ArgumentParser(prog="peergear doctor", add_help=False)
        p.add_argument("--offline-dir", default="")
        p.add_argument("--pack", default="")
        p.add_argument("--report", action="store_true")
        p.add_argument("--save-report", action="store_true")
        p.add_argument("--note", default="")
        ns, _ = p.parse_known_args(args)
        doc = run_doctor(root_dir=root_dir, offline_dir=ns.offline_dir, pack_path=ns.pack)
        if ns.report or ns.save_report:
            md, issue_url = build_diagnostic_report(doc, user_note=ns.note, root_dir=root_dir)
            saved = save_diagnostic_report(md) if ns.save_report else ""
            if json_mode:
                console.out(json.dumps({"ok": doc["ok"], "report_markdown": md, "saved_path": saved, "issue_url": issue_url}, indent=2))
            else:
                console.out(md)
                if saved:
                    console.ok("Saved sanitized report (0600) to: {}".format(saved))
                console.info("Optional GitHub Issue link (never sent automatically):\n  {}".format(issue_url))
            return EXIT_OK if doc["ok"] else EXIT_ERROR
        if json_mode:
            console.out(json.dumps(doc, indent=2, sort_keys=True))
            return EXIT_OK if doc["ok"] else EXIT_ERROR
        console.header("PeerGear Doctor (Read-Only Health Check)")
        for chk in doc["checks"]:  # type: ignore
            st = chk["status"]
            tag = console.green("[OK]") if st == "OK" else (console.yellow("[WARN]") if st == "WARN" else console.red("[FAIL]"))
            console.out("  {} {:<18} {}".format(tag, chk["name"], chk["detail"]))
        console.info("\nSomething didn't work? Run `peergear doctor --report --save-report` for a privacy-sanitized report.")
        return EXIT_OK if doc["ok"] else EXIT_ERROR

    if cmd == "gui":
        p = argparse.ArgumentParser(prog="peergear gui", add_help=False)
        p.add_argument("--lang", default=None)
        p.add_argument("--pack", default="")
        p.add_argument("--offline-dir", default="")
        ns, _ = p.parse_known_args(args)
        from .gui import launch_gui

        return launch_gui(lang=ns.lang, root_dir=root_dir, offline_dir=ns.offline_dir, pack_path=ns.pack)

    if cmd == "install-cli":
        perm = _ensure_root_or_exit(raw_argv, console, root_dir=root_dir, dry_run=dry_run, assume_yes=assume_yes, json_mode=json_mode)
        if perm is not None:
            return perm
        p = argparse.ArgumentParser(prog="peergear install-cli", add_help=False)
        p.add_argument("--force", action="store_true")
        ns, _ = p.parse_known_args(args)
        res = install_self_cli(root_dir=root_dir, dry_run=dry_run, force=bool(ns.force))
        if json_mode:
            console.out(json.dumps(res, indent=2, sort_keys=True))
            return EXIT_OK if res.get("ok") else EXIT_ERROR
        if not res.get("ok"):
            console.error_card(str(res.get("error")), "Could not complete install-cli.", str(res.get("hint", "")))
            return EXIT_ERROR
        for n in res.get("notes", []):  # type: ignore
            console.ok(str(n))
        return EXIT_OK

    if cmd == "uninstall":
        perm = _ensure_root_or_exit(raw_argv, console, root_dir=root_dir, dry_run=dry_run, assume_yes=assume_yes, json_mode=json_mode)
        if perm is not None:
            return perm
        res = uninstall_cli_files(root_dir=root_dir, dry_run=dry_run)
        if json_mode:
            console.out(json.dumps(res, indent=2, sort_keys=True))
            return EXIT_OK
        for n in res.get("notes", []):  # type: ignore
            console.ok(str(n))
        return EXIT_OK

    return EXIT_USAGE


def main(argv=None):
    # type: (Optional[List[str]]) -> int
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    try:
        g, rest = _extract_global_flags(raw_argv)
        console = Console(color_mode=str(g["color"]), quiet=bool(g["quiet"]), verbose=bool(g["verbose"]))
        if g["version"]:
            console.out("peergear {}".format(__version__))
            return EXIT_OK
        if not rest:
            if console.stdout_tty and not g["yes"] and not g["json"]:
                return _interactive_menu(console, g)
            _print_main_help(console)
            return EXIT_OK
        return _dispatch(rest, console, g, raw_argv)
    except KeyboardInterrupt:
        sys.stderr.write("\nInterrupted.\n")
        return EXIT_INTERRUPT
    except BrokenPipeError:
        return EXIT_OK
