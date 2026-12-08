# -*- coding: utf-8 -*-
"""客户端契约加载与未实现接口智能兜底（按 client_contracts.json 防空指针 + 安全回填标量）。"""
from __future__ import annotations

import json
import os
import threading

import protocol

HERE = os.path.dirname(os.path.abspath(__file__))
CONTRACTS_PATH = os.path.join(HERE, "data", "client_contracts.json")

_lock = threading.Lock()
_contracts: dict | None = None


def contracts_doc() -> dict:
    global _contracts
    if _contracts is None:
        with _lock:
            if _contracts is None:
                if os.path.isfile(CONTRACTS_PATH):
                    with open(CONTRACTS_PATH, encoding="utf-8") as f:
                        _contracts = json.load(f)
                else:
                    _contracts = {"summary": {}, "endpoints": {}}
    return _contracts


def get_contract(endpoint: str) -> dict | None:
    return (contracts_doc().get("endpoints") or {}).get(str(endpoint or ""))


def _hydrate_submessage(msg_name: str, depth: int = 0, max_depth: int = 3) -> dict:
    """为客户端未判空的 singular submessage 生成合法的非空对象（禁止伪造奖励物品）。"""
    if msg_name == "RewardDBInfoBundle":
        return {}
    return protocol.fill_defaults(msg_name, depth=depth, max_depth=max_depth)


def build_contract_fallback(endpoint: str, req_data: dict | None = None) -> dict:
    """为未实现接口按契约构造默认响应：补全 non_null_submsgs 并安全回填同类型标量字段。"""
    resp_name = protocol.response_name(endpoint)
    obj = protocol.fill_defaults(resp_name)
    c = get_contract(endpoint)
    if not c:
        return obj

    spec = protocol.schema().get(resp_name) or {}
    field_types = {f["name"]: f["type"] for f in (spec.get("fields") or {}).values()}

    for fname in c.get("non_null_submsgs") or []:
        ftype = field_types.get(fname, "")
        if ftype.startswith("message:") and fname not in obj:
            sub_type = ftype[len("message:"):]
            obj[fname] = _hydrate_submessage(sub_type, depth=0, max_depth=3)

    if isinstance(req_data, dict):
        for fname in c.get("echo_fields") or []:
            if fname in req_data and req_data[fname] is not None:
                val = req_data[fname]
                if isinstance(val, (int, float, str, bool)):
                    obj[fname] = val

    return obj
