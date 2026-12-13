# -*- coding: utf-8 -*-
"""角色服装与战斗技能预设（薄路由适配层）。"""
from __future__ import annotations

import projectors
from domain import roster as roster_dom
from protocol import parse_request
from routes import Request, Response, route

from ._util import account_id_of, parse_req_strict, reply


@route("CostumeInfo")
def costume_info(req: Request) -> Response:
    return reply(req, "CostumeInfo", projectors.project_costume_info(account_id_of(req)))


@route("CostumeUse")
def costume_use(req: Request) -> Response:
    r = parse_req_strict("CostumeUse", req)
    roster_dom.use_costume(account_id_of(req), r.get("CostumeUseInfo") or [])
    return reply(req, "CostumeUse", {})


@route("CostumeClear")
def costume_clear(req: Request) -> Response:
    r = parse_req_strict("CostumeClear", req)
    roster_dom.clear_costume(
        account_id_of(req),
        int(r.get("CharIndex") or 0),
        int(r.get("CostumeIndex") or 0),
    )
    return reply(req, "CostumeClear", {})


@route("DeckCostumeSettingInfo")
def deck_costume_setting_info(req: Request) -> Response:
    return reply(req, "DeckCostumeSettingInfo", projectors.project_deck_costume_setting_info(account_id_of(req)))


@route("DeckCostumeSettingSave")
def deck_costume_setting_save(req: Request) -> Response:
    r = parse_req_strict("DeckCostumeSettingSave", req)
    info = r.get("CostumeSettingInfo")
    if isinstance(info, dict):
        roster_dom.save_deck_costume_setting(account_id_of(req), info)
    return reply(req, "DeckCostumeSettingSave", {})


@route("CostumeNodeActivation")
def costume_node_activation(req: Request) -> Response:
    r = parse_req_strict("CostumeNodeActivation", req)
    try:
        roster_dom.costume_node_activation(
            account_id_of(req),
            int(r.get("CostumeInvenIndex") or 0),
            [int(x) for x in (r.get("Id") or []) if int(x)],
            list(r.get("ItemInfo") or []),
        )
    except ValueError as e:
        print(f"[CostumeNodeActivation] 失败: {e}")
        return reply(req, "CostumeNodeActivation", {}, error_type=1)
    return reply(req, "CostumeNodeActivation", {})


@route("CostumeUpgrade")
def costume_upgrade(req: Request) -> Response:
    r = parse_req_strict("CostumeUpgrade", req)
    try:
        roster_dom.costume_upgrade(
            account_id_of(req),
            int(r.get("InvenIndex") or 0),
            list(r.get("ItemInfo") or []),
        )
    except ValueError as e:
        print(f"[CostumeUpgrade] 失败: {e}")
        return reply(req, "CostumeUpgrade", {}, error_type=1)
    return reply(req, "CostumeUpgrade", {})


@route("CostumePotentialConnect")
def costume_potential_connect(req: Request) -> Response:
    r = parse_req_strict("CostumePotentialConnect", req)
    chars = roster_dom.costume_potential_connect(
        account_id_of(req),
        list(r.get("CostumePotentialConnectInfo") or []),
    )
    return reply(req, "CostumePotentialConnect", {"CharInfo": chars})


@route("CostumeSkillPotentialLock")
def costume_skill_potential_lock(req: Request) -> Response:
    r = parse_req_strict("CostumeSkillPotentialLock", req)
    cos = roster_dom.costume_skill_potential_lock(
        account_id_of(req),
        int(r.get("CostumeInvenIndex") or 0),
        int(r.get("Id") or 0),
        int(r.get("IsLock") or 0),
    )
    return reply(req, "CostumeSkillPotentialLock", {"CostumeInfo": cos} if cos else {})
