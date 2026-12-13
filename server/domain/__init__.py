# -*- coding: utf-8 -*-
"""领域服务包（核心业务规则与状态修改唯一入口，PEP 562 按需惰性加载）。"""
from __future__ import annotations

import importlib

__all__ = [
    "slots",
    "account",
    "economy",
    "roster",
    "world_quest",
    "mail_shop",
    "mission_battle",
    "pass_service",
    "clock",
    "events_daily",
    "gacha",
    "guild",
    "pvp_arena",
    "social_multiplayer",
    "social_life",
    "side_life",
    "side_fishing_ib",
    "side_minigames",
    "singleplayer_qol",
    "auth_accounts",
    "baseline",
    "cheats",
]


def __getattr__(name: str):
    if name in __all__:
        mod = importlib.import_module(f".{name}", __name__)
        globals()[name] = mod
        return mod
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
