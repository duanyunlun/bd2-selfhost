# -*- coding: utf-8 -*-
"""按"当前卡带"生成的内容与探索接口（薄路由适配层）。"""
from __future__ import annotations

import packdata
import projectors
from domain import economy as economy_dom
from domain import mission_battle as mb_dom
from domain import world_quest as world_dom
from protocol import parse_request
from routes import Request, Response, route

from ._util import account_id_of, key_of, reply

PACK_SCOPED = ("WaypointInfo", "HuntingGroundInfoList",
               "FieldObjectReward", "FieldObjectRewardList", "FieldMonsterEvent", "PackPreviewInfo")


@route("MonsterInfo")
def monster_info(req: Request) -> Response:
    pack = packdata.current_pack()
    rows = packdata.table_rows(pack, "FieldMonsterTable")
    out = []
    for r in rows:
        battle_deck = r.get("BattleDeckId")
        if isinstance(battle_deck, list):
            battle_deck = battle_deck[0] if battle_deck else 0
        out.append({
            "MonsterId": int(r.get("Id") or 0),
            "BattleDeck": int(battle_deck or 0),
            "ActiveFlag": False,
        })
    print(f"[MonsterInfo] pack={pack} -> {len(out)} 只 {[m['MonsterId'] for m in out][:10]}")
    return reply(req, "MonsterInfo", {"MonsterInfo": out})


@route("ActiveMap")
def active_map(req: Request) -> Response:
    try:
        r = parse_request("ActiveMap", req.body, key_of(req))
    except Exception:
        r = {}
    pack = int(r.get("PackId") or 0) or packdata.current_pack()
    map_id = int(r.get("MapId") or 0)
    info = [str(x) for x in (r.get("ActiveInfo") or [])]
    world_dom.update_active_map(account_id_of(req), pack, map_id, info)
    return reply(req, "ActiveMap", {})


@route("WaypointInfo")
def waypoint_info(req: Request) -> Response:
    try:
        r = parse_request("WaypointInfo", req.body, key_of(req))
    except Exception:
        r = {}
    pack = int(r.get("PackId") or 0) or packdata.current_pack()
    ids = world_dom.waypoint_ids(account_id_of(req), pack)
    return reply(req, "WaypointInfo", {"WaypointId": ids})


@route("WaypointSave")
def waypoint_save(req: Request) -> Response:
    try:
        r = parse_request("WaypointSave", req.body, key_of(req))
    except Exception:
        r = {}
    pack = int(r.get("PackId") or 0) or packdata.current_pack()
    world_dom.waypoint_save(account_id_of(req), pack, int(r.get("WaypointId") or 0))
    return reply(req, "WaypointSave", {})


@route("WaypointUse")
def waypoint_use(req: Request) -> Response:
    try:
        r = parse_request("WaypointUse", req.body, key_of(req))
    except Exception:
        r = {}
    pack = int(r.get("PackId") or 0) or packdata.current_pack()
    world_dom.waypoint_use(
        account_id_of(req),
        pack,
        int(r.get("StartWaypointId") or 0),
        int(r.get("EndWaypointId") or 0),
    )
    return reply(req, "WaypointUse", {})


@route("HuntingGroundInfo")
def hunting_ground_info(req: Request) -> Response:
    try:
        r = parse_request("HuntingGroundInfo", req.body, key_of(req))
    except Exception:
        r = {}
    pack = int(r.get("PackId") or 0) or packdata.current_pack()
    aid = account_id_of(req)
    obj = world_dom.get_hunting_ground_state(aid, pack) or {
        "CurrentId": 0, "HighestId": 0, "MonsterInfo": [], "PackId": pack,
    }
    print(f"[HuntingGroundInfo] pack={pack} current={obj['CurrentId']}")
    return reply(req, "HuntingGroundInfo", {"HuntingGroundInfo": obj})


@route("HuntingGroundInfoList")
def hunting_ground_info_list(req: Request) -> Response:
    try:
        r = parse_request("HuntingGroundInfoList", req.body, key_of(req))
    except Exception:
        r = {}
    packs = [int(x) for x in (r.get("PackId") or []) if int(x)]
    if not packs:
        packs = [packdata.current_pack()]
    aid = account_id_of(req)
    out = []
    for pack in packs:
        st = world_dom.get_hunting_ground_state(aid, pack)
        if st:
            out.append(st)
    print(f"[HuntingGroundInfoList] packs={packs} -> {len(out)} 条 {[(o['PackId'], o['CurrentId']) for o in out]}")
    return reply(req, "HuntingGroundInfoList", {"HuntingGroundInfo": out})


@route("HuntingGroundEnter")
def hunting_ground_enter(req: Request) -> Response:
    try:
        r = parse_request("HuntingGroundEnter", req.body, key_of(req))
    except Exception:
        r = {}
    pack = int(r.get("PackId") or 0) or packdata.current_pack()
    monsters = world_dom.enter_hunting_ground(
        account_id_of(req),
        pack,
        int(r.get("HuntingGroundId") or 0),
        bool(r.get("IsAuto", False)),
    )
    return reply(req, "HuntingGroundEnter", {"MonsterInfo": monsters})


@route("Overwhelm")
def overwhelm(req: Request) -> Response:
    try:
        r = parse_request("Overwhelm", req.body, key_of(req))
    except Exception:
        r = {}
    res = world_dom.overwhelm(
        account_id_of(req),
        list(r.get("MonsterInfo") or []),
        list(r.get("QuestInfo") or []),
    )
    res.setdefault("RewardBundle", economy_dom.empty_bundle())
    return reply(req, "Overwhelm", res)


@route("FieldObjectInfo")
def field_object_info(req: Request) -> Response:
    try:
        r = parse_request("FieldObjectInfo", req.body, key_of(req))
    except Exception:
        r = {}
    pack = int(r.get("PackId") or 0) or packdata.current_pack()
    return reply(req, "FieldObjectInfo", world_dom.field_object_info(account_id_of(req), pack))


@route("PackDetailInfo")
def pack_detail_info(req: Request) -> Response:
    try:
        r = parse_request("PackDetailInfo", req.body, key_of(req))
    except Exception:
        r = {}
    pack = int(r.get("PackId") or 0) or packdata.current_pack()
    return reply(req, "PackDetailInfo", world_dom.pack_detail_info(account_id_of(req), pack))


@route("PackSubQuestClearInfo")
def pack_sub_quest_clear_info(req: Request) -> Response:
    try:
        r = parse_request("PackSubQuestClearInfo", req.body, key_of(req))
    except Exception:
        r = {}
    raw_packs = r.get("PackId")
    if isinstance(raw_packs, list):
        packs = [int(x) for x in raw_packs if int(x)]
    elif raw_packs:
        packs = [int(raw_packs)]
    else:
        packs = [packdata.current_pack()]
    aid = account_id_of(req)
    clears: list[dict] = []
    for pack in packs:
        clears.extend(world_dom.list_sub_quest_clears(aid, pack))
    return reply(req, "PackSubQuestClearInfo", {
        "SubQuestClearInfo": clears,
    })


@route("TodayQuestInfo")
def today_quest_info(req: Request) -> Response:
    return reply(req, "TodayQuestInfo", world_dom.today_quest_info(account_id_of(req)))


@route("InnOpen")
def inn_open(req: Request) -> Response:
    aid = account_id_of(req)
    state = world_dom.inn_open(aid, world_dom.current_pack(aid))
    return reply(req, "InnOpen", {"ReputationState": state})


@route("ReputationInfo")
def reputation_info(req: Request) -> Response:
    return reply(req, "ReputationInfo", {"ReputationInfo": world_dom.list_reputation(account_id_of(req))})


@route("ShopReputationInfo")
def shop_reputation_info(req: Request) -> Response:
    try:
        r = parse_request("ShopReputationInfo", req.body, key_of(req))
    except Exception:
        r = {}
    pack = int(r.get("PackId") or 0) or packdata.current_pack()
    return reply(req, "ShopReputationInfo", {
        "ReputationState": world_dom.pack_reputation_state(account_id_of(req), pack),
    })


@route("FieldObjectReward")
def field_object_reward(req: Request) -> Response:
    try:
        r = parse_request("FieldObjectReward", req.body, key_of(req))
    except Exception:
        r = {}
    pack = int(r.get("PackId") or 0) or packdata.current_pack()
    obj_id = int(r.get("FieldObjectId") or 0)
    group_id = int(r.get("FieldObjectGroupId") or 0)
    bundle = world_dom.record_field_object_reward(account_id_of(req), pack, obj_id, group_id)
    return reply(req, "FieldObjectReward", {"RewardInfoBundle": bundle})


@route("FieldObjectResearch")
def field_object_research(req: Request) -> Response:
    try:
        r = parse_request("FieldObjectResearch", req.body, key_of(req))
    except Exception:
        r = {}
    pack = int(r.get("PackId") or 0) or packdata.current_pack()
    obj_id = int(r.get("ObjectId") or 0)
    seq = int(r.get("Seq") or 0)
    items = world_dom.record_field_object_research(account_id_of(req), pack, obj_id)
    return reply(req, "FieldObjectResearch", {"Seq": seq, "RewardItem": items})


@route("FieldObjectRewardList")
def field_object_reward_list(req: Request) -> Response:
    try:
        r = parse_request("FieldObjectRewardList", req.body, key_of(req))
    except Exception:
        r = {}
    pack = int(r.get("PackId") or 0) or packdata.current_pack()
    objs = list(r.get("FieldObjectInfo") or [])
    bundle = world_dom.record_field_object_reward_list(account_id_of(req), pack, objs)
    return reply(req, "FieldObjectRewardList", {"RewardInfoBundle": bundle})


@route("FieldMonsterReward")
def field_monster_reward(req: Request) -> Response:
    items = world_dom.field_monster_reward(account_id_of(req), packdata.current_pack())
    return reply(req, "FieldMonsterReward", {"ItemInfo": items, "EquipInfo": []})


@route("FieldMonsterEvent")
def field_monster_event(req: Request) -> Response:
    try:
        r = parse_request("FieldMonsterEvent", req.body, key_of(req))
    except Exception:
        r = {}
    monster_id = int(r.get("MonsterId") or 0)
    is_dash = bool(r.get("IsDash"))
    items = world_dom.field_monster_reward(account_id_of(req), packdata.current_pack(), monster_id) if (is_dash and monster_id) else []
    return reply(req, "FieldMonsterEvent", {"ItemInfo": items, "EquipInfo": []})


@route("NpcQuizClear")
def npc_quiz_clear(req: Request) -> Response:
    try:
        r = parse_request("NpcQuizClear", req.body, key_of(req))
    except Exception:
        r = {}
    bundle, clear_info = world_dom.clear_npc_quiz(
        account_id_of(req),
        int(r.get("EventUid") or 0),
        int(r.get("GroupId") or 0),
        int(r.get("Id") or 0),
    )
    return reply(req, "NpcQuizClear", {"RewardInfoBundle": bundle, "ClearInfo": clear_info})


@route("PackPreviewInfo")
def pack_preview_info(req: Request) -> Response:
    try:
        r = parse_request("PackPreviewInfo", req.body, key_of(req))
    except Exception:
        r = {}
    pack_id = int(r.get("PackId") or 0) or 1
    return reply(req, "PackPreviewInfo", projectors.project_pack_preview_info(account_id_of(req), pack_id))


@route("HuntDispatch", "HuntDispatchEnd")
def hunt_dispatch(req: Request) -> Response:
    ep = req.endpoint
    try:
        r = parse_request(ep, req.body, key_of(req))
    except Exception:
        r = {}
    bundle = mb_dom.hunt_dispatch(account_id_of(req), [{
        "HuntDispatchGroupId": int(r.get("HuntDispatchGroupId") or 0),
        "HuntDispatchId": int(r.get("HuntDispatchId") or 0),
        "Count": int(r.get("Count") or 1),
    }])
    return reply(req, ep, {"RewardInfoBundle": bundle})


@route("HuntDispatchMulti")
def hunt_dispatch_multi(req: Request) -> Response:
    try:
        r = parse_request("HuntDispatchMulti", req.body, key_of(req))
    except Exception:
        r = {}
    bundle = mb_dom.hunt_dispatch(account_id_of(req), list(r.get("DispatchInfo") or []))
    return reply(req, "HuntDispatchMulti", {"RewardInfoBundle": bundle})


@route("DispatchReward")
def dispatch_reward(req: Request) -> Response:
    try:
        r = parse_request("DispatchReward", req.body, key_of(req))
    except Exception:
        r = {}
    items = mb_dom.claim_dispatch_rewards(account_id_of(req), [int(x) for x in (r.get("DispatchId") or []) if int(x)])
    return reply(req, "DispatchReward", {"ItemInfo": items})
