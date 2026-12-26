# -*- coding: utf-8 -*-
"""包内（进关卡后）数据：PackInGameInfo / SaveUserPosition / QuestUpdate / QuestClear（薄路由适配层）。"""
from __future__ import annotations

import projectors
from domain import economy as economy_dom
from domain import world_quest as world_dom
from protocol import parse_request
from routes import Request, Response, route

from ._util import account_id_of, parse_req_optional, parse_req_strict, reply


@route("PackInGameInfo")
def pack_in_game_info(req: Request) -> Response:
    r = parse_req_optional("PackInGameInfo", req)
    aid = account_id_of(req)
    pack_id = int(r.get("PackId") or 0) or None
    entry_pack, reward_bundle, active_temps = world_dom.enter_pack(aid, pack_id)
    obj = projectors.project_pack_in_game_info(aid, entry_pack, reward_bundle, active_temps)
    return reply(req, "PackInGameInfo", obj)


@route("SaveUserPosition")
def save_user_position(req: Request) -> Response:
    r = parse_req_strict("SaveUserPosition", req)
    pack_id = int(r.get("PackId") or 0)
    position = str(r.get("PackPosition") or "")
    world_dom.save_position(account_id_of(req), pack_id, position)
    return reply(req, "SaveUserPosition", {})


@route("QuestUpdate")
def quest_update(req: Request) -> Response:
    r = parse_req_strict("QuestUpdate", req)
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
    r = parse_req_strict("QuestClear", req)
    aid = account_id_of(req)
    quest_id = int(r.get("QuestId") or 0)
    pack_id = int(r.get("PackId") or 0)
    quest_opt = int(r.get("QuestOpt") or 0)
    (
        nxt,
        bundle,
        ending_bundle,
        added_temps,
        deleted_temp_invens,
        quest_level_info,
        pack_infos,
        retry_info,
        give_items,
        reputation_infos,
    ) = world_dom.clear_quest(aid, pack_id, quest_id, quest_opt=quest_opt)
    body: dict = {
        "ClearQuestId": quest_id,
        "RewardInfoBundle": bundle,
        "DeckInfo": projectors.project_deck_info(aid)["DeckInfo"],
        "EndingRewardInfoBundle": ending_bundle or economy_dom.empty_bundle(),
        "ImmortalRewardInfoBundle": economy_dom.empty_bundle(),
        "QuestInfo": nxt if nxt else {},
    }
    if give_items:
        body["GiveQuestItem"] = give_items
    if reputation_infos:
        body["ReputationInfo"] = reputation_infos
    if quest_level_info is not None:
        body["QuestLevelInfo"] = quest_level_info
    if pack_infos:
        body["PackInfo"] = pack_infos
    if retry_info is not None:
        body["QuestRetryInfo"] = retry_info
    if added_temps:
        body["CharInfo"] = added_temps
    if deleted_temp_invens:
        body["DeleteCharInvenIndex"] = deleted_temp_invens
    return reply(req, "QuestClear", body)


@route("QuestAccept")
def quest_accept(req: Request) -> Response:
    r = parse_req_strict("QuestAccept", req)
    aid = account_id_of(req)
    pack_id = int(r.get("PackId") or 0)
    quest_id = int(r.get("QuestId") or 0)
    quest_db, added_temps, deck_rows, retry_info, give_items = world_dom.accept_quest(
        aid,
        pack_id,
        quest_id,
        int(r.get("QuestLevel") or 0),
        int(r.get("QuestOpt") or 0),
        is_retry=bool(r.get("IsRetry", False)),
        is_battle_skip=bool(r.get("IsBattleSkip", False)),
    )
    body: dict = {
        "DeckInfo": deck_rows,
        "GiveQuestItem": give_items,
    }
    if quest_db:
        body["QuestInfo"] = quest_db
    if retry_info is not None:
        body["QuestRetryInfo"] = retry_info
    if added_temps:
        body["CharInfo"] = added_temps
    return reply(req, "QuestAccept", body)


@route("QuestGiveUp")
def quest_give_up(req: Request) -> Response:
    r = parse_req_strict("QuestGiveUp", req)
    aid = account_id_of(req)
    qid, deck_rows, deleted_temps, retry_info = world_dom.give_up_quest(
        aid,
        int(r.get("PackId") or 0),
        int(r.get("QuestId") or 0),
    )
    body: dict = {
        "QuestId": qid,
        "DeckInfo": deck_rows,
        "RemoveQuestItem": [],
    }
    if retry_info is not None:
        body["QuestRetryInfo"] = retry_info
    if deleted_temps:
        body["DeleteCharInvenIndex"] = deleted_temps
    return reply(req, "QuestGiveUp", body)


@route("QuestRetryBattleSkipSave")
def quest_retry_battle_skip_save(req: Request) -> Response:
    r = parse_req_strict("QuestRetryBattleSkipSave", req)
    saved = world_dom.save_retry_battle_skip(
        account_id_of(req),
        int(r.get("PackId") or 0),
        bool(r.get("IsBattleSkip")),
    )
    return reply(req, "QuestRetryBattleSkipSave", {"IsBattleSkip": saved})
