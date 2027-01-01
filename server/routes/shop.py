# -*- coding: utf-8 -*-
"""商店/支付：单机模式**完全不实现**。

用户要求：登录、支付这些没必要照搬，返回空商品列表让客户端隐藏入口即可。
任何 Buy/Purchase 走 `routes/shop.py` 的通用兜底（errorType=9999 静默失败）。
"""
from __future__ import annotations

import projectors
from domain import economy as economy_dom
from domain import world_quest as world_dom
from protocol import now_ms, parse_request
from routes import Request, Response, route

from ._time import next_daily, next_monthly, next_weekly
from ._util import account_id_of, key_of, parse_req_optional, parse_req_strict, reply


@route("ShopInfo")
def shop_info(req: Request) -> Response:
    return reply(req, "ShopInfo", projectors.project_shop_info(account_id_of(req)))


@route("ShopOpen")
def shop_open(req: Request) -> Response:
    return reply(req, "ShopOpen", {
        "PackReputationInfo": world_dom.list_pack_reputation_states(account_id_of(req)),
        "IsTalentSkillDiscount": False,
    })


@route("ShopBuy")
def shop_buy(req: Request) -> Response:
    r = parse_req_strict("ShopBuy", req)
    try:
        bundle, shops = economy_dom.shop_buy(account_id_of(req), r.get("ShopBuyInfo") or [])
    except ValueError as e:
        print(f"[ShopBuy] 购买失败: {e}")
        return reply(req, "ShopBuy", {"RewardInfoBundle": economy_dom.empty_bundle(), "ShopInfo": []}, error_type=1)
    return reply(req, "ShopBuy", {"RewardInfoBundle": bundle, "ShopInfo": shops})


@route("ShopSell")
def shop_sell(req: Request) -> Response:
    r = parse_req_strict("ShopSell", req)
    try:
        bundle = economy_dom.shop_sell(account_id_of(req), int(r.get("ShopId") or 0), r.get("ItemInfo") or [])
    except ValueError as e:
        print(f"[ShopSell] 出售失败: {e}")
        return reply(req, "ShopSell", {"RewardInfoBundle": economy_dom.empty_bundle()}, error_type=1)
    return reply(req, "ShopSell", {"RewardInfoBundle": bundle})


@route("CashShopInfo")
def cash_shop_info(req: Request) -> Response:
    now = now_ms()
    return reply(req, "CashShopInfo", {
        "ProductInfo": [],
        "DailyResetTime": next_daily(now),
        "WeeklyResetTime": next_weekly(now),
        "MonthlyResetTime": next_monthly(now),
    })


@route("CashShopPurchaseCountInfo")
def cash_shop_purchase_count_info(req: Request) -> Response:
    return reply(req, "CashShopPurchaseCountInfo", {
        "PurchaseCountInfo": economy_dom.cash_purchase_counts(account_id_of(req)),
    })


@route("CashShopBuy")
def cash_shop_buy(req: Request) -> Response:
    r = parse_req_strict("CashShopBuy", req)
    try:
        bundle = economy_dom.cash_shop_buy(
            account_id_of(req),
            int(r.get("GroupId") or 0),
            list(r.get("BuyInfo") or []),
        )
    except ValueError as e:
        print(f"[CashShopBuy] 失败: {e}")
        return reply(
            req,
            "CashShopBuy",
            {"RewardInfoBundle": economy_dom.empty_bundle(), "FirstAutoReviveSetCharInvenIndex": 0},
            error_type=1,
        )
    return reply(
        req,
        "CashShopBuy",
        {"RewardInfoBundle": bundle, "FirstAutoReviveSetCharInvenIndex": 0},
    )


@route("ChargeCostInfo")
def charge_cost_info(req: Request) -> Response:
    from domain import events_daily as ed_dom
    r = parse_req_optional("ChargeCostInfo", req)
    res = ed_dom.charge_cost_info(account_id_of(req), list(r.get("ElementType") or []))
    return reply(req, "ChargeCostInfo", res)


@route("ShopFavoriteSave")
def shop_favorite_save(req: Request) -> Response:
    r = parse_req_strict("ShopFavoriteSave", req)
    economy_dom.shop_favorite_save(
        account_id_of(req),
        int(r.get("ShopId") or 0),
        int(r.get("ProductId") or 0),
        bool(r.get("IsAdd", True)),
    )
    return reply(req, "ShopFavoriteSave", {})


@route("ShopFavoriteMigration")
def shop_favorite_migration(req: Request) -> Response:
    r = parse_req_strict("ShopFavoriteMigration", req)
    favs = economy_dom.shop_favorite_migration(account_id_of(req), list(r.get("FavoriteInfo") or []))
    return reply(req, "ShopFavoriteMigration", {"FavoriteInfo": favs})
