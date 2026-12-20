# Changelog

All notable changes to `peergear` are documented in this file.

## [0.1.0] - 2026-12-20
- Initial standalone release (MIT License, pure Python 3.6.9+ stdlib, zero pip, zero PYTHONPATH, pure Unix LF).
- Unified 3-layer catalog & ordered installer for the 6 open-source Linux tools:
  - Layer 0 (System Repair, pre-checked with honest warning if unchecked): `https-time-sync`, `apt-repo-guard`.
  - Layer 1 (Local Network — Wi-Fi & Ethernet, pre-checked): `peergrid`.
  - Layer 2 (Optional Tools): `remote-browser`, `sharewifi`, `routermate`.
- First-class `--armath` flag & Armath Lab preset alongside universal presets (`default`, `client-pi`, `host-pc`, `router-helper`, `all`) plus optional drop-in `pack.json` (`--pack`) for custom school/lab bundles.
- Dual delivery: **Offline USB Pack Builder** (`peergear usb-pack`) AND **Pure-Stdlib GitHub Pages Signed APT Repository Builder** (`peergear repo build`) + GitHub Actions workflow.
- Triple single-file release (`peergear_0.1.0_all.deb`, trilingual `EN`/`RU`/`HY` `PeerGear-v0.1.0.desktop`, and English `git`-style `peergear-v0.1.0.sh`).
- Always-accessible `"Something didn't work?"` privacy-sanitized diagnostic report drawer (`0600`).
