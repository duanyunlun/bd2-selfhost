# -*- coding: utf-8 -*-
"""包内（进关卡后）数据：PackInGameInfo / SaveUserPosition / QuestUpdate / QuestClear（薄路由适配层）。"""
from __future__ import annotations

import projectors
from domain import economy as economy_dom
from domain import world_quest as world_dom
from protocol import parse_request
from routes import Request, Response, route

from ._util import account_id_of, key_of, reply


@route("PackInGameInfo")
def pack_in_game_info(req: Request) -> Response:
    try:
        r = parse_request("PackInGameInfo", req.body, key_of(req))
    except Exception:
        r = {}
    aid = account_id_of(req)
    pack_id = int(r.get("PackId") or 0) or None
    entry_pack, reward_bundle, active_temps = world_dom.enter_pack(aid, pack_id)
    obj = projectors.project_pack_in_game_info(aid, entry_pack, reward_bundle, active_temps)
    return reply(req, "PackInGameInfo", obj)


@route("SaveUserPosition")
def save_user_position(req: Request) -> Response:
    try:
        r = parse_request("SaveUserPosition", req.body, key_of(req))
    except Exception:
        r = {}
    pack_id = int(r.get("PackId") or 0)
    position = str(r.get("PackPosition") or "")
    world_dom.save_position(account_id_of(req), pack_id, position)
    return reply(req, "SaveUserPosition", {})


@route("QuestUpdate")
def quest_update(req: Request) -> Response:
    try:
        r = parse_request("QuestUpdate", req.body, key_of(req))
    except Exception:
        r = {}
    pack_id = int(r.get("PackId") or 0)
    quest_id = int(r.get("QuestId") or 0)
    values = [int(v) for v in (r.get("QuestValue") or [])]
    bundle = world_dom.update_quest(account_id_of(req), pack_id, quest_id, values)
    return reply(req, "QuestUpdate", {
        "UpdateQuestId": quest_id,
        "RewardInfoBundle": bundle,
    })


@route("QuestClear")
def quest_clear(req: Request) -> Response:
    try:
        r = parse_request("QuestClear", req.body, key_of(req))
    except Exception:
        r = {}
    aid = account_id_of(req)
    quest_id = int(r.get("QuestId") or 0)
    pack_id = int(r.get("PackId") or 0)
    nxt, bundle, ending_bundle, added_temps, deleted_temp_invens = world_dom.clear_quest(aid, pack_id, quest_id)
    body = {
        "ClearQuestId": quest_id,
        "RewardInfoBundle": bundle,
        "DeckInfo": projectors.project_deck_info(aid)["DeckInfo"],
        "EndingRewardInfoBundle": ending_bundle or economy_dom.empty_bundle(),
        "ImmortalRewardInfoBundle": economy_dom.empty_bundle(),
    }
    if added_temps:
        body["CharInfo"] = added_temps
    if deleted_temp_invens:
        body["DeleteCharInvenIndex"] = deleted_temp_invens
    if nxt:
        body["QuestInfo"] = nxt
    return reply(req, "QuestClear", body)


@route("QuestAccept")
def quest_accept(req: Request) -> Response:
    try:
        r = parse_request("QuestAccept", req.body, key_of(req))
    except Exception:
        r = {}
    aid = account_id_of(req)
    pack_id = int(r.get("PackId") or 0)
    quest_id = int(r.get("QuestId") or 0)
    quest_db, added_temps, deck_rows = world_dom.accept_quest(
        aid,
        pack_id,
        quest_id,
        int(r.get("QuestLevel") or 0),
        int(r.get("QuestOpt") or 0),
    )
    body: dict = {
        "QuestInfo": quest_db,
        "DeckInfo": deck_rows,
        "GiveQuestItem": [],
    }
    if added_temps:
        body["CharInfo"] = added_temps
    return reply(req, "QuestAccept", body)


@route("QuestGiveUp")
def quest_give_up(req: Request) -> Response:
    try:
        r = parse_request("QuestGiveUp", req.body, key_of(req))
    except Exception:
        r = {}
    aid = account_id_of(req)
    qid, deck_rows, deleted_temps = world_dom.give_up_quest(
        aid,
        int(r.get("PackId") or 0),
        int(r.get("QuestId") or 0),
    )
    body: dict = {
        "QuestId": qid,
        "DeckInfo": deck_rows,
        "RemoveQuestItem": [],
    }
    if deleted_temps:
        body["DeleteCharInvenIndex"] = deleted_temps
    return reply(req, "QuestGiveUp", body)


@route("QuestRetryBattleSkipSave")
def quest_retry_battle_skip_save(req: Request) -> Response:
    try:
        r = parse_request("QuestRetryBattleSkipSave", req.body, key_of(req))
    except Exception:
        r = {}
    saved = world_dom.save_retry_battle_skip(
        account_id_of(req),
        int(r.get("PackId") or 0),
        bool(r.get("IsBattleSkip")),
    )
    return reply(req, "QuestRetryBattleSkipSave", {"IsBattleSkip": saved})
