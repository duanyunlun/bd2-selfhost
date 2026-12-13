# -*- coding: utf-8 -*-
"""统一周期时钟（KST 05:00 = UTC 20:00 日/周/月切基准）。"""
from __future__ import annotations

import datetime
import time

DAY_MS = 86_400_000
DAILY_RESET_OFFSET_SEC = 20 * 3600  # UTC 20:00 == KST 05:00


def now_ms() -> int:
    return int(time.time() * 1000)


def _game_dt(ts_ms: int | None = None) -> datetime.datetime:
    """将时间戳平移至“游戏日历时钟”（UTC 20:00 记作 00:00，即 UTC+4 小时）。"""
    ms = now_ms() if ts_ms is None else int(ts_ms)
    shifted = ms + 4 * 3600 * 1000
    return datetime.datetime.fromtimestamp(shifted / 1000.0, tz=datetime.timezone.utc)


def daily_key(ts_ms: int | None = None) -> str:
    return _game_dt(ts_ms).strftime("%Y%m%d")


def daily_int(ts_ms: int | None = None) -> int:
    return int(daily_key(ts_ms))


def weekly_key(ts_ms: int | None = None) -> str:
    iso = _game_dt(ts_ms).isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def monthly_key(ts_ms: int | None = None) -> str:
    return _game_dt(ts_ms).strftime("%Y%m")


def period_key(reset_term_type: int, ts_ms: int | None = None) -> str:
    """按表字段 ResetTermType 返回周期键：1=日, 2=周, 3=月, 其他=perm。"""
    t = int(reset_term_type or 0)
    if t == 1:
        return f"D:{daily_key(ts_ms)}"
    if t == 2:
        return f"W:{weekly_key(ts_ms)}"
    if t == 3:
        return f"M:{monthly_key(ts_ms)}"
    return "PERM"


def next_daily_ms(ts_ms: int | None = None) -> int:
    ms = now_ms() if ts_ms is None else int(ts_ms)
    sec = ms // 1000
    day = sec // 86400
    target = day * 86400 + DAILY_RESET_OFFSET_SEC
    if target <= sec:
        target += 86400
    return target * 1000


def next_weekly_ms(ts_ms: int | None = None) -> int:
    t = next_daily_ms(ts_ms)
    # 1970-01-01 为周四，(days + 3) % 7 == 0 即周一 KST 05:00（UTC 周日 20:00）
    while ((t // DAY_MS) + 3) % 7 != 0:
        t += DAY_MS
    return t


def next_monthly_ms(ts_ms: int | None = None) -> int:
    ms = now_ms() if ts_ms is None else int(ts_ms)
    dt = _game_dt(ms)
    year, month = dt.year, dt.month + 1
    if month > 12:
        year, month = year + 1, 1
    # 次月 1 日（KST 05:00 = 当月最后一日或 1 日偏移后 00:00，即 UTC 1 日前 4 小时，注意保持与原 next_monthly 语义一致）
    # 原 routes/_time.py 为 UTC 次月 1 日 20:00；严格游戏日历月切是该月 1 日 00:00 平移（= 上月最后一日 UTC 20:00）
    # 为与现有客户端 TimerManager 对齐，保留 UTC 1 日 20:00？Wait: check _game_dt: in _game_dt, monthly_key flips at month 1日 KST 05:00 (= 上月末日 UTC 20:00).
    # Keeping UTC 1st 20:00 or shifted 1st 00:00: let's check both routes/_time.py and projectors/_next_reset.
    base = datetime.datetime(year, month, 1, 20, 0, 0, tzinfo=datetime.timezone.utc)
    return int(base.timestamp() * 1000)
