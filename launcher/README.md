# 棕色尘埃2 单机自建服 GUI 启动器 (`BD2Launcher.exe`)

零代码门槛、开箱即用的桌面启动器，支持自动检测游戏目录、自动拉起后台、以及**官服 / 自建服**双模式一键隔离切换。

## 给朋友的极简使用方式（零代码 · 免装 Python）

通过 `launcher\build_release.ps1` 会生成两份自包含发行包（已内置精简 Python 3.12 + `pycryptodome`、BepInEx 基础运行时、`dnlib.dll` 与本地服务端）：

- **单文件版 (`dist\BD2SelfHost-单文件版.exe`)**：发给朋友单个 `.exe`，双击即可自动释放到 `%LocalAppData%\BD2SelfHost\app` 并启动启动器；二次启动秒开，升级覆盖时自动保留朋友自己的存档与配置。
- **绿色免安装版 (`dist\BD2SelfHost-绿色免安装版.zip`)**：解压后双击 `BD2Launcher.exe` 即可。

### 3 步开玩

1. **双击 `BD2SelfHost-单文件版.exe`**（或解压版 `BD2Launcher.exe`，可在界面里点「创建桌面快捷方式」）。
2. **首次点「打开自建服客户端」**
   如果没自动搜到《棕色尘埃2》目录，会自动弹出文件夹选择框（选到含 `BrownDust II.exe` 的目录），随后提示一次一键环境配置（安装本地证书与存档隔离，Windows UAC 请点「是」）。
3. **日常游玩与切换**
   - **打开自建服客户端**：自动同步热更、拉起本地服务端并启动游戏。
   - **打开官服客户端**：自动还原官版 DLL 并切回官服独立存档，安全连官服。
   - **服务端管理后台**：未开服务端时自动拉起并在浏览器打开 `http://127.0.0.1:8899/admin`。

## 目录文件说明

- `BD2Launcher.cs`：原生 C# WPF GUI 启动器源码（仅依赖 Windows 内置 .NET Framework 4.x，无需安装 SDK）。
- `BD2SelfHostPackStub.cs`：单文件版自解压启动壳源码（SHA-256 校验、断点/覆盖保留玩家存档、秒开跳过）。
- `build.ps1`：一键编译生成根目录 `BD2Launcher.exe`。
- `build_release.ps1`：打包自包含单文件版 `.exe` 与绿色免安装版 `.zip`（输出到 `dist\`）。
- `setup_env.ps1`：6 项前置环境检测（游戏目录 / Python / HTTPS 证书 / 存档 junction 隔离 / 目录完整性 / hosts）与一键初始化脚本。
- `create_launcher_shortcut.ps1`：在桌面生成「棕色尘埃2 启动器」快捷方式。
- `config.json`（本地自动生成，不进 git）：保存本机自定义的游戏目录、Python 路径与热更同步开关。
