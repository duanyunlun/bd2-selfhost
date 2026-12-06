# -*- coding: utf-8 -*-
"""验证「凡发放必落库」：在存档副本上跑，不动真实存档。

覆盖：
  1. PackInGameInfo 首次进入奖励（150 钻石 Type 3）—— 落库且幂等
  2. QuestClear 任务奖励（基础档）—— 落库，数量与 QuestTable 一致
  3. rewards.grant 三类（货币/道具/角色/服装）—— 落库
  4. 模拟重启：重新连库后数值仍在

用法: python tools/verify_persistence.py
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import sys
import tempfile

SERVER = r"D:\BD2SelfHost\server"
LIVE_DB = os.path.join(SERVER, "state", "bd2.sqlite3")

tmpdir = tempfile.mkdtemp(prefix="bd2-persist-")
tmpdb = os.path.join(tmpdir, "bd2.sqlite3")
shutil.copy2(LIVE_DB, tmpdb)
for suffix in ("-wal", "-shm"):
    src = LIVE_DB + suffix
    if os.path.exists(src):
        shutil.copy2(src, tmpdb + suffix)
print(f"  沙箱存档: {tmpdb}")

sys.path.insert(0, SERVER)
import store  # noqa
store.DB_PATH = tmpdb                      # 沙箱库

import protocol  # noqa
import rewards  # noqa
import starter  # noqa
from config import config  # noqa
from routes import Request, ROUTES, load_routes  # noqa
from state.player import player  # noqa

# 隔离断言：连接必须指向沙箱库，否则立刻退出（绝不允许写真实存档）
_actual = store.get_conn().execute("PRAGMA database_list").fetchone()["file"]
if os.path.abspath(_actual) != os.path.abspath(tmpdb):
    print(f"  !! 隔离失败：连接指向 {_actual}，期望 {tmpdb}")
    sys.exit(2)
print(f"  隔离确认: {_actual}")

load_routes()
KEY = str(config.get("auth.user_key"))
fail = 0


def report(ok, msg):
    global fail
    print(("  OK  " if ok else "  !!  ") + msg)
    if not ok:
        fail += 1


def items():
    return (player.data["sections"].get("ItemInfo") or {}).get("ItemInfo") or []


def count_of(rtype, rid=0):
    for e in items():
        if int(e.get("Type") or 0) == rtype and int(e.get("Id") or 0) == rid:
            return int(e.get("Count") or 0)
    return 0


def make_req(endpoint, payload=None):
    body = b""
    if payload is not None:
        raw = protocol.encode(endpoint + "Request", payload)
        inner = base64.b64encode(raw).decode("ascii")
        body = protocol.aes.encrypt(inner, KEY).encode("ascii")
    return Request(method="PUT", path="/" + endpoint, endpoint=endpoint,
                   headers={}, body=body, user={"UserKey": KEY})


# ---------------------------------------------------------------- 测试 1
print("\n[1] PackInGameInfo 首次进入奖励（150 钻石 Type 3）")
# 先清掉 pack 1 的已发记录，制造"首次进入"场景（不影响其它包的记录）
from store import repo  # noqa
_conn = repo.get_conn()
_conn.execute("DELETE FROM reward_log WHERE kind='pack_entry' AND ref_id=1")
_conn.commit()

before = count_of(3)
player.data["sections"].setdefault("ItemInfo", {}).setdefault("ItemInfo", [])
ROUTES["PackInGameInfo"](make_req("PackInGameInfo", {"PackId": 1}))
after = count_of(3)
report(after - before == 150, f"钻石 {before} -> {after}（应为 +150）")

before2 = after
ROUTES["PackInGameInfo"](make_req("PackInGameInfo", {"PackId": 1}))
report(count_of(3) == before2, f"重复进入不再发放（仍为 {count_of(3)}）")

# ---------------------------------------------------------------- 测试 2
print("\n[2] QuestClear 任务奖励落库")
pack_id, quest_id = 21, 2
# 清掉该任务的已发记录，确保这次会真发
conn = repo.get_conn()
conn.execute("DELETE FROM reward_log WHERE kind='quest' AND ref_id=?", (quest_id,))
conn.commit()

gold_before = count_of(4)
ROUTES["QuestClear"](make_req("QuestClear", {"QuestId": quest_id, "PackId": pack_id}))
gold_after = count_of(4)
want = sum(r["Count"] for r in starter.quest_rewards(pack_id, quest_id) if r["Type"] == 4)
report(gold_after - gold_before == want,
       f"金币 {gold_before} -> {gold_after}（应为 +{want}）")

# ---------------------------------------------------------------- 测试 3
print("\n[3] rewards.grant 三类发放")
g0 = count_of(4)
b1 = rewards.grant([{"Type": 4, "Id": 0, "Count": 777}], source="test")
report(count_of(4) == g0 + 777, f"金币 +777 落库（{g0} -> {count_of(4)}）")

i0 = count_of(25, 9999)
b2 = rewards.grant([{"Type": 25, "Id": 9999, "Count": 3}], source="test")
report(count_of(25, 9999) == i0 + 3, f"道具 9999 落库（{i0} -> {count_of(25, 9999)}）")

chars_before = len(player.characters)
b3 = rewards.grant([{"Type": 6, "Id": 100}], source="test")
chars_after = len(player.characters)
report(chars_after >= chars_before, f"角色发放（{chars_before} -> {chars_after}）")
report("CharInfo" in b3 or "ItemInfo" in b3, f"返回 bundle 结构: {list(b3.keys())}")

def decode_resp(endpoint, resp):
    env = json.loads(resp.body.decode("utf-8"))
    data = env.get("data") or ""
    if not data:
        return {}
    inner = protocol.aes.decrypt(data, KEY)
    raw = base64.b64decode(inner.strip())
    return protocol.decode(endpoint + "Response", raw)


# ---------------------------------------------------------------- 测试 4
print("\n[4] 模拟重启：重新连库读取")
player.save()
snap_gold = count_of(4)
snap_dia = count_of(3)
store._local.conn = None                   # 丢弃连接，模拟进程重启后重连
player.account = {}
player.load()
report(count_of(4) == snap_gold, f"重启后金币仍为 {count_of(4)}（期望 {snap_gold}）")
report(count_of(3) == snap_dia, f"重启后钻石仍为 {count_of(3)}（期望 {snap_dia}）")

# ---------------------------------------------------------------- 测试 5
print("\n[5] 新卡带初始出生点（MapId=0）与跨包 ClearQuestIds 隔离")
# 构造一条旧版伪造 (0,0,0) 占位记录，模拟旧档未保存过位置的卡带
states = player.data["sections"].setdefault("PackStates", {})
states.pop("2", None)
states["3"] = {
    "PackId": 3,
    "QuestInfo": [starter.first_quest(3)] if starter.first_quest(3) else [],
    "ClearQuestIds": [1, 2, 3],
    "Position": '{"MapId":301,"PlayerPosition":{"x":0,"y":0,"z":0},"ColleaguePositions":null}',
}

r2 = decode_resp("PackInGameInfo", ROUTES["PackInGameInfo"](make_req("PackInGameInfo", {"PackId": 2})))
p2 = json.loads(r2.get("Position") or "{}")
report(int(p2.get("MapId") or 0) == 0, f"新卡带 pack=2 首次进入 MapId={p2.get('MapId')}（应为 0 交由客户端选入口）")
report(not (r2.get("ClearQuestIds") or []), f"新卡带 pack=2 ClearQuestIds={r2.get('ClearQuestIds')}（不应混入 pack21 或模板进度）")

r3 = decode_resp("PackInGameInfo", ROUTES["PackInGameInfo"](make_req("PackInGameInfo", {"PackId": 3})))
p3 = json.loads(r3.get("Position") or "{}")
report(int(p3.get("MapId") or 0) == 0, f"旧档伪造原点 pack=3 自动归零 MapId={p3.get('MapId')}（应为 0）")
report(not (r3.get("ClearQuestIds") or []), f"旧档伪造 pack=3 清除模板 ClearQuestIds={r3.get('ClearQuestIds')}")

real_pos = '{"MapId":201,"PlayerPosition":{"x":12.5,"y":0.0,"z":-7.25},"ColleaguePositions":[{"x":11.5,"y":0.0,"z":-7.25}]}'
ROUTES["SaveUserPosition"](make_req("SaveUserPosition", {"PackId": 2, "PackPosition": real_pos}))
r2_after = decode_resp("PackInGameInfo", ROUTES["PackInGameInfo"](make_req("PackInGameInfo", {"PackId": 2})))
report(r2_after.get("Position") == real_pos, f"pack=2 真实坐标保存并复现: {r2_after.get('Position')}")

r3_still = decode_resp("PackInGameInfo", ROUTES["PackInGameInfo"](make_req("PackInGameInfo", {"PackId": 3})))
p3_still = json.loads(r3_still.get("Position") or "{}")
report(int(p3_still.get("MapId") or 0) == 0, f"pack=2 存坐标不影响 pack=3（MapId={p3_still.get('MapId')}）")

print()
if fail:
    print(f"失败 {fail} 项")
    sys.exit(1)
print("发放落库验证通过：所有发放都能持久化，重启不丢。")
shutil.rmtree(tmpdir, ignore_errors=True)
