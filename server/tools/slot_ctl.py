# -*- coding: utf-8 -*-
"""多存档槽位 CLI 工具。

用法:
    python tools/slot_ctl.py list
    python tools/slot_ctl.py create <名称> [--activate]
    python tools/slot_ctl.py clone <源槽位id> <名称> [--activate]
    python tools/slot_ctl.py switch <槽位id>
    python tools/slot_ctl.py rename <槽位id> <新名称>
    python tools/slot_ctl.py protect <槽位id>
    python tools/slot_ctl.py unprotect <槽位id>
    python tools/slot_ctl.py delete <槽位id>
"""
from __future__ import annotations

import argparse
import os
import sys

SERVER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SERVER)

from domain import slots  # noqa: E402


def _print_list():
    for s in slots.list_slots():
        c = s["counts"]
        act = "*" if s["is_active"] else " "
        lock = "[受保护]" if s["is_protected"] else "       "
        print(
            f"{act} #{s['slot_no']:<2} (id={s['id']:<2}) {lock} {s['slot_name']:<14} tag={s['slot_tag']:<6} "
            f"owner={s['owner_index']} pack={s['last_play_pack']:<2} "
            f"角色={c['characters']} 服装={c['costumes']} 道具={c['items']} 金币={c['gold']} 钻={c['free_jewelry']}"
        )


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    p_c = sub.add_parser("create")
    p_c.add_argument("name")
    p_c.add_argument("--activate", action="store_true")

    p_cl = sub.add_parser("clone")
    p_cl.add_argument("src_id", type=int)
    p_cl.add_argument("name")
    p_cl.add_argument("--activate", action="store_true")

    p_sw = sub.add_parser("switch")
    p_sw.add_argument("id", type=int)

    p_rn = sub.add_parser("rename")
    p_rn.add_argument("id", type=int)
    p_rn.add_argument("name")

    p_pr = sub.add_parser("protect")
    p_pr.add_argument("id", type=int)

    p_up = sub.add_parser("unprotect")
    p_up.add_argument("id", type=int)

    p_dl = sub.add_parser("delete")
    p_dl.add_argument("id", type=int)

    args = ap.parse_args()
    if args.cmd == "list":
        _print_list()
    elif args.cmd == "create":
        sl = slots.create_fresh_slot(args.name, activate=args.activate)
        print(f"已创建槽位 #{sl['slot_no']} (id={sl['id']}) 「{sl['slot_name']}」 owner={sl['owner_index']}")
    elif args.cmd == "clone":
        sl = slots.clone_slot(args.src_id, args.name, activate=args.activate)
        print(f"已克隆槽位 #{sl['slot_no']} (id={sl['id']}) 「{sl['slot_name']}」 owner={sl['owner_index']}")
    elif args.cmd == "switch":
        sl = slots.switch_slot(args.id)
        print(f"已切换到槽位 #{sl['slot_no']} (id={sl['id']}) 「{sl['slot_name']}」 owner={sl['owner_index']}")
        if sl.get("game_running"):
            print("提示：检测到游戏正在运行，请重启客户端以加载新存档。")
    elif args.cmd == "rename":
        sl = slots.rename_slot(args.id, args.name)
        print(f"已重命名为 #{sl['slot_no']} (id={sl['id']}) 「{sl['slot_name']}」")
    elif args.cmd == "protect":
        sl = slots.set_protected(args.id, True)
        print(f"已启用保护锁 #{sl['slot_no']} (id={sl['id']}) 「{sl['slot_name']}」")
    elif args.cmd == "unprotect":
        sl = slots.set_protected(args.id, False)
        print(f"已解除保护锁 #{sl['slot_no']} (id={sl['id']}) 「{sl['slot_name']}」")
    elif args.cmd == "delete":
        slots.delete_slot(args.id)
        print(f"已删除槽位 id={args.id}")


if __name__ == "__main__":
    main()
