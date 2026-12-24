> [!CAUTION]
> **项目停止维护公告 / End of Maintenance Notice**
>
> **在当前已有的几个 Issue 反馈修复完成后，本项目将正式停止维护：**
> - **不再维护未来任何新版本**：不会再适配后续官方客户端更新或新增任何功能（当前版本将作为最终支持基线，停留在 PC `2.41.13`）。
> - **不再接收新 Issue**：现有 Issue 处理完毕后，不再接收、回复或处理任何新的 Bug 反馈或功能请求。
> - 现有源码与历史 Release 将继续保留供参考，如需适配后续版本，欢迎按 [PolyForm Noncommercial 1.0.0](./LICENSE) 协议自行 Fork 维护。

# BD2SelfHost

**简体中文** | [English](./README_EN.md)

[![Status](https://img.shields.io/badge/%E7%BB%B4%E6%8A%A4%E7%8A%B6%E6%80%81-%E5%8D%B3%E5%B0%86%E5%81%9C%E6%AD%A2%E7%BB%B4%E6%8A%A4-red)](./README.md)
[![Release](https://img.shields.io/github/v/release/duanyunlun/bd2-selfhost)](https://github.com/duanyunlun/bd2-selfhost/releases)
[![License: PolyForm Noncommercial 1.0.0](https://img.shields.io/badge/License-PolyForm_Noncommercial_1.0.0-orange.svg)](./LICENSE)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11%20x64-blue)](https://github.com/duanyunlun/bd2-selfhost)
[![Python](https://img.shields.io/badge/python-3.10%2B-3776AB)](https://github.com/duanyunlun/bd2-selfhost)
[![Launcher](https://img.shields.io/badge/.NET%20Framework-4.x%20WPF-512BD4)](./launcher/src/Program.cs)

棕色尘埃 2（Brown Dust II，PC `2.41.13`）单机自建服务端、客户端无损切换工具链、Spine 2D 运行时改图框架与零依赖 WPF 桌面启动器。

> **合规与纯净骨架声明**：
> 1. 本仓库及所有 Release 发行包**完全免费开源，严禁任何商业贩卖、付费打包或二手平台倒卖（若为付费购得，请立即申请退款并举报）**。
> 2. **严禁且不包含**任何官方游戏客户端 `.exe`、受版权保护的 `.dll`（如 `Assembly-CSharp.dll`）、官方音画资源、**任何 AI 模型权重（`.safetensors` / `.ckpt` / `.gguf` 等）以及任何实际改图 MOD 成品**（仅提供 `BD2ModLoader` 运行时插件与 `BD2 Mod Studio` 工作台骨架，由 `.gitignore` 与 `build_release.ps1` 双重门禁拦截）。使用前需自行安装官方 PC 客户端并按需自备本地 ComfyUI 与模型权重，仅限个人学习与离线研究。

> **项目定位与玩法侧重说明**：
> 本项目以**单机离线体验**（剧情卡带、角色收集养成、单人玩法、本地 Spine 改图等）为核心，**不侧重多人联网与周期竞技类玩法**（各类赛季、镜中之战/竞技场、角斗场、公会讨伐、排行榜等）。此类玩法仅做了基础协议兼容，**出现 Bug 属于正常现象，后续也大概率不会专门投入精力修复**，使用及反馈前请知悉。

---

## 核心特性

- **本地 HTTPS 服务端 + 实时 TCP/UDP 网关**：纯 Python 标准库实现协议分发、AES-256-CBC 加密信封与多槽位 SQLite 状态管理（`:443` + `:9900`），覆盖单机核心玩法，并附带基础的多人/赛季协议兼容（非维护重点）。
- **游戏内原生账号系统与 RBAC 控制台**：`BD2AuthBridge` 提供游戏内账号密码登录/注册/记住密码/切换账号原生 UI，并严格按注册账号隔离游戏存档；内置 Web 控制台（`http://127.0.0.1:8899/admin`）支持管理员 RBAC、跨账号代管、邮件/资产发放、Live-Ops 配置、GM 8 项调试面板与**服务端基线快照一键还原**。
- **官服 / 自建服无损双模式隔离**：基于 `BepInEx`（`BD2HostRewrite` 进程内域名改写、`BD2CacheRedirect` 资源缓存隔离与硬链接复用）与 NTFS Junction 隔离 `LocalLow` 数据，**不修改系统 `hosts` 与代理设置**。
- **Spine 2D 运行时贴图 MOD 加载器 (`BD2ModLoader`)**：仅在 `private` 模式下启用，切回 `official` 自动停用。支持 `mods\` 目录热监听（约 0.35 秒生效 / `F10` 手动刷新）、Straight-Alpha 像素精准替换、`hidden_slots.txt` 无损 Slot 隐藏，以及 `F9` / `Shift+F9` 游戏内原图导出。
- **BD2 Mod Studio 可视化改图工作台骨架（`tools/`，仅骨架不含权重）**：本地 Web UI（`http://127.0.0.1:8199`）与 `BD2Launcher.exe` 集成，支持 Spine 合成图聚光点选（`Ctrl` 多选、`Alt` 锁定周边参考部位）、两阶段串行重绘工作流（阶段 1 指令改图 + 阶段 2 SDXL 精修，任一阶段可独立跳过）、实时出图与手动中止、候选固定、迭代优化、跨动作参考图、工作区 `project.json` 持久化，以及预览与游戏分离的原子写入（点击「应用到游戏」前绝不改动 `mods\`）。
- **零依赖图形化启动器 (`BD2Launcher.exe`)**：原生 C# 5.0 WPF 实现，支持自动全盘检索或手动配置安装路径/缓存路径、7 项环境自检、UAC 按需提权初始化，以及 `--start-mod-studio` / `--stop-mod-studio` 快捷启停工作台。
- **自包含发行打包**：支持一键构建内置便携 Python 3.12（含 `pycryptodome`）与 `dnlib.dll` 的单文件自解压 `.exe`、绿色 `.zip` 与轻量热更新补丁 `.zip`（热更新自动保留玩家存档与本地 `mods\`）。

---

## 快速开始

### 1. 直接使用（零环境依赖）

前往 [Releases](https://github.com/duanyunlun/bd2-selfhost/releases) 下载任意一份发行包：

- `BD2SelfHost-*-Standalone.exe`：双击自动释放独立运行环境到 `%LocalAppData%\BD2SelfHost\app` 并启动；覆盖升级自动保留玩家存档、配置与 `mods\`。
- `BD2SelfHost-*-Portable.zip`：解压后双击 `BD2Launcher.exe`。

点击界面 **「打开自建服客户端」** 即可完成首次初始化与启动；可通过 **「路径与环境设置」** 查看或覆盖游戏安装/缓存路径。

### 2. 开发环境运行

前置需求：Windows 10/11 x64、Python 3.10+（服务端仅需 `pip install pycryptodome`；若使用 Mod Studio 与批量图集导出则另需 `pillow` 与 `UnityPy`）、Windows PowerShell 5.1+（或 PowerShell 7）、已安装的官方 PC 客户端。

```powershell
git clone https://github.com/duanyunlun/bd2-selfhost.git
cd bd2-selfhost

# 方式 A：直接运行图形化启动器
.\BD2Launcher.exe

# 方式 B：命令行控制（兼容 PowerShell 5.1 / 7）
powershell -NoProfile -ExecutionPolicy Bypass -File launcher\setup_env.ps1 -Action check
powershell -NoProfile -ExecutionPolicy Bypass -File client\launch.ps1 -Mode private -NoPause
```

---

## BD2 Mod Studio 改图工作台用法（骨架使用指南）

> **再次提醒**：本仓库仅提供工具骨架，不含任何官方 Spine 原图导出包、ComfyUI 本体或 AI 模型权重。详细运行时目录结构与手改图说明亦见 [mods/README.md](./mods/README.md)。

### 1. 准备依赖与可选渲染器

1. **Python 依赖**（除服务端 `pycryptodome` 外）：
   ```powershell
   pip install pillow UnityPy
   ```
2. **本地 ComfyUI**（默认监听 `http://127.0.0.1:8188`）：
   - 建议使用 ComfyUI Windows Portable，并按需自备模型放入 `ComfyUI\models\` 对应子目录。
   - 若需启用阶段 2 的 IP-Adapter 肤色风格参考与 Fooocus Inpaint 补全，建议安装扩展节点 `ComfyUI_IPAdapter_plus` 与 `comfyui-inpaint-nodes`。
3. **可选：编译多边形合成渲染器 (`tools\dump_spine_polygons.exe`)**：
   - 如需在工作台直接按 Spine 骨骼渲染合成参考图并做边界反投影（backproject），可用 Windows 自带 `.NET 4.x csc.exe` 引用游戏目录下的 `spine-csharp.dll` 一键编译（仅本地生成，`.gitignore` 已自动排除 `.exe`）：
   ```powershell
   $csc = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
   $managed = "<你的BD2游戏目录>\BrownDust II_Data\Managed"
   & $csc /nologo /optimize+ /out:tools\dump_spine_polygons.exe /r:"$managed\spine-csharp.dll" /r:System.Drawing.dll tools\dump_spine_polygons.cs
   ```

### 2. 导出 Spine 图集素材

- **方式 A — 游戏内按需导出**：在 `private` 模式下进入任意立绘 / 过场 / 心契之约界面，按 **`F9`** 导出当前活跃 Spine 图集（`Shift + F9` 导出全部已加载 Atlas），导出结果位于 `mods\_dumped\<时间戳>\`。
- **方式 B — 全量批量导出**（从本地解包 CDN 目录一次性导出全角色并生成中文目录 `catalog.json`）：
  ```powershell
  python tools\export_all_atlases.py --cdn <本地BD2CDN_HD目录> --out <图集导出目录>
  ```

### 3. 路径配置与启动工作台

工作台默认按「环境变量 → 兼容旧目录（若存在）→ 仓库内 `tools\work\`」顺序解析路径，可直接通过以下环境变量或 CLI 参数定制：

| 环境变量 | CLI 参数 (`tools\mod_studio.py`) | 用途 |
|---|---|---|
| `BD2_MOD_STUDIO_DUMPED_ROOT` | `--dumped-root` | 批量导出的全角色图集目录（含 `catalog.json`） |
| `BD2_MOD_STUDIO_WORK_DIR` | `--work-dir` | 工作台项目历史、候选与预览缓存目录（默认进 `.gitignore`） |
| `BD2_MOD_STUDIO_COMFY_ROOT` | `--comfy-root` | 本地 `ComfyUI` 根目录（用于扫描模型清单与一键拉起） |
| `BD2_MOD_STUDIO_COMFYUI_URL` | `--comfyui-url` | ComfyUI API 地址（默认 `http://127.0.0.1:8188`） |
| `BD2_MOD_STUDIO_DUMP_EXE` | `--dump-exe` | `dump_spine_polygons.exe` 路径 |
| `BD2_MOD_STUDIO_MODS_DIR` | `--mods-dir` | 游戏热加载目录（默认 `mods\`） |

启动与停止方式（推荐用完即停，避免后台长期占用内存/显存）：
- **启动器 / 桌面快捷方式**：在 `BD2Launcher.exe` 界面点击改图工作台入口，或运行 `launcher\create_launcher_shortcut.ps1` 生成桌面一键启停图标（底层调用 `BD2Launcher.exe --start-mod-studio` / `--stop-mod-studio`）。
- **命令行控制**：
  ```powershell
  pwsh tools\mod_studio_ctrl.ps1 -Action start   # 后台启动工作台 (127.0.0.1:8199)
  pwsh tools\mod_studio_ctrl.ps1 -Action stop    # 同时安全停止工作台 (8199) 与 ComfyUI (8188)
  pwsh tools\mod_studio_ctrl.ps1 -Action status
  ```
- **直接前台运行**：`python tools\mod_studio.py --dumped-root ... --comfy-root ...` 后浏览器访问 `http://127.0.0.1:8199/`。

### 4. 工作流操作顺序

1. **选角与选区**：左上下拉框选择角色与服装/动作；直接在右侧合成参考图上点击目标部件（`Ctrl+左键` 多选合并修改；`Alt+左键` 锁定周边部件作为只读上下文参考而不改动其自身像素）。
2. **两阶段生成与调优**：
   - **阶段 1（结构改图）**：输入中文自然语言指令（如去掉指定遮挡并保持肤色/光照），实时流式出图、可随时中止、可将满意卡片「保留候选」或继续迭代优化。
   - **阶段 2（二次元精修）**：支持将阶段 1 结果送入 SDXL 精修，或直接跳过阶段 1 用阶段 2 重绘；支持开启周边上下文拼合、Color Match 边缘对齐、IP-Adapter、ControlNet 线稿锁定与**跨动作参考图**（复用同角色另一个动作已改好的部件作为外观参考）。
3. **本地预览 → 应用到游戏**：生成后点击任意候选图即可在合成画布叠加暂存预览（支持多部件叠加预览与 `project.json` 刷新恢复），**此时完全不触碰 `mods\` 与游戏**；确认效果后点击 **「应用到游戏」**，工具按 `Straight Alpha` 精确反投影写回 `mods\`，`BD2ModLoader` 约 0.35 秒自动热生效（或游戏内按 `F10`）。

---

## 我们的实测与优化记录

以下为本仓库工具链在实机环境下的实测数据（仅供硬件选型与工作流参考，**测试所用模型需用户自行下载放入 ComfyUI，仓库不附带任何权重**）：

1. **实测环境与显存调度（24 GB VRAM 串行跑通）**
   - **测试平台**：Windows 11 x64 + **NVIDIA GeForce RTX 5090 Laptop GPU (24 GB VRAM)**，ComfyUI Windows Portable（`--listen 127.0.0.1 --port 8188`）。
   - **两阶段串行显存控制**：`mod_studio.py` 在阶段 1（指令编辑大模型）与阶段 2（SDXL 精修）切换时会自动调用 ComfyUI `/free` 接口释放模型与显存；实测在 24 GB 显存下连续串行切换运行稳定，未触发显存溢出（OOM）。
2. **全量 Spine 图集批量导出实测**
   - 运行 `tools\export_all_atlases.py` 对本地 HD CDN 资源全量导出，共导出 **91 名角色 / 463 套 Spine 图集**（立绘站姿 **217** + 技能过场 **186** + 心契之约 **26** + 特殊/卡带 **34**，`errors = 0`），生成 `catalog.json` 供工作台毫秒级检索。
3. **实测模型槽位搭配（用户自备，仓库零权重）**
   - **阶段 1（结构草稿 / 指令改图，`models\diffusion_models\` + `text_encoders\` + `vae\` + `loras\`）**：实测使用 `Qwen-Image-2.1` INT8 ConvRot 量化模型搭配 `Qwen3-VL-8B` INT8 文本编码器与 `Qwen-Image-2.1` BF16 VAE；开启 8 步 Turbo LoRA（`CFG 1.0`）时几秒内即可出结构草稿，关闭 Turbo 走 25–28 步则细节更稳定（另支持 Contrastive Anime 类微调权重对比选择）。
   - **阶段 2（二次元画风精修，`models\checkpoints\` + `ipadapter\` + `clip_vision\` + `controlnet\` + `inpaint\`）**：实测 `waiIllustriousSDXL` / `NoobAI-XL` 等 SDXL 二次元权重配合 `IP-Adapter Plus SDXL (ViT-H)`（参考原图肤色厚涂光影）、`ControlNet Union SDXL ProMax`（锁定线稿）与 `Fooocus Inpaint` 表现较稳定。
4. **心契之约 (`SpineInteractionUI`) 帧率暴降根因定位与实测修复**
   - **现象**：进入心契之约玩法时加载变慢且帧率暴降至 `< 20 FPS`，甚至未改图角色同样卡顿。
   - **根因（反编译 `spine-unity.dll` 与 `illust_dating*.prefab.bundle` 实证）**：心契之约每个预制体内置 `SkeletonUtility` 与 **1,267–1,309 个 `SkeletonUtilityBone` 骨骼组件**（例如 `illust_dating12` 含 1,267 根骨骼与 377 个 `CanvasRenderer`，`illust_dating14` 含 1,309 根骨骼），每帧调用 `SkeletonGraphic.Initialize(false)` **约 3,800–3,930 次**。旧版 `BD2ModLoader` 在 `Postfix_SkeletonGraphic_Initialize` 等 4 个生命周期 Hook 缺少 `Prefix` 快路径守卫，导致即便原版直接 `return;`，每帧仍对全部角色触发约 **3.5 万次** `ApplyToMaterial()`、上万次同步 `File.GetLastWriteTimeUtc()` 系统调用及最高约 **140 万次/帧** `ResolveTargetTextureForOriginal()`；同时 `LoadModTexture` 对非 PMA PNG 存在两次 GPU 上传。
   - **修复方案（已在 `BD2ModLoader.cs` 落地并编译验证）**：
     1. 为 `SpineAtlasAsset.GetAtlas`、`SkeletonDataAsset.GetSkeletonData`、`SkeletonGraphic.Initialize`、`SkeletonRenderer.Initialize` 增加零 native icall 的 `Prefix(out bool __state)` 守卫，已初始化的快速返回路径完全零开销跳过。
     2. 在 `ApplyToMaterial` 增加基于 `_modIndexGeneration` 的材质已检查缓存（仅在 `resolvedScope` 非空时缓存），并在开启文件监听时移除热路径 `File.GetLastWriteTimeUtc()` 系统调用。
     3. `LoadModTexture` 对直通 Alpha PNG 直接使用 `ImageConversion.LoadImage(tex, bytes, true)` 一次完成上传并释放 CPU 副本；`SyncSkeletonGraphicTextures` / `ResolveTargetTextureForOriginal` 改为纯 `O(1)` 字典查询，移除线性遍历 `Backups`；Slot 隐藏 Hook 首行增加 `HiddenRules.Count == 0` 短路与 `SkeletonDataAsset` 作用域缓存。
5. **实操调优经验**
   - 遇到部件边缘与相邻部位有接驳缝或色差时，优先 **`Alt+左键` 锁定邻居部件作为上下文参考 + 开启 Color Match**，对阶段 1 候选图点击「以此图继续优化」微调，比从头重抽更容易对齐边界。
   - 对同角色 `idle` / `motion` 等相似动作的不同部件，先做好一组后可挂载「跨动作参考图」引导下一动作保持五官/形态/肤色一致。
   - 独立配饰/遮挡物优先使用 `mods\hidden_slots.txt` 无损隐藏 Slot，避免误伤紧凑图集里的相邻像素。

---

## 构建与打包

仅依赖 Windows 自带 `.NET Framework 4.x csc.exe`，无需额外安装 Visual Studio 或 .NET SDK：

```powershell
# 编译 BepInEx 自研插件（含 BD2ModLoader.dll）
powershell -NoProfile -ExecutionPolicy Bypass -File client\plugins\build.ps1

# 仅重新编译根目录 BD2Launcher.exe
powershell -NoProfile -ExecutionPolicy Bypass -File launcher\build.ps1

# 打包内置便携 Python 的单文件 EXE、绿色免安装 ZIP 与热更新补丁 ZIP（输出到 dist\）
powershell -NoProfile -ExecutionPolicy Bypass -File launcher\build_release.ps1
# 或双击 launcher\build_release.bat（命令行加 --no-pause）
```

> 打包前自动执行合规门禁：白名单校验受控二进制文件，**严格拦截任何官服本体 DLL/EXE、任何 AI 模型权重（`.safetensors`/`.ckpt`/`.gguf` 等）以及 `mods\` 下任何非 `README.md` 文件**；同时校验所有 PowerShell 脚本均含 UTF-8 BOM 且通过 PS 5.1 语法解析。详细参数参见 [launcher/README.md](./launcher/README.md)。

---

## 目录结构

```text
.
├─ BD2Launcher.exe            # WPF GUI 启动器（.NET 4.x）
├─ launcher/                  # 启动器源码、环境初始化脚本、单文件壳与打包工具
├─ server/                    # 本地服务端（app.py / admin.py / routes / store / tools）
├─ client/                    # 双模式切换脚本、dnlib IL 补丁与 BepInEx 插件（含 BD2ModLoader）
├─ tools/                     # BD2 Mod Studio 骨架（mod_studio*.py/html/ps1、spine_atlas_tool.py、export_all_atlases.py、dump_spine_polygons.cs）
├─ mods/                      # 运行时 MOD 目录（仅含 README.md；本地 PNG/导出图均被 .gitignore 排除）
├─ data/protocol/             # 协议与表结构清单
├─ docs/                      # 协议分析与架构文档
└─ dist/                      # 打包产物输出目录（gitignored）
```

---

## 常用运维与自检

```powershell
# 服务端独立进程控制（443 + 8899）
powershell -NoProfile -ExecutionPolicy Bypass -File server\server_ctrl.ps1 -Action status

# Mod Studio 改图工作台控制（8199 + 8188）
powershell -NoProfile -ExecutionPolicy Bypass -File tools\mod_studio_ctrl.ps1 -Action status

# 切回官服原版客户端（或仅校验不修改）
powershell -NoProfile -ExecutionPolicy Bypass -File client\restore_original.ps1 -Verify
powershell -NoProfile -ExecutionPolicy Bypass -File client\launch.ps1 -Mode official -NoPause

# 热更同步检查 / 存档槽位 / 全量隔离回归校验
python server\tools\sync_official_hotfix.py --check
python server\tools\slot_ctl.py list
python server\tools\run_regression.py --suite all
```

---

## 开源协议与第三方声明

- **原创代码协议**：本项目所有原创源码采用 [PolyForm Noncommercial License 1.0.0](./LICENSE)（仅作个人非商业学习与研究用途，**严禁任何形式的收费转卖、商业分发或打包兜售**，禁止附带任何官方客户端二进制、专有资产、AI 模型权重或 MOD 成品图）。
- **独立原创与第三方组件**：本项目服务端、客户端插件、Mod Studio 工作台脚本与启动器均为独立实现，未抄袭或搬运其他 BD2 私有服项目源码；所使用/随附的第三方开源组件（`BepInEx` / `UnityDoorstop` [LGPL-2.1]、`CPython` [PSF-2.0]、`PyCryptodome` [BSD-2-Clause]、`dnlib` / `HarmonyX` / `MonoMod` / `Mono.Cecil` [MIT]）详见 [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md)。
