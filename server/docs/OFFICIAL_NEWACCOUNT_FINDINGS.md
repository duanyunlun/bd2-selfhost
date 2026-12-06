# 官方新号建号流程：抓包结论与实现对齐

> 抓包：`traffic.log`（BepInEx BD2TrafficDump），官方账号新建角色，2026-12-06 14:22。
> 解码工具：`tools/extract_official_trace.py` → `docs/OFFICIAL_NEWACCOUNT_TRACE.md`
> （该 md 可随时重新生成；本文是人工结论，不会被覆盖。）

## 1. 关键事实（全部来自解码后的 protobuf）

| 项 | 官方值 |
|---|---|
| 游戏接口域名 | `api.bd2.pmang.cloud`（不是 mt.bd2） |
| `LoginUser` | 新号不存在 → `errorType=1, packetCode=3`，客户端随即调 `JoinUser` |
| `JoinUser` 响应 | `packetCode=2, length=1132`；用 **FIXED_KEY** 解（不是会话 key） |
| JoinUser `RewardInfoBundle.CharInfo` | **5 个**：6470/6480/6490/6500/6010，`InvenIndex` 553252076~553252080 |
| 对应服装 | 64701/64801/64901/65001/60101，`InvenIndex` 627269960/63/64/65/66 |
| JoinUser `ItemInfo` | **6 个**（Id101 Type7、Id27 Type13、Id1 Type14、Id1 Type25、Id181 Type25、Type4 金币 10000） |
| JoinUser `ViewItemInfo` | 15 条（角色 Type6 / 服装 Type11 的展示项） |
| `DeckInfo`（Batch 622，首次） | **`{"TalentSlotInfo": [0,0,0,0]}` —— 没有任何 DeckInfo 槽** |
| `DeckSave`（670） | 客户端自己组队后上报 5 人 |
| `FieldDeckInfo`（830） | **5 槽**，顺序：6010 威格 → 6500 比阿特丽丝 → 6490 莉兹内 → 6480 黎迪雅 → 6470 卡森 |
| `PackInGameInfo`（Batch 622） | `QuestInfo=[{Id:1,PackId:21}]`、`Position="{}"`、`HuntingGroundInfo={PackId:21}`、**`RewardInfoBundle.ItemInfo=[{Type:3,Count:150}]` + `ViewItemInfo` 同项** |
| `TutorialClear` | packetCode=102，响应空 |
| `QuestUpdate`（1114） | `RewardInfoBundle={}`（客户端不读它，安全） |
| `QuestClear`（1123） | `RewardInfoBundle.ItemInfo=[{Id:210,Type:25,Count:1,TimeValue:...}]` |

## 2. 两个此前搞错的方向（已纠正）

1. **150 钻石不是 PackJam**：它是 `PackInGameInfo.RewardInfoBundle` 里的
   `ItemInfo[{Type:3, Count:150}]`，首次进入卡带时随 `PackInGameInfo` 下发。
   → 修法：`reward_log(kind='pack_entry', ref=packId)` 幂等，只发一次。
2. **引导期主控不是 deck 里的角色**：`DeckInfo` 初始为空，场上小人由剧情/演出接管；
   客户端随后自己 `DeckSave` 5 人（就是 JoinUser 那 5 个）。
   → 修法：种子 `CharInfo=5`、`DeckInfo=5`（官方顺序）、`FieldDeckInfo=5`，
   不要硬塞店长/拉德尔，也不要 `EMPTY_ROSTER`。

## 3. 我们现在的实现

- `starter.STARTER_CHARS`：官方 5 人 + 官方 `InvenIndex`/`CostumeInvenIndex`
- `starter.STARTER_ITEMS`：官方 6 件（含 `74616782` / `918793951` 两个官方 InvenIndex）
- `starter.starter_deck()`：官方 5 槽顺序（威格→卡森）
- `starter.EMPTY_ROSTER=False`、`EMPTY_DECK=False`
- `PackInGameInfo`：首次进入返回 150 钻 bundle，之后靠 `reward_log` 不再返回
- `PackPreviewInfo`：按官方只回 `QuestInfo`（此前的 PackJam 猜测已撤掉）

## 4. 自测

```
CharInfo: [(6470,553252076) (6480,553252077) (6490,553252078) (6500,553252079) (6010,553252080)]
DeckInfo: 5 槽 [553252080, 553252079, 553252078, 553252077, 553252076]
FieldDeckInfo: 5 槽 同上
PackInGameInfo #1: RewardInfoBundle={ItemInfo:[{Type:3,Count:150}], ViewItemInfo:[...]}
PackInGameInfo #2: RewardInfoBundle=None（幂等生效）
golden: 162/162   fresh_boot: 25/25
```
