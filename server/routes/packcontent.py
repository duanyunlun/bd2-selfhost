# -*- coding: utf-8 -*-
"""按"当前卡带"生成的内容类接口（避免模板跨包污染）。

真机实例：pack21 的 `MonsterInfo` 回了模板里的 FieldMonster id（模板来自别的包），
客户端用当前包 `FieldMonsterTable` 查不到 → `DataNotFoundException` → 崩溃。

原则：内容按包变化且我们无法完整推导的接口，**宁可回空列表**，也不回别的包的 id。
"""
from __future__ import annotations

import packdata
import rewards
import starter
from protocol import parse_request
from routes import Request, Response, route
from state.player import player

from ._util import key_of, reply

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
    """卡带传送点。

    **必须用请求里的 PackId**，不能用"当前卡带"：客户端从首页点别的卡带时
    会带 PackId=1，若回当前卡带(21)的路点 id，客户端在目标卡带的
    FieldWaypointTable 里查不到 → NullReferenceException（PackManager.Enter）。
    """
    try:
        r = parse_request("WaypointInfo", req.body, key_of(req))
    except Exception:
        r = {}
    pack = int(r.get("PackId") or 0) or packdata.current_pack()
    ids = sorted(packdata.valid_ids(pack, "FieldWaypointTable", "Id"))
    return reply(req, "WaypointInfo", {"WaypointId": ids})


@route("HuntingGroundInfo")
def hunting_ground_info(req: Request) -> Response:
    """单数：指定卡带的狩猎场当前状态（同样必须按请求 PackId 取表）。"""
    try:
        r = parse_request("HuntingGroundInfo", req.body, key_of(req))
    except Exception:
        r = {}
    pack = int(r.get("PackId") or 0) or packdata.current_pack()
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
    """狩猎场列表（请求带的是 **PackId 列表**）。

    客户端进卡带时的统一流程里会先拉这个列表来填充"当前狩猎场"状态；
    如果回空，`HuntingGroundDBInfo` 是 null，随后 `PackManager.Enter` 里
    `get_CurrentId()` 直接 NullReferenceException。
    所以：对每个**存在 HuntingGroundTable 的卡带**都要回一条有效记录。
    """
    try:
        r = parse_request("HuntingGroundInfoList", req.body, key_of(req))
    except Exception:
        r = {}
    packs = [int(x) for x in (r.get("PackId") or []) if int(x)]
    if not packs:
        packs = [packdata.current_pack()]

    out = []
    for pack in packs:
        rows = packdata.table_rows(pack, "HuntingGroundTable")
        if not rows:
            continue
        # 按 Id 排序，取最小 Id 作为"当前"（未推进时就是第一个）
        rows = sorted(rows, key=lambda d: int(d.get("Id") or 0))
        cur_row = rows[0]
        cur_id = int(cur_row.get("Id") or 0)
        max_id = int(rows[-1].get("Id") or 0)
        monsters = []
        for mid in (cur_row.get("MonsterId") or []):
            monsters.append({"MonsterId": int(mid), "ActiveFlag": False})
        boss = int(cur_row.get("BossId") or 0)
        if boss:
            monsters.append({"MonsterId": boss, "ActiveFlag": False})
        out.append({
            "CurrentId": cur_id,
            "HighestId": max_id,
            "PackId": pack,
            "MonsterInfo": monsters,
            "IsAuto": False,
        })
    print(f"[HuntingGroundInfoList] packs={packs} -> {len(out)} 条 "
          f"{[(o['PackId'], o['CurrentId']) for o in out]}")
    return reply(req, "HuntingGroundInfoList", {"HuntingGroundInfo": out})


@route("FieldObjectReward")
def field_object_reward(req: Request) -> Response:
    """记录场景拾取奖励对象 Id 到对应卡带状态并落库。"""
    from . import packgame
    try:
        r = parse_request("FieldObjectReward", req.body, key_of(req))
    except Exception:
        r = {}
    pack = int(r.get("PackId") or 0) or packdata.current_pack()
    obj_id = int(r.get("FieldObjectId") or 0)
    if obj_id:
        st = packgame._state(pack)
        got = st.setdefault("FieldRewardObtainIds", [])
        if obj_id not in got:
            got.append(obj_id)
            player.mark_dirty(packgame.SECTION)
    return reply(req, "FieldObjectReward", {"RewardInfoBundle": rewards.empty_bundle()})


@route("FieldObjectResearch")
def field_object_research(req: Request) -> Response:
    """记录场景调查对象 Id 到对应卡带的 ResearchObjectId 并落库。"""
    from . import packgame
    try:
        r = parse_request("FieldObjectResearch", req.body, key_of(req))
    except Exception:
        r = {}
    pack = int(r.get("PackId") or 0) or packdata.current_pack()
    obj_id = int(r.get("ObjectId") or 0)
    seq = int(r.get("Seq") or 0)
    if obj_id:
        st = packgame._state(pack)
        res = st.setdefault("ResearchObjectId", [])
        if obj_id not in res:
            res.append(obj_id)
            player.mark_dirty(packgame.SECTION)
    return reply(req, "FieldObjectResearch", {"Seq": seq, "RewardItem": []})


@route("FieldMonsterEvent")
def field_monster_event(req: Request) -> Response:
    return reply(req, "FieldMonsterEvent", {})


@route("PackPreviewInfo")
def pack_preview_info(req: Request) -> Response:
    """卡带预览：客户端点首页卡带卡片/STEP 任务时会调它。

    官方响应（抓包 entry 606, pc=104）包含 QuestInfo 列表与 IsPackEventReward：
    - QuestInfo 不能为空列表，否则客户端建不出预览 → CLIENT_LOGIC_ERROR/NET_COMMON_EX。
    - IsPackEventReward 表示是否已领取该卡带首次进入奖励（150 钻），未传（默认 false）会
      导致客户端每次进入该卡带都误在 LoadingUI 右下角提示"已发放初次进入奖励"。
    """
    from store import repo  # noqa
    try:
        r = parse_request("PackPreviewInfo", req.body, key_of(req))
    except Exception:
        r = {}
    pack_id = int(r.get("PackId") or 0) or 1
    quests = starter.pack_quests(pack_id)
    already = bool(repo.granted(player.account_id, "pack_entry", pack_id))
    return reply(req, "PackPreviewInfo", {"QuestInfo": quests, "IsPackEventReward": already})



