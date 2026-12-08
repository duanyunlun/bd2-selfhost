# -*- coding: utf-8 -*-
"""统一发放出口 —— 委托给 domain.economy / domain.roster / gamedata（向后兼容接口）。"""
from __future__ import annotations

import context
import gamedata
from domain import economy as _econ
from domain import roster as _roster
from domain import slots as _slots

REWARD_TYPE_CHAR = _econ.REWARD_TYPE_CHAR
REWARD_TYPE_COSTUME = _econ.REWARD_TYPE_COSTUME
SENTINEL_EXPIRY = _econ.SENTINEL_EXPIRY
DEFAULT_MAX_COSTUME_LEVEL = _econ.DEFAULT_MAX_COSTUME_LEVEL


def _aid() -> int:
    ctx = context.current_context()
    if ctx is not None and ctx.account_id:
        return int(ctx.account_id)
    return int(_slots.get_active_slot()["id"])


def playable_costumes() -> list[dict]:
    return gamedata.playable_costumes()


def char_row_for_id(char_id: int) -> dict | None:
    return gamedata.char_row(char_id)


def base_char_for_unique(uid: int) -> dict | None:
    return gamedata.base_char_for_unique(uid)


def costume_row_for_id(costume_id: int) -> dict | None:
    return gamedata.costume_row(costume_id)


def unique_char_id_of(char_id: int) -> int:
    return gamedata.unique_char_id(char_id)


def max_level_for_char(char_id: int) -> int:
    return gamedata.max_level_for_char(char_id)


def sanitize_char_levels(account_id: int | None = None) -> int:
    return _roster.sanitize_char_levels(int(account_id or _aid()))


def grant(entries: list[dict], *, source: str = "", save: bool = True,
          account_id: int | None = None) -> dict:
    return _econ.grant_rewards(int(account_id or _aid()), entries, source=source)


def grant_one(entry: dict, *, account_id: int | None = None) -> dict:
    rtype = int(entry.get("Type") or 0)
    rid = int(entry.get("Id") or 0)
    count = int(entry.get("Count") or 0)
    if rtype in (REWARD_TYPE_CHAR, REWARD_TYPE_COSTUME) and count <= 0:
        count = 1
    if count <= 0:
        return {}
    bundle = grant([entry], account_id=account_id)
    if rtype == REWARD_TYPE_CHAR:
        rows = bundle.get("CharInfo") or bundle.get("CostumeInfo") or []
    elif rtype == REWARD_TYPE_COSTUME:
        rows = bundle.get("CostumeInfo") or bundle.get("ItemAutoUpgradeInfo") or []
    else:
        rows = bundle.get("ItemInfo") or []
    return dict(rows[0]) if rows else {}


def empty_bundle() -> dict:
    return _econ.empty_bundle()


def to_bundle(applied: list[dict]) -> dict:
    bundle: dict = {}
    for e in applied:
        if not e:
            continue
        if "BeforeLevel" in e and "AfterLevel" in e:
            bundle.setdefault("ItemAutoUpgradeInfo", []).append(e)
            continue
        if "UseCostume" in e or "ConnectPotentialCostume" in e:
            bundle.setdefault("CharInfo", []).append(e)
            continue
        if "UseChar" in e and "Type" not in e:
            bundle.setdefault("CostumeInfo", []).append(e)
            continue
        t = int(e.get("Type") or 0)
        kind = ("CharInfo" if t == REWARD_TYPE_CHAR
                else "CostumeInfo" if t == REWARD_TYPE_COSTUME
                else "ItemInfo")
        bundle.setdefault(kind, []).append(e)
    return bundle
