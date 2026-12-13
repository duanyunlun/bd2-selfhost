# -*- coding: utf-8 -*-
"""架构 v2 全链路验证：v1->v2 无损迁移对账 + 多存档隔离 + UnitOfWork 事务 + 投影器闭环。

全部运行在临时副本库与临时 users.json 上，绝对不碰真实存档。
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import sqlite3
import sys
import tempfile

SERVER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIVE_DB = os.path.join(SERVER, "state", "bd2.sqlite3")

tmpdir = tempfile.mkdtemp(prefix="bd2-arch-")
tmpdb = os.path.join(tmpdir, "bd2.sqlite3")
tmp_users = os.path.join(tmpdir, "users.json")
tmp_ops = os.path.join(tmpdir, "live_ops.json")
tmp_cov = os.path.join(tmpdir, "coverage.json")
tmp_srv = os.path.join(tmpdir, "server.json")
tmp_logs = os.path.join(tmpdir, "logs")
tmp_bk = os.path.join(tmpdir, "backups")

os.environ["BD2_STATE_DB"] = tmpdb
os.environ["BD2_USERS_JSON"] = tmp_users
os.environ["BD2_LIVE_OPS_PATH"] = tmp_ops
os.environ["BD2_COVERAGE_PATH"] = tmp_cov
os.environ["BD2_SERVER_CONFIG"] = tmp_srv
os.environ["BD2_LOGS_DIR"] = tmp_logs
os.environ["BD2_BACKUPS_DIR"] = tmp_bk
sys.path.insert(0, SERVER)

from tests.fixtures.sandbox import snapshot_live_db_readonly  # noqa: E402
snapshot_live_db_readonly(tmpdb, LIVE_DB)

import store  # noqa: E402
store.DB_PATH = tmpdb

from state.store import store as user_store  # noqa: E402
user_store.path = tmp_users
user_store.data = {"meta": {"version": 1}, "users": {}, "sessions": {}}

# 迁移前统计真实存档基线（兼容源库已处于 v1 或 v2）
pre_conn = sqlite3.connect(tmpdb)
pre_conn.row_factory = sqlite3.Row
has_meta = pre_conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='meta'").fetchone()
cur_row = pre_conn.execute("SELECT value FROM meta WHERE key='current_account'").fetchone() if has_meta else None
cur_aid = int(cur_row["value"]) if (cur_row and cur_row["value"]) else 0
pre_acct = pre_conn.execute("SELECT * FROM account WHERE id=?", (cur_aid,)).fetchone() if cur_aid else None
if pre_acct is None:
    pre_acct = pre_conn.execute("SELECT * FROM account ORDER BY id LIMIT 1").fetchone()
pre_sv = int(pre_acct["schema_version"]) if (pre_acct and "schema_version" in pre_acct.keys()) else 1
pre_aid = int(pre_acct["id"]) if pre_acct else 1
if pre_sv >= 2:
    pre_chars = int(pre_conn.execute("SELECT COUNT(*) FROM player_char WHERE account_id=?", (pre_aid,)).fetchone()[0])
    pre_cos = int(pre_conn.execute("SELECT COUNT(*) FROM player_costume WHERE account_id=?", (pre_aid,)).fetchone()[0])
    pre_items = int(pre_conn.execute("SELECT COUNT(*) FROM player_item WHERE account_id=?", (pre_aid,)).fetchone()[0])
else:
    def _sec_cnt(name):
        r = pre_conn.execute("SELECT payload FROM section WHERE account_id=? AND name=?", (pre_aid, name)).fetchone()
        return len((json.loads(r["payload"]) if r else {}).get(name) or [])
    pre_chars = _sec_cnt("CharInfo")
    pre_cos = _sec_cnt("CostumeInfo")
    pre_items = _sec_cnt("ItemInfo")
pre_conn.close()

# 启动初始化触发 v1 -> v2 无损迁移
store.init_db(tmpdb)

import admin  # noqa: E402
import context  # noqa: E402
import gamedata  # noqa: E402
import projectors  # noqa: E402
import protocol  # noqa: E402
import starter  # noqa: E402
from domain import economy, slots  # noqa: E402
from routes import Request, ROUTES, load_routes  # noqa: E402
from state.player import player  # noqa: E402
from store.repos import account_repo, economy_repo, roster_repo, world_repo  # noqa: E402
from store.uow import UnitOfWork  # noqa: E402

_actual = store.get_conn().execute("PRAGMA database_list").fetchone()["file"]
if os.path.abspath(_actual) != os.path.abspath(tmpdb):
    print(f"!! 隔离失败: {_actual} != {tmpdb}")
    sys.exit(2)

load_routes()
fail = 0


def check(cond: bool, msg: str) -> None:
    global fail
    print(("  OK  " if cond else "  !!  ") + msg)
    if not cond:
        fail += 1


def make_req(endpoint: str, key: str, payload: dict | None = None) -> Request:
    body = b""
    if payload is not None:
        raw = protocol.encode(endpoint + "Request", payload)
        inner = base64.b64encode(raw).decode("ascii")
        body = protocol.aes.encrypt(inner, key).encode("ascii")
    return Request(method="PUT", path="/" + endpoint, endpoint=endpoint, headers={}, body=body, user={"UserKey": key})


def dec(endpoint: str, key: str, resp) -> dict:
    env = json.loads(resp.body.decode("utf-8"))
    data = env.get("data") or ""
    if not data:
        return {}
    raw = base64.b64decode(protocol.aes.decrypt(data, key).strip())
    return protocol.decode(endpoint + "Response", raw)


print("[1] 实时存档 v1 -> v2 迁移与对账校验")
slot1 = slots.get_active_slot()
check(int(slot1["schema_version"]) == 2, f"Slot#{slot1['slot_no']}(id={slot1['id']}) schema_version={slot1['schema_version']} (期望 2)")
check(int(slot1.get("slot_no") or 0) >= 1 and len(str(slot1.get("slot_name") or "")) > 0,
      f"Active Slot#{slot1['slot_no']}(id={slot1['id']}) 命名='{slot1['slot_name']}', is_protected={slot1['is_protected']}")
s1_chars = len(roster_repo.list_chars(slot1["id"]))
s1_cos = len(roster_repo.list_costumes(slot1["id"]))
s1_items = len(economy_repo.list_items(slot1["id"]))
check(s1_chars == pre_chars and s1_cos == pre_cos and s1_items == pre_items,
      f"实体对账: chars={s1_chars}/{pre_chars}, costumes={s1_cos}/{pre_cos}, items={s1_items}/{pre_items}")

k1 = str(slot1["user_key"])
ci1 = dec("CharInfo", k1, ROUTES["CharInfo"](make_req("CharInfo", k1)))
check(int(ci1.get("FieldCharControlDeckType") or 0) == int(slot1.get("field_char_control_deck_type") or 0),
      f"CharInfo.FieldCharControlDeckType={ci1.get('FieldCharControlDeckType')} 与迁移槽位一致")
pp21 = dec("PackPreviewInfo", k1, ROUTES["PackPreviewInfo"](make_req("PackPreviewInfo", k1, {"PackId": 21})))
check(bool(pp21.get("IsPackEventReward")) == economy_repo.granted(slot1["id"], "pack_entry", 21),
      f"PackPreviewInfo(21).IsPackEventReward={pp21.get('IsPackEventReward')}")

print("\n[2] 多存档槽位生命周期：保护锁 / 新建 / 克隆 / 切换 / 级联删除 / 动态序号重排")
init_accounts = account_repo.list_accounts()
init_count = len(init_accounts)
init_max_owner = max(int(a["owner_index"]) for a in init_accounts)
was_protected = bool(slot1.get("is_protected"))
if not was_protected:
    slots.set_protected(slot1["id"], True)

try:
    slots.reset_slot(slot1["id"])
    check(False, "受保护 Slot 允许了 reset_slot（应拒绝）")
except ValueError:
    check(True, "受保护 Slot 成功拒绝 reset_slot")

try:
    slots.delete_slot(slot1["id"])
    check(False, "受保护/激活 Slot 允许了 delete_slot（应拒绝）")
except ValueError:
    check(True, "受保护/激活 Slot 成功拒绝 delete_slot")

slot2 = slots.create_fresh_slot("全新测试二号档", activate=False)
check(slot2["owner_index"] == init_max_owner + 1
      and slot2["counts"]["characters"] == 5
      and slot2["field_char_control_deck_type"] == 2
      and len(account_repo.list_tutorials(slot2["id"])) == 0,
      f"新建空白槽位 #{slot2['slot_no']}(id={slot2['id']}) owner={slot2['owner_index']} fccd={slot2['field_char_control_deck_type']}")

slot3 = slots.clone_slot(slot1["id"], "主力镜像副本", activate=False)
check(slot3["counts"]["characters"] == s1_chars and slot3["owner_index"] == slot2["owner_index"] + 1,
      f"克隆槽位 #{slot3['slot_no']}(id={slot3['id']}) owner={slot3['owner_index']} chars={slot3['counts']['characters']}")
uci3 = projectors.project_user_contents_info(slot3["id"])
check(int(uci3["OwnerIndex"]) == slot3["owner_index"] and str(uci3["UserId"]) == f"Guest_{slot3['owner_index']}",
      f"克隆槽位 UserContentsInfo 已改写归属 OwnerIndex={uci3['OwnerIndex']} UserId={uci3['UserId']}")

# 在副本上发钱/改名，不能污染主力档 Slot#1
economy.grant_rewards(slot3["id"], [{"Type": 3, "Id": 0, "Count": 8888}], source="clone test")
check(economy_repo.item_count(slot1["id"], 3, 0) != economy_repo.item_count(slot3["id"], 3, 0),
      "克隆槽位修改资产不污染原档")

# 切换到 Slot2，旧 session 失效，LoginUser 返回 Slot2 凭证且不隐式新建额外档
user_store.new_session(user_store.user_for_account(slot1))
sw = slots.switch_slot(slot2["id"])
check(sw["is_active"] and len(user_store.data["sessions"]) == 0,
      f"切换至槽位 #{slot2['slot_no']}(id={slot2['id']}) 成功并清空旧会话")
login_resp = ROUTES["LoginUser"](make_req("LoginUser", protocol.FIXED_KEY))
login_raw = json.loads(login_resp.body.decode("utf-8"))
login_pb = protocol.decode("LoginUserResponse", base64.b64decode(protocol.aes.decrypt(login_raw["data"], protocol.FIXED_KEY).strip()))
check(int(login_pb["UserInfo"]["OwnerIndex"]) == slot2["owner_index"]
      and account_repo.count_accounts() == init_count + 2 and slots.get_active_slot()["id"] == slot2["id"],
      f"LoginUser 返回新档 OwnerIndex={login_pb['UserInfo']['OwnerIndex']}，账号总数仍为 {account_repo.count_accounts()}")

# 切回原档，再建一个位于 slot3 之后的 slot4，删除中间的 slot3 制造 id 断号，验证 slot_no 实时连续重排
slots.switch_slot(slot1["id"])
slot4 = slots.create_fresh_slot("断号重排验证档", activate=False)
slots.delete_slot(slot3["id"])
check(account_repo.get_account_by_id(slot3["id"]) is None
      and len(roster_repo.list_chars(slot3["id"])) == 0,
      f"删除中间槽位 id={slot3['id']} 并级联清理正规子表")
after_del = slots.list_slots()
check(
    [int(s["slot_no"]) for s in after_del] == list(range(1, len(after_del) + 1))
    and int(slot4["id"]) > int(slot3["id"])
    and int(slots.slot_no_for(slot4["id"])) == len(after_del)
    and int(admin.state_summary()["slot"]["slot_no"]) == int(slots.slot_no_for(slot1["id"])),
    f"删档出现主键断号后 slot_no 实时连续重排为 {[s['slot_no'] for s in after_del]} (slot4 id={slot4['id']} -> #{slots.slot_no_for(slot4['id'])})",
)
slots.delete_slot(slot4["id"])
if not was_protected:
    slots.set_protected(slot1["id"], False)

print("\n[3] UnitOfWork 提交 / 整体回滚 / 嵌套 SAVEPOINT 回滚")
dia_before = economy_repo.item_count(slot1["id"], 3, 0)
try:
    with UnitOfWork(slot1["id"]):
        economy.grant_rewards(slot1["id"], [{"Type": 3, "Id": 0, "Count": 500}])
        raise RuntimeError("boom rollback")
except RuntimeError:
    pass
check(economy_repo.item_count(slot1["id"], 3, 0) == dia_before,
      f"异常触发 UnitOfWork 全事务回滚: 钻石保持 {dia_before}")

with UnitOfWork(slot1["id"]):
    economy.grant_rewards(slot1["id"], [{"Type": 3, "Id": 0, "Count": 123}])
    try:
        with UnitOfWork(slot1["id"]):
            economy.grant_rewards(slot1["id"], [{"Type": 3, "Id": 0, "Count": 999}])
            raise RuntimeError("inner rollback")
    except RuntimeError:
        pass
check(economy_repo.item_count(slot1["id"], 3, 0) == dia_before + 123,
      f"嵌套 SAVEPOINT 精准回滚内层 +999、保留外层 +123 -> {economy_repo.item_count(slot1['id'], 3, 0)}")

print("\n[4] GameData & Admin 领域一致化")
stats = gamedata.validate_startup()
check(stats["chars"] > 100 and gamedata.max_level_for_char(80) == 20,
      f"GameData 自检通过: {stats}, Char#80 maxLv=20")
adm_sum = admin.state_summary()
adm_exp = admin.export_state()
check(adm_sum["slot"]["id"] == slot1["id"] and len(adm_exp["characters"]) == s1_chars,
      f"Admin summary & export_state 来自 v2 正规表 (chars={len(adm_exp['characters'])})")

def _is_empty_present_bundle(resp: dict, key: str = "RewardInfoBundle") -> bool:
    b = resp.get(key)
    return key in resp and isinstance(b, dict) and not any(b.values())


print("\n[5] Pack 1 采集掉落 / 料理制作与研发 / Catalyst / 跨卡带 reward_log 隔离")
slots.switch_slot(slot2["id"])
s2_id = slot2["id"]
k2 = str(slots.get_active_slot()["user_key"])

# (0) Proto3 空子消息与官方 QuestUpdate 线级一致性（禁止伪造 0 金币 ItemInfo）
raw_qu = protocol.encode("QuestUpdateResponse", {"UpdateQuestId": 20, "RewardInfoBundle": {}})
check(raw_qu == bytes.fromhex("08141200")
      and protocol.decode("QuestUpdateResponse", raw_qu) == {"UpdateQuestId": 20, "RewardInfoBundle": {}},
      f"QuestUpdateResponse 显式空 RewardInfoBundle 线级字节与官方一致: {raw_qu.hex()}")
qu21_1 = dec("QuestUpdate", k2, ROUTES["QuestUpdate"](make_req("QuestUpdate", k2, {"PackId": 21, "QuestId": 1, "QuestValue": [1]})))
check(int(qu21_1.get("UpdateQuestId") or 0) == 1 and _is_empty_present_bundle(qu21_1),
      f"Pack21 Q1 QuestUpdate 无奖励触发点不弹伪造 0 金币: {qu21_1}")

# (a) 跨卡带 reward_log 隔离: Pack 21 Q2 与 Pack 1 Q2 互不撞键
g0 = economy_repo.item_count(s2_id, 4, 0)
dec("QuestClear", k2, ROUTES["QuestClear"](make_req("QuestClear", k2, {"PackId": 21, "QuestId": 2})))
g1 = economy_repo.item_count(s2_id, 4, 0)
dec("QuestClear", k2, ROUTES["QuestClear"](make_req("QuestClear", k2, {"PackId": 1, "QuestId": 2})))
g2 = economy_repo.item_count(s2_id, 4, 0)
r_repeat = dec("QuestClear", k2, ROUTES["QuestClear"](make_req("QuestClear", k2, {"PackId": 1, "QuestId": 2})))
g3 = economy_repo.item_count(s2_id, 4, 0)
check(g1 > g0 and g2 > g1 and g3 == g2,
      f"跨卡带 QuestClear 互不撞键且同卡带幂等: gold {g0} -> {g1} -> {g2} (repeat={g3})")

# (b) FieldObjectReward Pack 1 obj_id=801
for_resp = dec("FieldObjectReward", k2, ROUTES["FieldObjectReward"](make_req(
    "FieldObjectReward", k2, {"PackId": 1, "FieldObjectGroupId": 1, "FieldObjectId": 801}
)))
for_items = (for_resp.get("RewardInfoBundle") or {}).get("ItemInfo") or []
for_rep = dec("FieldObjectReward", k2, ROUTES["FieldObjectReward"](make_req(
    "FieldObjectReward", k2, {"PackId": 1, "FieldObjectGroupId": 1, "FieldObjectId": 801}
)))
check(any(int(it.get("Type") or 0) == 5 and int(it.get("Count") or 0) > 0 for it in for_items)
      and _is_empty_present_bundle(for_rep),
      f"FieldObjectReward(pack=1,801) 掉落食材 {[(it.get('Id'), it.get('Count')) for it in for_items]}，重复调用幂等且返回空包")

# (c) FieldObjectResearch Pack 1 obj_id=401 (金币) & 901 (配方 302)
g_before_res = economy_repo.item_count(s2_id, 4, 0)
res401 = dec("FieldObjectResearch", k2, ROUTES["FieldObjectResearch"](make_req(
    "FieldObjectResearch", k2, {"PackId": 1, "ObjectId": 401}
)))
res901 = dec("FieldObjectResearch", k2, ROUTES["FieldObjectResearch"](make_req(
    "FieldObjectResearch", k2, {"PackId": 1, "ObjectId": 901}
)))
res901_rep = dec("FieldObjectResearch", k2, ROUTES["FieldObjectResearch"](make_req(
    "FieldObjectResearch", k2, {"PackId": 1, "ObjectId": 901}
)))
g_after_res = economy_repo.item_count(s2_id, 4, 0)
check(g_after_res == g_before_res + 345
      and 302 in economy_repo.list_recipe_ids(s2_id)
      and len(res901_rep.get("RewardItem") or []) == 0,
      f"FieldObjectResearch(401/901) 发放金币(+345)与配方 302，重复返回空")

# (d) Catalyst 邮件 + PackBuy(2) / PackInGameInfo(1) 购买奖励补发 + RecipeInfo + Cooking 101 + CookingResearch 102
cat0 = int(account_repo.get_profile(s2_id).get("catalyst") or 0)
gold0 = economy_repo.item_count(s2_id, 4, 0)
pb2 = dec("PackBuy", k2, ROUTES["PackBuy"](make_req("PackBuy", k2, {"PackId": 2})))
pb2_rep = dec("PackBuy", k2, ROUTES["PackBuy"](make_req("PackBuy", k2, {"PackId": 2})))
cat1 = int(account_repo.get_profile(s2_id).get("catalyst") or 0)
gold1 = economy_repo.item_count(s2_id, 4, 0)
check(cat1 == cat0 + 200 and gold1 == gold0 + 2000
      and economy_repo.item_count(s2_id, 19, 22) == 1
      and _is_empty_present_bundle(pb2_rep),
      f"PackBuy(2) 发放 Catalyst(+200) Gold(+2000) ContentTicket(22)，重复购买幂等且返回空包")

dia0 = economy_repo.item_count(s2_id, 3, 0)
pi1 = dec("PackInGameInfo", k2, ROUTES["PackInGameInfo"](make_req("PackInGameInfo", k2, {"PackId": 1})))
pi1_rep = dec("PackInGameInfo", k2, ROUTES["PackInGameInfo"](make_req("PackInGameInfo", k2, {"PackId": 1})))
cat2 = int(account_repo.get_profile(s2_id).get("catalyst") or 0)
gold2 = economy_repo.item_count(s2_id, 4, 0)
dia1 = economy_repo.item_count(s2_id, 3, 0)
pb1_after = dec("PackBuy", k2, ROUTES["PackBuy"](make_req("PackBuy", k2, {"PackId": 1})))
cat3 = int(account_repo.get_profile(s2_id).get("catalyst") or 0)
check(cat2 == cat1 + 200 and gold2 == gold1 + 2000 and dia1 == dia0 + 150
      and economy_repo.item_count(s2_id, 19, 21) == 1
      and any(int(c.get("Id") or 0) == 10 for c in roster_repo.list_chars(s2_id))
      and any(int(co.get("Id") or 0) == 101 for co in roster_repo.list_costumes(s2_id))
      and any(int(r.get("Type") or 0) == 10 and int(r.get("Id") or 0) == 10010 and int(r.get("Count") or 0) == 1 for r in starter.quest_rewards(1, 11))
      and any(int(r.get("Type") or 0) == 11 and int(r.get("Id") or 0) == 1401 and int(r.get("Count") or 0) == 1 for r in starter.quest_rewards(1, 112))
      and cat3 == cat2 and int((pi1_rep.get("RewardInfoBundle") or {}).get("ItemInfo") is None),
      f"PackInGameInfo(1) 自动解锁拉德尔(Char10/Cos101) + BuyReward + 150钻，Count==0 装备/服装任务奖励归一化通过")

def _deck_char_ids(deck_rows: list[dict]) -> list[int]:
    by_inv = {int(c["InvenIndex"]): int(c.get("Id") or 0) for c in roster_repo.list_chars(s2_id)}
    return [by_inv.get(int(d.get("CharInvenIndex") or 0), 0) for d in sorted(deck_rows, key=lambda x: int(x.get("Sequence") or 0))]

ci_s2 = dec("CharInfo", k2, ROUTES["CharInfo"](make_req("CharInfo", k2)))
check(int(ci_s2.get("FieldCharControlDeckType") or 0) == 2,
      f"空白新档 CharInfo.FieldCharControlDeckType={ci_s2.get('FieldCharControlDeckType')} (应为 FccdStory=2)")

di_pack1 = dec("DeckInfo", k2, ROUTES["DeckInfo"](make_req("DeckInfo", k2)))
ids_after_enter = _deck_char_ids(di_pack1.get("DeckInfo") or [])
check(ids_after_enter == [6010, 6500, 6490, 6480, 6470],
      f"进入 Pack 1 仅解锁拉德尔进名册，DeckInfo 保持原首发 5 人: {ids_after_enter}")

qc_q3 = dec("QuestClear", k2, ROUTES["QuestClear"](make_req("QuestClear", k2, {"PackId": 1, "QuestId": 3})))
ids_after_q3 = _deck_char_ids(qc_q3.get("DeckInfo") or [])
check(ids_after_q3 == [20, 6010, 6500, 6490, 6480],
      f"QuestClear(pack=1,3) 解锁悠丝提亚后自动置入首位并挤出末尾凑数角色: {ids_after_q3}")

economy.grant_rewards(s2_id, [
    {"Type": 12, "Id": 0, "Count": 50},
    {"Type": 5, "Id": 1004, "Count": 5},
    {"Type": 5, "Id": 1013, "Count": 5},
    {"Type": 5, "Id": 1014, "Count": 5},
], source="cook test")
cat_now = int(account_repo.get_profile(s2_id).get("catalyst") or 0)
has_cat_row = any(int(it.get("Type") or 0) == 12 for it in economy_repo.list_items(s2_id))
check(cat_now == cat3 + 50 and not has_cat_row,
      f"Catalyst 仅写入 account_profile.catalyst={cat_now}，player_item 无 Type=12 重复行")

ri = dec("RecipeInfo", k2, ROUTES["RecipeInfo"](make_req("RecipeInfo", k2, {"PackId": 1})))
check(101 in (ri.get("RecipeId") or []) and 302 in (ri.get("RecipeId") or []),
      f"RecipeInfo 返回已解锁配方: {ri.get('RecipeId')}")

justia = next((c for c in roster_repo.list_chars(s2_id) if int(c.get("Id") or 0) == 20), {})
j_inven = int(justia.get("InvenIndex") or 0)
c_1004_before = economy_repo.item_count(s2_id, 5, 1004)
c_1013_before = economy_repo.item_count(s2_id, 5, 1013)
cook_resp = dec("Cooking", k2, ROUTES["Cooking"](make_req(
    "Cooking", k2, {"InvenIndex": j_inven, "RecipeId": 101, "CookingCount": 1}
)))
c_items = cook_resp.get("ItemInfo") or []
check(len(c_items) == 1 and int(c_items[0].get("Id") or 0) == 2002
      and int(c_items[0].get("Count") or 0) == 1
      and int(cook_resp.get("AddTalentExp") or 0) == 1
      and economy_repo.item_count(s2_id, 5, 1004) == c_1004_before - 1
      and economy_repo.item_count(s2_id, 5, 1013) == c_1013_before - 1
      and economy_repo.item_count(s2_id, 5, 2002) >= 1
      and int(account_repo.get_profile(s2_id).get("catalyst") or 0) == cat_now - 1,
      f"Cooking(101) 成功消耗食材与 Catalyst({cat_now}->{cat_now - 1})，产出 {c_items[0]} AddTalentExp={cook_resp.get('AddTalentExp')}")

cr_resp = dec("CookingResearch", k2, ROUTES["CookingResearch"](make_req(
    "CookingResearch", k2, {"InvenIndex": j_inven, "RecipeId": 102}
)))
ri_after = dec("RecipeInfo", k2, ROUTES["RecipeInfo"](make_req("RecipeInfo", k2, {"PackId": 1})))
check(int((cr_resp.get("ItemInfo") or {}).get("Id") or 0) == 2003
      and 102 in (ri_after.get("RecipeId") or [])
      and int(account_repo.get_profile(s2_id).get("catalyst") or 0) == cat_now - 2,
      f"CookingResearch(102) 解锁配方 102 并产出 2003，Catalyst={cat_now - 2}")

qc_q6 = dec("QuestClear", k2, ROUTES["QuestClear"](make_req("QuestClear", k2, {"PackId": 1, "QuestId": 6})))
ids_after_q6 = _deck_char_ids(qc_q6.get("DeckInfo") or [])
check(ids_after_q6 == [20, 6010, 6500, 6490, 6480],
      f"料理任务 QuestClear(pack=1,6) 返回完整 DeckInfo 且保持悠丝提亚首位: {ids_after_q6}")

# 玩家已有 5 名非初始 3★ 自选角色时，剧情解锁新角色与 DeckSave 不覆盖玩家编队
try:
    with UnitOfWork(s2_id):
        custom_b = economy.grant_rewards(s2_id, [
            {"Type": 6, "Id": 30, "Count": 1},
            {"Type": 6, "Id": 40, "Count": 1},
            {"Type": 6, "Id": 50, "Count": 1},
            {"Type": 6, "Id": 60, "Count": 1},
        ], source="custom deck test")
        custom_invens = [int(c["InvenIndex"]) for c in roster_repo.list_chars(s2_id) if int(c.get("Id") or 0) in (10, 20, 30, 40, 50)]
        ds_resp = dec("DeckSave", k2, ROUTES["DeckSave"](make_req("DeckSave", k2, {
            "DeckInfo": [{"CharInvenIndex": inv, "Position": -1, "Sequence": idx + 1} for idx, inv in enumerate(custom_invens)]
        })))
        before_custom = _deck_char_ids(roster_repo.list_deck(s2_id, "battle"))
        c60_inven = int(next(c["InvenIndex"] for c in (custom_b.get("CharInfo") or []) if int(c.get("Id") or 0) == 60))
        from domain import roster as roster_dom
        after_custom = _deck_char_ids(roster_dom.promote_story_chars_to_deck(s2_id, [c60_inven]))
        check(ds_resp == {} and before_custom == after_custom and 60 not in after_custom,
              f"DeckSave 返回空响应且全自选 5 人队不被剧情入队顶掉: {after_custom}")
        raise RuntimeError("revert custom deck probe")
except RuntimeError:
    pass

print("\n[6] Batch 1 全链路配置驱动奖励（战斗 / 物件 / 通关大奖励 / 商店 / 宝箱 / Quiz）")
# BattleEnter -> BattleEnd & QuickBattle
r8_0 = economy_repo.item_count(s2_id, 8, 7)
exp0 = int(account_repo.get_profile(s2_id).get("exp") or 0)
ROUTES["BattleEnter"](make_req("BattleEnter", k2, {"BattleDeck": 1, "BattleMode": 1}))
be_resp = dec("BattleEnd", k2, ROUTES["BattleEnd"](make_req("BattleEnd", k2, {"PackId": 1, "BattleResult": 1})))
r8_1 = economy_repo.item_count(s2_id, 8, 7)
exp1 = int(account_repo.get_profile(s2_id).get("exp") or 0)
qb_resp = dec("QuickBattle", k2, ROUTES["QuickBattle"](make_req("QuickBattle", k2, {"BattleIndex": 1, "BattleCount": 2})))
r8_2 = economy_repo.item_count(s2_id, 8, 7)
check(r8_1 == r8_0 + 2 and exp1 == exp0 + 60 and int(be_resp.get("UserLevelExp") or 0) == 60
      and r8_2 == r8_1 + 4,
      f"BattleEnd(+2 item7, +60 exp) & QuickBattle x2(+4 item7) 正常结算: {r8_0}->{r8_1}->{r8_2}")

# QuestUpdate 物件发奖（FieldQuestObjectTable Id=51 -> Type=5 Id=1004 Count=1）
c1004_qu = economy_repo.item_count(s2_id, 5, 1004)
qu_resp = dec("QuestUpdate", k2, ROUTES["QuestUpdate"](make_req("QuestUpdate", k2, {"PackId": 1, "QuestId": 5, "QuestValue": [51]})))
qu_rep = dec("QuestUpdate", k2, ROUTES["QuestUpdate"](make_req("QuestUpdate", k2, {"PackId": 1, "QuestId": 5, "QuestValue": [51]})))
check(economy_repo.item_count(s2_id, 5, 1004) == c1004_qu + 1
      and len((qu_resp.get("RewardInfoBundle") or {}).get("ItemInfo") or []) >= 1
      and _is_empty_present_bundle(qu_rep),
      "QuestUpdate(51) 发放任务采集物(1004 x1)且重复幂等且返回空包")

# 剧情临时同伴生命周期：QuestTable1.CharGroupId -> CharGroupTable (Q10->Q11 弗雷德10140, Q12->Q13 君特10130)
perm_before_tmp = {int(c["InvenIndex"]) for c in (dec("CharInfo", k2, ROUTES["CharInfo"](make_req("CharInfo", k2))).get("CharInfo") or [])}
qc_q10 = dec("QuestClear", k2, ROUTES["QuestClear"](make_req("QuestClear", k2, {"PackId": 1, "QuestId": 10})))
added_q10 = qc_q10.get("CharInfo") or []
ci_after_q10 = dec("CharInfo", k2, ROUTES["CharInfo"](make_req("CharInfo", k2))).get("CharInfo") or []
pi_after_q10 = dec("PackInGameInfo", k2, ROUTES["PackInGameInfo"](make_req("PackInGameInfo", k2, {"PackId": 1})))
fred = next((c for c in added_q10 if int(c.get("Id") or 0) == 10140), {})
check(len(added_q10) == 1 and int(fred.get("Level") or 0) == 15
      and not (qc_q10.get("DeleteCharInvenIndex") or [])
      and {int(c["InvenIndex"]) for c in ci_after_q10} == perm_before_tmp
      and [int(c.get("Id") or 0) for c in (pi_after_q10.get("CharInfo") or [])] == [10140],
      f"QuestClear(Q10->Q11) 生成临时同伴弗雷德(10140 Lv.{fred.get('Level')})，仅下发于剧情/包内而不污染永久名册")

qc_q12 = dec("QuestClear", k2, ROUTES["QuestClear"](make_req("QuestClear", k2, {"PackId": 1, "QuestId": 12})))
added_q12 = qc_q12.get("CharInfo") or []
gynt = next((c for c in added_q12 if int(c.get("Id") or 0) == 10130), {})
pi_after_q12 = dec("PackInGameInfo", k2, ROUTES["PackInGameInfo"](make_req("PackInGameInfo", k2, {"PackId": 1})))
check([int(c.get("Id") or 0) for c in added_q12] == [10130] and int(gynt.get("Level") or 0) == 15
      and [int(c.get("Id") or 0) for c in (pi_after_q12.get("CharInfo") or [])] == [10140, 10130],
      "QuestClear(Q12->Q13) 增量追加临时同伴君特(10130 Lv.15)并保留弗雷德(10140)")

# 将临时同伴编入战斗队列后通关 Q46（nxt=None），验证退队 DeleteCharInvenIndex 与队列同步剔除
fred_inven = int(fred["InvenIndex"])
gynt_inven = int(gynt["InvenIndex"])
saved_perm_deck = list(roster_repo.list_deck(s2_id, "battle"))
dec("DeckSave", k2, ROUTES["DeckSave"](make_req("DeckSave", k2, {
    "DeckInfo": [{"CharInvenIndex": fred_inven, "Position": -1, "Sequence": 1}]
    + [{**r, "Sequence": i + 2} for i, r in enumerate(saved_perm_deck[:4])]
})))

# QuestClear 终章大奖励 vs 支线任务
dia_end0 = economy_repo.item_count(s2_id, 3, 0)
qc_side = dec("QuestClear", k2, ROUTES["QuestClear"](make_req("QuestClear", k2, {"PackId": 1, "QuestId": 112})))
qc_main = dec("QuestClear", k2, ROUTES["QuestClear"](make_req("QuestClear", k2, {"PackId": 1, "QuestId": 46})))
qc_main_rep = dec("QuestClear", k2, ROUTES["QuestClear"](make_req("QuestClear", k2, {"PackId": 1, "QuestId": 46})))
dia_end1 = economy_repo.item_count(s2_id, 3, 0)
deleted_after_q46 = set(int(x) for x in (qc_main.get("DeleteCharInvenIndex") or []))
deck_invens_after_q46 = [int(d.get("CharInvenIndex") or 0) for d in (qc_main.get("DeckInfo") or [])]
pi_after_q46 = dec("PackInGameInfo", k2, ROUTES["PackInGameInfo"](make_req("PackInGameInfo", k2, {"PackId": 1})))
check(deleted_after_q46 == {fred_inven, gynt_inven}
      and fred_inven not in deck_invens_after_q46 and len(deck_invens_after_q46) == 4
      and not (pi_after_q46.get("CharInfo") or []),
      f"主线终章 Q46 清理临时同伴 DeleteCharInvenIndex={sorted(deleted_after_q46)} 并从 DeckInfo 剔除")
check("EndingRewardInfoBundle" not in qc_side or not (qc_side.get("EndingRewardInfoBundle") or {}).get("ItemInfo"),
      "支线终章 Q112 不触发 EndingRewardInfoBundle")
check(bool((qc_main.get("EndingRewardInfoBundle") or {}).get("ItemInfo"))
      and dia_end1 == dia_end0 + 100
      and not (qc_main_rep.get("EndingRewardInfoBundle") or {}).get("ItemInfo"),
      f"主线终章 Q46 发放 EndingRewardInfoBundle(+100 钻 -> {dia_end1}) 且幂等")

# FieldObjectRewardList & NpcQuizClear
forl = dec("FieldObjectRewardList", k2, ROUTES["FieldObjectRewardList"](make_req(
    "FieldObjectRewardList", k2, {"PackId": 1, "FieldObjectInfo": [{"GroupId": 1, "Id": 803}, {"GroupId": 1, "Id": 804}]}
)))
forl_rep = dec("FieldObjectRewardList", k2, ROUTES["FieldObjectRewardList"](make_req(
    "FieldObjectRewardList", k2, {"PackId": 1, "FieldObjectInfo": [{"GroupId": 1, "Id": 803}, {"GroupId": 1, "Id": 804}]}
)))
check(any(int(it.get("Type") or 0) == 5 for it in ((forl.get("RewardInfoBundle") or {}).get("ItemInfo") or []))
      and _is_empty_present_bundle(forl_rep),
      "FieldObjectRewardList(803,804) 批量掉落食材且重复幂等且返回空包")

nq0 = economy_repo.item_count(s2_id, 8, 2059)
nq_resp = dec("NpcQuizClear", k2, ROUTES["NpcQuizClear"](make_req("NpcQuizClear", k2, {"EventUid": 1, "GroupId": 1, "Id": 1})))
nq_rep = dec("NpcQuizClear", k2, ROUTES["NpcQuizClear"](make_req("NpcQuizClear", k2, {"EventUid": 1, "GroupId": 1, "Id": 1})))
check(economy_repo.item_count(s2_id, 8, 2059) == nq0 + 2
      and _is_empty_present_bundle(nq_rep),
      "NpcQuizClear(1,1) 发放奖励(+2 item 2059)且幂等且返回空包")

# ShopInfo / ShopBuy / ShopSell
si_resp = dec("ShopInfo", k2, ROUTES["ShopInfo"](make_req("ShopInfo", k2)))
gold_sb0 = economy_repo.item_count(s2_id, 4, 0)
cat_sb0 = int(account_repo.get_profile(s2_id).get("catalyst") or 0)
sb_resp = dec("ShopBuy", k2, ROUTES["ShopBuy"](make_req(
    "ShopBuy", k2, {"ShopBuyInfo": [{"ShopId": 1, "ItemInfo": [{"Id": 1, "ItemCount": 2}]}]}
)))
gold_sb1 = economy_repo.item_count(s2_id, 4, 0)
cat_sb1 = int(account_repo.get_profile(s2_id).get("catalyst") or 0)
dish_item = next((it for it in economy_repo.list_items(s2_id) if int(it.get("Type") or 0) == 5 and int(it.get("Id") or 0) == 2002), {})
ss_resp = dec("ShopSell", k2, ROUTES["ShopSell"](make_req(
    "ShopSell", k2, {"ShopId": 1, "ItemInfo": [{"InvenIndex": int(dish_item.get("InvenIndex") or 0), "Id": 2, "ItemCount": 1}]}
)))
gold_sb2 = economy_repo.item_count(s2_id, 4, 0)
check(len(si_resp.get("ShopInfo") or []) >= 30
      and gold_sb1 == gold_sb0 - 100 and cat_sb1 == cat_sb0 + 2
      and gold_sb2 == gold_sb1 + 55,
      f"ShopInfo({len(si_resp.get('ShopInfo') or [])}店) / ShopBuy(-100金,+2特效药) / ShopSell(+55金) 闭环通过")

# UseResourceItem 随机箱 & 自选箱
economy.grant_rewards(s2_id, [{"Type": 9, "Id": 1, "Count": 1}], source="box test", auto_open_boxes=False)
box_row = next((it for it in economy_repo.list_items(s2_id) if int(it.get("Type") or 0) == 9 and int(it.get("Id") or 0) == 1), {})
uri_resp = dec("UseResourceItem", k2, ROUTES["UseResourceItem"](make_req(
    "UseResourceItem", k2, {"InvenIndex": int(box_row.get("InvenIndex") or 0), "UseCount": 1, "SelectValue": 0}
)))
check(economy_repo.item_count(s2_id, 9, 1) == 0
      and any((uri_resp.get("RewardInfoBundle") or {}).get(k) for k in ("ItemInfo", "EquipInfo", "CostumeInfo", "CharInfo", "ItemAutoUpgradeInfo", "ItemAutoExchangeInfo")),
      f"UseResourceItem 开启随机箱(Id=1) 消耗箱子并发放: {uri_resp.get('RewardInfoBundle')}")

sel_box_id = next(
    (int(bid) for bid, br in gamedata._random_box_table().items()
     if int((gamedata.reward_group(int(br.get("RewardGroupId") or 0)) or {}).get("DropType") or 0) == 2),
    0,
)
if sel_box_id:
    economy.grant_rewards(s2_id, [{"Type": 9, "Id": sel_box_id, "Count": 1}], source="select box test")
    sbox = next((it for it in economy_repo.list_items(s2_id) if int(it.get("Type") or 0) == 9 and int(it.get("Id") or 0) == sel_box_id), {})
    uri_sel = dec("UseResourceItem", k2, ROUTES["UseResourceItem"](make_req(
        "UseResourceItem", k2, {"InvenIndex": int(sbox.get("InvenIndex") or 0), "UseCount": 1, "SelectValue": 1}
    )))
    rg_sel = gamedata.reward_group(int(gamedata.random_box_row(sel_box_id)["RewardGroupId"]))
    want_id = int(rg_sel["ItemId"][1])
    bundle_sel = uri_sel.get("RewardInfoBundle") or {}
    got_items = bundle_sel.get("ItemInfo") or []
    got_equips = bundle_sel.get("EquipInfo") or []
    check(any(int(it.get("Id") or 0) == want_id for it in got_items)
          or any(int((eq.get("BaseInfo") or {}).get("Id") or 0) == want_id for eq in got_equips),
          f"UseResourceItem 自选箱(box={sel_box_id}, sel=1) 精准发放目标 Id={want_id}")

print("\n[7] Batch 2 炼金 / 天赋 / 装备制造强化洗练分解 / 角色养成与食物")
economy.grant_rewards(s2_id, [
    {"Type": 6, "Id": 20, "Count": 1},
    {"Type": 12, "Id": 0, "Count": 200},
    {"Type": 4, "Id": 0, "Count": 100000},
    {"Type": 8, "Id": 301, "Count": 20},
    {"Type": 8, "Id": 204, "Count": 20},
    {"Type": 8, "Id": 201, "Count": 20},
    {"Type": 8, "Id": 10, "Count": 50},
    {"Type": 8, "Id": 3, "Count": 10},
    {"Type": 8, "Id": 7, "Count": 5},
    {"Type": 8, "Id": 11, "Count": 5},
    {"Type": 5, "Id": 2002, "Count": 2},
], source="batch2 test")

justia = next((c for c in roster_repo.list_chars(s2_id) if int(c.get("Id") or 0) == 20), {})
j_inven = int(justia.get("InvenIndex") or 0)

# Alchemy & AlchemyBatch
al_resp = dec("Alchemy", k2, ROUTES["Alchemy"](make_req(
    "Alchemy", k2, {"InvenIndex": j_inven, "AlchemyId": 101, "AlchemyCount": 1}
)))
al_items = al_resp.get("ItemInfo") or []
ab_resp = dec("AlchemyBatch", k2, ROUTES["AlchemyBatch"](make_req(
    "AlchemyBatch", k2, {"InvenIndex": j_inven, "AlchemyId": 101, "AlchemyCount": 2}
)))
check(len(al_items) == 1 and int(al_items[0].get("Id") or 0) == 311 and int(al_items[0].get("Count") or 0) == 1
      and economy_repo.item_count(s2_id, 8, 311) == 3,
      f"Alchemy(101) & AlchemyBatch x2 产出 item 311 合计 3 个")

# TalentSkillUse & TalentSkillUpgrade
tsu = dec("TalentSkillUse", k2, ROUTES["TalentSkillUse"](make_req("TalentSkillUse", k2, {"InvenIndex": j_inven})))
ROUTES["TalentSkillUpgrade"](make_req("TalentSkillUpgrade", k2, {"InvenIndex": j_inven}))
j_after_up = roster_repo.get_char(s2_id, j_inven)
check(bool(tsu.get("IsSuccess")) and int(j_after_up.get("TalentLevel") or 1) >= 2,
      f"TalentSkillUse & TalentSkillUpgrade 成功: TalentLevel={j_after_up.get('TalentLevel')}")

# EquipMaking -> EquipUpgrade -> EquipSequenceUpgrade -> EquipSmelting -> EquipOptionReRoll -> EquipBreak
em_resp = dec("EquipMaking", k2, ROUTES["EquipMaking"](make_req(
    "EquipMaking", k2, {"InvenIndex": j_inven, "MakingId": 1, "MakingCount": 1}
)))
made_eq = (em_resp.get("EquipInfo") or [{}])[0]
eq_inven = int(made_eq.get("InvenIndex") or 0)
check(eq_inven > 0 and int((made_eq.get("BaseInfo") or {}).get("Id") or 0) > 0,
      f"EquipMaking(1) 生成装备 Inven={eq_inven} Id={(made_eq.get('BaseInfo') or {}).get('Id')}")

eq_up = dec("EquipSequenceUpgrade", k2, ROUTES["EquipSequenceUpgrade"](make_req(
    "EquipSequenceUpgrade", k2, {"InvenIndex": eq_inven, "UpgradeCount": 30, "UpgradeTargetLevel": 3}
)))
eq_lv3 = (eq_up.get("EquipInfo") or {}).get("BaseInfo") or {}
check(int(eq_lv3.get("Level") or 0) >= 3 and len(eq_lv3.get("SubOption") or []) >= 1,
      f"EquipSequenceUpgrade 升至 Lv={eq_lv3.get('Level')} 并解锁副词条={len(eq_lv3.get('SubOption') or [])}")

sm_resp = dec("EquipSmelting", k2, ROUTES["EquipSmelting"](make_req("EquipSmelting", k2, {"InvenIndex": eq_inven})))
rr_resp = dec("EquipOptionReRoll", k2, ROUTES["EquipOptionReRoll"](make_req(
    "EquipOptionReRoll", k2, {"EquipInvenIndex": eq_inven, "MainOptLock": [], "SubOptLock": []}
)))
rrc_resp = dec("EquipOptionReRollConfirm", k2, ROUTES["EquipOptionReRollConfirm"](make_req(
    "EquipOptionReRollConfirm", k2, {"EquipInvenIndex": eq_inven, "IsConfirm": True}
)))
check(len(sm_resp.get("ResultGrade") or []) >= 3
      and len(rr_resp.get("SubOption") or []) >= 1
      and int(((rrc_resp.get("EquipInfo") or {}).get("InvenIndex")) or 0) == eq_inven,
      f"EquipSmelting({sm_resp.get('ResultGrade')}) & EquipOptionReRoll/Confirm 通过")

dust0 = economy_repo.item_count(s2_id, 8, 10)
eb_resp = dec("EquipBreak", k2, ROUTES["EquipBreak"](make_req("EquipBreak", k2, {"InvenIndex": [eq_inven]})))
dust1 = economy_repo.item_count(s2_id, 8, 10)
check(economy_repo.get_equip(s2_id, eq_inven) is None and dust1 > dust0,
      f"EquipBreak 删除装备并返还精炼粉尘: {dust0}->{dust1}")

# CharLevelUp, CharClassUp, CostumeNodeActivation, EatFood
lv_before = int((roster_repo.get_char(s2_id, j_inven) or {}).get("Level") or 1)
clu = dec("CharLevelUp", k2, ROUTES["CharLevelUp"](make_req(
    "CharLevelUp", k2, {"InvenIndex": j_inven, "HolyWaterInfo": [{"Type": 8, "Id": 7, "Count": 2}]}
)))
lv_after = int(((clu.get("CharInfo") or {}).get("Level")) or 1)
ccu = dec("CharClassUp", k2, ROUTES["CharClassUp"](make_req("CharClassUp", k2, {"InvenIndex": j_inven})))
id_after = int(((ccu.get("CharInfo") or {}).get("Id")) or 0)
j_cos = next((c for c in roster_repo.list_costumes(s2_id) if int(c.get("UseChar") or 0) == j_inven), {})
ROUTES["CostumeNodeActivation"](make_req("CostumeNodeActivation", k2, {
    "CharInvenIndex": j_inven, "CostumeInvenIndex": int(j_cos.get("InvenIndex") or 0), "Id": [1]
}))
cos_after = roster_repo.get_costume(s2_id, int(j_cos.get("InvenIndex") or 0)) or {}
ef_resp = dec("EatFood", k2, ROUTES["EatFood"](make_req(
    "EatFood", k2, {"PackId": 1, "InvenIndex": j_inven, "ItemInfo": [{"Type": 5, "Id": 2002, "Count": 1}]}
)))
check(lv_after > lv_before and id_after == 21
      and 1 in (cos_after.get("PotentialId") or [])
      and len(ef_resp.get("CharInfo") or []) == 1,
      f"CharLevelUp({lv_before}->{lv_after}), CharClassUp(20->{id_after}), CostumeNodeActivation([1]), EatFood 通过")

print("\n[8] Batch 3 任务 / 成就 / 通行证 / 等级奖励 / 派遣领奖")
gm0 = economy_repo.item_count(s2_id, 4, 0)
mc_resp = dec("MissionClear", k2, ROUTES["MissionClear"](make_req(
    "MissionClear", k2, {"GroupType": 0, "GroupId": 1, "Id": 101}
)))
mc_rep = dec("MissionClear", k2, ROUTES["MissionClear"](make_req(
    "MissionClear", k2, {"GroupType": 0, "GroupId": 1, "Id": 101}
)))
gm1 = economy_repo.item_count(s2_id, 4, 0)
check(gm1 == gm0 + 4000 and _is_empty_present_bundle(mc_rep),
      f"MissionClear(1,101) 发放 4000 金币并幂等: {gm0}->{gm1}")

cat_ms0 = int(account_repo.get_profile(s2_id).get("catalyst") or 0)
msr_resp = dec("MissionSectionReward", k2, ROUTES["MissionSectionReward"](make_req(
    "MissionSectionReward", k2, {"GroupType": 0, "Id": 101}
)))
cat_ms1 = int(account_repo.get_profile(s2_id).get("catalyst") or 0)
check(cat_ms1 == cat_ms0 + 70, f"MissionSectionReward(101) 发放 Catalyst(+70): {cat_ms0}->{cat_ms1}")

ROUTES["AchievementUpdate"](make_req("AchievementUpdate", k2, {"GroupId": 1, "AddValue": 500}))
ac_resp = dec("AchievementClear", k2, ROUTES["AchievementClear"](make_req(
    "AchievementClear", k2, {"ClearInfo": [{"GroupId": 1, "Id": [1]}]}
)))
ac_rep = dec("AchievementClear", k2, ROUTES["AchievementClear"](make_req(
    "AchievementClear", k2, {"ClearInfo": [{"GroupId": 1, "Id": [1]}]}
)))
check(int(ac_resp.get("AddExp") or 0) == 3 and int(ac_rep.get("AddExp") or 0) == 0,
      f"AchievementUpdate/Clear 发放 AddExp={ac_resp.get('AddExp')} 并幂等")

dia_pr0 = account_repo.get_profile(s2_id)["free_jewelry"]
pr_resp = dec("PassReward", k2, ROUTES["PassReward"](make_req(
    "PassReward", k2, {"PassId": 1, "Id": 1, "RewardType": 0}
)))
pr_rep = dec("PassReward", k2, ROUTES["PassReward"](make_req(
    "PassReward", k2, {"PassId": 1, "Id": 1, "RewardType": 0}
)))
dia_pr1 = account_repo.get_profile(s2_id)["free_jewelry"]
check(dia_pr1 == dia_pr0 + 50
      and economy_repo.item_count(s2_id, 9, 504013) == 0
      and _is_empty_present_bundle(pr_rep),
      f"PassReward(pass=1, lv=1) 展开箱子 504013 发放+50钻({dia_pr0}->{dia_pr1})并幂等")

dia_ul0 = economy_repo.item_count(s2_id, 3, 0)
ulr_resp = dec("UserLevelReward", k2, ROUTES["UserLevelReward"](make_req("UserLevelReward", k2, {"Id": [1]})))
ulr_rep = dec("UserLevelReward", k2, ROUTES["UserLevelReward"](make_req("UserLevelReward", k2, {"Id": [1]})))
dia_ul1 = economy_repo.item_count(s2_id, 3, 0)
check(dia_ul1 == dia_ul0 + 100 and _is_empty_present_bundle(ulr_rep),
      f"UserLevelReward([1]) 发放 100 钻并幂等: {dia_ul0}->{dia_ul1}")

hd_resp = dec("HuntDispatch", k2, ROUTES["HuntDispatch"](make_req(
    "HuntDispatch", k2, {"HuntDispatchGroupId": 1, "HuntDispatchId": 1, "Count": 1}
)))
dr_resp = dec("DispatchReward", k2, ROUTES["DispatchReward"](make_req("DispatchReward", k2, {"DispatchId": [1]})))
check(len((hd_resp.get("RewardInfoBundle") or {}).get("ItemInfo") or []) >= 1
      and len(dr_resp.get("ItemInfo") or []) >= 1,
      f"HuntDispatch & DispatchReward 正常发奖: hd={len((hd_resp.get('RewardInfoBundle') or {}).get('ItemInfo') or [])}, dr={len(dr_resp.get('ItemInfo') or [])}")

slots.switch_slot(slot1["id"])

print()
if fail:
    print(f"架构验证失败 {fail} 项")
    sys.exit(1)
print("架构 v2 全链路验证通过：v1->v2 无损迁移、多存档隔离、UoW 事务与核心域闭环正常。")
shutil.rmtree(tmpdir, ignore_errors=True)
