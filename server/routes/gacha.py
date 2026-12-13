# -*- coding: utf-8 -*-
"""抽卡与卡池保底/自选/点数兑换/日志路由（薄路由适配层 -> domain.gacha）。"""
from __future__ import annotations

from domain import economy as economy_dom
from domain import gacha as gacha_dom
from protocol import parse_request
from routes import Request, Response, route

from store.uow import UnitOfWork

from ._util import account_id_of, key_of, parse_req_optional, reply


def _req(ep: str, req: Request) -> dict:
    return parse_req_optional(ep, req)


@route("GachaInfo")
def gacha_info(req: Request) -> Response:
    return reply(req, "GachaInfo", gacha_dom.get_gacha_info(account_id_of(req)))


@route("GachaBuy")
def gacha_buy(req: Request) -> Response:
    r = _req("GachaBuy", req)
    try:
        res = gacha_dom.buy_gacha(
            account_id_of(req),
            int(r.get("Id") or 0),
            int(r.get("BuyType") or 1),
            list(r.get("UseGachaTicketInfo") or []),
            int(r.get("CharElementType") or 0),
        )
    except ValueError as e:
        print(f"[GachaBuy] 失败: {e}")
        return reply(req, "GachaBuy", {"RewardInfoBundle": economy_dom.empty_bundle()}, error_type=1)
    return reply(req, "GachaBuy", res)


@route("GachaMultiBuy")
def gacha_multi_buy(req: Request) -> Response:
    r = _req("GachaMultiBuy", req)
    aid = account_id_of(req)
    gids = [int(x) for x in (r.get("Id") or []) if int(x)]
    results = []
    try:
        with UnitOfWork(aid):
            for gid in gids:
                results.append(gacha_dom.buy_gacha(aid, gid, 1))
    except ValueError as e:
        print(f"[GachaMultiBuy] 失败: {e}")
        return reply(req, "GachaMultiBuy", {"Results": []}, error_type=1)
    return reply(req, "GachaMultiBuy", {"Results": results})


@route("GachaSelectionSave")
def gacha_selection_save(req: Request) -> Response:
    r = _req("GachaSelectionSave", req)
    gacha_dom.save_selection(account_id_of(req), list(r.get("GachaSelectionInfo") or []))
    return reply(req, "GachaSelectionSave", {})


@route("GachaPointExchange")
def gacha_point_exchange(req: Request) -> Response:
    r = _req("GachaPointExchange", req)
    try:
        bundle = gacha_dom.point_exchange(
            account_id_of(req),
            int(r.get("GroupId") or 0),
            int(r.get("SelectItemId") or 0),
        )
    except ValueError as e:
        print(f"[GachaPointExchange] 失败: {e}")
        return reply(req, "GachaPointExchange", {"RewardInfoBundle": economy_dom.empty_bundle()}, error_type=1)
    return reply(req, "GachaPointExchange", {"RewardInfoBundle": bundle})


@route("GachaPointManualExchange")
def gacha_point_manual_exchange(req: Request) -> Response:
    r = _req("GachaPointManualExchange", req)
    try:
        bundle = gacha_dom.point_manual_exchange(
            account_id_of(req),
            int(r.get("GroupId") or 0),
            int(r.get("Count") or 0),
        )
    except ValueError as e:
        print(f"[GachaPointManualExchange] 失败: {e}")
        return reply(req, "GachaPointManualExchange", {"RewardInfoBundle": economy_dom.empty_bundle()}, error_type=1)
    return reply(req, "GachaPointManualExchange", {"RewardInfoBundle": bundle})


@route("GachaLog")
def gacha_log(req: Request) -> Response:
    r = _req("GachaLog", req)
    return reply(req, "GachaLog", gacha_dom.get_gacha_log(account_id_of(req), int(r.get("LastLogTime") or 0)))
