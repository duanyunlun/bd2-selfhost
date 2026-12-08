# -*- coding: utf-8 -*-
"""登录链路 + 明文接口（MaintenanceInfo / ServerInfo / ServerNowTime / NoticeInfo）。"""
from __future__ import annotations

import live_ops
import projectors
from config import config
from domain import slots
from protocol import build_envelope, fill_defaults, now_ms, parse_request
from state.store import store
from store.repos import account_repo
from templates import templates

from . import Request, Response, route
from ._util import JSON_HDR, key_of, reply


def _public_base() -> str:
    base = (config.get("public.base_url") or "https://127.0.0.1:8443/").strip()
    return base if base.endswith("/") else base + "/"


def _cookie_headers(token: str | None) -> dict:
    h = dict(JSON_HDR)
    if token:
        h["Set-Cookie"] = f"s={token}; Path=/"
    return h


# ------------------------------------------------------------------ 明文四件套
@route("MaintenanceInfo")
def maintenance_info(req: Request) -> Response:
    obj = fill_defaults("MaintenanceInfoResponse")
    tpl = (templates.obj("MaintenanceInfo") or {}).get("MarketInfo") or {}
    market = obj.get("MarketInfo") or {}
    market.update({
        "MarketType": int(config.get("market.type", 6)),
        "Version": str(config.get("market.client_version", "2.40.16")),
        "BundleVersion": str(config.get("cdn.version", "")),
        "BundleVersionSd": str(config.get("cdn.version_sd", "")),
        "MaintenanceType": 0,
        "IsBundleUpdate": False,
        "Date": str(tpl.get("Date") or ""),
        "Notice": "",
        "MaintenanceUrl": "",
        "UseMaintenanceUrl": 0,
        "DownloadUrl": str(tpl.get("DownloadUrl") or "https://www.browndust2.com/"),
        "UseDsa": int(tpl.get("UseDsa", 2)),
        "IsStoreReviewMode": False,
        "IsCensorship": False,
    })
    obj["MarketInfo"] = market
    obj["ServerConnectInfo"] = ""
    obj["ConnectType"] = 0
    obj["UserType"] = 0
    return Response(build_envelope("MaintenanceInfo", obj=obj, plain=True), dict(JSON_HDR))


@route("ServerInfo")
def server_info(req: Request) -> Response:
    base = _public_base()
    cdn = (config.get("public.cdn_url") or "").strip() or (base + "cdn/ServerData")
    gamedata = (config.get("public.gamedata_url") or "").strip() or (base + "gamedata")

    info = fill_defaults("ServerInfoResponse.Types.ServerInfo")
    info.update({
        "Region": int(config.get("server.region", 1)),
        "GameServerInfo": base,
        "CdnInfo": cdn,
        "OpenFlag": 0,
        "LogServerInfo": "",
        "CharServerInfo": str(config.get("server.chat_address", "") or ""),
        "CouponWebInfo": "",
        "GameDataInfo": gamedata,
        "GameDataVersion": str(config.get("cdn.gamedata_version", "")),
    })
    obj = fill_defaults("ServerInfoResponse")
    obj["InfoList"] = [info]
    return Response(build_envelope("ServerInfo", obj=obj, plain=True), dict(JSON_HDR))


@route("ServerNowTime")
def server_now_time(req: Request) -> Response:
    return Response(build_envelope("ServerNowTime", obj={"ServerTime": now_ms()}, plain=True), dict(JSON_HDR))


@route("NoticeInfo")
def notice_info(req: Request) -> Response:
    obj = fill_defaults("NoticeInfoResponse")
    nc = live_ops.get_notice_config()
    mode = str(nc.get("mode") or config.get("notice.mode", "template"))
    if mode == "custom":
        obj["NoticeInfo"] = list(nc.get("items") or [])
    elif mode == "template":
        tpl = templates.obj("NoticeInfo")
        if tpl:
            obj = tpl
    return Response(build_envelope("NoticeInfo", obj=obj, plain=True), dict(JSON_HDR))


@route("NoticeDetailInfo")
def notice_detail_info(req: Request) -> Response:
    try:
        r = parse_request("NoticeDetailInfo", req.body, key_of(req))
    except Exception:
        r = {}
    nid = int(r.get("NoticeId") or 0)
    nc = live_ops.get_notice_config()
    candidates = list(nc.get("items") or [])
    if str(nc.get("mode") or "template") == "template":
        tpl = templates.obj("NoticeInfo") or {}
        if tpl.get("NoticeInfo"):
            candidates = list(tpl["NoticeInfo"])
    found = next((dict(n) for n in candidates if int(n.get("Id") or 0) == nid), None)
    if found is None:
        found = fill_defaults("NoticeDBInfo")
        found["Id"] = nid
    return reply(req, "NoticeDetailInfo", {"NoticeInfo": found})


# ------------------------------------------------------------------ 登录（永远绑定当前激活存档槽位）
@route("LoginUser")
def login_user(req: Request) -> Response:
    from domain import events_daily as ed_dom
    acct = slots.get_active_slot()
    aid = int(acct["id"])
    ed_dom.ensure_daily_reset(aid)
    user = store.user_for_account(acct)
    store.touch_login(user)
    account_repo.touch_login(aid)
    token = store.new_session(user)
    obj = projectors.project_login_user(aid)
    return Response(build_envelope("LoginUser", obj=obj), _cookie_headers(token))


@route("JoinUser")
def join_user(req: Request) -> Response:
    acct = slots.get_active_slot()
    user = store.user_for_account(acct)
    store.touch_login(user)
    account_repo.touch_login(int(acct["id"]))
    token = store.new_session(user)
    obj = projectors.project_join_user(int(acct["id"]))
    return Response(build_envelope("JoinUser", obj=obj), _cookie_headers(token))


@route("UpdateAgeGate")
def update_age_gate(req: Request) -> Response:
    return Response(build_envelope("UpdateAgeGate", obj={}, key=key_of(req)), dict(JSON_HDR))


@route("StateCheckInfoJson")
def state_check_info_json(req: Request) -> Response:
    import json
    body = {"country": str(config.get("market.country", "CN")), "errorType": 0, "errorMessage": ""}
    return Response(json.dumps(body, ensure_ascii=False).encode("utf-8"), dict(JSON_HDR))


@route("BalanceVersionCheck")
def balance_version_check(req: Request) -> Response:
    return Response(build_envelope("BalanceVersionCheck", obj={}, key=key_of(req)), dict(JSON_HDR))
