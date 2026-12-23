# BD2SelfHost Runtime Spine Texture Mod Directory (`BD2ModLoader`)

[简体中文](./README.md) | **English**

This directory is watched by the `BD2ModLoader.dll` BepInEx plugin. It is **only active in Private mode (`private`)** and automatically disables itself when you switch back to **Official mode (`official`)**, so official game files are never modified.

> This repository and its Releases ship **no official textures, AI model weights, or finished mod images**. Your own `.png` files, `_dumped\`, and `hidden_slots.txt` inside this folder are gitignored and automatically preserved during hot updates.

---

## Option 1 — Simple Texture Replacement & Slot Hiding (No Python / No Mod Studio / No ComfyUI Needed)

If you just want to swap a Spine character's texture PNG or hide an overlay layer (straps, glow, steam, accessories), you don't need Mod Studio, Python, or AI tools at all.

### A. Drop-in PNG Texture Replacement (3 Steps)

1. **Dump the original texture in-game**: Launch **Private** mode, open the character / lobby / Heart-Bond / cutscene screen you want to edit, and press **`F9`** (or **`Shift + F9`** to dump every currently loaded Spine atlas).
   - Output folder: `mods\_dumped\<timestamp>\` *(for Standalone `.exe` users, this is under `%LocalAppData%\BD2SelfHost\app\mods\_dumped\` — the exact path is shown in the top-left overlay when you press `F9`)*
   - Contains the original `.png` atlas, `.atlas.txt` region coordinates, `*.slots.txt` (list of hideable slot/attachment names), and `manifest.txt` (recommended target path).
2. **Edit the PNG (keep part positions intact)**:
   - Spine uses `.atlas.txt` coordinates and mesh polygons to crop parts from the sheet, so paint/edit directly over the original part pixels without wiping neighboring regions.
   - **Upscaling works**: Uniformly scaling the whole atlas (e.g., `2048x2048` → `4096x4096`) stays compatible with existing animations.
   - Export as a **32-bit Straight Alpha PNG** (standard transparent PNG in Photoshop / GIMP / Clip Studio Paint).
3. **Drop it into `mods\` for instant hot reload**:
   - **Global match by texture name**: `mods\<texture_name>.png` (e.g., `mods\char065193.png`).
   - **Scoped match (recommended, avoids collisions)**: `mods\<AtlasFolder>\<texture_name>.png` or `mods\<AtlasPrefix>__<texture_name>.png` (exact names are listed in `manifest.txt`).
   - `BD2ModLoader` watches this folder and hot-reloads in **~0.35s** (or press **`F10`** in-game to force reload).
   - Remove or delete the PNG (or move it into a folder starting with `_`, like `mods\_disabled\`) to revert immediately to the original texture.

### B. Lossless Slot Hiding (`mods\hidden_slots.txt`)

Many BD2 Spine atlases use tight polygon packing, so erasing pixels on a sheet can accidentally clip nearby body parts. For accessories, ribbons, straps, or glow layers that have their own Slot/Attachment, hide them cleanly in `mods\hidden_slots.txt`:

- Format (one rule per line, `*` wildcards supported):
  ```text
  <SkeletonNameOr*> : <slot_or_attachment_1>, <slot_or_attachment_2>
  ```
- Open the `*.slots.txt` file dumped by `F9` to see exact Slot and Attachment names.
- Save `hidden_slots.txt` and changes take effect in **~0.35s** (or press **`F10`**). Comment out a line with `#` or delete it to restore immediately.

---

## Option 2 — Can I Use External Mod Managers / Community Mods?

It depends on what kind of mod it is:

- **Texture-only PNG mod packs**: **Yes**, no external mod manager needed. Just drop the `.png` files straight into `<BD2SelfHost>\mods\` (or `mods\<atlas_name>\`).
- **External BepInEx plugins (e.g., BrownDustX) & third-party mod managers**: When switching modes, `client\deploy_plugins.ps1` enforces a strict plugin allowlist (`BD2CefFix`, `BD2HostRewrite`, `BD2Trace`, `BD2CacheRedirect`, `BD2UiBridge`, `BD2AuthBridge`, `BD2ModLoader`) so Official mode stays clean and isolated. Any unrecognized folder inside `BepInEx\plugins\` is automatically moved out into `backups\plugins-off\`. If you want to test an external plugin, keep in mind mode switches will quarantine it.
- **Unity `.bundle` / `.skel` + `.atlas` mesh mods**: `BD2ModLoader` only swaps texture PNGs and hides Spine slots — it does **not** load modified `.skel`/`.atlas` geometry or patch Unity `.bundle` archives. Also, in Private mode `BD2CacheRedirect` redirects bundle cache to `client\state\private\BundleCache` (separate from the official cache), so external cache-patching tools aimed at the official cache may conflict or get overwritten by hotfix sync.

---

## Option 3 — Step-by-Step BD2 Mod Studio Installation & Usage (Optional AI Workbench)

`BD2 Mod Studio` is an optional local web UI (`http://127.0.0.1:8199`, with a built-in **EN / ZH toggle**) for clicking Spine parts on a composite canvas, previewing edits before applying, and optionally running local ComfyUI AI inpainting.

### Step 1: Install Python 3.10+ with `Pillow` (Important for Portable/Standalone Users!)

The trimmed `runtime\python` shipped inside the Portable / Standalone releases **does not include `Pillow`** (to keep the download small).

1. Install **Python 3.10+** from https://www.python.org/downloads/ (check **"Add Python to PATH"**).
2. Open PowerShell or Command Prompt and run:
   ```powershell
   pip install pillow UnityPy
   ```
   *(If you already use ComfyUI Windows Portable and don't want to install another Python, you can instead set the environment variable `BD2_MOD_STUDIO_PYTHON` to `<ComfyUI_Portable>\python_embeded\python.exe` — it usually already includes `Pillow`.)*

### Step 2: Export Spine Atlases

- **Quick single export**: Press **`F9`** (or `Shift + F9`) inside Private mode. Files land in `mods\_dumped\<timestamp>\` and are picked up automatically by Mod Studio.
- **Optional full batch export** (gives you a searchable character/costume catalog):
  ```powershell
  python tools\export_all_atlases.py --cdn "<BD2SelfHost>\server\cdn\StandaloneWindows64\HD\<version>" --out "<DUMP_DIR>"
  ```
  Replace `<version>` with the folder name under `server\cdn\StandaloneWindows64\HD\` (or your local CDN mirror path).

### Step 3: Optional — Compile `dump_spine_polygons.exe` for Composite Preview

Mod Studio uses this tiny helper (compiled from `tools\dump_spine_polygons.cs`) to render full composite Spine poses and project edited parts back onto the atlas. Windows already ships `.NET 4.x csc.exe` — no Visual Studio needed:

```powershell
$csc = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
$managed = "<Your_BD2_GameDir>\BrownDust II_Data\Managed"
& $csc /nologo /optimize+ /out:tools\dump_spine_polygons.exe /r:"$managed\spine-csharp.dll" /r:System.Drawing.dll tools\dump_spine_polygons.cs
```

### Step 4: Optional — Set Up Local ComfyUI (Only for AI Editing)

If you want AI-assisted inpainting inside Mod Studio:

1. Install [ComfyUI Windows Portable](https://github.com/comfyanonymous/ComfyUI) running on `http://127.0.0.1:8188`.
2. Place your own model weights inside `ComfyUI\models\` (no weights are bundled with BD2SelfHost).
3. Optional path overrides via environment variables (also usable as CLI flags for `tools\mod_studio.py`):
   - `BD2_MOD_STUDIO_PYTHON` — Python executable that has `Pillow`
   - `BD2_MOD_STUDIO_DUMPED_ROOT` — Batch-exported atlas folder (from Step 2)
   - `BD2_MOD_STUDIO_COMFY_ROOT` — Your local `ComfyUI` root folder
   - `BD2_MOD_STUDIO_COMFYUI_URL` — ComfyUI URL (default `http://127.0.0.1:8188`)
   - `BD2_MOD_STUDIO_WORK_DIR` — Local project/candidate cache folder
   - `BD2_MOD_STUDIO_MODS_DIR` — Target `mods\` folder (default `<BD2SelfHost>\mods`)

### Step 5: Launch & Use Mod Studio

1. Open `BD2Launcher.exe` and click **Mod Studio** (or run from PowerShell):
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File tools\mod_studio_ctrl.ps1 -Action start
   ```
2. Your browser opens `http://127.0.0.1:8199` (switch language at the top if needed).
3. Pick a character/costume/action, click parts on the composite canvas (`Ctrl+Click` to multi-select, `Alt+Click` to lock neighbor parts as read-only reference), run Stage 1 / Stage 2 (if using ComfyUI), and preview any candidate on the composite canvas.
4. Nothing is written to `mods\` until you explicitly click **Apply to Game**, which atomically writes Straight-Alpha PNGs and triggers hot reload (~0.35s).
5. When finished, click **Stop Mod Studio** in the launcher (or run `-Action stop`) to free RAM and VRAM.

---

## Alpha & Performance Notes

- BD2 Spine atlases use **Straight Alpha** by default; `BD2ModLoader` leaves normal transparent PNGs untouched without extra premultiplication.
- If a specific `.atlas` explicitly declares `pma:true`, the plugin handles PMA automatically; you can also force behavior via `<name>.pma.png` or `<name>.straight.png`.
- `BD2ModLoader` includes Harmony Prefix fast-path guards, generation-cached material checks, single-upload texture loads, and O(1) `TextureRemap` to keep Heart-Bond scenes (with 1,000+ `SkeletonUtilityBone` components) running smoothly.
- Any subfolder starting with `_` or `.` (such as `_dumped\` or `_disabled\`) is ignored automatically.
