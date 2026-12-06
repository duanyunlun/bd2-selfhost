# -*- coding: utf-8 -*-
"""抽卡：单机模式先不做（config.gacha.enabled = False）。

* `GachaInfo` —— 空卡池列表（客户端隐藏抽卡入口）
* `GachaBuy`  —— errorType=9999（客户端静默失败，不弹窗、不卡流程）

以后要做时打开配置，再在 `player.section("GachaBuy")` 上接真实奖励包。
"""
from __future__ import annotations

from config import config
from protocol import build_envelope
from routes import Request, Response, route
from state.player import player

from ._util import JSON_HDR, key_of, reply


@route("GachaInfo")
def gacha_info(req: Request) -> Response:
    if not config.get("gacha.enabled", False):
        return reply(req, "GachaInfo", {"ScheduleInfo": [], "GachaUserInfo": []})
    return reply(req, "GachaInfo", player.section("GachaInfo"))


@route("GachaBuy")
def gacha_buy(req: Request) -> Response:
    if config.get("gacha.enabled", False):
        return reply(req, "GachaBuy", player.section("GachaBuy"))
    # 9999 = 客户端静默失败（不弹错误框）
    return Response(build_envelope("GachaBuy", obj={}, key=key_of(req), error_type=9999),
                    dict(JSON_HDR))
