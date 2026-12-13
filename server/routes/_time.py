# -*- coding: utf-8 -*-
"""时间工具：统一委托至 domain.clock（KST 05:00 = UTC 20:00）。"""
from __future__ import annotations

from domain.clock import DAY_MS as DAY
from domain.clock import next_daily_ms as next_daily
from domain.clock import next_monthly_ms as next_monthly
from domain.clock import next_weekly_ms as next_weekly
