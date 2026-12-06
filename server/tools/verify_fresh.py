# -*- coding: utf-8 -*-
"""校验新号存档里没有混入旧进度（每次建新号后跑一遍）。"""
import json
import os
import sqlite3
import sys

DB = r"D:\BD2SelfHost\server\state\bd2.sqlite3"

BAD_EXPECT = {
    "AchievementInfo": 0,       # 成就条目应为 0
    "TutorialInfo": 0,          # 已过教程应为 0
    "QuestMaxClearInfo": 0,
    "EquipInfo": 0,
    "MailInfo": 0,
    "PassInfo": 0,
    "GachaUserInfo": 0,
    "CostTimeInfo": 0,
    "AttendanceTime": 0,
    "AttendanceAlwaysInfo": 0,
    "MissionInfo": 0,
    "CharInfo": 5,
    "ItemInfo": 6,
    "CostumeInfo": 5,
}

c = sqlite3.connect(DB)
c.row_factory = sqlite3.Row


def get(name):
    r = c.execute("SELECT payload FROM section WHERE name=?", (name,)).fetchone()
    return json.loads(r["payload"]) if r else None


rows = {r["name"]: True for r in c.execute("SELECT name FROM section")}
print(f"分节总数: {len(rows)}")

problems = []
for sec, field, expect in [
    ("AchievementInfo", "AchievementInfo", 0),
    ("TutorialInfo", "TutorialClearId", 0),
    ("QuestMaxClearInfo", "MaxClearInfo", 0),
    ("EquipInfo", "EquipInfo", 0),
    ("MailInfo", "MailInfo", 0),
    ("PassInfo", "PassInfo", 0),
    ("PassInfo", "PassRewardInfo", 0),
    ("GachaInfo", "GachaUserInfo", 0),
    ("GachaInfo", "GachaFixedInfo", 0),
    ("ChargeCostInfo", "CostTimeInfo", 0),
    ("AttendanceInfo", "AttendanceTime", 0),
    ("Attendance", "AttendanceAlwaysInfo", 0),
    ("Attendance", "LoginPassPackageInfo", 0),
    ("MissionInfo", "MissionInfo", 0),
    ("CharInfo", "CharInfo", 5),
    ("ItemInfo", "ItemInfo", 6),
    ("CostumeInfo", "CostumeInfo", 5),
]:
    obj = get(sec)
    if obj is None:
        problems.append(f"{sec} 分节缺失")
        continue
    n = len(obj.get(field) or [])
    flag = "OK " if n == expect else "!! "
    if n != expect:
        problems.append(f"{sec}.{field} = {n}（期望 {expect}）")
    print(f"  {flag}{sec}.{field} = {n}")

u = get("user") or {}
print(f"  货币 Gold={u.get('Gold')} FreeJewelry={u.get('FreeJewelry')} LevelReward={u.get('LevelReward')}")
if u.get("Gold") not in (0, None) or u.get("FreeJewelry") not in (0, None):
    problems.append(f"货币未清零: Gold={u.get('Gold')} FreeJewelry={u.get('FreeJewelry')}")

uci = get("UserContentsInfo") or {}
print(f"  UserContentsInfo.OwnerIndex={uci.get('OwnerIndex')} UserId={uci.get('UserId')} "
      f"TotalBattlePower={uci.get('TotalBattlePower')}")
if uci.get("OwnerIndex") != 32000001:
    problems.append(f"UserContentsInfo.OwnerIndex={uci.get('OwnerIndex')}（应为本机 32000001）")

mt = get("MasterTitleInfo")
print(f"  MasterTitleInfo = {mt}")

print()
if problems:
    print("发现问题:")
    for p in problems:
        print("  -", p)
    sys.exit(1)
print("新号校验通过：没有旧存档残留。")
