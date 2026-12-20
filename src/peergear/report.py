"""Privacy-sanitized 'Something didn't work?' diagnostic report builder for PeerGear.

- Always works 100% offline (`~/.local/share/peergear/reports/`, permissions `0600`).
- Automatically strips GPG private keys, SSH/TLS private keys, passwords, passphrases,
  tokens, cookies, and Authorization headers to `[REDACTED]`.
- Opt-in pre-filled GitHub Issue link (never phones home automatically).
"""

import os
import platform
import re
import sys
import urllib.parse
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

from . import __version__

GITHUB_REPO_ISSUES_URL = "https://github.com/ArthurFrangyan/peergear/issues/new"

_SECRET_PATTERNS = (
    (re.compile(r"-----BEGIN PGP PRIVATE KEY BLOCK-----[\s\S]*?-----END PGP PRIVATE KEY BLOCK-----"), "[REDACTED_PRIVATE_KEY]"),
    (re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"), "[REDACTED_PRIVATE_KEY]"),
    (
        re.compile(
            r"(?im)^(\s*\"?(?:password|passwd|passphrase|gpg_passphrase|psk|cookie|set-cookie|secret|token|api_key|gh_token|github_token)\"?\s*[:=]\s*).*$"
        ),
        r"\1[REDACTED]",
    ),
    (re.compile(r"(?i)(Authorization\s*:\s*\S+\s+)(\S+)"), r"\1[REDACTED]"),
    (re.compile(r"(?i)(--(?:password|passwd|passphrase|token|secret|key)\s+)(\S+)"), r"\1[REDACTED]"),
    (
        re.compile(
            r"(?i)(\b(?:password|passwd|passphrase|gpg_passphrase|psk|secret|token|api_key|gh_token|github_token)\"?\s*[:=]\s*)(?:\"[^\"]*\"|'[^']*'|[^\s&'\",}]+)"
        ),
        r"\1[REDACTED]",
    ),
)


def sanitize_text(text):
    # type: (str) -> str
    out = str(text or "")
    for pat, repl in _SECRET_PATTERNS:
        out = pat.sub(repl, out)
    return out


def _read_os_pretty(root_dir="/"):
    # type: (str) -> str
    p = os.path.join(root_dir, "etc", "os-release")
    if os.path.isfile(p):
        try:
            with open(p, "r", encoding="utf-8", errors="replace") as fh:
                for ln in fh:
                    if ln.startswith("PRETTY_NAME="):
                        return ln.split("=", 1)[1].strip().strip('"')
        except OSError:
            pass
    return "{} {}".format(platform.system(), platform.release()).strip()


def build_diagnostic_report(doctor_data, user_note="", root_dir="/"):
    # type: (Dict[str, object], str, str) -> Tuple[str, str]
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    repo = doctor_data.get("apt_repo", {})  # type: ignore
    checks = doctor_data.get("checks", [])  # type: ignore
    installed = doctor_data.get("installed", {})  # type: ignore

    lines = [
        "# PeerGear Diagnostic Report (v{})".format(__version__),
        "",
        "- **Generated:** {}".format(now_str),
        "- **OS:** {} ({}, Python {})".format(_read_os_pretty(root_dir), platform.machine(), sys.version.split()[0]),
        "- **APT Repo Configured:** {} (`{}`)".format("yes" if repo.get("configured") else "no", repo.get("source_line") or "none"),
        "- **Offline USB Pack Detected:** `{}`".format(doctor_data.get("offline_dir") or "none"),
        "- **Custom Pack Loaded:** `{}`".format(doctor_data.get("pack_name") or "default built-in"),
        "",
        "## Installed Tools",
    ]  # type: List[str]

    for aid, info in sorted(installed.items()):
        st = "installed ({}, v{})".format(info.get("source"), info.get("version") or "?") if info.get("installed") else "not installed"
        lines.append("- `{}`: {}".format(aid, st))

    lines.append("")
    lines.append("## Checks")
    for chk in checks:
        lines.append("- `[{}]` **{}**: {}".format(chk.get("status"), chk.get("name"), chk.get("detail")))

    if user_note and user_note.strip():
        lines.append("")
        lines.append("## User Note")
        lines.append(user_note.strip())

    lines.append("")
    lines.append("_All GPG/SSH private keys, passwords, passphrases, cookies, and GitHub tokens are automatically redacted._")

    report_md = sanitize_text("\n".join(lines) + "\n")
    title = "PeerGear v{} diagnostic report".format(__version__)
    issue_url = "{}?{}".format(
        GITHUB_REPO_ISSUES_URL,
        urllib.parse.urlencode({"title": title, "body": report_md[:3500]}),
    )
    return report_md, issue_url


def save_diagnostic_report(report_md, report_dir=None, prefix="peergear-report"):
    # type: (str, Optional[str], str) -> str
    target_dir = report_dir or os.path.join(os.path.expanduser("~"), ".local", "share", "peergear", "reports")
    os.makedirs(target_dir, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    out_path = os.path.join(target_dir, "{}-{}.md".format(prefix, stamp))
    clean = sanitize_text(report_md)
    with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(clean)
    try:
        os.chmod(out_path, 0o600)
    except OSError:
        pass
    return out_path
