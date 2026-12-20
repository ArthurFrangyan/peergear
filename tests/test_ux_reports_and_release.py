"""UX, Python 3.6.9 AST hygiene, i18n parity, secret redaction, CLI, and triple-release tests for peergear."""

import ast
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
SRC_DIR = os.path.join(REPO_ROOT, "src")
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
for _p in (SRC_DIR, SCRIPTS_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import build as release_build  # noqa: E402
from peergear import __version__  # noqa: E402
from peergear import cli as pg_cli  # noqa: E402
from peergear.i18n import DEFAULT_LANG, STRINGS, SUPPORTED_LANGS, normalize_lang, render_menu_desktop_entry  # noqa: E402
from peergear.report import build_diagnostic_report, sanitize_text, save_diagnostic_report  # noqa: E402
from peergear.tui import EXIT_OK, EXIT_PERMISSION, EXIT_USAGE  # noqa: E402


def _capture_cli(argv, stdin_text="", is_tty=False):
    out_buf = io.StringIO()
    err_buf = io.StringIO()
    out_buf.isatty = lambda: is_tty  # type: ignore
    err_buf.isatty = lambda: is_tty  # type: ignore
    in_buf = io.StringIO(stdin_text)
    with mock.patch.object(sys, "stdout", out_buf), mock.patch.object(sys, "stderr", err_buf), mock.patch.object(sys, "stdin", in_buf):
        rc = pg_cli.main(argv)
    return rc, out_buf.getvalue(), err_buf.getvalue()


class HygieneI18nReportsAndReleaseTests(unittest.TestCase):
    def test_python36_ast_hygiene_and_unix_lf(self):
        py_files = []
        for folder in ("src", "scripts", "tests"):
            base = os.path.join(REPO_ROOT, folder)
            for dp, dnames, fnames in os.walk(base):
                dnames[:] = [d for d in dnames if d != "__pycache__"]
                for fn in fnames:
                    if fn.endswith(".py"):
                        py_files.append(os.path.join(dp, fn))
        self.assertGreaterEqual(len(py_files), 10)

        for path in py_files:
            with open(path, "rb") as fh:
                raw = fh.read()
            self.assertNotIn(b"\r\n", raw, "CRLF found in {}".format(path))
            tree = ast.parse(raw.decode("utf-8"), filename=path)
            for node in ast.walk(tree):
                self.assertNotEqual(type(node).__name__, "NamedExpr", "Python 3.8+ walrus := in {}".format(path))
                if isinstance(node, ast.Name):
                    self.assertNotEqual(node.id, "ThreadingHTTPServer", "Python 3.7+ ThreadingHTTPServer in {}".format(path))
                if isinstance(node, ast.Call):
                    func = node.func
                    is_subproc = isinstance(func, ast.Attribute) and func.attr in ("run", "Popen", "call", "check_call", "check_output")
                    if is_subproc:
                        kw_names = {kw.arg for kw in node.keywords if kw.arg}
                        self.assertNotIn("text", kw_names, "Python 3.7+ subprocess text= in {}".format(path))
                        self.assertNotIn("capture_output", kw_names, "Python 3.7+ capture_output= in {}".format(path))

        for rel in (
            "VERSION",
            "LICENSE",
            "README.md",
            "CHANGELOG.md",
            ".gitattributes",
            ".gitignore",
            "peergear",
            "install.sh",
            "uninstall.sh",
            os.path.join(".github", "workflows", "publish-apt-repo.yml"),
        ):
            full = os.path.join(REPO_ROOT, rel)
            self.assertTrue(os.path.isfile(full), "Missing required file {}".format(rel))
            with open(full, "rb") as fh:
                self.assertNotIn(b"\r\n", fh.read(), "CRLF found in {}".format(rel))

    def test_i18n_trilingual_parity_wifi_ethernet_and_desktop_entry(self):
        self.assertEqual(DEFAULT_LANG, "en")
        self.assertEqual(SUPPORTED_LANGS, ("en", "ru", "hy"))
        en_keys = set(STRINGS["en"].keys())
        self.assertEqual(set(STRINGS["ru"].keys()), en_keys)
        self.assertEqual(set(STRINGS["hy"].keys()), en_keys)
        for lang in SUPPORTED_LANGS:
            for k, v in STRINGS[lang].items():
                self.assertTrue(v.strip(), "Empty translation {}.{}".format(lang, k))
            self.assertIn("Wi-Fi", STRINGS[lang]["layer_1"])
            self.assertIn("Ethernet", STRINGS[lang]["layer_1"])

        self.assertEqual(normalize_lang("hy_AM.UTF-8"), "hy")
        self.assertEqual(normalize_lang("ru_RU"), "ru")
        self.assertEqual(normalize_lang("de_DE"), "en")

        desktop = render_menu_desktop_entry(__version__)
        self.assertTrue(desktop.startswith("[Desktop Entry]\n"))
        self.assertIn("Name[ru]=", desktop)
        self.assertIn("Name[hy]=", desktop)
        self.assertIn("Exec=/usr/bin/peergear gui\n", desktop)

    def test_secret_redaction_strips_gpg_private_keys_and_tokens(self):
        dirty = (
            "-----BEGIN PGP PRIVATE KEY BLOCK-----\nlQOYBGZsecretpgpblockdata\n-----END PGP PRIVATE KEY BLOCK-----\n"
            "gpg_passphrase=TopSecretGpgPass\n"
            "gh_token=ghp_1234567890supersecret\n"
            "Authorization: Bearer SecretBearerTok\n"
            "Cookie: session=CookieSecret99\n"
            "cmd --password CliPass42\n"
        )
        cleaned = sanitize_text(dirty)
        for leaked in ("lQOYBGZsecretpgpblockdata", "TopSecretGpgPass", "ghp_1234567890supersecret", "SecretBearerTok", "CookieSecret99", "CliPass42"):
            self.assertNotIn(leaked, cleaned, "Secret leaked: {}".format(leaked))
        self.assertIn("[REDACTED_PRIVATE_KEY]", cleaned)
        self.assertIn("[REDACTED]", cleaned)

        with tempfile.TemporaryDirectory() as tmp:
            doc = pg_cli.run_doctor(root_dir=tmp)
            md, url = build_diagnostic_report(doc, user_note="token=SecretUserNoteToken", root_dir=tmp)
            self.assertNotIn("SecretUserNoteToken", md)
            self.assertNotIn("SecretUserNoteToken", url)
            self.assertIn("https://github.com/ArthurFrangyan/peergear/issues/new", url)
            saved = save_diagnostic_report(md, report_dir=tmp)
            self.assertTrue(os.path.isfile(saved))

    def test_cli_conventions_typo_hints_interactive_and_sudo_guard(self):
        rc, out, _ = _capture_cli(["--version"])
        self.assertEqual(rc, EXIT_OK)
        self.assertEqual(out.strip(), "peergear " + __version__)

        rc, _, err = _capture_cli(["pln"])
        self.assertEqual(rc, EXIT_USAGE)
        self.assertIn("Did you mean: plan", err)

        with tempfile.TemporaryDirectory() as tmp:
            # Global flag before or after subcommand
            rc1, out1, _ = _capture_cli(["--json", "--root", tmp, "plan", "--armath"])
            rc2, out2, _ = _capture_cli(["plan", "--armath", "--json", "--root", tmp])
            self.assertEqual(rc1, EXIT_OK)
            self.assertEqual(rc2, EXIT_OK)
            self.assertEqual(json.loads(out1)["selected"], json.loads(out2)["selected"])

            # Interactive menu: `h plan` then `q`
            rc_menu, out_menu, _ = _capture_cli(["--root", tmp], stdin_text="h plan\nq\n", is_tty=True)
            self.assertEqual(rc_menu, EXIT_OK)
            self.assertIn("peergear plan", out_menu)
            self.assertIn("0/q) Exit", out_menu)

            # Upfront fail-fast sudo guard (exit 3) on privileged actions, dry-run passes without sudo
            with mock.patch.object(os, "name", "posix"), mock.patch.object(os, "geteuid", lambda: 1000, create=True):
                rc_perm, out_perm, _ = _capture_cli(["install", "--armath", "--json"])
                self.assertEqual(rc_perm, EXIT_PERMISSION)
                self.assertEqual(json.loads(out_perm)["error_code"], "permission_denied")

                rc_dry, out_dry, _ = _capture_cli(["install", "--armath", "--online", "--dry-run", "--json"])
                self.assertEqual(rc_dry, EXIT_OK)
                self.assertTrue(json.loads(out_dry)["dry_run"])

    def test_triple_single_file_build_and_self_install(self):
        with tempfile.TemporaryDirectory() as tmp:
            sh_path = release_build.build(out_base=tmp, build_id="0.1.0+test", verify=True, quiet=True)
            vdir = os.path.join(tmp, "v" + __version__)
            desktop_path = os.path.join(vdir, "PeerGear-v{}.desktop".format(__version__))
            deb_path = os.path.join(vdir, "peergear_{}_all.deb".format(__version__))

            self.assertTrue(os.path.isfile(sh_path))
            self.assertTrue(os.path.isfile(desktop_path))
            self.assertTrue(os.path.isfile(deb_path))

            with open(sh_path, "rb") as fh:
                sh_raw = fh.read()
            self.assertNotIn(b"\r\n", sh_raw)
            sh_raw.decode("ascii")

            with open(desktop_path, "rb") as fh:
                desk_raw = fh.read()
            self.assertTrue(desk_raw.startswith(b"[Desktop Entry]\n"))
            self.assertNotIn(b"\r\n", desk_raw)
            desk_txt = desk_raw.decode("utf-8")
            self.assertIn("Name[ru]=", desk_txt)
            self.assertIn("Name[hy]=", desk_txt)

            # Verify bundled .sh installs & uninstalls into fake root
            fake_root = os.path.join(tmp, "fakeroot")
            proc_inst = subprocess.run(
                [sys.executable, "-B", sh_path, "install-cli", "--root", fake_root, "--json"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                universal_newlines=True,
                timeout=30,
            )
            self.assertEqual(proc_inst.returncode, 0, proc_inst.stderr + proc_inst.stdout)
            self.assertTrue(json.loads(proc_inst.stdout)["ok"])
            self.assertTrue(os.path.isfile(os.path.join(fake_root, "usr", "local", "bin", "peergear")))
            self.assertTrue(os.path.isfile(os.path.join(fake_root, "usr", "local", "share", "applications", "peergear.desktop")))
            self.assertTrue(os.path.isfile(os.path.join(fake_root, "etc", "bash_completion.d", "peergear")))

            proc_un = subprocess.run(
                [sys.executable, "-B", sh_path, "uninstall", "--root", fake_root, "--json"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                universal_newlines=True,
                timeout=30,
            )
            self.assertEqual(proc_un.returncode, 0)
            self.assertFalse(os.path.exists(os.path.join(fake_root, "usr", "local", "bin", "peergear")))

            # Verify .deb contents & Artur Frangian maintainer
            with open(deb_path, "rb") as fh:
                raw_deb = fh.read()
            self.assertTrue(raw_deb.startswith(b"!<arch>\n"))
            pos = 8
            members = {}
            while pos < len(raw_deb):
                hdr = raw_deb[pos:pos + 60]
                name = hdr[:16].decode("ascii").strip().rstrip("/")
                size = int(hdr[48:58].decode("ascii").strip())
                pos += 60
                members[name] = raw_deb[pos:pos + size]
                pos += size + (size % 2)
            with tarfile.open(fileobj=io.BytesIO(members["control.tar.gz"]), mode="r:gz") as ctf:
                ctrl = ctf.extractfile("./control").read().decode("utf-8")
                self.assertIn("Package: peergear\n", ctrl)
                self.assertIn("Maintainer: Artur Frangian <noreply@localhost>\n", ctrl)
            with tarfile.open(fileobj=io.BytesIO(members["data.tar.gz"]), mode="r:gz") as dtf:
                names = set(dtf.getnames())
                self.assertIn("./usr/bin/peergear", names)
                self.assertIn("./usr/share/applications/peergear.desktop", names)
                self.assertIn("./usr/share/bash-completion/completions/peergear", names)


if __name__ == "__main__":
    unittest.main()
