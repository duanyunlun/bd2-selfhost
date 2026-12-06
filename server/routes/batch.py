# -*- coding: utf-8 -*-
"""批量包：PUT /BatchRequest（客户端也有时写 /Batch）。

请求：Base64( AES( JSON([{path, requestData}, ...]) ) )
响应：JSON 数组 [{"path": "/CharInfo", "responseData": {信封}}, ...]
      path 必须与请求完全一致（含前导 '/'），未知 path 会被客户端静默忽略。
"""
from __future__ import annotations

import base64
import json
import traceback
from dataclasses import replace

import dispatch
from protocol import FIXED_KEY, FIXED_KEY_PACKETS, PLAIN_PACKETS, aes, strip_pkcs7
from routes import Request, Response, route

JSON_HDR = {"Content-Type": "application/json; charset=utf-8"}


@route("Batch", "BatchRequest")
def batch_request(req: Request) -> Response:
    key = dispatch.user_key_of(req)
    try:
        plain = strip_pkcs7(aes.decrypt(req.body.decode("ascii", "ignore").strip(), key))
        text = plain.decode("utf-8", "replace").strip().rstrip("\x00")
        items = json.loads(text)
        if not isinstance(items, list):
            raise ValueError("batch 请求不是 JSON 数组")
    except Exception as e:
        print(f"[Batch] 请求解析失败: {e}")
        return Response(b"[]", dict(JSON_HDR))

    out = []
    failures = []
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
            # 外层已经解密，子请求内容是 Base64。转成现有单请求路由接受的格式。
            base64.b64decode(request_data, validate=True)
            if request_data and name not in PLAIN_PACKETS:
                request_data = aes.encrypt(request_data, FIXED_KEY if name in FIXED_KEY_PACKETS else key)
            sub = replace(req, path=path, endpoint=name, body=request_data.encode("ascii"))
            body = dispatch.envelope(name, sub)
            payload = json.loads(body)
        except Exception as e:
            traceback.print_exc()
            print(f"[Batch] FAIL path={path} err={e}")
            failures.append(f"{path}:{e}")
            payload = {"packetCode": 0, "errorType": -1, "errorMessage": "server error",
                       "length": 0, "data": "", "serverNowTime": 0, "notify": "", "ip": ""}
        out.append({"path": path, "responseData": payload})

    for it in out:
        rd = it.get("responseData") or {}
        if rd.get("errorType") not in (0, None):
            failures.append(f"{it.get('path')}:errorType={rd.get('errorType')}")

    if failures:
        print(f"[Batch] 失败 {len(failures)} 项: " + ", ".join(failures[:10]))
    print(f"[Batch] 请求 {len(items)} 项 -> 回 {len(out)} 项，失败 {len(failures)}")
    return Response(json.dumps(out, ensure_ascii=False).encode("utf-8"), dict(JSON_HDR))
