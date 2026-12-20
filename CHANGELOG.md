# Changelog

All notable changes to `peergear` are documented in this file.

## [0.2.0] - 2026-12-20
- **Clean 2-Level Editing Model (Temporary vs. Crafted 1-File Installer):**
  - Everyday checkbox/flag tweaks remain strictly temporary for the current install only (never silently altering the installer file).
  - New **`peergear craft`** CLI & tucked-away GUI **More Options -> `Save as Custom 1-File Installer...`** stamp out a **brand-new**, self-contained `.sh` and/or `.desktop` file (never overwriting the original unless `--force`) with baked upfront defaults (`--armath`, `--preset`, `--apps`, `--skip`, `--default-lang`, `--bootstrap`, `--pack`) and embedded SHA-256-verified `.deb` packages (~630 KB total for all 6 core tools, zero payload duplication inside `.desktop`!).
  - Smart offline embedding includes all 6 tiny core `.deb`s by default even if fewer are pre-checked, so temporarily checking another tool or clicking **Reset to Original Defaults** on an offline machine still succeeds seamlessly.
  - Supports **self-replication**: crafting a new custom 1-file installer directly from a running `.desktop` or `.sh` bundle with zero source tree required.
- **Honest Preset Provenance & 1-Click Reset:**
  - Customized bundles calmly report exact differences vs. the untouched original preset (e.g. `Based on Armath Lab (changed: -routermate)`) instead of pretending to be unmodified standard defaults.
  - Added 1-click **`Reset to Original <Preset> Defaults`** button in GTK3 & Tkinter GUIs and new **`peergear inspect [file]`** command to inspect any bundle's embedded `.deb`s and baked defaults before running it.

## [0.1.0] - 2026-12-20
- Initial standalone release (MIT License, pure Python 3.6.9+ stdlib, zero pip, zero PYTHONPATH, pure Unix LF).
- Unified 3-layer catalog & ordered installer for the 6 open-source Linux tools (`Layer 0 System Repair`, `Layer 1 Local Network — Wi-Fi & Ethernet`, `Layer 2 Optional Tools`).
- First-class `--armath` flag & Armath Lab preset alongside universal presets plus optional `pack.json` (`--pack`).
- Dual delivery: **Offline USB Pack Builder** (`peergear usb-pack`) AND **Pure-Stdlib GitHub Pages Signed APT Repository Builder** (`peergear repo build`) + GitHub Actions workflow.
- Triple single-file release (`peergear_0.1.0_all.deb`, trilingual `EN`/`RU`/`HY` `PeerGear-v0.1.0.desktop`, and English `git`-style `peergear-v0.1.0.sh`).
