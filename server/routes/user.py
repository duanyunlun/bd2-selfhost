# -*- coding: utf-8 -*-
"""玩家展示信息与个人设置：薄路由适配层 -> domain.account & projectors。"""
from __future__ import annotations

import copy

import projectors
from domain import account as account_dom
from domain import mission_battle as mb_dom
from protocol import parse_request
from routes import Request, Response, route
from state.player import player
from templates import templates

from ._util import account_id_of, key_of, reply, reply_raw


@route("UserContentsInfo")
def user_contents_info(req: Request) -> Response:
    return reply(req, "UserContentsInfo", projectors.project_user_contents_info(account_id_of(req)))


@route("SaveTotalBattlePower")
def save_total_battle_power(req: Request) -> Response:
    try:
        r = parse_request("SaveTotalBattlePower", req.body, key_of(req))
    except Exception:
        r = {}
    highest = account_dom.save_total_battle_power(account_id_of(req), int(r.get("TotalBattlePower") or 0))
    return reply(req, "SaveTotalBattlePower", {"HighestTotalBattlePower": highest})


@route("UserNicknameChange")
def user_nickname_change(req: Request) -> Response:
    try:
        r = parse_request("UserNicknameChange", req.body, key_of(req))
    except Exception:
        r = {}
    uid = account_dom.change_nickname(account_id_of(req), str(r.get("UserId") or ""))
    if uid and req.user is not None:
        req.user["UserId"] = uid
    return reply(req, "UserNicknameChange", {})


@route("UserPortraitChange")
def user_portrait_change(req: Request) -> Response:
    try:
        r = parse_request("UserPortraitChange", req.body, key_of(req))
    except Exception:
        r = {}
    cid, design_id = account_dom.change_portrait(account_id_of(req), int(r.get("PortraitCostumeId") or 0))
    return reply(req, "UserPortraitChange", {"PortraitCostumeId": cid, "PortraitCostumeDesignId": design_id})


@route("UserGreetingChange")
def user_greeting_change(req: Request) -> Response:
    try:
        r = parse_request("UserGreetingChange", req.body, key_of(req))
    except Exception:
        r = {}
    account_dom.change_greeting(account_id_of(req), str(r.get("Greeting") or ""))
    return reply(req, "UserGreetingChange", {})


@route("UserTitleChange")
def user_title_change(req: Request) -> Response:
    try:
        r = parse_request("UserTitleChange", req.body, key_of(req))
    except Exception:
        r = {}
    account_dom.change_title(account_id_of(req), int(r.get("TitleId") or 0))
    return reply(req, "UserTitleChange", {})


@route("UpdateUserContentsInfoOption")
def update_user_contents_info_option(req: Request) -> Response:
    try:
        r = parse_request("UpdateUserContentsInfoOption", req.body, key_of(req))
    except Exception:
        r = {}
    account_dom.update_contents_options(
        account_id_of(req),
        is_all_private=bool(r["IsAllPrivate"]) if "IsAllPrivate" in r else None,
        options=r.get("Options") if "Options" in r else None,
        sort_ids=r.get("SortId") if "SortId" in r else None,
    )
    return reply(req, "UpdateUserContentsInfoOption", {})


@route("PersonalInfo")
def personal_info(req: Request) -> Response:
    raw = player.raw_if_clean("PersonalInfo")
    if raw is not None:
        return reply_raw(req, "PersonalInfo", raw)
    return reply(req, "PersonalInfo", copy.deepcopy(templates.obj("PersonalInfo") or {}))


@route("UserLevelReward")
def user_level_reward(req: Request) -> Response:
    try:
        r = parse_request("UserLevelReward", req.body, key_of(req))
    except Exception:
        r = {}
    ids = [int(x) for x in (r.get("Id") or []) if int(x)]
    bundle = mb_dom.claim_user_level_rewards(account_id_of(req), ids)
    return reply(req, "UserLevelReward", {"RewardInfoBundle": bundle})
