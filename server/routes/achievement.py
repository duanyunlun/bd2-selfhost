# -*- coding: utf-8 -*-
"""成就：AchievementInfo（按 GroupId 的累计值，客户端据此算完成度）。

状态覆盖入口：`state/player.json` 的 `progress.achievement_values`（GroupId -> Value），
S3 的 AchievementClear / 战斗统计往这里写；没有覆盖时原样回官方字节。
"""
from __future__ import annotations

from domain import mission_battle as mb_dom
from routes import Request, Response, route
from store import repo as legacy_repo

from ._util import account_id_of, parse_req_strict, reply


@route("AchievementInfo")
def achievement_info(req: Request) -> Response:
    ep = "AchievementInfo"
    aid = account_id_of(req)
    obj = legacy_repo.get_section(aid, ep) or {"AchievementInfo": []}
    return reply(req, ep, obj)


@route("AchievementUpdate")
def achievement_update(req: Request) -> Response:
    r = parse_req_strict("AchievementUpdate", req)
    mb_dom.update_achievement(account_id_of(req), int(r.get("GroupId") or 0), int(r.get("AddValue") or 0))
    return reply(req, "AchievementUpdate", {})


@route("AchievementClear")
def achievement_clear(req: Request) -> Response:
    r = parse_req_strict("AchievementClear", req)
    add_exp, bundle = mb_dom.claim_achievements(account_id_of(req), r.get("ClearInfo") or [])
    return reply(req, "AchievementClear", {"AddExp": add_exp, "RewardInfoBundle": bundle})
