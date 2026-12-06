# -*- coding: utf-8 -*-
"""一次性迁移：`state/player.json` -> SQLite。

* 首次启动时自动执行（`auto()`）；已有 account 记录则跳过。
* 迁移完成后把旧文件改名 `player.json.migrated-<时间戳>` 保留，不删除。
"""
from __future__ import annotations

import json
import os
import time

from . import init_db, repo


HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE_DIR = os.path.join(HERE, "state")
LEGACY = os.path.join(STATE_DIR, "player.json")


def _derive(account_id: int, data: dict) -> None:
    sections = data.get("sections") or {}
    progress = data.get("progress") or {}

    # 任务表
    pig = sections.get("PackInGameInfo") or {}
    pack_id = int(pig.get("PackId") or data.get("user", {}).get("LastPlayPackId") or 21)
    for q in pig.get("QuestInfo") or []:
        qid = int(q.get("Id") or 0)
        if qid:
            repo.upsert_quest(account_id, pack_id, qid, int(q.get("Value") or 0),
                              q.get("ObjectId") or [], False)
    for qid in progress.get("cleared_quests") or []:
        repo.upsert_quest(account_id, pack_id, int(qid), 0, [], True)

    # 卡带进度
    for p in (sections.get("PackInfo") or {}).get("PackInfo") or []:
        pid = int(p.get("Id") or 0)
        if pid:
            repo.upsert_pack_progress(account_id, pid, int(p.get("ClearQuestCount") or 0))

    # 地图激活
    for m in pig.get("MapActiveInfo") or []:
        mid = int(m.get("MapId") or 0)
        if mid:
            repo.upsert_map_active(account_id, pack_id, mid, m.get("ActiveInfo") or [])


def migrate(path: str = LEGACY) -> dict | None:
    """把 player.json 导入 SQLite；返回账号记录（无文件则 None）。"""
    if not os.path.exists(path):
        return None
    init_db()
    if repo.list_accounts():
        return None
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        print(f"[migrate] 读取 {path} 失败: {e}")
        return None

    user = data.get("user") or {}
    owner = int(user.get("OwnerIndex") or 32000001)
    acct = repo.create_account(owner, str(user.get("UserId") or f"Guest_{owner}"),
                               str(user.get("UserKey") or "0123456789abcdef0123456789abcdef"),
                               int(user.get("LastPlayPackId") or 21))
    aid = int(acct["id"])
    repo.set_current_account(aid)

    sections = dict(data.get("sections") or {})
    sections["user"] = user
    sections["progress"] = data.get("progress") or {}
    sections["counters"] = data.get("counters") or {"next_inven_index": 0}
    repo.save_sections(aid, sections)
    _derive(aid, data)

    stamp = time.strftime("%Y%m%d-%H%M%S")
    os.replace(path, f"{path}.migrated-{stamp}")
    print(f"[migrate] player.json -> sqlite 完成（account_id={aid}, owner={owner}），"
          f"旧文件已改名 player.json.migrated-{stamp}")
    return acct


def auto() -> dict | None:
    """启动时调用：没有账号且有旧 json 就迁移。"""
    init_db()
    if repo.list_accounts():
        return None
    return migrate()
