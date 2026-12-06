# -*- coding: utf-8 -*-
"""生成 docs/PROGRESS.md 里的端点矩阵（替换 BEGIN/END GENERATED 之间的内容）。

状态由代码实时推导：
  实现   = routes 里注册了专门 handler
  模板   = data/templates 或 data/profile 里有真实响应
  空结构 = 只能按 schema 返回默认值
"""
from __future__ import annotations

import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(HERE)
FIXTURES = os.path.join(ROOT, "fixtures")
PROGRESS = os.path.join(HERE, "docs", "PROGRESS.md")
SCHEMA = os.path.join(HERE, "data", "schema.json")

sys.path.insert(0, HERE)

BEGIN = "<!-- BEGIN GENERATED -->"
END = "<!-- END GENERATED -->"

S1 = {
    "MaintenanceInfo", "ServerInfo", "ServerNowTime", "NoticeInfo",
    "LoginUser", "JoinUser", "BalanceVersionCheck", "UpdateAgeGate",
    "Batch", "BatchRequest", "StateCheckInfoJson",
}

P0 = {
    "MailInfo", "CashMailInfo", "PackInfo", "QuestMaxClearInfo", "PassInfo",
    "PvpBattleUserInfo", "ColosseumUserInfo", "ItemInfo", "CostumeInfo", "RecipeInfo",
    "CashShopInfo", "TutorialInfo", "CharInfo", "DispatchInfo", "TotalWarRewardState",
    "CommunityRewardInfo", "EventExchangeInfo", "MonsterHuntScheduleInfo", "CharScoutInfo",
    "CharPartnerInfo", "GuildRaidPresetInfo", "MonsterHuntUserInfo", "PersonalInfo",
    "MyLikeInfo", "FriendInfoList", "EventHubInfo", "MiniGameHubInfo", "EquipPresetInfo",
    "MyRoomItemInfo", "SeasonRewardInfo", "GuildInitInfo", "CharAwakeInfo", "RootSortIdInfo",
    "DatingInfo", "GuildRaidSeasonReward", "EvilCastleTowerInfo", "CafeteriaInfo",
    "MiniGameDefenseInfo", "DeckCostumeSettingInfo", "PrestigeSkinInfo",
    "EvilCastleDailyRewardState", "IdCardPresetInfo", "AvatarInfo",
    "AvatarShopWishListInfo", "FishingInfo", "FishingCollectionInfo", "FishingTrapInfo",
    "RoomChatReportAndBlockInfo", "MiniEventHubInfo", "DailyStoryInfo", "FireWorksInfo",
    "SquareRewardInfo", "SpineInteractionAchievementInfo", "CashBonusInfo", "LifeUserInfo",
    "MasterTitleInfo", "FriendshipInfo", "FriendshipSpecialEpisodeInfo",
}

P1_HINTS = ("Battle", "Quest", "Pack", "Field", "Tutorial", "Waypoint")

# 写接口：走状态变更，S3 处理
WRITE_HINTS = (
    "Save", "Set", "Clear", "Use", "Buy", "Upgrade", "Reward", "Open", "Register",
    "Change", "Recovery", "Activation", "Connect", "Revival", "Create", "Delete",
    "Update", "BatchUse", "Sell", "Equip", "Cooking", "EatFood", "Repair",
)
READ_HINTS = ("Info", "List", "Preview", "History", "Schedule", "State", "Log", "Detail",
              "Ranking", "Achievement", "Attendance")

STATIC = {"common-dbdata.bin", "common-dbdata.info",
          "news_thum_banner_90.png", "news_thum_banner_91.png",
          "news_thum_banner_93.png", "news_thum_banner_95.png"}


def classify(name: str) -> tuple[str, str]:
    """返回 (阶段, 优先级)"""
    if name in STATIC:
        return "S2", "P2"
    if name in S1:
        return "S1", "P0"
    pr = "P0" if name in P0 else ("P1" if name.startswith(P1_HINTS) else "P2")
    if name in P0:
        return "S2", pr
    is_write = any(h in name for h in WRITE_HINTS) and not any(h in name for h in READ_HINTS[:3])
    return ("S3" if is_write else "S2"), pr


def fixture_names() -> list[str]:
    out = []
    for p in sorted(glob.glob(os.path.join(FIXTURES, "*.json"))):
        n = os.path.splitext(os.path.basename(p))[0]
        if not n.startswith("_"):
            out.append(n)
    return out


def status_of(name: str, routes: set, tpl_names: set) -> str:
    if name in routes:
        return "实现"
    if name in tpl_names:
        return "模板"
    return "空结构"


def main() -> None:
    import dispatch  # noqa: F401
    from routes import load_routes
    from templates import templates

    routes = set(load_routes())
    tpl_names = set(templates.names())
    names = fixture_names()

    with open(SCHEMA, encoding="utf-8") as f:
        messages = json.load(f)["messages"]
    all_endpoints = {k[: -len("Request")] for k in messages if k.endswith("Request")}

    groups: dict[str, list] = {"S1": [], "S2": [], "S3": []}
    for n in names:
        stage, pr = classify(n)
        groups[stage].append((n, pr, status_of(n, routes, tpl_names)))

    lines = []
    lines.append(f"统计：fixture 覆盖端点 **{len(names)}** 个 / schema 内接口 **{len(all_endpoints)}** 个；"
                 f"已注册 handler **{len(routes)}** 个。\n")

    for stage, title in (("S1", "S1 · 登录链路与启动"), ("S2", "S2 · 读取类接口"), ("S3", "S3 · 写入类接口")):
        rows = sorted(groups[stage], key=lambda x: (x[1], x[0]))
        done = sum(1 for r in rows if r[2] in ("实现", "模板"))
        lines.append(f"\n### {title}（{done}/{len(rows)}）\n")
        lines.append("| ✓ | 端点 | 优先级 | 状态 | fixture 样本 |")
        lines.append("|---|---|---|---|---|")
        for n, pr, st in rows:
            tick = "x" if st in ("实现", "模板") else " "
            fx = f"`fixtures/{n}.json`" if not n.startswith(("common-dbdata", "news_thum")) else "（静态资源）"
            lines.append(f"| [{tick}] | `{n}` | {pr} | {st} | {fx} |")

    missing = sorted(all_endpoints - set(names))
    lines.append(f"\n### S4 · 未覆盖接口（{len(missing)} 个，无 fixture 样本）\n")
    lines.append("> 完整清单见 `data/endpoints_missing.json`；下面按字母序列出前 60 个，"
                 "实现时逐个去 ILSpy 找 `Proto.Net.<Xxx>Request` 调用点。\n")
    lines.append("```")
    for n in missing[:60]:
        lines.append(n)
    if len(missing) > 60:
        lines.append(f"... 其余 {len(missing) - 60} 个")
    lines.append("```")

    block = BEGIN + "\n" + "\n".join(lines) + "\n" + END

    with open(os.path.join(HERE, "data", "endpoints_missing.json"), "w", encoding="utf-8") as f:
        json.dump(missing, f, ensure_ascii=False, indent=1)

    with open(PROGRESS, encoding="utf-8") as f:
        doc = f.read()
    if BEGIN in doc and END in doc:
        doc = re.sub(re.escape(BEGIN) + r".*?" + re.escape(END), block, doc, flags=re.S)
    else:
        doc = doc + "\n" + block + "\n"
    with open(PROGRESS, "w", encoding="utf-8") as f:
        f.write(doc)
    print(f"已更新 {PROGRESS}：fixture {len(names)}，缺样本 {len(missing)}，handler {len(routes)}")


if __name__ == "__main__":
    main()
