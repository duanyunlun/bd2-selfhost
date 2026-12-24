# -*- coding: utf-8 -*-
"""登录链路 + 明文接口（MaintenanceInfo / ServerInfo / ServerNowTime / NoticeInfo）。"""
from __future__ import annotations

import json
import os

import live_ops
import projectors
from config import config
from domain import slots
from protocol import build_envelope, fill_defaults, now_ms, parse_request
from state.store import store
from store.repos import account_repo
from templates import templates

from . import Request, Response, route
from ._util import JSON_HDR, key_of, parse_req_optional, reply

_MANIFEST_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "client",
    "manifest.json",
)
_manifest_ver_cache: tuple[float, str] = (-1.0, "")


def _parse_ver_tuple(ver: str) -> tuple[int, ...]:
    parts: list[int] = []
    for seg in str(ver or "").strip().split("."):
        try:
            parts.append(int(seg))
        except ValueError:
            break
    return tuple(parts)


def _effective_client_version() -> str:
    global _manifest_ver_cache
    cfg_ver = str(config.get("market.client_version", "2.41.13") or "2.41.13").strip()
    mf_ver = ""
    try:
        mt = os.path.getmtime(_MANIFEST_PATH)
        if mt == _manifest_ver_cache[0]:
            mf_ver = _manifest_ver_cache[1]
        else:
            with open(_MANIFEST_PATH, encoding="utf-8-sig") as f:
                mf = json.load(f) or {}
            mf_ver = str(mf.get("client_version") or "").strip()
            _manifest_ver_cache = (mt, mf_ver)
    except OSError:
        pass
    except Exception:
        pass
    if mf_ver and _parse_ver_tuple(mf_ver) > _parse_ver_tuple(cfg_ver):
        return mf_ver
    return cfg_ver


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
        "Version": _effective_client_version(),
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
    cdn = ((config.get("public.cdn_url") or "").strip() or (base + "cdn/ServerData")).rstrip("/")
    gamedata = ((config.get("public.gamedata_url") or "").strip() or (base + "gamedata")).rstrip("/")

    chat_addr = str(config.get("server.chat_address", "") or "")
    if not chat_addr and bool(config.get("tcp_gateway.enabled", True)):
        chat_addr = f"{config.get('tcp_gateway.public_host', '127.0.0.1')}:{int(config.get('tcp_gateway.port', 9900))}"
    info = fill_defaults("ServerInfoResponse.Types.ServerInfo")
    info.update({
        "Region": int(config.get("server.region", 1)),
        "GameServerInfo": base,
        "CdnInfo": cdn,
        "OpenFlag": 0,
        "LogServerInfo": "",
        "CharServerInfo": chat_addr,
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
    r = parse_req_optional("NoticeDetailInfo", req)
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


# ------------------------------------------------------------------ 登录（单机绑定当前槽位；联机支持按 AccessToken 隔离多账号）
def _resolve_login_account(req: Request, ep: str) -> dict | None:
    from protocol import FIXED_KEY
    from store.repos import auth_repo, multiplayer_repo
    access_token = ""
    if req and req.body:
        try:
            parsed = parse_request(ep, req.body, FIXED_KEY)
            access_token = str(parsed.get("AccessToken") or "").strip()
        except Exception:
            access_token = ""
    tok_prefix = (access_token[:12] + "...") if len(access_token) > 12 else (access_token or "<empty>")
    resolved = None
    source = "active_slot"
    if access_token:
        # 1) 优先匹配统一认证系统签发的 game_token（无论角色一律进入其名下绑定存档）
        auth_u = auth_repo.get_by_game_token(access_token)
        if auth_u is not None:
            acct = account_repo.get_account_by_id(int(auth_u["account_id"]))
            if acct is not None:
                resolved = acct
                source = f"auth:{auth_u['username']}"
            elif auth_u["role"] == "admin":
                resolved = slots.get_active_slot()
                source = f"auth:{auth_u['username']}(fallback)"
        # 2) 兼容多账号映射或测试用 multi: 前缀
        if resolved is None:
            mapped = multiplayer_repo.resolve_account_by_token(access_token)
            if mapped is not None:
                resolved = mapped
                source = "multiplayer_map"
        if resolved is None and access_token.startswith("bd2u_"):
            print(f"[{ep}] REJECTED stale/unknown bd2u_ token={tok_prefix}")
            return None
        if resolved is None and (bool(config.get("auth.multi_account", False)) or access_token.startswith("multi:")):
            uid = access_token[6:] if access_token.startswith("multi:") else ""
            resolved = slots.create_peer_account(access_token, user_id=uid)
            source = "multi_prefix"
    if resolved is None:
        resolved = slots.get_active_slot()
    print(
        f"[{ep}] token={tok_prefix} source={source} -> "
        f"account_id={resolved['id']} owner={resolved['owner_index']} "
        f"user={resolved['user_id']} pack={resolved.get('last_play_pack')}"
    )
    return resolved


@route("LogoutUser")
def logout_user(req: Request) -> Response:
    if req.session_token:
        store.revoke_session(req.session_token)
    return reply(req, "LogoutUser", {})


@route("LoginUser")
def login_user(req: Request) -> Response:
    from domain import economy as economy_dom
    from domain import events_daily as ed_dom
    from domain import mail_shop as mail_dom
    from domain import mission_tracker
    from domain import singleplayer_qol as qol_dom
    from domain import social_life as sl_dom
    from domain import world_quest as world_dom
    from domain import side_fishing_ib
    acct = _resolve_login_account(req, "LoginUser")
    if acct is None:
        return Response(build_envelope("LoginUser", obj={}, error_type=2), dict(JSON_HDR))
    aid = int(acct["id"])
    ed_dom.ensure_daily_reset(aid)
    sl_dom.backfill_friendship_episode_event_rewards(aid)
    qol_dom.sync_costume_prestige_designs(aid)
    economy_dom.sync_prestige_skin_lobby_items(aid)
    economy_dom.sanitize_unshipped_lobby_items(aid)
    side_fishing_ib.sanitize_fishing_state(aid)
    economy_dom.unpack_stale_wrapper_boxes(aid)
    mail_dom.sanitize_unsafe_mail_items(aid)
    world_dom.sync_unlocked_next_packs(aid)
    mission_tracker.on_login(aid)
    user = store.user_for_account(acct)
    store.touch_login(user)
    account_repo.touch_login(aid)
    token = store.new_session(user)
    obj = projectors.project_login_user(aid)
    return Response(build_envelope("LoginUser", obj=obj), _cookie_headers(token))


@route("JoinUser")
def join_user(req: Request) -> Response:
    from domain import mission_tracker
    acct = _resolve_login_account(req, "JoinUser")
    if acct is None:
        return Response(build_envelope("JoinUser", obj={}, error_type=2), dict(JSON_HDR))
    aid = int(acct["id"])
    user = store.user_for_account(acct)
    store.touch_login(user)
    account_repo.touch_login(aid)
    mission_tracker.on_login(aid)
    token = store.new_session(user)
    obj = projectors.project_join_user(aid)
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
