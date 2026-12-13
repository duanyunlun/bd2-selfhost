# -*- coding: utf-8 -*-
"""建一个「全新账号」——幂等：跑多少次结果都完全一样。

    python tools/new_account.py                # 清空 + 播种全新账号
    python tools/new_account.py --verify       # 连跑两次，校验两次结果完全一致
    python tools/new_account.py --check        # 只校验当前存档是否"全新"
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import time

SERVER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SERVER)

import starter  # noqa: E402
import store  # noqa: E402
from config import config  # noqa: E402
from domain import slots as slots_dom  # noqa: E402
from store.repos import account_repo  # noqa: E402

DB = os.environ.get("BD2_STATE_DB") or os.path.join(SERVER, "state", "bd2.sqlite3")

VOLATILE = {
    "JoinTime", "LoginDate", "created_at", "last_login", "updated_at",
    "DailyMissionResetTime", "WeeklyMissionResetTime", "cleared_at", "obtained_at",
}


def seed_fresh_db(*, force: bool = False) -> None:
    store.DB_PATH = DB
    store.init_db(DB)
    acct = slots_dom.get_active_slot()
    if not force and bool(acct.get("is_protected")):
        raise SystemExit(
            f"当前激活存档「{acct.get('slot_name') or acct['id']}」已启用保护锁(is_protected=1)，"
            "拒绝清空重置（请先在管理台切换至其他槽位，或显式传入 --force）。"
        )
    slots_dom.seed_fresh_slot(int(acct["id"]), int(acct["owner_index"]), str(acct["user_id"]))


def snapshot() -> dict:
    db = os.environ.get("BD2_STATE_DB") or DB
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    out = {"sections": {}, "account": None, "tables": {}, "profile": None}
    row = c.execute(
        "SELECT * FROM account WHERE id=(SELECT CAST(value AS INTEGER) FROM meta WHERE key='current_account')"
    ).fetchone() or c.execute("SELECT * FROM account ORDER BY id LIMIT 1").fetchone()
    aid = int(row["id"]) if row else 0
    if row:
        out["account"] = {k: row[k] for k in row.keys() if k not in ("created_at", "last_login")}
    for r in c.execute("SELECT name,payload FROM section WHERE account_id=? ORDER BY name", (aid,)):
        try:
            obj = json.loads(r["payload"])
        except Exception:
            out["sections"][r["name"]] = r["payload"]
            continue
        shape = {}
        for k, v in obj.items():
            if k in VOLATILE:
                continue
            if isinstance(v, list):
                shape[k] = len(v)
            elif isinstance(v, dict):
                shape[k] = {kk: vv for kk, vv in v.items() if kk not in VOLATILE}
            else:
                shape[k] = v
        out["sections"][r["name"]] = shape
    prof = c.execute("SELECT * FROM account_profile WHERE account_id=?", (aid,)).fetchone()
    if prof:
        out["profile"] = {k: prof[k] for k in prof.keys() if k not in VOLATILE}
    for t in (
        "account_tutorial", "player_char", "player_costume", "player_item", "player_equip",
        "player_deck", "player_preset", "pack_state", "quest", "pack_field_object",
        "map_active", "player_mail", "player_mission", "battle_state", "reward_log", "user_flag",
    ):
        out["tables"][t] = int(c.execute(f"SELECT COUNT(*) FROM {t} WHERE account_id=?", (aid,)).fetchone()[0])
    c.close()
    return out


def snapshot_hash(snap: dict) -> str:
    s = json.dumps(snap, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:16]


def checkpoint() -> None:
    try:
        env = dict(os.environ, BD2_STATE_DB=DB)
        subprocess.run([sys.executable, os.path.join(SERVER, "tools", "state_backup.py"),
                        "checkpoint"], check=False, capture_output=True, env=env)
    except Exception:
        pass


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", action="store_true", help="连跑两次校验幂等")
    ap.add_argument("--check", action="store_true", help="只校验当前存档是否全新")
    ap.add_argument("--force", action="store_true", help="允许重置已加保护锁的存档")
    args = ap.parse_args()

    starter.validate_starter()

    if args.check:
        snap = snapshot()
        print(json.dumps(snap, ensure_ascii=False, indent=2)[:1500])
        return

    seed_fresh_db(force=bool(args.force))
    checkpoint()
    h1 = snapshot_hash(snapshot())
    print(f"第 1 次建号: {h1}")

    if args.verify:
        time.sleep(0.05)
        seed_fresh_db(force=bool(args.force))
        checkpoint()
        h2 = snapshot_hash(snapshot())
        print(f"第 2 次建号: {h2}")
        if h1 != h2:
            print("!! 幂等校验失败：两次结果不一致")
            sys.exit(1)
        print("幂等校验通过：两次建号结果完全一致。")

    snap = snapshot()
    t = snap["tables"]
    p = snap["profile"] or {}
    print("\n  边缘分节数:", len(snap["sections"]))
    print("  角色:", t["player_char"], "服装:", t["player_costume"], "道具:", t["player_item"])
    print("  已过教程:", t["account_tutorial"])
    print("  货币: Gold=", p.get("gold"), " FreeJewelry=", p.get("free_jewelry"), " Catalyst=", p.get("catalyst"))
    print("  account:", snap["account"])


if __name__ == "__main__":
    main()
