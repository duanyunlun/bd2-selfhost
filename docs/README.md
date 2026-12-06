# Brown Dust II 本地私有服务器（可手调）

> 目标：让《棕色尘埃 II》客户端连到**本机私有服**，并在断网时也能进游戏、体验内容。
> 所有数值都放在 `server/config/` 与 `analysis/export/` 里，可直接改。

---

## 一、结论：可行，且比预期乐观

客户端是"瘦客户端 + 服务端下发一切"的架构。逆向后的三个关键判断：

| 问题 | 结论 | 依据 |
|---|---|---|
| 战斗是不是服务端算的？ | **不是**。服务端只下发 `BattleRandomSeed`，收 `BattleEndRequest`（胜负/伤害由客户端算），校验开关 `IsBattleVerifyOn` 默认关 | `02-请求封装与接口清单.md` |
| 内容数据在不在本地？ | **在**，且已全部导出：91 个库 / 4182 表 / 78 万条记录 | `03-数据表解密.md` |
| 资源要不要重新下？ | **不用**，本地已有 16.26 GB 的 Unity 缓存，非语音远程 bundle 命中率 **100%** | `04-资源分发与本地缓存.md` |

剩下要写的就是"按客户端期望的格式回话"，接口总量 664 个，其中 **P0 仅 71 个**。

---

## 二、已勘明的协议（可直接照此实现）

```
HTTP 方法   PUT
URL         {GameServerInfo} + 消息名去掉 "Request"      # base 必须以 / 结尾
请求体      Base64( AES256CBC( Base64(protobuf) ) )
响应体      JSON {packetCode, errorType, errorMessage, length, data, serverNowTime, notify, ip}
响应 data   Base64( AES256CBC( Base64(protobuf) ) )
            length = 内层 base64 的字符数（给错客户端抛异常）
AES         CBC / IV = 16 个 0x00 / Key = UTF8(UserKey)（32 字符）
            例外：LoginUser、JoinUser 用固定 Key "abcdefghijkrstuv024680wxyzlmnopq"
不加密的包  MaintenanceInfo / ServerInfo / ServerNowTime / NoticeInfo（只 Base64(protobuf)）
会话        响应头 Set-Cookie: s=<token>，之后 cookie: s=<token>
错误码      errorType = 0 成功；>0 业务错；<0 系统错
```

启动链路（真实顺序）：

```
CheckPlatform（Neon 必须先成功，否则 2 秒重试，永远到不了下一步）
  → MaintenanceInfo（明文）→ ServerInfo（明文，下发 CDN 与游戏服地址）
  → CheckPatch → 下发 gamedata → LoginUser（固定 Key）→ [新号: JoinUser]
  → 拿到 UserKey / cookie → BatchRequest（58 个 P0 请求一次打包）
```

**服务端地址不硬编码**：来自内置 SQLite 的 `Intro.ServerURLTable`（`LIVE_URL=https://mt.bd2.pmang.cloud/`）。
→ 改这一行就能把客户端指向本机，**不需要 hosts、不需要自签证书**。

---

## 三、本次已交付

| 产物 | 位置 | 说明 |
|---|---|---|
| 反编译源码 | `decompiled/` | 12000+ .cs，dnSpy 产出 |
| 协议清单 | `协议清单.csv` / `.json` | 5767 个消息 / 53807 字段（含嵌套类型） |
| 协议规格 | `analysis/01~04-*.md` | 4 份分项逆向报告 |
| 数据表 | `analysis/db/*.db` + `analysis/export/**/*.jsonl` | 91 库 / 4182 表 / 78 万条，已解密可直接读 |
| 表结构 | `analysis/schema-all.sql` | 全量建表语句 |
| 资源覆盖 | `analysis/bundle_coverage.csv`、`missing_bundles.txt` | 命中 11590/11904 |
| 本地 CDN | `analysis/serve_cdn.py`、`build_local_cdn.py` | 已跑通（含 Range、缺语音代理） |
| **本地服务端** | `server/` | 已实现 7 个核心接口，自测通过 |
| 证书脚本 | `tools/make-cert.ps1` | 如需走 hosts+HTTPS 时使用 |

### 服务端当前能力

```bash
python server/bd2server.py --port 8443        # 明文 HTTP
python server/test_client.py                  # 协议自测（已通过 ✅）
```

已实现：`MaintenanceInfo`、`ServerInfo`、`ServerNowTime`、`NoticeInfo`、`LoginUser`、`JoinUser`、`BatchRequest`；
未实现接口自动返回"字段齐全的默认响应"，避免客户端读 null 崩溃。

---

## 四、下一步（按顺序）

1. **改本机 gamedata 的 `ServerURLTable`** 指向 `http://127.0.0.1:8443/`
   （用 `analysis/_03_decrypt_gamedata.py` 解库 → 改 → 回写加密；或直接改反编译里读表逻辑）
2. **启动服务端 + 启动游戏**，看服务端日志里第一条到达的请求，逐条补实现
   —— 日志在 `server/logs/requests-*.jsonl`，包含完整 header 与 body
3. **补 P0 的 71 个接口**（清单见 `02` 报告表格），目标是进大厅
4. **接本地 CDN**：把 `CdnInfo` 指到 `analysis/serve_cdn.py`，让客户端不再联网下资源
5. **接数据表**：把 `analysis/export/` 灌进 `server/data/`，实现关卡/抽卡/商店等业务
6. **手调面板**：所有数值外置后，加一个改数值的小 Web 页

---

## 五、联调记录（2026-12-04）

### 5.1 踩到的三个坑

| 现象 | 原因 | 结论 |
|---|---|---|
| 改 `Data\8ED5...` 里的 `LIVE_URL`，启动后被还原 | 客户端启动时会**重写** `Data\*.db`（只读测试时报 `Access to the path ... is denied` → 说明它一定要写） | 改数据表不可行，必须改**代码**或**网络层** |
| 给 `mt.bd2.pmang.cloud` 加 hosts 后客户端仍然超时 | 系统开着 **Hiddify 代理**（`127.0.0.1:12334`），Unity 的 `UnityWebRequest` 走系统代理，代理端做**远程 DNS**，hosts 被绕过 | 必须把游戏域名加进 `ProxyOverride` 绕过列表 |
| 自签证书装不进根存储 | Windows 11 对交互用户装根证书会弹"安全警告"确认框，`certutil`/`X509Store.Add` 都会卡住 | 用 **SYSTEM 计划任务**执行 `certutil -addstore` 可静默安装（已验证成功） |

### 5.2 已验证可用

- 自签证书 + hosts + `--tls --port 443`：`curl.exe`/`Invoke-WebRequest` 均能正常校验证书并拿到 200。
- 客户端在代理绕过设置生效后，**请求确实到达了本机服务端**（日志里出现 `PUT /ServerInfo`）。
- IL 补丁工具（`tools/patch_client.ps1`）能定位并注入，但当前补丁点选在 `GetIntroValueString` 调用之后，
  该调用在 DB 未就绪时会抛 `NullReferenceException`，导致客户端在启动早期崩溃（已还原）。
  下一次应改为：在 `newobj Uri::.ctor(string)` 之前插入 `pop + ldstr`（第 9 个 Uri 即 LIVE_URL）。

### 5.3 当时的外部状态

联调时官方服务器处于**维护状态**（`MaintenanceInfo` 返回 `MaintenanceType=1 / "Server maintenance."`），
客户端因此停在补丁界面。这部分掩盖了部分现象，复测最好避开维护时段。

### 5.4 收尾状态

hosts、代理绕过列表、计划任务、受信任证书、`Assembly-CSharp.dll` 均已还原为原始状态，可直接正常游玩。

## 六、录制代理（已跑通）

把客户端流量原样转发给官服，同时录下明文 protobuf，产出可直接回放的样本。

```
tools\enter_private_mode.ps1        # 进模式：hosts + 代理绕过 + 关系统代理 + 装证书
python -u tools\record_proxy.py --port 443 --upstream-proxy 127.0.0.1:12334
tools\leave_private_mode.ps1        # 退出模式：一键还原
python tools\fixture_report.py      # 覆盖率报表
python tools\split_batch_fixture.py # 把 Batch 拆成单接口样本
```

### 6.1 录制时踩到的点

| 现象 | 原因 | 处理 |
|---|---|---|
| Unity 无视 `NO_PROXY`，仍走系统代理 | Unity 的 libcurl 只认系统代理设置 | 录制期间把 `ProxyEnable` 临时置 0，退出脚本还原 |
| 直连被墙、无法连官服 | 用户的代理（Hiddify）才是出口 | 代理支持 `--upstream-proxy`：本地终结 TLS 后再用 CONNECT 串回 Hiddify |
| 只有前 3 个接口被录到 | `ServerInfo` 把 base 切到 `api.bd2.pmang.cloud` | hosts 与证书都要覆盖 `mt.` + `api.` 两个域名；转发按 `Host` 头动态选上游 |

### 6.2 已录到的真实结构（重要）

```jsonc
// ServerInfo
GameServerInfo : https://api.bd2.pmang.cloud/     // 真正的游戏 API（不是 mt）
CdnInfo        : https://dl.bd2.pmang.cloud/ServerData
GameDataInfo   : https://dl.bd2.pmang.cloud/GameData
CharServerInfo : chat.bd2.pmang.cloud:38501
GameDataVersion: 20261203184022                   // 与本地一致

// Batch：一次打包 58 个接口
请求 = Base64(AES(JSON([{path, requestData}])))   Key=UserKey
响应 = 明文 JSON 数组 [{path, responseData:{errorType,length,data}}]
```

### 6.3 首轮录制结果（新号，点了一些界面）

- 成功接口 **82 / 699（11.7%）**，含完整登录链路（`LoginUser` 起 23 个 + 批量 58 个）
- 已捕获真实 `UserKey`：可以**按原字节回放**（不需要重新加密）
- 未覆盖：战斗、商店、抽卡、公会等需要实际进度才会触发的接口（约 600 个）

样本在 `fixtures/`，覆盖率明细在 `fixtures/_coverage.json`。
录制可以随时重来，每次游玩都能补齐一批接口。

## 七、回放服务端（里程碑：能过登录）

`server/fixture_store.py` 把 `fixtures/` 当作响应库：录到的包**按原字节回放**（`UserKey` 沿用录到的值，
密文天然对得上），`MaintenanceInfo` 强制改成非维护，没录到的用 schema 默认值兜底。

实测（hosts 指向本机 + 自签证书）：

```
StateCheckInfoJson → MaintenanceInfo → ServerInfo → LoginUser → 一组 Info 接口
→ IntroUI::LoginComplete → SetData → ProcessLeaveUser      ✅ 登录通过
```

卡在 `SetData` 之后：客户端没有发出 `Batch`，推测在等聊天服连接或 CDN 下载。

### 7.1 聊天服协议（已抓到）

```
帧 = [4B 未知][4B 长度][4B 序号][4B 时间戳][4B 保留] + protobuf
第 1 包 payload: 0A 1F 08 ... 1A 16 <韩文名> 28 BD F9 03 50 05
第 3 包 payload: ... 1A 04 "ping"
```

客户端连上后会连发 ping，收不到 pong 就断开重连（死循环）。下一步按这个格式回 pong 即可维持连接。

## 八、回放服务端进展（2026-12-04 晚）

### 8.1 已打通

```
登录 → 存档下发 → 批量同步 → 进游戏 → 内容包界面
```

- 客户端能完整走完 `LoginUser` → `BatchRequest(58 项)` → `IntroUI::Enter`
- 服务端改为**账号档案驱动**：`server/data/profile/`（76 个明文 JSON），
  不再回放密文，杜绝"跨会话 UserKey 不一致导致 Base64 解码崩溃"
- `Batch` 改为**动态构造**：按客户端本次请求的 path 逐项回包

### 8.2 三轮崩溃的根因（都值得记录）

| 报错 | 根因 | 处理 |
|---|---|---|
| `FormatException: not a valid Base-64` | 批量里混用了旧会话 UserKey 加密的样本 | 改为档案明文 + 现场加密 |
| `ContentOpenTable (groupdId:1, id:21)` | 本地表缺该行 | 补行（工具 `add_content_open_row.py`） |
| `PackDBInfo, id:21` | 补行后 pack 21 变为可见，但其详细数据在本地不一致 | 暂时无解，已回退补行 |

### 8.3 当前卡点

官方数据里 `PackTable` 有 pack 21（465 字节），但客户端按 `PackDBInfo` 查 id=21 时取不到。
补 `ContentOpenTable(1,21)` 会让 pack 21 变可见 → 触发 `PackDBInfo` 查找 → 崩溃；
不补则回到"内容包界面点不动"。

下一步可选：
1. 找出 `PackDBInfo` 实际查的是哪张表，把那条数据补上（最彻底）
2. 从服务端返回的内容包列表里剔除 21，绕过它
3. 让客户端直接进入某个已知正常的 pack（改 `LastPlayPackId` + 对应 pack 数据）

## 九、混合架构（最终形态，已进大厅 ✅）

2026-12-04 晚验证通过：**登录/账号/数据更新走官服，其余内容走私服**。

```
┌─ 直通官服（顺带录制）──  StateCheckInfoJson / MaintenanceInfo / ServerInfo /
│                          ServerNowTime / LoginUser / JoinUser / Batch
│   好处：账号数据永远最新最完整；私服档案自动跟着更新
│
└─ 本地私服（读账号档案）──  战斗 / 抽卡 / 商店 / 任务 / 地图 / 好友 …
    好处：想改什么改什么；不依赖官服内容是否一致
```

实测结果：客户端正常进入大厅，昵称/等级/货币全部为真实账号数据
（`裂空座`、`538476` 金币、`1200` 钻石），日志无 `Data not found`。

关键实现：`tools/record_proxy.py --hybrid`
- 直通名单 `PASSTHROUGH` 里的接口转发到官服并记录
- 其余接口用 `server/data/profile/` 的明文档案现场编码 + 用登录时捕获的 UserKey 加密

由于登录每次直通官服，`LoginUser` 里的 UserKey 会随会话变化，本地回包必须用**当次捕获的 key**，
这也是之前"跨会话样本混用导致 Base64 崩溃"的根治方案。

## 十、风险与边界

- 改客户端/自建服违反 ToS，**可能封号**；建议用独立账号，且不要用打过补丁的客户端登录官方服。
- 本项目产物（补丁、解密数据、服务端）**只应本机自用**，不要分发。
- 官方更新会改协议与密钥，需要跟着维护。
- 本地缓存有 150 天过期机制，长期离线需定期续期或改 `AppManager` 的过期逻辑。
