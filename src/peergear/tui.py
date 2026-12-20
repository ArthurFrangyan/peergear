"""Zero-dependency Terminal UI/UX helpers (`RES-036` standard) for peergear."""

import os
import sys
from typing import List

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2
EXIT_PERMISSION = 3
EXIT_INTERRUPT = 130


class Console(object):
    """Standards-compliant TTY console respecting NO_COLOR, TERM=dumb, and ASCII fallback."""

    def __init__(self, color_mode="auto", quiet=False, verbose=False):
        # type: (str, bool, bool) -> None
        self.quiet = bool(quiet)
        self.verbose = bool(verbose)
        self.stdout_tty = bool(hasattr(sys.stdout, "isatty") and sys.stdout.isatty())
        self.stderr_tty = bool(hasattr(sys.stderr, "isatty") and sys.stderr.isatty())
        self.use_color = self._resolve_color(color_mode)
        self.use_unicode = "utf" in (getattr(sys.stdout, "encoding", None) or "").lower()

    def _resolve_color(self, mode):
        # type: (str) -> bool
        if mode == "never" or os.environ.get("NO_COLOR") is not None or os.environ.get("TERM") == "dumb":
            return False
        if mode == "always" or os.environ.get("FORCE_COLOR"):
            return True
        return self.stdout_tty or self.stderr_tty

    def _c(self, code, text):
        # type: (str, str) -> str
        return text if not self.use_color else "\033[{}m{}\033[0m".format(code, text)

    def bold(self, text):
        return self._c("1", text)

    def dim(self, text):
        return self._c("2", text)

    def green(self, text):
        return self._c("32", text)

    def yellow(self, text):
        return self._c("33", text)

    def red(self, text):
        return self._c("31", text)

    def cyan(self, text):
        return self._c("36", text)

    def glyph(self, kind):
        # type: (str) -> str
        if self.use_unicode:
            return {"ok": "✓", "warn": "!", "err": "✗", "hr": "─"}.get(kind, "*")
        return {"ok": "+", "warn": "!", "err": "x", "hr": "-"}.get(kind, "*")

    def out(self, text=""):
        sys.stdout.write(str(text) + "\n")
        sys.stdout.flush()

    def info(self, text=""):
        if not self.quiet:
            sys.stdout.write(str(text) + "\n")
            sys.stdout.flush()

    def warn(self, text):
        sys.stderr.write("{} {}\n".format(self.yellow("[! WARN]"), text))
        sys.stderr.flush()

    def ok(self, text):
        if not self.quiet:
            sys.stdout.write("{} {}\n".format(self.green("[{} OK]".format(self.glyph("ok"))), text))
            sys.stdout.flush()

    def error_card(self, problem, why, fix):
        sys.stderr.write("\n{} {}\n".format(self.red("[{} ERROR]".format(self.glyph("err"))), self.bold(problem)))
        sys.stderr.write("  Why: {}\n".format(why))
        sys.stderr.write("  Fix: {}\n\n".format(self.cyan(fix)))
        sys.stderr.flush()

    def header(self, title, subtitle=""):
        if self.quiet:
            return
        bar = self.glyph("hr") * 60
        sys.stdout.write("\n{}\n{}\n".format(self.cyan(bar), self.bold(title)))
        if subtitle:
            sys.stdout.write("{}\n".format(self.dim(subtitle)))
        sys.stdout.write("{}\n".format(self.cyan(bar)))
        sys.stdout.flush()

    def table(self, headers, rows):
        # type: (List[str], List[List[str]]) -> None
        widths = [len(h) for h in headers]
        for r in rows:
            for i, cell in enumerate(r):
                if i < len(widths):
                    widths[i] = max(widths[i], len(str(cell)))
        fmt = "  ".join("{:<" + str(w) + "}" for w in widths)
        self.out(self.bold(fmt.format(*headers)))
        self.out(self.dim(fmt.format(*("-" * w for w in widths))))
        for r in rows:
            padded = [str(r[i]) if i < len(r) else "" for i in range(len(headers))]
            self.out(fmt.format(*padded))

    def prompt(self, text, default=""):
        suffix = " [{}]: ".format(default) if default else ": "
        try:
            ans = input(text + suffix).strip()
        except EOFError:
            return default
        return ans if ans else default

    def confirm(self, text, default_yes=True, assume_yes=False):
        if assume_yes:
            return True
        hint = "[Y/n]" if default_yes else "[y/N]"
        try:
            ans = input("{} {}: ".format(text, hint)).strip().lower()
        except EOFError:
            return default_yes
        return default_yes if not ans else (ans in ("y", "yes"))


def bash_completion_script():
    # type: () -> str
    return """# Bash completion for peergear
_peergear_complete() {
    local cur cmds
    COMPREPLY=()
    cur="${COMP_WORDS[COMP_CWORD]}"
    cmds="list plan install remove craft inspect repo usb-pack doctor gui install-cli uninstall help completion"

    if [[ ${COMP_CWORD} -eq 1 ]]; then
        COMPREPLY=( $(compgen -W "${cmds} --help --version --no-color --json" -- "${cur}") )
        return 0
    fi
    case "${COMP_WORDS[1]}" in
        list)
            COMPREPLY=( $(compgen -W "--pack --json" -- "${cur}") )
            ;;
        plan|install)
            COMPREPLY=( $(compgen -W "--armath --preset default armath client-pi host-pc router-helper all --apps --skip --offline-dir --online --repo-url --pack --bootstrap --dry-run --yes --json" -- "${cur}") )
            ;;
        remove)
            COMPREPLY=( $(compgen -W "--apps --all --dry-run --yes --json" -- "${cur}") )
            ;;
        craft)
            COMPREPLY=( $(compgen -W "--out --armath --preset default armath client-pi host-pc router-helper all --apps --skip --from-workspace --deb --offline-dir --pack --default-lang en ru hy --bootstrap --repo-url --label --selected-debs-only --force --json" -- "${cur}") )
            ;;
        inspect)
            COMPREPLY=( $(compgen -W "--json" -- "${cur}") )
            ;;
        repo)
            COMPREPLY=( $(compgen -W "status add remove build --from-workspace --deb --out --repo-url --gpg-key --allow-unsigned --dry-run --json" -- "${cur}") )
            ;;
        usb-pack)
            COMPREPLY=( $(compgen -W "--from-workspace --deb --out --pack --dist-dir --json" -- "${cur}") )
            ;;
        doctor)
            COMPREPLY=( $(compgen -W "--report --save-report --offline-dir --pack --json" -- "${cur}") )
            ;;
        completion)
            COMPREPLY=( $(compgen -W "bash" -- "${cur}") )
            ;;
        *)
            COMPREPLY=( $(compgen -W "--help --json --yes --dry-run --no-color --quiet" -- "${cur}") )
            ;;
    esac
}
complete -F _peergear_complete peergear
"""
