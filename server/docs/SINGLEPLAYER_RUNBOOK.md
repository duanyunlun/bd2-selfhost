# 棕色尘埃2 单机运行手册（自建服务器）

> ## ⚠️ 铁律：只有在"没人改代码"时才能启动游戏做验收
>
> 用户明确要求（2026-12-06）：
> **必须等我和子代理都完成任务、代码处于静止状态，才启动游戏让用户测试。**
> 否则用户测的是"改到一半的代码"，结果没有意义，还会浪费他的时间。
>
> 启动前必须逐条确认：
>
> 1. `list_agents` 里 `bd2-server` 等子代理状态是 **inactive**（不是 running）
> 2. 没有正在进行的代码改动（`git status` 干净，或至少没人正在写）
> 3. 没有后台 job 在跑构建/测试
> 4. 443 实例**是我刚起的**（不是子代理遗留的）
> 5. `curl --resolve mt.bd2.pmang.cloud:443:127.0.0.1 https://mt.bd2.pmang.cloud/ServerNowTime` 返回 200
>
> 违反任意一条 → 不要启动，等子代理汇报完成。

> 最后验证：2026-12-06 11:10，官方原版客户端 + 自建服务器，**成功进入游戏并播放序章剧情**。
> 实测数据：CDN 请求 262 条 / **0 个 404** / 累计下载 461 MB；接口 34 个响应，0 个真实错误。

---

## 一、当前架构

```
官方客户端（只打了 3 处 IL 补丁，见第三节）
        │  hosts: mt/api/dl.bd2.pmang.cloud → 127.0.0.1
        │  TLS: 自签证书（已装进 Windows 受信任根）
        ▼
server2（Python，443/8443 协议 + 8899 调试台）
        │  接口：39 角色 / 76 道具 / 43 服装（可随时用控制台加）
        │  资源：直接托管 D:\BD2SelfHost\cdn\official（11,590 个 bundle，硬链接，不占额外空间）
        ▼
游戏正常运行
```

---

## 二、一键启动

双击 `D:\Neowiz\单机启动.cmd`。它会：

1. 检查并提示 hosts 三条映射是否存在
2. 关闭系统代理（Hiddify 等会拦截 Unity 的 HTTP 请求）
3. 若服务器没在跑，就启动 `server2\app.py --tls --port 443`
4. 用 `explorer.exe` 拉起游戏（**不要用脚本直接 Start-Process**，会因 job object 让 CEF 崩）

**注意**：Hiddify 本身可以开着，但**系统代理开关必须关**，否则客户端会走 `127.0.0.1:12334`，连不到我们的服务器（表现为"与服务器断开连接 (-8)"）。

---

## 三、客户端改动清单（共 3 处 IL 补丁）

只改 `BrownDust II_Data\Managed\Assembly-CSharp.dll`，当前哈希 `0AEED426`（54,499,328 B）。
原始哈希 `1F4C8DDE`（54,544,896 B）。

| # | 位置 | 改动 | 目的 |
|---|---|---|---|
| 1 | `IntroUI` 的维护信息回调 `[4b]` | Neon 平台登录短路，直接走 `SendMaintenanceInfo(true)` | 跳过官方登录（不需要官服账号） |
| 2 | `PlatformManager.GetProductAsync` | 方法体改为「立即调用 success 回调、零商品」 | 去掉支付 SDK 的 180 秒商品超时弹窗 |
| 3 | `PlatformManager.RetryUnfinishedPurchaseAsync` | 方法体改为「直接 return」 | 跳过未完成订单检查（它会因为 Neon 未初始化抛异常） |

补丁脚本：`server2\tools\`（`patch_only_neon.ps1` 等，见 `PROGRESS.md §8`）

**还原游戏到官方原版**：

```powershell
pwsh "D:\BD2SelfHost\server\tools\finish_realtest.ps1"
# 或手动从 D:\Neowiz\BD2_gamedir_backup_20261206-095102\ 拷回 5 个文件
```

---

## 四、服务器

```powershell
cd /d D:\BD2SelfHost\server
python -u app.py --tls --port 443
```

- 协议端口：**443**（TLS，证书 CN = `mt.bd2.pmang.cloud`，SAN 含 api/dl/localhost/127.0.0.1）
- 调试台：<http://127.0.0.1:8899/admin>（搜角色、加角色、加金币、全解锁）
- 日志：`logs\requests-*.jsonl`（接口）、`logs\cdn.log`（资源下载）

### 重要：资源托管已指向 `D:\BD2SelfHost\cdn\official`

`config\server.json` 里 `cdn.root_dir = D:\BD2SelfHost\cdn\official`。
**不要改回 `D:\BD2SelfHost\cdn\local-flat`** —— 那边是扁平哈希名（`{hash}.bundle`），而客户端请求的是
`{可读名}_{哈希}.bundle`，必然 404（这个坑我们踩过，表现为"扇形进度条不动 / Request timeout"）。

---

## 五、已验证的能力

| 项 | 状态 |
|---|---|
| 登录（免官服账号，固定 UID 32000001） | ✅ |
| 首屏 58 项批量数据 | ✅ |
| 进卡带 / LoadingUI / 场景加载 | ✅ |
| 资源包下载（262 请求 0 失败） | ✅ |
| 序章剧情播放与推进 | ✅ |
| 角色/道具/服装数据（39/76/43） | ✅ |
| 支付 / 抽卡 / 商城 | ❌ 已主动关闭（不需要） |
| 战斗 | ⏳ 未验证（BattleEnter/Start/End 简化实现已就绪） |

---

## 六、常见问题

| 现象 | 原因 | 处理 |
|---|---|---|
| 与服务器断开连接 (-8) | 系统代理开着，请求走了代理 | 关掉系统代理开关 |
| 卡在黑色启动画面 | 服务器没起来 | 确认 443 在监听 |
| 扇形进度条不动 / Request timeout | CDN 路径映射错（指向了 BD2Local） | `cdn.root_dir` 必须是 `D:\BD2SelfHost\cdn\official` |
| 支付失败弹窗（180s, products=60） | IAP 补丁没生效 | 检查 DLL 哈希是 `0AEED426` |
| 弹「设置补丁路径」 | 资源缓存被清过 | 点**确认**（存到 D 盘） |
| 白屏 / WebView 崩溃 | CEF 崩溃 | 需要 BepInEx 的 `--no-sandbox`（见 BD2_bepinex_backup） |

---

## 七、文件索引

| 路径 | 说明 |
|---|---|
| `server2\app.py` | 服务器入口 |
| `server2\routes\` | 各模块接口实现 |
| `server2\state\player.json` | 玩家存档（可手改，也可用调试台） |
| `server2\data\templates\` | 160 个从官服还原的原始响应字节 |
| `server2\docs\PROGRESS.md` | 开发进度、已实现端点、已知问题 |
| `server2\docs\LOGIN_CHAIN.md` | 登录链路取证（含源码行号） |
| `server2\logs\cdn.log` | 资源下载日志 |
| `D:\BD2SelfHost\cdn\official` | 资源包（可读名布局，服务端直接托管） |
| `D:\Gamfs_BrownDust II` | 客户端自身缓存（硬链接源数据，勿删） |
