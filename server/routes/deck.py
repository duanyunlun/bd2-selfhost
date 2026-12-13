# -*- coding: utf-8 -*-
"""战斗牌组：DeckInfo / DeckSave（薄路由适配层）。"""
from __future__ import annotations

import projectors
from domain import roster as roster_dom
from protocol import parse_request
from routes import Request, Response, route

from ._util import account_id_of, parse_req_strict, reply


@route("DeckInfo")
def deck_info(req: Request) -> Response:
    return reply(req, "DeckInfo", projectors.project_deck_info(account_id_of(req)))


@route("DeckSave")
def deck_save(req: Request) -> Response:
    r = parse_req_strict("DeckSave", req)
    roster_dom.save_deck(account_id_of(req), r.get("DeckInfo") or [])
    return reply(req, "DeckSave", {})
