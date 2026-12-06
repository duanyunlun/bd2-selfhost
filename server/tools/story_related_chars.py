# -*- coding: utf-8 -*-
"""主线会获得的角色：通过 QuestTable 的 CharGroupId / StoryCharGroupId 反查。

剧情角色不是走 RewardType=6 发的（扫描结果为 0），而是关卡绑定角色组，
客户端在剧情演出时把他们加进队伍/角色列表。
"""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, r"D:\BD2SelfHost\server")
import starter  # noqa

DIR = r"D:\BD2SelfHost\analysis\export\common"


def load(name: str) -> list[dict]:
    p = os.path.join(DIR, name)
    if not os.path.exists(p):
        return []
    out = []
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
    # 角色组 -> 角色 Id（表是 GroupId -> 多条 {Id, CharId, Level}）
    group_chars: dict[int, list[int]] = {}
    for d in load("CharGroupTable.jsonl"):
        gid = d.get("GroupId")
        cid = d.get("CharId")
        if gid and cid:
            group_chars.setdefault(int(gid), []).append(int(cid))

    print(f"  CharGroupTable: {len(group_chars)} 组")
    if group_chars:
        k = next(iter(group_chars))
        print(f"    示例 group {k} -> {group_chars[k]}")

    # 扫描主线任务里的角色组
    found: dict[int, list[str]] = {}
    for pack in range(1, 24):
        p = os.path.join(DIR, f"QuestTable{pack}.jsonl")
        if not os.path.exists(p):
            continue
        with open(p, encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                d = json.loads(line)
                qid = d.get("Id")
                for key in ("CharGroupId", "StoryCharGroupId"):
                    gid = d.get(key)
                    if not gid:
                        continue
                    for cid in group_chars.get(int(gid), []):
                        found.setdefault(cid, []).append(f"pack{pack}#q{qid}({key})")

    print(f"\n  剧情/关卡关联到的角色: {len(found)} 个")
    for cid in sorted(found):
        print(f"    Id={cid:<7} {nm.get(cid, '?'):<12} {', '.join(found[cid][:3])}"
              + (" ..." if len(found[cid]) > 3 else ""))

    out = r"D:\BD2SelfHost\client\scratch\story_related_chars.json"
    json.dump(sorted(found), open(out, "w", encoding="utf-8"), ensure_ascii=False)
    print(f"\n  已写出: {out}")


if __name__ == "__main__":
    main()
