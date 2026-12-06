# -*- coding: utf-8 -*-
"""列出主线（QuestTable 各 pack）会赠送的角色，供"选角时避开"用。"""
from __future__ import annotations

import glob
import json
import os
import sys

sys.path.insert(0, r"D:\BD2SelfHost\server")
import starter  # noqa

DIR = r"D:\BD2SelfHost\analysis\export\common"

# 主线卡带（1~23 是剧情主线，2001+ 是活动/外传）
MAIN_PACKS = list(range(1, 24))


def names() -> dict[int, str]:
    return starter.char_names()


def main() -> None:
    nm = names()
    granted: dict[int, list[str]] = {}
    for pack in MAIN_PACKS:
        path = os.path.join(DIR, f"QuestTable{pack}.jsonl")
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                d = json.loads(line)
                qid = d.get("Id")
                if not qid:
                    continue
                types = d.get("RewardType") or []
                ids = d.get("RewardId") or []
                counts = d.get("RewardCount") or []
                for t, i, c in zip(types, ids, counts):
                    if int(t) == 6 and int(c or 0) > 0:
                        granted.setdefault(int(i), []).append(f"pack{pack}#q{qid}")

    print(f"  主线赠送角色 {len(granted)} 个：")
    for cid in sorted(granted):
        print(f"    Id={cid:<7} {nm.get(cid, '?'):<12} 来自 {', '.join(granted[cid][:4])}"
              + (" ..." if len(granted[cid]) > 4 else ""))

    out = os.path.join(r"D:\BD2SelfHost\client\scratch", "story_chars.json")
    json.dump(sorted(granted), open(out, "w", encoding="utf-8"), ensure_ascii=False)
    print(f"\n  已写出: {out}")


if __name__ == "__main__":
    main()
