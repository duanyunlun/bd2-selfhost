# -*- coding: utf-8 -*-
"""按"当前卡带"生成的内容类接口（避免模板跨包污染）。

真机实例：pack21 的 `MonsterInfo` 回了模板里的 FieldMonster id（模板来自别的包），
客户端用当前包 `FieldMonsterTable` 查不到 → `DataNotFoundException` → 崩溃。

原则：内容按包变化且我们无法完整推导的接口，**宁可回空列表**，也不回别的包的 id。
"""
from __future__ import annotations

import packdata
from routes import Request, Response, route

from ._util import reply

# 这些接口的模板都来自某个特定包，内容按包变化；先用"空/按表"策略
PACK_SCOPED = ("WaypointInfo", "HuntingGroundInfoList",
               "FieldObjectReward", "FieldMonsterEvent", "PackPreviewInfo")


@route("MonsterInfo")
def monster_info(req: Request) -> Response:
    """当前包的野外怪物：从 pack<pack>/FieldMonsterTable 生成。"""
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
    print(f"[MonsterInfo] pack={pack} -> {len(out)} 只 "
          f"{[m['MonsterId'] for m in out][:10]}")
    return reply(req, "MonsterInfo", {"MonsterInfo": out})


@route("ActiveMap")
def active_map(req: Request) -> Response:
    """**写接口**：客户端上报某张图的格子激活状态，服务端按 MapId upsert。

    ActiveMapResponse 没有字段，客户端只看 errorType；重点是别丢上报数据，
    否则下次 PackInGameInfo 里该图没有 MapActiveInfo，进场流程会卡在加载幕布。
    """
    from protocol import parse_request
    from state.player import player

    from . import packgame
    from ._util import key_of

    try:
        r = parse_request("ActiveMap", req.body, key_of(req))
    except Exception:
        r = {}
    pack = int(r.get("PackId") or 0) or packdata.current_pack()
    map_id = int(r.get("MapId") or 0)
    info = [str(x) for x in (r.get("ActiveInfo") or [])]
    if map_id:
        obj = packgame._state(pack)
        rows = obj.setdefault("MapActiveInfo", [])
        exist = next((x for x in rows if int(x.get("MapId") or 0) == map_id), None)
        if exist is not None:
            exist["ActiveInfo"] = info
            action = "update"
        else:
            rows.append({"MapId": map_id, "ActiveInfo": info})
            action = "add"
        player.mark_dirty(packgame.SECTION)
        print(f"[ActiveMap] pack={pack} map={map_id} cells={len(info)} ({action}) "
              f"total_maps={[x.get('MapId') for x in rows]}")
    return reply(req, "ActiveMap", {})


@route("WaypointInfo")
def waypoint_info(req: Request) -> Response:
    """当前包的传送点（万一没有表就空列表）。"""
    pack = packdata.current_pack()
    ids = sorted(packdata.valid_ids(pack, "FieldWaypointTable", "Id"))
    return reply(req, "WaypointInfo", {"WaypointId": ids})


@route("HuntingGroundInfo")
def hunting_ground_info(req: Request) -> Response:
    """单数：当前包的狩猎场当前状态。prologue(pack21) 没有狩猎场 → 空怪 + PackId=21。"""
    pack = packdata.current_pack()
    rows = packdata.table_rows(pack, "HuntingGroundTable")
    monsters = []
    if rows:
        cur = int(rows[0].get("Id") or 0)
        obj = {"CurrentId": cur, "HighestId": cur, "MonsterInfo": [], "PackId": pack}
    else:
        obj = {"CurrentId": 0, "HighestId": 0, "MonsterInfo": [], "PackId": pack}
    print(f"[HuntingGroundInfo] pack={pack} monsters={len(monsters)} current={obj['CurrentId']}")
    return reply(req, "HuntingGroundInfo", {"HuntingGroundInfo": obj})


@route("HuntingGroundInfoList")
def hunting_ground_info_list(req: Request) -> Response:
    return reply(req, "HuntingGroundInfoList", {"HuntingGroundInfo": []})


@route("FieldObjectReward")
def field_object_reward(req: Request) -> Response:
    return reply(req, "FieldObjectReward", {})


@route("FieldMonsterEvent")
def field_monster_event(req: Request) -> Response:
    return reply(req, "FieldMonsterEvent", {})


@route("PackPreviewInfo")
def pack_preview_info(req: Request) -> Response:
    """官方响应（抓包 entry 606, pc=104）：只有 QuestInfo 列表。"""
    return reply(req, "PackPreviewInfo", {"QuestInfo": []})



