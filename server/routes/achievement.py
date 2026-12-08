# -*- coding: utf-8 -*-
"""成就：AchievementInfo（按 GroupId 的累计值，客户端据此算完成度）。

状态覆盖入口：`state/player.json` 的 `progress.achievement_values`（GroupId -> Value），
S3 的 AchievementClear / 战斗统计往这里写；没有覆盖时原样回官方字节。
"""
from __future__ import annotations

from domain import mission_battle as mb_dom
from protocol import parse_request
from routes import Request, Response, route
from state.player import player
from store import repo as legacy_repo

from ._util import account_id_of, key_of, reply, reply_raw


@route("AchievementInfo")
def achievement_info(req: Request) -> Response:
    ep = "AchievementInfo"
    aid = account_id_of(req)
    obj = legacy_repo.get_section(aid, ep) or {"AchievementInfo": []}
    overrides = (player.data.get("progress") or {}).get("achievement_values")
    if isinstance(overrides, dict) and overrides:
        for row in obj.get("AchievementInfo") or []:
            gid = str(row.get("GroupId"))
            if gid in overrides:
                new = int(overrides[gid])
                if row.get("Value") != new:
                    row["Value"] = new
    return reply(req, ep, obj)


@route("AchievementUpdate")
def achievement_update(req: Request) -> Response:
    try:
        r = parse_request("AchievementUpdate", req.body, key_of(req))
    except Exception:
        r = {}
    mb_dom.update_achievement(account_id_of(req), int(r.get("GroupId") or 0), int(r.get("AddValue") or 0))
    return reply(req, "AchievementUpdate", {})


@route("AchievementClear")
def achievement_clear(req: Request) -> Response:
    try:
        r = parse_request("AchievementClear", req.body, key_of(req))
    except Exception:
        r = {}
    add_exp, bundle = mb_dom.claim_achievements(account_id_of(req), r.get("ClearInfo") or [])
    return reply(req, "AchievementClear", {"AddExp": add_exp, "RewardInfoBundle": bundle})
