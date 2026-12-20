"""3-Layer Data-Driven App Catalog, Built-in Presets (including `--armath`), and optional `pack.json` loader.

Layers:
  Layer 0: System Repair (pre-checked by default; uncheckable with an honest warning)
  Layer 1: Local Network (Wi-Fi & Ethernet) (pre-checked, optional)
  Layer 2: Optional Tools (pick per computer)

Pure Python 3.6.9+ stdlib only.
"""

import json
import os
import re
from typing import Dict, List, Optional, Sequence, Tuple

DEFAULT_REPO_URL = "https://arthurfrangyan.github.io/peergear"
BUNDLE_MARKER_RE = re.compile(r"SINGLE-FILE-BUNDLE\s+app=(\S+)\s+version=(\S+)")

LAYERS = {
    0: "Layer 0 — System Repair (Recommended Foundation)",
    1: "Layer 1 — Local Network (Wi-Fi & Ethernet)",
    2: "Layer 2 — Optional Tools",
}

BUILTIN_APPS = (
    {
        "id": "https-time-sync",
        "package": "https-time-sync",
        "name": "HTTPS Time Sync",
        "layer": 0,
        "priority": 10,
        "default_selected": True,
        "summary": "Syncs system clock over HTTPS (port 443) so TLS, GitHub, and APT signatures never fail on dead-battery PCs or Raspberry Pis.",
        "uncheck_warning": "Warning: Skipping `https-time-sync` can cause HTTPS, GitHub, and APT downloads to fail if this computer's clock is wrong.",
        "github_repo": "ArthurFrangyan/https-time-sync",
        "binaries": ["https-time-sync"],
        "bootstrap_cmd": ["https-time-sync", "sync"],
        "deb_hint": "",
    },
    {
        "id": "apt-repo-guard",
        "package": "apt-repo-guard",
        "name": "APT Repo Guard",
        "layer": 0,
        "priority": 20,
        "default_selected": True,
        "summary": "Repairs broken EOL Ubuntu 18.04 / Raspberry Pi OS Buster APT mirrors and stops stuck shutdown updates.",
        "uncheck_warning": "Warning: Skipping `apt-repo-guard` may prevent `apt` from installing other tools on older Ubuntu 18.04 / Buster systems.",
        "github_repo": "ArthurFrangyan/apt-repo-guard",
        "binaries": ["apt-repo-guard"],
        "bootstrap_cmd": ["apt-repo-guard", "apply", "--yes"],
        "deb_hint": "",
    },
    {
        "id": "peergrid",
        "package": "peergrid",
        "name": "PeerGrid",
        "layer": 1,
        "priority": 30,
        "default_selected": True,
        "summary": "Peer-to-peer Local Network (Wi-Fi & Ethernet) identity, desk map, shared buffer/messages/files, and idle-PC helper routing.",
        "uncheck_warning": "",
        "github_repo": "ArthurFrangyan/peergrid",
        "binaries": ["peergrid"],
        "bootstrap_cmd": [],
        "deb_hint": "",
    },
    {
        "id": "remote-browser",
        "package": "remote-browser",
        "name": "Remote Browser",
        "layer": 2,
        "priority": 40,
        "default_selected": False,
        "summary": "Run modern Chromium on a strong Ubuntu PC and stream smoothly (video + isolated audio) to weak Raspberry Pis.",
        "uncheck_warning": "",
        "github_repo": "ArthurFrangyan/remote-browser",
        "binaries": ["remote-browser"],
        "bootstrap_cmd": [],
        "deb_hint": "",
    },
    {
        "id": "sharewifi",
        "package": "sharewifi",
        "name": "ShareWiFi",
        "layer": 2,
        "priority": 50,
        "default_selected": False,
        "summary": "Share Wi-Fi over Ethernet cleanly or run a zero-internet offline DHCP switch with conflict protection.",
        "uncheck_warning": "",
        "github_repo": "ArthurFrangyan/sharewifi",
        "binaries": ["sharewifi"],
        "bootstrap_cmd": [],
        "deb_hint": "",
    },
    {
        "id": "routermate",
        "package": "routermate",
        "name": "RouterMate",
        "layer": 2,
        "priority": 60,
        "default_selected": False,
        "summary": "4-layer read-only hardware router fingerprinter, Switch/AP guided setup companion & pluggable router controller.",
        "uncheck_warning": "",
        "github_repo": "ArthurFrangyan/routermate",
        "binaries": ["routermate"],
        "bootstrap_cmd": [],
        "deb_hint": "",
    },
)

BUILTIN_PRESETS = {
    "default": {
        "id": "default",
        "label": "Recommended Standard",
        "description": "System repair foundation (Layer 0) + PeerGrid local network fabric (Wi-Fi & Ethernet).",
        "apps": ["https-time-sync", "apt-repo-guard", "peergrid"],
    },
    "armath": {
        "id": "armath",
        "label": "Armath Lab",
        "description": "Complete Armath classroom stack: repair foundation + PeerGrid (Wi-Fi & Ethernet) + Remote Browser + RouterMate (plus `armath-platform` when included in a pack).",
        "apps": ["https-time-sync", "apt-repo-guard", "peergrid", "remote-browser", "routermate"],
    },
    "client-pi": {
        "id": "client-pi",
        "label": "Student / Client Raspberry Pi",
        "description": "Lightweight student desk setup: repair foundation + PeerGrid + Remote Browser.",
        "apps": ["https-time-sync", "apt-repo-guard", "peergrid", "remote-browser"],
    },
    "host-pc": {
        "id": "host-pc",
        "label": "Host / Teacher Ubuntu PC",
        "description": "Main workstation setup: repair foundation + PeerGrid + Remote Browser Host + RouterMate.",
        "apps": ["https-time-sync", "apt-repo-guard", "peergrid", "remote-browser", "routermate"],
    },
    "router-helper": {
        "id": "router-helper",
        "label": "Wi-Fi Bridge & Router Setup",
        "description": "Network helper machine: repair foundation + PeerGrid + ShareWiFi + RouterMate.",
        "apps": ["https-time-sync", "apt-repo-guard", "peergrid", "sharewifi", "routermate"],
    },
    "all": {
        "id": "all",
        "label": "All Tools",
        "description": "Install every tool in the PeerGear catalog.",
        "apps": [a["id"] for a in BUILTIN_APPS],
    },
}


def auto_discover_pack(search_dirs=None):
    # type: (Optional[Sequence[str]]) -> str
    """Look for an optional drop-in `pack.json` next to the installer or USB folder."""
    seen = set()
    for d in (search_dirs or ()):
        if not d:
            continue
        real = os.path.abspath(d)
        if real in seen or not os.path.isdir(real):
            continue
        seen.add(real)
        cand = os.path.join(real, "pack.json")
        if os.path.isfile(cand):
            return cand
    return ""


def load_pack_file(pack_path):
    # type: (str) -> Dict[str, object]
    """Parse an optional external `pack.json` recipe cleanly."""
    if not pack_path or not os.path.isfile(pack_path):
        raise ValueError("Pack file not found: {}".format(pack_path))
    try:
        with open(pack_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        raise ValueError("Invalid JSON in pack file '{}': {}".format(pack_path, exc))
    if not isinstance(data, dict):
        raise ValueError("Pack file '{}' must contain a JSON object.".format(pack_path))

    base_dir = os.path.dirname(os.path.abspath(pack_path))
    extra_apps = []  # type: List[Dict[str, object]]
    for idx, raw in enumerate(data.get("extra_apps", []) or []):
        if not isinstance(raw, dict):
            continue
        aid = str(raw.get("id", "")).strip().lower()
        if not aid or not re.match(r"^[a-z0-9][a-z0-9+.-]*$", aid):
            raise ValueError("Invalid extra_apps[{}].id '{}' in pack file.".format(idx, aid))
        deb_raw = str(raw.get("deb", "")).strip()
        deb_abs = ""
        if deb_raw:
            deb_abs = deb_raw if os.path.isabs(deb_raw) else os.path.normpath(os.path.join(base_dir, deb_raw))
        layer = int(raw.get("layer", 2))
        if layer not in (0, 1, 2):
            layer = 2
        extra_apps.append(
            {
                "id": aid,
                "package": str(raw.get("package", aid)).strip() or aid,
                "name": str(raw.get("name", aid)).strip() or aid,
                "layer": layer,
                "priority": int(raw.get("priority", 70 + idx * 5)),
                "default_selected": bool(raw.get("default_selected", False)),
                "summary": str(raw.get("summary", "Custom pack application.")).strip(),
                "uncheck_warning": str(raw.get("uncheck_warning", "")).strip(),
                "github_repo": str(raw.get("github_repo", "")).strip(),
                "binaries": list(raw.get("binaries", [aid])),
                "bootstrap_cmd": list(raw.get("bootstrap_cmd", [])),
                "deb_hint": deb_abs,
                "from_pack": True,
            }
        )

    extra_presets = {}  # type: Dict[str, Dict[str, object]]
    raw_presets = data.get("presets", {}) or {}
    if isinstance(raw_presets, dict):
        for pid, pval in raw_presets.items():
            if not isinstance(pval, dict):
                continue
            k = str(pid).strip().lower()
            if not k:
                continue
            extra_presets[k] = {
                "id": k,
                "label": str(pval.get("label", k)).strip() or k,
                "description": str(pval.get("description", "Custom pack preset.")).strip(),
                "apps": [str(x).strip().lower() for x in (pval.get("apps", []) or []) if str(x).strip()],
                "from_pack": True,
            }

    return {
        "pack_name": str(data.get("pack_name", "")).strip(),
        "repo_url": str(data.get("repo_url", "")).strip(),
        "extra_apps": extra_apps,
        "presets": extra_presets,
        "pack_path": os.path.abspath(pack_path),
    }


def compute_preset_diff(catalog, base_preset, selected_apps):
    # type: (Dict[str, object], str, Sequence[str]) -> Dict[str, object]
    """Compute an honest, calm provenance diff comparing `selected_apps` to the untouched original preset."""
    pid = (base_preset or "default").strip().lower()
    if pid in BUILTIN_PRESETS:
        orig_apps = list(BUILTIN_PRESETS[pid]["apps"])
        base_label = str(BUILTIN_PRESETS[pid]["label"])
    else:
        presets = catalog.get("presets", {})  # type: ignore
        prec = presets.get(pid, {}) if isinstance(presets, dict) else {}
        orig_apps = list(prec.get("apps", []))
        base_label = str(prec.get("label", pid or "Custom"))

    sel_list = [str(a).strip().lower() for a in (selected_apps or ()) if str(a).strip()]
    sel_set = set(sel_list)
    orig_set = set(orig_apps)
    added = [a for a in sel_list if a not in orig_set]
    removed = [a for a in orig_apps if a not in sel_set]
    is_custom = bool(added or removed)

    if not is_custom:
        summary = "{} (standard)".format(base_label)
    else:
        parts = ["+" + a for a in added] + ["-" + r for r in removed]
        summary = "Based on {} (changed: {})".format(base_label, ", ".join(parts))

    return {
        "base_preset": pid,
        "base_label": base_label,
        "original_apps": orig_apps,
        "selected_apps": sel_list,
        "is_customized": is_custom,
        "added": added,
        "removed": removed,
        "summary": summary,
    }


def _apply_pack_dict(apps_by_id, presets, pdata):
    # type: (Dict[str, Dict[str, object]], Dict[str, Dict[str, object]], Dict[str, object]) -> None
    for ea in (pdata.get("extra_apps", []) or []):  # type: ignore
        if isinstance(ea, dict) and ea.get("id"):
            rec = dict(ea)
            rec["from_pack"] = True
            apps_by_id[str(rec["id"])] = rec
    raw_presets = pdata.get("presets", {}) or {}
    if isinstance(raw_presets, dict):
        for pid, prec in raw_presets.items():
            if isinstance(prec, dict):
                presets[str(pid).strip().lower()] = dict(prec, apps=list(prec.get("apps", [])))
    if "armath-platform" in apps_by_id and "armath-platform" not in presets["armath"]["apps"]:
        presets["armath"]["apps"].append("armath-platform")
    presets["all"]["apps"] = [
        a["id"] for a in sorted(apps_by_id.values(), key=lambda x: (int(x["layer"]), int(x["priority"]), str(x["id"])))
    ]


def load_catalog(pack_path="", search_dirs=None, repo_url="", baked_pack=None):
    # type: (str, Optional[Sequence[str]], str, Optional[Dict[str, object]]) -> Dict[str, object]
    """Return merged app catalog (6 built-in apps + optional baked pack + optional external `pack.json`)."""
    apps_by_id = {}  # type: Dict[str, Dict[str, object]]
    for a in BUILTIN_APPS:
        rec = dict(a)
        rec["from_pack"] = False
        apps_by_id[str(a["id"])] = rec

    presets = {k: dict(v, apps=list(v["apps"])) for k, v in BUILTIN_PRESETS.items()}
    pack_name = ""
    effective_repo = (repo_url or "").strip() or DEFAULT_REPO_URL

    if isinstance(baked_pack, dict) and baked_pack:
        pack_name = str(baked_pack.get("pack_name", "")).strip() or pack_name
        if baked_pack.get("repo_url") and not repo_url:
            effective_repo = str(baked_pack["repo_url"])
        _apply_pack_dict(apps_by_id, presets, baked_pack)

    effective_pack = (pack_path or "").strip() or auto_discover_pack(search_dirs)
    if effective_pack:
        pdata = load_pack_file(effective_pack)
        pack_name = str(pdata["pack_name"]) or pack_name
        if pdata["repo_url"] and not repo_url:
            effective_repo = str(pdata["repo_url"])
        _apply_pack_dict(apps_by_id, presets, pdata)

    ordered_apps = sorted(apps_by_id.values(), key=lambda x: (int(x["layer"]), int(x["priority"]), str(x["id"])))
    return {
        "pack_name": pack_name,
        "pack_path": os.path.abspath(effective_pack) if effective_pack else "",
        "repo_url": effective_repo,
        "apps": ordered_apps,
        "apps_by_id": apps_by_id,
        "presets": presets,
    }


def _read_dpkg_installed(root_dir="/"):
    # type: (str) -> Dict[str, str]
    status_path = os.path.join(root_dir, "var", "lib", "dpkg", "status")
    out = {}  # type: Dict[str, str]
    if not os.path.isfile(status_path):
        return out
    try:
        with open(status_path, "r", encoding="utf-8", errors="replace") as fh:
            raw = fh.read()
    except OSError:
        return out
    for stanza in raw.split("\n\n"):
        pkg = ""
        ver = ""
        installed = False
        for ln in stanza.splitlines():
            if ln.startswith("Package:"):
                pkg = ln.split(":", 1)[1].strip()
            elif ln.startswith("Version:"):
                ver = ln.split(":", 1)[1].strip()
            elif ln.startswith("Status:") and "install ok installed" in ln:
                installed = True
        if pkg and installed:
            out[pkg] = ver
    return out


def inspect_installed_apps(catalog, root_dir="/"):
    # type: (Dict[str, object], str) -> Dict[str, Dict[str, object]]
    """Inspect which catalog apps are currently installed (via `.deb`/dpkg or `/usr/local/bin`)."""
    dpkg_map = _read_dpkg_installed(root_dir=root_dir)
    result = {}  # type: Dict[str, Dict[str, object]]
    for app in catalog["apps"]:  # type: ignore
        aid = str(app["id"])
        pkg = str(app["package"])
        if pkg in dpkg_map:
            result[aid] = {"installed": True, "source": "deb", "version": dpkg_map[pkg], "path": os.path.join(root_dir, "usr", "bin", aid)}
            continue
        found = None
        for bname in app.get("binaries", [aid]):
            for layout, rel in (("deb", os.path.join("usr", "bin", bname)), ("single-file", os.path.join("usr", "local", "bin", bname))):
                p = os.path.join(root_dir, rel)
                if os.path.isfile(p):
                    ver = ""
                    try:
                        with open(p, "r", encoding="utf-8", errors="replace") as fh:
                            m = BUNDLE_MARKER_RE.search(fh.read(2048))
                        if m:
                            ver = m.group(2)
                    except OSError:
                        pass
                    found = {"installed": True, "source": layout, "version": ver, "path": p}
                    break
            if found:
                break
        result[aid] = found or {"installed": False, "source": "none", "version": "", "path": ""}
    return result


def find_offline_deb_for_app(app, offline_dir=""):
    # type: (Dict[str, object], str) -> str
    """Locate a matching `.deb` file for `app` inside `offline_dir/packages/` or `offline_dir/`."""
    hint = str(app.get("deb_hint", "")).strip()
    if hint and os.path.isfile(hint):
        return hint
    if not offline_dir:
        return ""
    pkg = str(app["package"])
    candidates = []  # type: List[str]
    for sub in (os.path.join(offline_dir, "packages"), offline_dir):
        if not os.path.isdir(sub):
            continue
        try:
            for fn in sorted(os.listdir(sub)):
                if fn.endswith(".deb") and (fn.startswith(pkg + "_") or fn.startswith(pkg + "-")):
                    candidates.append(os.path.join(sub, fn))
        except OSError:
            pass
    return candidates[-1] if candidates else ""


def _parse_ver_tuple(text):
    # type: (str) -> Tuple[int, ...]
    return tuple(int(x) for x in re.findall(r"[0-9]+", text or ""))


def find_latest_workspace_debs(workspace_dir):
    # type: (str) -> List[str]
    """Scan sibling repos under `workspace_dir` (e.g. `apps/`) for their newest built `.deb` files."""
    if not workspace_dir or not os.path.isdir(workspace_dir):
        return []
    found = {}  # type: Dict[str, Tuple[Tuple[int, ...], str]]
    for entry in sorted(os.listdir(workspace_dir)):
        dist_dir = os.path.join(workspace_dir, entry, "dist")
        if not os.path.isdir(dist_dir):
            continue
        for dp, _, fnames in os.walk(dist_dir):
            for fn in sorted(fnames):
                if not fn.endswith(".deb"):
                    continue
                full = os.path.join(dp, fn)
                pkg = fn.split("_", 1)[0]
                ver_t = _parse_ver_tuple(fn)
                prev = found.get(pkg)
                if prev is None or ver_t >= prev[0]:
                    found[pkg] = (ver_t, full)
    return [found[k][1] for k in sorted(found.keys())]


def plan_selection(
    catalog,
    preset="",
    apps=None,
    skip=None,
    armath=False,
    root_dir="/",
    offline_dir="",
    baked=None,
    embedded_debs=None,
    force_online=False,
):
    # type: (Dict[str, object], str, Optional[Sequence[str]], Optional[Sequence[str]], bool, str, str, Optional[Dict[str, object]], Optional[Dict[str, Dict[str, object]]], bool) -> Dict[str, object]
    """Compute a strictly ordered Layer 0 -> Layer 1 -> Layer 2 install plan with provenance diff & Layer 0 warnings."""
    apps_by_id = catalog["apps_by_id"]  # type: ignore
    presets = catalog["presets"]  # type: ignore
    baked_dict = baked if isinstance(baked, dict) else {}
    used_baked = False

    explicit_preset = "armath" if armath else (preset or "").strip().lower()
    if apps:
        raw_ids = [str(a).strip().lower() for a in apps if str(a).strip()]
        base_preset = explicit_preset or str(baked_dict.get("base_preset") or "default")
    elif explicit_preset:
        if explicit_preset not in presets:
            raise ValueError("Unknown preset '{}'. Available presets: {}".format(explicit_preset, ", ".join(sorted(presets.keys()))))
        raw_ids = list(presets[explicit_preset]["apps"])
        base_preset = explicit_preset
    elif baked_dict.get("crafted") and baked_dict.get("selected_apps"):
        raw_ids = [str(a).strip().lower() for a in baked_dict["selected_apps"]]  # type: ignore
        base_preset = str(baked_dict.get("base_preset") or "default")
        used_baked = True
    else:
        base_preset = "default"
        raw_ids = list(presets["default"]["apps"])

    skip_set = {str(s).strip().lower() for s in (skip or ()) if str(s).strip()}
    selected_ids = []  # type: List[str]
    unknown = []  # type: List[str]
    for aid in raw_ids:
        if aid in skip_set:
            continue
        if aid not in apps_by_id:
            unknown.append(aid)
            continue
        if aid not in selected_ids:
            selected_ids.append(aid)

    if unknown:
        raise ValueError("Unknown tool(s): {}. Run `peergear list` to see available tools.".format(", ".join(unknown)))

    ordered_apps = sorted(
        (apps_by_id[aid] for aid in selected_ids),
        key=lambda a: (int(a["layer"]), int(a["priority"]), str(a["id"])),
    )

    installed_map = inspect_installed_apps(catalog, root_dir=root_dir)
    warnings = []  # type: List[str]
    for app in catalog["apps"]:  # type: ignore
        aid = str(app["id"])
        if int(app["layer"]) == 0 and aid not in selected_ids and not installed_map[aid]["installed"]:
            w = str(app.get("uncheck_warning") or "Layer 0 foundation tool `{}` is unchecked.".format(aid))
            warnings.append(w)

    edebs = embedded_debs if (isinstance(embedded_debs, dict) and embedded_debs and not force_online) else {}
    if offline_dir and not force_online:
        mode = "offline"
    elif edebs:
        mode = "embedded-offline"
    else:
        mode = "online"

    steps = []  # type: List[Dict[str, object]]
    missing_offline = []  # type: List[str]
    for app in ordered_apps:
        aid = str(app["id"])
        pkg = str(app["package"])
        deb_path = find_offline_deb_for_app(app, offline_dir=offline_dir) if mode == "offline" else ""
        has_embedded = pkg in edebs
        if mode == "offline" and not deb_path:
            missing_offline.append(aid)
        elif mode == "embedded-offline" and not has_embedded:
            missing_offline.append(aid)
        steps.append(
            {
                "id": aid,
                "package": pkg,
                "name": str(app["name"]),
                "layer": int(app["layer"]),
                "layer_label": LAYERS.get(int(app["layer"]), "Optional"),
                "already_installed": bool(installed_map[aid]["installed"]),
                "installed_version": str(installed_map[aid]["version"]),
                "offline_deb": deb_path,
                "embedded_deb": bool(has_embedded and mode == "embedded-offline"),
                "embedded_filename": str(edebs[pkg].get("filename", "")) if has_embedded else "",
                "bootstrap_cmd": list(app.get("bootstrap_cmd", [])),
            }
        )

    provenance = compute_preset_diff(catalog, base_preset, [s["id"] for s in steps])
    return {
        "ok": True,
        "preset": base_preset,
        "used_baked_defaults": used_baked,
        "provenance": provenance,
        "pack_name": str(catalog.get("pack_name", "")),
        "repo_url": str(catalog.get("repo_url", DEFAULT_REPO_URL)),
        "mode": mode,
        "offline_dir": os.path.abspath(offline_dir) if offline_dir else "",
        "selected": [s["id"] for s in steps],
        "steps": steps,
        "warnings": warnings,
        "missing_offline_debs": missing_offline,
    }
