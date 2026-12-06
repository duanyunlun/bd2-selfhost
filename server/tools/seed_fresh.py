# -*- coding: utf-8 -*-
"""生成"全新账号"种子（B 方案：状态驱动）。

内容来源：官方 `JoinUser` 响应的**新账号初始内容**（`fixtures/JoinUser.json`），
拆成状态写进 `state/player.json`；`ViewItemInfo` 不落库（只在 JoinUser 响应里生成）。

用法：
    python tools/seed_fresh.py                 # 用 starter.py 的官方初始 5 人
    python tools/seed_fresh.py --gold 10000    # 覆盖初始货币
    python tools/seed_fresh.py --path x.json   # 写到指定文件
"""
from __future__ import annotations

import argparse
import os
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import starter  # noqa: E402
from state.player import PlayerState  # noqa: E402


def _strip_private(rows: list[dict]) -> list[dict]:
    return [{k: v for k, v in r.items() if not k.startswith("_")} for r in rows]


def build_fresh(gold: int = 0, jewelry: int = 0, level: int = 1) -> dict:
    now = int(time.time() * 1000)
    user = dict(starter.STARTER_USER)
    user.update({
        "Gold": gold,
        "FreeJewelry": jewelry,
        "Jewelry": 0,
        "Exp": 0,
        "LevelReward": 1,          # 客户端按它判断等级奖励档位，必须 >=1
        "NewbiePassStep": 1,       # 必须对应真实 PassTable 行，否则 DataNotFoundException
        "JoinTime": now,
        "LoginDate": now,
        "PortraitCostumeId": starter.STARTER_CHARS[0]["costume_id"],
    })

    deck = starter.starter_deck()
    sections = {
        "CharInfo": {"CharInfo": _strip_private(starter.starter_char_rows())},
        "CostumeInfo": {"CostumeInfo": starter.starter_costume_rows()},
        "ItemInfo": {"ItemInfo": starter.starter_item_rows()},
        "EquipInfo": {"EquipInfo": []},
        "DeckInfo": {"DeckInfo": deck},
        "FieldDeckInfo": {"FieldDeckInfo": deck},
        "MailInfo": {"MailInfo": []},
        "Attendance": {},
        "AttendanceInfo": {},
        "MissionInfo": {},
        "AchievementInfo": {},
        "PackInGameInfo": starter.pack_in_game_base(21),
        # 全新账号：卡带未推进、教程未完成、进度清零
        "PackInfo": {"PackInfo": [{"Id": 21, "ClearQuestCount": 0},
                                  {"Id": 1, "ClearQuestCount": 0}]},
    }
    return {
        "user": user,
        "sections": sections,
        "counters": {"next_inven_index": 552133984, "charge_steps": {}},
        "progress": {"tutorial_clear": []},
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gold", type=int, default=0)
    ap.add_argument("--jewelry", type=int, default=0)
    ap.add_argument("--level", type=int, default=1)
    ap.add_argument("--path", default=None)
    args = ap.parse_args()

    starter.validate_starter()
    st = PlayerState(path=args.path)
    st.reset_data()
    seeded = build_fresh(args.gold, args.jewelry, args.level)
    seeded["progress"]["_fresh"] = True
    st.data["user"] = seeded["user"]
    st.data["sections"] = seeded["sections"]
    st.data["counters"] = seeded["counters"]
    st.data["progress"] = seeded["progress"]
    st.data["meta"]["seeded"] = True
    st.data["meta"]["fresh"] = True
    st.data["meta"]["dirty"] = sorted(seeded["sections"].keys())
    st.save()

    names = starter.char_names()
    print(f"已写入全新种子: {st.path}")
    print(f"  货币: gold={args.gold} jewelry={args.jewelry}  等级=1  "
          f"NewbiePassStep=1 LevelReward=1")
    print("  初始角色（官方 JoinUser 内容）:")
    for c in starter.STARTER_CHARS:
        print(f"    Id={c['char_id']:<6} {names.get(c['char_id'], ''):<8} "
              f"inven={c['char_inven']} costume={c['costume_id']} hp={c['hp']}")
    print(f"  初始道具 {len(starter.STARTER_ITEMS)} 个；牌组/野外队伍各 {len(starter.starter_deck())} 人")
    print("\n提示：先停服务端再跑本脚本，或跑完重启服务端。")


if __name__ == "__main__":
    main()
