# 动态生成覆盖率

> 由 `tools/report_coverage.py` 生成；`运行期来源` 取自 `state/coverage.json`，
> 只有真机/接口真实调用过的端点才有这一列。

- 端点总数（冷启动 83 + 已注册 handler）：**110**
- 动态生成：**54** / 官方模板：**56** / 空结构：**0**
- 冷启动必需但仍是模板/空结构：**56**

| 端点 | 实现 | 冷启动必需 | 运行期来源 | 缺口 |
|---|---|---|---|---|
| `StateCheckInfoJson` | ✅ 动态 | 是 | - |  |
| `MaintenanceInfo` | ✅ 动态 | 是 | - |  |
| `ServerInfo` | ✅ 动态 | 是 | - |  |
| `LoginUser` | ✅ 动态 | 是 | - |  |
| `EventScheduleInfo` | ✅ 动态 | 是 | - |  |
| `NoticeInfo` | ✅ 动态 | 是 | - |  |
| `LoginEvent` | ⚠️ 模板 | 是 | template×5 | 需要用状态生成（当前回官方模板/空结构） |
| `BalanceVersionCheck` | ✅ 动态 | 是 | - |  |
| `ScheduleInfo` | ✅ 动态 | 是 | - |  |
| `ChargeCostInfo` | ✅ 动态 | 是 | - |  |
| `EquipInfo` | ✅ 动态 | 是 | - |  |
| `AchievementInfo` | ✅ 动态 | 是 | - |  |
| `EventHubInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `MiniEventHubInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `TotalWarRewardState` | ⚠️ 模板 | 是 | template×7 | 需要用状态生成（当前回官方模板/空结构） |
| `DispatchInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `QuestMaxClearInfo` | ✅ 动态 | 是 | dynamic×5 |  |
| `CharPartnerInfo` | ✅ 动态 | 是 | dynamic×5 |  |
| `CommunityRewardInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `EquipPresetInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `MyRoomItemInfo` | ⚠️ 模板 | 是 | template×7 | 需要用状态生成（当前回官方模板/空结构） |
| `EvilCastleTowerInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `PrestigeSkinInfo` | ⚠️ 模板 | 是 | template×7 | 需要用状态生成（当前回官方模板/空结构） |
| `RecipeInfo` | ⚠️ 模板 | 是 | template×7 | 需要用状态生成（当前回官方模板/空结构） |
| `PersonalInfo` | ✅ 动态 | 是 | dynamic×5 |  |
| `RootSortIdInfo` | ⚠️ 模板 | 是 | template×7 | 需要用状态生成（当前回官方模板/空结构） |
| `TutorialInfo` | ✅ 动态 | 是 | dynamic×5 |  |
| `LifeUserInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `MonsterHuntScheduleInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `MyLikeInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `CashBonusInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `DailyStoryInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `CashMailInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `FireWorksInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `SquareRewardInfo` | ⚠️ 模板 | 是 | template×7 | 需要用状态生成（当前回官方模板/空结构） |
| `SpineInteractionAchievementInfo` | ⚠️ 模板 | 是 | template×7 | 需要用状态生成（当前回官方模板/空结构） |
| `MasterTitleInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `FriendshipSpecialEpisodeInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `ColosseumUserInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `EvilCastleDailyRewardState` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `MiniGameDefenseInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `GuildInitInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `DeckCostumeSettingInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `CafeteriaInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `AvatarShopWishListInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `IdCardPresetInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `MiniGameHubInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `PackInfo` | ✅ 动态 | 是 | dynamic×5 |  |
| `MailInfo` | ✅ 动态 | 是 | dynamic×5 |  |
| `FishingTrapInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `FriendshipInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `EventExchangeInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `CharAwakeInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `PresetInfo` | ✅ 动态 | 是 | dynamic×5 |  |
| `RoomChatReportAndBlockInfo` | ⚠️ 模板 | 是 | template×7 | 需要用状态生成（当前回官方模板/空结构） |
| `CostumeInfo` | ✅ 动态 | 是 | dynamic×5 |  |
| `ItemInfo` | ✅ 动态 | 是 | dynamic×5 |  |
| `GuildRaidSeasonReward` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `FishingCollectionInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `CharInfo` | ✅ 动态 | 是 | dynamic×5 |  |
| `PassInfo` | ✅ 动态 | 是 | dynamic×5 |  |
| `SeasonRewardInfo` | ⚠️ 模板 | 是 | template×7 | 需要用状态生成（当前回官方模板/空结构） |
| `AvatarInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `CashShopInfo` | ✅ 动态 | 是 | dynamic×5 |  |
| `DatingInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `FriendInfoList` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `CharScoutInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `FishingInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `MonsterHuntUserInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `PvpBattleUserInfo` | ⚠️ 模板 | 是 | template×7 | 需要用状态生成（当前回官方模板/空结构） |
| `HuntDispatchInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `EventMissionInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `MissionInfo` | ✅ 动态 | 是 | - |  |
| `EventRewardHistory` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `PackEventStoryInfo` | ⚠️ 模板 | 是 | template×7 | 需要用状态生成（当前回官方模板/空结构） |
| `PackEventBattleInfo` | ⚠️ 模板 | 是 | template×7 | 需要用状态生成（当前回官方模板/空结构） |
| `FishingItemInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `MonsterHuntDeckInfo` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `PictorialBookInfo` | ⚠️ 模板 | 是 | template×7 | 需要用状态生成（当前回官方模板/空结构） |
| `Attendance` | ✅ 动态 | 是 | - |  |
| `AllCharRefresh` | ⚠️ 模板 | 是 | template×8 | 需要用状态生成（当前回官方模板/空结构） |
| `AttendanceInfo` | ✅ 动态 | 是 | - |  |
| `ActiveMap` | ✅ 动态 | - | template×2 |  |
| `Batch` | ✅ 动态 | - | - |  |
| `BatchRequest` | ✅ 动态 | - | - |  |
| `BattleEnd` | ✅ 动态 | - | - |  |
| `BattleEnter` | ✅ 动态 | - | - |  |
| `BattleStart` | ✅ 动态 | - | - |  |
| `DeckInfo` | ✅ 动态 | - | dynamic×5 |  |
| `DeckSave` | ✅ 动态 | - | - |  |
| `FieldDeckInfo` | ✅ 动态 | - | - |  |
| `FieldDeckSave` | ✅ 动态 | - | - |  |
| `FieldMonsterEvent` | ✅ 动态 | - | - |  |
| `FieldObjectReward` | ✅ 动态 | - | - |  |
| `GachaBuy` | ✅ 动态 | - | - |  |
| `GachaInfo` | ✅ 动态 | - | - |  |
| `GuildRaidPresetInfo` | ✅ 动态 | - | - |  |
| `HuntingGroundInfo` | ✅ 动态 | - | template×1 |  |
| `HuntingGroundInfoList` | ✅ 动态 | - | template×1 |  |
| `JoinUser` | ✅ 动态 | - | - |  |
| `MonsterInfo` | ✅ 动态 | - | - |  |
| `PackInGameInfo` | ✅ 动态 | - | dynamic×4 |  |
| `PackPreviewInfo` | ✅ 动态 | - | template×1 |  |
| `QuestClear` | ✅ 动态 | - | - |  |
| `QuestUpdate` | ✅ 动态 | - | - |  |
| `SaveUserPosition` | ✅ 动态 | - | - |  |
| `ServerNowTime` | ✅ 动态 | - | - |  |
| `UpdateAgeGate` | ✅ 动态 | - | - |  |
| `UserContentsInfo` | ✅ 动态 | - | - |  |
| `WaypointInfo` | ✅ 动态 | - | template×1 |  |

## 缺口清单（冷启动必需、但还没动态生成）

- **`LoginEvent`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`EventHubInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`MiniEventHubInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`TotalWarRewardState`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`DispatchInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`CommunityRewardInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`EquipPresetInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`MyRoomItemInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`EvilCastleTowerInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`PrestigeSkinInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`RecipeInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`RootSortIdInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`LifeUserInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`MonsterHuntScheduleInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`MyLikeInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`CashBonusInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`DailyStoryInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`CashMailInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`FireWorksInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`SquareRewardInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`SpineInteractionAchievementInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`MasterTitleInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`FriendshipSpecialEpisodeInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`ColosseumUserInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`EvilCastleDailyRewardState`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`MiniGameDefenseInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`GuildInitInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`DeckCostumeSettingInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`CafeteriaInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`AvatarShopWishListInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`IdCardPresetInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`MiniGameHubInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`FishingTrapInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`FriendshipInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`EventExchangeInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`CharAwakeInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`RoomChatReportAndBlockInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`GuildRaidSeasonReward`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`FishingCollectionInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`SeasonRewardInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`AvatarInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`DatingInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`FriendInfoList`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`CharScoutInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`FishingInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`MonsterHuntUserInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`PvpBattleUserInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`HuntDispatchInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`EventMissionInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`EventRewardHistory`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`PackEventStoryInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`PackEventBattleInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`FishingItemInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`MonsterHuntDeckInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`PictorialBookInfo`**（模板）：需要用状态生成（当前回官方模板/空结构）
- **`AllCharRefresh`**（模板）：需要用状态生成（当前回官方模板/空结构）

## 真机验证发现（缺口来源）

- **ActiveMap**：真机验证发现：ActiveMap 被当成只读回空，客户端格子激活上报被丢弃 → 卡加载幕布
  - ActiveMap 是写接口；已改为按 MapId upsert 进 PackInGameInfo.MapActiveInfo，并在 PackInGameInfo 返回真实状态。
- **HuntingGroundInfo**：真机验证发现：单数 HuntingGroundInfo 无路由 → 模板回 pack1 怪物 201~205 → DataNotFoundException
  - 已按当前包生成（pack21 无狩猎场 → 空怪 + PackId=21），并在模板兜底加 packdata.sanitize 全局过滤。
- **MonsterInfo**：真机验证发现：pack21 里出现别包的 FieldMonster id → DataNotFoundException → 崩溃
  - 模板 MonsterInfo 来自别的包；已改为按当前包 FieldMonsterTable 生成，并加了跨包 id 过滤。
- **DeckInfo**：新号队伍被补齐成 5 人（应只有拉德尔 1 人）
  - _rebuild 曾按 SLOTS=5 补满；已改为跟随状态槽位数，状态为空也只给 1 个。
- **QuestUpdate**：真机验证发现：移动触发任务上报后 RefreshQuestCondition NRE（PackManager.cs:1628-1682）
  - 根因：PackInGameInfo.QuestInfo 只回了官方样本里 1 条任务，客户端 GetCurrentPackQuest 查不到 → null。已从客户端 QuestTable1 生成 99 条任务写进种子，QuestUpdate 改为动态更新 Value/ObjectId。

## 怎么更新

1. 实现/修改某个端点的 handler（`routes/*.py` 注册到 `ROUTES`）；
2. 跑一次真机或 `fresh_boot_check.py` 让 `coverage.json` 记录实际来源；
3. `python tools/report_coverage.py` 重新生成本文件。
