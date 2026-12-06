# -*- coding: utf-8 -*-
"""通行证：PassInfo（升级经验与已领奖励）。

状态覆盖入口：`state/player.json` 的 `progress.pass_exp`（PassId -> Exp）。
"""
from __future__ import annotations

from routes import Request, Response, route
from state.player import player

from ._util import reply, reply_raw


@route("PassInfo")
def pass_info(req: Request) -> Response:
    ep = "PassInfo"
    raw = player.raw_if_clean(ep)
    obj = player.section(ep) or {"PassInfo": []}
    overrides = (player.data.get("progress") or {}).get("pass_exp") or {}
    changed = False
    for row in obj.get("PassInfo") or []:
        pid = str(row.get("Id"))
        if pid in overrides:
            new = int(overrides[pid])
            if row.get("Exp") != new:
                row["Exp"] = new
                changed = True
    if raw is not None and not changed:
        return reply_raw(req, ep, raw)
    return reply(req, ep, obj)
