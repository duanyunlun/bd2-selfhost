# -*- coding: utf-8 -*-
"""角色服装与战斗技能预设：CostumeInfo / CostumeUse / CostumeClear / DeckCostumeSettingInfo / DeckCostumeSettingSave。"""
from __future__ import annotations

from protocol import parse_request
from routes import Request, Response, route
from state.player import player

from ._util import key_of, reply, serve_section


@route("CostumeInfo")
def costume_info(req: Request) -> Response:
    return serve_section(req, "CostumeInfo")


@route("CostumeUse")
def costume_use(req: Request) -> Response:
    """持久化玩家为角色切换穿戴的服装（CharInfo.UseCostume & CostumeInfo.UseChar）。"""
    try:
        r = parse_request("CostumeUse", req.body, key_of(req))
    except Exception:
        r = {}
    uses = r.get("CostumeUseInfo") or []
    chars = player.data["sections"].setdefault("CharInfo", {}).setdefault("CharInfo", [])
    costumes = player.data["sections"].setdefault("CostumeInfo", {}).setdefault("CostumeInfo", [])
    char_by_inven = {int(c.get("InvenIndex") or 0): c for c in chars}
    cos_by_inven = {int(c.get("InvenIndex") or 0): c for c in costumes}

    changed = 0
    for u in uses:
        char_idx = int(u.get("CharIndex") or 0)
        cos_idx = int(u.get("CostumeIndex") or 0)
        ch = char_by_inven.get(char_idx)
        co = cos_by_inven.get(cos_idx)
        if ch is not None and co is not None:
            ch["UseCostume"] = cos_idx
            co["UseChar"] = char_idx
            changed += 1
    if changed:
        player.mark_dirty("CharInfo", "CostumeInfo")
        print(f"[CostumeUse] 更新 {changed} 条穿戴服装状态")
    return reply(req, "CostumeUse", {})


@route("CostumeClear")
def costume_clear(req: Request) -> Response:
    """卸下指定服装关联（若角色当前正穿戴该服装则清空 UseCostume=0）。"""
    try:
        r = parse_request("CostumeClear", req.body, key_of(req))
    except Exception:
        r = {}
    cos_idx = int(r.get("CostumeIndex") or 0)
    char_idx = int(r.get("CharIndex") or 0)
    chars = player.data["sections"].setdefault("CharInfo", {}).setdefault("CharInfo", [])
    costumes = player.data["sections"].setdefault("CostumeInfo", {}).setdefault("CostumeInfo", [])
    changed = False
    for ch in chars:
        if int(ch.get("InvenIndex") or 0) == char_idx and (cos_idx == 0 or int(ch.get("UseCostume") or 0) == cos_idx):
            ch["UseCostume"] = 0
            changed = True
    for co in costumes:
        if cos_idx and int(co.get("InvenIndex") or 0) == cos_idx and int(co.get("UseChar") or 0) == char_idx:
            co["UseChar"] = 0
            changed = True
    if changed:
        player.mark_dirty("CharInfo", "CostumeInfo")
    return reply(req, "CostumeClear", {})


@route("DeckCostumeSettingInfo")
def deck_costume_setting_info(req: Request) -> Response:
    sec = player.data["sections"].get("DeckCostumeSettingInfo")
    rows = sec.get("CostumeSettingInfo") or [] if isinstance(sec, dict) else []
    return reply(req, "DeckCostumeSettingInfo", {"CostumeSettingInfo": rows})


@route("DeckCostumeSettingSave")
def deck_costume_setting_save(req: Request) -> Response:
    """持久化战斗自动技能服装施放顺序设置。"""
    try:
        r = parse_request("DeckCostumeSettingSave", req.body, key_of(req))
    except Exception:
        r = {}
    info = r.get("CostumeSettingInfo")
    if isinstance(info, dict) and info.get("CharInvenIndex"):
        sec = player.data["sections"].setdefault("DeckCostumeSettingInfo", {})
        rows = sec.setdefault("CostumeSettingInfo", [])
        key = (
            int(info.get("CharInvenIndex") or 0),
            int(info.get("BattleMode") or 0),
            int(info.get("MonsterId") or 0),
        )
        idx = next(
            (
                i for i, x in enumerate(rows)
                if (int(x.get("CharInvenIndex") or 0), int(x.get("BattleMode") or 0), int(x.get("MonsterId") or 0)) == key
            ),
            -1,
        )
        if idx >= 0:
            rows[idx] = info
        else:
            rows.append(info)
        player.mark_dirty("DeckCostumeSettingInfo")
    return reply(req, "DeckCostumeSettingSave", {})
