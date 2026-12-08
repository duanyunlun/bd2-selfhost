# -*- coding: utf-8 -*-
"""预设：PresetInfo / GuildRaidPresetInfo / PresetSave / PresetInfoChange / PresetDelete / PresetUse（薄路由适配层）。"""
from __future__ import annotations

import projectors
from domain import roster as roster_dom
from protocol import parse_request
from routes import Request, Response, route

from ._util import account_id_of, key_of, reply


@route("PresetInfo")
def preset_info(req: Request) -> Response:
    return reply(req, "PresetInfo", projectors.project_preset_info(account_id_of(req)))


@route("GuildRaidPresetInfo")
def guild_raid_preset_info(req: Request) -> Response:
    return reply(req, "GuildRaidPresetInfo", projectors.project_guild_raid_preset_info(account_id_of(req)))


@route("PresetSave")
def preset_save(req: Request) -> Response:
    try:
        r = parse_request("PresetSave", req.body, key_of(req))
    except Exception:
        r = {}
    info = r.get("PresetInfo")
    if isinstance(info, dict):
        roster_dom.save_preset(account_id_of(req), info)
    return reply(req, "PresetSave", {})


@route("PresetInfoChange")
def preset_info_change(req: Request) -> Response:
    try:
        r = parse_request("PresetInfoChange", req.body, key_of(req))
    except Exception:
        r = {}
    roster_dom.change_preset_info(account_id_of(req), r)
    return reply(req, "PresetInfoChange", {})


@route("PresetDelete")
def preset_delete(req: Request) -> Response:
    try:
        r = parse_request("PresetDelete", req.body, key_of(req))
    except Exception:
        r = {}
    roster_dom.delete_presets(account_id_of(req), [int(x) for x in (r.get("Slot") or [])])
    return reply(req, "PresetDelete", {})


@route("PresetUse")
def preset_use(req: Request) -> Response:
    try:
        r = parse_request("PresetUse", req.body, key_of(req))
    except Exception:
        r = {}
    deck_rows = roster_dom.use_preset(account_id_of(req), int(r.get("Slot") or 0))
    return reply(req, "PresetUse", {"DeckInfo": deck_rows})


@route("PresetAddSlot")
def preset_add_slot(req: Request) -> Response:
    from domain import economy as economy_dom
    try:
        r = parse_request("PresetAddSlot", req.body, key_of(req))
    except Exception:
        r = {}
    economy_dom.expand_user_slot(account_id_of(req), "PresetSlot", int(r.get("AddCount") or 1), default_base=5)
    return reply(req, "PresetAddSlot", {})


@route("MonsterHuntPresetSlotAdd")
def monster_hunt_preset_slot_add(req: Request) -> Response:
    from domain import economy as economy_dom
    try:
        r = parse_request("MonsterHuntPresetSlotAdd", req.body, key_of(req))
    except Exception:
        r = {}
    economy_dom.expand_user_slot(account_id_of(req), "MonsterHuntPresetSlot", int(r.get("AddCount") or 1), default_base=5)
    return reply(req, "MonsterHuntPresetSlotAdd", {})


@route("ColosseumPresetSlotAdd")
def colosseum_preset_slot_add(req: Request) -> Response:
    from domain import economy as economy_dom
    try:
        r = parse_request("ColosseumPresetSlotAdd", req.body, key_of(req))
    except Exception:
        r = {}
    economy_dom.expand_user_slot(account_id_of(req), "ColosseumPresetSlot", int(r.get("AddCount") or 1), default_base=5)
    return reply(req, "ColosseumPresetSlotAdd", {})
