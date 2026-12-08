# -*- coding: utf-8 -*-
"""校验新号存档里没有混入旧进度（Schema v2 正规表 + 边缘分节）。"""
import json
import os
import sqlite3
import sys

DB = os.environ.get("BD2_STATE_DB") or r"D:\BD2SelfHost\server\state\bd2.sqlite3"

c = sqlite3.connect(DB)
c.row_factory = sqlite3.Row

acct = c.execute(
    "SELECT * FROM account WHERE id=(SELECT CAST(value AS INTEGER) FROM meta WHERE key='current_account')"
).fetchone() or c.execute("SELECT * FROM account ORDER BY id LIMIT 1").fetchone()
if acct is None:
    print("!! 无激活账号")
    sys.exit(1)
aid = int(acct["id"])


def get_sec(name):
    r = c.execute("SELECT payload FROM section WHERE account_id=? AND name=?", (aid, name)).fetchone()
    return json.loads(r["payload"]) if r else {}


problems = []
for tbl, expect in [
    ("account_tutorial", 0),
    ("player_equip", 0),
    ("player_mail", 0),
    ("player_mission", 0),
    ("player_char", 5),
    ("player_item", 6),
    ("player_costume", 5),
]:
    n = int(c.execute(f"SELECT COUNT(*) FROM {tbl} WHERE account_id=?", (aid,)).fetchone()[0])
    flag = "OK " if n == expect else "!! "
    if n != expect:
        problems.append(f"{tbl} = {n}（期望 {expect}）")
    print(f"  {flag}{tbl} = {n}")

for sec, field, expect in [
    ("AchievementInfo", "AchievementInfo", 0),
    ("PassInfo", "PassInfo", 0),
    ("PassInfo", "PassRewardInfo", 0),
    ("GachaInfo", "GachaUserInfo", 0),
    ("GachaInfo", "GachaFixedInfo", 0),
    ("ChargeCostInfo", "CostTimeInfo", 0),
    ("AttendanceInfo", "AttendanceTime", 0),
    ("Attendance", "AttendanceAlwaysInfo", 0),
    ("Attendance", "LoginPassPackageInfo", 0),
]:
    obj = get_sec(sec)
    n = len(obj.get(field) or [])
    flag = "OK " if n == expect else "!! "
    if n != expect:
        problems.append(f"{sec}.{field} = {n}（期望 {expect}）")
    print(f"  {flag}{sec}.{field} = {n}")

prof = c.execute("SELECT * FROM account_profile WHERE account_id=?", (aid,)).fetchone()
if prof is None:
    problems.append("account_profile 缺失")
else:
    print(f"  货币 Gold={prof['gold']} FreeJewelry={prof['free_jewelry']} LevelReward={prof['level_reward']}")
    if prof["gold"] != 0 or prof["free_jewelry"] != 0:
        problems.append(f"货币未清零: Gold={prof['gold']} FreeJewelry={prof['free_jewelry']}")
    print(f"  MasterTitle = {prof['master_title_name']!r}")
    if prof["master_title_name"]:
        problems.append(f"MasterTitle 非空: {prof['master_title_name']!r}")
    print(f"  TotalBattlePower = {prof['total_battle_power']}")

print()
if problems:
    print("发现问题:")
    for p in problems:
        print("  -", p)
    sys.exit(1)
print("新号校验通过：没有旧存档残留。")
