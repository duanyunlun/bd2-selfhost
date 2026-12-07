# -*- coding: utf-8 -*-
"""野外操控队伍：FieldDeckInfo / FieldDeckSave。

三条约束（都有客户端源码依据）：

1. `CharInvenIndex` 必须是 `CharInfo` 里真实存在的角色，否则客户端静默丢弃该槽位
   （`ὩὥὤὨὢὢὫὮὬὨὭ.cs:509-520`）；
2. 队伍人数跟随当前 `DeckInfo`/`FieldDeckInfo` 状态——新号醒来只有拉德尔 1 人，
   不能按"等级前 5"自己凑；
3. 槽位顺序用 `Sequence`。
"""
from __future__ import annotations

from protocol import parse_request
from routes import Request, Response, route
from state.player import player

from ._util import key_of, reply


def _chars() -> list[dict]:
    return (player.section("CharInfo") or {}).get("CharInfo") or []


def _valid(rows: list[dict], invens: set[int]) -> list[dict]:
    return [r for r in (rows or []) if int(r.get("CharInvenIndex") or 0) in invens]


def _deck_rows(invens: set[int]) -> list[dict]:
    """当前队伍：优先 FieldDeckInfo → DeckInfo → 空。"""
    fd = (player.section("FieldDeckInfo") or {}).get("FieldDeckInfo") or []
    rows = _valid(fd, invens)
    if rows:
        return rows
    dk = (player.section("DeckInfo") or {}).get("DeckInfo") or []
    rows = _valid(dk, invens)
    return [{"CharInvenIndex": int(r["CharInvenIndex"]),
             "Sequence": int(r.get("Sequence") or i + 1)}
            for i, r in enumerate(rows)]


@route("FieldDeckInfo")
def field_deck_info(req: Request) -> Response:
    costumes = (player.section("CostumeInfo") or {}).get("CostumeInfo") or []
    by_use_char, by_inven = {}, {}
    for c in costumes:
        by_use_char.setdefault(c.get("UseChar"), c)
        by_inven[c.get("InvenIndex")] = c

    chars = _chars()
    invens = {int(c.get("InvenIndex") or 0) for c in chars}
    out = []
    for i, row in enumerate(_deck_rows(invens), 1):
        inven = int(row.get("CharInvenIndex") or 0)
        char = next((c for c in chars if int(c.get("InvenIndex") or 0) == inven), {})
        entry = {"Sequence": int(row.get("Sequence") or i), "CharInvenIndex": inven}
        costume = by_inven.get(char.get("UseCostume")) or by_use_char.get(inven)
        if costume and costume.get("InvenIndex"):
            entry["CostumeInvenIndex"] = int(costume["InvenIndex"])
        out.append(entry)
    print(f"[FieldDeckInfo] slots={len(out)} invens={[e['CharInvenIndex'] for e in out]}")
    return reply(req, "FieldDeckInfo", {"FieldDeckInfo": out})


@route("FieldDeckSave")
def field_deck_save(req: Request) -> Response:
    """保存野外队伍：客户端提交什么就存什么（只保留合法角色）。"""
    try:
        r = parse_request("FieldDeckSave", req.body, key_of(req))
    except Exception:
        r = {}
    rows = r.get("FieldDeckInfo") or []
    if rows:
        invens = {int(c.get("InvenIndex") or 0) for c in _chars()}
        sec = player.data["sections"].setdefault("FieldDeckInfo", {})
        sec["FieldDeckInfo"] = _valid(rows, invens)
        player.mark_dirty("FieldDeckInfo")
    return reply(req, "FieldDeckSave", {})


@route("SaveFieldCharControlDeckType")
def save_field_char_control_deck_type(req: Request) -> Response:
    """保存野外操控角色栏切换模式（战斗队 0 / 野外队 1 / 剧情主角 2）。"""
    try:
        r = parse_request("SaveFieldCharControlDeckType", req.body, key_of(req))
    except Exception:
        r = None
    if isinstance(r, dict):
        dtype = int(r.get("FieldCharControlDeckType") or 0)
        player.data.setdefault("progress", {})["field_char_control_deck_type"] = dtype
        player.data["sections"].setdefault("CharInfo", {})["FieldCharControlDeckType"] = dtype
        player.mark_dirty("CharInfo")
    return reply(req, "SaveFieldCharControlDeckType", {})
