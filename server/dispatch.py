# -*- coding: utf-8 -*-
"""统一分发：按 `state.mode` 决定"动态生成 / 官方模板 / 空结构"，并协调事务与错误映射。"""
from __future__ import annotations

import json
import traceback

import contracts
import protocol
from config import config
from coverage import coverage
from errors import ServerError
from protocol import build_envelope, response_name
from routes import ROUTES, Request, Response, is_readonly_endpoint
from state.player import player
from store.uow import UnitOfWork
from templates import templates

JSON_HDR = {"Content-Type": "application/json; charset=utf-8"}

FIELD_SCOPED = {
    "MonsterInfo", "HuntingGroundInfo", "HuntingGroundInfoList",
    "FieldMonsterEvent", "PackInGameInfo", "PackPreviewInfo", "Overwhelm",
}

STATIC_ENDPOINTS = {
    "MaintenanceInfo", "ServerInfo", "ServerNowTime", "BalanceVersionCheck",
    "ScheduleInfo", "EventScheduleInfo", "CashShopInfo", "NoticeInfo",
    "StateCheckInfoJson", "UpdateAgeGate", "PolicyInfo", "CouponInfo",
}


def mode() -> str:
    from config import state_mode
    return state_mode()


def is_fresh_account() -> bool:
    """当前存档是否"全新账号"（account.is_fresh 标记）。"""
    import context
    from store.repos import account_repo
    ctx = context.current_context()
    aid = int(ctx.account_id) if (ctx and ctx.account_id) else account_repo.current_account_id()
    acct = account_repo.get_account_by_id(aid) if aid else None
    if acct is not None:
        return bool(acct.get("is_fresh", 1))
    return bool((player.data.get("meta") or {}).get("fresh", True))


def _blank_player_state(obj):
    if not isinstance(obj, dict):
        return obj
    for k in list(obj.keys()):
        if isinstance(obj[k], list):
            obj[k] = []
    return obj


def _response_has_seq(endpoint: str) -> bool:
    spec = protocol.schema().get(endpoint + "Response")
    if not spec:
        return False
    return any(f.get("name") == "Seq" for f in spec["fields"].values())


def _request_seq(endpoint: str, req: Request | None, key: str):
    if req is None or not req.body:
        return None
    try:
        return protocol.parse_request(endpoint, req.body, key).get("Seq")
    except Exception:
        return None


def user_key_of(req: Request | None) -> str:
    import context
    from domain import slots
    if req is not None:
        ctx = getattr(req, "ctx", None)
        if ctx is not None and getattr(ctx, "user_key", ""):
            return str(ctx.user_key)
        if req.user and req.user.get("UserKey"):
            return str(req.user["UserKey"])
    cur = context.current_context()
    if cur is not None and cur.user_key:
        return str(cur.user_key)
    return str(slots.get_active_slot()["user_key"])


def account_id_from_req(req: Request | None) -> int:
    import context
    if req is not None:
        ctx = getattr(req, "ctx", None)
        if ctx is not None and getattr(ctx, "account_id", 0):
            return int(ctx.account_id)
    cur = context.current_context()
    if cur is not None and getattr(cur, "account_id", 0):
        return int(cur.account_id)
    return 0


def _raw_response(endpoint: str, req: Request | None, key: str, raw: bytes) -> bytes:
    if endpoint in FIELD_SCOPED:
        import packdata
        try:
            obj = protocol.decode(response_name(endpoint), raw)
            cleaned = packdata.sanitize(obj, None, endpoint)
            return build_envelope(endpoint, obj=cleaned, key=key)
        except Exception as e:
            print(f"[dispatch] {endpoint} sanitize 失败: {e}")
    if is_fresh_account() and endpoint not in STATIC_ENDPOINTS:
        try:
            obj = protocol.decode(response_name(endpoint), raw)
            cleaned = _blank_player_state(obj)
            if _response_has_seq(endpoint):
                seq0 = _request_seq(endpoint, req, key)
                if seq0 is not None:
                    cleaned["Seq"] = int(seq0)
            return build_envelope(endpoint, obj=cleaned, key=key)
        except Exception as e:
            print(f"[dispatch] {endpoint} 新号清空失败，回退原始模板: {e}")

    if not _response_has_seq(endpoint):
        return build_envelope(endpoint, raw=raw, key=key)
    seq = _request_seq(endpoint, req, key)
    if seq is None:
        return build_envelope(endpoint, raw=raw, key=key)
    try:
        obj = protocol.decode(response_name(endpoint), raw)
    except Exception:
        return build_envelope(endpoint, raw=raw, key=key)
    obj["Seq"] = int(seq)
    return build_envelope(endpoint, obj=obj, key=key)


def envelope(endpoint: str, req: Request | None = None) -> bytes:
    """产出一个接口的响应信封（bytes），不捕获业务/协议异常以便外层事务回滚。"""
    m = mode()
    fn = ROUTES.get(endpoint)
    raw = templates.raw_bytes(endpoint)
    key = user_key_of(req)

    if fn is not None:
        coverage.hit(endpoint, "dynamic")
        return fn(req).body if req is not None else b""
    if raw is not None:
        coverage.hit(endpoint, "template")
        if m == "fresh":
            coverage.hit(endpoint, "gap")
        return _raw_response(endpoint, req, key, raw)
    coverage.hit(endpoint, "empty")
    if m == "fresh":
        coverage.hit(endpoint, "gap")
    req_data = None
    if req is not None and req.body:
        try:
            req_data = protocol.parse_request(endpoint, req.body, key)
        except Exception:
            req_data = None
    return build_envelope(endpoint, obj=contracts.build_contract_fallback(endpoint, req_data), key=key)


def dispatch_raw(endpoint: str, req: Request) -> Response:
    """直接分发请求并向上抛出异常（供 app.py / batch.py 在事务边界内调用）。"""
    fn = ROUTES.get(endpoint)
    if fn is not None:
        coverage.hit(endpoint, "dynamic")
        return fn(req)
    return Response(envelope(endpoint, req), dict(JSON_HDR))


def error_response(endpoint: str, req: Request, exc: Exception) -> Response:
    """将异常安全映射为客户端兼容信封（绝不在错误处理中二次抛错）。"""
    aid = account_id_from_req(req)
    key = ""
    try:
        key = user_key_of(req)
    except Exception:
        key = ""

    if isinstance(exc, ServerError):
        err_type = int(exc.error_type)
        err_msg = str(exc) or exc.default_message
        print(f"[dispatch] {endpoint} aid={aid} errType={err_type} err={err_msg}")
    elif isinstance(exc, ValueError):
        err_type = 1
        err_msg = str(exc) or "invalid request"
        print(f"[dispatch] {endpoint} aid={aid} validation={err_msg}")
    else:
        err_type = -1
        err_msg = "server error"
        print(f"[dispatch] {endpoint} aid={aid} unexpected={type(exc).__name__}: {exc}")
        traceback.print_exc()

    coverage.hit(endpoint, "error")
    return Response(
        build_envelope(endpoint, obj={}, key=key, error_type=err_type, error_message=err_msg),
        dict(JSON_HDR),
    )


def response_error_type(resp: Response) -> int | None:
    try:
        payload = json.loads(resp.body)
        if isinstance(payload, dict):
            et = payload.get("errorType")
            return None if et is None else int(et)
    except Exception:
        pass
    return None


def handle(endpoint: str, req: Request) -> Response:
    """带统一请求级事务保护与错误映射的单请求执行入口。"""
    aid = account_id_from_req(req)
    readonly = is_readonly_endpoint(endpoint)
    try:
        with UnitOfWork(aid, readonly=readonly) as uow:
            resp = dispatch_raw(endpoint, req)
            if not readonly:
                et = response_error_type(resp)
                if et not in (0, None):
                    uow.mark_rollback()
            return resp
    except Exception as exc:
        return error_response(endpoint, req, exc)
