# -*- coding: utf-8 -*-
"""任务：MissionInfo（每日/每周重置时间按 KST 05:00 现算）。

客户端 TimerManager 在 UTC 基础上 +9 小时（KST 硬编码），所以"每天 05:00 重置"
对应 UTC 20:00。
"""
from __future__ import annotations

import time

from routes import Request, Response, route
from state.player import player

from ._util import reply


def _next_reset(now_ms: int, period_days: int) -> int:
    """下一个 KST 05:00（= UTC 20:00）的毫秒时间戳。"""
    sec = now_ms // 1000
    # UTC 20:00 的 epoch 秒边界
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
        # 每周一 KST 05:00
        nxt = _next_reset(now, 1)
        while (nxt // 86400000 + 4) % 7 != 0:      # 1970-01-01 是周四
            nxt += 86400000
        obj["WeeklyMissionResetTime"] = nxt
    return reply(req, "MissionInfo", obj)
