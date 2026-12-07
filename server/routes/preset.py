# -*- coding: utf-8 -*-
"""预设：PresetInfo / GuildRaidPresetInfo 及 PresetSave / PresetInfoChange / PresetDelete / PresetUse。

客户端消费点（ILSpy `ὩὣὦὮὡὬὦὮὦὭὢ.cs:12060-12073`、`ὠὬὦὦὨὡὯὮὠὮὥ.cs:820-834`）：
遍历 `0..max(默认槽位, UserInfo.PresetSlot)`，用 `Count > num2 && PresetInfo[num2].Slot == i`
逐个匹配，匹配不到就 `new PresetDBInfo { Slot = i }` 自己补 —— 所以空列表不会崩，
但为了 UI 能显示预设名与牌组，这里按存档优先、默认骨架兜底生成预设列表。
"""
from __future__ import annotations

import copy

from protocol import parse_request
from routes import Request, Response, route
from state.player import player

from ._util import key_of, reply

SECTION = "PresetInfo"


def _slot_count(field: str, default: int = 5) -> int:
    try:
        return max(1, int(player.user.get(field) or default))
    except Exception:
        return default


def _costume_of_char(char_inven: int) -> int:
    for c in (player.section("CostumeInfo").get("CostumeInfo") or []):
        if c.get("UseChar") == char_inven:
            return int(c.get("InvenIndex") or 0)
    return 0


def _default_slots(slots: int) -> list[dict]:
    deck = player.section("DeckInfo").get("DeckInfo") or []
    out = []
    for i in range(slots):
        p = {"Slot": i, "PresetName": f"Preset {i + 1}" if i else "Default"}
        if i == 0:
            entries = []
            for d in deck:
                char_inven = int(d.get("CharInvenIndex") or 0)
                entry = {"DeckBaseInfo": {
                    "CharInvenIndex": char_inven,
                    "Position": int(d.get("Position") or 0),
                    "Sequence": int(d.get("Sequence") or 0),
                }}
                costume = _costume_of_char(char_inven)
                if costume:
                    entry["CostumeInvenIndex"] = costume
                entries.append(entry)
            p["DeckInfo"] = entries
        out.append(p)
    return out


def _saved_map() -> dict[int, dict]:
    sec = player.data["sections"].get(SECTION)
    rows = sec.get("PresetInfo") or [] if isinstance(sec, dict) else []
    return {int(r.get("Slot") or 0): copy.deepcopy(r) for r in rows if isinstance(r, dict)}


def _presets(slots: int) -> dict:
    defaults = _default_slots(slots)
    saved = _saved_map()
    if not saved:
        return {"PresetInfo": defaults}
    out = []
    seen = set()
    for base in defaults:
        sl = int(base.get("Slot") or 0)
        seen.add(sl)
        out.append(saved.get(sl, base))
    for sl in sorted(saved):
        if sl not in seen:
            out.append(saved[sl])
    return {"PresetInfo": out}


def _store_preset_map(by_slot: dict[int, dict]) -> None:
    sec = player.data["sections"].setdefault(SECTION, {})
    sec["PresetInfo"] = [by_slot[k] for k in sorted(by_slot)]
    player.mark_dirty(SECTION)


@route("PresetInfo")
def preset_info(req: Request) -> Response:
    return reply(req, "PresetInfo", _presets(_slot_count("PresetSlot")))


@route("GuildRaidPresetInfo")
def guild_raid_preset_info(req: Request) -> Response:
    return reply(req, "GuildRaidPresetInfo", {"PresetInfo": _default_slots(_slot_count("GuildRaidPresetSlot"))})


@route("PresetSave")
def preset_save(req: Request) -> Response:
    try:
        r = parse_request("PresetSave", req.body, key_of(req))
    except Exception:
        r = {}
    info = r.get("PresetInfo")
    if isinstance(info, dict):
        slot = int(info.get("Slot") or 0)
        by_slot = _saved_map()
        by_slot[slot] = info
        _store_preset_map(by_slot)
        print(f"[PresetSave] slot={slot} name={info.get('PresetName')}")
    return reply(req, "PresetSave", {})


@route("PresetInfoChange")
def preset_info_change(req: Request) -> Response:
    try:
        r = parse_request("PresetInfoChange", req.body, key_of(req))
    except Exception:
        r = {}
    slot = int(r.get("Slot") or 0)
    by_slot = _saved_map()
    cur = by_slot.get(slot) or next((copy.deepcopy(d) for d in _default_slots(_slot_count("PresetSlot")) if int(d.get("Slot") or 0) == slot), {"Slot": slot})
    if "PresetName" in r:
        cur["PresetName"] = str(r.get("PresetName") or "")
    if "PresetResourceId" in r:
        cur["PresetResourceId"] = int(r.get("PresetResourceId") or 0)
    if "PresetResourceColor" in r:
        cur["PresetResourceColor"] = int(r.get("PresetResourceColor") or 0)
    by_slot[slot] = cur
    _store_preset_map(by_slot)
    return reply(req, "PresetInfoChange", {})


@route("PresetDelete")
def preset_delete(req: Request) -> Response:
    try:
        r = parse_request("PresetDelete", req.body, key_of(req))
    except Exception:
        r = {}
    slots = [int(x) for x in (r.get("Slot") or [])]
    if slots:
        by_slot = _saved_map()
        for sl in slots:
            by_slot[sl] = {"Slot": sl, "PresetName": f"Preset {sl + 1}" if sl else "Default", "DeckInfo": []}
        _store_preset_map(by_slot)
    return reply(req, "PresetDelete", {})


@route("PresetUse")
def preset_use(req: Request) -> Response:
    try:
        r = parse_request("PresetUse", req.body, key_of(req))
    except Exception:
        r = {}
    slot = int(r.get("Slot") or 0)
    saved = _saved_map()
    preset = saved.get(slot) or next((d for d in _default_slots(_slot_count("PresetSlot")) if int(d.get("Slot") or 0) == slot), {})
    chars = (player.section("CharInfo") or {}).get("CharInfo") or []
    valid_invens = {int(c.get("InvenIndex") or 0) for c in chars}
    deck_rows = []
    for item in (preset.get("DeckInfo") or []):
        base = item.get("DeckBaseInfo") or {}
        cinv = int(base.get("CharInvenIndex") or 0)
        if cinv in valid_invens:
            deck_rows.append({
                "CharInvenIndex": cinv,
                "Position": int(base.get("Position") or 0),
                "Sequence": int(base.get("Sequence") or 0),
            })
    if deck_rows:
        player.data["sections"].setdefault("DeckInfo", {})["DeckInfo"] = deck_rows
        player.mark_dirty("DeckInfo")
    else:
        deck_rows = (player.section("DeckInfo") or {}).get("DeckInfo") or []
    return reply(req, "PresetUse", {"DeckInfo": deck_rows})
