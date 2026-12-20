"""Tests for PeerGear 3-layer catalog, --armath preset, pack.json, Offline USB Pack, installer & APT repo builder."""

import gzip
import json
import os
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
APPS_WORKSPACE = os.path.dirname(REPO_ROOT)
SRC_DIR = os.path.join(REPO_ROOT, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from peergear.apt_repo import build_apt_repo, build_usb_pack, parse_deb_metadata  # noqa: E402
from peergear.catalog import (  # noqa: E402
    LAYERS,
    find_latest_workspace_debs,
    load_catalog,
    plan_selection,
)
from peergear.installer import (  # noqa: E402
    add_apt_repo,
    execute_install_plan,
    inspect_apt_repo,
    remove_apt_repo,
    remove_packages,
)


class CatalogInstallerAndRepoTests(unittest.TestCase):
    def test_three_layer_catalog_wifi_and_ethernet_and_armath_preset(self):
        cat = load_catalog()
        self.assertIn("Wi-Fi & Ethernet", LAYERS[1])
        self.assertIn("Wi-Fi & Ethernet", str(cat["apps_by_id"]["peergrid"]["summary"]))

        with tempfile.TemporaryDirectory() as fake_root:
            plan = plan_selection(cat, armath=True, root_dir=fake_root)
            self.assertEqual(plan["preset"], "armath")
            self.assertEqual(plan["selected"], ["https-time-sync", "apt-repo-guard", "peergrid", "remote-browser", "routermate"])
            self.assertEqual(plan["warnings"], [])
            # Verify strict ascending layer ordering (0 -> 1 -> 2)
            layers = [int(s["layer"]) for s in plan["steps"]]
            self.assertEqual(layers, sorted(layers))

    def test_layer0_uncheck_warning_and_already_installed_suppression(self):
        cat = load_catalog()
        with tempfile.TemporaryDirectory() as fake_root:
            plan_warn = plan_selection(cat, preset="client-pi", skip=["https-time-sync", "apt-repo-guard"], root_dir=fake_root)
            self.assertEqual(plan_warn["selected"], ["peergrid", "remote-browser"])
            self.assertEqual(len(plan_warn["warnings"]), 2)
            self.assertTrue(any("https-time-sync" in w for w in plan_warn["warnings"]))
            self.assertTrue(any("apt-repo-guard" in w for w in plan_warn["warnings"]))

            # Simulate both Layer 0 tools already installed via dpkg/status -> warnings clear!
            dpkg_dir = os.path.join(fake_root, "var", "lib", "dpkg")
            os.makedirs(dpkg_dir, exist_ok=True)
            with open(os.path.join(dpkg_dir, "status"), "w", encoding="utf-8", newline="\n") as fh:
                fh.write(
                    "Package: https-time-sync\nStatus: install ok installed\nVersion: 2.3.2\n\n"
                    "Package: apt-repo-guard\nStatus: install ok installed\nVersion: 0.6.2\n\n"
                )
            plan_clean = plan_selection(cat, preset="client-pi", skip=["https-time-sync", "apt-repo-guard"], root_dir=fake_root)
            self.assertEqual(plan_clean["warnings"], [])

    def test_optional_pack_json_adds_armath_platform_and_custom_preset(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_deb = os.path.join(tmp, "packages", "armath-platform_0.2.0_all.deb")
            os.makedirs(os.path.dirname(fake_deb), exist_ok=True)
            with open(fake_deb, "wb") as fh:
                fh.write(b"!<arch>\n")
            pack_path = os.path.join(tmp, "pack.json")
            with open(pack_path, "w", encoding="utf-8", newline="\n") as fh:
                json.dump(
                    {
                        "pack_name": "Armath Custom USB Pack",
                        "extra_apps": [
                            {
                                "id": "armath-platform",
                                "name": "Armath Study Platform",
                                "layer": 2,
                                "deb": "packages/armath-platform_0.2.0_all.deb",
                            }
                        ],
                        "presets": {
                            "gyumri-lab": {
                                "label": "Gyumri Lab",
                                "apps": ["https-time-sync", "apt-repo-guard", "peergrid", "armath-platform"],
                            }
                        },
                    },
                    fh,
                )
            cat = load_catalog(search_dirs=[tmp])
            self.assertEqual(cat["pack_name"], "Armath Custom USB Pack")
            self.assertIn("armath-platform", cat["apps_by_id"])
            # Built-in --armath preset automatically picks up armath-platform when supplied!
            plan_a = plan_selection(cat, armath=True, root_dir=tmp, offline_dir=tmp)
            self.assertIn("armath-platform", plan_a["selected"])
            # Custom preset from pack.json also works!
            plan_g = plan_selection(cat, preset="gyumri-lab", root_dir=tmp, offline_dir=tmp)
            self.assertEqual(plan_g["selected"], ["https-time-sync", "apt-repo-guard", "peergrid", "armath-platform"])

    def test_real_workspace_debs_build_apt_repo_and_offline_usb_pack(self):
        debs = find_latest_workspace_debs(APPS_WORKSPACE)
        found_pkgs = {parse_deb_metadata(d)["package"] for d in debs}
        for expected in ("https-time-sync", "apt-repo-guard", "peergrid", "remote-browser", "sharewifi", "routermate"):
            self.assertIn(expected, found_pkgs, "Expected real sibling .deb for {}".format(expected))

        with tempfile.TemporaryDirectory() as tmp:
            # 1. Build unsigned GitHub Pages APT repo from all 6 real sibling .debs
            apt_out = os.path.join(tmp, "gh-pages-apt")
            res = build_apt_repo(debs, out_dir=apt_out, repo_url="https://arthurfrangyan.github.io/peergear")
            self.assertTrue(res["ok"])
            self.assertFalse(res["signed"])
            self.assertGreaterEqual(len(res["packages"]), 6)
            self.assertTrue(os.path.isfile(os.path.join(apt_out, ".nojekyll")))
            self.assertTrue(os.path.isfile(os.path.join(apt_out, "index.html")))
            self.assertTrue(os.path.isfile(os.path.join(apt_out, "dists", "stable", "Release")))

            for arch in ("all", "amd64", "armhf", "arm64"):
                gz_p = os.path.join(apt_out, "dists", "stable", "main", "binary-" + arch, "Packages.gz")
                self.assertTrue(os.path.isfile(gz_p))
                with gzip.open(gz_p, "rb") as gfh:
                    txt = gfh.read().decode("utf-8")
                self.assertIn("Package: peergrid\n", txt)
                self.assertIn("Package: routermate\n", txt)
                self.assertIn("SHA256: ", txt)

            # 2. Verify GPG signing flow with mocked gpg runner
            gpg_cmds = []

            def fake_gpg(cmd):
                gpg_cmds.append(cmd)
                # Touch the expected output file after `-o` or `--output`
                for flag in ("-o", "--output"):
                    if flag in cmd:
                        out_p = cmd[cmd.index(flag) + 1]
                        with open(out_p, "wb") as fh:
                            fh.write(b"MOCK-GPG-SIGNATURE")
                return 0, "", ""

            apt_signed = os.path.join(tmp, "gh-pages-signed")
            res_sig = build_apt_repo(debs, out_dir=apt_signed, gpg_key="TESTKEY123", runner=fake_gpg)
            self.assertTrue(res_sig["signed"])
            self.assertEqual(len(gpg_cmds), 4)
            self.assertTrue(os.path.isfile(os.path.join(apt_signed, "dists", "stable", "InRelease")))
            self.assertTrue(os.path.isfile(os.path.join(apt_signed, "dists", "stable", "Release.gpg")))
            self.assertTrue(os.path.isfile(os.path.join(apt_signed, "peergear-archive-keyring.gpg")))
            self.assertTrue(os.path.isfile(os.path.join(apt_signed, "KEY.asc")))

            # 3. Build Offline USB Pack and run layered offline install (mocked dpkg)
            usb_out = os.path.join(tmp, "usb-pack")
            usb_res = build_usb_pack(out_dir=usb_out, workspace_dir=APPS_WORKSPACE)
            self.assertTrue(usb_res["ok"])
            self.assertGreaterEqual(usb_res["package_count"], 6)
            self.assertTrue(os.path.isfile(os.path.join(usb_out, "manifest.json")))
            self.assertTrue(os.path.isfile(os.path.join(usb_out, "README-OFFLINE-USB.txt")))

            cat = load_catalog()
            fake_root = os.path.join(tmp, "root")
            plan = plan_selection(cat, armath=True, root_dir=fake_root, offline_dir=usb_out)
            self.assertEqual(plan["mode"], "offline")
            self.assertEqual(plan["missing_offline_debs"], [])

            executed = []

            def fake_dpkg(cmd):
                executed.append(cmd)
                return 0, "ok", ""

            inst_res = execute_install_plan(plan, root_dir=fake_root, run_bootstrap=True, runner=fake_dpkg)
            self.assertTrue(inst_res["ok"])
            self.assertEqual(inst_res["installed"], ["https-time-sync", "apt-repo-guard", "peergrid", "remote-browser", "routermate"])
            # Confirm https-time-sync installed & bootstrapped BEFORE peergrid!
            dpkg_order = [os.path.basename(c[2]).split("_", 1)[0] for c in executed if c[0] == "dpkg"]
            self.assertEqual(dpkg_order, ["https-time-sync", "apt-repo-guard", "peergrid", "remote-browser", "routermate"])

            # Tamper with one USB .deb -> SHA-256 verification MUST catch it!
            tamper_target = plan["steps"][0]["offline_deb"]
            with open(str(tamper_target), "ab") as fh:
                fh.write(b"CORRUPTED")
            with self.assertRaises(RuntimeError):
                execute_install_plan(plan, root_dir=fake_root, runner=fake_dpkg)

    def test_online_apt_repo_add_layered_install_and_clean_remove(self):
        with tempfile.TemporaryDirectory() as fake_root:
            st0 = inspect_apt_repo(root_dir=fake_root)
            self.assertFalse(st0["configured"])

            res_add = add_apt_repo(
                repo_url="https://arthurfrangyan.github.io/peergear",
                root_dir=fake_root,
                keyring_bytes=b"\x99\x01FAKEKEYRING",
            )
            self.assertTrue(res_add["ok"])
            st1 = inspect_apt_repo(root_dir=fake_root)
            self.assertTrue(st1["configured"])
            self.assertTrue(st1["keyring_present"])
            self.assertIn("https://arthurfrangyan.github.io/peergear", str(st1["source_line"]))

            cat = load_catalog()
            plan = plan_selection(cat, armath=True, root_dir=fake_root)
            cmds = []
            res_on = execute_install_plan(plan, root_dir=fake_root, run_bootstrap=True, runner=lambda c: (cmds.append(c) or (0, "ok", "")))
            self.assertTrue(res_on["ok"])
            # Layer 0 apt-get install MUST occur before Layer 1 and Layer 2!
            install_cmds = [c for c in cmds if c[:3] == ["apt-get", "install", "-y"]]
            self.assertEqual(install_cmds[0], ["apt-get", "install", "-y", "https-time-sync", "apt-repo-guard"])
            self.assertEqual(install_cmds[1], ["apt-get", "install", "-y", "peergrid"])
            self.assertEqual(install_cmds[2], ["apt-get", "install", "-y", "remote-browser", "routermate"])

            rm_pkg = remove_packages(["sharewifi"], dry_run=True)
            self.assertTrue(rm_pkg["ok"])
            self.assertIn("apt-get remove -y sharewifi", rm_pkg["actions"][0])

            res_rm = remove_apt_repo(root_dir=fake_root)
            self.assertTrue(res_rm["ok"])
            self.assertFalse(inspect_apt_repo(root_dir=fake_root)["configured"])


if __name__ == "__main__":
    unittest.main()
