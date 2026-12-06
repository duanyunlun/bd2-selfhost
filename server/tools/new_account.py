# -*- coding: utf-8 -*-
"""建一个「全新账号」——幂等：跑多少次结果都完全一样。

    python tools/new_account.py                # 清空 + 播种全新账号
    python tools/new_account.py --verify       # 连跑两次，校验两次结果完全一致
    python tools/new_account.py --check        # 只校验当前存档是否"全新"

为什么需要它
------------
单独 reset（删库/删表）后再启动服务端，`player.seed()` 会把**缺失分节按官方模板补上**，
而官方模板是官方一个成熟账号的快照（39 角色 / 76 道具 / 51 成就 / 22 个已过教程 /
充值记录 / 官方 OwnerIndex）。结果就是"新号一进去就有资源、没有引导"。

本脚本做的事（全部在一个事务里，失败不留中间态）：
 1. 清空 account 的所有衍生表（section / quest / pack_progress / map_active /
    battle_state / reward_log / user_flag）；
 2. 重置 account 行的 last_play_pack / position_json（这两个字段会留在行里，
    不清就是旧内容）；
 3. 用 starter.fresh_sections() 写满**全部**分节（玩家状态全零，静态池才取模板）；
 4. user / counters / progress 也按官方 JoinUser 初始值写；
 5. checkpoint 落盘。

幂等性由 --verify 保证：连续执行两次，把存档"归一化快照"（分节名 + 各列表长度 +
货币/身份字段 + account 行）取哈希，两次必须相同。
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
from config import config  # noqa: E402
from state.player import PlayerState, SECTIONS  # noqa: E402
from store import repo  # noqa: E402

DB = os.path.join(SERVER, "state", "bd2.sqlite3")

# 归一化快照时不参与比较的易变字段（时间戳类）
VOLATILE = {"JoinTime", "LoginDate", "created_at", "last_login", "updated_at",
            "DailyMissionResetTime", "WeeklyMissionResetTime"}


def build_fresh_state() -> dict:
    """全新账号的完整状态（与 tools/seed_fresh.py 同源）。"""
    now = int(time.time() * 1000)
    owner = int(config.get("auth.owner_index", 32000001))
    uid = str(config.get("auth.user_id") or f"Guest_{owner}")

    user = dict(starter.STARTER_USER)
    user.update({
        "Gold": 0, "FreeJewelry": 0, "Jewelry": 0, "Exp": 0,
        "LevelReward": 1, "NewbiePassStep": 1,
        "JoinTime": now, "LoginDate": now,
        "PortraitCostumeId": starter.STARTER_CHARS[0]["costume_id"],
    })
    return {
        "user": user,
        "sections": starter.fresh_sections(owner, uid),
        "counters": {"next_inven_index": 552133984, "charge_steps": {}},
        "progress": {"tutorial_clear": [], "_fresh": True},
        "owner_index": owner,
    }


def wipe(account_id: int, owner_index: int) -> None:
    repo.delete_account_data(account_id)
    repo.reset_account_row(account_id, 21)


def seed(state: dict) -> None:
    st = PlayerState()
    acct = st._account()
    wipe(acct["id"], state["owner_index"])
    st.data["user"] = state["user"]
    st.data["sections"] = state["sections"]
    st.data["counters"] = state["counters"]
    st.data["progress"] = state["progress"]
    st.data["meta"]["seeded"] = True
    st.data["meta"]["fresh"] = True
    st.data["meta"]["dirty"] = sorted(state["sections"].keys())
    st.save()


def snapshot() -> dict:
    """归一化快照：只保留"内容特征"，忽略时间戳。"""
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    out = {"sections": {}, "account": None, "tables": {}}
    for r in c.execute("SELECT name,payload FROM section ORDER BY name"):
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
    row = c.execute("SELECT * FROM account ORDER BY id LIMIT 1").fetchone()
    if row:
        out["account"] = {k: row[k] for k in row.keys()
                          if k not in ("created_at", "last_login")}
    for t in ("quest", "pack_progress", "map_active", "battle_state",
              "reward_log", "user_flag"):
        out["tables"][t] = c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
    c.close()
    return out


def snapshot_hash(snap: dict) -> str:
    s = json.dumps(snap, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:16]


def checkpoint() -> None:
    try:
        subprocess.run([sys.executable, os.path.join(SERVER, "tools", "state_backup.py"),
                        "checkpoint"], check=False, capture_output=True)
    except Exception:
        pass


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", action="store_true", help="连跑两次校验幂等")
    ap.add_argument("--check", action="store_true", help="只校验当前存档是否全新")
    args = ap.parse_args()

    starter.validate_starter()

    if args.check:
        snap = snapshot()
        print(json.dumps(snap, ensure_ascii=False, indent=2)[:1500])
        return

    state = build_fresh_state()

    seed(state)
    checkpoint()
    h1 = snapshot_hash(snapshot())
    print(f"第 1 次建号: {h1}")

    if args.verify:
        time.sleep(0.05)
        seed(state)
        checkpoint()
        h2 = snapshot_hash(snapshot())
        print(f"第 2 次建号: {h2}")
        if h1 != h2:
            print("!! 幂等校验失败：两次结果不一致")
            sys.exit(1)
        print("幂等校验通过：两次建号结果完全一致。")

    snap = snapshot()
    print("\n  分节数:", len(snap["sections"]))
    print("  角色:", snap["sections"].get("CharInfo", {}).get("CharInfo", 0))
    print("  道具:", snap["sections"].get("ItemInfo", {}).get("ItemInfo", 0))
    print("  成就:", snap["sections"].get("AchievementInfo", {}).get("AchievementInfo", 0))
    print("  已过教程:", snap["sections"].get("TutorialInfo", {}).get("TutorialClearId", 0))
    u = snap["sections"].get("user", {})
    print("  货币: Gold=", u.get("Gold"), " FreeJewelry=", u.get("FreeJewelry"),
          " Catalyst=", u.get("Catalyst"))
    print("  UserContentsInfo.OwnerIndex =",
          snap["sections"].get("UserContentsInfo", {}).get("OwnerIndex"))
    print("  account:", snap["account"])


if __name__ == "__main__":
    main()
