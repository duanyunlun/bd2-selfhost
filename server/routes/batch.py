# -*- coding: utf-8 -*-
"""批量包：PUT /BatchRequest（统一 UnitOfWork 事务边界）。"""
from __future__ import annotations

import base64
import json
import traceback
from dataclasses import replace

import context
import dispatch
from protocol import FIXED_KEY, FIXED_KEY_PACKETS, PLAIN_PACKETS, aes, now_ms, strip_pkcs7
from routes import Request, Response, route
from store.uow import UnitOfWork

from ._util import account_id_of, key_of

JSON_HDR = {"Content-Type": "application/json; charset=utf-8"}


@route("Batch", "BatchRequest")
def batch_request(req: Request) -> Response:
    key = key_of(req) or dispatch.user_key_of(req)
    try:
        plain = strip_pkcs7(aes.decrypt(req.body.decode("ascii", "ignore").strip(), key))
        text = plain.decode("utf-8", "replace").strip().rstrip("\x00")
        items = json.loads(text)
        if not isinstance(items, list):
            raise ValueError("batch 请求不是 JSON 数组")
    except Exception as e:
        print(f"[Batch] 请求解析失败: {e}")
        return Response(b"[]", dict(JSON_HDR))

    aid = account_id_of(req)
    base_ctx = getattr(req, "ctx", None) or context.current_context()
    owner = int(getattr(base_ctx, "owner_index", 0) or (req.user or {}).get("OwnerIndex") or 0)

    out = []
    failures = []
    with UnitOfWork(aid) as batch_uow:
        for it in items:
            if not isinstance(it, dict):
                continue
            path = str(it.get("path") or "")
            name = path.strip("/")
            if not name:
                continue
            try:
                request_data = it.get("requestData", "")
                if not isinstance(request_data, str):
                    raise ValueError("requestData 必须是 Base64 字符串")
                base64.b64decode(request_data, validate=True)
                if request_data and name not in PLAIN_PACKETS:
                    request_data = aes.encrypt(request_data, FIXED_KEY if name in FIXED_KEY_PACKETS else key)
                sub_ctx = context.RequestContext(
                    account_id=aid,
                    owner_index=owner,
                    user_key=key,
                    uow=batch_uow,
                    now_ms=now_ms(),
                    endpoint=name,
                    is_batch=True,
                )
                sub = replace(req, path=path, endpoint=name, body=request_data.encode("ascii"), ctx=sub_ctx)
                with context.use_context(sub_ctx):
                    body = dispatch.envelope(name, sub)
                payload = json.loads(body)
            except Exception as e:
                traceback.print_exc()
                print(f"[Batch] FAIL path={path} err={e}")
                failures.append(f"{path}:{e}")
                payload = {
                    "packetCode": 0, "errorType": -1, "errorMessage": "server error",
                    "length": 0, "data": "", "serverNowTime": 0, "notify": "", "ip": "",
                }
            out.append({"path": path, "responseData": payload})

    for it in out:
        rd = it.get("responseData") or {}
        if rd.get("errorType") not in (0, None):
            failures.append(f"{it.get('path')}:errorType={rd.get('errorType')}")

    if failures:
        print(f"[Batch] 失败 {len(failures)} 项: " + ", ".join(failures[:10]))
    print(f"[Batch] 请求 {len(items)} 项 -> 回 {len(out)} 项，失败 {len(failures)}")
    return Response(json.dumps(out, ensure_ascii=False).encode("utf-8"), dict(JSON_HDR))
