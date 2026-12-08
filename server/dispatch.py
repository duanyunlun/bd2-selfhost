# -*- coding: utf-8 -*-
"""统一分发：按 `state.mode` 决定"动态生成 / 官方模板 / 空结构"。

mode 语义
---------
template : 状态没被改过就回官方 protobuf 字节（保底），改过的才按状态重编码
hybrid   : 有 handler 的端点走动态生成；没有的回模板（默认，过渡态）
fresh    : 同 hybrid，但**不回模板也算缺口**（记进 coverage，供覆盖率报告用）
"""
from __future__ import annotations

import traceback

import contracts
import protocol
from config import config
from coverage import coverage
from protocol import build_envelope, fill_defaults, response_name
from routes import ROUTES, Request, Response
from state.player import player
from state.store import store
from templates import templates

JSON_HDR = {"Content-Type": "application/json; charset=utf-8"}

# 这些接口的模板来自特定包，回模板前必须过滤掉别包内容
FIELD_SCOPED = {"MonsterInfo", "HuntingGroundInfo", "HuntingGroundInfoList",
                "FieldMonsterEvent", "PackInGameInfo", "PackPreviewInfo", "Overwhelm"}

# 模板内容对所有玩家完全相同（公告/维护/排期/商店目录），新号也可以直接回模板。
# 不在此表里的端点，模板都带**官方那个真实账号的进度**——新号必须清空后再回，
# 否则会"掺进旧内容"（例如图鉴已收集、活动任务已领、狩猎派遣在跑）。
STATIC_ENDPOINTS = {
    "MaintenanceInfo", "ServerInfo", "ServerNowTime", "BalanceVersionCheck",
    "ScheduleInfo", "EventScheduleInfo", "CashShopInfo", "NoticeInfo",
    "StateCheckInfoJson", "UpdateAgeGate", "PolicyInfo", "CouponInfo",
}


def mode() -> str:
    m = str(config.get("state.mode", "hybrid") or "hybrid").lower()
    return m if m in ("template", "hybrid", "fresh") else "hybrid"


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
    """把模板里的玩家进度清掉：所有顶层列表字段置空。

    只用于"新号 + 该端点没有专门路由"的回退路径；静态端点不走这里。
    """
    if not isinstance(obj, dict):
        return obj
    for k in list(obj.keys()):
        if isinstance(obj[k], list):
            obj[k] = []
    return obj


def _dirty(endpoint: str) -> bool:
    return endpoint in (player.data.get("meta", {}).get("dirty") or [])


def _response_has_seq(endpoint: str) -> bool:
    spec = protocol.schema().get(endpoint + "Response")
    if not spec:
        return False
    return any(f.get("name") == "Seq" for f in spec["fields"].values())


def _request_seq(endpoint: str, req: Request | None, key: str):
    """取请求里的 Seq（只有极少数响应消息有 Seq 字段：RecipeInfo / FieldObjectResearch）。"""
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


def _seq_patch(endpoint: str, req: Request | None, key: str, raw: bytes) -> bytes:
    """有 Seq 字段的响应按请求回填。"""
    if not _response_has_seq(endpoint):
        return raw
    seq = _request_seq(endpoint, req, key)
    if seq is None:
        return raw
    obj = protocol.decode(response_name(endpoint), raw)
    obj["Seq"] = int(seq)
    return build_envelope(endpoint, obj=obj, key=key)


def _raw_response(endpoint: str, req: Request | None, key: str, raw: bytes) -> bytes:
    """官方字节 → 信封；有 Seq 字段的按请求回填（只对 RecipeInfo/FieldObjectResearch）。

    新号 + 非静态端点：先清空模板里的玩家进度列表，避免旧账号内容掺进来。
    """
    if endpoint in FIELD_SCOPED:
        # 全局保险：模板来自别的包，先剔掉非法怪物 id / 别包 HuntingGroundInfo
        import packdata
        try:
            obj = protocol.decode(response_name(endpoint), raw)
            cleaned = packdata.sanitize(obj, None, endpoint)
            return build_envelope(endpoint, obj=cleaned, key=key)
        except Exception as e:
            print(f"[dispatch] {endpoint} sanitize 失败: {e}")
    # 新号：模板里带的官方玩家进度必须清掉（静态端点除外）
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
    """产出一个接口的响应信封（bytes）。Batch 与单请求共用。

    handler 永远优先（template 模式的"回官方字节"由 `_util.serve_section` 内部决定）；
    没有 handler 的端点才回官方模板，fresh 模式把这种回退记成缺口。
    """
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


def handle(endpoint: str, req: Request) -> Response:
    try:
        fn = ROUTES.get(endpoint)
        if fn is not None:
            return fn(req)
        return Response(envelope(endpoint, req), dict(JSON_HDR))
    except Exception:
        traceback.print_exc()
        coverage.hit(endpoint, "error")
        return Response(build_envelope(endpoint, obj={}, key=user_key_of(req),
                                       error_type=-1, error_message="server error"),
                        dict(JSON_HDR))
