# -*- coding: utf-8 -*-
"""通行证：PassInfo / PassBuy / PassReward（薄路由适配层 -> domain.pass_service）。"""
from __future__ import annotations

from domain import pass_service as pass_dom
from routes import Request, Response, route

from ._util import account_id_of, parse_req_strict, reply


@route("PassInfo")
def pass_info(req: Request) -> Response:
    return reply(req, "PassInfo", pass_dom.get_pass_info(account_id_of(req)))


@route("PassBuy")
def pass_buy(req: Request) -> Response:
    r = parse_req_strict("PassBuy", req)
    try:
        new_exp = pass_dom.buy_pass(
            account_id_of(req),
            int(r.get("PassId") or 0),
            int(r.get("PassBuyType") or 0),
        )
    except ValueError as e:
        print(f"[PassBuy] 失败: {e}")
        return reply(req, "PassBuy", {"Exp": 0}, error_type=1)
    return reply(req, "PassBuy", {"Exp": new_exp})


@route("PassReward")
def pass_reward(req: Request) -> Response:
    r = parse_req_strict("PassReward", req)
    try:
        bundle, step = pass_dom.claim_pass_reward(
            account_id_of(req),
            bool(r.get("IsAll")),
            int(r.get("PassId") or 0),
            int(r.get("Id") or 0),
            int(r.get("RewardType") or 0),
        )
    except ValueError as e:
        print(f"[PassReward] 失败: {e}")
        return reply(req, "PassReward", {}, error_type=1)
    return reply(req, "PassReward", {"RewardInfoBundle": bundle, "NewbiePassStep": step})
