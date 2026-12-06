# -*- coding: utf-8 -*-
"""新手引导：TutorialInfo（已完成的引导步骤 Id 列表）。

状态覆盖入口：`state/player.json` 的 `progress.tutorial_clear`（int 列表）。
"""
from __future__ import annotations

from routes import Request, Response, route
from state.player import player

from ._util import reply, reply_raw


@route("TutorialInfo")
def tutorial_info(req: Request) -> Response:
    ep = "TutorialInfo"
    raw = player.raw_if_clean(ep)
    obj = player.section(ep) or {"TutorialClearId": []}
    overrides = (player.data.get("progress") or {}).get("tutorial_clear")
    if isinstance(overrides, list):
        ids = [int(x) for x in overrides]
        if ids != (obj.get("TutorialClearId") or []):
            obj["TutorialClearId"] = ids
            return reply(req, ep, obj)
    if raw is not None:
        return reply_raw(req, ep, raw)
    return reply(req, ep, obj)
