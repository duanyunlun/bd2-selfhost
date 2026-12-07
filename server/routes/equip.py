# -*- coding: utf-8 -*-
"""装备：EquipInfo / EquipUse / EquipChange / EquipClear / EquipBatchUse / EquipLock。"""
from __future__ import annotations

from protocol import parse_request
from routes import Request, Response, route
from state.player import player

from ._util import key_of, reply, serve_section


def _equips() -> list[dict]:
    return player.data["sections"].setdefault("EquipInfo", {}).setdefault("EquipInfo", [])


def _find_char(char_idx: int) -> dict | None:
    chars = (player.section("CharInfo") or {}).get("CharInfo") or []
    return next((c for c in chars if int(c.get("InvenIndex") or 0) == int(char_idx)), None)


@route("EquipInfo")
def equip_info(req: Request) -> Response:
    return serve_section(req, "EquipInfo")


@route("EquipUse", "EquipChange")
def equip_use(req: Request) -> Response:
    ep = req.endpoint
    try:
        r = parse_request(ep, req.body, key_of(req))
    except Exception:
        r = {}
    eq_idx = int(r.get("EquipIndex") or 0)
    char_idx = int(r.get("CharIndex") or 0)
    changed = False
    if eq_idx and char_idx:
        for eq in _equips():
            if int(eq.get("InvenIndex") or 0) == eq_idx:
                eq["UseChar"] = char_idx
                changed = True
                break
    if changed:
        player.mark_dirty("EquipInfo")
    ch = _find_char(char_idx)
    return reply(req, ep, {"CharInfo": ch} if ch else {})


@route("EquipClear")
def equip_clear(req: Request) -> Response:
    try:
        r = parse_request("EquipClear", req.body, key_of(req))
    except Exception:
        r = {}
    eq_idx = int(r.get("EquipIndex") or 0)
    char_idx = int(r.get("CharIndex") or 0)
    changed = False
    if eq_idx:
        for eq in _equips():
            if int(eq.get("InvenIndex") or 0) == eq_idx:
                eq["UseChar"] = 0
                changed = True
                break
    if changed:
        player.mark_dirty("EquipInfo")
    ch = _find_char(char_idx)
    return reply(req, "EquipClear", {"CharInfo": ch} if ch else {})


@route("EquipBatchUse")
def equip_batch_use(req: Request) -> Response:
    try:
        r = parse_request("EquipBatchUse", req.body, key_of(req))
    except Exception:
        r = {}
    batches = r.get("EquipBatchInfo") or []
    by_inven = {int(eq.get("InvenIndex") or 0): eq for eq in _equips()}
    changed = False
    affected: list[dict] = []
    seen_chars: set[int] = set()
    for b in batches:
        char_idx = int(b.get("CharInvenIndex") or 0)
        for eq_idx in (b.get("EquipInvenIndex") or []):
            eq = by_inven.get(int(eq_idx))
            if eq is not None:
                eq["UseChar"] = char_idx
                changed = True
        if char_idx and char_idx not in seen_chars:
            seen_chars.add(char_idx)
            ch = _find_char(char_idx)
            if ch is not None:
                affected.append(ch)
    if changed:
        player.mark_dirty("EquipInfo")
    return reply(req, "EquipBatchUse", {"CharInfo": affected})


@route("EquipLock")
def equip_lock(req: Request) -> Response:
    try:
        r = parse_request("EquipLock", req.body, key_of(req))
    except Exception:
        r = {}
    inven = int(r.get("InvenIndex") or 0)
    lock_flag = int(r.get("LockFlag") or 0)
    changed = False
    if inven:
        for eq in _equips():
            if int(eq.get("InvenIndex") or 0) == inven:
                eq["LockFlag"] = lock_flag
                changed = True
                break
    if changed:
        player.mark_dirty("EquipInfo")
    return reply(req, "EquipLock", {})
