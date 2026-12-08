# -*- coding: utf-8 -*-
"""任务：MissionInfo / MissionUpdate（薄路由适配层）。"""
from __future__ import annotations

import projectors
from domain import mission_battle as mb_dom
from protocol import parse_request
from routes import Request, Response, route

from ._util import account_id_of, key_of, reply


@route("MissionInfo")
def mission_info(req: Request) -> Response:
    return reply(req, "MissionInfo", projectors.project_mission_info(account_id_of(req)))


@route("MissionUpdate")
def mission_update(req: Request) -> Response:
    try:
        r = parse_request("MissionUpdate", req.body, key_of(req))
    except Exception:
        r = {}
    mb_dom.update_missions(account_id_of(req), r.get("UpdateInfo") or [])
    return reply(req, "MissionUpdate", {})


@route("MissionClear")
def mission_clear(req: Request) -> Response:
    try:
        r = parse_request("MissionClear", req.body, key_of(req))
    except Exception:
        r = {}
    bundle = mb_dom.claim_mission(
        account_id_of(req),
        bool(r.get("IsAll")),
        int(r.get("GroupType") or 0),
        int(r.get("GroupId") or 0),
        int(r.get("Id") or 0),
    )
    return reply(req, "MissionClear", {"RewardInfoBundle": bundle})


@route("MissionSectionReward")
def mission_section_reward(req: Request) -> Response:
    try:
        r = parse_request("MissionSectionReward", req.body, key_of(req))
    except Exception:
        r = {}
    bundle = mb_dom.claim_mission_section_reward(
        account_id_of(req),
        int(r.get("GroupType") or 0),
        bool(r.get("IsAll")),
        int(r.get("Id") or 0),
    )
    return reply(req, "MissionSectionReward", {
        "ItemInfo": list(bundle.get("ItemInfo") or []),
        "RewardCharInfo": list(bundle.get("CharInfo") or []),
        "CostumeInfo": list(bundle.get("CostumeInfo") or []),
        "EquipInfo": list(bundle.get("EquipInfo") or []),
    })
