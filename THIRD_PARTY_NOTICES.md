# Third-Party Notices & Originality Statement

## 1. 原创性与非官方声明（Originality & Non-Affiliation）

- **独立原创声明**：`BD2SelfHost` 仓库中的全部服务端代码（`server/`）、客户端 BepInEx 插件源码（`client/plugins/*.cs`）、IL 补丁脚本（`client/patches/`）、桌面启动器（`launcher/`）与自动化工具，均为作者基于本地客户端公开运行时分析与协议抓包**从零独立编写**，**未复制、搬运或修改任何第三方 BD2（Brown Dust II）开源/闭源私有服项目的源码**。
- **版权归属声明**：本项目仅用于个人技术学习、本地离线研究与非商业交流，与 **NEOWIZ**、**GAMFS N** 无任何官方关联、背书或合作关系。《Brown Dust II / 棕色尘埃 2》及其游戏客户端程序、美术资源、音频与商标版权均归原权利人所有。本仓库及 Release 发行包不包含任何官方游戏客户端可执行文件或专有 DLL。
- **开源协议说明**：本项目全部原创代码采用 **[PolyForm Noncommercial License 1.0.0](./LICENSE)** 许可：**免费开源、严禁任何形式的商业贩卖、付费打包或倒卖**（包括但不限于闲鱼、淘宝、拼多多、网盘收费群等二手/电商渠道；个人免费学习、修改与非商业分发须保留原版权与协议文本；软件按“现状”提供，不承担任何担保责任）。

---

## 2. 第三方开源组件清单（Third-Party Components）

本项目在开发与发行包（`Standalone` / `Portable`）中集成或调用了以下第三方开源软件，均保留其原版权与开源许可协议：

| 组件名称 | 用途说明 | 版本 | 开源协议 | 上游源码仓库 |
|---|---|---|---|---|
| **BepInEx** | 客户端插件加载框架与运行时托管 | `v5.4.23+` | **LGPL-2.1** | https://github.com/BepInEx/BepInEx |
| **UnityDoorstop** | `winhttp.dll` 进程入口引导注入 | `v4.4.0` | **LGPL-2.1** | https://github.com/NeighTools/UnityDoorstop |
| **HarmonyX** | .NET 运行时方法 Hook 框架 | 随 BepInEx | **MIT** | https://github.com/BepInEx/HarmonyX |
| **MonoMod** | 运行时 Detour 与 IL 修改库 | 随 BepInEx | **MIT** | https://github.com/MonoMod/MonoMod |
| **Mono.Cecil** | .NET 程序集读取与元数据检视 | 随 BepInEx | **MIT** | https://github.com/jbevain/cecil |
| **dnlib** | 编译期 / 切换期 .NET IL 静态补丁库 | `.NET 4.5` | **MIT** | https://github.com/0xd4d/dnlib |
| **CPython** | 发行包内嵌精简便携 Python 运行时 | `3.12` | **PSF-2.0** | https://github.com/python/cpython |
| **PyCryptodome** | AES-256-CBC 协议加解密支持 | `4.x` | **BSD-2-Clause & Public Domain** | https://github.com/Legrandin/pycryptodome |

### 关于 LGPL-2.1 合规边界的说明

`BepInEx` 与 `UnityDoorstop` 采用 **GNU Lesser General Public License v2.1 (LGPL-2.1)** 许可。本项目中所有自研插件（`client/plugins/BD2*.cs`）均作为独立动态程序集通过 BepInEx 公开插件 API 运行；发行包中仅以**未修改的原样上游二进制文件**形式随附 `BepInEx` 核心组件与 `winhttp.dll`（UnityDoorstop），并在此处明确标注其上游源码获取地址。使用者可随时自行从上述上游仓库重新编译或替换对应 LGPL-2.1 组件。
