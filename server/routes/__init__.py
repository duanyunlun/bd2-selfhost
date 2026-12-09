# -*- coding: utf-8 -*-
"""路由注册表与请求/响应对象。"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Request:
    method: str
    path: str
    endpoint: str                     # 去掉前导 / 与 Request 后缀
    headers: dict
    body: bytes
    session_token: str | None = None
    user: dict | None = None
    ctx: object | None = None

    def header(self, name: str, default: str = "") -> str:
        for k, v in self.headers.items():
            if k.lower() == name.lower():
                return v
        return default


@dataclass
class Response:
    body: bytes
    headers: dict = field(default_factory=dict)
    status: int = 200


ROUTES: dict[str, object] = {}


def route(*names):
    def deco(fn):
        for n in names:
            ROUTES[n] = fn
        return fn
    return deco


def load_routes() -> dict:
    from . import (auth, batch, char, costume, item, equip, deck, gacha, mail, mission,
                   attendance, user, preset, schedule, achievement, pack, shop,
                   passinfo, tutorial, partner, battle, fielddeck, packgame, packcontent,
                   mastertitle, craft, events_daily, endgame, social_life, social_multiplayer, guild, pvp_arena, singleplayer_qol, side_fishing_ib, side_life, side_minigames, crud_declarative)  # noqa: F401
    crud_declarative.register_declarative_routes()
    return ROUTES
