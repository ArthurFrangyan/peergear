"""End-to-end tests for PeerGear v0.2.0 1-file crafting, embedded .deb extraction, self-replication & provenance diffs."""

import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
APPS_WORKSPACE = os.path.dirname(REPO_ROOT)
SRC_DIR = os.path.join(REPO_ROOT, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from peergear import __version__  # noqa: E402
from peergear.catalog import compute_preset_diff, load_catalog, plan_selection  # noqa: E402
from peergear.craft import (  # noqa: E402
    craft_custom_bundle,
    encode_deb_record,
    extract_embedded_debs_to_dir,
    inspect_bundle_file,
)
from peergear.gui import _format_selection_badge, _original_preset_apps, _source_banner_text  # noqa: E402
from peergear.installer import execute_install_plan  # noqa: E402


def _extract_desktop_exec(path):
    with open(path, "r", encoding="utf-8") as fh:
        for ln in fh:
            if ln.startswith("Exec="):
                return ln[ln.index('"') + 1 : ln.rindex('"')]
    raise AssertionError("Missing Exec= line in " + path)


class CraftAndProvenanceTests(unittest.TestCase):
    def test_craft_single_file_offline_bundle_all_six_debs_and_self_replication(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = os.path.join(tmp, "crafted")
            res = craft_custom_bundle(
                out_path=out_dir,
                armath=True,
                skip=["routermate"],
                workspace_dir=APPS_WORKSPACE,
                default_lang="hy",
                default_bootstrap=True,
                label="Armath-Pi",
                repo_root=REPO_ROOT,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["embedded_deb_count"], 6)
            self.assertEqual(res["provenance"]["summary"], "Based on Armath Lab (changed: -routermate)")

            sh_file = next(f["path"] for f in res["files"] if f["kind"] == "sh")
            desk_file = next(f["path"] for f in res["files"] if f["kind"] == "desktop")
            self.assertTrue(os.path.isfile(sh_file))
            self.assertTrue(os.path.isfile(desk_file))
            # Zero payload duplication: both 1-file offline bundles stay under 900 KB for all 6 real .debs!
            self.assertLess(os.path.getsize(sh_file), 900 * 1024)
            self.assertLess(os.path.getsize(desk_file), 900 * 1024)

            # Inspect both files from disk
            ins_sh = inspect_bundle_file(sh_file)
            ins_dk = inspect_bundle_file(desk_file)
            self.assertTrue(ins_sh["crafted"])
            self.assertEqual(ins_sh["embedded_deb_count"], 6)
            self.assertEqual(ins_sh["provenance"]["removed"], ["routermate"])
            self.assertEqual(ins_dk["embedded_deb_count"], 6)
            self.assertEqual(ins_dk["baked"]["default_lang"], "hy")

            # Verify crafted .desktop boots cleanly!
            code = _extract_desktop_exec(desk_file)
            proc_d = subprocess.run(
                [sys.executable, "-B", "-c", code, desk_file, "--self-test"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                universal_newlines=True,
                timeout=60,
            )
            self.assertEqual(proc_d.returncode, 0, proc_d.stdout)
            self.assertEqual(proc_d.stdout.strip(), "peergear desktop {} langs=en,ru,hy".format(__version__))

            # Run crafted .sh directly: uses baked defaults + embedded-offline mode automatically!
            fake_root = os.path.join(tmp, "fakeroot")
            os.makedirs(fake_root, exist_ok=True)
            proc_plan = subprocess.run(
                [sys.executable, "-B", sh_file, "plan", "--root", fake_root, "--json"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                universal_newlines=True,
                timeout=60,
            )
            self.assertEqual(proc_plan.returncode, 0, proc_plan.stderr + proc_plan.stdout)
            plan_data = json.loads(proc_plan.stdout)
            self.assertTrue(plan_data["used_baked_defaults"])
            self.assertEqual(plan_data["mode"], "embedded-offline")
            self.assertEqual(plan_data["selected"], ["https-time-sync", "apt-repo-guard", "peergrid", "remote-browser"])
            self.assertEqual(plan_data["provenance"]["summary"], "Based on Armath Lab (changed: -routermate)")
            self.assertEqual(plan_data["missing_offline_debs"], [])

            # Resetting to original `--armath` (which re-adds routermate) STILL works 100% offline!
            proc_orig = subprocess.run(
                [sys.executable, "-B", sh_file, "plan", "--armath", "--root", fake_root, "--json"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                universal_newlines=True,
                timeout=60,
            )
            self.assertEqual(proc_orig.returncode, 0, proc_orig.stderr + proc_orig.stdout)
            orig_data = json.loads(proc_orig.stdout)
            self.assertEqual(orig_data["mode"], "embedded-offline")
            self.assertIn("routermate", orig_data["selected"])
            self.assertFalse(orig_data["provenance"]["is_customized"])
            self.assertEqual(orig_data["missing_offline_debs"], [])

            # Dry-run install from embedded 1-file bundle succeeds cleanly!
            proc_dry = subprocess.run(
                [sys.executable, "-B", sh_file, "install", "--dry-run", "--root", fake_root, "--json"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                universal_newlines=True,
                timeout=60,
            )
            self.assertEqual(proc_dry.returncode, 0, proc_dry.stderr + proc_dry.stdout)
            dry_data = json.loads(proc_dry.stdout)
            self.assertTrue(dry_data["ok"])
            self.assertEqual(dry_data["mode"], "embedded-offline")
            self.assertTrue(any("<embedded>/" in a for a in dry_data["actions"]))

            # Self-replication: running `craft` FROM INSIDE the crafted `.sh` creates a second file
            # carrying over all 6 embedded `.deb`s with zero `--from-workspace` AND refuses self-overwrite!
            proc_self_ow = subprocess.run(
                [sys.executable, "-B", sh_file, "craft", "--armath", "--out", sh_file, "--force", "--json"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                universal_newlines=True,
                timeout=60,
            )
            self.assertNotEqual(proc_self_ow.returncode, 0)

            rep_desk = os.path.join(tmp, "Replicated-PeerGear.desktop")
            proc_rep = subprocess.run(
                [sys.executable, "-B", sh_file, "craft", "--armath", "--out", rep_desk, "--json"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                universal_newlines=True,
                timeout=60,
            )
            self.assertEqual(proc_rep.returncode, 0, proc_rep.stderr + proc_rep.stdout)
            rep_ins = inspect_bundle_file(rep_desk)
            self.assertEqual(rep_ins["embedded_deb_count"], 6)
            self.assertFalse(rep_ins["provenance"]["is_customized"])

    def test_embedded_pack_json_and_overwrite_safety(self):
        with tempfile.TemporaryDirectory() as tmp:
            pack_path = os.path.join(tmp, "pack.json")
            with open(pack_path, "w", encoding="utf-8", newline="\n") as fh:
                json.dump(
                    {
                        "pack_name": "Armath Full Pack",
                        "extra_apps": [{"id": "armath-platform", "name": "Armath Study Platform", "layer": 2}],
                    },
                    fh,
                )
            out_sh = os.path.join(tmp, "Custom-Armath.sh")
            res = craft_custom_bundle(out_path=out_sh, armath=True, pack_path=pack_path, repo_root=REPO_ROOT)
            self.assertTrue(res["ok"])
            # Adding armath-platform via pack.json is honestly shown in provenance diff vs untouched standard armath!
            self.assertEqual(res["provenance"]["added"], ["armath-platform"])
            self.assertIn("+armath-platform", res["provenance"]["summary"])

            # Refuses to overwrite existing file without --force!
            with self.assertRaises(ValueError):
                craft_custom_bundle(out_path=out_sh, armath=True, repo_root=REPO_ROOT, force=False)

            # Inspect shows embedded pack name even after deleting original pack.json!
            os.unlink(pack_path)
            ins = inspect_bundle_file(out_sh)
            self.assertEqual(ins["baked"]["pack"]["pack_name"], "Armath Full Pack")

    def test_embedded_deb_extraction_tamper_detection_and_temp_cleanup(self):
        rm_deb = os.path.join(APPS_WORKSPACE, "routermate", "dist", "v0.1.0", "routermate_0.1.0_all.deb")
        self.assertTrue(os.path.isfile(rm_deb))
        rec = encode_deb_record(rm_deb)
        edebs = {"routermate": rec}

        cat = load_catalog()
        with tempfile.TemporaryDirectory() as fake_root:
            plan = plan_selection(cat, apps=["routermate"], root_dir=fake_root, embedded_debs=edebs)
            self.assertEqual(plan["mode"], "embedded-offline")
            seen_paths = []

            def fake_dpkg(cmd):
                seen_paths.append(cmd[2])
                self.assertTrue(os.path.isfile(cmd[2]))
                return 0, "ok", ""

            res = execute_install_plan(plan, root_dir=fake_root, runner=fake_dpkg, embedded_debs=edebs)
            self.assertTrue(res["ok"])
            self.assertEqual(res["installed"], ["routermate"])
            # Temp extraction directory MUST be wiped cleanly after install!
            self.assertEqual(len(seen_paths), 1)
            self.assertFalse(os.path.exists(seen_paths[0]))

        # Corrupt SHA-256 -> must refuse to extract!
        bad = dict(rec, sha256="0" * 64)
        with self.assertRaises(RuntimeError):
            extract_embedded_debs_to_dir({"routermate": bad})

    def test_gui_provenance_badges_and_reset_helpers_trilingual(self):
        cat = load_catalog()
        self.assertEqual(
            _original_preset_apps(cat, "armath"),
            ["https-time-sync", "apt-repo-guard", "peergrid", "remote-browser", "routermate"],
        )
        baked = {
            "crafted": True,
            "base_preset": "armath",
            "selected_apps": ["https-time-sync", "apt-repo-guard", "peergrid", "remote-browser"],
        }
        for lang in ("en", "ru", "hy"):
            # Standard untouched armath -> reset hidden
            txt_std, show_std, _ = _format_selection_badge(lang, cat, "armath", _original_preset_apps(cat, "armath"), baked)
            self.assertFalse(show_std)
            self.assertTrue(txt_std.strip())

            # Baked custom match -> shows baked label + reset button visible
            txt_bk, show_bk, _ = _format_selection_badge(lang, cat, "armath", baked["selected_apps"], baked)
            self.assertTrue(show_bk)
            self.assertIn("-routermate", txt_bk)

            # Temporary tweak during run -> shows temporary label + reset button visible
            txt_tmp, show_tmp, _ = _format_selection_badge(lang, cat, "armath", ["https-time-sync", "apt-repo-guard", "peergrid"], baked)
            self.assertTrue(show_tmp)
            self.assertNotEqual(txt_tmp, txt_bk)

            # Embedded source banner renders cleanly in all 3 languages
            src_txt = _source_banner_text(lang, {"offline_dir": "", "embedded_deb_count": 6, "repo_url": "https://example.org"})
            self.assertIn("6", src_txt)

        diff = compute_preset_diff(cat, "armath", ["https-time-sync", "apt-repo-guard", "peergrid", "sharewifi"])
        self.assertEqual(diff["added"], ["sharewifi"])
        self.assertEqual(diff["removed"], ["remote-browser", "routermate"])


if __name__ == "__main__":
    unittest.main()
