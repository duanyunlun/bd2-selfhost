# -*- coding: utf-8 -*-
"""时间工具：KST 05:00 重置（客户端 TimerManager 在 UTC 上 +9h，所以对应 UTC 20:00）。"""
from __future__ import annotations

DAY = 86400000


def next_daily(now_ms: int) -> int:
    sec = now_ms // 1000
    day = sec // 86400
    target = day * 86400 + 20 * 3600
    if target <= sec:
        target += 86400
    return target * 1000


def next_weekly(now_ms: int) -> int:
    t = next_daily(now_ms)
    # 1970-01-01 是周四：周一 = (days + 3) % 7 == 0
    while ((t // DAY) + 3) % 7 != 0:
        t += DAY
    return t


def next_monthly(now_ms: int) -> int:
    import datetime
    dt = datetime.datetime.utcfromtimestamp(now_ms / 1000)
    year, month = dt.year, dt.month + 1
    if month > 12:
        year, month = year + 1, 1
    # 当月 1 日 UTC 20:00（= 次月 1 日 KST 05:00）
    base = datetime.datetime(year, month, 1, 20, 0, 0, tzinfo=datetime.timezone.utc)
    return int(base.timestamp() * 1000)
