# -*- coding: utf-8 -*-
"""店长称号 / 昵称：MasterTitleInfo + MasterTitleInfoUpdate（薄路由适配层）。"""
from __future__ import annotations

import projectors
from domain import account as account_dom
from protocol import parse_request
from routes import Request, Response, route

from ._util import account_id_of, key_of, reply


@route("MasterTitleInfo")
def master_title_info(req: Request) -> Response:
    return reply(req, "MasterTitleInfo", projectors.project_master_title_info(account_id_of(req)))


@route("MasterTitleInfoUpdate")
def master_title_info_update(req: Request) -> Response:
    try:
        r = parse_request("MasterTitleInfoUpdate", req.body, key_of(req))
    except Exception:
        r = {}
    account_dom.update_master_title(
        account_id_of(req),
        str(r.get("Name") or ""),
        int(r.get("Month") or 0),
        int(r.get("Day") or 0),
    )
    return reply(req, "MasterTitleInfoUpdate", {})
