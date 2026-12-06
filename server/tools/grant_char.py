# -*- coding: utf-8 -*-
"""送角色/道具/货币 —— 不经过抽卡，直接写存档。

    python tools/grant_char.py list [关键词]        # 列出可送角色（可过滤名字）
    python tools/grant_char.py char 6470 [--level 100] [--costume 64701]
    python tools/grant_char.py all [--level 100]    # 送全部角色
    python tools/grant_char.py item 101 --count 5 [--type 7]
    python tools/grant_char.py currency --gold 10000 --free-jewelry 1000

原理：走 admin.py 里已有的状态操作（grant_char / grant_item / set_currency），
和 http://127.0.0.1:8899/admin 网页上点 "+" 完全等价，只是命令行用起来更快。

注意：送完角色后，客户端需要重新请求 CharInfo 才会显示——最省事是重启游戏。
"""
from __future__ import annotations

import argparse
import os
import sys

SERVER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SERVER)

import admin  # noqa: E402
from state.player import player  # noqa: E402


def cmd_list(keyword: str | None = None) -> None:
    have = {c.get("Id") for c in admin._char_section()["CharInfo"]}
    rows = admin._char_table()
    if keyword:
        k = keyword.lower()
        rows = [r for r in rows if k in str(r.get("Name") or "").lower()
                or k in str(r.get("Id"))]
    print(f"  共 {len(rows)} 个（已拥有 {len(have)} 个）")
    for r in rows[:80]:
        mark = "✓" if r["Id"] in have else " "
        print(f"   {mark} Id={r['Id']:<7} {r.get('Name',''):<12} "
              f"UniqueCharId={r.get('UniqueCharId')} 默认服装={r.get('DefaultCostumeId')}")
    if len(rows) > 80:
        print(f"   ... 还有 {len(rows) - 80} 个，用关键词过滤")


def main() -> None:
    ap = argparse.ArgumentParser(description="送角色/道具/货币（不经抽卡）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("list", help="列出角色")
    p.add_argument("keyword", nargs="?", default=None)

    p = sub.add_parser("char", help="送一个角色")
    p.add_argument("char_id", type=int)
    p.add_argument("--level", type=int, default=100)
    p.add_argument("--costume", type=int, default=None)

    p = sub.add_parser("all", help="送全部角色")
    p.add_argument("--level", type=int, default=100)

    p = sub.add_parser("item", help="送道具")
    p.add_argument("item_id", type=int)
    p.add_argument("--count", type=int, default=1)
    p.add_argument("--type", type=int, default=1)

    p = sub.add_parser("currency", help="设货币")
    p.add_argument("--gold", type=int, default=None)
    p.add_argument("--free-jewelry", type=int, default=None, dest="freeJewelry")
    p.add_argument("--jewelry", type=int, default=None)
    p.add_argument("--catalyst", type=int, default=None)
    p.add_argument("--mileage", type=int, default=None)

    args = ap.parse_args()

    if args.cmd == "list":
        cmd_list(args.keyword)
    elif args.cmd == "char":
        r = admin.grant_char(args.char_id, args.level, args.costume)
        print("  ", r)
    elif args.cmd == "all":
        r = admin.grant_all_chars(args.level)
        print("  ", r)
    elif args.cmd == "item":
        r = admin.grant_item(args.item_id, args.count, args.type)
        print("  ", r)
    elif args.cmd == "currency":
        kw = {k: v for k, v in vars(args).items()
              if k in ("gold", "freeJewelry", "jewelry", "catalyst", "mileage") and v is not None}
        if not kw:
            print("  没有指定任何货币")
            return
        r = admin.set_currency(**kw)
        print("  ", r)

    player.save()
    print("  已写入存档。客户端需重新请求数据（建议重启游戏）才能看到。")


if __name__ == "__main__":
    main()
