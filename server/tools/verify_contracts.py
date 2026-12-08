# -*- coding: utf-8 -*-
"""契约驱动兜底 & 声明式 CRUD 引擎隔离验证。

覆盖：
1. `client_contracts.json` 覆盖 699 个协议端点与 23 个声明式 CRUD 路由；
2. `contracts.build_contract_fallback` + `dispatch.envelope`：自动水合 `non_null_submsgs`
   且严禁伪造 RewardDBInfoBundle 假道具，安全回填同类型标量字段；
3. 声明式 CRUD 引擎（WaypointSave/Info、MonsterHuntDeckSave/Info、ColosseumPresetSave/Info、AvatarSave/Info）
   按 Pack/Slot 严格隔离并在模拟重启（重连 SQLite）后 100% 持久化。
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER_DIR = os.path.dirname(HERE)
if SERVER_DIR not in sys.path:
    sys.path.insert(0, SERVER_DIR)

if not os.environ.get("BD2_STATE_DB"):
    TMP_DIR = tempfile.mkdtemp(prefix="bd2-contracts-")
    TMP_DB = os.path.join(TMP_DIR, "bd2.sqlite3")
    SRC_DB = os.path.join(SERVER_DIR, "state", "bd2.sqlite3")
    if os.path.exists(SRC_DB):
        shutil.copyfile(SRC_DB, TMP_DB)
    os.environ["BD2_STATE_DB"] = TMP_DB

import contracts  # noqa: E402
import dispatch  # noqa: E402
import protocol  # noqa: E402
import store  # noqa: E402
from domain import slots  # noqa: E402
from routes import ROUTES, Request, load_routes  # noqa: E402
from store.repos import account_repo  # noqa: E402

load_routes()

fails: list[str] = []


def check(cond: bool, msg: str) -> None:
    print(("  OK  " if cond else "  !!  ") + msg)
    if not cond:
        fails.append(msg)


def make_req(ep: str, key: str, body_dict: dict | None = None) -> Request:
    if body_dict is None:
        raw = b""
    else:
        pb = protocol.encode(ep + "Request", body_dict)
        inner = base64.b64encode(pb)
        cipher = protocol.aes.encrypt(inner, key).encode("ascii")
        raw = cipher
    return Request(method="PUT", path="/" + ep, endpoint=ep, headers={}, body=raw, user={"UserKey": key})


def call_ep(ep: str, key: str, body_dict: dict | None = None) -> dict:
    resp_bytes = dispatch.envelope(ep, make_req(ep, key, body_dict))
    env = json.loads(resp_bytes.decode("utf-8"))
    data = env.get("data") or ""
    if not data:
        return {}
    raw = base64.b64decode(protocol.aes.decrypt(data, key).strip())
    return protocol.decode(ep + "Response", raw)


print("[1] 契约库与路由注册校验")
doc = contracts.contracts_doc()
summary = doc.get("summary") or {}
eps = doc.get("endpoints") or {}
check(summary.get("total_endpoints") == 699 and len(eps) == 699,
      f"client_contracts.json 覆盖全部 {len(eps)}/699 个协议端点")
for need in ("WaypointSave", "MonsterHuntDeckInfo", "MonsterHuntDeckSave",
             "ColosseumPresetInfo", "ColosseumPresetSave", "AvatarInfo", "AvatarSave"):
    check(need in ROUTES, f"声明式路由 {need} 已注册")

print("\n[2] 契约兜底（non_null_submsgs 水合 + 禁伪造奖励 + 标量回填）")
slot1 = slots.create_fresh_slot("契约测试一档", activate=True)
k1 = str(account_repo.get_account_by_id(slot1["id"])["user_key"])

# MercenaryScout 在客户端未判空 RewardInfoBundle，通过真实线级 dispatch.envelope 验证非空且无假道具
ms_resp = call_ep("MercenaryScout", k1, {"Seq": 7})
check("RewardInfoBundle" in ms_resp
      and isinstance(ms_resp["RewardInfoBundle"], dict)
      and not (ms_resp["RewardInfoBundle"].get("ItemInfo") or []),
      f"MercenaryScout 兜底水合空 RewardInfoBundle 且不伪造道具: {ms_resp}")

# 查找任意有 echo_fields 的未实现端点，验证标量字段自动回填
echo_ep = next(
    (name for name, c in eps.items()
     if not c.get("implemented") and name not in dispatch.STATIC_ENDPOINTS
     and (c.get("echo_fields") or []) and name + "Request" in protocol.schema()
     and "Seq" not in (c.get("echo_fields") or [])[:1]),
    None,
)
if echo_ep:
    c_echo = eps[echo_ep]
    ef = next(f for f in c_echo["echo_fields"] if f != "Seq")
    ft = (c_echo.get("req_fields") or {}).get(ef, "int32")
    probe_val = "test" if ft == "string" else True if ft == "bool" else 123
    fb = contracts.build_contract_fallback(echo_ep, {ef: probe_val})
    check(fb.get(ef) == probe_val,
          f"{echo_ep} 契约兜底自动回填共享标量 {ef}={fb.get(ef)}")

print("\n[3] 声明式 CRUD：分包隔离 / 槽位持久化 / 跨存档隔离 / 重启恢复")
# WaypointSave + WaypointInfo（fresh 模式下按 PackId 分包持久化）
wi1_0 = call_ep("WaypointInfo", k1, {"Seq": 1, "PackId": 1})
call_ep("WaypointSave", k1, {"Seq": 2, "PackId": 1, "WaypointId": 101})
call_ep("WaypointSave", k1, {"Seq": 3, "PackId": 1, "WaypointId": 102})
call_ep("WaypointSave", k1, {"Seq": 4, "PackId": 1, "WaypointId": 101})  # 幂等去重
wi1_1 = call_ep("WaypointInfo", k1, {"Seq": 5, "PackId": 1})
wi21_1 = call_ep("WaypointInfo", k1, {"Seq": 6, "PackId": 21})
check((wi1_0.get("WaypointId") or []) == []
      and (wi1_1.get("WaypointId") or []) == [101, 102]
      and (wi21_1.get("WaypointId") or []) == [],
      f"WaypointSave/Info Pack1={wi1_1.get('WaypointId')} Pack21={wi21_1.get('WaypointId') or []}")

# MonsterHuntDeckSave + MonsterHuntDeckInfo (kv_fields)
mh_save = {
    "Seq": 10,
    "MonsterHuntDeckInfo": [{
        "Team": 1,
        "BattlePower": 9999,
        "DeckInfo": [{"CharInvenIndex": 553252080, "Position": 1, "Sequence": 1}],
    }],
    "DeckCostumeSettingInfo": [],
}
call_ep("MonsterHuntDeckSave", k1, mh_save)
mh_info = call_ep("MonsterHuntDeckInfo", k1, {"Seq": 11})
mh_decks = mh_info.get("MonsterHuntDeckInfo") or []
check(len(mh_decks) == 1
      and int(((mh_decks[0].get("DeckInfo") or [{}])[0]).get("CharInvenIndex") or 0) == 553252080,
      f"MonsterHuntDeckSave/Info 回放正确: {mh_decks}")

# ColosseumPresetSave + ColosseumPresetInfo (slot_map)
call_ep("ColosseumPresetSave", k1, {"Seq": 12, "PresetInfo": {"Slot": 2, "PresetName": "魔兽二队"}})
call_ep("ColosseumPresetSave", k1, {"Seq": 13, "PresetInfo": {"Slot": 1, "PresetName": "角斗一队"}})
cp_info = call_ep("ColosseumPresetInfo", k1, {"Seq": 14})
check([(int(p.get("Slot") or 0), p.get("PresetName")) for p in (cp_info.get("PresetInfo") or [])] == [(1, "角斗一队"), (2, "魔兽二队")],
      f"ColosseumPresetSave/Info 按 Slot 排序持久化: {cp_info.get('PresetInfo')}")

# AvatarInfo 默认 non_null AvatarUseInfo + AvatarSave 持久化
av_def = call_ep("AvatarInfo", k1, {"Seq": 15})
check(isinstance(av_def.get("AvatarUseInfo"), dict),
      f"AvatarInfo 未保存时自动水合非空 AvatarUseInfo: {av_def}")
call_ep("AvatarSave", k1, {"Seq": 16, "AvatarUseInfo": {"UseCharId": 10, "UseCostumeId": 101}})
av_saved = call_ep("AvatarInfo", k1, {"Seq": 17})
check(int((av_saved.get("AvatarUseInfo") or {}).get("UseCharId") or 0) == 10,
      f"AvatarSave/Info 持久化 AvatarUseInfo={av_saved.get('AvatarUseInfo')}")

# 模拟服务端重启，重连 SQLite 验证全部持久化存活
store.reset_thread_conn()
mh_after = ((call_ep("MonsterHuntDeckInfo", k1).get("MonsterHuntDeckInfo") or [{}])[0].get("DeckInfo") or [{}])[0]
check((call_ep("WaypointInfo", k1, {"PackId": 1}).get("WaypointId") or []) == [101, 102]
      and int(mh_after.get("CharInvenIndex") or 0) == 553252080
      and len(call_ep("ColosseumPresetInfo", k1).get("PresetInfo") or []) == 2
      and int((call_ep("AvatarInfo", k1).get("AvatarUseInfo") or {}).get("UseCharId") or 0) == 10,
      "模拟重启后声明式 CRUD 数据全部持久化恢复")

# 切换到二号存档槽位，确认完全隔离
slot2 = slots.create_fresh_slot("契约测试二档", activate=True)
k2 = str(account_repo.get_account_by_id(slot2["id"])["user_key"])
check((call_ep("WaypointInfo", k2, {"PackId": 1}).get("WaypointId") or []) == []
      and (call_ep("MonsterHuntDeckInfo", k2).get("MonsterHuntDeckInfo") or []) == []
      and (call_ep("ColosseumPresetInfo", k2).get("PresetInfo") or []) == []
      and int((call_ep("AvatarInfo", k2).get("AvatarUseInfo") or {}).get("UseCharId") or 0) == 0,
      "二号存档槽位与一号槽位声明式 CRUD 数据完全隔离")

if fails:
    print(f"\n契约验证失败 {len(fails)} 项")
    sys.exit(1)
print("\n契约驱动兜底与声明式 CRUD 验证全部通过。")
