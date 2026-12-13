# -*- coding: utf-8 -*-
"""路由共用小工具（上下文解析、严格协议解析、信封响应）。"""
from __future__ import annotations

import context
from domain import slots
from errors import ProtocolError
from protocol import build_envelope, parse_request_strict
from routes import Request, Response
from state.player import player

JSON_HDR = {"Content-Type": "application/json; charset=utf-8"}


def key_of(req: Request) -> str:
    ctx = getattr(req, "ctx", None) or context.current_context()
    if ctx is not None and getattr(ctx, "user_key", ""):
        return str(ctx.user_key)
    return str((req.user or {}).get("UserKey") or "")


def account_id_of(req: Request | None = None) -> int:
    ctx = (getattr(req, "ctx", None) if req is not None else None) or context.current_context()
    if ctx is not None and getattr(ctx, "account_id", 0):
        return int(ctx.account_id)
    return int(slots.get_active_slot()["id"])


def parse_req_strict(endpoint: str, req: Request, *, allow_empty: bool = False) -> dict:
    """严格解析客户端请求：非空请求体解析失败一律抛出 ProtocolError 阻断写库。"""
    if not req.body:
        if allow_empty:
            return {}
        raise ProtocolError(f"{endpoint}: empty request body")
    try:
        parsed = parse_request_strict(endpoint, req.body, key_of(req))
    except Exception as e:
        raise ProtocolError(f"{endpoint}: invalid request payload ({e})") from e
    if not isinstance(parsed, dict):
        raise ProtocolError(f"{endpoint}: decoded payload is not an object")
    return parsed


def parse_req_optional(endpoint: str, req: Request) -> dict:
    """允许合法空体的接口使用；但若带有非空请求体且解密/解码失败，同样抛出 ProtocolError。"""
    return parse_req_strict(endpoint, req, allow_empty=True)


def reply(req: Request, endpoint: str, obj: dict, *, error_type: int = 0) -> Response:
    """把对象编码成标准信封（自动用本次会话的 UserKey 加密）。"""
    return Response(build_envelope(endpoint, obj=obj, key=key_of(req), error_type=error_type), dict(JSON_HDR))


def reply_raw(req: Request, endpoint: str, raw: bytes) -> Response:
    """已知 protobuf 字节时直接回（不经对象重编码）。"""
    return Response(build_envelope(endpoint, raw=raw, key=key_of(req)), dict(JSON_HDR))


def serve_section(req: Request, endpoint: str) -> Response:
    """边缘未迁移分节兜底：template 模式且未改过 → 回官方原始字节；否则按状态重编码。"""
    from config import config
    if str(config.get("state.mode", "hybrid")).lower() == "template":
        raw = player.raw_if_clean(endpoint)
        if raw is not None:
            return reply_raw(req, endpoint, raw)
    return reply(req, endpoint, player.section(endpoint))
