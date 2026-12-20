"""Unified Offline USB & Online GitHub Pages APT Repo installer engine for PeerGear.

Installs checked packages in strict Layer 0 -> Layer 1 -> Layer 2 order, validates offline `.deb`
archives (magic header + optional `manifest.json` SHA-256), manages `/etc/apt/sources.list.d/peergear.list`
and `/usr/share/keyrings/peergear-archive-keyring.gpg`, and cleanly supports `-n`/`--dry-run` previews.
"""

import hashlib
import json
import os
import shutil
import subprocess
import urllib.error
import urllib.request
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from .catalog import DEFAULT_REPO_URL

APT_LIST_REL = os.path.join("etc", "apt", "sources.list.d", "peergear.list")
APT_KEYRING_REL = os.path.join("usr", "share", "keyrings", "peergear-archive-keyring.gpg")


def _default_run(cmd, timeout=180):
    # type: (List[str], int) -> Tuple[int, str, str]
    try:
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=timeout)
        return proc.returncode, proc.stdout or "", proc.stderr or ""
    except (OSError, subprocess.SubprocessError) as exc:
        return 127, "", str(exc)


def _atomic_write_bytes(path, data, mode=0o644):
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


def inspect_apt_repo(root_dir="/"):
    # type: (str) -> Dict[str, object]
    list_path = os.path.join(root_dir, APT_LIST_REL)
    key_path = os.path.join(root_dir, APT_KEYRING_REL)
    source_line = ""
    if os.path.isfile(list_path):
        try:
            with open(list_path, "r", encoding="utf-8", errors="replace") as fh:
                for ln in fh:
                    s = ln.strip()
                    if s and not s.startswith("#"):
                        source_line = s
                        break
        except OSError:
            pass
    return {
        "configured": bool(source_line),
        "list_path": list_path,
        "keyring_present": os.path.isfile(key_path),
        "keyring_path": key_path,
        "source_line": source_line,
    }


def _default_fetch_url(url, timeout=15):
    # type: (str, int) -> bytes
    req = urllib.request.Request(url, headers={"User-Agent": "PeerGear/0.1"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read(2 * 1024 * 1024)
    except urllib.error.HTTPError as exc:
        try:
            exc.close()
        except Exception:
            pass
        raise RuntimeError("HTTP {} while fetching {}".format(exc.code, url))


def add_apt_repo(
    repo_url=DEFAULT_REPO_URL,
    suite="stable",
    root_dir="/",
    dry_run=False,
    allow_unsigned=False,
    fetch_fn=None,
    keyring_bytes=None,
):
    # type: (str, str, str, bool, bool, Optional[Callable[[str], bytes]], Optional[bytes]) -> Dict[str, object]
    """Configure `/etc/apt/sources.list.d/peergear.list` + binary GPG keyring cleanly."""
    clean_url = (repo_url or DEFAULT_REPO_URL).rstrip("/")
    list_path = os.path.join(root_dir, APT_LIST_REL)
    key_path = os.path.join(root_dir, APT_KEYRING_REL)
    key_url = clean_url + "/peergear-archive-keyring.gpg"
    source_line = "deb [signed-by=/usr/share/keyrings/peergear-archive-keyring.gpg] {} {} main\n".format(clean_url, suite)

    if allow_unsigned:
        source_line = "deb [trusted=yes] {} {} main\n".format(clean_url, suite)

    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "list_path": list_path,
            "keyring_path": key_path,
            "source_line": source_line.strip(),
            "notes": [
                "[DRY-RUN] Would fetch GPG keyring from {}".format(key_url) if not allow_unsigned else "[DRY-RUN] Unsigned trusted preview source enabled.",
                "[DRY-RUN] Would write {} -> {}".format(list_path, source_line.strip()),
            ],
        }

    notes = []  # type: List[str]
    if not allow_unsigned:
        raw_key = keyring_bytes
        if raw_key is None:
            fetcher = fetch_fn if fetch_fn is not None else _default_fetch_url
            raw_key = fetcher(key_url)
        if not raw_key:
            raise RuntimeError("Downloaded GPG keyring from {} was empty.".format(key_url))
        _atomic_write_bytes(key_path, raw_key, mode=0o644)
        notes.append("Saved GPG keyring to {} ({} bytes).".format(key_path, len(raw_key)))

    _atomic_write_bytes(list_path, source_line.encode("utf-8"), mode=0o644)
    notes.append("Configured HTTPS APT source at {}.".format(list_path))
    return {
        "ok": True,
        "dry_run": False,
        "list_path": list_path,
        "keyring_path": key_path,
        "source_line": source_line.strip(),
        "notes": notes,
    }


def remove_apt_repo(root_dir="/", dry_run=False):
    # type: (str, bool) -> Dict[str, object]
    targets = [os.path.join(root_dir, APT_LIST_REL), os.path.join(root_dir, APT_KEYRING_REL)]
    removed = []  # type: List[str]
    notes = []  # type: List[str]
    for p in targets:
        if os.path.isfile(p):
            if dry_run:
                notes.append("[DRY-RUN] Would remove {}".format(p))
            else:
                os.unlink(p)
                removed.append(p)
    if not dry_run:
        notes.append("Removed {} PeerGear APT repository file(s).".format(len(removed)) if removed else "No PeerGear APT repository config was installed.")
    return {"ok": True, "dry_run": dry_run, "removed": removed, "notes": notes}


def _verify_offline_deb(deb_path, offline_dir=""):
    # type: (str, str) -> None
    if not os.path.isfile(deb_path):
        raise RuntimeError("Missing offline .deb file: {}".format(deb_path))
    with open(deb_path, "rb") as fh:
        raw = fh.read()
    if not raw.startswith(b"!<arch>\n"):
        raise RuntimeError("Invalid .deb archive (corrupted or incomplete): {}".format(deb_path))
    if offline_dir:
        man_path = os.path.join(offline_dir, "manifest.json")
        if os.path.isfile(man_path):
            try:
                with open(man_path, "r", encoding="utf-8") as fh:
                    man = json.load(fh)
                bname = os.path.basename(deb_path)
                for entry in man.get("packages", []):
                    if os.path.basename(str(entry.get("filename", ""))) == bname:
                        expected = str(entry.get("sha256", "")).lower()
                        actual = hashlib.sha256(raw).hexdigest().lower()
                        if expected and actual != expected:
                            raise RuntimeError("SHA-256 mismatch for {}: USB copy may be damaged.".format(bname))
                        break
            except (OSError, ValueError):
                pass


def execute_install_plan(
    plan,
    root_dir="/",
    dry_run=False,
    run_bootstrap=False,
    allow_unsigned=False,
    runner=None,
    fetch_fn=None,
    keyring_bytes=None,
    embedded_debs=None,
):
    # type: (Dict[str, object], str, bool, bool, bool, Optional[Callable[[List[str]], Tuple[int, str, str]]], Optional[Callable[[str], bytes]], Optional[bytes], Optional[Dict[str, Dict[str, object]]]) -> Dict[str, object]
    """Execute an ordered Layer 0 -> Layer 1 -> Layer 2 install plan cleanly."""
    steps = list(plan.get("steps", []))  # type: ignore
    if not steps:
        return {"ok": False, "error": "No tools selected to install.", "actions": [], "warnings": list(plan.get("warnings", []))}

    mode = str(plan.get("mode", "online"))
    offline_dir = str(plan.get("offline_dir", ""))
    repo_url = str(plan.get("repo_url", DEFAULT_REPO_URL))
    run_fn = runner if runner is not None else _default_run
    actions = []  # type: List[str]
    installed = []  # type: List[str]
    warnings = list(plan.get("warnings", []))  # type: ignore

    if mode in ("offline", "embedded-offline"):
        missing = list(plan.get("missing_offline_debs", []))  # type: ignore
        if missing:
            return {
                "ok": False,
                "error": "Missing offline `.deb` file(s): {}".format(", ".join(missing)),
                "hint": "Craft a full offline bundle with `peergear craft --from-workspace <dir>` or run with `--online`.",
                "actions": actions,
                "warnings": warnings,
            }
        temp_extract_dir = ""
        extracted_map = {}  # type: Dict[str, str]
        try:
            if mode == "embedded-offline" and not dry_run:
                from .craft import extract_embedded_debs_to_dir

                temp_extract_dir, extracted_map = extract_embedded_debs_to_dir(embedded_debs or {})

            for step in steps:
                pkg = str(step["package"])
                if mode == "embedded-offline":
                    fname = str(step.get("embedded_filename") or (pkg + ".deb"))
                    if dry_run:
                        actions.append("[DRY-RUN] Layer {}: dpkg -i <embedded>/{}".format(step["layer"], fname))
                        if run_bootstrap and step.get("bootstrap_cmd"):
                            actions.append("[DRY-RUN] Bootstrap {}: {}".format(pkg, " ".join(step["bootstrap_cmd"])))
                        installed.append(pkg)
                        continue
                    deb = extracted_map.get(pkg, "")
                    if not deb:
                        return {"ok": False, "error": "Missing embedded `.deb` for `{}`.".format(pkg), "actions": actions, "installed": installed, "warnings": warnings}
                else:
                    deb = str(step["offline_deb"])
                    _verify_offline_deb(deb, offline_dir=offline_dir)
                    if dry_run:
                        actions.append("[DRY-RUN] Layer {}: dpkg -i {}".format(step["layer"], deb))
                        if run_bootstrap and step.get("bootstrap_cmd"):
                            actions.append("[DRY-RUN] Bootstrap {}: {}".format(pkg, " ".join(step["bootstrap_cmd"])))
                        installed.append(pkg)
                        continue

                cmd = ["dpkg", "-i", deb]
                rc, out, err = run_fn(cmd)
                if rc != 0:
                    return {"ok": False, "error": "Failed installing {} (`dpkg -i`): {}".format(pkg, (err or out).strip()), "actions": actions, "installed": installed, "warnings": warnings}
                src_label = "embedded 1-file bundle" if mode == "embedded-offline" else os.path.basename(deb)
                actions.append("Installed {} (Layer {}) from {}".format(pkg, step["layer"], src_label))
                installed.append(pkg)
                if run_bootstrap and step.get("bootstrap_cmd"):
                    bcmd = list(step["bootstrap_cmd"])
                    brc, bout, berr = run_fn(bcmd)
                    actions.append("Bootstrap `{}` -> {}".format(" ".join(bcmd), "OK" if brc == 0 else "WARN ({})".format((berr or bout).strip()[:120])))
        finally:
            if temp_extract_dir and os.path.isdir(temp_extract_dir):
                shutil.rmtree(temp_extract_dir, ignore_errors=True)
        return {"ok": True, "dry_run": dry_run, "mode": mode, "installed": installed, "actions": actions, "warnings": warnings}

    # Online HTTPS APT Repo mode
    repo_state = inspect_apt_repo(root_dir=root_dir)
    if not repo_state["configured"]:
        res_repo = add_apt_repo(
            repo_url=repo_url,
            root_dir=root_dir,
            dry_run=dry_run,
            allow_unsigned=allow_unsigned,
            fetch_fn=fetch_fn,
            keyring_bytes=keyring_bytes,
        )
        actions.extend(res_repo.get("notes", []))  # type: ignore

    # Group strictly by Layer 0, then Layer 1, then Layer 2
    needs_update = True
    for layer_num in (0, 1, 2):
        layer_steps = [s for s in steps if int(s["layer"]) == layer_num]
        if not layer_steps:
            continue
        pkgs = [str(s["package"]) for s in layer_steps]
        if needs_update:
            upd_cmd = ["apt-get", "update"]
            if dry_run:
                actions.append("[DRY-RUN] " + " ".join(upd_cmd))
            else:
                rc, out, err = run_fn(upd_cmd)
                if rc != 0:
                    return {"ok": False, "error": "`apt-get update` failed: {}".format((err or out).strip()), "actions": actions, "installed": installed, "warnings": warnings}
                actions.append("Refreshed APT index (`apt-get update`).")
            needs_update = False

        inst_cmd = ["apt-get", "install", "-y"] + pkgs
        if dry_run:
            actions.append("[DRY-RUN] Layer {}: {}".format(layer_num, " ".join(inst_cmd)))
            for s in layer_steps:
                if run_bootstrap and s.get("bootstrap_cmd"):
                    actions.append("[DRY-RUN] Bootstrap {}: {}".format(s["package"], " ".join(s["bootstrap_cmd"])))
                    needs_update = True
            installed.extend(pkgs)
            continue

        rc, out, err = run_fn(inst_cmd)
        if rc != 0:
            return {"ok": False, "error": "Failed installing Layer {} packages ({}): {}".format(layer_num, ", ".join(pkgs), (err or out).strip()), "actions": actions, "installed": installed, "warnings": warnings}
        actions.append("Installed Layer {} packages: {}".format(layer_num, ", ".join(pkgs)))
        installed.extend(pkgs)
        if run_bootstrap:
            for s in layer_steps:
                if s.get("bootstrap_cmd"):
                    bcmd = list(s["bootstrap_cmd"])
                    brc, bout, berr = run_fn(bcmd)
                    actions.append("Bootstrap `{}` -> {}".format(" ".join(bcmd), "OK" if brc == 0 else "WARN ({})".format((berr or bout).strip()[:120])))
                    needs_update = True

    return {"ok": True, "dry_run": dry_run, "mode": "online", "installed": installed, "actions": actions, "warnings": warnings}


def remove_packages(packages, dry_run=False, runner=None):
    # type: (Sequence[str], bool, Optional[Callable[[List[str]], Tuple[int, str, str]]]) -> Dict[str, object]
    pkgs = [str(p).strip() for p in packages if str(p).strip()]
    if not pkgs:
        return {"ok": False, "error": "No package names specified for removal.", "actions": []}
    cmd = ["apt-get", "remove", "-y"] + pkgs
    if dry_run:
        return {"ok": True, "dry_run": True, "removed": pkgs, "actions": ["[DRY-RUN] " + " ".join(cmd)]}
    run_fn = runner if runner is not None else _default_run
    rc, out, err = run_fn(cmd)
    if rc != 0:
        return {"ok": False, "error": "Failed removing {}: {}".format(", ".join(pkgs), (err or out).strip()), "actions": []}
    return {"ok": True, "dry_run": False, "removed": pkgs, "actions": ["Removed packages: {}".format(", ".join(pkgs))]}
