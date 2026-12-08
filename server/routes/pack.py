# -*- coding: utf-8 -*-
"""章节/卡带进度：PackInfo / QuestMaxClearInfo / PackBuy（薄路由适配层）。"""
from __future__ import annotations

import projectors
from domain import economy as economy_dom
from domain import world_quest as world_dom
from protocol import parse_request
from routes import Request, Response, route

from ._util import account_id_of, key_of, reply


@route("PackInfo")
def pack_info(req: Request) -> Response:
    return reply(req, "PackInfo", projectors.project_pack_info(account_id_of(req)))


@route("QuestMaxClearInfo")
def quest_max_clear_info(req: Request) -> Response:
    return reply(req, "QuestMaxClearInfo", projectors.project_quest_max_clear_info(account_id_of(req)))


@route("PackBuy")
def pack_buy(req: Request) -> Response:
    try:
        r = parse_request("PackBuy", req.body, key_of(req))
    except Exception:
        r = {}
    aid = account_id_of(req)
    pack_id = int(r.get("PackId") or 0)
    pack_row, bundle = world_dom.buy_pack(aid, pack_id)
    deck = projectors.project_deck_info(aid).get("DeckInfo") or []
    return reply(req, "PackBuy", {
        "PackInfo": pack_row,
        "RewardInfoBundle": bundle,
        "DeckInfo": deck,
    })
