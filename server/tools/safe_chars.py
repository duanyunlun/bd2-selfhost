# -*- coding: utf-8 -*-
"""可安全赠送的角色：同时满足
  1) 出现在抽卡掉落表（RewardGroupTable, ItemType=6）——说明是真实可获得的单位
  2) 不在主线剧情关联名单里——避免和后续剧情重复/冲突
"""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, r"D:\BD2SelfHost\server")
import starter  # noqa

BASE = r"D:\BD2SelfHost\analysis\export\common"


def load(name: str) -> list[dict]:
    p = os.path.join(BASE, name)
    out = []
    if not os.path.exists(p):
        return out
    with open(p, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                try:
                    out.append(json.loads(line))
                except Exception:
                    pass
    return out


def main() -> None:
    nm = starter.char_names()

    # 1) 抽卡池里的角色
    gacha_chars: dict[int, int] = {}
    for d in load("RewardGroupTable.jsonl"):
        types = d.get("ItemType") or []
        ids = d.get("ItemId") or []
        for t, i in zip(types, ids):
            if int(t) == 6:
                gacha_chars[int(i)] = gacha_chars.get(int(i), 0) + 1

    # 2) 主线关联角色
    story_path = r"D:\BD2SelfHost\client\scratch\story_related_chars.json"
    story = set(json.load(open(story_path, encoding="utf-8"))) if os.path.exists(story_path) else set()

    # 3) CharTable 基础信息
    info: dict[int, dict] = {}
    for d in load("CharTable.jsonl"):
        cid = d.get("Id")
        if cid and cid not in info:
            info[int(cid)] = d

    safe = [c for c in gacha_chars if c not in story and c in info]
    safe.sort(key=lambda c: (-gacha_chars[c], c))

    print(f"  抽卡池角色: {len(gacha_chars)} 个")
    print(f"  主线关联:   {len(story)} 个")
    print(f"  可安全赠送: {len(safe)} 个\n")
    for cid in safe[:25]:
        d = info[cid]
        print(f"    Id={cid:<7} {nm.get(cid, '?'):<12} 池出现{gacha_chars[cid]:>3}次 "
              f"Grade={d.get('Grade')} 默认服装={d.get('DefaultCostumeId')}")

    out = r"D:\BD2SelfHost\client\scratch\safe_chars.json"
    json.dump(safe, open(out, "w", encoding="utf-8"), ensure_ascii=False)
    print(f"\n  已写出: {out}")


if __name__ == "__main__":
    main()
