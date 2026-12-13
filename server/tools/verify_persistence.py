# -*- coding: utf-8 -*-
"""验证「凡发放与写入必落库」（v2 正规表 + 领域层 + 投影器）：在存档副本上跑，不动真实存档。"""
from __future__ import annotations

import base64
import json
import os
import shutil
import sys
import tempfile

SERVER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIVE_DB = os.path.join(SERVER, "state", "bd2.sqlite3")

tmpdir = tempfile.mkdtemp(prefix="bd2-persist-")
tmpdb = os.path.join(tmpdir, "bd2.sqlite3")
os.environ["BD2_STATE_DB"] = tmpdb
os.environ["BD2_USERS_JSON"] = os.path.join(tmpdir, "users.json")
os.environ["BD2_LIVE_OPS_PATH"] = os.path.join(tmpdir, "live_ops.json")
os.environ["BD2_COVERAGE_PATH"] = os.path.join(tmpdir, "coverage.json")
os.environ["BD2_SERVER_CONFIG"] = os.path.join(tmpdir, "server.json")
os.environ["BD2_LOGS_DIR"] = os.path.join(tmpdir, "logs")
os.environ["BD2_BACKUPS_DIR"] = os.path.join(tmpdir, "backups")
sys.path.insert(0, SERVER)

from tests.fixtures.sandbox import snapshot_live_db_readonly  # noqa: E402
snapshot_live_db_readonly(tmpdb, LIVE_DB)
print(f"  沙箱存档: {tmpdb}")

import store  # noqa
store.DB_PATH = tmpdb
store.init_db(tmpdb)

import protocol  # noqa
import rewards  # noqa
import starter  # noqa
from config import config  # noqa
from domain import slots  # noqa
from routes import Request, ROUTES, load_routes  # noqa
from state.player import player  # noqa
from store.repos import account_repo, economy_repo, roster_repo, world_repo  # noqa

_actual = store.get_conn().execute("PRAGMA database_list").fetchone()["file"]
if os.path.abspath(_actual) != os.path.abspath(tmpdb):
    print(f"  !! 隔离失败：连接指向 {_actual}，期望 {tmpdb}")
    sys.exit(2)
print(f"  隔离确认: {_actual}")

load_routes()
AID = int(slots.get_active_slot()["id"])
KEY = str(slots.get_active_slot()["user_key"] or config.get("auth.user_key"))
fail = 0


def report(ok, msg):
    global fail
    print(("  OK  " if ok else "  !!  ") + msg)
    if not ok:
        fail += 1


def items():
    return economy_repo.list_items(AID)


def count_of(rtype, rid=0):
    return economy_repo.item_count(AID, rtype, rid)


def make_req(endpoint, payload=None):
    body = b""
    if payload is not None:
        raw = protocol.encode(endpoint + "Request", payload)
        inner = base64.b64encode(raw).decode("ascii")
        body = protocol.aes.encrypt(inner, KEY).encode("ascii")
    return Request(method="PUT", path="/" + endpoint, endpoint=endpoint,
                   headers={}, body=body, user={"UserKey": KEY})


def decode_resp(endpoint, resp):
    env = json.loads(resp.body.decode("utf-8"))
    data = env.get("data") or ""
    if not data:
        return {}
    inner = protocol.aes.decrypt(data, KEY)
    raw = base64.b64decode(inner.strip())
    return protocol.decode(endpoint + "Response", raw)


# ---------------------------------------------------------------- 测试 1
print("\n[1] PackInGameInfo 首次进入奖励（150 钻石 Type 3）")
_conn = store.get_conn()
_conn.execute("DELETE FROM reward_log WHERE account_id=? AND kind='pack_entry' AND ref_id=1", (AID,))
_conn.commit()

before = count_of(3)
ROUTES["PackInGameInfo"](make_req("PackInGameInfo", {"PackId": 1}))
after = count_of(3)
report(after - before == 150, f"钻石 {before} -> {after}（应为 +150）")

before2 = after
ROUTES["PackInGameInfo"](make_req("PackInGameInfo", {"PackId": 1}))
report(count_of(3) == before2, f"重复进入不再发放（仍为 {count_of(3)}）")

# ---------------------------------------------------------------- 测试 2
print("\n[2] QuestClear 任务奖励落库")
pack_id, quest_id = 21, 2
_conn.execute(
    "DELETE FROM reward_log WHERE account_id=? AND kind IN ('quest', ?) AND ref_id=?",
    (AID, f"quest:{pack_id}", quest_id),
)
_conn.commit()

gold_before = count_of(4)
ROUTES["QuestClear"](make_req("QuestClear", {"QuestId": quest_id, "PackId": pack_id}))
gold_after = count_of(4)
want = sum(r["Count"] for r in starter.quest_rewards(pack_id, quest_id) if r["Type"] == 4)
report(gold_after - gold_before == want, f"金币 {gold_before} -> {gold_after}（应为 +{want}）")

# ---------------------------------------------------------------- 测试 3
print("\n[3] rewards.grant 三类发放")
g0 = count_of(4)
b1 = rewards.grant([{"Type": 4, "Id": 0, "Count": 777}], source="test")
report(count_of(4) == g0 + 777, f"金币 +777 落库（{g0} -> {count_of(4)}）")

i0 = count_of(25, 9999)
b2 = rewards.grant([{"Type": 25, "Id": 9999, "Count": 3}], source="test")
report(count_of(25, 9999) == i0 + 3, f"道具 9999 落库（{i0} -> {count_of(25, 9999)}）")

chars_before = len(roster_repo.list_chars(AID))
b3 = rewards.grant([{"Type": 6, "Id": 100}], source="test")
chars_after = len(roster_repo.list_chars(AID))
report(chars_after >= chars_before, f"角色发放（{chars_before} -> {chars_after}）")
report("CharInfo" in b3 or "ItemInfo" in b3, f"返回 bundle 结构: {list(b3.keys())}")

# ---------------------------------------------------------------- 测试 4
print("\n[4] 模拟重启：重新连库读取")
snap_gold = count_of(4)
snap_dia = count_of(3)
store.reset_thread_conn()
player.reload()
report(count_of(4) == snap_gold, f"重启后金币仍为 {count_of(4)}（期望 {snap_gold}）")
report(count_of(3) == snap_dia, f"重启后钻石仍为 {count_of(3)}（期望 {snap_dia}）")

# ---------------------------------------------------------------- 测试 5
print("\n[5] 新卡带初始出生点（MapId=0）与跨包 ClearQuestIds 隔离")
_conn = store.get_conn()
_conn.execute("DELETE FROM pack_state WHERE account_id=? AND pack_id IN (2, 3)", (AID,))
_conn.execute("DELETE FROM quest WHERE account_id=? AND pack_id IN (2, 3)", (AID,))
_conn.commit()
# 模拟旧档伪造原点与跨包污染
world_repo.upsert_pack(AID, 3, {
    "is_buy": True,
    "position_json": '{"MapId":301,"PlayerPosition":{"x":0,"y":0,"z":0},"ColleaguePositions":null}',
    "position_saved": False,
})
fq3 = starter.first_quest(3)
if fq3:
    world_repo.upsert_active_quest(AID, 3, int(fq3["Id"]), 0)

r2 = decode_resp("PackInGameInfo", ROUTES["PackInGameInfo"](make_req("PackInGameInfo", {"PackId": 2})))
p2 = json.loads(r2.get("Position") or "{}")
report(int(p2.get("MapId") or 0) == 0, f"新卡带 pack=2 首次进入 MapId={p2.get('MapId')}（应为 0 交由客户端选入口）")
report(not (r2.get("ClearQuestIds") or []), f"新卡带 pack=2 ClearQuestIds={r2.get('ClearQuestIds')}（不应混入 pack21）")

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

# ---------------------------------------------------------------- 测试 6
print("\n[6] 邮件投递 + MailOpen 即时发角色/服装/重复突破")
from routes.mail import enqueue_mail  # noqa

test_costume_id = 60901
test_char_id = 6090
_conn.execute("DELETE FROM player_char WHERE account_id=? AND char_id=?", (AID, test_char_id))
_conn.execute("DELETE FROM player_costume WHERE account_id=? AND costume_id=?", (AID, test_costume_id))
_conn.execute("DELETE FROM player_mail WHERE account_id=?", (AID,))
_conn.commit()

m1 = enqueue_mail([{"Type": 11, "Id": test_costume_id, "Count": 1}], title="测试邮件：赛尔", account_id=AID)
mi = decode_resp("MailInfo", ROUTES["MailInfo"](make_req("MailInfo", {"StartInvenIndex": 0, "SelectCount": 100})))
report(len(mi.get("MailInfo") or []) == 1 and int(mi["MailInfo"][0]["RewardExpireTime"]) > protocol.now_ms(),
       f"MailInfo 返回投递邮件 TotalCount={mi.get('TotalCount')}")

chars_n0 = len(roster_repo.list_chars(AID))
mo1 = decode_resp("MailOpen", ROUTES["MailOpen"](make_req("MailOpen", {"InvenIndex": [m1["InvenIndex"]]})))
b_m1 = mo1.get("RewardInfoBundle") or {}
c_list = b_m1.get("CharInfo") or []
co_list = b_m1.get("CostumeInfo") or []
report(len(c_list) == 1 and len(co_list) == 1
       and int(c_list[0].get("Id") or 0) == test_char_id
       and int(c_list[0].get("Hp") or 0) > 0
       and int(c_list[0].get("UseCostume") or 0) == int(co_list[0].get("InvenIndex") or 0)
       and int(co_list[0].get("Id") or 0) == test_costume_id
       and int(co_list[0].get("UseChar") or 0) == int(c_list[0].get("InvenIndex") or 0),
       "MailOpen 首次领服装同步返回合法 CharDBInfo + CostumeDBInfo")
report(len(roster_repo.list_chars(AID)) == chars_n0 + 1, f"角色数 +1（{chars_n0} -> {len(roster_repo.list_chars(AID))}）")

mi_empty = decode_resp("MailInfo", ROUTES["MailInfo"](make_req("MailInfo", {"StartInvenIndex": 0, "SelectCount": 100})))
mh1 = decode_resp("MailHistoryInfo", ROUTES["MailHistoryInfo"](make_req("MailHistoryInfo", {"StartInvenIndex": 0, "SelectCount": 20})))
report(len(mi_empty.get("MailInfo") or []) == 0 and len(mh1.get("MailInfo") or []) == 1
       and bool(mh1["MailInfo"][0].get("IsOpen")),
       "领取后从 MailInfo 移入 MailHistoryInfo")

m2 = enqueue_mail([{"Type": 11, "Id": test_costume_id, "Count": 1}], title="测试邮件：赛尔+1", account_id=AID)
mo2 = decode_resp("MailOpen", ROUTES["MailOpen"](make_req("MailOpen", {"InvenIndex": [m2["InvenIndex"]]})))
b_m2 = mo2.get("RewardInfoBundle") or {}
upg = b_m2.get("ItemAutoUpgradeInfo") or []
report(len(roster_repo.list_chars(AID)) == chars_n0 + 1
       and len(upg) == 1
       and int(upg[0].get("ItemId") or 0) == test_costume_id
       and int(upg[0].get("BeforeLevel") or 0) == 0
       and int(upg[0].get("AfterLevel") or 0) == 1,
       f"重复服装触发 ItemAutoUpgradeInfo (0 -> 1) 且不重复建角色: {upg}")

store.reset_thread_conn()
player.reload()
persisted_co = next((c for c in roster_repo.list_costumes(AID) if int(c.get("Id") or 0) == test_costume_id), None)
report(persisted_co is not None and int(persisted_co.get("Level") or 0) == 1,
       f"重启后服装 {test_costume_id} Level={persisted_co.get('Level') if persisted_co else None}（应为 1）")

mo_dup = decode_resp("MailOpen", ROUTES["MailOpen"](make_req("MailOpen", {"InvenIndex": [m2["InvenIndex"]]})))
report("RewardInfoBundle" in mo_dup and isinstance(mo_dup["RewardInfoBundle"], dict)
       and not (mo_dup["RewardInfoBundle"].get("ItemInfo") or []),
       f"重复 MailOpen 幂等且返回存在但无伪造金币的空 RewardInfoBundle: {mo_dup.get('RewardInfoBundle')}")

# ---------------------------------------------------------------- 测试 7
print("\n[7] 越界角色等级自动钳制（防止 CharLevelTable 崩溃）")
roster_repo.upsert_char(AID, {
    "InvenIndex": 999888777,
    "Id": 80,
    "Hp": 1000,
    "Level": 100,
    "UseCostume": 999888778,
    "TalentLevel": 1,
    "SolidarityReward": 1,
    "ExpiryTime": 18446744073677151616,
    "ConnectPotentialCostume": 801,
})
ci_resp = decode_resp("CharInfo", ROUTES["CharInfo"](make_req("CharInfo")))
ch80 = next((c for c in (ci_resp.get("CharInfo") or []) if int(c.get("Id") or 0) == 80), None)
cap80 = rewards.max_level_for_char(80)
report(ch80 is not None and int(ch80.get("Level") or 0) == cap80 and cap80 == 20,
       f"Char Id=80 越界 Level=100 已自动钳制为 {ch80.get('Level') if ch80 else None}（上限 {cap80}）")

# ---------------------------------------------------------------- 测试 8
print("\n[8] 引导/换装/资料/任务/预设/装备/卡带/复活/探索写接口持久化")
ROUTES["TutorialClear"](make_req("TutorialClear", {"ClearTutorialId": 10057}))
ROUTES["TutorialClear"](make_req("TutorialClear", {"ClearTutorialId": 10065}))
rewards.grant([{"Type": 11, "Id": 60902, "Count": 1}], source="test costume use")
celia = next(c for c in roster_repo.list_chars(AID) if int(c.get("Id") or 0) == 6090)
cos60902 = next(c for c in roster_repo.list_costumes(AID) if int(c.get("Id") or 0) == 60902)
ROUTES["CostumeUse"](make_req("CostumeUse", {"CostumeUseInfo": [{"CostumeIndex": cos60902["InvenIndex"], "CharIndex": celia["InvenIndex"]}], "BattleMode": 0}))
ROUTES["FieldDeckSave"](make_req("FieldDeckSave", {"FieldDeckInfo": [{"Sequence": 1, "CharInvenIndex": celia["InvenIndex"]}]}))
ROUTES["SaveFieldCharControlDeckType"](make_req("SaveFieldCharControlDeckType", {"FieldCharControlDeckType": 1}))
bp_resp = decode_resp("SaveTotalBattlePower", ROUTES["SaveTotalBattlePower"](make_req("SaveTotalBattlePower", {"TotalBattlePower": 12345})))
up_resp = decode_resp("UserPortraitChange", ROUTES["UserPortraitChange"](make_req("UserPortraitChange", {"PortraitCostumeId": 60902})))
ROUTES["UserGreetingChange"](make_req("UserGreetingChange", {"Greeting": "单机测试签名"}))
ROUTES["UserTitleChange"](make_req("UserTitleChange", {"TitleId": 101}))
ROUTES["UpdateUserContentsInfoOption"](make_req("UpdateUserContentsInfoOption", {"IsAllPrivate": True, "Options": [1, 3], "SortId": [2, 1]}))
ROUTES["MissionUpdate"](make_req("MissionUpdate", {"UpdateInfo": [{"GroupId": 1, "Id": 2, "Value": 5}]}))
ROUTES["PresetSave"](make_req("PresetSave", {"PresetInfo": {"Slot": 1, "PresetName": "主队", "DeckInfo": [{"DeckBaseInfo": {"CharInvenIndex": celia["InvenIndex"], "Position": 0, "Sequence": 1}, "CostumeInvenIndex": cos60902["InvenIndex"]}]}}))
ROUTES["PresetInfoChange"](make_req("PresetInfoChange", {"Slot": 1, "PresetName": "主队改", "PresetResourceId": 2, "PresetResourceColor": 3}))
ROUTES["PresetUse"](make_req("PresetUse", {"Slot": 1, "DeckPower": 999}))
economy_repo.upsert_equip(AID, {"InvenIndex": 777001, "UseChar": 0, "KeepFlag": 0, "LockFlag": 0})
ROUTES["EquipUse"](make_req("EquipUse", {"EquipIndex": 777001, "CharIndex": celia["InvenIndex"]}))
ROUTES["EquipLock"](make_req("EquipLock", {"InvenIndex": 777001, "LockFlag": 1}))
pb_resp = decode_resp("PackBuy", ROUTES["PackBuy"](make_req("PackBuy", {"PackId": 2})))
report(bool((pb_resp.get("PackInfo") or {}).get("IsBuy")),
       f"PackBuy 返回 PackInfo.IsBuy={(pb_resp.get('PackInfo') or {}).get('IsBuy')}")
pp_before = decode_resp("PackPreviewInfo", ROUTES["PackPreviewInfo"](make_req("PackPreviewInfo", {"PackId": 4})))
report(not pp_before.get("IsPackEventReward"),
       f"未进入卡带 4 时 PackPreviewInfo.IsPackEventReward={pp_before.get('IsPackEventReward')}")
ROUTES["PackInGameInfo"](make_req("PackInGameInfo", {"PackId": 4}))
pp_after = decode_resp("PackPreviewInfo", ROUTES["PackPreviewInfo"](make_req("PackPreviewInfo", {"PackId": 4})))
report(pp_after.get("IsPackEventReward") is True,
       f"进入卡带 4 后 PackPreviewInfo.IsPackEventReward={pp_after.get('IsPackEventReward')}")
ROUTES["BattleEnd"](make_req("BattleEnd", {"PackId": 21, "BattleResult": 1, "CharInfo": [{"InvenIndex": celia["InvenIndex"], "Id": 6090, "Hp": 5}]}))
celia_after_dmg = roster_repo.get_char(AID, celia["InvenIndex"])
report(celia_after_dmg is not None and int(celia_after_dmg.get("Hp") or 0) == 5,
       f"BattleEnd 持久化战后血量 Hp={celia_after_dmg.get('Hp') if celia_after_dmg else None}（应为 5）")
ROUTES["CharAllRevival"](make_req("CharAllRevival", {"PackId": 21, "CharIndex": [celia["InvenIndex"]]}))
ROUTES["FieldObjectResearch"](make_req("FieldObjectResearch", {"Seq": 1, "PackId": 21, "ObjectId": 9001}))
ROUTES["FieldObjectReward"](make_req("FieldObjectReward", {"PackId": 21, "FieldObjectId": 9002}))

# 模拟进程重启后重连验证全部持久化生效
store.reset_thread_conn()
player.reload()
ti = decode_resp("TutorialInfo", ROUTES["TutorialInfo"](make_req("TutorialInfo")))
report(10057 in (ti.get("TutorialClearId") or []) and 10065 in (ti.get("TutorialClearId") or []),
       f"重启后 TutorialInfo={ti.get('TutorialClearId')}")
fdi = decode_resp("FieldDeckInfo", ROUTES["FieldDeckInfo"](make_req("FieldDeckInfo")))
report((fdi.get("FieldDeckInfo") or [{}])[0].get("CostumeInvenIndex") == cos60902["InvenIndex"],
       f"重启后 FieldDeckInfo 保留 CostumeUse 服装 {cos60902['InvenIndex']}")
ci_after = decode_resp("CharInfo", ROUTES["CharInfo"](make_req("CharInfo")))
report(int(ci_after.get("FieldCharControlDeckType") or 0) == 1,
       f"重启后 CharInfo 返回 FieldCharControlDeckType={ci_after.get('FieldCharControlDeckType')}")
ROUTES["SaveFieldCharControlDeckType"](make_req("SaveFieldCharControlDeckType", {"FieldCharControlDeckType": 2}))
ci_story = decode_resp("CharInfo", ROUTES["CharInfo"](make_req("CharInfo")))
report(int(ci_story.get("FieldCharControlDeckType") or 0) == 2,
       f"切为 FccdStory(2) 后 CharInfo.FieldCharControlDeckType={ci_story.get('FieldCharControlDeckType')}")
ROUTES["SaveFieldCharControlDeckType"](make_req("SaveFieldCharControlDeckType", {"FieldCharControlDeckType": 0}))
ci_battle = decode_resp("CharInfo", ROUTES["CharInfo"](make_req("CharInfo")))
report(int(ci_battle.get("FieldCharControlDeckType") or 0) == 0,
       f"切回 FccdBattle(0) 后 CharInfo.FieldCharControlDeckType={ci_battle.get('FieldCharControlDeckType')}")

uci = decode_resp("UserContentsInfo", ROUTES["UserContentsInfo"](make_req("UserContentsInfo")))
report(bp_resp.get("HighestTotalBattlePower") == 12345 and up_resp.get("PortraitCostumeId") == 60902
       and uci.get("TotalBattlePower") == 12345 and uci.get("Greeting") == "单机测试签名"
       and uci.get("TitleId") == 101 and uci.get("IsAllPrivate") is True,
       "重启后 UserContentsInfo 保留战力/头像/签名/称号/隐私选项")
mi_sec = decode_resp("MissionInfo", ROUTES["MissionInfo"](make_req("MissionInfo")))
report(any(int(m.get("GroupId") or 0) == 1 and int(m.get("Id") or 0) == 2 and int(m.get("Value") or 0) == 5
           for m in (mi_sec.get("MissionInfo") or [])),
       "重启后 MissionInfo 保留进度")
pi_sec = decode_resp("PresetInfo", ROUTES["PresetInfo"](make_req("PresetInfo")))
slot1 = next((p for p in (pi_sec.get("PresetInfo") or []) if int(p.get("Slot") or 0) == 1), {})
report(slot1.get("PresetName") == "主队改" and len(slot1.get("DeckInfo") or []) == 1,
       f"重启后 PresetInfo slot1={slot1.get('PresetName')}")
ei_sec = decode_resp("EquipInfo", ROUTES["EquipInfo"](make_req("EquipInfo")))
eq1 = next((e for e in (ei_sec.get("EquipInfo") or []) if int(e.get("InvenIndex") or 0) == 777001), {})
report(int(eq1.get("UseChar") or 0) == celia["InvenIndex"] and int(eq1.get("LockFlag") or 0) == 1,
       f"重启后 EquipInfo UseChar={eq1.get('UseChar')} LockFlag={eq1.get('LockFlag')}")
report(any(int(p.get("pack_id") or 0) == 2 for p in world_repo.list_packs(AID)),
       "重启后 pack_state 包含 PackBuy 解锁卡带 2")
celia_revived = roster_repo.get_char(AID, celia["InvenIndex"])
report(celia_revived is not None and int(celia_revived.get("Hp") or 0) >= 208,
       f"重启后 CharAllRevival 满血持久化 Hp={celia_revived.get('Hp') if celia_revived else None}")
pigi = decode_resp("PackInGameInfo", ROUTES["PackInGameInfo"](make_req("PackInGameInfo", {"PackId": 21})))
report(9001 in (pigi.get("ResearchObjectId") or []),
       f"重启后 PackInGameInfo 保留调查对象 ResearchObjectId={pigi.get('ResearchObjectId')}")
report(9002 in world_repo.list_field_objects(AID, 21, "reward"),
       f"重启后 pack_field_object 保留奖励对象 reward={world_repo.list_field_objects(AID, 21, 'reward')}")
pp_restart = decode_resp("PackPreviewInfo", ROUTES["PackPreviewInfo"](make_req("PackPreviewInfo", {"PackId": 4})))
report(pp_restart.get("IsPackEventReward") is True,
       f"重启后卡带 4 PackPreviewInfo.IsPackEventReward={pp_restart.get('IsPackEventReward')}")

print()
if fail:
    print(f"失败 {fail} 项")
    sys.exit(1)
print("发放落库验证通过：所有发放都能持久化，重启不丢。")
shutil.rmtree(tmpdir, ignore_errors=True)
