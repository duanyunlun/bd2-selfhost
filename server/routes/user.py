# -*- coding: utf-8 -*-
"""玩家展示信息与个人设置：UserContentsInfo / PersonalInfo 及战力、昵称、头像、签名、称号、隐私写接口。

客户端没有名为 `UserInfo` 的端点：玩家档案由 LoginUserResponse.UserInfo 下发，
名片/展示页走 UserContentsInfo，个人签名走 PersonalInfo。
"""
from __future__ import annotations

import copy

import protocol
from config import config
from protocol import parse_request
from routes import Request, Response, route
from state.player import player
from state.store import store
from templates import templates

from ._util import key_of, reply, reply_raw

SECTION = "UserContentsInfo"


def _base_contents() -> dict:
    raw = templates.raw_bytes(SECTION)
    if raw:
        try:
            return protocol.decode("UserContentsInfoResponse", raw)
        except Exception:
            pass
    return copy.deepcopy(templates.obj(SECTION) or {})


def _contents_obj(req: Request | None = None) -> dict:
    sec = player.data["sections"].get(SECTION)
    obj = copy.deepcopy(sec) if isinstance(sec, dict) and sec else _base_contents()
    user = (req.user or {}) if req is not None else {}
    owner = int(user.get("OwnerIndex") or (player.account or {}).get("owner_index")
                or obj.get("OwnerIndex") or int(config.get("auth.owner_index", 32000001)))
    uid = str(player.user.get("UserId") or user.get("UserId") or obj.get("UserId") or f"Guest_{owner}")

    obj["OwnerIndex"] = owner
    obj["UserId"] = uid
    if player.user.get("PortraitCostumeId"):
        obj["PortraitCostumeId"] = int(player.user["PortraitCostumeId"])
    if "PortraitCostumeDesignId" in player.user:
        obj["PortraitCostumeDesignId"] = int(player.user.get("PortraitCostumeDesignId") or 0)
    if "TitleId" in player.user:
        obj["TitleId"] = int(player.user.get("TitleId") or 0)
    if "Greeting" in player.user:
        obj["Greeting"] = str(player.user.get("Greeting") or "")
    if "TotalBattlePower" in player.user:
        obj["TotalBattlePower"] = int(player.user.get("TotalBattlePower") or 0)

    room = obj.get("RoomInfo")
    if isinstance(room, dict):
        room["OwnerIndex"] = owner
        room["UserId"] = uid
        if obj.get("PortraitCostumeId"):
            room["PortraitCostumeId"] = int(obj["PortraitCostumeId"])
    return obj


def _save_contents(obj: dict) -> None:
    player.data["sections"][SECTION] = obj
    player.mark_dirty(SECTION)


@route("UserContentsInfo")
def user_contents_info(req: Request) -> Response:
    return reply(req, SECTION, _contents_obj(req))


@route("SaveTotalBattlePower")
def save_total_battle_power(req: Request) -> Response:
    try:
        r = parse_request("SaveTotalBattlePower", req.body, key_of(req))
    except Exception:
        r = {}
    power = max(0, int(r.get("TotalBattlePower") or 0))
    old = int(player.user.get("TotalBattlePower") or 0)
    prog = player.data.setdefault("progress", {})
    highest = max(int(prog.get("highest_total_battle_power") or 0), old, power)
    player.user["TotalBattlePower"] = power
    prog["highest_total_battle_power"] = highest
    obj = _contents_obj(req)
    obj["TotalBattlePower"] = power
    _save_contents(obj)
    return reply(req, "SaveTotalBattlePower", {"HighestTotalBattlePower": highest})


@route("UserNicknameChange")
def user_nickname_change(req: Request) -> Response:
    try:
        r = parse_request("UserNicknameChange", req.body, key_of(req))
    except Exception:
        r = {}
    uid = str(r.get("UserId") or "").strip()
    if uid:
        player.user["UserId"] = uid
        u = store.ensure_user(config)
        u["UserId"] = uid
        store.save()
        if req.user is not None:
            req.user["UserId"] = uid
        obj = _contents_obj(req)
        obj["UserId"] = uid
        _save_contents(obj)
        print(f"[UserNicknameChange] UserId -> {uid}")
    return reply(req, "UserNicknameChange", {})


@route("UserPortraitChange")
def user_portrait_change(req: Request) -> Response:
    try:
        r = parse_request("UserPortraitChange", req.body, key_of(req))
    except Exception:
        r = {}
    cid = int(r.get("PortraitCostumeId") or 0)
    design_id = int(player.user.get("PortraitCostumeDesignId") or 0)
    if cid:
        player.user["PortraitCostumeId"] = cid
        obj = _contents_obj(req)
        obj["PortraitCostumeId"] = cid
        _save_contents(obj)
        print(f"[UserPortraitChange] PortraitCostumeId -> {cid}")
    return reply(req, "UserPortraitChange", {
        "PortraitCostumeId": int(player.user.get("PortraitCostumeId") or cid),
        "PortraitCostumeDesignId": design_id,
    })


@route("UserGreetingChange")
def user_greeting_change(req: Request) -> Response:
    try:
        r = parse_request("UserGreetingChange", req.body, key_of(req))
    except Exception:
        r = {}
    greeting = str(r.get("Greeting") or "")
    player.user["Greeting"] = greeting
    obj = _contents_obj(req)
    obj["Greeting"] = greeting
    _save_contents(obj)
    return reply(req, "UserGreetingChange", {})


@route("UserTitleChange")
def user_title_change(req: Request) -> Response:
    try:
        r = parse_request("UserTitleChange", req.body, key_of(req))
    except Exception:
        r = {}
    title_id = int(r.get("TitleId") or 0)
    player.user["TitleId"] = title_id
    obj = _contents_obj(req)
    obj["TitleId"] = title_id
    _save_contents(obj)
    return reply(req, "UserTitleChange", {})


@route("UpdateUserContentsInfoOption")
def update_user_contents_info_option(req: Request) -> Response:
    try:
        r = parse_request("UpdateUserContentsInfoOption", req.body, key_of(req))
    except Exception:
        r = {}
    obj = _contents_obj(req)
    if "IsAllPrivate" in r:
        obj["IsAllPrivate"] = bool(r["IsAllPrivate"])
    if "Options" in r:
        obj["Options"] = [int(x) for x in (r.get("Options") or [])]
    if "SortId" in r:
        obj["SortId"] = [int(x) for x in (r.get("SortId") or [])]
    _save_contents(obj)
    return reply(req, "UpdateUserContentsInfoOption", {})


@route("PersonalInfo")
def personal_info(req: Request) -> Response:
    raw = player.raw_if_clean("PersonalInfo")
    if raw is not None:
        return reply_raw(req, "PersonalInfo", raw)
    return reply(req, "PersonalInfo", copy.deepcopy(templates.obj("PersonalInfo") or {}))
