# PeerGear

Zero-dependency Linux **unified suite installer**, **offline USB pack builder**, and **GitHub Pages signed APT repository generator** for Ubuntu (`18.04+`, Python `3.6.9+`) and Raspberry Pi OS (`Buster+`).

## Included 3-Layer Tool Suite

| Layer | Package | Role | Default |
|---|---|---|---|
| **Layer 0 — System Repair** | `https-time-sync` | Sync system clock over HTTPS so TLS/GitHub/APT never fail | Pre-checked *(uncheckable with warning)* |
| **Layer 0 — System Repair** | `apt-repo-guard` | Repair EOL Ubuntu/Buster APT mirrors & stop stuck shutdown updates | Pre-checked *(uncheckable with warning)* |
| **Layer 1 — Local Network (Wi-Fi & Ethernet)** | `peergrid` | Peer-to-peer Wi-Fi & Ethernet identity, desk map, buffer/messages/files & idle-PC routing | Pre-checked |
| **Layer 2 — Optional Tools** | `remote-browser` | Run modern Chromium on a strong Ubuntu PC and stream smoothly to Raspberry Pis | Optional |
| **Layer 2 — Optional Tools** | `sharewifi` | Share Wi-Fi over Ethernet or run a zero-internet DHCP switch | Optional |
| **Layer 2 — Optional Tools** | `routermate` | 4-layer read-only router fingerprinter & guided Switch/AP setup companion | Optional |

## Built-In Presets & Custom Packs

- **`--armath`** (`--preset armath`): Selects the Armath Lab classroom stack (`https-time-sync`, `apt-repo-guard`, `peergrid`, `remote-browser`, `routermate`, plus `armath-platform` if present in your USB pack or APT repo).
- **Universal presets:** `default`, `client-pi`, `host-pc`, `router-helper`, `all`.
- **Optional `pack.json` (`--pack`):** Drop a `pack.json` file next to the installer on a USB stick (or pass `--pack path/to/pack.json`) to add extra `.deb` packages and custom presets without editing any code.

## Quick Start

```bash
# Inspect tools, installed status, and presets (no sudo needed)
./peergear list

# Preview exact Layer 0 -> 1 -> 2 install plan for Armath Lab (dry-run, no sudo)
./peergear plan --armath

# Install offline from a USB pack (or online from your GitHub Pages APT repo)
sudo ./peergear install --armath --offline-dir /media/usb/peergear-usb
sudo ./peergear install --armath --online

# Build a ready-to-copy Offline USB Pack from sibling app dist/ folders
./peergear usb-pack --from-workspace .. --out /tmp/peergear-usb

# Build a GitHub Pages HTTPS APT repository (optionally GPG-signed!)
./peergear repo build --from-workspace .. --out /tmp/gh-pages-apt --gpg-key YOUR_GPG_KEY_ID

# Open the trilingual (EN / RU / HY) desktop GUI
./peergear gui
```

## Build Triple Single-File Releases

```bash
python3 -B scripts/build.py
```

Outputs under `dist/v0.1.0/`:
- `peergear_0.1.0_all.deb` — Native Debian/Ubuntu/Pi package (zero trust prompts).
- `PeerGear-v0.1.0.desktop` — Portable trilingual (`EN`/`RU`/`HY`) double-click GUI.
- `peergear-v0.1.0.sh` — Single-file English `git`-style CLI for SSH & automation.

## License

MIT License — `Copyright (c) 2026 Artur Frangian`. See [LICENSE](LICENSE).
