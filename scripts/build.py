#!/usr/bin/env python3
"""Build CLI (.sh), portable GUI (.desktop), AND native Debian/Ubuntu (.deb) releases into dist/v<VERSION>/.

Shares `peergear.craft` renderers so `scripts/build.py` and `peergear craft` produce identical,
SHA-256-verified, zero-duplication single-file bundles.

Python 3.6.9+ stdlib only; zero pip; zero PYTHONPATH; pure Unix LF.
"""

import argparse
import gzip
import hashlib
import io
import os
import subprocess
import sys
import tarfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
SRC_DIR = os.path.join(REPO_ROOT, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from peergear.craft import (  # noqa: E402
    APP_NAME,
    DESKTOP_PREFIX,
    collect_runtime_sources,
    render_cli_bundle,
    render_desktop_bundle,
)
from peergear.i18n import render_menu_desktop_entry  # noqa: E402
from peergear.tui import bash_completion_script  # noqa: E402


def read_version():
    # type: () -> str
    with open(os.path.join(REPO_ROOT, "VERSION"), "r", encoding="utf-8") as fh:
        ver = fh.read().strip()
    if not ver:
        raise SystemExit("ERROR: VERSION file is empty.")
    return ver


def _git(args):
    # type: (list) -> str
    try:
        proc = subprocess.run(
            ["git", "-C", REPO_ROOT] + args,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            universal_newlines=True,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return proc.stdout.strip() if proc.returncode == 0 else ""


def detect_build_id(version):
    # type: (str) -> str
    sha = _git(["rev-parse", "--short", "HEAD"])
    if not sha:
        return "{}+local".format(version)
    dirty = _git(["status", "--porcelain", "--", "src", "VERSION"])
    return "{}+git.{}{}".format(version, sha, ".dirty" if dirty else "")


def _extract_desktop_exec_code(desktop_path):
    # type: (str) -> str
    with open(desktop_path, "r", encoding="utf-8") as fh:
        for line in fh:
            if line.startswith("Exec="):
                start = line.index('"') + 1
                end = line.rindex('"')
                return line[start:end]
    raise RuntimeError("Missing Exec= line in " + desktop_path)


def _make_repro_targz(entries):
    # type: (list) -> bytes
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w", format=tarfile.GNU_FORMAT) as tf:
            seen_dirs = set()
            for arcname, payload, mode in entries:
                parts = arcname.strip("./").split("/")
                for depth in range(len(parts)):
                    dpath = "./" if depth == 0 else "./" + "/".join(parts[:depth]) + "/"
                    if dpath not in seen_dirs:
                        seen_dirs.add(dpath)
                        dinfo = tarfile.TarInfo(name=dpath)
                        dinfo.type = tarfile.DIRTYPE
                        dinfo.mode = 0o755
                        dinfo.uid = 0
                        dinfo.gid = 0
                        dinfo.uname = "root"
                        dinfo.gname = "root"
                        dinfo.mtime = 0
                        tf.addfile(dinfo)
                if payload is not None:
                    info = tarfile.TarInfo(name=arcname)
                    info.size = len(payload)
                    info.mode = mode
                    info.uid = 0
                    info.gid = 0
                    info.uname = "root"
                    info.gname = "root"
                    info.mtime = 0
                    tf.addfile(info, io.BytesIO(payload))
    return buf.getvalue()


def _ar_member(name, payload):
    # type: (str, bytes) -> bytes
    hdr = "{:<16}{:<12}{:<6}{:<6}{:<8}{:<10}`\n".format(name, 0, 0, 0, 100644, len(payload)).encode("ascii")
    pad = b"\n" if (len(payload) % 2 == 1) else b""
    return hdr + payload + pad


def render_deb_bytes(version, cli_text):
    # type: (str, str) -> bytes
    cli_bytes = cli_text.encode("ascii")
    desktop_bytes = render_menu_desktop_entry(version, exec_path="/usr/bin/" + APP_NAME).encode("utf-8")
    comp_bytes = bash_completion_script().encode("utf-8")

    data_entries = [
        ("./usr/bin/" + APP_NAME, cli_bytes, 0o755),
        ("./usr/share/applications/{}.desktop".format(APP_NAME), desktop_bytes, 0o644),
        ("./usr/share/bash-completion/completions/" + APP_NAME, comp_bytes, 0o644),
    ]
    data_tgz = _make_repro_targz(data_entries)
    installed_kb = max(1, (len(cli_bytes) + len(desktop_bytes) + len(comp_bytes) + 1023) // 1024)

    control_txt = (
        "Package: {pkg}\n"
        "Version: {ver}\n"
        "Section: admin\n"
        "Priority: optional\n"
        "Architecture: all\n"
        "Installed-Size: {kb}\n"
        "Maintainer: Artur Frangian <noreply@localhost>\n"
        "Depends: python3 (>= 3.6)\n"
        "Description: Unified Linux suite installer, 1-file crafter & GitHub Pages APT builder\n"
        " Zero-dependency open-source suite installer managing 3 layers of Linux lab\n"
        " tools (https-time-sync, apt-repo-guard, peergrid over Wi-Fi & Ethernet,\n"
        " remote-browser, sharewifi, routermate) with built-in --armath preset,\n"
        " self-contained 1-file custom crafting (`peergear craft`), honest preset\n"
        " provenance diffs & 1-click reset, pure-stdlib GitHub Pages APT repository\n"
        " generator, and a trilingual (EN/RU/HY) desktop GUI.\n"
    ).format(pkg=APP_NAME, ver=version, kb=installed_kb).encode("utf-8")

    postinst = (
        "#!/bin/sh\n"
        "set -e\n"
        "if command -v update-desktop-database >/dev/null 2>&1; then\n"
        "    update-desktop-database -q /usr/share/applications 2>/dev/null || true\n"
        "fi\n"
        "exit 0\n"
    ).encode("ascii")

    control_tgz = _make_repro_targz(
        [
            ("./control", control_txt, 0o644),
            ("./postinst", postinst, 0o755),
            ("./postrm", postinst, 0o755),
        ]
    )
    return b"!<arch>\n" + _ar_member("debian-binary", b"2.0\n") + _ar_member("control.tar.gz", control_tgz) + _ar_member("data.tar.gz", data_tgz)


def verify_deb_archive(deb_path, expected_pkg, expected_ver):
    # type: (str, str, str) -> None
    with open(deb_path, "rb") as fh:
        raw = fh.read()
    if not raw.startswith(b"!<arch>\n"):
        raise SystemExit("ERROR: {} is not a valid ar/.deb archive.".format(deb_path))
    pos = 8
    members = {}
    while pos < len(raw):
        hdr = raw[pos:pos + 60]
        if len(hdr) < 60 or not hdr.endswith(b"`\n"):
            raise SystemExit("ERROR: Corrupt ar header in {}.".format(deb_path))
        name = hdr[:16].decode("ascii").strip().rstrip("/")
        size = int(hdr[48:58].decode("ascii").strip())
        pos += 60
        members[name] = raw[pos:pos + size]
        pos += size + (size % 2)
    if members.get("debian-binary") != b"2.0\n" or "control.tar.gz" not in members or "data.tar.gz" not in members:
        raise SystemExit("ERROR: Missing required .deb members in {}.".format(deb_path))
    with tarfile.open(fileobj=io.BytesIO(members["control.tar.gz"]), mode="r:gz") as ctf:
        ctrl = ctf.extractfile("./control").read().decode("utf-8")
        if "Package: " + expected_pkg not in ctrl or "Version: " + expected_ver not in ctrl:
            raise SystemExit("ERROR: .deb control metadata mismatch in {}.".format(deb_path))
    with tarfile.open(fileobj=io.BytesIO(members["data.tar.gz"]), mode="r:gz") as dtf:
        names = set(dtf.getnames())
        for req in ("./usr/bin/" + expected_pkg, "./usr/share/applications/{}.desktop".format(expected_pkg)):
            if req not in names:
                raise SystemExit("ERROR: Missing {} inside {}.".format(req, deb_path))


def build(out_base=None, build_id=None, verify=True, quiet=False, include_desktop=True, include_deb=True):
    # type: (str, str, bool, bool, bool, bool) -> str
    version = read_version()
    build_id = build_id or detect_build_id(version)
    out_dir = os.path.join(out_base or os.path.join(REPO_ROOT, "dist"), "v" + version)
    os.makedirs(out_dir, exist_ok=True)
    files = collect_runtime_sources(repo_root=REPO_ROOT)

    out_path = os.path.join(out_dir, "{}-v{}.sh".format(APP_NAME, version))
    cli_text = render_cli_bundle(version, build_id, files, filename=os.path.basename(out_path))
    tmp_path = out_path + ".partial"
    with open(tmp_path, "w", encoding="ascii", newline="\n") as fh:
        fh.write(cli_text)
    os.chmod(tmp_path, 0o755)
    os.replace(tmp_path, out_path)

    if verify:
        proc = subprocess.run(
            [sys.executable, "-B", out_path, "--version"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            universal_newlines=True,
            timeout=60,
        )
        expected = "{} {}".format(APP_NAME, version)
        if proc.returncode != 0 or proc.stdout.strip() != expected:
            raise SystemExit("ERROR: Built CLI failed self-test (expected '{}', got rc={} '{}').".format(expected, proc.returncode, proc.stdout.strip()))
        proc_ins = subprocess.run(
            [sys.executable, "-B", out_path, "inspect", "--json"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            universal_newlines=True,
            timeout=60,
        )
        if proc_ins.returncode != 0 or '"ok": true' not in proc_ins.stdout:
            raise SystemExit("ERROR: Built CLI failed `inspect` self-test (rc={} '{}').".format(proc_ins.returncode, proc_ins.stdout.strip()))

    desktop_path = None
    if include_desktop:
        desktop_path = os.path.join(out_dir, "{}-v{}.desktop".format(DESKTOP_PREFIX, version))
        desktop_text = render_desktop_bundle(version, build_id, cli_text, gui_fname=os.path.basename(desktop_path))
        tmp_desk = desktop_path + ".partial"
        with open(tmp_desk, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(desktop_text)
        os.chmod(tmp_desk, 0o755)
        os.replace(tmp_desk, desktop_path)

        if verify:
            code = _extract_desktop_exec_code(desktop_path)
            proc_d = subprocess.run(
                [sys.executable, "-B", "-c", code, desktop_path, "--self-test"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                universal_newlines=True,
                timeout=60,
            )
            expected_d = "{} desktop {} langs=en,ru,hy".format(APP_NAME, version)
            if proc_d.returncode != 0 or proc_d.stdout.strip() != expected_d:
                raise SystemExit("ERROR: Built .desktop failed self-test (expected '{}', got rc={} '{}').".format(expected_d, proc_d.returncode, proc_d.stdout.strip()))

    deb_path = None
    if include_deb:
        deb_path = os.path.join(out_dir, "{}_{}_all.deb".format(APP_NAME, version))
        deb_bytes = render_deb_bytes(version, cli_text)
        tmp_deb = deb_path + ".partial"
        with open(tmp_deb, "wb") as fh:
            fh.write(deb_bytes)
        os.chmod(tmp_deb, 0o644)
        os.replace(tmp_deb, deb_path)
        if verify:
            verify_deb_archive(deb_path, APP_NAME, version)

    if not quiet:
        with open(out_path, "rb") as fh:
            cli_sha = hashlib.sha256(fh.read()).hexdigest()
        print("Built CLI     : {} ({} bytes, build {})".format(out_path, os.path.getsize(out_path), build_id))
        print("  SHA-256     : {}".format(cli_sha))
        if desktop_path:
            with open(desktop_path, "rb") as fh:
                desk_sha = hashlib.sha256(fh.read()).hexdigest()
            print("Built Desktop : {} ({} bytes, EN/RU/HY, 0755)".format(desktop_path, os.path.getsize(desktop_path)))
            print("  SHA-256     : {}".format(desk_sha))
        if deb_path:
            with open(deb_path, "rb") as fh:
                deb_sha = hashlib.sha256(fh.read()).hexdigest()
            print("Built .deb    : {} ({} bytes, arch=all, zero trust prompt)".format(deb_path, os.path.getsize(deb_path)))
            print("  SHA-256     : {}".format(deb_sha))
        if verify:
            print("Self-tests passed for CLI, .desktop, and .deb releases.")
    return out_path


def main(argv=None):
    # type: (list) -> int
    parser = argparse.ArgumentParser(prog="build.py", description="Build CLI (.sh), GUI (.desktop), and Debian (.deb) releases.")
    parser.add_argument("--out-dir", default=None)
    parser.add_argument("--build-id", default=None)
    parser.add_argument("--cli-only", action="store_true")
    parser.add_argument("--no-deb", action="store_true")
    parser.add_argument("--no-verify", action="store_true")
    parser.add_argument("-q", "--quiet", action="store_true")
    args = parser.parse_args(argv)
    build(
        out_base=args.out_dir,
        build_id=args.build_id,
        verify=not args.no_verify,
        quiet=args.quiet,
        include_desktop=not args.cli_only,
        include_deb=(not args.cli_only) and (not args.no_deb),
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
