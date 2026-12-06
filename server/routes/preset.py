# -*- coding: utf-8 -*-
"""预设：PresetInfo / GuildRaidPresetInfo。

客户端消费点（ILSpy `ὩὣὦὮὡὬὦὮὦὭὢ.cs:12060-12073`、`ὠὬὦὦὨὡὯὮὠὮὥ.cs:820-834`）：
遍历 `0..max(默认槽位, UserInfo.PresetSlot)`，用 `Count > num2 && PresetInfo[num2].Slot == i`
逐个匹配，匹配不到就 `new PresetDBInfo { Slot = i }` 自己补 —— 所以空列表不会崩，
但为了 UI 能显示预设名与牌组，这里按状态生成**合法且非空**的预设列表。
"""
from __future__ import annotations

from routes import Request, Response, route
from state.player import player

from ._util import reply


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


def _presets(slots: int) -> dict:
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
    return {"PresetInfo": out}


@route("PresetInfo")
def preset_info(req: Request) -> Response:
    return reply(req, "PresetInfo", _presets(_slot_count("PresetSlot")))


@route("GuildRaidPresetInfo")
def guild_raid_preset_info(req: Request) -> Response:
    return reply(req, "GuildRaidPresetInfo", _presets(_slot_count("GuildRaidPresetSlot")))
