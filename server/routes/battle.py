# -*- coding: utf-8 -*-
"""战斗链路（简化版）：BattleEnter / BattleStart / BattleEnd（战后血量持久化）。

用户明确要求：登录、支付、抽卡、战斗这些**不照搬官方逻辑**，只回"让客户端继续"的最小内容。
所以这里不做任何战斗数值校验、不做服务端复算、不开反作弊：

* `BattleEnter` —— 用官方样本当最小合法战斗上下文（怪/卡组 id 保持合法），Boss 的 BuffStatInfo 等照抄；
* `BattleStart` —— 只回一个固定 seed（客户端拿它播种 RNG，战斗过程全在客户端算）；
* `BattleEnd`   —— **永远成功**：回显客户端上报的胜负与战后角色状态，并将角色 Hp 持久化到 CharInfo。

`IsBattleVerifyOn` 一律 false（不开启服务端复算分支）。
"""
from __future__ import annotations

import copy

from config import config
import packdata
from protocol import parse_request
from routes import Request, Response, route
from state.player import player
from templates import templates

from ._util import key_of, reply


def _base(endpoint: str) -> dict:
    obj = templates.obj(endpoint)
    return copy.deepcopy(obj) if isinstance(obj, dict) else {}


def _req(endpoint: str, req: Request) -> dict:
    try:
        return parse_request(endpoint, req.body, key_of(req))
    except Exception:
        return {}


@route("BattleEnter")
def battle_enter(req: Request) -> Response:
    obj = _base("BattleEnter")
    r = _req("BattleEnter", req)
    if r.get("BattleDeck"):
        obj["BattleDeck"] = int(r["BattleDeck"])
    obj.setdefault("EngineType", 1)
    return reply(req, "BattleEnter", obj)


@route("BattleStart")
def battle_start(req: Request) -> Response:
    seed = int(config.get("battle.random_seed", 123456789))
    return reply(req, "BattleStart", {"BattleRandomSeed": seed})


@route("BattleEnd")
def battle_end(req: Request) -> Response:
    obj = _base("BattleEnd")
    r = _req("BattleEnd", req)
    _pack_id = int(r.get("PackId") or 0) or packdata.current_pack()
    if "BattleResult" in r:
        obj["BattleResult"] = int(r["BattleResult"])
    chars = r.get("CharInfo")
    if isinstance(chars, list) and chars:
        obj["CharInfo"] = chars
        stored = player.data["sections"].setdefault("CharInfo", {}).setdefault("CharInfo", [])
        by_inven = {int(c.get("InvenIndex") or 0): c for c in stored}
        changed = False
        for ch in chars:
            inven = int(ch.get("InvenIndex") or 0)
            target = by_inven.get(inven)
            if target is not None and "Hp" in ch:
                target["Hp"] = max(0, int(ch.get("Hp") or 0))
                changed = True
        if changed:
            player.mark_dirty("CharInfo")
    return reply(req, "BattleEnd", obj)
