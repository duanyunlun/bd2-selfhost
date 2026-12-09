# BD2 自建服研究仓（BrownDust II Self-Host）

棕色尘埃2（Brown Dust II，PC 2.40.16）**单机自建服务端**、**双模式无损切换系统**与**零依赖桌面 GUI 启动器**仓库。

> **合规与安全声明（铁律）**：本仓库及打包脚本产物中**严禁也不包含任何官方游戏客户端本体文件（`.exe` / `Assembly-CSharp.dll` / `UnityPlayer.dll` 等受版权保护的官服二进制文件或音画资源）**；仅包含自建服务端源码、自研开源插件、`BD2Launcher.exe` 启动器源码与运行工具，并通过 `.gitignore` 及 `build_release.ps1` 打包前自动门禁双重拦截。使用者须自行通过官方渠道安装正版游戏客户端，仅用于个人学习与离线研究。

---

## 极简上手（零代码 · 朋友即玩）

### 方式一：单文件即玩包 / 绿色免安装包（推荐发给朋友，免装 Python）
通过打包脚本会在 `dist\` 生成两份完全自包含的发行包（已内置精简便携 Python 3.12 + `pycryptodome`、BepInEx 基础运行时、`dnlib.dll` 与全部静态配表，不含本机个人存档与隐私路径）：

1. **单文件版 (`dist\BD2SelfHost-单文件版.exe`)**：
   - 发给朋友单个 `.exe` 即可，双击后自动释放独立运行环境到 `%LocalAppData%\BD2SelfHost\app` 并拉起启动器。
   - 二次运行直接秒开；日后覆盖新版 `.exe` 升级时，会自动保留朋友自己的服务端存档、客户端缓存/配置与 `launcher\config.json`。
2. **绿色免安装版 (`dist\BD2SelfHost-绿色免安装版.zip`)**：
   - 解压到任意文件夹，双击里面的 `BD2Launcher.exe` 即可。

### 方式二：在本仓库直接运行
直接双击根目录的 **`BD2Launcher.exe`**（无需额外安装 .NET SDK 或 PowerShell 7）：

1. **三大核心按钮**
   - **打开自建服客户端**：自动全盘检索游戏目录（若未找到会弹窗引导选择含 `BrownDust II.exe` 的目录）、首次运行一键完成环境初始化（信任本地证书 / 双模式存档目录隔离 / 目录权限）、增量同步官服热更内容并拉起本地服务端 `443/8899`，随后启动游戏。
   - **打开官服客户端**：自动调用 `client\switch_official.ps1` 还原官方原版 `Assembly-CSharp.dll`、停用本地拦截插件并切回官服存档目录，安全登录与更新。
   - **服务端管理后台**：若本地服务端未运行会自动拉起，并在浏览器打开 `http://127.0.0.1:8899/admin`（支持存档槽位管理、角色/服装/道具发放、邮件投递、卡池/活动/通行证/公告运营控制）。
2. **路径与环境设置（自动检索 + 手动覆盖）**
   - 启动器默认通过注册表与全固定磁盘自动检索以下两个路径，通常**留空即可自动识别**；如果朋友电脑把游戏或缓存装在了非常规目录，也可点击 **「路径与环境设置」** 手动「浏览...」指定（或点「自动检索路径」恢复全盘检测）：
     - **BD2 游戏安装路径**：包含 `BrownDust II.exe` 的目录（对应 `launcher\config.json` 的 `game_dir`）。
     - **BD2 官服缓存路径**：官方资源缓存目录，通常为 `<盘符>:\Gamfs_BrownDust II`（对应 `cache_dir`）。
   - 同时展示 7 项环境自检（游戏目录 / 官服资源缓存目录 / Python 运行时 / 本地 HTTPS 证书 / 双模式存档隔离 / 目录完整性权限 / `hosts` 纯净度）与 **「一键初始化 / 修复环境」** 按钮。
3. **日常辅助工具栏**
   - 支持一键 **启动 / 重启服务端**、**停止服务端**、**创建桌面快捷方式**（「棕色尘埃2 启动器」）以及实时查看 UTF-8 **运行日志**。

---

## 打包 GUI 与制作朋友发行包

所有编译与打包工具仅依赖 Windows 自带 `.NET Framework 4.x csc.exe` 与系统自带 `powershell.exe` 5.1：

```powershell
# 1) 仅重新编译启动器 BD2Launcher.exe（修改 launcher\BD2Launcher.cs 后执行）
powershell -NoProfile -ExecutionPolicy Bypass -File launcher\build.ps1

# 2) 一键打包「单文件版 EXE」+「绿色免安装版 ZIP」（输出至 dist\）
powershell -NoProfile -ExecutionPolicy Bypass -File launcher\build_release.ps1
#    或直接在资源管理器双击：launcher\build_release.bat（命令行可加 --no-pause）
```

**打包前置与可选参数：**
- 前置要求：本机已有可用的 Python 3.10+（已安装 `pycryptodome`，会自动裁切拷贝至发行包内）、`tools\bin\dnlib\lib\net45\dnlib.dll`、`backups\bepinex`（或已安装 BepInEx 的游戏目录）与 `analysis\export\` 静态配表。
- 可选参数：`build_release.ps1 -OutDir <输出目录> -PythonSourceDir <自定义 Python 目录>`。
- 输出产物：`dist\BD2SelfHost-单文件版.exe` 与 `dist\BD2SelfHost-绿色免安装版.zip`（`dist\` 已加入 `.gitignore`，不会提交入库）。

---

## 目录结构

```
BD2SelfHost\
├─ BD2Launcher.exe           零依赖 WPF GUI 启动器（官服/自建服切换、后台、路径设置）
├─ launcher\                 启动器源码、环境自检与单文件打包工具（详情见 launcher\README.md）
│   ├─ BD2Launcher.cs        启动器源码（C# 5.0 / .NET 4.x WPF）
│   ├─ BD2SelfHostPackStub.cs 单文件自解压壳源码（BD2SFX01 + SHA-256 校验）
│   ├─ build.ps1             编译 BD2Launcher.exe
│   ├─ build_release.ps1/.bat 一键生成单文件 EXE 与绿色免安装 ZIP
│   ├─ setup_env.ps1         7 项环境自检与 UAC 按需提权一键初始化
│   └─ create_launcher_shortcut.ps1 创建桌面快捷方式
├─ dist\                     发行打包输出（单文件 EXE + 绿色免安装 ZIP，不进 git）
├─ server\                   本地服务端（Python，游戏端 HTTPS 443 + Admin 后台 8899）
│   ├─ app.py                主入口（ThreadingHTTPServer + TLS/HTTP 双端口）
│   ├─ admin.py / admin_ui.html Web 管理后台后端与控制台界面
│   ├─ server_ctrl.ps1       独立后台进程启停控制（WMI 脱离终端生命周期）
│   ├─ routes\               按业务域拆分的协议路由
│   ├─ domain\ / projectors\ / store\ 状态机、投影层与 SQLite 持久化层
│   ├─ gamedata\ / packdata.py / starter.py 静态配表加载与新号模板
│   ├─ state\                运行状态 bd2.sqlite3 等（不进 git，仅保留 *.py 源码）
│   └─ tools\                热更同步 (sync_official_hotfix.py)、存档管理 (slot_ctl.py)、回归校验 (verify_admin_all.py)
├─ client\                   客户端切换脚本、IL 补丁与 BepInEx 插件（可无损回滚）
│   ├─ env_config.ps1        跨机器动态路径解析（注册表 + 全盘自动检索安装目录与缓存目录）
│   ├─ launch.ps1            模式切换 + 热更同步 + 启动客户端一体化脚本
│   ├─ switch_private.ps1 / switch_official.ps1 / profile_lib.ps1 双模式存档与 PlayerPrefs 隔离切换
│   ├─ apply_private.ps1 / restore_original.ps1 / deploy_plugins.ps1 / fix_integrity.ps1
│   ├─ patches\              dnlib IL 补丁（patch_only_neon / patch_iap / patch_login_bypass）
│   ├─ plugins\              BepInEx 插件（BD2CacheRedirect / BD2CefFix / BD2HostRewrite / BD2Trace / BD2UiBridge 等）
│   ├─ bepinex-base\         可选本地 BepInEx 基础备份（打包时自动从 backups\bepinex 提取）
│   ├─ profiles\ / state\    官服与自建服隔离注册表存档 / LocalLow 目录（不进 git）
│   └─ manifest.json         官方客户端基准哈希清单
├─ analysis\                 导出的游戏配置表 JSONL 与 db-index.csv（不进 git；打包时打入发行包）
├─ data\                     协议定义与官方样本（部分大型样本不进 git）
├─ backups\                  原版 Assembly-CSharp.dll 与 BepInEx 备份（不进 git）
└─ tools\bin\                dnlib 等构建工具（不进 git）
```

---

## 命令行运维与自检

一般玩家直接双击 [BD2Launcher.exe](file:///D:/BD2SelfHost/BD2Launcher.exe) 即可；开发与排障也可直接用命令行（兼容 PowerShell 5.1 与 PowerShell 7）：

```powershell
# 切换到自建服并启动游戏
powershell -NoProfile -ExecutionPolicy Bypass -File client\launch.ps1 -Mode private -NoPause

# 还原官方原版 DLL、清理拦截插件并切回官服存档
powershell -NoProfile -ExecutionPolicy Bypass -File client\launch.ps1 -Mode official -NoPause
# 仅校验官方原版还原状态（不修改文件）
powershell -NoProfile -ExecutionPolicy Bypass -File client\restore_original.ps1 -Verify

# 独立控制本地服务端（443 + 8899）
powershell -NoProfile -ExecutionPolicy Bypass -File server\server_ctrl.ps1 -Action status
powershell -NoProfile -ExecutionPolicy Bypass -File server\server_ctrl.ps1 -Action restart

# 增量同步官服热更配置表与资源缓存（自动遵循 BD2_GAME_DIR / BD2_CACHE_DIR）
python server\tools\sync_official_hotfix.py --check

# 管理多存档槽位与 Admin 全端点回归校验
python server\tools\slot_ctl.py list
python server\tools\verify_admin_all.py
```

---

## 关键技术结论

| 主题 | 说明 |
|---|---|
| 域名改写与代理兼容 | 自建服通过 BepInEx 插件 `BD2HostRewrite` 在客户端进程内将官服域名重写至 `https://localhost/`，**不修改系统 `hosts`、不改系统代理**，不影响用户代理工具或官服切换 |
| 双模式数据与缓存隔离 | `LocalLow\Gamfs\BrownDust II` 通过 NTFS Junction 在 `client\state\official` 与 `client\state\private` 间切换；资源缓存由 `BD2CacheRedirect` 隔离，并复用官服缓存硬链接避免重复下载 16GB 资源 |
| 线路协议格式 | `PUT /<Endpoint>`，body = Base64(protobuf)；响应 `data = Base64(AES-256-CBC(Base64(protobuf)))`，IV 全 0；`LoginUser` / `JoinUser` 使用固定密钥 `abcdefghijkrstuv024680wxyzlmnopq`，其余使用会话 `UserKey` |
| 客户端 IL 补丁 | 仅对 `Assembly-CSharp.dll` 应用三项补丁（Neon 登录短路、IAP 回调直通、AES 空 key 兜底）并缓存成品哈希以便秒级切换 |
