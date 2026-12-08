# -*- coding: utf-8 -*-
"""角色羁绊：CharPartnerInfo / CharPartnerReward / CharPartnerStoryReward。"""
from __future__ import annotations

from domain import social_life as sl_dom
from protocol import parse_request
from routes import Request, Response, route

from ._util import account_id_of, key_of, reply


def _req(ep: str, req: Request) -> dict:
    try:
        return parse_request(ep, req.body, key_of(req))
    except Exception:
        return {}


@route("CharPartnerInfo")
def char_partner_info(req: Request) -> Response:
    return reply(req, "CharPartnerInfo", {"CharPartnerInfo": sl_dom.char_partner_list(account_id_of(req))})


@route("CharPartnerReward")
def char_partner_reward(req: Request) -> Response:
    r = _req("CharPartnerReward", req)
    res = sl_dom.char_partner_reward(
        account_id_of(req),
        int(r.get("InvenIndex") or 0),
        int(r.get("RewardStep") or 1),
    )
    return reply(req, "CharPartnerReward", res)


@route("CharPartnerStoryReward")
def char_partner_story_reward(req: Request) -> Response:
    r = _req("CharPartnerStoryReward", req)
    res = sl_dom.char_partner_reward(
        account_id_of(req),
        int(r.get("InvenIndex") or 0),
        1,
        partner_inven=int(r.get("PartnerCharIndex") or 0),
    )
    return reply(req, "CharPartnerStoryReward", res)
