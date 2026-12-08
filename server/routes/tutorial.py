# -*- coding: utf-8 -*-
"""新手引导：TutorialInfo / TutorialClear（薄路由适配层）。"""
from __future__ import annotations

import projectors
from domain import account as account_dom
from protocol import parse_request
from routes import Request, Response, route

from ._util import account_id_of, key_of, reply


@route("TutorialInfo")
def tutorial_info(req: Request) -> Response:
    return reply(req, "TutorialInfo", projectors.project_tutorial_info(account_id_of(req)))


@route("TutorialClear")
def tutorial_clear(req: Request) -> Response:
    try:
        r = parse_request("TutorialClear", req.body, key_of(req))
    except Exception:
        r = {}
    account_dom.clear_tutorial(account_id_of(req), int(r.get("ClearTutorialId") or 0))
    return reply(req, "TutorialClear", {})
