# -*- coding: utf-8 -*-
"""路由共用小工具。"""
from __future__ import annotations

from protocol import build_envelope
from routes import Request, Response
from state.player import player

JSON_HDR = {"Content-Type": "application/json; charset=utf-8"}


def key_of(req: Request) -> str:
    return str((req.user or {}).get("UserKey") or "")


def reply(req: Request, endpoint: str, obj: dict) -> Response:
    """把对象编码成标准信封（自动用本次会话的 UserKey 加密）。"""
    return Response(build_envelope(endpoint, obj=obj, key=key_of(req)), dict(JSON_HDR))


def reply_raw(req: Request, endpoint: str, raw: bytes) -> Response:
    """已知 protobuf 字节时直接回（不经对象重编码）。"""
    return Response(build_envelope(endpoint, raw=raw, key=key_of(req)), dict(JSON_HDR))


def serve_section(req: Request, endpoint: str) -> Response:
    """template 模式且状态没改过 → 回官方原始字节；否则按当前状态重编码。"""
    from config import config
    if str(config.get("state.mode", "hybrid")).lower() == "template":
        raw = player.raw_if_clean(endpoint)
        if raw is not None:
            return reply_raw(req, endpoint, raw)
    return reply(req, endpoint, player.section(endpoint))
