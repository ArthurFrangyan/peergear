"""Pure-stdlib GitHub Pages Signed APT Repository Builder & Offline USB Pack Builder.

Zero `dpkg-scanpackages` dependency — parses `.deb` ar/tar archives directly in Python 3.6.9+ stdlib
so repositories and classroom USB sticks can be built identically on Linux, macOS, or Windows!
"""

import email.utils
import gzip
import hashlib
import html
import io
import json
import os
import shutil
import subprocess
import tarfile
from typing import Dict, List, Optional, Sequence, Tuple

from . import __version__
from .catalog import DEFAULT_REPO_URL, find_latest_workspace_debs

APT_ARCHES = ("all", "amd64", "armhf", "arm64")


def _extract_ar_members(raw_bytes):
    # type: (bytes) -> Dict[str, bytes]
    if not raw_bytes.startswith(b"!<arch>\n"):
        raise ValueError("Not a valid Debian .deb / ar archive (missing !<arch> header).")
    pos = 8
    members = {}  # type: Dict[str, bytes]
    while pos < len(raw_bytes):
        hdr = raw_bytes[pos:pos + 60]
        if len(hdr) < 60 or not hdr.endswith(b"`\n"):
            raise ValueError("Corrupt ar member header inside .deb archive.")
        name = hdr[:16].decode("ascii", errors="replace").strip().rstrip("/")
        size = int(hdr[48:58].decode("ascii").strip())
        pos += 60
        members[name] = raw_bytes[pos:pos + size]
        pos += size + (size % 2)
    return members


def parse_deb_metadata(deb_path):
    # type: (str) -> Dict[str, object]
    """Parse `./control` metadata and compute Size/MD5/SHA1/SHA256 for a `.deb` archive."""
    with open(deb_path, "rb") as fh:
        raw = fh.read()
    members = _extract_ar_members(raw)
    ctrl_member = None
    for cand in ("control.tar.gz", "control.tar.xz", "control.tar"):
        if cand in members:
            ctrl_member = members[cand]
            break
    if ctrl_member is None:
        raise ValueError("Missing control.tar.* inside {}".format(deb_path))

    control_text = ""
    with tarfile.open(fileobj=io.BytesIO(ctrl_member), mode="r:*") as tf:
        for name in ("./control", "control"):
            try:
                fobj = tf.extractfile(name)
                if fobj is not None:
                    control_text = fobj.read().decode("utf-8", errors="replace")
                    break
            except KeyError:
                continue
    if not control_text.strip():
        raise ValueError("Missing ./control file inside {}".format(deb_path))

    fields = {}  # type: Dict[str, str]
    cur_key = ""
    cleaned_lines = []  # type: List[str]
    for ln in control_text.replace("\r\n", "\n").splitlines():
        if not ln.strip():
            continue
        cleaned_lines.append(ln)
        if ln[0] in (" ", "\t") and cur_key:
            fields[cur_key] = fields[cur_key] + "\n" + ln
        elif ":" in ln:
            k, v = ln.split(":", 1)
            cur_key = k.strip()
            fields[cur_key] = v.strip()

    pkg = fields.get("Package", "").strip()
    ver = fields.get("Version", "").strip()
    arch = fields.get("Architecture", "all").strip() or "all"
    if not pkg or not ver:
        raise ValueError("Missing Package or Version in control file of {}".format(deb_path))

    return {
        "path": os.path.abspath(deb_path),
        "basename": os.path.basename(deb_path),
        "package": pkg,
        "version": ver,
        "architecture": arch,
        "description": fields.get("Description", "").splitlines()[0] if fields.get("Description") else "",
        "control_lines": cleaned_lines,
        "size": len(raw),
        "md5": hashlib.md5(raw).hexdigest(),
        "sha1": hashlib.sha1(raw).hexdigest(),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }


def _pool_rel_path(meta):
    # type: (Dict[str, object]) -> str
    pkg = str(meta["package"])
    prefix = pkg[:4] if pkg.startswith("lib") and len(pkg) > 3 else pkg[0]
    return "pool/main/{}/{}/{}".format(prefix, pkg, meta["basename"])


def _render_packages_stanza(meta, pool_rel):
    # type: (Dict[str, object], str) -> str
    lines = [ln for ln in meta["control_lines"] if not ln.startswith(("Filename:", "Size:", "MD5sum:", "SHA1:", "SHA256:"))]  # type: ignore
    lines.append("Filename: {}".format(pool_rel))
    lines.append("Size: {}".format(meta["size"]))
    lines.append("MD5sum: {}".format(meta["md5"]))
    lines.append("SHA1: {}".format(meta["sha1"]))
    lines.append("SHA256: {}".format(meta["sha256"]))
    return "\n".join(lines) + "\n"


def _write_gzip_repro(path, data_bytes):
    # type: (str, bytes) -> bytes
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, mtime=0) as gz:
        gz.write(data_bytes)
    out = buf.getvalue()
    with open(path, "wb") as fh:
        fh.write(out)
    return out


def _render_index_html(records, repo_url, signed):
    # type: (List[Dict[str, object]], str, bool) -> str
    rows = []  # type: List[str]
    for r in records:
        rows.append(
            "<tr><td><code>{}</code></td><td><code>{}</code></td><td><code>{}</code></td><td>{}</td><td><a href=\"{}\">Download .deb</a></td></tr>".format(
                html.escape(str(r["package"])),
                html.escape(str(r["version"])),
                html.escape(str(r["architecture"])),
                html.escape(str(r["description"])),
                html.escape(str(r["pool_rel"])),
            )
        )
    key_step = (
        "curl -fsSL {url}/peergear-archive-keyring.gpg | sudo tee /usr/share/keyrings/peergear-archive-keyring.gpg >/dev/null\n"
        'echo "deb [signed-by=/usr/share/keyrings/peergear-archive-keyring.gpg] {url} stable main" | sudo tee /etc/apt/sources.list.d/peergear.list >/dev/null\n'
        "sudo apt-get update\n"
        "sudo apt-get install -y peergrid routermate"
    ).format(url=repo_url.rstrip("/"))
    status_badge = "GPG-signed (InRelease + Release.gpg)" if signed else "Unsigned preview (run with --gpg-key to sign for production APT)"
    return (
        "<!doctype html>\n"
        "<html lang=\"en\">\n"
        "<head>\n"
        "  <meta charset=\"utf-8\">\n"
        "  <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
        "  <title>PeerGear APT Repository</title>\n"
        "  <style>body{font-family:system-ui,-apple-system,sans-serif;max-width:900px;margin:2rem auto;padding:0 1rem;line-height:1.5;color:#1f2937}"
        "pre{background:#111827;color:#f9fafb;padding:1rem;border-radius:8px;overflow-x:auto}"
        "table{width:100%;border-collapse:collapse;margin-top:1rem}th,td{border:1px solid #d1d5db;padding:0.5rem;text-align:left}"
        "th{background:#f3f4f6}.badge{display:inline-block;padding:0.2rem 0.6rem;border-radius:999px;background:#e0f2fe;color:#0369a1;font-size:0.85rem}</style>\n"
        "</head>\n"
        "<body>\n"
        "  <h1>PeerGear HTTPS APT Repository</h1>\n"
        "  <p><span class=\"badge\">" + html.escape(status_badge) + "</span></p>\n"
        "  <p>Zero-dependency open-source Linux utilities for Ubuntu (18.04+) and Raspberry Pi OS (Buster+), hosted over HTTPS (works even behind HTTP-blocking school filters).</p>\n"
        "  <h2>Quick Install on Ubuntu / Raspberry Pi</h2>\n"
        "  <pre><code>" + html.escape(key_step) + "</code></pre>\n"
        "  <h2>Published Packages (" + str(len(records)) + ")</h2>\n"
        "  <table><thead><tr><th>Package</th><th>Version</th><th>Arch</th><th>Description</th><th>File</th></tr></thead><tbody>\n"
        + "\n".join(rows)
        + "\n  </tbody></table>\n"
        "  <p><small>Generated by PeerGear v" + html.escape(__version__) + " (MIT License).</small></p>\n"
        "</body>\n"
        "</html>\n"
    )


def build_apt_repo(
    deb_paths,
    out_dir,
    repo_url=DEFAULT_REPO_URL,
    gpg_key="",
    origin="PeerGear",
    label="PeerGear",
    suite="stable",
    runner=None,
):
    # type: (Sequence[str], str, str, str, str, str, str, Optional[object]) -> Dict[str, object]
    """Build a complete, standards-compliant Debian/Ubuntu HTTPS APT repository ready for GitHub Pages."""
    if not deb_paths:
        raise ValueError("No `.deb` files provided to build APT repository.")

    out_abs = os.path.abspath(out_dir)
    os.makedirs(out_abs, exist_ok=True)

    records = []  # type: List[Dict[str, object]]
    for p in sorted(deb_paths):
        meta = parse_deb_metadata(p)
        pool_rel = _pool_rel_path(meta)
        dest = os.path.join(out_abs, *pool_rel.split("/"))
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copy2(p, dest)
        meta["pool_rel"] = pool_rel
        records.append(meta)

    suite_dir = os.path.join(out_abs, "dists", suite)
    release_entries = []  # type: List[Tuple[str, bytes]]

    for arch in APT_ARCHES:
        bdir = os.path.join(suite_dir, "main", "binary-" + arch)
        os.makedirs(bdir, exist_ok=True)
        stanzas = []  # type: List[str]
        for r in records:
            r_arch = str(r["architecture"])
            if r_arch == "all" or r_arch == arch:
                stanzas.append(_render_packages_stanza(r, str(r["pool_rel"])))
        pkg_text = ("\n".join(stanzas) + ("\n" if stanzas else "")).encode("utf-8")
        pkg_path = os.path.join(bdir, "Packages")
        with open(pkg_path, "wb") as fh:
            fh.write(pkg_text)
        gz_bytes = _write_gzip_repro(os.path.join(bdir, "Packages.gz"), pkg_text)
        release_entries.append(("main/binary-{}/Packages".format(arch), pkg_text))
        release_entries.append(("main/binary-{}/Packages.gz".format(arch), gz_bytes))

    date_hdr = email.utils.formatdate(usegmt=True)
    rel_lines = [
        "Origin: {}".format(origin),
        "Label: {}".format(label),
        "Suite: {}".format(suite),
        "Codename: {}".format(suite),
        "Date: {}".format(date_hdr),
        "Architectures: {}".format(" ".join(APT_ARCHES)),
        "Components: main",
        "Description: PeerGear open-source Linux lab & peer utility repository",
        "MD5Sum:",
    ]
    for rel_name, payload in release_entries:
        rel_lines.append(" {} {:>16} {}".format(hashlib.md5(payload).hexdigest(), len(payload), rel_name))
    rel_lines.append("SHA1:")
    for rel_name, payload in release_entries:
        rel_lines.append(" {} {:>16} {}".format(hashlib.sha1(payload).hexdigest(), len(payload), rel_name))
    rel_lines.append("SHA256:")
    for rel_name, payload in release_entries:
        rel_lines.append(" {} {:>16} {}".format(hashlib.sha256(payload).hexdigest(), len(payload), rel_name))

    release_path = os.path.join(suite_dir, "Release")
    with open(release_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(rel_lines) + "\n")

    signed = False
    sign_note = "Unsigned preview (pass `--gpg-key <KEY_ID>` to generate InRelease, Release.gpg, and keyring)."
    if gpg_key and gpg_key.strip():
        key_id = gpg_key.strip()
        gpg_bin = shutil.which("gpg")
        if not gpg_bin and runner is None:
            raise RuntimeError("`gpg` is required for signing when `--gpg-key` is specified.")

        def _run_gpg(args):
            if runner is not None:
                return runner(args)  # type: ignore
            proc = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=30)
            return proc.returncode, proc.stdout, proc.stderr

        gpg_exe = gpg_bin or "gpg"
        rel_gpg = os.path.join(suite_dir, "Release.gpg")
        inrelease = os.path.join(suite_dir, "InRelease")
        key_asc = os.path.join(out_abs, "KEY.asc")
        keyring_gpg = os.path.join(out_abs, "peergear-archive-keyring.gpg")

        for cmd in (
            [gpg_exe, "--batch", "--yes", "--digest-algo", "SHA256", "--local-user", key_id, "-abs", "-o", rel_gpg, release_path],
            [gpg_exe, "--batch", "--yes", "--digest-algo", "SHA256", "--local-user", key_id, "--clearsign", "-o", inrelease, release_path],
            [gpg_exe, "--batch", "--yes", "--armor", "--export", "--output", key_asc, key_id],
            [gpg_exe, "--batch", "--yes", "--export", "--output", keyring_gpg, key_id],
        ):
            rc, _out, err = _run_gpg(cmd)
            if rc != 0:
                raise RuntimeError("GPG command failed ({}): {}".format(" ".join(cmd), err.strip()))
        signed = True
        sign_note = "Signed with GPG key `{}` (created InRelease, Release.gpg, KEY.asc, peergear-archive-keyring.gpg).".format(key_id)

    with open(os.path.join(out_abs, ".nojekyll"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("")
    with open(os.path.join(out_abs, "index.html"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(_render_index_html(records, repo_url=repo_url, signed=signed))

    return {
        "ok": True,
        "out_dir": out_abs,
        "repo_url": repo_url,
        "suite": suite,
        "signed": signed,
        "sign_note": sign_note,
        "packages": [{"package": r["package"], "version": r["version"], "architecture": r["architecture"], "pool_rel": r["pool_rel"], "sha256": r["sha256"]} for r in records],
    }


def build_usb_pack(
    out_dir,
    workspace_dir="",
    deb_paths=None,
    pack_json_path="",
    include_peergear_dist="",
):
    # type: (str, str, Optional[Sequence[str]], str, str) -> Dict[str, object]
    """Assemble a self-contained, zero-internet classroom USB stick folder."""
    debs = list(deb_paths or [])
    if workspace_dir:
        for found in find_latest_workspace_debs(workspace_dir):
            if found not in debs:
                debs.append(found)
    if not debs:
        raise ValueError("No `.deb` packages found. Pass `--from-workspace <dir>` or `--deb <file.deb>`.")

    out_abs = os.path.abspath(out_dir)
    pkg_dir = os.path.join(out_abs, "packages")
    os.makedirs(pkg_dir, exist_ok=True)

    manifest_pkgs = []  # type: List[Dict[str, object]]
    for p in sorted(debs):
        meta = parse_deb_metadata(p)
        dst = os.path.join(pkg_dir, str(meta["basename"]))
        shutil.copy2(p, dst)
        manifest_pkgs.append(
            {
                "package": meta["package"],
                "version": meta["version"],
                "architecture": meta["architecture"],
                "filename": "packages/" + str(meta["basename"]),
                "size": meta["size"],
                "sha256": meta["sha256"],
            }
        )

    copied_launchers = []  # type: List[str]
    if include_peergear_dist and os.path.isdir(include_peergear_dist):
        for fn in sorted(os.listdir(include_peergear_dist)):
            if fn.endswith((".desktop", ".sh", ".deb")):
                src = os.path.join(include_peergear_dist, fn)
                if os.path.isfile(src):
                    dst = os.path.join(out_abs, fn)
                    shutil.copy2(src, dst)
                    copied_launchers.append(fn)

    copied_pack = ""
    if pack_json_path and os.path.isfile(pack_json_path):
        dst_pack = os.path.join(out_abs, "pack.json")
        shutil.copy2(pack_json_path, dst_pack)
        copied_pack = "pack.json"

    manifest = {
        "peergear_version": __version__,
        "packages": manifest_pkgs,
        "launchers": copied_launchers,
        "pack_file": copied_pack,
    }
    with open(os.path.join(out_abs, "manifest.json"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(manifest, indent=2, sort_keys=True) + "\n")

    readme = (
        "PeerGear Offline USB Pack (v{ver})\n"
        "==================================\n\n"
        "How to install on Ubuntu (18.04+) or Raspberry Pi OS (Buster+) with ZERO internet:\n\n"
        "  Option 1 (Desktop GUI -- English / Russian / Armenian):\n"
        "    Double-click PeerGear-v{ver}.desktop (or peergear_{ver}_all.deb on Ubuntu).\n"
        "    Pick a preset (e.g. Armath Lab, Student Pi, Host PC) or customize checkboxes,\n"
        "    then click 'Install Selected Tools'.\n\n"
        "  Option 2 (Terminal / SSH):\n"
        "    sudo bash peergear-v{ver}.sh install --armath --offline-dir .\n"
        "    sudo bash peergear-v{ver}.sh install --preset client-pi --offline-dir .\n\n"
        "Included .deb packages ({cnt}):\n"
    ).format(ver=__version__, cnt=len(manifest_pkgs))
    for mp in manifest_pkgs:
        readme += "  - {} v{} ({})\n".format(mp["package"], mp["version"], mp["filename"])

    with open(os.path.join(out_abs, "README-OFFLINE-USB.txt"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(readme)

    return {
        "ok": True,
        "out_dir": out_abs,
        "package_count": len(manifest_pkgs),
        "packages": manifest_pkgs,
        "launchers": copied_launchers,
        "pack_file": copied_pack,
    }
