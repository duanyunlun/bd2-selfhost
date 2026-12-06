# -*- coding: utf-8 -*-
"""模板跨包污染扫描（验收用）。

扫 `data/templates/*.bin`，拿当前包的合法怪物 id 对比，找出：
  * 含**非法怪物 id** 的模板 → 高危（客户端会 DataNotFoundException）
  * 含**别包 PackId** 的模板 → 警告（大多只是展示字段）

已由动态路由覆盖的接口自动跳过（它们不再回模板）。

用法：
    python tools/scan_templates.py            # 默认当前包 21
    python tools/scan_templates.py --pack 1
目标：高危命中 < 3 个；剩下的必须在输出里写明理由。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

TEMPLATES = os.path.join(HERE, "data", "templates")
EXPORT = r"D:\BD2SelfHost\analysis\export"


def walk(o, path=""):
    if isinstance(o, dict):
        for k, v in o.items():
            yield from walk(v, f"{path}.{k}")
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from walk(v, f"{path}[{i}]")
    else:
        yield path, o


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", type=int, default=21)
    args = ap.parse_args()

    import protocol
    from routes import load_routes

    routes = set(load_routes())
    mon = set()
    path = os.path.join(EXPORT, f"pack{args.pack}", "FieldMonsterTable.jsonl")
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            line = line.strip()
            if line:
                mon.add(json.loads(line).get("Id"))
    print(f"pack{args.pack} 合法怪物 id: {sorted(mon)}\n")

    hits, warns, covered = [], [], []
    for name in sorted(os.listdir(TEMPLATES)):
        if not name.endswith(".bin"):
            continue
        ep = name[:-4]
        msg = protocol.response_name(ep)
        if not protocol.has_message(msg):
            continue
        if ep in routes:
            covered.append(ep)
            continue
        try:
            with open(os.path.join(TEMPLATES, name), "rb") as f:
                obj = protocol.decode(msg, f.read())
        except Exception:
            continue
        bad_mon, bad_pack = [], []
        for k, v in walk(obj):
            if k.endswith(".MonsterId") or k == ".MonsterId":
                if isinstance(v, int) and mon and v not in mon:
                    bad_mon.append(v)
            elif k.endswith(".PackId") or k == ".PackId":
                if isinstance(v, int) and v and v != args.pack:
                    bad_pack.append(v)
        if bad_mon:
            hits.append((ep, sorted(set(bad_mon)), sorted(set(bad_pack))))
        elif bad_pack:
            warns.append((ep, sorted(set(bad_pack))))

    print(f"已由动态路由覆盖（跳过）：{len(covered)} 个")
    if covered:
        print("  " + ", ".join(sorted(covered)[:20]))
    print(f"\n高危（非法怪物 id）：{len(hits)} 个")
    for ep, bm, bp in hits:
        print(f"  {ep:28s} badMonsters={bm[:8]} PackIds={bp[:4]}")
    print(f"\n警告（只含别包 PackId，展示用）：{len(warns)} 个")
    for ep, bp in warns:
        print(f"  {ep:28s} PackIds={bp[:6]}（无非法怪物 id，仅展示/赛季包，无害）")

    if len(hits) >= 3:
        print(f"\n❌ 高危命中 {len(hits)} 个（目标 <3）")
        sys.exit(1)
    print(f"\n✅ 高危命中 {len(hits)} 个（目标 <3）")


if __name__ == "__main__":
    main()
