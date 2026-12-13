# -*- coding: utf-8 -*-
"""野外操控队伍与操控模式切换（薄路由适配层）。"""
from __future__ import annotations

import projectors
from domain import roster as roster_dom
from protocol import parse_request
from routes import Request, Response, route

from ._util import account_id_of, parse_req_strict, reply


@route("FieldDeckInfo")
def field_deck_info(req: Request) -> Response:
    return reply(req, "FieldDeckInfo", projectors.project_field_deck_info(account_id_of(req)))


@route("FieldDeckSave")
def field_deck_save(req: Request) -> Response:
    r = parse_req_strict("FieldDeckSave", req)
    roster_dom.save_field_deck(account_id_of(req), r.get("FieldDeckInfo") or [])
    return reply(req, "FieldDeckSave", {})


@route("SaveFieldCharControlDeckType")
def save_field_char_control_deck_type(req: Request) -> Response:
    r = parse_req_strict("SaveFieldCharControlDeckType", req)
    roster_dom.set_control_deck_type(account_id_of(req), int(r.get("FieldCharControlDeckType") or 0))
    return reply(req, "SaveFieldCharControlDeckType", {})
