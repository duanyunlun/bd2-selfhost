# BD2SelfHost

[简体中文](./README.md) | **English**

[![Release](https://img.shields.io/github/v/release/duanyunlun/bd2-selfhost)](https://github.com/duanyunlun/bd2-selfhost/releases)
[![License: PolyForm Noncommercial 1.0.0](https://img.shields.io/badge/License-PolyForm_Noncommercial_1.0.0-orange.svg)](./LICENSE)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11%20x64-blue)](https://github.com/duanyunlun/bd2-selfhost)
[![Python](https://img.shields.io/badge/python-3.10%2B-3776AB)](https://github.com/duanyunlun/bd2-selfhost)
[![Launcher](https://img.shields.io/badge/.NET%20Framework-4.x%20WPF-512BD4)](./launcher/BD2Launcher.cs)

Self-hosted local server, lossless client mode-switching toolchain, and zero-dependency WPF launcher for *Brown Dust II* (PC `2.40.16`).

> **Disclaimer & Non-Commercial Notice**: This project is **100% free and open-source; commercial use, paid bundling, or reselling on any marketplace is strictly prohibited (if you paid for this software, request a refund immediately)**. This repository and its Release artifacts strictly contain **zero official client executables, proprietary DLLs (e.g. `Assembly-CSharp.dll`), or copyrighted game assets**, enforced by `.gitignore` and automated pre-package checks in `build_release.ps1`. Users must provide their own legally installed official PC client. Intended strictly for offline learning and research.

---

## Features

- **Local HTTPS Server + Realtime TCP/UDP Gateway**: Pure-Python protocol router (`:443`) and multiplayer gateway (`:9900`) with AES-256-CBC envelope codec and SQLite persistence, covering singleplayer content as well as friends, supporters, guild raids, PvP, and chat.
- **In-Game Account UI & RBAC Admin Console**: `BD2AuthBridge` provides a native in-game Login / Register / Remember Password / Account Switcher UI bound strictly to per-account saves; the Web Console (`http://127.0.0.1:8899/admin`) adds Admin/Player RBAC, cross-account management, mail/item delivery, Live-Ops controls, GM cheats panel, and **one-click server baseline snapshot/restore**.
- **Lossless Dual-Mode Isolation**: Switches between **Private** and **Official** modes using `BepInEx` (`BD2HostRewrite` in-process URL rewriting, `BD2CacheRedirect` bundle cache isolation with hardlink reuse) and an NTFS Junction over `LocalLow`, **without modifying `hosts` or system proxy settings**.
- **Zero-Dependency WPF GUI (`BD2Launcher.exe`)**: Auto-detects across registry/all fixed drives (or accepts manual overrides for) both **BD2 Install Path** and **Official Cache Path**, with a 7-point health check and on-demand UAC environment initializer.
- **Self-Contained Release Packager**: Bundles a trimmed portable Python 3.12 runtime (`pycryptodome`), `dnlib.dll`, and BepInEx base into both a single-file self-extracting `.exe` and a portable `.zip`.

---

## Quick Start

### 1. Prebuilt Packages (Zero Dependencies)

Download either artifact from [Releases](https://github.com/duanyunlun/bd2-selfhost/releases):

- `BD2SelfHost-*-Standalone.exe`: Extracts to `%LocalAppData%\BD2SelfHost\app` on first run and launches immediately; subsequent launches start instantly while upgrades preserve existing saves and config.
- `BD2SelfHost-*-Portable.zip`: Extract anywhere and run `BD2Launcher.exe`.

Click **打开自建服客户端** (Launch Private Server Client) to initialize and start playing, or open **路径与环境设置** (Paths & Settings) to inspect/override detected directories.

### 2. Running from Source

Prerequisites: Windows 10/11 x64, Python 3.10+ (`pip install pycryptodome`), PowerShell 5.1+ (built-in) or PowerShell 7, and an official PC client installation.

```powershell
git clone https://github.com/duanyunlun/bd2-selfhost.git
cd bd2-selfhost

# Option A: Launch GUI
.\BD2Launcher.exe

# Option B: CLI workflow (PS 5.1 & PS 7 compatible)
powershell -NoProfile -ExecutionPolicy Bypass -File launcher\setup_env.ps1 -Action check
powershell -NoProfile -ExecutionPolicy Bypass -File client\launch.ps1 -Mode private -NoPause
```

---

## Build & Package

Requires only Windows built-in `.NET Framework 4.x csc.exe` (no Visual Studio or .NET SDK needed):

```powershell
# Compile BD2Launcher.exe only
powershell -NoProfile -ExecutionPolicy Bypass -File launcher\build.ps1

# Build self-contained Standalone EXE & Portable ZIP (output in dist\)
powershell -NoProfile -ExecutionPolicy Bypass -File launcher\build_release.ps1
# Or run launcher\build_release.bat --no-pause
```

> Packaging runs an automated binary allowlist audit and aborts if any official game binary is detected. See [launcher/README.md](./launcher/README.md) for packager arguments and SFX flags.

---

## Repository Layout

```text
.
├─ BD2Launcher.exe            # WPF GUI launcher (.NET 4.x)
├─ launcher/                  # Launcher source, env setup, SFX stub & release packager
├─ server/                    # Local HTTPS server (app.py, admin.py, routes, store, tools)
├─ client/                    # Mode-switching scripts, dnlib IL patches & BepInEx plugins
├─ data/protocol/             # Protocol & table schema manifests
├─ docs/                      # Protocol notes & architecture docs
└─ dist/                      # Build output directory (gitignored)
```

---

## CLI Operations & Verification

```powershell
# Server daemon control (ports 443 + 8899)
powershell -NoProfile -ExecutionPolicy Bypass -File server\server_ctrl.ps1 -Action status

# Verify or restore clean official client state
powershell -NoProfile -ExecutionPolicy Bypass -File client\restore_original.ps1 -Verify
powershell -NoProfile -ExecutionPolicy Bypass -File client\launch.ps1 -Mode official -NoPause

# Hotfix sync check / save slot management / admin & multiplayer regression suites
python server\tools\sync_official_hotfix.py --check
python server\tools\slot_ctl.py list
python server\tools\verify_admin_all.py
python server\tools\verify_multiplayer_all.py
```

---

## License & Third-Party Notices

- **Project License**: All original source code in this repository is licensed under the [PolyForm Noncommercial License 1.0.0](./LICENSE) for non-commercial learning and offline research (**reselling or commercial redistribution is strictly forbidden**). Official game executables, proprietary DLLs, and copyrighted assets are strictly excluded.
- **Originality & Dependencies**: The server, BepInEx client plugins, IL patchers, and WPF launcher are written independently from scratch without copying third-party BD2 private-server projects. Bundled and referenced open-source components (`BepInEx` & `UnityDoorstop` under `LGPL-2.1`, `CPython` under `PSF-2.0`, `PyCryptodome` under `BSD-2-Clause`, `dnlib` / `HarmonyX` / `MonoMod` / `Mono.Cecil` under `MIT`) are credited with upstream links in [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md).
