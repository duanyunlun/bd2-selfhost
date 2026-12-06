# -*- coding: utf-8 -*-
"""生成 data/packet_codes.json（接口名 -> packetCode）。

两个来源，按可信度合并：
  1. 客户端枚举 Proto.Net.PacketCodeTypeProto.Types.PacketCodeType（只读反编译源码）
  2. fixtures/*.json 里官方响应的 envelope.packetCode（实测值，优先级更高）

用法：python tools/gen_packet_codes.py
"""
from __future__ import annotations

import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(HERE)
DEFAULT_ENUM = r"D:\Work\Unity\UnitySandbox2022\Assets\Scripts\ILSpy\Proto\Net\PacketCodeTypeProto.cs"
FIXTURES = os.path.join(ROOT, "fixtures")
OUT = os.path.join(HERE, "data", "packet_codes.json")


def read_enum(path: str) -> dict[str, int]:
    with open(path, encoding="utf-8-sig") as f:
        src = f.read()
    pairs = re.findall(r"^\s*([A-Za-z_]\w*) = (\d+),", src, re.M)
    return {k: int(v) for k, v in pairs}


def read_fixture_codes() -> dict[str, int]:
    codes: dict[str, int] = {}
    for p in sorted(glob.glob(os.path.join(FIXTURES, "*.json"))):
        name = os.path.splitext(os.path.basename(p))[0]
        if name.startswith("_") or name.startswith(("common-dbdata", "news_thum")):
            continue
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
        except Exception:
            continue
        r = d.get("response")
        if not isinstance(r, dict):
            continue
        env = r.get("envelope") or {}
        pc = env.get("packetCode")
        if isinstance(pc, int):
            codes[name] = pc
    return codes


def main() -> None:
    enum_path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_ENUM
    enum = read_enum(enum_path)
    observed = read_fixture_codes()

    merged = dict(enum)
    overridden = {}
    for k, v in observed.items():
        if k in merged and merged[k] != v:
            overridden[k] = (merged[k], v)
        merged[k] = v          # 实测值优先（官方确实这么回）

    doc = {
        "meta": {
            "generated_from": ["PacketCodeTypeProto.cs", "fixtures/*.json envelope.packetCode"],
            "enum_entries": len(enum),
            "fixture_observed": len(observed),
            "overridden_by_fixture": {k: {"enum": a, "fixture": b} for k, (a, b) in overridden.items()},
        },
        "codes": dict(sorted(merged.items())),
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    print(f"写入 {OUT}: {len(merged)} 条（枚举 {len(enum)}，fixture 覆盖 {len(overridden)}）")
    for k, (a, b) in overridden.items():
        print(f"  {k}: enum={a} -> fixture={b}")


if __name__ == "__main__":
    main()
