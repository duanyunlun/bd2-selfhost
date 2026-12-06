# -*- coding: utf-8 -*-
"""玩家展示信息：UserContentsInfo / PersonalInfo。

客户端没有名为 `UserInfo` 的端点：玩家档案由 LoginUserResponse.UserInfo 下发，
名片/展示页走 UserContentsInfo，个人签名走 PersonalInfo。
"""
from __future__ import annotations

import copy

import protocol
from routes import Request, Response, route
from state.player import player
from templates import templates

from ._util import reply, reply_raw


def _base_contents() -> dict:
    raw = templates.raw_bytes("UserContentsInfo")
    if raw:
        try:
            return protocol.decode("UserContentsInfoResponse", raw)
        except Exception:
            pass
    return copy.deepcopy(templates.obj("UserContentsInfo") or {})


@route("UserContentsInfo")
def user_contents_info(req: Request) -> Response:
    obj = _base_contents()
    user = req.user or {}
    obj["OwnerIndex"] = int(user.get("OwnerIndex") or obj.get("OwnerIndex") or 0)
    obj["UserId"] = str(user.get("UserId") or obj.get("UserId") or "")
    obj["PortraitCostumeId"] = int(player.user.get("PortraitCostumeId")
                                  or obj.get("PortraitCostumeId") or 0)
    obj["PortraitCostumeDesignId"] = int(player.user.get("PortraitCostumeDesignId")
                                          or obj.get("PortraitCostumeDesignId") or 0)
    obj["TitleId"] = int(player.user.get("TitleId") or obj.get("TitleId") or 0)
    room = obj.get("RoomInfo")
    if isinstance(room, dict):
        room["OwnerIndex"] = obj["OwnerIndex"]
        room["UserId"] = obj["UserId"]
        room["PortraitCostumeId"] = obj["PortraitCostumeId"]
    if player.user.get("TotalBattlePower"):
        obj["TotalBattlePower"] = int(player.user["TotalBattlePower"])
    return reply(req, "UserContentsInfo", obj)


@route("PersonalInfo")
def personal_info(req: Request) -> Response:
    raw = player.raw_if_clean("PersonalInfo")
    if raw is not None:
        return reply_raw(req, "PersonalInfo", raw)
    return reply(req, "PersonalInfo", copy.deepcopy(templates.obj("PersonalInfo") or {}))
