> [!CAUTION]
> **End of Maintenance Notice**
>
> **Once the remaining open issue feedback has been addressed, this project will officially end maintenance:**
> - **No future version updates**: Future official client updates, new content, and new features will no longer be maintained or supported (support stops at PC `2.41.13`).
> - **No new issues accepted**: After the existing open issues are resolved, no new bug reports, feature requests, or issues will be accepted or handled.
> - The source code and existing Releases will remain available as-is. You are welcome to fork and maintain it yourself under the [PolyForm Noncommercial 1.0.0](./LICENSE) license.

# BD2SelfHost

[简体中文](./README.md) | **English**

[![Status](https://img.shields.io/badge/status-End%20of%20Maintenance-red)](./README_EN.md)
[![Release](https://img.shields.io/github/v/release/duanyunlun/bd2-selfhost)](https://github.com/duanyunlun/bd2-selfhost/releases)
[![License: PolyForm Noncommercial 1.0.0](https://img.shields.io/badge/License-PolyForm_Noncommercial_1.0.0-orange.svg)](./LICENSE)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11%20x64-blue)](https://github.com/duanyunlun/bd2-selfhost)
[![Python](https://img.shields.io/badge/python-3.10%2B-3776AB)](https://github.com/duanyunlun/bd2-selfhost)
[![Launcher](https://img.shields.io/badge/.NET%20Framework-4.x%20WPF-512BD4)](./launcher/src/Program.cs)

Self-hosted local server, lossless client mode-switching toolchain, Spine 2D runtime texture modding framework, and zero-dependency WPF launcher for *Brown Dust II* (PC `2.41.13`).

> **Compliance & Skeleton-Only Notice**:
> 1. This project is **100% free and open-source; commercial use, paid bundling, or reselling on any marketplace is strictly prohibited (if you paid for this software, request a refund immediately)**.
> 2. This repository and its Release artifacts strictly contain **zero official client executables, proprietary DLLs (e.g. `Assembly-CSharp.dll`), copyrighted game assets, AI model weights (`.safetensors` / `.ckpt` / `.gguf`, etc.), or actual finished MOD images**. Only the `BD2ModLoader` runtime plugin and `BD2 Mod Studio` workbench skeleton are shipped, enforced by `.gitignore` and automated pre-package checks in `build_release.ps1`. Users must provide their own legally installed official PC client and bring their own local ComfyUI/weights if using AI editing. Intended strictly for offline learning and research.

> **Scope & Maintenance Note**:
> This project focuses on the **offline singleplayer experience** (story packs, character collection/progression, solo modes, local Spine modding, etc.) and **does not prioritize multiplayer or seasonal competitive modes** (seasons, PvP/Mirror Wars, Colosseum, Guild Raids, leaderboards, etc.). Those modes only have basic protocol compatibility; **bugs in them are expected and will most likely not be fixed going forward**.

---

## Features

- **Local HTTPS Server + Realtime TCP/UDP Gateway**: Pure-Python protocol router (`:443`) and multiplayer gateway (`:9900`) with AES-256-CBC envelope codec and SQLite persistence, covering core singleplayer content alongside basic protocol compatibility for multiplayer/seasonal modes (not a maintenance priority).
- **In-Game Account UI & RBAC Admin Console**: `BD2AuthBridge` provides a native in-game Login / Register / Remember Password / Account Switcher UI bound strictly to per-account saves; the Web Console (`http://127.0.0.1:8899/admin`) adds Admin/Player RBAC, cross-account management, mail/item delivery, Live-Ops controls, GM cheats panel, and **one-click server baseline snapshot/restore**.
- **Lossless Dual-Mode Isolation**: Switches between **Private** and **Official** modes using `BepInEx` (`BD2HostRewrite` in-process URL rewriting, `BD2CacheRedirect` bundle cache isolation with hardlink reuse) and an NTFS Junction over `LocalLow`, **without modifying `hosts` or system proxy settings**.
- **Spine 2D Runtime Texture Mod Loader (`BD2ModLoader`)**: Active only in `private` mode (automatically disabled in `official` mode). Supports hot-reloading `mods\` (~0.35s watcher / `F10` manual), Straight-Alpha texture hot-swapping, lossless slot hiding via `hidden_slots.txt`, and in-game `F9` / `Shift+F9` original atlas dumping.
- **BD2 Mod Studio Workbench Skeleton (`tools/`, zero weights bundled)**: Local Web UI (`http://127.0.0.1:8199`) integrated with `BD2Launcher.exe`, featuring composite Spine spotlight picking (`Ctrl` multi-select, `Alt` lock neighbor reference), two-stage serial pipeline (Stage 1 instruction edit + Stage 2 SDXL anime refinement, either stage skippable), real-time card streaming with cancel support, candidate pinning, iterative refinement, cross-action reference images, `project.json` persistence, and strict preview-before-apply atomic writes to `mods\`.
- **Zero-Dependency WPF GUI (`BD2Launcher.exe`)**: Auto-detects across registry/all fixed drives (or accepts manual overrides for) install/cache paths, with a 7-point health check, on-demand UAC environment initializer, and `--start-mod-studio` / `--stop-mod-studio` integration.
- **Self-Contained Release Packager**: Bundles a trimmed portable Python 3.12 runtime (`pycryptodome`), `dnlib.dll`, BepInEx base, and Mod Studio skeleton into a single-file self-extracting `.exe`, portable `.zip`, and lightweight hot-update `.zip` (preserving user saves, config, and `mods\`).

---

## Quick Start

### 1. Prebuilt Packages (Zero Dependencies)

Download any artifact from [Releases](https://github.com/duanyunlun/bd2-selfhost/releases):

- `BD2SelfHost-*-Standalone.exe`: Extracts to `%LocalAppData%\BD2SelfHost\app` on first run and launches immediately; subsequent launches start instantly while upgrades preserve existing saves, config, and `mods\`.
- `BD2SelfHost-*-Portable.zip`: Extract anywhere and run `BD2Launcher.exe`.

Click **打开自建服客户端** (Launch Private Server Client) to initialize and start playing, or open **路径与环境设置** (Paths & Settings) to inspect/override detected directories.

### 2. Running from Source

Prerequisites: Windows 10/11 x64, Python 3.10+ (`pip install pycryptodome`; add `pillow UnityPy` if using Mod Studio & batch atlas export), PowerShell 5.1+ (built-in) or PowerShell 7, and an official PC client installation.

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

## Modding & BD2 Mod Studio Guide

> **Full step-by-step guide**: See [mods/README_EN.md](./mods/README_EN.md) for detailed instructions on PNG replacement, slot hiding, external mod compatibility, and Mod Studio setup. Only the workbench skeleton is included here — zero official textures, ComfyUI binaries, or AI weights are bundled.

### Quick Summary: 3 Ways to Mod

1. **Simple Drop-In PNG / Slot Hiding (No Python or AI Needed)**: Press **`F9`** (`Shift + F9` for all loaded atlases) in `private` mode to dump originals into `mods\_dumped\<timestamp>\`. Drop edited 32-bit Straight-Alpha PNGs into `mods\<texture>.png` (or `mods\<atlas_dir>\<texture>.png`) or add hide rules in `mods\hidden_slots.txt`. Auto hot-reloads in ~0.35s (`F10` manual); delete the file to revert.
2. **External Mod Managers / Community Mods**:
   - **Texture-only PNG packs**: Drop them directly into `mods\` — no external manager required.
   - **Third-party BepInEx plugins (e.g., BrownDustX)**: `client\deploy_plugins.ps1` enforces a strict allowlist on mode switch and moves unrecognized folders from `BepInEx\plugins\` to `backups\plugins-off\` to keep Official mode clean.
   - **Unity `.bundle` / `.skel`+`.atlas` mesh mods**: `BD2ModLoader` only swaps texture PNGs and hides Spine slots (not geometry or `.bundle` archives), and `BD2CacheRedirect` isolates Private mode to `client\state\private\BundleCache`.
3. **BD2 Mod Studio Workbench (Optional AI Inpainting UI on `http://127.0.0.1:8199`)**:
   - **Step 1 — Python + Pillow (important for Portable/Standalone users)**: The bundled `runtime\python` does **not** include `Pillow`. Install Python 3.10+ from python.org and run `pip install pillow UnityPy` (or set `BD2_MOD_STUDIO_PYTHON` to a Python with Pillow, such as ComfyUI's `python_embeded\python.exe`).
   - **Step 2 — Export Atlases**: Press `F9` in-game (`mods\_dumped`), or batch export with `python tools\export_all_atlases.py --cdn <LOCAL_BD2CDN_HD_DIR> --out <DUMPED_OUT_DIR>`.
   - **Step 3 — Optional Polygon Renderer (`tools\dump_spine_polygons.exe`)** using Windows built-in `.NET 4.x csc.exe`:
     ```powershell
     $csc = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
     $managed = "<Your_BD2_GameDir>\BrownDust II_Data\Managed"
     & $csc /nologo /optimize+ /out:tools\dump_spine_polygons.exe /r:"$managed\spine-csharp.dll" /r:System.Drawing.dll tools\dump_spine_polygons.cs
     ```
   - **Step 4 — Optional Local ComfyUI** (`http://127.0.0.1:8188`): Install ComfyUI Windows Portable and place your own model weights under `ComfyUI\models\`. For Stage 2 IP-Adapter and Fooocus Inpaint options, install `ComfyUI_IPAdapter_plus` and `comfyui-inpaint-nodes`.
   - **Step 5 — Launch**: Click **Mod Studio** in `BD2Launcher.exe` (or run `powershell -NoProfile -ExecutionPolicy Bypass -File tools\mod_studio_ctrl.ps1 -Action start`), use **EN/ZH** toggle as needed, and stop it afterward (`-Action stop`) to free RAM/VRAM.

### Path Configuration (Env Variables / CLI Flags)

`tools/mod_studio.py` resolves paths in order: **Environment Variable -> Legacy `D:\AI\...` path (if present) -> `tools\work\...` fallback**:

| Env Variable | CLI Flag (`tools\mod_studio.py`) | Purpose |
|---|---|---|
| `BD2_MOD_STUDIO_PYTHON` | *(used by `mod_studio_ctrl.ps1`)* | Python executable containing `Pillow` |
| `BD2_MOD_STUDIO_DUMPED_ROOT` | `--dumped-root` | Batch-exported atlas directory (`catalog.json`) |
| `BD2_MOD_STUDIO_WORK_DIR` | `--work-dir` | Workbench projects, candidates & preview cache (gitignored) |
| `BD2_MOD_STUDIO_COMFY_ROOT` | `--comfy-root` | Local `ComfyUI` root directory (for model discovery & launch) |
| `BD2_MOD_STUDIO_COMFYUI_URL` | `--comfyui-url` | ComfyUI endpoint (default `http://127.0.0.1:8188`) |
| `BD2_MOD_STUDIO_DUMP_EXE` | `--dump-exe` | Path to `dump_spine_polygons.exe` |
| `BD2_MOD_STUDIO_MODS_DIR` | `--mods-dir` | Runtime `mods\` directory |

Control commands (recommended to stop after editing to free RAM/VRAM):
```powershell
pwsh tools\mod_studio_ctrl.ps1 -Action start   # Start workbench in background (127.0.0.1:8199)
pwsh tools\mod_studio_ctrl.ps1 -Action stop    # Stop workbench (8199) & ComfyUI (8188) cleanly
pwsh tools\mod_studio_ctrl.ps1 -Action status
```

### Typical Workbench Workflow

1. Pick character/costume/action -> click target parts directly on the composite canvas (`Ctrl+Click` to multi-select, `Alt+Click` to lock neighboring parts as read-only context).
2. Run **Stage 1** (instruction editing) and/or **Stage 2** (SDXL anime refinement) with live card streaming, cancel/stop, candidate pinning, iterative refinement, and optional cross-action reference images.
3. Click any candidate to preview on the live composite canvas (`mods\` stays untouched until you explicitly click **Apply to Game** / **「应用到游戏」**, which atomically writes Straight-Alpha PNGs and hot-reloads in ~0.35s).

---

## Verified Real-World Test Results

Measured on Windows 11 x64 with **NVIDIA GeForce RTX 5090 Laptop GPU (24 GB VRAM)** and local ComfyUI Windows Portable (user-provided weights; zero weights included in repo):

- **24 GB VRAM Serial Two-Stage Stability**: Automatic `/free` VRAM release between Stage 1 (instruction model) and Stage 2 (SDXL checkpoint + IP-Adapter + ControlNet + Inpaint) runs reliably within 24 GB VRAM without OOM.
- **Full Batch Export Benchmark**: `tools\export_all_atlases.py` exported **91 characters / 463 Spine atlases** (217 standing, 186 cutscenes, 26 dating interactions, 34 special; 0 errors).
- **Tested Model Slot Pairings** *(user-supplied externally)*:
  - Stage 1: `Qwen-Image-2.1` INT8 ConvRot (`diffusion_models/`) + `Qwen3-VL-8B` INT8 (`text_encoders/`) + `Qwen-Image-2.1` BF16 VAE (`vae/`) + optional 8-step Turbo LoRA (`loras/`).
  - Stage 2: SDXL anime checkpoints (`waiIllustriousSDXL` / `NoobAI-XL` in `checkpoints/`) + `IP-Adapter Plus SDXL (ViT-H)` (`ipadapter/` + `clip_vision/`) + `ControlNet Union SDXL ProMax` (`controlnet/`) + `Fooocus Inpaint` (`inpaint/`).
- **Heart-Bond (`SpineInteractionUI`) FPS Fix**: Decompilation of `spine-unity.dll` and `illust_dating12`/`14` prefabs showed 1,267–1,309 `SkeletonUtilityBone` components invoking `SkeletonGraphic.Initialize(false)` ~3,800–3,930 times/frame. Adding zero-icall Harmony Prefix fast-path guards, generation-cached material checks, single-upload `LoadImage(..., true)`, and O(1) `TextureRemap` in `BD2ModLoader.cs` eliminated the <20 FPS drop across both modded and unmodded characters.

---

## Build & Package

Requires only Windows built-in `.NET Framework 4.x csc.exe` (no Visual Studio or .NET SDK needed):

```powershell
# Compile BepInEx plugins (including BD2ModLoader.dll)
powershell -NoProfile -ExecutionPolicy Bypass -File client\plugins\build.ps1

# Compile BD2Launcher.exe only
powershell -NoProfile -ExecutionPolicy Bypass -File launcher\build.ps1

# Build Standalone EXE, Portable ZIP & Update ZIP (output in dist\)
powershell -NoProfile -ExecutionPolicy Bypass -File launcher\build_release.ps1
```

> Packaging runs an automated allowlist and purity audit, aborting if any official game binary, AI model weight, or non-`README.md` file in `mods\` is detected. See [launcher/README.md](./launcher/README.md) for details.

---

## Repository Layout

```text
.
├─ BD2Launcher.exe            # WPF GUI launcher (.NET 4.x)
├─ launcher/                  # Launcher source, env setup, SFX stub & release packager
├─ server/                    # Local HTTPS server (app.py, admin.py, routes, store, tools)
├─ client/                    # Mode-switching scripts, dnlib IL patches & BepInEx plugins
├─ tools/                     # BD2 Mod Studio skeleton (mod_studio*.py/html/ps1, spine_atlas_tool.py, export_all_atlases.py, dump_spine_polygons.cs)
├─ mods/                      # Runtime MOD folder (README.md only; local PNGs/dumps gitignored)
├─ data/protocol/             # Protocol & table schema manifests
├─ docs/                      # Protocol notes & architecture docs
└─ dist/                      # Build output directory (gitignored)
```

---

## CLI Operations & Verification

```powershell
# Server daemon control (ports 443 + 8899)
powershell -NoProfile -ExecutionPolicy Bypass -File server\server_ctrl.ps1 -Action status

# Mod Studio workbench control (ports 8199 + 8188)
powershell -NoProfile -ExecutionPolicy Bypass -File tools\mod_studio_ctrl.ps1 -Action status

# Verify or restore clean official client state
powershell -NoProfile -ExecutionPolicy Bypass -File client\restore_original.ps1 -Verify
powershell -NoProfile -ExecutionPolicy Bypass -File client\launch.ps1 -Mode official -NoPause

# Hotfix sync check / save slot management / full isolated regression suite
python server\tools\sync_official_hotfix.py --check
python server\tools\slot_ctl.py list
python server\tools\run_regression.py --suite all
```

---

## License & Third-Party Notices

- **Project License**: All original source code in this repository is licensed under the [PolyForm Noncommercial License 1.0.0](./LICENSE) for non-commercial learning and offline research (**reselling or commercial redistribution is strictly forbidden**). Official game executables, proprietary DLLs, copyrighted assets, AI model weights, and MOD texture outputs are strictly excluded.
- **Originality & Dependencies**: The server, BepInEx client plugins, Mod Studio workbench scripts, IL patchers, and WPF launcher are written independently from scratch without copying third-party BD2 private-server projects. Bundled and referenced open-source components (`BepInEx` & `UnityDoorstop` under `LGPL-2.1`, `CPython` under `PSF-2.0`, `PyCryptodome` under `BSD-2-Clause`, `dnlib` / `HarmonyX` / `MonoMod` / `Mono.Cecil` under `MIT`) are credited with upstream links in [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md).
