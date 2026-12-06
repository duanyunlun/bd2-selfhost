# -*- coding: utf-8 -*-
"""fresh_boot_check：按冷启动顺序打一遍接口，报告"哪一步缺什么"。

配合 `state.mode=fresh` + `tools/seed_fresh.py` 用：
    python app.py --port 8443          # config.state.mode = fresh
    python tools/fresh_boot_check.py

输出：每个端点的 200/解析/errorType 情况 + 失败清单 + 服务端实际用了模板还是动态。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "tools"))

import protocol  # noqa: E402
from gen_coldstart import BATCH_PATHS, ORDER  # noqa: E402
from golden_test import Client, decode_envelope  # noqa: E402
from smoke_check import default_req  # noqa: E402


def check(client: Client, ep: str) -> tuple[bool, str]:
    try:
        if ep == "StateCheckInfoJson":
            # 非 protobuf：普通 JSON POST
            import urllib.request
            req = urllib.request.Request(client.base + ep,
                                         data=b'{"seq":1}', method="POST",
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=10) as r:
                body = r.read()
            return (r.status == 200), f"{len(body)}B"
        body = protocol.aes.encrypt(default_req(ep).decode(), client.user_key).encode()
        status, _, env = client.put(ep, body)
    except Exception as e:
        return False, f"请求异常: {e}"
    if status != 200 or not isinstance(env, dict):
        return False, f"HTTP {status}"
    if env.get("errorType") != 0:
        return False, f"errorType={env.get('errorType')}"
    try:
        inner, raw = decode_envelope(ep, env, client)
        protocol.decode(ep + "Response", raw)
        if env.get("length") != len(inner):
            return False, "length 不一致"
    except Exception as e:
        return False, f"解析失败: {e}"
    return True, f"{len(raw)}B"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8443")
    args = ap.parse_args()

    from config import config
    print(f"state.mode = {config.get('state.mode')}")

    client = Client(args.url)
    ok, msg = client.login()
    print(f"[login] {msg}")
    if not ok:
        sys.exit(2)

    rows = []
    for method, ep, note in ORDER:
        if method == "BATCH":
            items = [{"path": "/" + e, "requestData": default_req(e).decode()}
                     for e in BATCH_PATHS]
            body = protocol.aes.encrypt(json.dumps(items, ensure_ascii=False),
                                        client.user_key).encode()
            status, _, arr = client.put("BatchRequest", body)
            if status != 200 or not isinstance(arr, list):
                rows.append(("BatchRequest", False, f"HTTP {status}"))
                continue
            bad = 0
            for it in arr:
                rd = it.get("responseData") or {}
                n = str(it.get("path", "")).strip("/")
                try:
                    inner, raw = decode_envelope(n, rd, client)
                    protocol.decode(n + "Response", raw)
                    if rd.get("errorType") != 0:
                        bad += 1
                except Exception:
                    bad += 1
            rows.append(("BatchRequest(58)", bad == 0, f"{bad} 项异常"))
            continue
        good, detail = check(client, ep)
        rows.append((ep, good, detail))

    print()
    for ep, good, detail in rows:
        print(f"  {'PASS' if good else 'FAIL'} {ep:26s} {detail}")
    n = sum(1 for _, g, _ in rows if g)
    print(f"\nfresh_boot: {n}/{len(rows)}")

    cov_path = os.path.join(HERE, "state", "coverage.json")
    try:
        cov = json.load(open(cov_path, encoding="utf-8")).get("endpoints", {})
        gaps = [ep for ep, r in cov.items() if int(r.get("gap", 0)) > 0]
        templ = [ep for ep, r in cov.items()
                 if int(r.get("template", 0)) > 0]
        print(f"运行期：走模板 {len(templ)} 个，记缺口 {len(gaps)} 个")
        if gaps:
            print("  缺口: " + ", ".join(sorted(gaps)[:20]))
    except Exception:
        pass

    sys.exit(0 if n == len(rows) else 1)


if __name__ == "__main__":
    main()
