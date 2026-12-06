# 官方新号建号流程抓包解码

> 来源：`traffic.log`（BepInEx BD2TrafficDump）
> 条目数 1338，api.bd2 请求/响应 72 条

## 0. JoinUser（新号建号响应）

- OwnerIndex=32128150 UserId=Guest_32128150 UserKey=d87b4d8e3c941f2809b7d3b37ebd7e8b
- 初始槽位：InvenSlot=100 EquipSlot=500 PresetSlot=5 LevelReward=1 NewbiePassStep=1

- RewardInfoBundle.CharInfo：**5** 条
  - `{"InvenIndex": 553252076, "Id": 6470, "Hp": 264, "Level": 1, "UseCostume": 627269960, "TalentLevel": 1, "SolidarityReward": 1, "ExpiryTime": 18446744073677151616, "PictorialbookInfo": [{"Id": 1, "GroupId": 31}], "ConnectPotentialCostume": 64701}`
  - `{"InvenIndex": 553252077, "Id": 6480, "Hp": 181, "Level": 1, "UseCostume": 627269963, "TalentLevel": 1, "SolidarityReward": 1, "ExpiryTime": 18446744073677151616, "PictorialbookInfo": [{"Id": 1, "GroupId": 32}], "ConnectPotentialCostume": 64801}`
  - `{"InvenIndex": 553252078, "Id": 6490, "Hp": 164, "Level": 1, "UseCostume": 627269964, "TalentLevel": 1, "SolidarityReward": 1, "ExpiryTime": 18446744073677151616, "PictorialbookInfo": [{"Id": 2, "GroupId": 1}, {"Id": 1, "GroupId": 33}], "ConnectPotentialCostume": 64901}`
  - `{"InvenIndex": 553252079, "Id": 6500, "Hp": 160, "Level": 1, "UseCostume": 627269965, "TalentLevel": 1, "SolidarityReward": 1, "ExpiryTime": 18446744073677151616, "PictorialbookInfo": [{"Id": 1, "GroupId": 34}], "ConnectPotentialCostume": 65001}`
  - `{"InvenIndex": 553252080, "Id": 6010, "Hp": 7, "Level": 1, "UseCostume": 627269966, "TalentLevel": 1, "SolidarityReward": 1, "ExpiryTime": 18446744073677151616, "PictorialbookInfo": [{"Id": 2, "GroupId": 9}, {"Id": 1, "GroupId": 35}], "ConnectPotentialCostume": 60101}`
- RewardInfoBundle.CostumeInfo：**5** 条
  - `{"InvenIndex": 627269960, "Id": 64701, "UseChar": 553252076, "PictorialbookInfo": [{"Id": 7, "GroupId": 61}], "TimeValue": 1796538304247}`
  - `{"InvenIndex": 627269963, "Id": 64801, "UseChar": 553252077, "PictorialbookInfo": [{"Id": 7, "GroupId": 62}], "TimeValue": 1796538304257}`
  - `{"InvenIndex": 627269964, "Id": 64901, "UseChar": 553252078, "PictorialbookInfo": [{"Id": 7, "GroupId": 63}], "TimeValue": 1796538304263}`
  - `{"InvenIndex": 627269965, "Id": 65001, "UseChar": 553252079, "PictorialbookInfo": [{"Id": 7, "GroupId": 64}], "TimeValue": 1796538304271}`
  - `{"InvenIndex": 627269966, "Id": 60101, "UseChar": 553252080, "PictorialbookInfo": [{"Id": 7, "GroupId": 28}], "TimeValue": 1796538304284}`
- RewardInfoBundle.ItemInfo：**6** 条
  - `{"Id": 101, "Type": 7, "Count": 1, "PictorialbookInfo": {"Id": 4, "GroupId": 1}}`
  - `{"InvenIndex": 74616782, "Id": 27, "Type": 13, "Count": 1, "TimeValue": 1796538304000, "PictorialbookInfo": {"Id": 5, "GroupId": 30021}}`
  - `{"InvenIndex": 918793951, "Id": 1, "Type": 14, "Count": 1, "TimeValue": 1796538304000}`
  - `{"Id": 1, "Type": 25, "Count": 1, "TimeValue": 1796538304290}`
  - `{"Id": 181, "Type": 25, "Count": 1, "TimeValue": 1796538304290}`
  - `{"Type": 4, "Count": 10000}`
- RewardInfoBundle.ViewItemInfo：**15** 条
  - `{"Id": 64701, "Type": 11, "Count": 1}`
  - `{"Id": 6470, "Type": 6, "Count": 1}`
  - `{"Id": 64801, "Type": 11, "Count": 1}`
  - `{"Id": 6480, "Type": 6, "Count": 1}`
  - `{"Id": 64901, "Type": 11, "Count": 1}`
  - `{"Id": 6490, "Type": 6, "Count": 1}`
  - `{"Id": 65001, "Type": 11, "Count": 1}`
  - `{"Id": 6500, "Type": 6, "Count": 1}`

## 1. 关键端点

### LoginUser
- `#102 HTTPTEXT` url=https://api.bd2.pmang.cloud/LoginUser len=115
  - envelope: `{"packetCode": 3, "errorType": "1", "length": 0, "serverNowTime": 1796538303944}`
  - （未能解码）
- `#103 SEND` url=https://api.bd2.pmang.cloud/LoginUser len=136
  - （未能解码）

### DeckSave
- `#670 HTTPTEXT` url=https://api.bd2.pmang.cloud/DeckSave len=176
  - envelope: `{"packetCode": 10, "errorType": 0, "length": 0, "serverNowTime": 1796538352027}`
  - decoded: `{}`

### FieldDeckInfo
- `#830 HTTPTEXT` url=https://api.bd2.pmang.cloud/FieldDeckInfo len=307
  - envelope: `{"packetCode": 273, "errorType": 0, "length": 108, "serverNowTime": 1796538353584}`
  - decoded: `{"FieldDeckInfo": [{"Sequence": 1, "CharInvenIndex": 553252080, "CostumeInvenIndex": 627269966}, {"Sequence": 2, "CharInvenIndex": 553252079, "CostumeInvenIndex": 627269965}, {"Sequence": 3, "CharInvenIndex": 553252078, "CostumeInvenIndex": 627269964}, {"Sequence": 4, "CharInvenIndex": 553252077, "CostumeInvenIndex": 627269963}, {"Sequence": 5, "CharInvenIndex": 553252076, "CostumeInvenIndex": 627269960}]}`

### TutorialClear
- `#1072 HTTPTEXT` url=https://api.bd2.pmang.cloud/TutorialClear len=177
  - envelope: `{"packetCode": 102, "errorType": 0, "length": 0, "serverNowTime": 1796538503382}`
  - decoded: `{}`
- `#1258 HTTPTEXT` url=https://api.bd2.pmang.cloud/TutorialClear len=177
  - envelope: `{"packetCode": 102, "errorType": 0, "length": 0, "serverNowTime": 1796538581570}`
  - decoded: `{}`

### QuestClear
- `#1123 HTTPTEXT` url=https://api.bd2.pmang.cloud/QuestClear len=442
  - envelope: `{"packetCode": 18, "errorType": 0, "length": 200, "serverNowTime": 1796538515688}`
  - decoded: `{"RewardInfoBundle": {"ItemInfo": [{"Id": 210, "Type": 25, "Count": 1, "TimeValue": 1796538515668}, {"Type": 4, "Count": 1500}], "ViewItemInfo": [{"Id": 210, "Type": 25, "Count": 1}]}, "QuestInfo": {"Id": 2}, "ClearQuestId": 1, "DeckInfo": [{"CharInvenIndex": 553252080, "Position": 18446744073709551615, "Sequence": 1}, {"CharInvenIndex": 553252079, "Position": 18446744073709551615, "Sequence": 2}, {"CharInvenIndex": 553252078, "Position": 18446744073709551615, "Sequence": 3}, {"CharInvenIndex": 553252077, "Position": 18446744073709551615, "Sequence": 4}, {"CharInvenIndex": 553252076, "Position": 18446744073709551615, "Sequence": 5}], "EndingRewardInfoBundle": {}, "ImmortalRewardInfoBundle": {}}`

### ActiveMap
- `#955 HTTPTEXT` url=https://api.bd2.pmang.cloud/ActiveMap len=175
  - envelope: `{"packetCode": 0, "errorType": 0, "length": 0, "serverNowTime": 1796538355211}`
  - decoded: `{}`
- `#1095 HTTPTEXT` url=https://api.bd2.pmang.cloud/ActiveMap len=175
  - envelope: `{"packetCode": 0, "errorType": 0, "length": 0, "serverNowTime": 1796538512995}`
  - decoded: `{}`
- `#1098 SEND` url=https://api.bd2.pmang.cloud/ActiveMap len=120
  - （未能解码）

### Attendance
- `#490 HTTPTEXT` url=https://api.bd2.pmang.cloud/Attendance len=792
  - envelope: `{"packetCode": 0, "errorType": 0, "length": 96, "serverNowTime": 1796538322701}`
  - decoded: `{}`

### MissionInfo
- `#423 HTTPTEXT` url=https://api.bd2.pmang.cloud/MissionInfo len=198
  - envelope: `{"packetCode": 118, "errorType": 0, "length": 20, "serverNowTime": 1796538320922}`
  - decoded: `{"DailyMissionResetTime": 1796601600000, "WeeklyMissionResetTime": 1796601600000}`

## 2. 全部 api 端点（按时间）

| # | 方向 | 端点 | envelope | 解出字段 |
|---|---|---|---|---|
| 8 | HTTPTEXT | StateCheckInfoJson | pc=None err=0 len=None |  |
| 56 | HTTPTEXT | MaintenanceInfo | pc=None err=0 len=0 |  |
| 63 | HTTPTEXT | ServerInfo | pc=None err=0 len=0 |  |
| 66 | HTTPTEXT | catalog_sound.json | pc=None err=None len=None |  |
| 96 | SEND | intgui1.spriteatlasv2.bundle | pc=None err=None len=None |  |
| 102 | HTTPTEXT | LoginUser | pc=3 err=1 len=0 |  |
| 103 | SEND | LoginUser | pc=None err=None len=None |  |
| 111 | HTTPTEXT | JoinUser | pc=2 err=0 len=1132 | UserInfo={'OwnerIndex': 32128150, 'UserId': 'Guest_32128150', 'UserKey': 'd87b4d8e3c941f2809b7d3b37ebd7e8b', 'InvenSlot' |
| 135 | HTTPTEXT | EventScheduleInfo | pc=163 err=0 len=4284 | EventScheduleInfo=65, DelayedVisibilityScheduleInfo=66 |
| 145 | HTTPTEXT | ActiveMap | pc=0 err=0 len=3524 |  |
| 156 | HTTPTEXT | ActiveMap | pc=0 err=0 len=348 |  |
| 165 | HTTPTEXT | ActiveMap | pc=0 err=0 len=0 |  |
| 168 | SEND | LoginEvent | pc=None err=None len=None |  |
| 175 | HTTPTEXT | ActiveMap | pc=0 err=0 len=0 |  |
| 184 | HTTPTEXT | BalanceVersionCheck | pc=186 err=0 len=0 |  |
| 194 | HTTPTEXT | ScheduleInfo | pc=117 err=0 len=604 | ScheduleCalculateMileSeconds=32400000, ScheduleInfo=9, RegularSeasonInfo=5 |
| 198 | SEND | ScheduleInfo | pc=None err=None len=None |  |
| 205 | HTTPTEXT | ChargeCostInfo | pc=123 err=0 len=216 | CostTimeInfo=9, EventScheduleInfo=1 |
| 220 | HTTPTEXT | EquipInfo | pc=34 err=0 len=0 |  |
| 229 | HTTPTEXT | AchievementInfo | pc=166 err=0 len=60 | AchievementInfo=7 |
| 394 | HTTPTEXT | PackBuy | pc=6 err=0 len=56 | PackInfo={'Id': 21, 'IsBuy': True}, RewardInfoBundle={'ItemInfo': [{'Id': 1, 'Type': 19, 'Count': 1, 'ExpiryTime': 18446 |
| 404 | HTTPTEXT | HuntDispatchInfo | pc=189 err=0 len=0 |  |
| 413 | HTTPTEXT | EventMissionInfo | pc=127 err=0 len=52 | MissionInfo=3 |
| 423 | HTTPTEXT | MissionInfo | pc=118 err=0 len=20 | DailyMissionResetTime=1796601600000, WeeklyMissionResetTime=1796601600000 |
| 433 | HTTPTEXT | ActiveMap | pc=0 err=0 len=0 |  |
| 442 | HTTPTEXT | PackEventStoryInfo | pc=220 err=0 len=0 |  |
| 445 | SEND | PackEventStoryInfo | pc=None err=None len=None |  |
| 452 | HTTPTEXT | PackEventBattleInfo | pc=214 err=0 len=0 |  |
| 461 | HTTPTEXT | FishingItemInfo | pc=459 err=0 len=48 | RodInfo=1, ItemInfo=1 |
| 471 | HTTPTEXT | MonsterHuntDeckInfo | pc=263 err=0 len=0 |  |
| 480 | HTTPTEXT | PictorialBookInfo | pc=111 err=0 len=116 | PictorialbookInfo=14 |
| 490 | HTTPTEXT | ActiveMap | pc=0 err=0 len=96 |  |
| 500 | HTTPTEXT | AllCharRefresh | pc=165 err=0 len=36 | BuffStatInfo=2 |
| 515 | SEND | AllCharRefresh | pc=None err=None len=None |  |
| 525 | HTTPTEXT | ActiveMap | pc=0 err=0 len=12 |  |
| 606 | HTTPTEXT | PackPreviewInfo | pc=104 err=0 len=8 | QuestInfo=1 |
| 622 | HTTPTEXT | Batch | pc=None err=None len=None | list[5] |
| 648 | HTTPTEXT | TodayQuestInfo | pc=64 err=0 len=264 | TodayEndTime=63248, TodayQuestId=63 |
| 658 | HTTPTEXT | WaypointInfo | pc=31 err=0 len=0 |  |
| 663 | SEND | WaypointInfo | pc=None err=None len=None |  |
| 670 | HTTPTEXT | DeckSave | pc=10 err=0 len=0 |  |
| 679 | HTTPTEXT | SaveFieldCharControlDeckType | pc=288 err=0 len=0 |  |
| 688 | HTTPTEXT | WaypointSave | pc=32 err=0 len=0 |  |
| 813 | HTTPTEXT | SaveTotalBattlePower | pc=258 err=0 len=4 | HighestTotalBattlePower=1300 |
| 822 | HTTPTEXT | UserPortraitChange | pc=75 err=0 len=4 | PortraitCostumeId=3501 |
| 830 | HTTPTEXT | FieldDeckInfo | pc=273 err=0 len=108 | FieldDeckInfo=5 |
| 880 | SEND | charsimpleloadinggui.bundle | pc=None err=None len=None |  |
| 915 | HTTPTEXT | SaveUserPosition | pc=7 err=0 len=0 |  |
| 944 | HTTPTEXT | HuntingGroundInfoList | pc=387 err=0 len=80 | HuntingGroundInfo=2 |
| 948 | SEND | pack21-bundlepack21_assets_p21_ui.bundle | pc=None err=None len=None |  |
| 955 | HTTPTEXT | ActiveMap | pc=0 err=0 len=0 |  |
| 1042 | HTTPTEXT | MasterTitleInfoUpdate | pc=592 err=0 len=0 |  |
| 1053 | SEND | storypopupui.prefab.bundle | pc=None err=None len=None |  |
| 1061 | HTTPTEXT | SaveUserPosition | pc=7 err=0 len=0 |  |
| 1072 | HTTPTEXT | TutorialClear | pc=102 err=0 len=0 |  |
| 1088 | SEND | prefabs.bundle | pc=None err=None len=None |  |
| 1095 | HTTPTEXT | ActiveMap | pc=0 err=0 len=0 |  |
| 1098 | SEND | ActiveMap | pc=None err=None len=None |  |
| 1105 | HTTPTEXT | SaveUserPosition | pc=7 err=0 len=0 |  |
| 1107 | SEND | SaveUserPosition | pc=None err=None len=None |  |
| 1114 | HTTPTEXT | QuestUpdate | pc=19 err=0 len=8 | UpdateQuestId=1, RewardInfoBundle={} |
| 1123 | HTTPTEXT | QuestClear | pc=18 err=0 len=200 | RewardInfoBundle={'ItemInfo': [{'Id': 210, 'Type': 25, 'Count': 1, 'TimeValue': 1796538515668}, {'Type': 4, 'Count': 150 |
| 1236 | HTTPTEXT | MiniEventHubInfo | pc=534 err=0 len=0 |  |
| 1258 | HTTPTEXT | TutorialClear | pc=102 err=0 len=0 |  |
| 1268 | HTTPTEXT | ActiveMap | pc=0 err=0 len=3524 |  |
| 1272 | SEND | news_thum_banner_93.png | pc=None err=None len=None |  |
| 1295 | SEND | prefabs.bundle | pc=None err=None len=None |  |
| 1302 | HTTPTEXT | SaveUserPosition | pc=7 err=0 len=0 |  |
| 1305 | SEND | waypointui.prefab.bundle | pc=None err=None len=None |  |
| 1312 | HTTPTEXT | ActiveMap | pc=0 err=0 len=0 |  |
| 1329 | SEND | prefabs.bundle | pc=None err=None len=None |  |
| 1336 | HTTPTEXT | SaveUserPosition | pc=7 err=0 len=0 |  |

## 3. 与我们实现的差异（人工核对）

| 项 | 官方抓包 | 我们当前 | 结论 |
|---|---|---|---|
| JoinUser.CharInfo | 5 | 种子 CharInfo | 见下 |
| CharInfo 数量 | 见 §1 | 6（拉德尔+5） | 待改回官方 5 人 |
| DeckInfo 槽数 | 见 §1 | 0 | 待改回 5 槽 |
| FieldDeckInfo 槽数 | 见 §1 | 0 | 待改回 |
| 主控 | 剧情演出接管 | 塞 deck | 不应硬塞 |

