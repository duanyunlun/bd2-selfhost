# 棕色尘埃2 (BD2SelfHost) 全模块实机 UI 与服务端联调验证报告

- **验证日期**：2026-12-08
- **客户端版本**：`v2.40.16 (FHD-817:945)`（`private` 隔离模式，`BD2UiBridge` HTTP `127.0.0.1:18923`）
- **服务端模式**：本地 HTTPS (`443`) + Admin (`8899`)
- **测试前备份**：`D:\BD2SelfHost\backups\state\20261208-175441-live-ui-verify-init`
- **实机验证总览**：共跑通 **9** 个实机日志会话（`452` 次响应，覆盖 **100** 个独立服务端端点，截取 **63** 张实机界面截图），累计发现并修复 **11 项** 启动/UI/玩法阻塞问题；测试完成后已清理临时解锁测试槽位并恢复原始空白新档 `* #1 (id=7, owner=32000004)`，**5 项**服务端隔离自动化回归脚本全部 **EXIT 0 通过**。

---

## 一、对用户两个核心问题的明确答复

### 1. 「自建端也要下载吗？」
**不走外网下载，只从本地静态 CDN 镜像拉取一次并隔离缓存。**
- 在 `D:\BD2SelfHost\server\config\server.json` 中，`public.cdn_url` 指向 `https://localhost/ServerData`，`cdn.root_dir` 指向本地 `D:\BD2CDN`。
- `D:\BD2SelfHost\server\app.py`（`_map_cdn_rel` / `_serve_static`）将客户端请求的 `https://localhost/ServerData/StandaloneWindows64/HD/<ver>/<file>` 直接映射为本地文件读取（`D:\BD2CDN\StandaloneWindows64\HD\<ver>\<file>`），全过程不连接任何外网服务器，也不触碰官服客户端或官服目录。
- `BD2CacheRedirect` 将热更缓存重定向到自建端专属目录 `D:\BD2SelfHost\client\state\private\BundleCache`（当前已缓存 **11,178** 个 bundle 目录），只有**首次启动**或 **CDN 版本号变化**时会从本地 `D:\BD2CDN` 拷贝校验一次，后续重启直接跳过下载秒进。

### 2. 「锁屏（`Win+L`）后自动化验证会不会被打断？」
**不会被打断，只要系统本身不进入休眠/睡眠（Sleep/Hibernate）。**
- 本次验证全程不依赖桌面模拟键鼠（不发系统级鼠标/键盘事件），全部通过客户端内挂的 `BD2UiBridge` HTTP 接口触发 Unity `ExecuteEvents` 与 `EventSystem` 点击/输入。
- 已在 `D:\BD2SelfHost\client\plugins\BD2UiBridge.cs` 的 `Awake()` 中加入 `Application.runInBackground = true;` 并重编 `BD2UiBridge.dll`，确保窗口失焦或 `Win+L` 锁屏后 Unity 主循环与协程继续运行。
- （注：BD2 `ScreenCapture.CaptureScreenshot` 依赖桌面图形渲染帧，平时逻辑点击、协议验证均不受锁屏影响；若锁屏后截图出现黑屏，仅是 DWM 停止合成截图帧，游戏逻辑与 HTTP 调试桥仍正常运行。）

---

## 二、实机验证发现与修复清单（11 项）

| # | 发现的问题 / 现象 | 根因定位 | 修复文件与改动 | 实机/回归验证结果 |
|---|---|---|---|---|
| 1 | 启动卡死在登录前（`catalog_alpha.json` 下载界面） | `BD2Trace.cs` 对 ~65MB `catalog_alpha.json` 全量读取 `dh.text` 并执行正则脱敏，阻塞主线程 | `client/plugins/BD2Trace.cs`：跳过 `/ServerData/`、`/GameData/` 及二进制 CDN 资源体读取，并对日志字符串截断 | 热更目录 0.3s 完成读取 |
| 2 | `catalog_alpha_file_hash.json` 解析失败（首字节 `\u001f`） | CDN 镜像目录中的部分 `.json` 为 gzip 压缩存储但响应未解压 | `server/app.py`（`_serve_static`）：静态 `.json` 检测到 gzip 魔数 `\x1f\x8b` 时自动 `gzip.decompress` 后返回明文 JSON | `4,395,126 B` 正常解析 |
| 3 | `Win+L` 锁屏/后台失焦可能暂停 Unity 协程 | Unity 默认失焦可能挂起帧循环 | `client/plugins/BD2UiBridge.cs`（+ 重编 `BD2UiBridge.dll`）：在 `Awake()` 设置 `Application.runInBackground = true` | 后台全自动验证全程稳定 |
| 4 | 进入 `Map0001_001` 时 `TodayQuestInfo` 导致 `TimeSpan.FromSeconds` 溢出 | `TodayEndTime` 下发了毫秒级绝对时间戳而非“距下次日更剩余秒数” | `server/domain/world_quest.py`（`today_quest_info`）：改为 `max(0, (next_daily(now_ms) - now_ms) // 1000)` | `TodayQuestInfo OK 159B`，顺利进入 `Map0001_001` |
| 5 | 打开图鉴 `PictorialBookUI` 空白/报错 | `Id` 与 `GroupId` 填反，分类枚举 `costume=2/item=4` 与客户端 `costume=7/item=5` 不匹配且未按 `filter_id` 过滤 | `server/domain/singleplayer_qol.py`（`pictorial_book_info`）：交换 `Id/GroupId`、修正分类值 `7/5` 并支持过滤 | `角色 2.65% (3/113)` / `服装 1.55%` / `收集品 1.58%` 正常渲染 |
| 6 | 无限十连预览仅返回 1 张卡 | `gacha_buy_preview` 误用不存在的 `hasattr(gamedata, "gacha_reward_pool")` 回退为 1 张 | `server/domain/singleplayer_qol.py`（`gacha_buy_preview`）：使用 `gacha_costume_pools()` + `gacha_equip_pools()` + `build_new_equip_base` 构建完整 10 连预览 | `GachaResultFixedIcon1..10` 全 10 张卡片正常渲染并确认购买 |
| 7 | 塔洛斯战术宾果 `TarosTacticsBingoUI` 报 `BattleDeckTable id:631001 not found` + NRE | `tactics_bingo_info` 默认 `GroupId=1`，而当前活动表配置的 `EventId=1825` 对应 `GroupId=7` | `server/domain/side_minigames.py`（`tactics_bingo_info`）：优先从 `live_ops.list_event_schedules()` 解析当前激活活动的 `GroupId` | `TarosTacticsBingoUI` 4x4 棋盘与关卡弹窗零异常加载，可正常进战 |
| 8 | 快速狩猎/大世界地图 `WorldMapUI` 显示韩文占位且返回键卡死 | `hunt_dispatch_info` 返回了全量 `Count=0` 占位派遣条目导致客户端识别为未初始化活跃派遣 | `server/domain/singleplayer_qol.py`（`hunt_dispatch_info`）+ `server/tools/verify_cat1_qol.py`：仅下发 `Count > 0` 的活跃派遣（与官服空表一致） | 显示 `"野猪洞穴"` 且 `Button - Back` 正常返回 |
| 9 | 后台 `/admin/unlock_all` 仅解锁 `pack_state` 已有的 2 张卡带 | `unlock_all_packs` 仅遍历已有行，未把 `PackTable` 的其余玩法卡带写入 `pack_state` | `server/domain/world_quest.py`（`unlock_all_packs`）：遍历 `PackTable` 所有可游玩非隐藏卡带 (`0 < pid < 10000`) 并保留 `REQUIRED_PACKS=(1,21)` 不影响 `fresh` 模式 | `/admin/unlock_all` 解锁 **53** 张卡带，全战斗/生活卡带脱封可见 |
| 10 | 钓鱼卡带 (`Map3010_Lobby`) 崩溃闪退 + 卡死在 `94%` | 双重问题：(a) `side_fishing_ib.py` 默认 `UseRodInvenIndex=1`，而 `FishingItemInfo` 初始鱼竿 `InvenIndex=2514379`，`PlayerController.SetPlayerCharAvatar` NRE 触发 `CrashReporter` 退端；(b) 钓鱼/生活卡带需 3D 形象 `AvatarUseInfo.UseCharId > 0`，否则 `CharacterAvatar3D` 卡死加载 94% | `server/domain/side_fishing_ib.py`（`_default_rod_inven` 默认/迁移为 `2514379`）+ `server/routes/item.py`（兜底初始鱼竿）+ `server/routes/crud_declarative.py`（拥有 3009/3010/3011 卡带且未设形象时自动填充 `UseCharId=1, UseHairId=10001, UseCostumeId=40001`，保持纯 `fresh` 账号默认 0 不变） | `Map3010_Lobby` 完整加载，`AvatarFishingHarborUI` 与图鉴功能正常，零崩溃 |
| 11 | 奇幻广场首次虚拟角色保存 `AvatarShopBuy` 报错 `146901` (`ERR(1)`) | 首次选择 `IsInitialSelect=1` 初始形象时服务端直接扣除 `1000 MyRoomDecoCoin`，而新号默认 `MyRoomDecoCoin=0` | `server/domain/social_life.py`（`avatar_shop_buy`）：当 `IsInitialSelect == 1` 且 `economy_repo.grant_once(account_id, "avatar_initial_select", 1)` 成功时免除首次选角费用 | `verify_singleplayer_batches.py` 通过（注：此改动在客户端收尾前合入，已通过单机批回归覆盖） |

---

## 三、全模块实机验证矩阵

> 全部截图位于 `D:\BD2SelfHost\reports\live-ui-verify-20261208\screenshots\`（共 63 张）。

### A. 新档阶段（Slot `#1, id=7, fresh`）
| 模块 | UI / 场景 | 关键命中端点 | 结果 | 截图 |
|---|---|---|---|---|
| 启动/登录与主城 | `IntroUI1` -> `Map0001_001` | `LoginUser`, `TodayQuestInfo`, `BatchRequest` | PASS | `01_title_login.png`, `02_home_field.png` |
| 主菜单与公告 | `MenuUI`, `NewsPopupUI` | `NoticeInfo`, `MiniEventHubInfo`, `CharVoteInfo` | PASS | `03_main_menu.png`, `03b_main_menu_clean.png` |
| 邮件系统 | `MailUI` (3 个页签) | `MailInfo`, `CashMailInfo`, `MailHistoryInfo` | PASS | `04_mail.png` |
| 个人名片 | `UserInfoUI` | `UserContentsInfo`, `IdCardRecovery` | PASS | `05_userinfo.png` |
| 每日结算 | `DailySettlementUI` | `FishingTrapInfo`, `LifeHelperRewardInfo`, `DailyChallengeInfo`, `TutorialClear` | PASS | `06_daily_settlement.png` |
| 抽卡主线门槛 | 剧情锁提示框 | — | PASS (符合新档解锁进度) | `07_gacha.png` |
| 角色/预设/装备 | `CharManageUI`, `CharPresetPopupUI`, `CharUI` | `PresetDelete` | PASS | `08_char_roster.png` ~ `08g_char_equip_tab.png` |
| 背包与图鉴 | `InventoryManageUI`, `PictorialBookUI` | `PictorialBookInfo` | PASS (修复后) | `09_inventory.png`, `10_pictorial_book.png`, `10b_pictorial_char.png` |
| 任务与成就 | `MissionUI`, `AchievementUI` | `MissionInfo`, `AchievementInfo` | PASS | `11_mission.png`, `12_achievement.png` |
| 大厅/系统设置/故事 | `LobbySettingUI`, `EtcUI`, `StoryUI` | — | PASS | `13_lobby_setting.png`, `14_etc_settings.png`, `15_story.png` |

### B. 解锁全玩法阶段（临时克隆 Slot `#2, id=8`, 验证后已删除）
| 模块 | UI / 场景 | 关键命中端点 | 结果 | 截图 |
|---|---|---|---|---|
| 邮件发奖与领取 | `MailUI` -> `RewardReceivePopupUI` (+1000 金币) | `MailOpen` | PASS | `16_mail_claim.png` |
| 抽卡/历史/无限连/UP池 | `GachaMainUI`, `GachaHistoryUI`, `GachaResultUI` | `GachaInfo`, `GachaLog`, `GachaBuyPreview`, `GachaBuy` | PASS (修复后) | `17_gacha_main.png` ~ `17e_gacha_pickup_result.png` |
| 商店与直购商城 | `CashShopUI`, `PackageUI` | `CashShopInfo`, `CashShopPurchaseCountInfo` | PASS | `18_shop.png`, `18b_shop_tabs.png`, `19_cash_shop.png` |
| 活动与通行证 | `EventUI` (8 个页签), `PassNewbieUI1` | `EventScheduleInfo`, `EventMissionInfo`, `PassInfo` | PASS | `20_event.png`, `21_pass.png` |
| 塔洛斯战术宾果 | `TarosTacticsBingoUI` (4x4 棋盘与关卡弹窗) | `TacticsBingoInfo` | PASS (修复后) | `22_taros_bingo.png` |
| 快速狩猎与天路世界地图 | `WorldMapUI` / `QuickHunt` | `HuntingGroundInfo`, `HuntingGroundInfoList` | PASS (修复后) | `23_quick_hunt.png`, `23b_skyway_worldmap.png` |
| 我的小屋 | `MyRoomUI` | `MyRoomUserInfo`, `MyRoomShopInfo` | PASS | `24_myroom.png` |
| 格鲁TALK与亲密度 | `DatingMessengerPopupUI`, `FriendshipUI` | `DatingInfo`, `FriendshipInfo` | PASS | `25_dating.png`, `26_friendship.png` |
| 街机迷你游戏中心 | `MiniGameHubUI` | `MiniGameUserRecordInfo` | PASS | `27_minigame.png` |
| 格鲁菲餐厅 | `Map3007_001` (`CafeteriaFieldDefaultUI`, `CafeteriaRewardPopupUI`, `CafeteriaCustomerNoteUI`) | `CafeteriaInfo`, `CafeteriaCumulativeReward` (+115 星), `CafeteriaRegularCostumeNoteInfo` | PASS | `35_cafeteria_packinfo.png`, `35_cafeteria.png` |
| 游戏卡带合集 | `PackListUI` (全部剧情/战斗/生活卡带解锁) | `PackPreviewInfo`, `PackJamEvent` | PASS (修复后) | `30_pack_list.png` ~ `30d_life_packs.png` |
| 恶魔城 & 大地图 & 派遣领奖 | `Map3003_001` (`MapUI`, 任务自动寻路, 交互领奖) | `EvilCastleInfo`, `EvilCastleTowerInfo`, `EvilCastleRogueLikeInfo`, `DispatchReward`, `TotalWarReward`, `EvilCastleDailyReward` | PASS | `31_evil_castle.png`, `38_field_map.png` |
| 末日之书 (Total War) | `Map3005_001` (`TotalWar` HUD) | `TotalWarInfo` | PASS | `32_total_war.png` |
| 冒险航线 (SkyWay) | `Map3004_007` (`Airway` HUD) | `PackPreviewInfo` | PASS | `34_skyway.png` |
| 魂之盘 (Soul Disk / RogueLike) | `Map3012_001` (`InventoryBattleLobbyUI`) | `IbMainInfo` | PASS | `31b_roguelike.png` |
| 钓鱼玩法 | `Map3010_Lobby` (`AvatarFishingHarborUI`, `AvatarFishingPictorialBookInfoUI`) | `FishingInfo`, `FishingTrapInfo`, `FishingItemInfo`, `AvatarInfo` | PASS (修复后) | `36_fishing_life.png` |
| 领地玩法 | `Map3011_001` (`AvatarLifeGameFieldDefaultUI`) | `LifeInfo`, `LifeHelperRewardInfo` | PASS | `36b_territory.png` |
| 奇幻广场 & 3D 形象编辑 | `Map3009_001` (`AvatarSelectUI`, `GameFieldDefaultUI`) | `AvatarSave`, `SquareRewardInfo`, `StatueHitInfo`, `ActiveMap` (`AvatarShopBuy` 首次免扣费已随第 11 项修复) | PASS (含修复) | `36c_square.png` |
| 实战进入与战斗 HUD | `Map0019_005` (`BattleUI_TarosTactics` `TURN.1` 自动战斗) | `BattleEnter`, `TacticsBingoDeckSave`, `BattleStart` | PASS | `38b_battle.png` |

### C. 多人联机范围内（`MULTIPLAYER_OUT_OF_SCOPE` 基线不崩溃检查）
- **好友 (`FriendUI`)**：`FriendInfoList` 正常返回空列表（`28_friend.png`），无异常。
- **公会 (`GuildUI`)**：`GuildInfo` / `GuildJoinSendInfo` 正常返回空状态（`29_guild.png`），无异常。
- **黄金竞技场 (`Map3008_001` / `PVPColosseumLobbyUI`)**：`ColosseumBattleHistory` 正常进入大厅（`37_pvp_colosseum.png`），无崩溃。
- **注（魔兽追踪 MonsterHunt）**：当前热更排期 `EventSchedule` 中暂无激活的魔兽追踪入口弹窗，但其后端核心链路与持久化已由 `verify_singleplayer_batches.py`（`MonsterHunt` 等级推进与赛季领奖）以及 `verify_contracts.py`（`MonsterHuntDeckSave/Info`）回归验证通过。

---

## 四、已知非致命基线日志说明

1. `Invalid IP format. Expected format is host:port.` + `Fail Connect Chat Server (Chat Server) 1`：由于 `server.json` 中 `server.chat_address` 为空（单机/私服未启用聊天服），客户端按周期尝试连接聊天服时产生日志，属于预期行为。
2. `[Neo] [Device] GetDeviceCountryIso failed. System.ArgumentException: Region ID 127 (0x007F)`：Windows 下 Neo SDK 地区码非致命警告，不影响任何功能。
3. `TutorialManager: 튜토리얼 타겟 찾을 수 없음` / `튜토리얼 포커스 버튼이 클릭 불가능한 위치에 있음`：自动化快速跳转多个新界面时新手引导指针未能命中目标控件的常见客户端告警。
4. `유효하지 않은 위치에서 유저위치 저장시도가 있습니다.`：部分切图过程中触发的客户端位置上报时机保护提示。

---

## 五、服务端隔离自动化回归测试结果

以下 5 套测试全部使用临时 `BD2_STATE_DB` / `BD2_LIVE_OPS_PATH`（不触碰线上 `bd2.sqlite3`），在全部修复完成且清理恢复槽位 `* #1 (id=7)` 后执行并录得全部退出码 `0`：

| 脚本 | 验证覆盖范围 | 结果 | 退出码 |
|---|---|---|---|
| `server/tools/verify_cat1_qol.py` | Category 1 全部 **82** 个 QoL 端点联动与重启持久化 | `PASS: Category 1 全量 82 端点联动与持久化验证通过` | `0` |
| `server/tools/verify_singleplayer_batches.py` | Batch 1/2/3 单机玩法（每日/体力/签到/活动兑换/恶魔城/救赎之塔/魔兽追踪/末日之书/餐厅/约会/好感度/伙伴/小屋/形象与名片商店） | `PASS: Batch 1/2/3 单机玩法全链路验证通过` | `0` |
| `server/tools/verify_cat2_sidegames.py` | Category 2 全部 **136** 个独立副玩法（钓鱼/特殊地下城/生活采集）端点联动与持久化 | `PASS: Category 2 全部 136 独立副玩法端点联动与持久化验证通过` | `0` |
| `server/tools/verify_phase3.py` | Phase 3 全链路持久化与 Live-Ops 运营后台隔离验证 | `PASS: Phase 3 全部契约与持久化断言通过` | `0` |
| `server/tools/verify_contracts.py` | 契约驱动兜底与声明式 CRUD 引擎（含 `AvatarInfo`/`AvatarSave`） | `契约驱动兜底与声明式 CRUD 验证全部通过。` | `0` |

详细日志输出参见：
- [regression_tests.txt](file:///D:/BD2SelfHost/reports/live-ui-verify-20261208/regression_tests.txt)
- [summary_fresh_slot.txt](file:///D:/BD2SelfHost/reports/live-ui-verify-20261208/summary_fresh_slot.txt)
- [summary_cli.txt](file:///D:/BD2SelfHost/reports/live-ui-verify-20261208/summary_cli.txt)
- [results.json](file:///D:/BD2SelfHost/reports/live-ui-verify-20261208/results.json)
