# -*- coding: utf-8 -*-
"""登录链路 + 明文接口（MaintenanceInfo / ServerInfo / ServerNowTime / NoticeInfo）。"""
from __future__ import annotations

from config import config
from protocol import build_envelope, fill_defaults, now_ms, response_name
from state.player import player
from state.store import store
from templates import templates

from . import Request, Response, route

JSON_HDR = {"Content-Type": "application/json; charset=utf-8"}


def _public_base() -> str:
    base = (config.get("public.base_url") or "https://127.0.0.1:8443/").strip()
    return base if base.endswith("/") else base + "/"


def _cookie_headers(token: str | None) -> dict:
    h = dict(JSON_HDR)
    if token:
        h["Set-Cookie"] = f"s={token}; Path=/"
    return h


def _key(req: Request) -> str:
    """加密包的 AES key（来自本次会话的 UserKey）。"""
    return str((req.user or {}).get("UserKey") or "")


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
        "MaintenanceType": 0,          # 0 = 不维护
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
    obj["ConnectType"] = 0             # 0 = 正常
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
        "GameServerInfo": base,                     # ★必须以 / 结尾，客户端直接字符串拼接
        "CdnInfo": cdn,
        "OpenFlag": 0,
        "LogServerInfo": "",                        # 空 = 关闭 loki 日志上报
        "CharServerInfo": str(config.get("server.chat_address", "") or ""),  # 空 = 不连 TCP
        "CouponWebInfo": "",
        "GameDataInfo": gamedata,
        "GameDataVersion": str(config.get("cdn.gamedata_version", "")),
    })
    obj = fill_defaults("ServerInfoResponse")
    obj["InfoList"] = [info]
    return Response(build_envelope("ServerInfo", obj=obj, plain=True), dict(JSON_HDR))


@route("ServerNowTime")
def server_now_time(req: Request) -> Response:
    obj = {"ServerTime": now_ms()}
    return Response(build_envelope("ServerNowTime", obj=obj, plain=True), dict(JSON_HDR))


@route("NoticeInfo")
def notice_info(req: Request) -> Response:
    obj = fill_defaults("NoticeInfoResponse")
    if str(config.get("notice.mode", "empty")) == "template":
        tpl = templates.obj("NoticeInfo")
        if tpl:
            obj = tpl
    return Response(build_envelope("NoticeInfo", obj=obj, plain=True), dict(JSON_HDR))


# ------------------------------------------------------------------ 登录
def _login_user_info(user: dict) -> dict:
    """构造 LoginUser 响应。

    注意：**不能**以官方 LoginUser 模板为底。那份模板是官方一个真实账号的快照
    （OwnerIndex=32010837、UserId=断云轮、Gold=74013、Catalyst=399…），
    只覆盖 player.user 里存在的键，会导致其余资源字段泄漏官方数值
    （表现为新号一进游戏就有金币/催化剂）。

    所以骨架用 fill_defaults（全字段归零），再叠加本机玩家状态。
    """
    obj = fill_defaults("LoginUserResponse")
    if not isinstance(obj.get("UserInfo"), dict) or not obj["UserInfo"]:
        obj["UserInfo"] = fill_defaults("UserDBInfo")
    info = obj["UserInfo"]
    # 玩家状态优先（含 Gold/FreeJewelry/槽位/LastPlayPackId 等）
    info.update({k: v for k, v in player.user.items() if v not in (None, "")})
    # 资源类字段兜底为 0，避免任何模板残留
    for k in ("Gold", "FreeJewelry", "Jewelry", "Catalyst", "Exp", "Mileage",
              "PvpTicket", "FreeHuntingAp", "DatingApFree", "EventApFree",
              "FreeTorchLightAp", "RogueLikeAp", "FishingMultiAp", "FriendshipApFree"):
        info.setdefault(k, 0)
    info.update({
        "OwnerIndex": int(user["OwnerIndex"]),
        "UserId": str(user["UserId"]),
        "UserKey": str(user["UserKey"]),
        "LoginDate": now_ms(),
        "UnregDate": 0,
        "BlockDate": 0,
        "UserType": 0,
    })
    obj["UserInfo"] = info
    obj["NeedsAgeVerification"] = bool(config.get("auth.needs_age_verification", False))
    for k, v in (("AutoTranslateFlag", 1), ("GlobalChatFlag", 1), ("VisualFlag", 1)):
        if k not in obj:
            obj[k] = v
    return obj


@route("LoginUser")
def login_user(req: Request) -> Response:
    # 单机模式：新号也直接建出来（客户端就不会走 JoinUser）
    user = store.ensure_user(config)
    store.touch_login(user)
    token = store.new_session(user)
    obj = _login_user_info(user)
    return Response(build_envelope("LoginUser", obj=obj), _cookie_headers(token))


@route("JoinUser")
def join_user(req: Request) -> Response:
    import starter
    user = store.ensure_user(config)
    store.touch_login(user)
    token = store.new_session(user)
    # 官方"新账号初始内容"：UserInfo + RewardInfoBundle（ViewItemInfo 只在响应里给，不落库）
    obj = {"UserInfo": fill_defaults("UserDBInfo"),
           "RewardInfoBundle": starter.join_reward_bundle()}
    info = obj["UserInfo"]
    info.update({k: v for k, v in player.user.items() if v not in (None, "")})
    info.update({
        "OwnerIndex": int(user["OwnerIndex"]),
        "UserId": str(user["UserId"]),
        "UserKey": str(user["UserKey"]),
        "JoinTime": now_ms(),
        "LoginDate": now_ms(),
        "UserType": 0,
    })
    return Response(build_envelope("JoinUser", obj=obj), _cookie_headers(token))


@route("UpdateAgeGate")
def update_age_gate(req: Request) -> Response:
    return Response(build_envelope("UpdateAgeGate", obj={}, key=_key(req)), dict(JSON_HDR))


@route("StateCheckInfoJson")
def state_check_info_json(req: Request) -> Response:
    """反作弊/设备上报：不是 protobuf 信封，而是一段普通 JSON（客户端 UserDeviceInfo 自解析）。"""
    import json
    body = {"country": str(config.get("market.country", "CN")),
            "errorType": 0, "errorMessage": ""}
    return Response(json.dumps(body, ensure_ascii=False).encode("utf-8"), dict(JSON_HDR))


@route("BalanceVersionCheck")
def balance_version_check(req: Request) -> Response:
    # schema 里没有 BalanceVersionCheckResponse（空消息），客户端只等回调
    return Response(build_envelope("BalanceVersionCheck", obj={}, key=_key(req)), dict(JSON_HDR))
