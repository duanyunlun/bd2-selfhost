# -*- coding: utf-8 -*-
"""生成"客户端冷启动接口清单"（写进 docs/PROGRESS.md §5.7）。

顺序取自实录 `fixtures/_session-20261204-150947.jsonl` 的冷启动请求序列，
第 13 步的 58 项取自该会话那次 `BatchRequest` 的响应 path。

每行标注：当前实现状态 / 数据来源 / clean-dirty。

用法：python tools/gen_coldstart.py
"""
from __future__ import annotations

import json
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROGRESS = os.path.join(HERE, "docs", "PROGRESS.md")
STATE = os.path.join(HERE, "state", "player.json")
TEMPLATES = os.path.join(HERE, "data", "templates")
BEGIN = "<!-- BEGIN COLDSTART -->"
END = "<!-- END COLDSTART -->"

sys.path.insert(0, HERE)

ORDER = [
    ("POST", "StateCheckInfoJson", "普通 JSON（非 protobuf 信封）"),
    ("PUT", "MaintenanceInfo", "明文"),
    ("PUT", "ServerInfo", "明文；返回后 base 切到 GameServerInfo"),
    ("PUT", "LoginUser", "固定 key；Set-Cookie + UserKey"),
    ("PUT", "EventScheduleInfo", "活动日程"),
    ("PUT", "NoticeInfo", "明文 ×2"),
    ("PUT", "LoginEvent", "登录活动"),
    ("PUT", "BalanceVersionCheck", "余额/版本校验"),
    ("PUT", "ScheduleInfo", "赛季日程"),
    ("PUT", "ChargeCostInfo", "充值阶梯"),
    ("PUT", "EquipInfo", "装备"),
    ("PUT", "AchievementInfo", "成就"),
    ("BATCH", "BatchRequest", "★ 58 项一次发出（见下表）"),
    ("PUT", "HuntDispatchInfo", "狩猎派遣"),
    ("PUT", "EventMissionInfo", "活动任务"),
    ("PUT", "MissionInfo", "任务"),
    ("PUT", "EventRewardHistory", "活动奖励记录"),
    ("PUT", "PackEventStoryInfo", "活动剧情"),
    ("PUT", "PackEventBattleInfo", "活动战斗"),
    ("PUT", "FishingItemInfo", "钓鱼道具"),
    ("PUT", "MonsterHuntDeckInfo", "怪物狩猎牌组"),
    ("PUT", "PictorialBookInfo", "图鉴"),
    ("PUT", "Attendance", "签到"),
    ("PUT", "AllCharRefresh", "全角色刷新"),
    ("PUT", "AttendanceInfo", "今日签到"),
]

BATCH_PATHS = """EventHubInfo MiniEventHubInfo TotalWarRewardState DispatchInfo QuestMaxClearInfo
CharPartnerInfo CommunityRewardInfo EquipPresetInfo MyRoomItemInfo EvilCastleTowerInfo
PrestigeSkinInfo RecipeInfo PersonalInfo RootSortIdInfo TutorialInfo LifeUserInfo
MonsterHuntScheduleInfo MyLikeInfo CashBonusInfo DailyStoryInfo CashMailInfo FireWorksInfo
SquareRewardInfo SpineInteractionAchievementInfo MasterTitleInfo FriendshipSpecialEpisodeInfo
ColosseumUserInfo EvilCastleDailyRewardState MiniGameDefenseInfo GuildInitInfo
DeckCostumeSettingInfo CafeteriaInfo AvatarShopWishListInfo IdCardPresetInfo MiniGameHubInfo
PackInfo MailInfo FishingTrapInfo FriendshipInfo EventExchangeInfo CharAwakeInfo PresetInfo
RoomChatReportAndBlockInfo CostumeInfo ItemInfo GuildRaidSeasonReward FishingCollectionInfo
CharInfo PassInfo SeasonRewardInfo AvatarInfo CashShopInfo DatingInfo FriendInfoList
CharScoutInfo FishingInfo MonsterHuntUserInfo PvpBattleUserInfo""".split()


def status(ep: str, routes: set, dirty: set) -> tuple[str, str]:
    has_tpl = os.path.exists(os.path.join(TEMPLATES, ep + ".bin"))
    if ep in routes:
        src = "动态（状态驱动）"
    elif has_tpl:
        src = "官方字节模板"
    else:
        src = "空结构"
    flag = "dirty" if ep in dirty else ("clean" if has_tpl else "-")
    return src, flag


def main() -> None:
    from routes import load_routes
    routes = set(load_routes())
    dirty = set()
    try:
        doc = json.load(open(STATE, encoding="utf-8"))
        dirty = set((doc.get("meta") or {}).get("dirty") or [])
    except Exception:
        pass

    lines = ["| # | 方法 | 端点 | 数据来源 | clean/dirty | 备注 |",
             "|---|---|---|---|---|---|"]
    n = 0
    for method, ep, note in ORDER:
        if method == "BATCH":
            src, flag = status("BatchRequest", routes, dirty)
            lines.append(f"| {n + 1} | PUT | `BatchRequest` | {src} | {flag} | {note} |")
            n += 1
            for b in BATCH_PATHS:
                src, flag = status(b, routes, dirty)
                lines.append(f"| {n + 1} | ↳ | `{b}` | {src} | {flag} | 批量项 |")
                n += 1
            continue
        src, flag = status(ep, routes, dirty)
        n += 1
        lines.append(f"| {n} | {method} | `{ep}` | {src} | {flag} | {note} |")

    block = BEGIN + "\n" + "\n".join(lines) + "\n" + END
    with open(PROGRESS, encoding="utf-8") as f:
        doc = f.read()
    if BEGIN in doc and END in doc:
        doc = re.sub(re.escape(BEGIN) + r".*?" + re.escape(END), block, doc, flags=re.S)
    else:
        doc = doc.replace("## 6. 已知问题 / 风险",
                          "## 6. 已知问题 / 风险", 1)
        doc = doc + "\n\n" + block + "\n"
    with open(PROGRESS, "w", encoding="utf-8") as f:
        f.write(doc)
    print(f"已生成冷启动清单：{n} 行（含 58 个批量项）")


if __name__ == "__main__":
    main()
