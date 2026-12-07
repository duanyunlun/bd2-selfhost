# -*- coding: utf-8 -*-
"""任务：MissionInfo（每日/每周重置时间按 KST 05:00 现算）与 MissionUpdate 持久化。

客户端 TimerManager 在 UTC 基础上 +9 小时（KST 硬编码），所以"每天 05:00 重置"
对应 UTC 20:00。
"""
from __future__ import annotations

import time

from protocol import parse_request
from routes import Request, Response, route
from state.player import player

from ._util import key_of, reply


def _next_reset(now_ms: int, period_days: int) -> int:
    """下一个 KST 05:00（= UTC 20:00）的毫秒时间戳。"""
    sec = now_ms // 1000
    day = sec // 86400
    target = day * 86400 + 20 * 3600
    while target <= sec:
        target += 86400 * period_days
    return target * 1000


@route("MissionInfo")
def mission_info(req: Request) -> Response:
    obj = player.section("MissionInfo") or {"MissionInfo": []}
    now = int(time.time() * 1000)
    daily = int(obj.get("DailyMissionResetTime") or 0)
    if daily <= now:
        obj["DailyMissionResetTime"] = _next_reset(now, 1)
    weekly = int(obj.get("WeeklyMissionResetTime") or 0)
    if weekly <= now:
        nxt = _next_reset(now, 1)
        while (nxt // 86400000 + 4) % 7 != 0:      # 1970-01-01 是周四
            nxt += 86400000
        obj["WeeklyMissionResetTime"] = nxt
    return reply(req, "MissionInfo", obj)


@route("MissionUpdate")
def mission_update(req: Request) -> Response:
    """持久化日常/周常/成就类任务计数推进。"""
    try:
        r = parse_request("MissionUpdate", req.body, key_of(req))
    except Exception:
        r = {}
    updates = r.get("UpdateInfo") or []
    sec = player.data["sections"].setdefault("MissionInfo", {})
    rows = sec.setdefault("MissionInfo", [])
    changed = 0
    for u in updates:
        gid = int(u.get("GroupId") or 0)
        mid = int(u.get("Id") or 0)
        val = int(u.get("Value") or 0)
        if not gid and not mid:
            continue
        exist = next(
            (m for m in rows if int(m.get("GroupId") or 0) == gid and int(m.get("Id") or 0) == mid),
            None,
        )
        if exist is not None:
            exist["Value"] = max(int(exist.get("Value") or 0), val)
        else:
            rows.append({
                "GroupId": gid,
                "Id": mid,
                "GroupType": 0,
                "Value": val,
                "IsComplete": False,
            })
        changed += 1
    if changed:
        player.mark_dirty("MissionInfo")
        print(f"[MissionUpdate] 更新 {changed} 条任务进度")
    return reply(req, "MissionUpdate", {})
