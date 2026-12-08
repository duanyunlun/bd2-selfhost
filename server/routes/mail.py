# -*- coding: utf-8 -*-
"""邮件系统：MailInfo / CashMailInfo / MailHistoryInfo / MailOpen（薄路由适配层）。"""
from __future__ import annotations

import projectors
from domain import mail_shop as mail_dom
from domain import slots
from protocol import parse_request
from routes import Request, Response, route

from ._util import account_id_of, key_of, reply


def enqueue_mail(
    items: list[dict],
    *,
    title: str = "自建服补给",
    message: str = "请在邮箱中领取附件（领取后无需重启游戏即时生效）。",
    sender: str = "自建服管理台",
    account_id: int | None = None,
) -> dict:
    aid = int(account_id or slots.get_active_slot()["id"])
    return mail_dom.enqueue_mail(aid, items, title=title, message=message, sender=sender)


@route("MailInfo")
def mail_info(req: Request) -> Response:
    try:
        r = parse_request("MailInfo", req.body, key_of(req))
    except Exception:
        r = {}
    select_count = int(r.get("SelectCount") if "SelectCount" in r else 100)
    return reply(req, "MailInfo", projectors.project_mail_info(account_id_of(req), select_count))


@route("CashMailInfo")
def cash_mail_info(req: Request) -> Response:
    return reply(req, "CashMailInfo", {"MailInfo": [], "TotalCount": 0, "MaxInvenIndex": 0})


@route("MailHistoryInfo")
def mail_history_info(req: Request) -> Response:
    try:
        r = parse_request("MailHistoryInfo", req.body, key_of(req))
    except Exception:
        r = {}
    start = int(r.get("StartInvenIndex") or 0)
    count = int(r.get("SelectCount") or 20)
    return reply(req, "MailHistoryInfo", projectors.project_mail_history_info(account_id_of(req), start, count))


@route("MailOpen")
def mail_open(req: Request) -> Response:
    try:
        r = parse_request("MailOpen", req.body, key_of(req))
    except Exception:
        r = {}
    req_ids = [int(x) for x in (r.get("InvenIndex") or [])]
    bundle = mail_dom.open_mails(account_id_of(req), req_ids)
    return reply(req, "MailOpen", {"RewardInfoBundle": bundle})
