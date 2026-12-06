# -*- coding: utf-8 -*-
"""成就：AchievementInfo（按 GroupId 的累计值，客户端据此算完成度）。

状态覆盖入口：`state/player.json` 的 `progress.achievement_values`（GroupId -> Value），
S3 的 AchievementClear / 战斗统计往这里写；没有覆盖时原样回官方字节。
"""
from __future__ import annotations

from routes import Request, Response, route
from state.player import player

from ._util import reply, reply_raw


@route("AchievementInfo")
def achievement_info(req: Request) -> Response:
    ep = "AchievementInfo"
    raw = player.raw_if_clean(ep)
    obj = player.section(ep) or {"AchievementInfo": []}
    overrides = (player.data.get("progress") or {}).get("achievement_values")
    changed = False
    if isinstance(overrides, dict) and overrides:
        for row in obj.get("AchievementInfo") or []:
            gid = str(row.get("GroupId"))
            if gid in overrides:
                new = int(overrides[gid])
                if row.get("Value") != new:
                    row["Value"] = new
                    changed = True
    if raw is not None and not changed:
        return reply_raw(req, ep, raw)
    return reply(req, ep, obj)
