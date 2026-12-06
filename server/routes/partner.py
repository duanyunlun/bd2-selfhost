# -*- coding: utf-8 -*-
"""角色羁绊：CharPartnerInfo（默认空列表）。

状态覆盖入口：`state/player.json` 的 `progress.char_partner`（CharPartnerDBInfo 列表）。
"""
from __future__ import annotations

from routes import Request, Response, route
from state.player import player

from ._util import reply, reply_raw


@route("CharPartnerInfo")
def char_partner_info(req: Request) -> Response:
    ep = "CharPartnerInfo"
    raw = player.raw_if_clean(ep)
    obj = player.section(ep)
    if not obj:
        obj = {"CharPartnerInfo": []}
    rows = (player.data.get("progress") or {}).get("char_partner")
    if isinstance(rows, list) and rows:
        obj["CharPartnerInfo"] = rows
        return reply(req, ep, obj)
    if raw is not None:
        return reply_raw(req, ep, raw)
    return reply(req, ep, obj)
