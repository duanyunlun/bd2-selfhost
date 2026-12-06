# server2 · BD2 自建服务器进度

> 目标：用已有逆向资料，从零实现一个能接受真实《棕色尘埃2》PC 客户端连接的自建服务器。
> 本文档随阶段推进更新；端点清单由 `tools/gen_progress.py` 自动生成（勿手改生成区）。

## 0. 结论速查（已由资料验证的协议事实）

| 项 | 值 |
|---|---|
| 方法 / 路径 | HTTP **PUT**，`<base><消息名去掉 Request>`，base 必须以 `/` 结尾 |
| 请求体 | `Base64( AES-256-CBC-PKCS7( Base64(protobuf) ) )`（双层 base64 + 一次 AES） |
| 响应体 | JSON 信封 `{packetCode, errorType, errorMessage, length, data, serverNowTime, notify, ip}` |
| 响应 data | 同上对称；`length` = **内层 base64 文本长度**（不是字节数） |
| AES | CBC / IV = 16 个 `0x00` / Key = UTF8(UserKey) 32 字节 |
| 登录前 key | 固定 `abcdefghijkrstuv024680wxyzlmnopq`（仅 LoginUser / JoinUser） |
| 明文接口 | `MaintenanceInfo` `ServerInfo` `ServerNowTime` `NoticeInfo`（data = 裸 base64(proto)） |
| 会话 | 响应头 `Set-Cookie: s=<token>`，之后客户端带 `cookie: s=<token>` |
| 批量 | `PUT /BatchRequest`，body = `Base64(AES(JSON[{path,requestData}]))`；响应 JSON 数组，`path` 带前导 `/` |
| 错误语义 | `errorType` 0=成功 / >0 业务错 / <0 系统错 / 9999 静默；文本 id = `100000+packetCode*100+errorType` |

## 1. 阶段计划与验收

> **硬门禁（每次改动必须满足）**
> 1. `python tools/golden_test.py` 通过率 **不得低于 162/162（100%）**，掉一个就是回归，先修再提交。
> 2. `python tools/dynamic_check.py` 必须全绿（验证"读接口来自状态、状态跨重启"）。
> 3. 每批改动后把 `docs/golden-s<N>-batch<N>.log` 存档，并在本文"报数"里记录。

### S1 骨架 + 登录进大厅（已完成 ✅）
- HTTP 服务（标准库 `http.server`，零第三方依赖，仅 AES 用 pycryptodome）
- 明文四件套 `MaintenanceInfo` / `ServerInfo` / `ServerNowTime` / `NoticeInfo`
- `LoginUser` / `JoinUser` 下发 UserKey（32 字符）+ 会话 cookie
- `BatchRequest` / `Batch` 批量通道
- 全部 169 个 fixture 端点的响应（真实样本原样复用，见下文"模板策略"）
- **验收**：`tools/golden_test.py` 回放 **162/162 = 100%**（另 6 个静态资源 + 1 个批量合并项），
  其中 154 个端点的响应 protobuf 字节与官服完全一致。日志：`docs/golden-s1.log`

### S2 核心读接口（批次 1+2 完成：20 个端点动态化）
- 以 129 个 profile 快照为模板，逐端点动态化：`CharInfo` `CostumeInfo` `ItemInfo` `EquipInfo`
  `UserContentsInfo` `GachaInfo` `MailInfo` `MissionInfo` `Attendance` `DeckInfo`
  `EventScheduleInfo` `ScheduleInfo` `ChargeCostInfo` `AchievementInfo` `PackInfo`
  `QuestMaxClearInfo` `PassInfo` `CashShopInfo` `TutorialInfo` `CharPartnerInfo`
- **状态模型**（`state/player.py`）：`user` / `characters` / `costumes` / `items` / `equips` /
  `decks` / `gacha` / `mails` / `missions` / `attendance` / `progress` / `counters`，
  持久化到 `state/player.json`（20 个 section）
- 读接口 = 从状态拼装；`data/templates/*.bin` 降级为**首次播种**与**字段缺省值来源**
- clean/dirty 机制：状态未被写接口改过 → 直接回官方原始字节（逐字节保真）；
  改过 → 按状态重编码（结构一致、默认值省略）
- 处理 `Seq` 回显（schema 里只有 `RecipeInfo` / `FieldObjectResearch` 的 Response 带 `Seq`）
- **验收**：golden_test 保持 162/162；dynamic_check 6 项全绿

### S3 写接口 + 持久化
- `GachaBuy` `EquipUpgrade` `EquipUse` `QuestClear` `AchievementClear` 等
- SQLite/JSON 状态跨重启；`RewardInfoBundle` 数组长度不得变化（多塞会 ArgumentOutOfRange）
- **验收**：写操作后读接口反映新状态；golden_test 通过（写接口按结构比对）

#### S3·战斗链路设计（调研完成，本批不实现）

**结论**：战斗过程 100% 在客户端算，服务端只做"发种子 + 收结算单"。主线普通关卡**不需要**
`BattlePhaseChange` —— 它只用于多阶段战斗（MonsterHunt / GuildRaid / SeasonBoss 这类 PhaseBattle）。

| 接口 | 方向 | 服务端要做的事 |
|---|---|---|
| `BattleEnter` | 请求 `GroupId/MonsterId/BattleDeck/BattleMode/MonsterHuntId/StageMagic*` | 回 `MonsterInfo`（怪是谁）+ `BattleDeck`（敌方卡组 id）+ `EngineType` |
| `BattleStart` | 请求带 `BattleDeck/RedCharInfo/BlueCharInfo/GolemInfo` | 回 `RedCharInfo`/`BlueCharInfo`（原样回传）+ `BattleRandomSeed`（任意 int32，客户端拿它给 RNG 播种） |
| `BattlePhaseChange` | 请求**只有 Seq** | 仅在 PhaseBattle 里由客户端发；回 `CurrentPhaseGroupId/CurrentPhaseId/BattleIndex/TurnCount/BlueTeamSkillBubbleCount`，`IsBattleVerifyOn=false`、`BattleResult` 留空 |
| `BattleEnd` | 请求带 `BattleResult`(胜负)/`CharInfo`(战后血量)/`TotalDamage`/`AchievementIndex` | 落库战斗结果 + 回 `RewardBundle`/`UserLevelExp`/`CharPartnerInfo` |
| `BattleExit` / `BattleGiveUp` / `BattleRetry` / `BattleResume` | 只有 Seq 或少量参数 | 只维护"当前战斗态"标志位，回空结构 |

**证据链**（ILSpy）：

- `BattlePlayManager.TryRequestPhaseChange`（`:13372`）：`if (!IsPhaseBattle) return false;` —— 非 PhaseBattle 根本不会发。
- `BattleProcessManager.BattleResult`（`:1546-1553`）：只有 `IsPhaseBattle && 结果==BLUE_WIN && !最后阶段` 才调 `ὮὧὪὠὨὦὫὣὬὯὮ()`（= 发 BattlePhaseChange）。
- 回调 `ApplyPhaseChangeResponse`（`ὯὠὦὣὤὬὭὦὩὭὭ.cs:274`）：用 `CurrentPhaseGroupId` 切阶段数据、用 `CurrentPhaseId` 定位阶段序号、`TurnCount+1`、然后 `EnterNextPhase(...)`。
- 校验分支（`ὩὣὤὭὢὫὫὡὤὡὬ.cs:2877`）：`IsBattleVerifyOn && BattleResult` 非空时，解析 `base64(BattleResultDBInfo)` 并用服务端结果**覆盖**客户端本地状态 —— 这是反作弊通道，默认关闭。

**服务端状态机设计**（S3 实现时用）：

```
state["battle"] = {
  "battleId": 自增, "mode": int, "groupId": int, "packId": int,
  "phaseGroupId": int, "phaseId": int, "turn": int,
  "seed": int32, "deck": [...],   # BattleStart 时从请求抄一份
  "startedAt": ms, "finished": bool, "result": int,
}
```

- `BattleEnter` 建会话；`BattleStart` 填 seed 并保存客户端给的双方阵容；
- `BattleEnd` 用请求里的 `BattleResult` 决定发奖，写 `progress`，清会话；
- `BattlePhaseChange` 仅当 `battle.phaseGroupId` 存在时推进 `phaseId/turn`（PhaseBattle 用）；
- `BattleExit/GiveUp` 清会话；`BattleResume` 回 `BattleResumeResponse`（含上次会话，S3 再定）。

**优先级**：普通关卡 `BattleEnter → BattleStart → BattleEnd` 先做（覆盖主线/支线/活动），
PhaseBattle 的 `BattlePhaseChange` 放到怪物狩猎/公会战那一批。

### S4 反推未覆盖接口
- 699 接口中约 530 个无样本
- 方法：在 `Assets\Scripts\ILSpy\` 搜 `Proto.Net.<Xxx>Request` 调用点 → 确定响应字段
- 优先：启动 + 大厅 + 背包/角色/抽卡界面

## 2. 工程结构

```
server2\
  app.py            入口 HTTP 服务（GET/PUT/POST，TLS 可选）
  protocol.py       schema 编解码 + AES + 信封 + 包码表
  config.py         config/server.json 读取（点号路径）
  templates.py      profile(JSON) / templates(原始 protobuf) 模板库
  dispatch.py       统一分发：handler → 原始模板 → schema 默认
  routes\           auth.py / batch.py …
  state\            users.json（账号/会话/数值，S3 扩展背包等）
  data\             schema.json / packet_codes.json / profile\ / templates\
  tools\            gen_packet_codes.py / gen_progress.py / golden_test.py
  docs\             PROGRESS.md
```

启动：

```powershell
python app.py --port 8443                    # 明文 HTTP（测试用）
python app.py --tls --port 443               # HTTPS（配合 hosts 指向本机）
```

真实客户端接入（HTTP 域名写死在客户端内置表里，必须 hosts + 443）：

```powershell
# 1) 生成自签证书（CN/SAN = mt.bd2.pmang.cloud，已生成在 cert/）
pwsh tools/make_cert.ps1
# 2) 客户端机器导入根证书
Import-Certificate -FilePath cert\server.pem -CertStoreLocation Cert:\LocalMachine\Root
# 3) hosts
#    127.0.0.1  mt.bd2.pmang.cloud
# 4) 起服务（管理员，占用 443）
python app.py --tls --port 443
# 5) config/server.json 里把 public.base_url 改成 https://mt.bd2.pmang.cloud/
```

> 已验证：`curl -k https://127.0.0.1:9443/ServerNowTime` 返回 200 + 正确信封。
> 客户端仍需 patch Neon 登录（`PlatformManager.LogIn/AutoLogin` 直接回调成功），否则到不了 `LoginUser`。

## 3. 模板策略（为什么不是"造假数据"）

fixtures 里的 `response.data` 是官方服务器真实响应的密文。用会话日志里的 UserKey
可以把它解密成 **原始 protobuf 字节**，我们直接复用这些字节、只换成自己的 UserKey 重新加密：

- 结构、字段、内容与官服 100% 一致（不存在"编出来的假结构"）
- 只替换 4 类易变字段：`serverNowTime`、身份（OwnerIndex/UserKey）、自增 id、随机奖励
- 与"回放整段密文"不同：不依赖录制时的 UserKey，能被新账号正常解密

`tools/build_templates.py` 负责从 `fixtures/*.json` + `_session-*.jsonl` 里恢复 UserKey 并
产出 `data/templates/<Endpoint>.bin`；解不出来的端点回退到 `data/profile/<Endpoint>.json`
（旧版解码对象，重新编码）或 schema 默认结构。

## 4. 端点清单

> 状态含义：`实现` = 有专门 handler（动态逻辑）；`模板` = 用真实响应字节/对象；
> `空结构` = schema 默认（尚未点亮）；`未实现` = 无样本无 handler。
> 优先级：P0 = 客户端首次登录那一次 Batch 里的 58 个；P1 = 战斗/关卡推进；P2 = 其他。

<!-- BEGIN GENERATED -->
统计：fixture 覆盖端点 **169** 个 / schema 内接口 **699** 个；已注册 handler **39** 个。


### S1 · 登录链路与启动（11/11）

| ✓ | 端点 | 优先级 | 状态 | fixture 样本 |
|---|---|---|---|---|
| [x] | `BalanceVersionCheck` | P0 | 实现 | `fixtures/BalanceVersionCheck.json` |
| [x] | `Batch` | P0 | 实现 | `fixtures/Batch.json` |
| [x] | `BatchRequest` | P0 | 实现 | `fixtures/BatchRequest.json` |
| [x] | `JoinUser` | P0 | 实现 | `fixtures/JoinUser.json` |
| [x] | `LoginUser` | P0 | 实现 | `fixtures/LoginUser.json` |
| [x] | `MaintenanceInfo` | P0 | 实现 | `fixtures/MaintenanceInfo.json` |
| [x] | `NoticeInfo` | P0 | 实现 | `fixtures/NoticeInfo.json` |
| [x] | `ServerInfo` | P0 | 实现 | `fixtures/ServerInfo.json` |
| [x] | `ServerNowTime` | P0 | 实现 | `fixtures/ServerNowTime.json` |
| [x] | `StateCheckInfoJson` | P0 | 实现 | `fixtures/StateCheckInfoJson.json` |
| [x] | `UpdateAgeGate` | P0 | 实现 | `fixtures/UpdateAgeGate.json` |

### S2 · 读取类接口（113/119）

| ✓ | 端点 | 优先级 | 状态 | fixture 样本 |
|---|---|---|---|---|
| [x] | `AvatarInfo` | P0 | 模板 | `fixtures/AvatarInfo.json` |
| [x] | `AvatarShopWishListInfo` | P0 | 模板 | `fixtures/AvatarShopWishListInfo.json` |
| [x] | `CafeteriaInfo` | P0 | 模板 | `fixtures/CafeteriaInfo.json` |
| [x] | `CashBonusInfo` | P0 | 模板 | `fixtures/CashBonusInfo.json` |
| [x] | `CashMailInfo` | P0 | 模板 | `fixtures/CashMailInfo.json` |
| [x] | `CashShopInfo` | P0 | 实现 | `fixtures/CashShopInfo.json` |
| [x] | `CharAwakeInfo` | P0 | 模板 | `fixtures/CharAwakeInfo.json` |
| [x] | `CharInfo` | P0 | 实现 | `fixtures/CharInfo.json` |
| [x] | `CharPartnerInfo` | P0 | 实现 | `fixtures/CharPartnerInfo.json` |
| [x] | `CharScoutInfo` | P0 | 模板 | `fixtures/CharScoutInfo.json` |
| [x] | `ColosseumUserInfo` | P0 | 模板 | `fixtures/ColosseumUserInfo.json` |
| [x] | `CommunityRewardInfo` | P0 | 模板 | `fixtures/CommunityRewardInfo.json` |
| [x] | `CostumeInfo` | P0 | 实现 | `fixtures/CostumeInfo.json` |
| [x] | `DailyStoryInfo` | P0 | 模板 | `fixtures/DailyStoryInfo.json` |
| [x] | `DatingInfo` | P0 | 模板 | `fixtures/DatingInfo.json` |
| [x] | `DeckCostumeSettingInfo` | P0 | 模板 | `fixtures/DeckCostumeSettingInfo.json` |
| [x] | `DispatchInfo` | P0 | 模板 | `fixtures/DispatchInfo.json` |
| [x] | `EquipPresetInfo` | P0 | 模板 | `fixtures/EquipPresetInfo.json` |
| [x] | `EventExchangeInfo` | P0 | 模板 | `fixtures/EventExchangeInfo.json` |
| [x] | `EventHubInfo` | P0 | 模板 | `fixtures/EventHubInfo.json` |
| [x] | `EvilCastleDailyRewardState` | P0 | 模板 | `fixtures/EvilCastleDailyRewardState.json` |
| [x] | `EvilCastleTowerInfo` | P0 | 模板 | `fixtures/EvilCastleTowerInfo.json` |
| [x] | `FireWorksInfo` | P0 | 模板 | `fixtures/FireWorksInfo.json` |
| [x] | `FishingCollectionInfo` | P0 | 模板 | `fixtures/FishingCollectionInfo.json` |
| [x] | `FishingInfo` | P0 | 模板 | `fixtures/FishingInfo.json` |
| [x] | `FishingTrapInfo` | P0 | 模板 | `fixtures/FishingTrapInfo.json` |
| [x] | `FriendInfoList` | P0 | 模板 | `fixtures/FriendInfoList.json` |
| [x] | `FriendshipInfo` | P0 | 模板 | `fixtures/FriendshipInfo.json` |
| [x] | `FriendshipSpecialEpisodeInfo` | P0 | 模板 | `fixtures/FriendshipSpecialEpisodeInfo.json` |
| [x] | `GuildInitInfo` | P0 | 模板 | `fixtures/GuildInitInfo.json` |
| [x] | `GuildRaidSeasonReward` | P0 | 模板 | `fixtures/GuildRaidSeasonReward.json` |
| [x] | `IdCardPresetInfo` | P0 | 模板 | `fixtures/IdCardPresetInfo.json` |
| [x] | `ItemInfo` | P0 | 实现 | `fixtures/ItemInfo.json` |
| [x] | `LifeUserInfo` | P0 | 模板 | `fixtures/LifeUserInfo.json` |
| [x] | `MailInfo` | P0 | 实现 | `fixtures/MailInfo.json` |
| [x] | `MasterTitleInfo` | P0 | 模板 | `fixtures/MasterTitleInfo.json` |
| [x] | `MiniEventHubInfo` | P0 | 模板 | `fixtures/MiniEventHubInfo.json` |
| [x] | `MiniGameDefenseInfo` | P0 | 模板 | `fixtures/MiniGameDefenseInfo.json` |
| [x] | `MiniGameHubInfo` | P0 | 模板 | `fixtures/MiniGameHubInfo.json` |
| [x] | `MonsterHuntScheduleInfo` | P0 | 模板 | `fixtures/MonsterHuntScheduleInfo.json` |
| [x] | `MonsterHuntUserInfo` | P0 | 模板 | `fixtures/MonsterHuntUserInfo.json` |
| [x] | `MyLikeInfo` | P0 | 模板 | `fixtures/MyLikeInfo.json` |
| [x] | `MyRoomItemInfo` | P0 | 模板 | `fixtures/MyRoomItemInfo.json` |
| [x] | `PackInfo` | P0 | 实现 | `fixtures/PackInfo.json` |
| [x] | `PassInfo` | P0 | 实现 | `fixtures/PassInfo.json` |
| [x] | `PersonalInfo` | P0 | 实现 | `fixtures/PersonalInfo.json` |
| [x] | `PrestigeSkinInfo` | P0 | 模板 | `fixtures/PrestigeSkinInfo.json` |
| [x] | `PvpBattleUserInfo` | P0 | 模板 | `fixtures/PvpBattleUserInfo.json` |
| [x] | `QuestMaxClearInfo` | P0 | 实现 | `fixtures/QuestMaxClearInfo.json` |
| [x] | `RecipeInfo` | P0 | 模板 | `fixtures/RecipeInfo.json` |
| [x] | `RoomChatReportAndBlockInfo` | P0 | 模板 | `fixtures/RoomChatReportAndBlockInfo.json` |
| [x] | `RootSortIdInfo` | P0 | 模板 | `fixtures/RootSortIdInfo.json` |
| [x] | `SeasonRewardInfo` | P0 | 模板 | `fixtures/SeasonRewardInfo.json` |
| [x] | `SpineInteractionAchievementInfo` | P0 | 模板 | `fixtures/SpineInteractionAchievementInfo.json` |
| [x] | `SquareRewardInfo` | P0 | 模板 | `fixtures/SquareRewardInfo.json` |
| [x] | `TotalWarRewardState` | P0 | 模板 | `fixtures/TotalWarRewardState.json` |
| [x] | `TutorialInfo` | P0 | 实现 | `fixtures/TutorialInfo.json` |
| [x] | `BattleEnd` | P1 | 实现 | `fixtures/BattleEnd.json` |
| [x] | `BattleEnter` | P1 | 实现 | `fixtures/BattleEnter.json` |
| [x] | `BattleExit` | P1 | 模板 | `fixtures/BattleExit.json` |
| [x] | `BattleStart` | P1 | 实现 | `fixtures/BattleStart.json` |
| [x] | `BattleVerifyState` | P1 | 模板 | `fixtures/BattleVerifyState.json` |
| [x] | `FieldDeckInfo` | P1 | 模板 | `fixtures/FieldDeckInfo.json` |
| [x] | `FieldMonsterEvent` | P1 | 模板 | `fixtures/FieldMonsterEvent.json` |
| [x] | `FieldObjectInfo` | P1 | 模板 | `fixtures/FieldObjectInfo.json` |
| [x] | `FieldTrapInfo` | P1 | 模板 | `fixtures/FieldTrapInfo.json` |
| [x] | `PackEventBattleInfo` | P1 | 模板 | `fixtures/PackEventBattleInfo.json` |
| [x] | `PackEventStoryInfo` | P1 | 模板 | `fixtures/PackEventStoryInfo.json` |
| [x] | `PackInGameInfo` | P1 | 模板 | `fixtures/PackInGameInfo.json` |
| [x] | `PackPreviewInfo` | P1 | 模板 | `fixtures/PackPreviewInfo.json` |
| [x] | `WaypointInfo` | P1 | 模板 | `fixtures/WaypointInfo.json` |
| [x] | `AchievementInfo` | P2 | 实现 | `fixtures/AchievementInfo.json` |
| [x] | `ActiveMap` | P2 | 模板 | `fixtures/ActiveMap.json` |
| [x] | `AllCharRefresh` | P2 | 模板 | `fixtures/AllCharRefresh.json` |
| [x] | `Attendance` | P2 | 实现 | `fixtures/Attendance.json` |
| [x] | `AttendanceInfo` | P2 | 实现 | `fixtures/AttendanceInfo.json` |
| [x] | `CashShopPurchaseCountInfo` | P2 | 模板 | `fixtures/CashShopPurchaseCountInfo.json` |
| [x] | `CharGrowth` | P2 | 模板 | `fixtures/CharGrowth.json` |
| [x] | `CharVoteInfo` | P2 | 模板 | `fixtures/CharVoteInfo.json` |
| [x] | `ChargeCostInfo` | P2 | 实现 | `fixtures/ChargeCostInfo.json` |
| [x] | `DailyChallengeInfo` | P2 | 模板 | `fixtures/DailyChallengeInfo.json` |
| [x] | `DeckCharAutoRevive` | P2 | 模板 | `fixtures/DeckCharAutoRevive.json` |
| [x] | `DeckInfo` | P2 | 实现 | `fixtures/DeckInfo.json` |
| [x] | `EquipInfo` | P2 | 实现 | `fixtures/EquipInfo.json` |
| [x] | `EventMissionInfo` | P2 | 模板 | `fixtures/EventMissionInfo.json` |
| [x] | `EventScheduleInfo` | P2 | 实现 | `fixtures/EventScheduleInfo.json` |
| [x] | `FishingItemInfo` | P2 | 模板 | `fixtures/FishingItemInfo.json` |
| [x] | `FriendReceiveList` | P2 | 模板 | `fixtures/FriendReceiveList.json` |
| [x] | `FriendRecommend` | P2 | 模板 | `fixtures/FriendRecommend.json` |
| [x] | `FriendSendList` | P2 | 模板 | `fixtures/FriendSendList.json` |
| [x] | `FriendshipCounseling` | P2 | 模板 | `fixtures/FriendshipCounseling.json` |
| [x] | `GachaBuyPreview` | P2 | 模板 | `fixtures/GachaBuyPreview.json` |
| [x] | `GachaInfo` | P2 | 实现 | `fixtures/GachaInfo.json` |
| [x] | `HuntDispatchInfo` | P2 | 模板 | `fixtures/HuntDispatchInfo.json` |
| [x] | `HuntingGroundInfo` | P2 | 模板 | `fixtures/HuntingGroundInfo.json` |
| [x] | `HuntingGroundInfoList` | P2 | 模板 | `fixtures/HuntingGroundInfoList.json` |
| [x] | `LifeHelperRewardInfo` | P2 | 模板 | `fixtures/LifeHelperRewardInfo.json` |
| [x] | `LoginEvent` | P2 | 模板 | `fixtures/LoginEvent.json` |
| [x] | `MailHistoryInfo` | P2 | 模板 | `fixtures/MailHistoryInfo.json` |
| [x] | `MasterTitleInfoUpdate` | P2 | 模板 | `fixtures/MasterTitleInfoUpdate.json` |
| [x] | `MiniGameUserRecordInfo` | P2 | 模板 | `fixtures/MiniGameUserRecordInfo.json` |
| [x] | `MissionInfo` | P2 | 实现 | `fixtures/MissionInfo.json` |
| [x] | `MonsterHuntDeckInfo` | P2 | 模板 | `fixtures/MonsterHuntDeckInfo.json` |
| [x] | `MonsterInfo` | P2 | 模板 | `fixtures/MonsterInfo.json` |
| [x] | `NoticeDetailInfo` | P2 | 模板 | `fixtures/NoticeDetailInfo.json` |
| [x] | `PictorialBookInfo` | P2 | 模板 | `fixtures/PictorialBookInfo.json` |
| [x] | `PresetInfo` | P2 | 实现 | `fixtures/PresetInfo.json` |
| [x] | `ScheduleInfo` | P2 | 实现 | `fixtures/ScheduleInfo.json` |
| [x] | `SkyWayScheduleInfo` | P2 | 模板 | `fixtures/SkyWayScheduleInfo.json` |
| [x] | `SupporterBattleInfo` | P2 | 模板 | `fixtures/SupporterBattleInfo.json` |
| [x] | `SupporterStatus` | P2 | 模板 | `fixtures/SupporterStatus.json` |
| [x] | `TodayQuestInfo` | P2 | 模板 | `fixtures/TodayQuestInfo.json` |
| [x] | `UserContentsInfo` | P2 | 实现 | `fixtures/UserContentsInfo.json` |
| [ ] | `common-dbdata.bin` | P2 | 空结构 | （静态资源） |
| [ ] | `common-dbdata.info` | P2 | 空结构 | （静态资源） |
| [ ] | `news_thum_banner_90.png` | P2 | 空结构 | （静态资源） |
| [ ] | `news_thum_banner_91.png` | P2 | 空结构 | （静态资源） |
| [ ] | `news_thum_banner_93.png` | P2 | 空结构 | （静态资源） |
| [ ] | `news_thum_banner_95.png` | P2 | 空结构 | （静态资源） |

### S3 · 写入类接口（39/39）

| ✓ | 端点 | 优先级 | 状态 | fixture 样本 |
|---|---|---|---|---|
| [x] | `FieldDeckSave` | P1 | 模板 | `fixtures/FieldDeckSave.json` |
| [x] | `FieldObjectReward` | P1 | 模板 | `fixtures/FieldObjectReward.json` |
| [x] | `PackBuy` | P1 | 模板 | `fixtures/PackBuy.json` |
| [x] | `QuestClear` | P1 | 模板 | `fixtures/QuestClear.json` |
| [x] | `QuestUpdate` | P1 | 模板 | `fixtures/QuestUpdate.json` |
| [x] | `TutorialClear` | P1 | 模板 | `fixtures/TutorialClear.json` |
| [x] | `WaypointSave` | P1 | 模板 | `fixtures/WaypointSave.json` |
| [x] | `WaypointUse` | P1 | 模板 | `fixtures/WaypointUse.json` |
| [x] | `AchievementClear` | P2 | 模板 | `fixtures/AchievementClear.json` |
| [x] | `CharAllRevival` | P2 | 模板 | `fixtures/CharAllRevival.json` |
| [x] | `CommunityReward` | P2 | 模板 | `fixtures/CommunityReward.json` |
| [x] | `ContentOpen` | P2 | 模板 | `fixtures/ContentOpen.json` |
| [x] | `Cooking` | P2 | 模板 | `fixtures/Cooking.json` |
| [x] | `CostumeNodeActivation` | P2 | 模板 | `fixtures/CostumeNodeActivation.json` |
| [x] | `CostumePotentialConnect` | P2 | 模板 | `fixtures/CostumePotentialConnect.json` |
| [x] | `CostumeUse` | P2 | 模板 | `fixtures/CostumeUse.json` |
| [x] | `DeckSave` | P2 | 模板 | `fixtures/DeckSave.json` |
| [x] | `EatFoodAuto` | P2 | 模板 | `fixtures/EatFoodAuto.json` |
| [x] | `EquipBatchUse` | P2 | 模板 | `fixtures/EquipBatchUse.json` |
| [x] | `EquipSequenceUpgrade` | P2 | 模板 | `fixtures/EquipSequenceUpgrade.json` |
| [x] | `EquipUpgrade` | P2 | 模板 | `fixtures/EquipUpgrade.json` |
| [x] | `EquipUse` | P2 | 模板 | `fixtures/EquipUse.json` |
| [x] | `EventExchangeReward` | P2 | 模板 | `fixtures/EventExchangeReward.json` |
| [x] | `EventRewardHistory` | P2 | 模板 | `fixtures/EventRewardHistory.json` |
| [x] | `FriendshipSpecialEpisodeClear` | P2 | 模板 | `fixtures/FriendshipSpecialEpisodeClear.json` |
| [x] | `GachaBuy` | P2 | 实现 | `fixtures/GachaBuy.json` |
| [x] | `IdCardRecovery` | P2 | 模板 | `fixtures/IdCardRecovery.json` |
| [x] | `InnOpen` | P2 | 模板 | `fixtures/InnOpen.json` |
| [x] | `MailOpen` | P2 | 模板 | `fixtures/MailOpen.json` |
| [x] | `MissionClear` | P2 | 模板 | `fixtures/MissionClear.json` |
| [x] | `MissionSectionReward` | P2 | 模板 | `fixtures/MissionSectionReward.json` |
| [x] | `PassReward` | P2 | 模板 | `fixtures/PassReward.json` |
| [x] | `SaveFieldCharControlDeckType` | P2 | 模板 | `fixtures/SaveFieldCharControlDeckType.json` |
| [x] | `SaveTotalBattlePower` | P2 | 模板 | `fixtures/SaveTotalBattlePower.json` |
| [x] | `SaveUserPosition` | P2 | 模板 | `fixtures/SaveUserPosition.json` |
| [x] | `SupporterRegister` | P2 | 模板 | `fixtures/SupporterRegister.json` |
| [x] | `UserLevelReward` | P2 | 模板 | `fixtures/UserLevelReward.json` |
| [x] | `UserNicknameChange` | P2 | 模板 | `fixtures/UserNicknameChange.json` |
| [x] | `UserPortraitChange` | P2 | 模板 | `fixtures/UserPortraitChange.json` |

### S4 · 未覆盖接口（539 个，无 fixture 样本）

> 完整清单见 `data/endpoints_missing.json`；下面按字母序列出前 60 个，实现时逐个去 ILSpy 找 `Proto.Net.<Xxx>Request` 调用点。

```
AchievementUpdate
Alchemy
AlchemyBatch
AvatarMotionShopBuy
AvatarSave
AvatarShopBuy
AvatarShopWishListSave
BackgroundBattleCancel
BackgroundBattleRun
BackgroundBattleStatus
BattleEndTest
BattleGiveUp
BattlePhaseChange
BattleRecordCodeCreate
BattleRecordCodeHistoryDelete
BattleRecordCodeInfo
BattleRecordInfo
BattleRecordSave
BattleReplayInfo
BattleReplaySave
BattleResume
BattleRetry
BattleRetryPreviousTurn
BattleStatisticsInfo
CafeteriaCumulativeReward
CafeteriaDailyConnectionCostumeRefresh
CafeteriaEventNpcInteractionReward
CafeteriaIntroductionStoryReward
CafeteriaLevelUp
CafeteriaManageItemAdd
CafeteriaRareNpcInteractionReward
CafeteriaRegularCostumeInteractionAllReward
CafeteriaRegularCostumeInteractionReward
CafeteriaRegularCostumeNoteAllReward
CafeteriaRegularCostumeNoteInfo
CafeteriaRegularCostumeNoteReward
CafeteriaRewardReceiptTimeUpdateUsingCheat
CafeteriaSpawnReset
CafeteriaSpawnResetCheat
CancelLeaveUser
CashBonusReward
CashShopBuy
CharAutoReviveSet
CharAwakeActive
CharClassUp
CharExpiry
CharHealing
CharImmortal
CharImprintLevelUp
CharLevelUp
CharPartnerReward
CharPartnerStoryReward
CharSpecialScoutBuy
CharSpecialScoutReset
CharVoteFavoriteAdd
CharVoteFavoriteDelete
CharVoteRanking
CharVoteSave
CharVoteSeasonRanking
CharVoteTotalRanking
... 其余 479 个
```
<!-- END GENERATED -->

> ⚠️ **旧实现勿直接回用**：`server\proto_codec.py` 有 3 个真 bug —— ① float/double 的 tag 用
> `struct.pack("<B", (num<<3)|5)`，字段号 ≥ 32 时溢出；② 默认值字段照样写盘，响应比官服长；
> ③ schema 缺的 164 个 `*Response` 直接抛 `KeyError`。这些问题在 `server2\protocol.py` 里已修，
> 但**旧文件没有改**，以后别再把它拷回来。

## 5. 接入真实客户端的前置条件

> 这一节给客户端侧对接用；服务端不需要改。

### 5.1 客户端要打的 IL 补丁

补丁脚本与源码（客户端侧维护，服务端不碰游戏目录）：

| 补丁 | 作用 | 为什么必须 |
|---|---|---|
| `[4b]` Neon 平台登录短路 → 直接 `SendMaintenanceInfo(true)` | 跳过 Neon SDK 登录 | 否则 `IntroUI` 每 2 秒重试，永远到不了 `LoginUser` |
| `[3]` 通用 HTTP 类 `MapUrl` → URL 重定向到本机 | 把 `https://mt.bd2.pmang.cloud/` 改到 `127.0.0.1` | 客户端域名来自内置 SQLite 的 `ServerURLTable.LIVE_URL`，不是配置项 |
| `[1]` 单包状态机 → URL/响应改写 | 单包请求改走本机并按 path 取响应 | 与 `[3]` 配合覆盖非批量接口 |
| `[2]` 批量包 lambda → 读取本地应答 | 批量项按 path 查本地表 | 首屏 58 项在一个 `BatchRequest` 里 |
| 证书校验放行 | `UnityWebRequest` 的 `certificateHandler` 返回 true | 自签证书未导入根 store 时，TLS 会直接被拒 |

参考文件：`offline\tools\patch_offline.ps1`、`offline\src\OfflineHook.cs`、
`offline\payloads_full.tsv`（151 条应答表）。

### 5.2 服务端要监听什么

| 项 | 值 | 说明 |
|---|---|---|
| 监听 | `0.0.0.0:443` | 客户端 URL **不带端口**，Windows 上必须占 443（管理员权限） |
| 协议 | HTTPS | `LIVE_URL` 是 `https://`，明文 HTTP 连不上（除非再 patch URL） |
| 证书 CN | `mt.bd2.pmang.cloud` | SAN 需含 `DNS:mt.bd2.pmang.cloud` 与 `IP:127.0.0.1` |
| 证书生成 | `pwsh tools/make_cert.ps1` | 已生成 `cert\server.pem` / `cert\server.key`（RSA2048，10 年） |
| hosts | `127.0.0.1  mt.bd2.pmang.cloud` | 客户端机器上改 |
| ServerInfo | `GameServerInfo = https://mt.bd2.pmang.cloud/` | **必须以 `/` 结尾**（客户端直接字符串拼接） |
| 启动 | `python app.py --tls --port 443` | 配合 `config/server.json` 的 `public.base_url` |

### 5.3 客户端第一批请求序列（实录，S1/S2 必须全部命中）

来自 `fixtures\_session-20261204-150947.jsonl`（一次干净的冷启动）：

```
 1  POST /StateCheckInfoJson        普通 JSON（非 protobuf 信封）
 2  PUT  /MaintenanceInfo           明文
 3  PUT  /ServerInfo                明文（拿到 GameServerInfo 后 base 切换）
 4  PUT  /LoginUser                 固定 key；响应 Set-Cookie: s=...
 5  PUT  /EventScheduleInfo
 6  PUT  /NoticeInfo  ×2            明文
 7  PUT  /LoginEvent
 8  PUT  /BalanceVersionCheck
 9  PUT  /ScheduleInfo
10  PUT  /ChargeCostInfo
11  PUT  /EquipInfo
12  PUT  /AchievementInfo
13  PUT  /BatchRequest              ★ 58 项一次发出（见下）
14  PUT  /HuntDispatchInfo
15  PUT  /EventMissionInfo
16  PUT  /MissionInfo
17  PUT  /EventRewardHistory
18  PUT  /PackEventStoryInfo
19  PUT  /PackEventBattleInfo
20  PUT  /FishingItemInfo
21  PUT  /MonsterHuntDeckInfo
22  PUT  /PictorialBookInfo
23  PUT  /Attendance
24  PUT  /AllCharRefresh
25  PUT  /AttendanceInfo
    → 进大厅
```

第 13 步那 58 项（顺序即客户端请求顺序，path 必须原样回）：

```
EventHubInfo MiniEventHubInfo TotalWarRewardState DispatchInfo QuestMaxClearInfo CharPartnerInfo
CommunityRewardInfo EquipPresetInfo MyRoomItemInfo EvilCastleTowerInfo PrestigeSkinInfo RecipeInfo
PersonalInfo RootSortIdInfo TutorialInfo LifeUserInfo MonsterHuntScheduleInfo MyLikeInfo
CashBonusInfo DailyStoryInfo CashMailInfo FireWorksInfo SquareRewardInfo
SpineInteractionAchievementInfo MasterTitleInfo FriendshipSpecialEpisodeInfo ColosseumUserInfo
EvilCastleDailyRewardState MiniGameDefenseInfo GuildInitInfo DeckCostumeSettingInfo CafeteriaInfo
AvatarShopWishListInfo IdCardPresetInfo MiniGameHubInfo PackInfo MailInfo FishingTrapInfo
FriendshipInfo EventExchangeInfo CharAwakeInfo PresetInfo RoomChatReportAndBlockInfo CostumeInfo
ItemInfo GuildRaidSeasonReward FishingCollectionInfo CharInfo PassInfo SeasonRewardInfo AvatarInfo
CashShopInfo DatingInfo FriendInfoList CharScoutInfo FishingInfo MonsterHuntUserInfo PvpBattleUserInfo
```

### 5.4 还缺哪些端点会导致卡住

| 端点 | 现状 | 风险 |
|---|---|---|
| 上面 58 个批量项 | **全部有官方字节模板**（0 缺失） | 无 |
| `PresetInfo` | 样本是空对象 `{}`（`data\profile\PresetInfo.json`） | 若客户端取 `PresetInfo[0]` 会越界 → **待真实联调确认** |
| `GuildRaidPresetInfo` | P0 清单里有，但实录批次没请求；无样本 | 回空列表，客户端没请求就无影响 |
| `PackInfo` | 模板含 `Id=1/21/11012/3007` | 已满足旧资料"必须含 1/21/0"的坑 |
| `CharInfo` | 39 个角色 | 满足"至少 1 个" |
| `MailInfo` | 0 封邮件，`TotalCount` 现算 | 空邮箱正常 |
| `Attendance` | 3 常驻 + 2 通行证 | 正常 |
| **`BattlePhaseChange`** | **无样本、未实现** | ★ 战斗推进会卡（`OpenPacketErrorPopup`）——S3/S4 第一优先 |
| `QuickBattle` / `CharGrowth` / `CharLevelUp` / `EquipUpgrade` 等写接口 | 未实现 | 点了会报错，但不影响进大厅 |

> 结论：首屏链路（S1+S2）**没有阻塞缺口**；真正会卡住的是战斗推进 `BattlePhaseChange`，
> 以及所有"点了会改状态"的写接口 —— 这就是 S3 的输入。

### 5.5 故意偏离官方样本的地方

| 端点 | 官方样本 | 我们的行为 | 原因 |
|---|---|---|---|
| `CostumeUse` | `errorType = -3`（QUERY_ERROR，官方因非法参数报错） | 回 `errorType=0` + 模板数据 | 那是录制时的失败请求，不是接口语义 |
| `ServerInfo` | `LogServerInfo` / `CharServerInfo` / `CouponWebInfo` 非空 | 置空 | 离线不联外网（关日志上报、不连聊天 TCP、禁优惠券页） |
| `MissionInfo` | 固定重置时间 | 按 KST 05:00 现算 | 否则倒计时是过去时间 |

golden_test 已把前两类登记为"预期差异/故意偏离"，不会误判为回归。

### 5.6 客户端假定列表非空的接口（最小元素数要求）

> 生成自 	ools/gen_nonempty_table.py：元素数取自官方响应样本，硬要求取自客户端源码/旧踩坑记录。
> 原则：宁可返回"字段齐全但内容为空"的对象，也不要返回"结构缺失"的空字节；
> 下表中要求 ≥1 的字段，批次 2 及以后实现时必须保证非空。

<!-- BEGIN NONEMPTY -->
| 端点 | 顶层列表字段（官方样本元素数） | 最小要求 | 依据 |
|---|---|---|---|
| `AchievementInfo` | `AchievementInfo`×51 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `AllCharRefresh` | `BuffStatInfo`×3 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `Attendance` | `AttendanceAlwaysInfo`×3, `LoginPassPackageInfo`×2 | ≥1 | 签到 UI 按列表渲染 |
| `AttendanceInfo` | `AttendanceTime`×1 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `AvatarInfo` | `ItemInfo`×3 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `BattleEnd` | `CharInfo`×5 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `BattleEnter` | `BuffStatInfo`×2 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `BattleVerifyState` | `RedCharInfo`×1, `BlueCharInfo`×5 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `CashShopInfo` | `ProductInfo`×45 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `CharAllRevival` | `CharInfo`×9 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `CharInfo` | `CharInfo`×39 | ≥1 | 角色列表为空则大厅无角色可上阵 |
| `CharScoutInfo` | `AppearCharId`×2 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `CharVoteInfo` | `CandidateId`×55, `RoundScheduleInfo`×5 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `ChargeCostInfo` | `CostTimeInfo`×9, `EventScheduleInfo`×1 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `CommunityRewardInfo` | `CommunityRewardInfo`×5 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `Cooking` | `ItemInfo`×1 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `CostumeInfo` | `CostumeInfo`×43 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `DeckCharAutoRevive` | `DeckInfo`×5, `FieldDeckInfo`×5 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `DeckInfo` | `DeckInfo`×5, `TalentSlotInfo`×4 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `EatFoodAuto` | `RecoveryCharInfo`×1 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `EquipBatchUse` | `CharInfo`×1 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `EquipInfo` | `EquipInfo`×7 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `EquipSequenceUpgrade` | `ConsumeItemInfo`×1 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `EventExchangeInfo` | `EventExchangeInfo`×4, `EventExchangeRewardInfo`×26 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `EventExchangeReward` | `ChangeExchangeRewardInfo`×5 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `EventHubInfo` | `EventHubInfo`×2 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `EventMissionInfo` | `MissionInfo`×49 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `EventRewardHistory` | `HistoryInfo`×3 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `EventScheduleInfo` | `EventScheduleInfo`×65, `DelayedVisibilityScheduleInfo`×66 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `FieldDeckInfo` | `FieldDeckInfo`×5 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `FieldMonsterEvent` | `ItemInfo`×1 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `FishingInfo` | `MapId`×1 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `FishingItemInfo` | `RodInfo`×1, `ItemInfo`×1 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `FriendRecommend` | `FriendInfo`×10 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `FriendshipInfo` | `FriendshipInfo`×1, `CounselingInfo`×1 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `FriendshipSpecialEpisodeInfo` | `Info`×6 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `GachaInfo` | `ScheduleInfo`×26, `GachaUserInfo`×8, `GachaFixedInfo`×4, `StepUpScheduleInfo`×3 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `HuntingGroundInfoList` | `HuntingGroundInfo`×2 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `ItemInfo` | `ItemInfo`×76 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `MailHistoryInfo` | `MailInfo`×6 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `MailInfo` |  | — | 官方样本非空，客户端按列表渲染 |
| `MiniGameHubInfo` | `MiniGameHubInfo`×7 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `MissionInfo` | `MissionInfo`×8 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `MissionSectionReward` | `ItemInfo`×1 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `MonsterHuntScheduleInfo` | `MonsterHuntScheduleInfo`×1, `SeasonHistory`×85 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `MonsterInfo` | `MonsterInfo`×5 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `NoticeInfo` | `NoticeInfo`×1 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `PackInGameInfo` | `QuestInfo`×1, `ReputationInfo`×1, `MapActiveInfo`×1 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `PackInfo` | `PackInfo`×4 | 含 Id=1/21 | 旧资料踩坑：缺 21 会崩 `PackDBInfo id:21` |
| `PackPreviewInfo` | `QuestInfo`×1, `QuestTitleInfo`×1 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `PassInfo` | `PassInfo`×15, `PassRewardInfo`×5 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `PictorialBookInfo` | `PictorialbookInfo`×56 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `PrestigeSkinInfo` | `PrestigeSkinInfo`×1 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `QuestClear` | `DeckInfo`×5 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `QuestMaxClearInfo` | `MaxClearInfo`×2 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `RecipeInfo` | `RecipeId`×2 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `RootSortIdInfo` | `RootSortInfo`×1 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `ScheduleInfo` | `ScheduleInfo`×9, `RegularSeasonInfo`×5 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `SeasonRewardInfo` | `RewardInfo`×3 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `ServerInfo` | `InfoList`×1 | ≥1 | `InfoList.ToList()[0]` 直接取（ὩὣὦὮὡὬὦὮὦὭὢ.cs:5344） |
| `SkyWayScheduleInfo` | `ScheduleInfo`×7 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `SupporterBattleInfo` | `RecommendedSupporterInfo`×1 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `TodayQuestInfo` | `TodayQuestId`×63 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `TutorialInfo` | `TutorialClearId`×22 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `WaypointInfo` | `WaypointId`×4 | ≥1 | 官方样本非空，客户端按列表渲染 |
| `PresetInfo` | （无样本） | ≥1 | 按 `Count >` 保护（安全）；我们生成 5 条 |
| `GuildRaidPresetInfo` | （无样本） | ≥1 | 按 `Count >` 保护（安全）；我们生成 5 条 |
<!-- END NONEMPTY -->

### 5.7 冷启动接口清单（按客户端请求顺序）

> 生成自 	ools/gen_coldstart.py。第 13 步的 58 个批量项按客户端请求顺序展开。
> 数据来源：动态=有 handler 按状态生成；官方字节模板=回放官方 protobuf 字节；空结构=schema 默认。
> clean/dirty：clean 表示该端点状态未被写接口改过，仍回官方字节。

<!-- BEGIN COLDSTART -->
| # | 方法 | 端点 | 数据来源 | clean/dirty | 备注 |
|---|---|---|---|---|---|
| 1 | POST | `StateCheckInfoJson` | 动态（状态驱动） | - | 普通 JSON（非 protobuf 信封） |
| 2 | PUT | `MaintenanceInfo` | 动态（状态驱动） | clean | 明文 |
| 3 | PUT | `ServerInfo` | 动态（状态驱动） | clean | 明文；返回后 base 切到 GameServerInfo |
| 4 | PUT | `LoginUser` | 动态（状态驱动） | clean | 固定 key；Set-Cookie + UserKey |
| 5 | PUT | `EventScheduleInfo` | 动态（状态驱动） | clean | 活动日程 |
| 6 | PUT | `NoticeInfo` | 动态（状态驱动） | clean | 明文 ×2 |
| 7 | PUT | `LoginEvent` | 官方字节模板 | clean | 登录活动 |
| 8 | PUT | `BalanceVersionCheck` | 动态（状态驱动） | clean | 余额/版本校验 |
| 9 | PUT | `ScheduleInfo` | 动态（状态驱动） | clean | 赛季日程 |
| 10 | PUT | `ChargeCostInfo` | 动态（状态驱动） | clean | 充值阶梯 |
| 11 | PUT | `EquipInfo` | 动态（状态驱动） | clean | 装备 |
| 12 | PUT | `AchievementInfo` | 动态（状态驱动） | clean | 成就 |
| 13 | PUT | `BatchRequest` | 动态（状态驱动） | - | ★ 58 项一次发出（见下表） |
| 14 | ↳ | `EventHubInfo` | 官方字节模板 | clean | 批量项 |
| 15 | ↳ | `MiniEventHubInfo` | 官方字节模板 | clean | 批量项 |
| 16 | ↳ | `TotalWarRewardState` | 官方字节模板 | clean | 批量项 |
| 17 | ↳ | `DispatchInfo` | 官方字节模板 | clean | 批量项 |
| 18 | ↳ | `QuestMaxClearInfo` | 动态（状态驱动） | clean | 批量项 |
| 19 | ↳ | `CharPartnerInfo` | 动态（状态驱动） | clean | 批量项 |
| 20 | ↳ | `CommunityRewardInfo` | 官方字节模板 | clean | 批量项 |
| 21 | ↳ | `EquipPresetInfo` | 官方字节模板 | clean | 批量项 |
| 22 | ↳ | `MyRoomItemInfo` | 官方字节模板 | clean | 批量项 |
| 23 | ↳ | `EvilCastleTowerInfo` | 官方字节模板 | clean | 批量项 |
| 24 | ↳ | `PrestigeSkinInfo` | 官方字节模板 | clean | 批量项 |
| 25 | ↳ | `RecipeInfo` | 官方字节模板 | clean | 批量项 |
| 26 | ↳ | `PersonalInfo` | 动态（状态驱动） | clean | 批量项 |
| 27 | ↳ | `RootSortIdInfo` | 官方字节模板 | clean | 批量项 |
| 28 | ↳ | `TutorialInfo` | 动态（状态驱动） | clean | 批量项 |
| 29 | ↳ | `LifeUserInfo` | 官方字节模板 | clean | 批量项 |
| 30 | ↳ | `MonsterHuntScheduleInfo` | 官方字节模板 | clean | 批量项 |
| 31 | ↳ | `MyLikeInfo` | 官方字节模板 | clean | 批量项 |
| 32 | ↳ | `CashBonusInfo` | 官方字节模板 | clean | 批量项 |
| 33 | ↳ | `DailyStoryInfo` | 官方字节模板 | clean | 批量项 |
| 34 | ↳ | `CashMailInfo` | 官方字节模板 | clean | 批量项 |
| 35 | ↳ | `FireWorksInfo` | 官方字节模板 | clean | 批量项 |
| 36 | ↳ | `SquareRewardInfo` | 官方字节模板 | clean | 批量项 |
| 37 | ↳ | `SpineInteractionAchievementInfo` | 官方字节模板 | clean | 批量项 |
| 38 | ↳ | `MasterTitleInfo` | 官方字节模板 | clean | 批量项 |
| 39 | ↳ | `FriendshipSpecialEpisodeInfo` | 官方字节模板 | clean | 批量项 |
| 40 | ↳ | `ColosseumUserInfo` | 官方字节模板 | clean | 批量项 |
| 41 | ↳ | `EvilCastleDailyRewardState` | 官方字节模板 | clean | 批量项 |
| 42 | ↳ | `MiniGameDefenseInfo` | 官方字节模板 | clean | 批量项 |
| 43 | ↳ | `GuildInitInfo` | 官方字节模板 | clean | 批量项 |
| 44 | ↳ | `DeckCostumeSettingInfo` | 官方字节模板 | clean | 批量项 |
| 45 | ↳ | `CafeteriaInfo` | 官方字节模板 | clean | 批量项 |
| 46 | ↳ | `AvatarShopWishListInfo` | 官方字节模板 | clean | 批量项 |
| 47 | ↳ | `IdCardPresetInfo` | 官方字节模板 | clean | 批量项 |
| 48 | ↳ | `MiniGameHubInfo` | 官方字节模板 | clean | 批量项 |
| 49 | ↳ | `PackInfo` | 动态（状态驱动） | clean | 批量项 |
| 50 | ↳ | `MailInfo` | 动态（状态驱动） | clean | 批量项 |
| 51 | ↳ | `FishingTrapInfo` | 官方字节模板 | clean | 批量项 |
| 52 | ↳ | `FriendshipInfo` | 官方字节模板 | clean | 批量项 |
| 53 | ↳ | `EventExchangeInfo` | 官方字节模板 | clean | 批量项 |
| 54 | ↳ | `CharAwakeInfo` | 官方字节模板 | clean | 批量项 |
| 55 | ↳ | `PresetInfo` | 动态（状态驱动） | clean | 批量项 |
| 56 | ↳ | `RoomChatReportAndBlockInfo` | 官方字节模板 | clean | 批量项 |
| 57 | ↳ | `CostumeInfo` | 动态（状态驱动） | clean | 批量项 |
| 58 | ↳ | `ItemInfo` | 动态（状态驱动） | clean | 批量项 |
| 59 | ↳ | `GuildRaidSeasonReward` | 官方字节模板 | clean | 批量项 |
| 60 | ↳ | `FishingCollectionInfo` | 官方字节模板 | clean | 批量项 |
| 61 | ↳ | `CharInfo` | 动态（状态驱动） | clean | 批量项 |
| 62 | ↳ | `PassInfo` | 动态（状态驱动） | clean | 批量项 |
| 63 | ↳ | `SeasonRewardInfo` | 官方字节模板 | clean | 批量项 |
| 64 | ↳ | `AvatarInfo` | 官方字节模板 | clean | 批量项 |
| 65 | ↳ | `CashShopInfo` | 动态（状态驱动） | clean | 批量项 |
| 66 | ↳ | `DatingInfo` | 官方字节模板 | clean | 批量项 |
| 67 | ↳ | `FriendInfoList` | 官方字节模板 | clean | 批量项 |
| 68 | ↳ | `CharScoutInfo` | 官方字节模板 | clean | 批量项 |
| 69 | ↳ | `FishingInfo` | 官方字节模板 | clean | 批量项 |
| 70 | ↳ | `MonsterHuntUserInfo` | 官方字节模板 | clean | 批量项 |
| 71 | ↳ | `PvpBattleUserInfo` | 官方字节模板 | clean | 批量项 |
| 72 | PUT | `HuntDispatchInfo` | 官方字节模板 | clean | 狩猎派遣 |
| 73 | PUT | `EventMissionInfo` | 官方字节模板 | clean | 活动任务 |
| 74 | PUT | `MissionInfo` | 动态（状态驱动） | clean | 任务 |
| 75 | PUT | `EventRewardHistory` | 官方字节模板 | clean | 活动奖励记录 |
| 76 | PUT | `PackEventStoryInfo` | 官方字节模板 | clean | 活动剧情 |
| 77 | PUT | `PackEventBattleInfo` | 官方字节模板 | clean | 活动战斗 |
| 78 | PUT | `FishingItemInfo` | 官方字节模板 | clean | 钓鱼道具 |
| 79 | PUT | `MonsterHuntDeckInfo` | 官方字节模板 | clean | 怪物狩猎牌组 |
| 80 | PUT | `PictorialBookInfo` | 官方字节模板 | clean | 图鉴 |
| 81 | PUT | `Attendance` | 动态（状态驱动） | clean | 签到 |
| 82 | PUT | `AllCharRefresh` | 官方字节模板 | clean | 全角色刷新 |
| 83 | PUT | `AttendanceInfo` | 动态（状态驱动） | clean | 今日签到 |
<!-- END COLDSTART -->

## 6. 已知问题 / 风险

| # | 问题 | 现状 | 对策 |
|---|---|---|---|
| 1 | schema 缺 164 个 `*Response`（多为空消息，如 `BalanceVersionCheckResponse`） | 已按空消息处理（编码 0 字节） | 遇到非空但缺 schema 的，从 ILSpy 反查补表 |
| 2 | schema 里 14 个 `map` 字段丢掉了 key/value 类型 | 解码保留原始 bytes，编码跳过并告警 | 需要时按 ILSpy 手工补类型 |
| 3 | `packetCode` 有 3 个接口官方实测回 0（GachaBuy / CostumePotentialConnect / FieldDeckSave），与枚举值不同 | 以实测值为准 | 出错弹窗时才依赖它，成功路径无影响 |
| 4 | 169 个 fixture 中约 80 个的响应无法用单一 UserKey 解密 | 用 88 个会话 UserKey 穷举 + 长度/结构校验解决 | 见 §3 |
| 5 | `RewardInfoBundle` 数组长度必须与请求一致 | 写接口还没做 | S3 只能原位替换，不能追加 |
| 6 | 年龄门 / Neon 登录 | 回 `NeedsAgeVerification=false` 跳过 | 客户端仍需 patch Neon（资料 §5.4） |
| 7 | 73 个 fixture 的请求体既无 `decoded` 又解不开（会话 key 丢失） | golden_test 回退到 schema 默认请求（`Seq=1`）回放 | 模板响应与请求参数无关，S1 结构校验不受影响 |
| 8 | `CostumeUse` 官方样本本身是错误响应（`errorType=-3` QUERY_ERROR） | golden 对官方负错误码不比对该字段 | 我们仍回成功 + 模板数据 |
| 9 | `ServerInfo.LogServerInfo/CharServerInfo/CouponWebInfo` 故意置空（离线不联外网） | golden 记为"预期差异" | 需要聊天/日志时改 `config/server.json` |
| 10 | 模板响应是"某次请求"的快照，与当前请求参数无关（如 GachaBuy 永远同一结果） | S1 只做结构与链路 | S2/S3 逐端点动态化 |
| 11 | `PresetInfo` / `GuildRaidPresetInfo` 空列表风险 | **已解除**：客户端 `Count > num2` 有保护（`ὩὣὦὮὡὬὦὮὦὭὢ.cs:12062`、`ὠὬὦὦὨὡὯὮὠὮὥ.cs:822`），空列表也会自己补 `PresetDBInfo{Slot=i}` | 仍按状态生成 5 条合法预设，UI 才有名字 |
| 12 | `BattlePhaseChange` 缺样本 | 已确认**只用于多阶段战斗**（PhaseBattle），普通关卡不发；详见 S3 战斗链路设计 | 归入怪物狩猎/公会战批次 |
| 13 | 服务器时区/重置点 | `MissionInfo`/`CashShopInfo` 已按 KST 05:00（UTC 20:00）现算 | 与客户端 `TimerManager +9h` 对齐 |



## 7. 变更记录

### 报数（每批）

```
S2 完成: 已动态化 12/58（首批批量内）+ 8 个首屏单包  golden=162/162  dynamic_check 6/6 全绿
  PresetInfo/GuildRaidPresetInfo 已补最小合法内容（各 5 条预设）
  非空列表要求表: 65 行（§5.6）
  战斗链路设计: 已写入 S3 章节
  实机就绪: 443 TLS 可起 / 请求日志含 Seq+errorType+耗时 / 冷启动清单 83 行（§5.7）
```

- 2026-12-06 S0 完成：目录骨架、协议层（schema/AES/信封/包码）、明文四件套 + 登录链路、
  配置文件、包码表（枚举 652 + fixture 覆盖 3 = 666 条）、curl 自测通过。
- 2026-12-06 S1 完成：
  - `tools/build_templates.py` 从 88 个会话 UserKey 恢复出 **160 个端点的官方原始
    protobuf 字节**（0 失败），存 `data/templates/*.bin`，构建时按 length/base64/schema 三重校验
  - `tools/golden_test.py` 回放 162 个协议端点，**100% 通过**，154 个字节完全一致
  - 修正三处编解码真问题（float/double tag、默认值写盘、缺 schema 抛异常）
  - 新增 `StateCheckInfoJson`（POST 普通 JSON，非 protobuf 信封）
  - 批量通道：按请求 path 逐项回包，`Batch` / `BatchRequest` 都接
- 2026-12-06 S2 批次 1（10 个代表性端点）：
  - 新增 `state/player.py`：12 个 section 从官方模板播种（39 角色 / 76 道具 / 43 服装 /
    7 装备 / 5 牌组 / 26 卡池 / 8 任务），持久化 `state/player.json`
  - 动态化：`CharInfo` `CostumeInfo` `ItemInfo` `EquipInfo` `DeckInfo` `GachaInfo`
    `MailInfo` `MissionInfo` `Attendance` `AttendanceInfo` `UserContentsInfo` `PersonalInfo`
  - clean/dirty：未改过的 section 仍回官方原始字节（保 151 个端点字节级一致），
    改过的按状态重编码
  - `Seq` 回显：`RecipeInfo`（+ `FieldObjectResearch`）按请求 Seq 回填
  - 新增 `tools/dynamic_check.py`：改状态 → 重启 → 读接口反映新值，全绿
  - 修 `MailDBInfo.ItemType/ItemId/ItemCount` 是 repeated、手写状态传单值会崩的容错
  - golden 保持 **162/162**（日志 `docs/golden-s2-batch1.log`）
- 2026-12-06 S2 批次 2（再 10 个，累计 20）：
  - 新增动态端点：`EventScheduleInfo`（只把**已结束**的活动置 false；官方未开始也标 true，
    说明 IsActive 是"版本启用"而非时间窗）、`ScheduleInfo`（赛季过期自动推进）、
    `ChargeCostInfo`（阶梯价格可由 `counters.charge_steps` 覆盖）、
    `AchievementInfo`（`progress.achievement_values` 覆盖）、`PackInfo`（强制补 Id=1/21）、
    `QuestMaxClearInfo`（由 PackInfo.ClearQuestCount 投影）、`PassInfo`（`progress.pass_exp`）、
    `CashShopInfo`（日/周/月重置时间现算）、`TutorialInfo`（`progress.tutorial_clear`）、
    `CharPartnerInfo`（`progress.char_partner`）
  - 新增 `routes/preset.py`：`PresetInfo` / `GuildRaidPresetInfo` 返回 5 条合法预设
    （槽 0 用当前牌组 + 角色服装映射），解决"空对象可能越界"的风险
  - `state/player.py` 增加 `progress` 区与 10 个 section（共 20 个）
  - `tools/gen_nonempty_table.py`：从官方样本生成 65 行"最小元素数"表（§5.6）
  - `tools/gen_coldstart.py`：生成 83 行冷启动清单（25 步 + 58 个批量项，§5.7）
  - `app.py` 日志升级：控制台/JSONL 现在含 `endpoint + Seq + 耗时 + errorType`
  - 实测 `python app.py --tls --port 443`：`curl --resolve mt.bd2.pmang.cloud:443:127.0.0.1`
    返回 200 且 `ssl_verify_result=0`
  - golden 保持 **162/162**；dynamic_check 扩到 6 项（含 PackInfo→QuestMaxClearInfo 投影、
    TutorialInfo、AchievementInfo）全绿

## 8. 实机对接（游戏目录操作记录）

### 8.1 授权与纪律

- **只允许改 5 个文件**（其余游戏文件一律不碰）：
  Assembly-CSharp.dll、Neo.Unity.Neon.dll、Neo.Unity.Neon.Auth.Firebase.Apple.dll、
  Neo.Unity.Neon.Auth.Firebase.Google.dll、launcher.settings
- 改前必须：核对原始备份哈希 → 备份当前文件 → 停游戏进程
- 每次实验结束可一键还原：pwsh tools\restore_game.ps1（见 8.3）

### 8.2 文件清单与哈希（2026-12-06 09:51 核对，5/5 与原始一致）

| 文件 | 大小 | SHA256（前 16 位） | 游戏目录 |
|---|---|---|---|
| Assembly-CSharp.dll | 54,544,896 | 1F4C8DDE23CDB1F2 | BrownDust II_Data\Managed\ |
| Neo.Unity.Neon.dll | 91,648 | 5CC0DD5DBF196EF6 | 同上 |
| Neo.Unity.Neon.Auth.Firebase.Apple.dll | 14,336 | F44DEDF2994A7C79 | 同上 |
| Neo.Unity.Neon.Auth.Firebase.Google.dll | 12,800 | A65A9E63F5CBA360 | 同上 |
| launcher.settings | 43 | D5B0123C4DC8DB8B | 游戏根目录 |

- 原始备份：D:\Neowiz\BD2_original_managed\（扁平结构）
- 本次时间戳备份：D:\Neowiz\BD2_gamedir_backup_20261206-095102\（Managed\ 结构）
- 游戏根目录：D:\Neowiz\Browndust2\BrownDust2_10000002

### 8.3 一键还原

`powershell
pwsh tools\restore_game.ps1              # 从 BD2_original_managed 还原并校验
pwsh tools\restore_game.ps1 -FromBackup  # 从最近一次时间戳备份还原
pwsh tools\restore_game.ps1 -VerifyOnly  # 只校验，不动进程/不写文件
`

> 踩坑记录：
estore_game.ps1 最初版本在 -VerifyOnly 下也会结束游戏进程，
> 首次自检时误杀了当时正在运行的 BrownDust II（PID 44576）。已修：只有真正写入时才停进程。

### 8.4 环境准备（第 1 / 2 / 4 步，已完成）

| 项 | 状态 | 证据 |
|---|---|---|
| 证书信任（第 1 步） | ✅ | 自签证书 SAN=mt/api/dl.bd2.pmang.cloud + localhost + 127.0.0.1，指纹 3C8D2063471D4B66B621706B779F1BB2514B03E6，已导入 Cert:\LocalMachine\Root；curl **不带 -k** 返回 200 / ssl_verify_result=0 |
| hosts（第 2 步） | ✅ | 127.0.0.1 mt/api/dl.bd2.pmang.cloud 三条；原文件备份在 _snapshots\hosts.before-bd2.bak |
| 资源 CDN（第 4 步） | ✅ | D:\BD2SelfHost\cdn\local-flat 的 11,593 个文件；/ServerData/... 版本段做**无关映射**（客户端要 20261202213817，镜像目录是 20261202213558）；catalog_alpha.hash 32B、bundle 200、缺失 404、Range 206 |
| 游戏数据（dbdata） | ✅ | 用本机 %LocalLow%\Gamfs\BrownDust II\Data\t 的 88 个加密 DB 重新打包：gamedata/20261204161831/release/common-dbdata.bin = 205,156,947 B + .info；Range 206 |
| 客户端看到的 ServerInfo | ✅ | GameServerInfo=https://mt.bd2.pmang.cloud/、CdnInfo=https://dl.bd2.pmang.cloud/ServerData、GameDataInfo=https://dl.bd2.pmang.cloud/GameData、GameDataVersion=20261204161831 |

### 8.5 尚未执行

- **第 3 步 Neon 短路补丁：未打**（等指示；只打 [4b]，其余补丁不打）
- 第 5 步启动客户端：未做

## 9. 单机简化实现与 Debug 控制台

> 用户明确：**用途是单机游玩所有内容**。登录/支付/抽卡没必要照搬，抽卡以后再说，
> 需要角色/资源时直接写 Debug 控制台加。

### 9.1 处理原则

| 类别 | 处理 | 本项目的落地 |
|---|---|---|
| 阻塞类（不回就卡住） | 必须实现，内容最小合法 | LoginUser/ServerInfo/MaintenanceInfo/Batch/首屏读接口 |
| 装饰类（只是界面数据） | 结构合法、内容精简 | 图鉴/排行/好友/公会/活动列表 → 官方字节模板 |
| 可跳过类（客户端有容错） | 空结构 / 静默错误码 | BattlePhaseChange/反作弊/推送 |
| 可伪造成功类 | 永远成功、不做真实逻辑 | BattleEnter/Start/End、购买类 |

### 9.2 故意简化清单

| 接口 | 简化方式 | 客户端预期反应 |
|---|---|---|
| LoginUser | 恒成功，固定本地账号 OwnerIndex=32000001、UserKey=0123…cdef，**不校验令牌/密码/设备** | 直接进大厅；没打过 Neon 补丁时到不了这一步 |
| JoinUser | 不需要（账号恒存在） | 不会调用 |
| MaintenanceInfo | 恒 MaintenanceType=0 / ConnectType=0 | 不弹维护 |
| ServerInfo | 游戏服指向本机；LogServerInfo/CharServerInfo/CouponWebInfo 置空 | 关日志上报、不连聊天、优惠券页禁用 |
| CashShopInfo | **空商品列表** + 正常重置时间 | 商店入口隐藏/空 |
| ChargeCostInfo | **空 CostTimeInfo** | 无充值项 |
| 所有 *Buy/*Purchase | 未实现 → 空结构或官方错误码 | 点了报错，不卡流程 |
| GachaInfo | **空卡池列表** | 抽卡入口隐藏 |
| GachaBuy | **rrorType=9999（静默失败）** + 空 data | 不弹窗、不抽卡 |
| BattleEnter | 官方样本当最小战斗上下文（卡组 id 合法） | 能进战斗 |
| BattleStart | 固定 BattleRandomSeed=123456789 | 客户端播种，战斗在本地算 |
| BattleEnd | **恒成功**：回显客户端胜负/战后角色，奖励用固定样本包，不校验 | 结算通过、给固定奖励 |
| BattlePhaseChange | 未实现（空结构）；主线不发，只有多阶段战斗用 | 主线无影响 |
| BattleVerifyState / IsBattleVerifyOn | 一律 false，不做服务端复算 | 无反作弊分支 |
| PackInfo | **全解锁**：ClearQuestCount=9999、强制含 Id=1/21 | 卡带/章节全开 |
| QuestMaxClearInfo | 由 PackInfo 投影（全 9999） | 任务全开 |

### 9.3 Debug 控制台（admin）

跟服务端**同进程**，改的是内存里的 state.player，改完立刻对后续请求生效；
落盘到 state/player.json。**客户端有缓存，改完要重启客户端**（单机够用）。

地址：http://127.0.0.1:8899/admin（config.admin 可关/改端口）

| 方法 | 路径 | 作用 |
|---|---|---|
| GET | /admin | 网页控制台（角色搜索、全角色 100 级、货币、道具、解锁、状态） |
| GET | /admin/state | 导出完整状态 JSON |
| GET | /admin/chars | 角色表（1232 个基础形态，带中英文名与 owned 标记） |
| POST | /admin/grant_char | {charId, level} 加角色（自动建对应服装） |
| POST | /admin/grant_item | {itemId, count, itemType} 加道具 |
| POST | /admin/set_currency | {gold, freeJewelry, jewelry, catalyst, mileage} |
| POST | /admin/set_level | {level}（UserDBInfo 无 Level 字段，按 Exp=level*1000 近似） |
| POST | /admin/unlock_all | 所有卡带 ClearQuestCount=9999 |
| POST | /admin/grant_all_chars | 按 CharTable 全量发角色（1232 个） |

角色名来源：%LocalLow%\Gamfs\BrownDust II\bd2_offline\char_names.tsv；
角色表：nalysis/export/common/CharTable.jsonl（按 UniqueCharId 去重取基础形态）。

实测：grant_char(20,100) 后 CharInfo 从 39 → 40，Id=20 Level=100；
set_currency 后 LoginUser 立刻返回新金币。

- 2026-12-06 单机简化工（按用户指示）：
  - LoginUser 固定账号/固定 UserKey，不校验令牌；JoinUser 不再需要
  - 支付：CashShopInfo/ChargeCostInfo 返回空列表；抽卡：GachaInfo 空卡池、GachaBuy 静默失败 9999
  - PackInfo/QuestMaxClearInfo 全解锁（9999）
  - 战斗三件套简化实现：BattleEnter 最小上下文、BattleStart 固定种子、BattleEnd 恒成功
  - 新增 dmin.py：同进程 Debug 控制台（9 个接口 + 网页 UI，角色表 1232 个）
  - smoke_check.py：战斗三件套 + 首屏 58 项批量，10/10 通过
  - golden 仍 162/162（简化端点用 lenient 比对，故意差异登记在 §9.2）
- 2026-12-06 实机准备回滚：hosts 已恢复官方解析（真实 IP 已验证），新增
  	ools/enable_hosts.ps1 / 	ools/disable_hosts.ps1 一键切换；新增 docs/LOGIN_CHAIN.md
  （登录链路逐跳取证 + 官服隔离说明）

### 8.7 轮次 1 之后的修复（FieldDeckInfo / DeckInfo / batch 日志）

**1) FieldDeckInfo 对齐真实角色**（`routes/fielddeck.py`）

- 客户端判定：`CharInvenIndex<=0` 或 `CharInfo` 查不到 → **静默丢弃该槽位**（`ὩὥὤὨὢὢὫὮὬὨὭ.cs:509-520`），
  所以模板里那 5 个 `5521339xx` 全被丢掉 → 野外队伍为空。
- 现在按当前状态挑 5 个等级最高的角色，`CostumeInvenIndex` 从 `CostumeInfo` 按 `UseChar` 匹配。
- 实测返回：`551406371 / 551009263 / 551161169 / 551422377 / 551165008`（全部存在于 `CharInfo`）。

**2) DeckInfo 同步加固**（`routes/deck.py`）

- 战斗牌组同样按 `CharInvenIndex` 查角色（`同文件:670-680`）；模板里的 5 个当前恰好有效，
  但状态一变就会失效 → 现在先校验，失效则按当前角色重建 5 个槽位。
- `DeckSave` / `FieldDeckSave` 改为把客户端提交的槽位写回状态（S3 基础版）。

**3) batch 日志修正**（`routes/batch.py` + `app.py`）

- `[Batch] FAIL path=/Xxx err=...`：逐项失败现在带真实 path。
- 控制台改为 `err=batch[58items/0err]`。**之前日志里的 `batch[58]` 是项目数、不是错误数**，
  轮次 1 实际 58 项全部 `errorType=0`，没有单项失败。

**4) 实机脚本**

- `tools/prepare_realtest.ps1`：检查代理 → 校验原始态 → 打 [4b] → 开 hosts → 校验 443
- `tools/finish_realtest.ps1`：停游戏 → 还原 5 文件 → 关 hosts → 双重校验

> 环境已还原：游戏 5/5 原始、hosts 3/3 真实 IP、代理未改（`ProxyEnable=0` 由 lead 设置）。
> 回归：golden 162/162、smoke 10/10。


## 10. 三档模式 / 全新账号种子 / 动态覆盖率

> 方向调整（用户拍板）：**不再以"回放官服字节"为主**，改成"全新账号 + 状态驱动生成"，
> 模板降级为兜底。目标是把自建服真正逆向出来。

### 10.1 三档模式（`config.state.mode`，默认 `hybrid`）

| 模式 | 行为 | 用途 |
|---|---|---|
| `template` | 已实现端点里，状态没改过的仍回官方 protobuf 字节 | **保底/回归基线**（golden 严格比对只在它下面跑） |
| `hybrid` | 有 handler 的端点走动态生成，没有的回官方模板 | **默认**，过渡态，保证能进游戏 |
| `fresh` | 同 hybrid，但"回模板"会被记成**缺口**（写进 `state/coverage.json`） | 施工图：跑一遍冷启动就知道还差哪些接口 |

实现位置：
- `dispatch.py`：handler 永远优先；无 handler 才回模板；`fresh` 额外打 gap 标记
- `routes/_util.serve_section`：只有 `template` 模式才走"clean 状态回原始字节"的捷径
- `coverage.py`：每次响应记录 `dynamic / template / empty / error / gap`

### 10.2 全新账号种子（官方 `JoinUser` 内容拆成状态）

`starter.py` 是唯一数据源，`tools/seed_fresh.py` 把它写进 `state/player.json`：

| 角色 Id | 名字（char_names.tsv） | InvenIndex | 服装 |
|---|---|---|---|
| 6470 | 卡森 | 552133975 | 64701 |
| 6480 | 黎迪雅 | 552133976 | 64801 |
| 6490 | 莉兹内 | 552133977 | 64901 |
| 6500 | 比阿特丽丝 | 552133982 | 65001 |
| 6010 | 威格 | 552133983 | 60101 |

- 全部 `Level=1 / TalentLevel=1 / SolidarityReward=1`，Hp 用官方值（264/181/164/160/7）
- 6 个初始道具：`101(T7) / 27(T13) / 1(T14) / 1(T25) / 181(T25) / T4×10000`
- `UserInfo` 槽位：`InvenSlot=100 / StorageSlot=100 / EquipSlot=500 / PresetSlot=5 / MyRoomSlot=9` 等
- **硬约束**：`NewbiePassStep=1`（客户端会 `GetNewbiePassTableByPassStep`，查不到直接
  `DataNotFoundException`，见 `MenuUI.cs:3040`）、`LevelReward=1`、`JoinTime/LoginDate=当前毫秒`
- `ViewItemInfo` **不落库**，只在 `JoinUser` 响应里现场生成
- 牌组/野外队伍各 5 人（正是这 5 个初始角色 → 之前 `FieldDeckInfo invenIndex wrong` 的问题从种子层面消失）

`JoinUser` 也改成现场生成 `RewardInfoBundle`（`starter.join_reward_bundle()`），不再回整段模板。

### 10.3 动态覆盖率报告

`tools/report_coverage.py` → `docs/DYNAMIC_COVERAGE.md`，当前：

- 端点总数 **98**（冷启动 83 + 已注册 handler）
- 动态生成 **42** / 官方模板 **56** / 空结构 **0**
- **冷启动必需但仍是模板：56 个**（就是首批 58 项里没有专门 handler 的那些，见缺口清单）

### 10.4 验证结果

| 检查 | 结果 |
|---|---|
| `golden_test`（`mode=template`，严格） | **162/162**，字节一致 138 |
| `golden_test`（`mode=hybrid`，非严格：只验信封/可解析） | **162/162** |
| `smoke_check` | **10/10** |
| `fresh_boot_check`（`mode=fresh` + 全新种子） | **25/25**，走模板 56 个、缺口 56 个 |

### 10.5 怎么切模式

```powershell
# template（保底基线；需要"官方模板播种"的状态）
pwsh tools/reset_state.ps1          # 删 player.json，重启后按官方模板播种
# 改 config/server.json -> state.mode = "template"，重启服务端

# hybrid（默认）
# state.mode = "hybrid"，重启

# fresh（全新账号）
python tools/seed_fresh.py          # 写入官方新账号种子
# state.mode = "fresh"，重启服务端
```


### 10.6 真机轮次 2 修复：`QuestUpdate` NRE（`PackInGameInfo.QuestInfo` 缺失）

**现象**（fresh 模式真机）：进序章可操作场景后移动触发任务上报，客户端
`PackManager.RefreshQuestCondition` 对 `GetCurrentPackQuest(questId)` 的返回值直接
`ObjectId.Add(...)` → NRE → 退回标题页。

**根因（比"PackInfo 缺 quest 列表"更准确）**：

- 客户端当前包的任务列表来自 `PackManager.Enter(questInfoList, position)`，
  而 `Enter` 里是 `_currentPackQuestList.AddRange(questInfoList)`（`PackManager.cs:2083`）；
- 这个 `questInfoList` 来自 **`PackInGameInfoResponse.QuestInfo`**（字段 2），
  不是 `PackInfoResponse.SubQuestInfo`；
- 我们的 `PackInGameInfo` 一直在回官方模板，而模板里只有 **1 条**任务（`Id=1`），
  序章移动上报的是别的 questId → `GetCurrentPackQuest` 返回 null → NRE。

**修法**：

1. `starter.pack_quests(1)` 从客户端本地表 `analysis/export/common/QuestTable1.jsonl`
   读出 pack 1 的 **99 条**任务（`Id` + `PackId`，`Value=0`、`ObjectId` 空），
   写进 `state` 的 `PackInGameInfo.QuestInfo`（`tools/seed_fresh.py`）。
2. 新增 `routes/packgame.py`：
   - `PackInGameInfo` 从状态返回（模板的地图/坐标/活跃区保留，QuestInfo 换成 99 条）；
   - `QuestUpdate` 按 `QuestId` 找到任务后更新：
     条件类型属于 `ObjectId` 组（Collection/ObjectMove/Puzzle/…，`starter.OBJECT_ID_CONDITION_TYPES`）
     → 追加 `QuestValue` 到 `ObjectId`；否则写 `Value`；返回 `{UpdateQuestId, RewardInfoBundle:{}}`；
   - `QuestClear` 顺手实现：标记任务完成 + 提升 `PackInfo.ClearQuestCount`。
3. 实测：`PackInGameInfo` 返回 99 条；`QuestUpdate(3,[7])` → `ObjectId=[7]`；
   `QuestUpdate(1,[5])` → `Value=5`；`fresh_boot_check` 25/25；golden 162/162；smoke 10/10。

> 已写进 `docs/DYNAMIC_COVERAGE.md` 的"真机验证发现"小节。


### 10.7 真机轮次 3 修复：任务只显示一条 + 全新账号从开场开始

**问题 1：任务面板一次显示 8 条主线**

根因：`PackInGameInfo.QuestInfo` 的语义是**当前激活任务列表**（`PackManager.Enter` 里
`_questList.AddRange(quests)`，`PackManager.cs:2083`；UI 全量渲染），我们之前塞了 99 条。

修法：

- 种子里只放**第一条**：`Id=1`（规则：`QuestTable1` 中**没有 `PriorQuestId`** 的里 Id 最小者）
- `QuestClear` 响应带下一条：`QuestClearResponse.QuestInfo`（字段 2），客户端会 `AddQuest`
- **任务链推导规则**：`QuestTable1.NextQuestId`（99 条里 94 条有显式值），不看 QuestLevel；
  链路 1→2→3→…，末条无 `NextQuestId` 时返回空
- 实测：`PackInGameInfo.QuestInfo = [Id=1]`；`QuestClear(1)` → 响应 `QuestInfo={Id:2}`，
  再拉 `PackInGameInfo` 激活列表变成 `[Id=2]`

**问题 2：新号直接站在屋里，跳过了开场**

修法（`tools/seed_fresh.py` + `set_mode -Mode fresh`）：

| 项 | 值 |
|---|---|
| `PackInGameInfo.Position` | `{"MapId":1,"PlayerPosition":{"x":0,"y":0,"z":0},"ColleaguePositions":null}`（QuestTable pack1 首条任务 MapId=1；模板里 MapId=4 是"屋里"） |
| `PackInfo.ClearQuestCount` | `0`（fresh 模式下 `progress.unlock_all` 不生效，`routes/pack.py` 里按 mode 判断） |
| `PackInGameInfo.QuestInfo` | 只有 1 条 |
| `progress.tutorial_clear` | `[]`（教程未完成） |
| `progress.*` | 全部清空 |
| `LastPlayPackId` | `1` |

> 注：`SaveUserPosition` 是客户端**上报**接口，服务端不落库；真正决定"续玩落在哪"的是
> `PackInGameInfo.Position`。另外 `Position` 不能给空串——客户端会反序列化成 `null`，
> 后面 `positionData.MapId` 直接 NRE，所以给的是合法 JSON。
> `UserContentsInfo` 目前仍基于官方模板 + 身份覆盖（排行榜类字段不是"新号初始值"），已记入缺口。

**验证**：`fresh_boot_check` 25/25；`golden(hybrid)` 162/162；覆盖率 101 端点 / 动态 45 / 模板 56。


### 10.8 真机轮次 4：主角/序章起点/切图卡 Loading

**A. 队伍只有拉德尔**

- `starter.LEADER_CHAR`：`Id=10 拉德尔`、`InvenIndex=552134001`、服装 `Id=101`、`Hp=137`（CharTable.HealthValue）、`Level=1`
- `starter_char_rows()` = 拉德尔 + 官方 JoinUser 那 5 个（卡森/黎迪雅/莉兹内/比阿特丽丝/威格）**留在 roster**
- `starter_deck()` 只放拉德尔 1 个槽位（`DeckInfo` / `FieldDeckInfo` 都是 1 人）
- `FieldDeckInfo` 改为跟随当前队伍状态（`FieldDeckInfo` → `DeckInfo`），不再按"等级前 5"自己凑
- 实测：`CharInfo` 6 人、`DeckInfo` 1 人（552134001）、`FieldDeckInfo` 1 人

**B. 序章起点 = pack 21（店长/贝拉线），不是 pack 1**

依据：

- `analysis/export/common/QuestTable21.jsonl` 第一条：`Id=1`、`MapId=211`、
  `AcceptCinemaName=Quest_Main_00`、`StoryCharGroupId=2101` → 这就是"店长醒来"的序章；
- pack 1 的第一条是 `Quest_Main_01_01`（拉德尔线，MapId=1），确实是**序章之后**才切过去；
- 官方 `PackInfo` 样本里 pack 21 的 `ClearQuestCount=1`，也说明新号先走 pack 21。

修法（`seed_fresh`）：

- `LastPlayPackId = 21`
- `PackInfo = [{Id:21, ClearQuestCount:0}, {Id:1, ClearQuestCount:0}]`
- `PackInGameInfo = starter.pack_in_game_base(21)` → `QuestInfo=[{Id:1,PackId:21}]`、`Position.MapId=211`
- `TutorialInfo` 仍为空（未完成）

`starter.first_quest_map(pack_id)` 从 `QuestTable` 里读首条任务的 `MapId`，所以换包不会写死地图。

**C. 走出屋外卡 NOW LOADING**

- 新增 `SaveUserPosition` 处理器：把客户端上报的 `PackPosition`（JSON 串）存进状态，
  并打印 `map 旧 -> 新`；
- `PackInGameInfo` 改为**按请求 PackId** 返回对应包数据（切包就重新生成），并打印
  `request packId / state pack / mapId / activeQuest`；
- 实测日志（服务端用 `python -u` 启动才实时可见）：

```
[PackInGameInfo] request packId=21 -> state pack=21 mapId=211 activeQuest=[1]
[SaveUserPosition] pack=21 map 211 -> 212
[PackInGameInfo] request packId=21 -> state pack=21 mapId=212 activeQuest=[1]
```

> 之前卡 Loading 的直接原因：切图后客户端重拉 `PackInGameInfo`，我们回的还是旧 `MapId`；
> 现在位置以客户端上报为准，返回的就是它刚走到的那张图。

验证：`fresh_boot_check` 25/25；`golden(hybrid)` 162/162；覆盖率 102 端点 / 动态 46 / 模板 56。


### 10.9 真机轮次 5：`QuestClear` 空 `RewardInfoBundle` 导致 NRE（proto3 陷阱）

**现象**：完成第一条主线后客户端 `NullReferenceException` 退出，下一条任务不出现。

**根因**：proto3 里**空 message 不写字段**，客户端 `ParseFrom` 回来就是 `null`。
`QuestClearResponse.RewardInfoBundle` 被客户端**无条件解引用**：

```csharp
// ὬὯὦὦὣὣὫὧὭὩὬ.cs:1777 附近
list.AddRange(response.RewardInfoBundle.CharInfo);
```

我们原来返回 `"RewardInfoBundle": {}` → 编码 0 字节 → 客户端拿到 null → 必崩。

**修法**：

1. `starter.quest_rewards(pack, quest)`：从 `QuestTable<pack>.jsonl` 读
   `RewardType/Id/Count`（含 1~4 后缀），过滤掉 0 数量；
2. `packgame._apply_rewards()`：按类型写进状态并回给客户端
   - `Type=11` → `CostumeInfo`（按 `Id//10` 反推角色挂 `UseChar`）
   - `Type=6` → `CharInfo`（新角色 + 配套服装）
   - 其它 → `ItemInfo`（按 `(Id,Type)` 合并数量）
   - **回给客户端的是"本次新增量"**，不是合并后的累计值（否则奖励弹窗显示错误）；
3. `QuestUpdate` 返回**非空占位 bundle**（`ItemInfo:[{Id:0,Type:4,Count:0}]`），
   保证 message 非 null（虽然该回调不读它，见 `ὬὯὦὦὣὣὫὧὭὩὬ.cs:345-352`）；
4. 无奖励任务兜底同样给非空 bundle，避免又退化成 0 字节。

**实测**（pack 21 quest 1）：

```
QuestClear -> QuestInfo={Id:2}
              RewardInfoBundle={ItemInfo:[
                {Type:4, Count:1500}, {Id:210, Type:25, Count:1},
                {Type:4, Count:1740}, {Type:4, Count:1970}]}
              响应 protobuf 46 字节（非空）
状态：Type4 数量累加、道具 210 入库
```

**同类问题排查**：`routes/*.py` 里 `"X": {}` 只命中 `QuestClear`/`QuestUpdate` 两处，均已修；
`DeckSave` / `BattleGiveUp` 虽然也有 message 字段，但客户端源码里都有 `if (... != null)` 判空
（`ὩὣὦὮὡὬὦὮὦὭὢ.cs:1879`、`ὩὣὤὭὢὫὫὡὤὡὬ.cs:1042`），不需要改。

回归：`golden(hybrid)` 162/162、`smoke` 10/10、`fresh_boot` 25/25。


### 10.10 真机轮次 6：跨包模板污染（MonsterInfo）+ 队伍被补齐成 5 人

**A. `MonsterInfo` 跨包污染 → `DataNotFoundException`**

- 现象：pack21 里打开角色界面报 `FieldMonsterTable id:201 不存在（PackId: 21）`，确认后崩溃。
- 根因：`MonsterInfo` 一直走官方模板，而模板是从**别的包**抓的，带着那个包的 FieldMonster id；
  客户端用**当前包**的 `FieldMonsterTable` 查 → 查不到 → 抛异常。
- 修法：新增 `routes/packcontent.py` + `packdata.py`
  - `MonsterInfo` 按当前包（`PackInGameInfo.PackId`）读 `analysis/export/pack<pack>/FieldMonsterTable.jsonl`
    生成 `{MonsterId, BattleDeck(=BattleDeckId[0]), ActiveFlag=False}`；
  - 实测 pack21 → `[1,2,3,4]`（模板里是 4001~4005，确实不是这个包的）。
- **同类跨包接口一并处理**（宁可空列表，也不给别包的 id）：

| 接口 | 现在的行为 |
|---|---|
| `MonsterInfo` | 按包生成 |
| `WaypointInfo` | 按包 `FieldWaypointTable` 的 Id 列表（pack21 → `[1,2,3,7]`） |
| `ActiveMap` / `HuntingGroundInfoList` / `FieldObjectReward` / `FieldMonsterEvent` / `PackPreviewInfo` | 回空结构 |
| `CharInfo`/`ItemInfo`/`CostumeInfo` | 账号级，不动 |

- 全局保护：`packdata.filter_by_ids()` 丢弃不在当前包表里的 id 并打日志。

**B. 队伍被"补齐"成 5 人**

- 现象：种子 `DeckInfo` 只有拉德尔 1 人，但角色界面显示 5 人。
- 根因：`routes/deck.py` 的 `_rebuild()` 按 `SLOTS=5` 补满；只要状态里 `DeckInfo` 为空/无效，
  就会按"等级前 5"重建并落库。
- 修法：
  - `DeckInfo` 直接读状态（**不再走模板兜底**，模板本身是 5 人）；
  - 重建槽位数 = 状态里有效槽位数；状态为空也只给 **1 个**（优先主角 `Id=10`）；
  - 人数只在客户端 `DeckSave` 明确提交时才变；
  - 每次返回打印 `slots=N / invens=[...]`；
  - `FieldDeckInfo` 同样只跟随状态（已无独立补齐逻辑），也加了槽位日志。
- 实测：`[DeckInfo] slots=1 rebuilt=False invens=[552134001]`、`FieldDeckInfo slots=1`。

> 语义确认：**服务端不主动加人**。城镇/剧情阶段就是 1 人；进任务地区时客户端会自己
> 通过 `DeckSave` 上报多人队伍，服务端照收。

验证：`golden(hybrid)` 162/162、`fresh_boot` 25/25；覆盖率 109 端点 / 动态 53 / 模板 56。


### 10.11 真机轮次 7：`HuntingGroundInfo`（单数）缺路由 — 跨包怪物的真正入口

**崩溃链路**（客户端）：`MonsterDBInfo` 遍历 → 查 `FieldMonsterTable(id)` →
`DataNotFoundException("FieldMonsterTable", 201, "PackId: 21")`。
填这个字典的三个来源：`OverwhelmResponse.MonsterInfo`、
`HuntingGroundInfoResponse.HuntingGroundInfo.MonsterInfo`、`BattleEnterResponse.MonsterInfo`。

**根因**：只实现了 `HuntingGroundInfoList`（复数），**单数 `HuntingGroundInfo` 没有路由**，
走模板兜底 → 回的是 pack1 的 201~205 → pack21 查不到 → 崩。

**修法**：

1. `routes/packcontent.py` 新增 `HuntingGroundInfo`：按当前包 `HuntingGroundTable` 生成；
   prologue（pack21）没有狩猎场 → `{CurrentId:0, HighestId:0, MonsterInfo:[], PackId:21}`
   （PackId=21 保证 message 非空，不会退化成 null）。
2. `packdata.sanitize()`：递归剔除
   * 不在当前包 `FieldMonsterTable` 里的 `MonsterId`；
   * `PackId != 当前包` 的 `HuntingGroundInfo` 整块；
3. 应用点：
   * `starter.pack_in_game_base()`（PackInGameInfo 初始状态）
   * `routes/packgame.PackInGameInfo` 返回前
   * `dispatch._raw_response()`：`FIELD_SCOPED` 白名单
     （`MonsterInfo/HuntingGroundInfo/HuntingGroundInfoList/FieldMonsterEvent/PackInGameInfo/PackPreviewInfo/Overwhelm`）
     走模板兜底时统一过一遍，**这就是全局保险**
4. `tools/scan_templates.py` 纳入验收：扫描 `data/templates/*.bin`，跳过已有动态路由的接口，
   只报"仍会回模板且含非法怪物 id"的高危项；目标 <3。

**当前扫描结果**：

```
pack21 合法怪物 id: [1, 2, 3, 4]
已由动态路由覆盖（跳过）：45 个
高危（非法怪物 id）：0 个
警告（只含别包 PackId）：1 个 —— SeasonRewardInfo PackIds=[3001,3003,3008]
  （无非法怪物 id，纯赛季展示字段，无害）
✅ 高危命中 0 个（目标 <3）
```

**实测**：

```
HuntingGroundInfo -> {PackId:21}（MonsterInfo 空，CurrentId 0）
PackInGameInfo    -> 只剩 QuestInfo/Position/ReputationInfo/MapActiveInfo
                     （日志：丢弃别包 HuntingGroundInfo(PackId=1, 当前=21)）
DeckInfo          -> 1 槽（历史 5 人状态已收敛，任务进度保持 Id=2 不变）
```

验证：`golden(hybrid)` 162/162、`fresh_boot` 25/25、`scan_templates` 高危 0。


### 10.12 真机轮次 8：`ActiveMap` 是写接口，被当成只读丢弃 → 卡加载幕布

**现象**：场景切换后 `EntranceBackgroundCoverUI` 一直不消失（Esc 有反应、没崩），
服务端最后收到 `ActiveMap`（88B 上报）后再无请求。

**根因**：`ActiveMap` 被放进了"按包只读接口"名单，直接回空、**把客户端的格子激活上报丢掉了**。
而它是写接口：

```csharp
// ὪὠὡὣὥὮὭὪὡὯὠ.cs:90-97
ActiveMapRequest req = new ActiveMapRequest { Seq=..., PackId=packId, MapId=mapId };
req.ActiveInfo.AddRange(activeInfo);      // 每个格子的 "ff" 十六进制串
```

服务端丢弃后，`PackInGameInfo.MapActiveInfo` 里只有模板残留的 `MapId:4`（别的包），
当前地图 212 在服务端"从未被激活" → 客户端进场流程等不到确认 → 幕布不消失。

**修法**：

1. `ActiveMap` 改为真正的写接口（`routes/packcontent.py`）：
   - 解析 `PackId / MapId / ActiveInfo[]`
   - 在 `PackInGameInfo.MapActiveInfo` 里按 `MapId` **upsert**（同 id 覆盖、不同 id 追加）
   - `player.mark_dirty()` 落库，返回空响应（客户端只看 errorType）
2. `PackInGameInfo` 返回**状态里的真实 `MapActiveInfo`**；
   `packdata.sanitize()` 增加地图过滤：丢弃不在当前包 `QuestTable` MapId 集合里的条目
   （pack21 合法 211~216，模板里的 MapId 4 因此被剔除）。
3. 新图第一次进入时状态里没有该 MapId 就不回它，等客户端 `ActiveMap` 上报后再补（符合官方语义）。

**实测**：

```
before PackInGameInfo.MapActiveInfo = None（模板 MapId 4 已被过滤）
[ActiveMap] pack=21 map=212 cells=8 (add) total_maps=[4, 212]
after  PackInGameInfo.MapActiveInfo = [{MapId:212, ActiveInfo:[ff ×8]}]
       Position = {"MapId":212, ...}
```

**`[FieldEventRunner] No observer registered for event type: ...`**：
查了 `FieldEvent/Common/FieldEventRunner.cs:418-424`，这是 `LogWarning`（某类事件没有观察者，
按类型只记一次），**不是卡死原因**；进场流程没走完时后续事件也就不会触发。修完 `ActiveMap` 应一起消失/无害。

验证：`golden(hybrid)` 162/162、`scan_templates` 高危 0。


## 11. 存储层：SQLite + 仓储层（单机，无 ORM）

> 用户确认：单机服用 sqlite 就够。范围按"务实版"收窄：不加 ORM、不加迁移框架、
> 不做多账号抽象（`account` 表就一行）、不做连接池。

### 11.1 结构

```
store/
  schema.sql   建表语句（含 WAL）
  __init__.py  连接管理（每线程一个连接）+ schema 初始化 + schema_version
  repo.py      仓储函数：account / section / user_flag / reward_log /
               quest / pack_progress / map_active / battle_state
  migrate.py   player.json -> sqlite 一次性迁移（旧文件改名保留）
state/player.py  玩家状态门面（保持原 API，内部全部走 repo）
```

- 数据库：`state/bd2.sqlite3`（WAL）
- 表：`account` / `user_flag` / `reward_log` / `section` / `quest` /
  `pack_progress` / `map_active` / `battle_state`（battle 预留，暂未使用）
- 大型嵌套结构（`CharInfo`/`CostumeInfo`/`ItemInfo`/...）暂时以 `section` 表的
  分节 JSON 存放；任务/卡带/地图激活/一次性标记/发奖记录已经**语义化建表**。

### 11.2 迁移

- 启动时检测：库里有 account 就跳过；否则读 `state/player.json` 导入，并把旧文件改名
  `player.json.migrated-<时间戳>`（不删除）。
- 迁移同时把任务/卡带进度/地图激活拆进 `quest` / `pack_progress` / `map_active`。
- 实测：`[migrate] player.json -> sqlite 完成（account_id=1, owner=32000001）`，
  旧文件 `player.json.migrated-20261206-131339` 保留。

### 11.3 幂等发奖（修掉 150 钻石重复发）

根因（客户端源码）：`PackPreviewInfoResponse.IsPackEventReward`
→ `PackManager.AddPackPreviewJam(packId, value)` → `IsRewardedPackJam()`
→ `LoadingUI.SetReceivePackJamReward(!flag)` → 弹文案 810「首次进入奖励 150 钻」。
我们此前 `PackPreviewInfo` 没带这个字段（默认 false = 未领），所以**每次进场都弹/发**。

修法：

- `user_flag` 记 `packjam_reward_<packId>`；第一次返回 `IsPackEventReward=false`（该发），
  之后恒 `true`（不再发）。重启后读库仍然 true。
- 任务奖励走 `reward_log(account_id, kind, ref_id)` 唯一键：
  `QuestClear` 里 `player.grant_once("quest", questId)`，已发过就跳过并回占位 bundle
  （仍是**非空 message**，避免 proto3 null）。

实测（同一任务打 3 次）：

```
call1: reward ItemInfo=4     ← 真正发奖
call2: reward ItemInfo=1     ← 占位 bundle，不发奖
call3: reward ItemInfo=1
gold delta: 5210             ← 只加了一次
reward_log(quest,1) rows: 1
```

### 11.4 验收结果

| 项 | 结果 |
|---|---|
| golden(hybrid) | **162/162** |
| fresh_boot_check | **25/25** |
| 重启 ×2 数据不变 | ✅（6 角色 / 1 槽队伍 / MapId 211 不变） |
| 同一奖励 3 次只发 1 次 | ✅（gold delta 5210，reward_log=1） |
| 150 钻不再重复 | ✅（`packjam_reward_21=1` 已入库，重启后仍生效） |
| `state/bd2.sqlite3` + 旧 json 备份 | ✅ |

