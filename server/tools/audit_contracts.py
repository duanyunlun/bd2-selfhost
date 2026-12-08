# -*- coding: utf-8 -*-
"""基于 `client_contracts.json` 对已实现路由做静态契约体检，并输出未实现接口缺口报告。

用法：
    python tools/audit_contracts.py
"""
from __future__ import annotations

import inspect
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER_DIR = os.path.dirname(HERE)
if SERVER_DIR not in sys.path:
    sys.path.insert(0, SERVER_DIR)

CONTRACTS_PATH = os.path.join(SERVER_DIR, "data", "client_contracts.json")


def main() -> int:
    with open(CONTRACTS_PATH, encoding="utf-8") as f:
        doc = json.load(f)
    eps = doc["endpoints"]

    import routes
    loaded = routes.load_routes()

    print("=== [1] 已实现路由静态契约体检 ===")
    packid_gaps = []
    submsg_warnings = []
    for ep in sorted(loaded):
        c = eps.get(ep) or {}
        fn = loaded[ep]
        try:
            src = inspect.getsource(fn)
            mod_src = inspect.getsource(inspect.getmodule(fn))
        except Exception:
            src, mod_src = "", ""

        req_written = set(c.get("req_fields_written") or [])
        if "PackId" in req_written and "PackId" not in src and "pack_id" not in src:
            packid_gaps.append(ep)

        # 检查客户端未判空子消息，是否在当前 handler 或同模块（含 serve_section 模板）里被处理
        nn = list(c.get("non_null_submsgs") or [])
        if nn and "serve_section" not in src:
            missing_nn = [
                f for f in nn
                if f not in src and f not in mod_src and "project_" not in src
            ]
            if missing_nn:
                submsg_warnings.append((ep, missing_nn))

    print(f"已实现路由数: {len(loaded)}")
    print(f"请求写入 PackId 但 handler 未显式读 PackId ({len(packid_gaps)}): {packid_gaps}")
    print(f"未在路由/模块中显式出现的 non_null_submsgs ({len(submsg_warnings)}):")
    for ep, mf in submsg_warnings[:25]:
        print(f"  - {ep}: {mf}")

    print("\n=== [2] 可直接声明式收口的 CRUD 成对接口（未实现部分） ===")
    seen_pairs = set()
    for ep, c in sorted(eps.items()):
        partners = c.get("crud_pair_with") or []
        if not partners or c.get("implemented"):
            continue
        for p in partners:
            key = tuple(sorted((ep, p)))
            if key in seen_pairs:
                continue
            seen_pairs.add(key)
            cp = eps.get(p) or {}
            print(
                f"  {key[0]} <-> {key[1]} | impl=({c.get('implemented')},{cp.get('implemented')}) | "
                f"reqA={list((c.get('req_fields') or {}).keys())} respA={list((c.get('resp_fields') or {}).keys())} | "
                f"reqB={list((cp.get('req_fields') or {}).keys())} respB={list((cp.get('resp_fields') or {}).keys())}"
            )

    print("\n=== [3] 未实现高风险子消息接口（按子系统统计 non_null_submsgs） ===")
    by_sub: dict[str, list[tuple[str, list[str]]]] = {}
    for ep, c in sorted(eps.items()):
        if c.get("implemented") or c.get("category") == "dead_unused":
            continue
        nn = c.get("non_null_submsgs") or []
        if nn:
            by_sub.setdefault(c["subsystem"], []).append((ep, nn))

    for sub, items in sorted(by_sub.items(), key=lambda x: -len(x[1])):
        print(f"  [{sub}] {len(items)} 个含未判空子消息接口:")
        for ep, nn in items[:10]:
            print(f"    - {ep}: non_null={nn}")
        if len(items) > 10:
            print(f"    ... 其余 {len(items) - 10} 个")

    print("\n=== [4] 全量未实现接口分类汇总（不含 dead_unused） ===")
    gap_cats: dict[str, int] = {}
    for ep, c in eps.items():
        if not c.get("implemented") and c.get("category") != "dead_unused":
            gap_cats[c["category"]] = gap_cats.get(c["category"], 0) + 1
    print(" ", gap_cats)
    return 0


if __name__ == "__main__":
    sys.exit(main())
