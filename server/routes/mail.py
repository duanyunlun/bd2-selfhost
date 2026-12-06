# -*- coding: utf-8 -*-
"""邮件：MailInfo（TotalCount / MaxInvenIndex 由列表现算）。"""
from __future__ import annotations

from routes import Request, Response, route
from state.player import player

from ._util import reply, reply_raw


@route("MailInfo")
def mail_info(req: Request) -> Response:
    raw = player.raw_if_clean("MailInfo")
    if raw is not None:
        return reply_raw(req, "MailInfo", raw)
    obj = player.section("MailInfo") or {}
    mails = obj.get("MailInfo") or []
    obj["MailInfo"] = mails
    obj["TotalCount"] = len(mails)
    obj["MaxInvenIndex"] = max([m.get("InvenIndex", 0) for m in mails] or [0])
    return reply(req, "MailInfo", obj)
