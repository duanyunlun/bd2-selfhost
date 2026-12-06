# -*- coding: utf-8 -*-
"""商店/支付：单机模式**完全不实现**。

用户要求：登录、支付这些没必要照搬，返回空商品列表让客户端隐藏入口即可。
任何 Buy/Purchase 走 `routes/shop.py` 的通用兜底（errorType=9999 静默失败）。
"""
from __future__ import annotations

from protocol import now_ms
from routes import Request, Response, route

from ._time import next_daily, next_monthly, next_weekly
from ._util import reply


@route("CashShopInfo")
def cash_shop_info(req: Request) -> Response:
    now = now_ms()
    return reply(req, "CashShopInfo", {
        "ProductInfo": [],
        "DailyResetTime": next_daily(now),
        "WeeklyResetTime": next_weekly(now),
        "MonthlyResetTime": next_monthly(now),
    })


@route("ChargeCostInfo")
def charge_cost_info(req: Request) -> Response:
    return reply(req, "ChargeCostInfo", {"CostTimeInfo": []})
