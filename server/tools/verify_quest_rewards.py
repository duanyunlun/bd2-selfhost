# -*- coding: utf-8 -*-
"""回归：任务奖励必须与官方 QuestClear 抓包一致。

官方样本: data/fixtures/QuestClear.json（PackId=1, QuestId=20）
  -> RewardInfoBundle.ItemInfo = [Id 41/61/51 Type 19 Count 1, Type 4 Count 500]
"""
import json
import sys

sys.path.insert(0, r"D:\BD2SelfHost\server")
import starter  # noqa

fail = 0

# 1) 与官方抓包逐项比对
got = starter.quest_rewards(1, 20)
want = [
    {"Type": 4, "Id": 0, "Count": 500},
    {"Type": 19, "Id": 41, "Count": 1},
    {"Type": 19, "Id": 61, "Count": 1},
    {"Type": 19, "Id": 51, "Count": 1},
]
def norm(rows):
    return sorted([(r["Type"], r["Id"], r["Count"]) for r in rows])

print("  官方抓包(PackId=1 QuestId=20):")
print("    want:", norm(want))
print("    got :", norm(got))
if norm(got) != norm(want):
    print("  !! 不一致")
    fail += 1
else:
    print("  OK 与官方一致")

# 2) pack21 quest20 只应发基础档 1500（不是 5210）
g21 = starter.quest_rewards(21, 20)
total_gold = sum(r["Count"] for r in g21 if r["Type"] == 4)
print(f"\n  pack21 quest20: {norm(g21)}  金币合计={total_gold}")
if total_gold != 1500:
    print("  !! 金币应为 1500（基础档）")
    fail += 1
else:
    print("  OK 只发基础档")

# 3) 全表抽查：单个任务金币不应超过基础档
import glob, os  # noqa
print("\n  抽查 pack21 全部任务金币合计（应等于各自基础档）:")
rows = []
for d in starter._quest_rows(21):
    qid = int(d.get("Id") or 0)
    rs = starter.quest_rewards(21, qid)
    gold = sum(r["Count"] for r in rs if r["Type"] == 4)
    base = sum(int(c or 0) for t, c in zip(d.get("RewardType") or [],
                                           d.get("RewardCount") or []) if int(t) == 4)
    if gold != base:
        print(f"    !! quest{qid}: got={gold} base={base}")
        fail += 1
    rows.append(gold)
print(f"    {len(rows)} 个任务，金币范围 {min(rows) if rows else 0} ~ {max(rows) if rows else 0}，合计 {sum(rows)}")

print()
if fail:
    print("回归失败")
    sys.exit(1)
print("任务奖励回归通过")
