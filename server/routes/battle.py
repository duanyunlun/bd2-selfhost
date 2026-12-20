# -*- coding: utf-8 -*-
"""战斗链路：BattleEnter / BattleStart / BattleEnd（薄路由适配层）。"""
from __future__ import annotations

import packdata
from domain import mission_battle as mb_dom
from protocol import parse_request
from routes import Request, Response, route

from ._util import account_id_of, key_of, parse_req_optional, reply


def _req(endpoint: str, req: Request) -> dict:
    return parse_req_optional(endpoint, req)


@route("BattleEnter")
def battle_enter(req: Request) -> Response:
    res = mb_dom.battle_enter(account_id_of(req), _req("BattleEnter", req))
    res.setdefault("EventScheduleInfo", {})
    return reply(req, "BattleEnter", res)


@route("BattleStart")
def battle_start(req: Request) -> Response:
    return reply(req, "BattleStart", mb_dom.battle_start(account_id_of(req), _req("BattleStart", req)))


@route("BattlePhaseChange")
def battle_phase_change(req: Request) -> Response:
    return reply(req, "BattlePhaseChange", mb_dom.battle_phase_change(account_id_of(req)))


@route("BattleRetry")
def battle_retry(req: Request) -> Response:
    return reply(req, "BattleRetry", mb_dom.battle_retry(account_id_of(req), _req("BattleRetry", req)))


@route("BattleRetryPreviousTurn")
def battle_retry_previous_turn(req: Request) -> Response:
    return reply(req, "BattleRetryPreviousTurn", mb_dom.battle_retry_previous_turn(account_id_of(req), _req("BattleRetryPreviousTurn", req)))


@route("BattleGiveUp")
def battle_give_up(req: Request) -> Response:
    return reply(req, "BattleGiveUp", mb_dom.battle_give_up(account_id_of(req)))


@route("BattleEnd")
def battle_end(req: Request) -> Response:
    from domain import economy as economy_dom
    r = _req("BattleEnd", req)
    if "PackId" in r:
        r["PackId"] = int(r.get("PackId") or 0) or packdata.current_pack()
    res = mb_dom.battle_end(account_id_of(req), r)
    res.setdefault("RewardBundle", economy_dom.empty_bundle())
    res.setdefault("BonusRewardBundle", economy_dom.empty_bundle())
    res.setdefault("MonsterHuntRewardBundle", economy_dom.empty_bundle())
    res.setdefault("MonsterHuntDailyRewardBundle", economy_dom.empty_bundle())
    return reply(req, "BattleEnd", res)


@route("BattleEndTest")
def battle_end_test(req: Request) -> Response:
    from domain import economy as economy_dom
    r = _req("BattleEndTest", req)
    r["PackId"] = int(r.get("PackId") or 0) or packdata.current_pack()
    res = mb_dom.battle_end(account_id_of(req), r)
    res.setdefault("RewardBundle", economy_dom.empty_bundle())
    res.setdefault("BonusRewardBundle", economy_dom.empty_bundle())
    res.setdefault("MonsterHuntRewardBundle", economy_dom.empty_bundle())
    res.setdefault("MonsterHuntDailyRewardBundle", economy_dom.empty_bundle())
    res.setdefault("EvilCastleInfo", {})
    res.setdefault("EvilCastleTotalInfo", {"Rank": 0, "Point": 0, "IsRewarded": False})
    res.setdefault("EvilCastleTowerInfo", {})
    return reply(req, "BattleEndTest", res)


@route("QuickBattle")
def quick_battle(req: Request) -> Response:
    from domain import economy as economy_dom
    res = mb_dom.quick_battle(account_id_of(req), _req("QuickBattle", req))
    res.setdefault("RewardBundle", economy_dom.empty_bundle())
    return reply(req, "QuickBattle", res)
