# BD2SelfHost

**简体中文** | [English](./README_EN.md)

[![Release](https://img.shields.io/github/v/release/duanyunlun/bd2-selfhost)](https://github.com/duanyunlun/bd2-selfhost/releases)
[![License: PolyForm Noncommercial 1.0.0](https://img.shields.io/badge/License-PolyForm_Noncommercial_1.0.0-orange.svg)](./LICENSE)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11%20x64-blue)](https://github.com/duanyunlun/bd2-selfhost)
[![Python](https://img.shields.io/badge/python-3.10%2B-3776AB)](https://github.com/duanyunlun/bd2-selfhost)
[![Launcher](https://img.shields.io/badge/.NET%20Framework-4.x%20WPF-512BD4)](./launcher/BD2Launcher.cs)

棕色尘埃 2（Brown Dust II，PC `2.40.16`）单机自建服务端、客户端无损切换工具链与零依赖 WPF 桌面启动器。

> **合规与免费声明**：本仓库及所有 Release 发行包**完全免费开源，严禁任何商业贩卖、付费打包或二手平台倒卖（若为付费购得，请立即申请退款并举报）**；同时**严禁且不包含**任何官方游戏客户端 `.exe`、受版权保护的 `.dll`（如 `Assembly-CSharp.dll`）或官方音画资源（由 `.gitignore` 与 `build_release.ps1` 门禁双重校验）。仅包含自建服务端、自研插件源码、启动器源码与构建工具；使用前需自行安装官方 PC 客户端，仅限个人学习与离线研究。

---

## 核心特性

- **本地 HTTPS 服务端 + 实时 TCP/UDP 网关**：纯 Python 标准库实现协议分发、AES-256-CBC 加密信封与多槽位 SQLite 状态管理（`:443` + `:9900`），覆盖单机全玩法与好友/助战/公会讨伐/PvP/房聊联机。
- **游戏内原生账号系统与 RBAC 控制台**：`BD2AuthBridge` 提供游戏内账号密码登录/注册/记住密码/切换账号原生 UI，并严格按注册账号隔离游戏存档；内置 Web 控制台（`http://127.0.0.1:8899/admin`）支持管理员 RBAC、跨账号代管、邮件/资产发放、Live-Ops 配置、GM 8 项调试面板与**服务端基线快照一键还原**。
- **官服 / 自建服无损双模式隔离**：基于 `BepInEx`（`BD2HostRewrite` 进程内域名改写、`BD2CacheRedirect` 资源缓存隔离与硬链接复用）与 NTFS Junction 隔离 `LocalLow` 数据，**不修改系统 `hosts` 与代理设置**。
- **零依赖图形化启动器 (`BD2Launcher.exe`)**：原生 C# 5.0 WPF 实现，支持自动全盘检索或手动配置 **BD2 安装路径** 与 **官服缓存路径**、7 项环境自检、UAC 按需提权初始化。
- **自包含发行打包**：支持一键构建内置便携 Python 3.12（含 `pycryptodome`）与 `dnlib.dll` 的单文件自解压 `.exe` 及绿色 `.zip`。

---

## 快速开始

### 1. 直接使用（零环境依赖）

前往 [Releases](https://github.com/duanyunlun/bd2-selfhost/releases) 下载任意一份发行包：

- `BD2SelfHost-*-Standalone.exe`：双击自动释放独立运行环境到 `%LocalAppData%\BD2SelfHost\app` 并启动；覆盖升级自动保留玩家存档与配置。
- `BD2SelfHost-*-Portable.zip`：解压后双击 `BD2Launcher.exe`。

点击界面 **「打开自建服客户端」** 即可完成首次初始化与启动；可通过 **「路径与环境设置」** 查看或覆盖游戏安装/缓存路径。

### 2. 开发环境运行

前置需求：Windows 10/11 x64、Python 3.10+（`pip install pycryptodome`）、Windows PowerShell 5.1+（或 PowerShell 7）、已安装的官方 PC 客户端。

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

## 构建与打包

仅依赖 Windows 自带 `.NET Framework 4.x csc.exe`，无需额外安装 Visual Studio 或 .NET SDK：

```powershell
# 仅重新编译根目录 BD2Launcher.exe
powershell -NoProfile -ExecutionPolicy Bypass -File launcher\build.ps1

# 打包内置便携 Python 的单文件 EXE 与绿色免安装 ZIP（输出到 dist\）
powershell -NoProfile -ExecutionPolicy Bypass -File launcher\build_release.ps1
# 或双击 launcher\build_release.bat（命令行加 --no-pause）
```

> 打包前会自动校验待打包目录，如检测到任何官服本体二进制文件将直接中止构建。详细打包参数与自解压壳调试开关参见 [launcher/README.md](./launcher/README.md)。

---

## 目录结构

```text
.
├─ BD2Launcher.exe            # WPF GUI 启动器（.NET 4.x）
├─ launcher/                  # 启动器源码、环境初始化脚本、单文件壳与打包工具
├─ server/                    # 本地服务端（app.py / admin.py / routes / store / tools）
├─ client/                    # 双模式切换脚本、dnlib IL 补丁与 BepInEx 插件
├─ data/protocol/             # 协议与表结构清单
├─ docs/                      # 协议分析与架构文档
└─ dist/                      # 打包产物输出目录（gitignored）
```

---

## 常用运维与自检

```powershell
# 服务端独立进程控制（443 + 8899）
powershell -NoProfile -ExecutionPolicy Bypass -File server\server_ctrl.ps1 -Action status

# 切回官服原版客户端（或仅校验不修改）
powershell -NoProfile -ExecutionPolicy Bypass -File client\restore_original.ps1 -Verify
powershell -NoProfile -ExecutionPolicy Bypass -File client\launch.ps1 -Mode official -NoPause

# 热更同步检查 / 存档槽位 / Admin 与联机回归校验
python server\tools\sync_official_hotfix.py --check
python server\tools\slot_ctl.py list
python server\tools\verify_admin_all.py
python server\tools\verify_multiplayer_all.py
```

---

## 开源协议与第三方声明

- **原创代码协议**：本项目所有原创源码采用 [PolyForm Noncommercial License 1.0.0](./LICENSE)（仅作个人非商业学习与研究用途，**严禁任何形式的收费转卖、商业分发或打包兜售**，禁止附带任何官方客户端二进制或专有资产）。
- **独立原创与第三方组件**：本项目服务端、客户端插件与启动器均为独立实现，未抄袭或搬运其他 BD2 私有服项目源码；所使用/随附的第三方开源组件（`BepInEx` / `UnityDoorstop` [LGPL-2.1]、`CPython` [PSF-2.0]、`PyCryptodome` [BSD-2-Clause]、`dnlib` / `HarmonyX` / `MonoMod` / `Mono.Cecil` [MIT]）详见 [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md)。
