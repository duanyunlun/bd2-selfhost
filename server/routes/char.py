# -*- coding: utf-8 -*-
"""角色：CharInfo（角色列表）与 CharAllRevival（复活回血持久化）。"""
from __future__ import annotations

import packdata
from protocol import parse_request
import rewards
from routes import Request, Response, route
from state.player import player

from ._util import key_of, reply, serve_section


@route("CharInfo")
def char_info(req: Request) -> Response:
    fixed = rewards.sanitize_char_levels()
    if fixed:
        player.mark_dirty("CharInfo")
        print(f"[CharInfo] 已自动钳制 {fixed} 个超限角色等级")
    obj = player.section("CharInfo")
    if "FieldCharControlDeckType" not in obj:
        saved_type = (player.data.get("progress") or {}).get("field_char_control_deck_type")
        if saved_type is not None:
            obj["FieldCharControlDeckType"] = int(saved_type)
            return reply(req, "CharInfo", obj)
        return serve_section(req, "CharInfo")
    return reply(req, "CharInfo", obj)


@route("CharAllRevival")
def char_all_revival(req: Request) -> Response:
    """复活/回满指定或全部角色的 Hp 并落库。"""
    try:
        r = parse_request("CharAllRevival", req.body, key_of(req))
    except Exception:
        r = {}
    _pack_id = int(r.get("PackId") or 0) or packdata.current_pack()
    targets = {int(x) for x in (r.get("CharIndex") or []) if int(x)}
    chars = player.data["sections"].setdefault("CharInfo", {}).setdefault("CharInfo", [])
    revived: list[dict] = []
    changed = False
    for ch in chars:
        inven = int(ch.get("InvenIndex") or 0)
        if targets and inven not in targets:
            continue
        row = rewards.char_row_for_id(int(ch.get("Id") or 0))
        base_hp = int(round(float(row["HealthValue"]))) if (row and row.get("HealthValue")) else 100
        full_hp = max(base_hp, int(ch.get("Hp") or 0), 100)
        if int(ch.get("Hp") or 0) != full_hp:
            ch["Hp"] = full_hp
            changed = True
        revived.append(dict(ch))
    if changed:
        player.mark_dirty("CharInfo")
        print(f"[CharAllRevival] pack={_pack_id} 恢复 {len(revived)} 个角色满血")
    return reply(req, "CharAllRevival", {"CharInfo": revived})
