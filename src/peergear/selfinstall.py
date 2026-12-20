"""Atomic single-file CLI self-installer, .deb layout inspector, and clean uninstaller for peergear."""

import os
import re
from typing import Dict, List, Optional, Tuple

from . import BUNDLE_PATH, __version__
from .i18n import render_menu_desktop_entry
from .tui import bash_completion_script

BUNDLE_MARKER_RE = re.compile(r"SINGLE-FILE-BUNDLE\s+app=(\S+)\s+version=(\S+)")


def _parse_ver_tuple(ver):
    # type: (str) -> Tuple[int, ...]
    return tuple(int(p) for p in re.split(r"[^0-9]+", str(ver or "")) if p)


def inspect_installed(app_name="peergear", root_dir="/"):
    # type: (str, str) -> Dict[str, object]
    deb_bin = os.path.join(root_dir, "usr", "bin", app_name)
    local_bin = os.path.join(root_dir, "usr", "local", "bin", app_name)
    for layout, path in (("deb", deb_bin), ("single-file", local_bin)):
        if os.path.isfile(path):
            ver = ""
            try:
                with open(path, "r", encoding="utf-8", errors="replace") as fh:
                    m = BUNDLE_MARKER_RE.search(fh.read(2048))
                if m:
                    ver = m.group(2)
            except OSError:
                pass
            return {"installed": True, "layout": layout, "path": path, "version": ver}
    return {"installed": False, "layout": "none", "path": "", "version": ""}


def _atomic_write_bytes(path, data, mode=0o755):
    # type: (str, bytes, int) -> None
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "wb") as fh:
        fh.write(data)
    try:
        os.chmod(tmp, mode)
    except OSError:
        pass
    os.replace(tmp, path)


def install_self_cli(source_bundle=None, root_dir="/", dry_run=False, force=False):
    # type: (Optional[str], str, bool, bool) -> Dict[str, object]
    src = source_bundle or (str(BUNDLE_PATH) if BUNDLE_PATH else "")
    if not src or not os.path.isfile(src):
        return {
            "ok": False,
            "error": "Not running from a built single-file release.",
            "hint": "Build first with `python3 scripts/build.py`, then run `sudo bash dist/v{}/peergear-v{}.sh install-cli`.".format(__version__, __version__),
        }
    cur = inspect_installed("peergear", root_dir=root_dir)
    if cur["installed"] and cur["version"] and not force:
        if _parse_ver_tuple(__version__) < _parse_ver_tuple(str(cur["version"])):
            return {
                "ok": False,
                "error": "Installed peergear v{} is newer than this file (v{}).".format(cur["version"], __version__),
                "hint": "Pass `--force` only if you intentionally want to downgrade.",
            }

    target_bin = os.path.join(root_dir, "usr", "local", "bin", "peergear")
    target_desktop = os.path.join(root_dir, "usr", "local", "share", "applications", "peergear.desktop")
    target_comp = os.path.join(root_dir, "etc", "bash_completion.d", "peergear")
    notes = []  # type: List[str]
    if dry_run:
        notes.append("[DRY-RUN] Would install single-file CLI to {} (0755).".format(target_bin))
        notes.append("[DRY-RUN] Would write trilingual menu launcher to {}.".format(target_desktop))
        notes.append("[DRY-RUN] Would install Bash completion to {}.".format(target_comp))
        return {"ok": True, "dry_run": True, "notes": notes}

    with open(src, "rb") as fh:
        bundle_bytes = fh.read()
    _atomic_write_bytes(target_bin, bundle_bytes, mode=0o755)
    _atomic_write_bytes(target_desktop, render_menu_desktop_entry(__version__, exec_path="/usr/local/bin/peergear").encode("utf-8"), mode=0o644)
    _atomic_write_bytes(target_comp, bash_completion_script().encode("utf-8"), mode=0o644)
    notes.append("Installed peergear v{} to {}.".format(__version__, target_bin))
    notes.append("Installed Applications Menu entry to {}.".format(target_desktop))
    notes.append("Installed Bash completion to {}.".format(target_comp))
    return {"ok": True, "dry_run": False, "installed_path": target_bin, "notes": notes}


def uninstall_cli_files(root_dir="/", dry_run=False):
    # type: (str, bool) -> Dict[str, object]
    targets = [
        os.path.join(root_dir, "usr", "local", "bin", "peergear"),
        os.path.join(root_dir, "usr", "local", "share", "applications", "peergear.desktop"),
        os.path.join(root_dir, "etc", "bash_completion.d", "peergear"),
    ]
    removed = []  # type: List[str]
    notes = []  # type: List[str]
    for p in targets:
        if os.path.islink(p) or os.path.isfile(p):
            if dry_run:
                notes.append("[DRY-RUN] Would remove {}".format(p))
            else:
                try:
                    os.unlink(p)
                    removed.append(p)
                except OSError:
                    pass
    if not removed and not dry_run:
        notes.append("No `/usr/local/bin/peergear` installation found to remove.")
    else:
        notes.append("Removed {} installed file(s). Saved reports and installed tools were preserved.".format(len(removed)))
    return {"ok": True, "dry_run": dry_run, "removed": removed, "notes": notes}
