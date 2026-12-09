# 棕色尘埃2 单机自建服 GUI 启动器 (`BD2Launcher.exe`)

零代码门槛、开箱即用的桌面启动器，支持自动全盘检索游戏目录与官服缓存目录、内置便携 Python 打包，以及**官服 / 自建服**双模式一键隔离切换。

---

## 一、给朋友的极简使用方式（零代码 · 免装 Python）

通过 `launcher\build_release.ps1`（或双击 `launcher\build_release.bat`）会生成两份自包含发行包（已内置精简 Python 3.12 + `pycryptodome`、BepInEx 基础运行时、`dnlib.dll`、静态配表与本地服务端）：

- **单文件版 (`dist\BD2SelfHost-单文件版.exe`)**：发给朋友单个 `.exe`，双击后自动释放环境到 `%LocalAppData%\BD2SelfHost\app` 并启动；二次运行秒开，新版本覆盖升级时自动保留玩家已有存档与设置。
- **绿色免安装版 (`dist\BD2SelfHost-绿色免安装版.zip`)**：解压后双击 `BD2Launcher.exe` 即可。

### 3 步开玩

1. **双击 `BD2SelfHost-单文件版.exe`**（或解压版 `BD2Launcher.exe`，可在界面底部点「创建桌面快捷方式」生成桌面图标）。
2. **首次点击「打开自建服客户端」**
   - 启动器会自动检索电脑上的 **BD2 游戏安装路径** 与 **BD2 官服缓存路径**；若未搜到游戏目录，会自动弹出文件夹选择框（选到含 `BrownDust II.exe` 的文件夹）。
   - 首次运行会自动提示并执行环境准备（信任本地 HTTPS 证书、建立双模式存档隔离、修正游戏目录完整性权限，系统弹出管理员授权请点「是」），完成后直接拉起本地服务端并进入游戏。
3. **日常游玩与切换**
   - **打开自建服客户端**：自动同步官服热更（可在设置里开关）、拉起本地服务端 `443/8899` 并启动游戏。
   - **打开官服客户端**：自动还原官版 `Assembly-CSharp.dll`、停用本地插件并切回官服独立存档，安全连官服。
   - **服务端管理后台**：若服务端未启动则自动拉起，并在默认浏览器打开 `http://127.0.0.1:8899/admin`。

---

## 二、路径配置与 7 项环境自检

点击启动器工具栏的 **「路径与环境设置」** 可查看或手动覆盖目录配置：

- **BD2 游戏安装路径**（`config.json -> game_dir`）：含 `BrownDust II.exe` 的目录；留空时自动从卸载注册表与所有固定盘符（`Neowiz` / `Steam` / `Games`）检索。
- **BD2 官服缓存路径**（`config.json -> cache_dir`）：通常为 `<盘符>:\Gamfs_BrownDust II`；留空时自动按同盘符与全盘检索。
- **Python 3.10+ 运行时**（`config.json -> python_exe`）：发行包内置的 `runtime\python\python.exe` 会自动识别，留空即可。
- **「自动检索路径」按钮**：一键清空手动填写的目录覆盖并重新执行全盘检索与回填。
- **7 项环境自检清单**：
  1. 游戏客户端目录 (`BrownDust II.exe`)
  2. 官服资源缓存目录 (`Gamfs_BrownDust II`)
  3. Python 3.10+ 运行时（含 `Crypto.Cipher.AES` 可导入校验）
  4. 本地 HTTPS 证书（`LocalMachine\Root` 或 `CurrentUser\Root`）
  5. 双模式存档隔离（`LocalLow\Gamfs\BrownDust II` NTFS Junction）
  6. 游戏目录完整性权限（Medium Integrity）
  7. `hosts` 文件纯净度（确认无残留劫持行）

---

## 三、构建与打包指南

仅依赖 Windows 自带 `.NET Framework 4.x csc.exe` 与 `powershell.exe` 5.1：

| 脚本 / 文件 | 用途 |
|---|---|
| `build.ps1` | 仅编译启动器源码 `BD2Launcher.cs` 生成根目录 `BD2Launcher.exe` |
| `build_release.ps1` | 组装纯净运行环境（内置精简 Python 3.12 + `pycryptodome`、服务端代码与 `state\*.py`、静态表、BepInEx 基础运行时、`dnlib.dll`）并生成 `dist\BD2SelfHost-单文件版.exe` 与 `dist\BD2SelfHost-绿色免安装版.zip` |
| `build_release.bat` | 一键打包批处理包装（支持资源管理器双击运行，命令行传 `--no-pause` 可跳过末尾暂停） |

### 内置升级保留清单与单文件调试参数

单文件版自解压壳 (`BD2SelfHostPackStub.cs`) 支持以下命令行参数：
- `--extract-dir <目录>`：指定释放目录（默认 `%LocalAppData%\BD2SelfHost\app`）
- `--no-launch`：仅解压与校验，不拉起 `BD2Launcher.exe`
- `--force-extract`：忽略 `.payload_sha256` 标记强制重新释放

覆盖更新时若目标已存在以下玩家/运行期文件会自动跳过保留：
`server/state/*`（不含 `*.py`）、`server/config/live_ops.json`、`client/state/*`、`client/profiles/*`、`backups/*`、`launcher/config.json`。

---

## 四、目录文件清单

- `BD2Launcher.cs`：原生 C# 5.0 WPF GUI 启动器源码。
- `BD2SelfHostPackStub.cs`：单文件版 WPF 自解压启动壳源码（流式校验载荷 SHA-256、平滑进度条与秒开快速通道）。
- `app.manifest`：PerMonitorV2 High-DPI 清单。
- `build.ps1` / `build_release.ps1` / `build_release.bat`：编译与发行打包脚本。
- `setup_env.ps1`：7 项前置环境检测（JSON 输出）与按需 UAC 提权一键初始化脚本。
- `create_launcher_shortcut.ps1`：在桌面创建「棕色尘埃2 启动器」快捷方式。
- `config.json`（本地自动生成，不进 git）：保存 `game_dir`、`cache_dir`、`python_exe`、`skip_hotfix_sync` 配置。
