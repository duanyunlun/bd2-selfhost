# -*- coding: utf-8 -*-
"""卡带、任务、探索拾取与地图激活状态仓储。"""
from __future__ import annotations

import json
import time

from store import get_conn
from store.uow import tx


def _now() -> int:
    return int(time.time() * 1000)


def _loads(raw: str | None, default):
    if not raw:
        return default
    try:
        return json.loads(raw)
    except Exception:
        return default


# ------------------------------------------------------------------ pack_state
def _row_to_pack(r) -> dict:
    d = dict(r)
    d["is_buy"] = bool(d.get("is_buy"))
    d["is_complete"] = bool(d.get("is_complete"))
    d["position_saved"] = bool(d.get("position_saved"))
    d["extra_pack"] = _loads(d.pop("extra_pack_json", "{}"), {})
    d["extra_ingame"] = _loads(d.pop("extra_ingame_json", "{}"), {})
    return d


def list_packs(account_id: int) -> list[dict]:
    rows = get_conn().execute(
        "SELECT * FROM pack_state WHERE account_id=? ORDER BY pack_id",
        (int(account_id),),
    ).fetchall()
    return [_row_to_pack(r) for r in rows]


def get_pack(account_id: int, pack_id: int) -> dict | None:
    row = get_conn().execute(
        "SELECT * FROM pack_state WHERE account_id=? AND pack_id=?",
        (int(account_id), int(pack_id)),
    ).fetchone()
    return _row_to_pack(row) if row else None


def upsert_pack(account_id: int, pack_id: int, data: dict) -> dict:
    aid = int(account_id)
    pid = int(pack_id)
    with tx() as conn:
        conn.execute(
            """INSERT INTO pack_state(
                account_id, pack_id, is_buy, clear_quest_count, is_complete,
                quest_level, quest_opt, sub_quest_count, active_time,
                position_json, position_saved, extra_pack_json, extra_ingame_json, updated_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(account_id, pack_id) DO UPDATE SET
                is_buy=excluded.is_buy, clear_quest_count=excluded.clear_quest_count,
                is_complete=excluded.is_complete, quest_level=excluded.quest_level,
                quest_opt=excluded.quest_opt, sub_quest_count=excluded.sub_quest_count,
                active_time=excluded.active_time, position_json=excluded.position_json,
                position_saved=excluded.position_saved, extra_pack_json=excluded.extra_pack_json,
                extra_ingame_json=excluded.extra_ingame_json, updated_at=excluded.updated_at""",
            (
                aid, pid,
                1 if data.get("is_buy") else 0,
                int(data.get("clear_quest_count") or 0),
                1 if data.get("is_complete") else 0,
                int(data.get("quest_level") or 0),
                int(data.get("quest_opt") or 0),
                int(data.get("sub_quest_count") or 0),
                int(data.get("active_time") or 0),
                str(data.get("position_json") or ""),
                1 if data.get("position_saved") else 0,
                json.dumps(data.get("extra_pack") or {}, ensure_ascii=False),
                json.dumps(data.get("extra_ingame") or {}, ensure_ascii=False),
                _now(),
            ),
        )
    return get_pack(aid, pid)


def update_pack_position(account_id: int, pack_id: int, position_json: str, position_saved: bool) -> None:
    with tx() as conn:
        conn.execute(
            """UPDATE pack_state SET position_json=?, position_saved=?, updated_at=?
            WHERE account_id=? AND pack_id=?""",
            (str(position_json), 1 if position_saved else 0, _now(), int(account_id), int(pack_id)),
        )


def update_pack_clear_count(account_id: int, pack_id: int, quest_id: int) -> None:
    with tx() as conn:
        conn.execute(
            """INSERT INTO pack_state(account_id, pack_id, is_buy, clear_quest_count, updated_at)
            VALUES(?,?,1,?,?)
            ON CONFLICT(account_id, pack_id) DO UPDATE SET
                is_buy=1,
                clear_quest_count=MAX(pack_state.clear_quest_count, excluded.clear_quest_count),
                updated_at=excluded.updated_at""",
            (int(account_id), int(pack_id), int(quest_id), _now()),
        )


# ------------------------------------------------------------------ quest
def list_quests(account_id: int, pack_id: int) -> list[dict]:
    rows = get_conn().execute(
        "SELECT * FROM quest WHERE account_id=? AND pack_id=? ORDER BY quest_id",
        (int(account_id), int(pack_id)),
    ).fetchall()
    return [
        {
            "Id": int(r["quest_id"]),
            "PackId": int(r["pack_id"]),
            "Value": int(r["value"] or 0),
            "ObjectId": _loads(r["object_ids"], []),
            "IsCleared": bool(r["is_cleared"]),
        }
        for r in rows
    ]


def list_active_quests(account_id: int, pack_id: int) -> list[dict]:
    rows = get_conn().execute(
        "SELECT * FROM quest WHERE account_id=? AND pack_id=? AND is_cleared=0 ORDER BY quest_id",
        (int(account_id), int(pack_id)),
    ).fetchall()
    out: list[dict] = []
    for r in rows:
        q = {
            "Id": int(r["quest_id"]),
            "PackId": int(r["pack_id"]),
            "Value": int(r["value"] or 0),
        }
        oids = _loads(r["object_ids"], [])
        if oids:
            q["ObjectId"] = [int(x) for x in oids]
        out.append(q)
    return out


def list_cleared_quest_ids(account_id: int, pack_id: int) -> list[int]:
    rows = get_conn().execute(
        "SELECT quest_id FROM quest WHERE account_id=? AND pack_id=? AND is_cleared=1 ORDER BY quest_id",
        (int(account_id), int(pack_id)),
    ).fetchall()
    return [int(r["quest_id"]) for r in rows]


def list_all_cleared_quests(account_id: int) -> list[tuple[int, int]]:
    rows = get_conn().execute(
        "SELECT pack_id, quest_id FROM quest WHERE account_id=? AND is_cleared=1 ORDER BY pack_id, quest_id",
        (int(account_id),),
    ).fetchall()
    return [(int(r["pack_id"]), int(r["quest_id"])) for r in rows]


def list_all_quest_ids(account_id: int) -> list[tuple[int, int]]:
    rows = get_conn().execute(
        "SELECT pack_id, quest_id FROM quest WHERE account_id=? ORDER BY pack_id, quest_id",
        (int(account_id),),
    ).fetchall()
    return [(int(r["pack_id"]), int(r["quest_id"])) for r in rows]


def upsert_active_quest(account_id: int, pack_id: int, quest_id: int,
                        value: int | None = None, object_ids: list[int] | None = None) -> None:
    aid, pid, qid = int(account_id), int(pack_id), int(quest_id)
    with tx() as conn:
        cur = conn.execute(
            "SELECT value, object_ids FROM quest WHERE account_id=? AND pack_id=? AND quest_id=?",
            (aid, pid, qid),
        ).fetchone()
        val = int(value) if value is not None else (int(cur["value"]) if cur else 0)
        oids = (
            [int(x) for x in object_ids]
            if object_ids is not None
            else (_loads(cur["object_ids"], []) if cur else [])
        )
        conn.execute(
            """INSERT INTO quest(account_id, pack_id, quest_id, value, object_ids, is_cleared, updated_at)
            VALUES(?,?,?,?,?,0,?)
            ON CONFLICT(account_id, pack_id, quest_id) DO UPDATE SET
                value=excluded.value, object_ids=excluded.object_ids,
                is_cleared=0, updated_at=excluded.updated_at""",
            (aid, pid, qid, val, json.dumps(oids), _now()),
        )


def delete_active_quest(account_id: int, pack_id: int, quest_id: int) -> bool:
    """删除未通关的进行中任务（放弃任务）。"""
    with tx() as conn:
        cur = conn.execute(
            "DELETE FROM quest WHERE account_id=? AND pack_id=? AND quest_id=? AND is_cleared=0",
            (int(account_id), int(pack_id), int(quest_id)),
        )
        return cur.rowcount > 0


def mark_quest_cleared_and_advance(account_id: int, pack_id: int, quest_id: int,
                                   next_quest: dict | None, *,
                                   clear_other_active: bool = True) -> None:
    aid, pid, qid = int(account_id), int(pack_id), int(quest_id)
    ts = _now()
    with tx() as conn:
        if clear_other_active:
            # 主线推进时保留已通关记录，清掉其他未通关激活态再写入 next_quest
            conn.execute(
                "DELETE FROM quest WHERE account_id=? AND pack_id=? AND is_cleared=0 AND quest_id!=?",
                (aid, pid, qid),
            )
        conn.execute(
            """INSERT INTO quest(account_id, pack_id, quest_id, value, object_ids, is_cleared, updated_at)
            VALUES(?,?,?,0,'[]',1,?)
            ON CONFLICT(account_id, pack_id, quest_id) DO UPDATE SET
                is_cleared=1, updated_at=excluded.updated_at""",
            (aid, pid, qid, ts),
        )
        if next_quest and int(next_quest.get("Id") or 0):
            nqid = int(next_quest["Id"])
            conn.execute(
                """INSERT INTO quest(account_id, pack_id, quest_id, value, object_ids, is_cleared, updated_at)
                VALUES(?,?,?,?,?,0,?)
                ON CONFLICT(account_id, pack_id, quest_id) DO UPDATE SET
                    value=excluded.value, object_ids=excluded.object_ids,
                    is_cleared=0, updated_at=excluded.updated_at""",
                (
                    aid, pid, nqid, int(next_quest.get("Value") or 0),
                    json.dumps([int(x) for x in (next_quest.get("ObjectId") or [])]), ts,
                ),
            )


# ------------------------------------------------------------------ pack_field_object
def list_field_objects(account_id: int, pack_id: int, object_kind: str) -> list[int]:
    rows = get_conn().execute(
        "SELECT object_id FROM pack_field_object WHERE account_id=? AND pack_id=? AND object_kind=? ORDER BY obtained_at, object_id",
        (int(account_id), int(pack_id), str(object_kind)),
    ).fetchall()
    return [int(r["object_id"]) for r in rows]


def list_all_researched_objects(account_id: int) -> list[tuple[int, int]]:
    rows = get_conn().execute(
        "SELECT pack_id, object_id FROM pack_field_object WHERE account_id=? AND object_kind='research' ORDER BY pack_id, object_id",
        (int(account_id),),
    ).fetchall()
    return [(int(r["pack_id"]), int(r["object_id"])) for r in rows]


def add_field_object(account_id: int, pack_id: int, object_kind: str, object_id: int) -> bool:
    oid = int(object_id)
    if not oid:
        return False
    with tx() as conn:
        cur = conn.execute(
            """INSERT OR IGNORE INTO pack_field_object(
                account_id, pack_id, object_kind, object_id, obtained_at
            ) VALUES(?,?,?,?,?)""",
            (int(account_id), int(pack_id), str(object_kind), oid, _now()),
        )
        return cur.rowcount > 0


# ------------------------------------------------------------------ map_active
def list_map_active(account_id: int, pack_id: int) -> list[dict]:
    rows = get_conn().execute(
        "SELECT map_id, active_info FROM map_active WHERE account_id=? AND pack_id=? ORDER BY map_id",
        (int(account_id), int(pack_id)),
    ).fetchall()
    return [{"MapId": int(r["map_id"]), "ActiveInfo": _loads(r["active_info"], [])} for r in rows]


def upsert_map_active(account_id: int, pack_id: int, map_id: int, active_info: list[str]) -> str:
    aid, pid, mid = int(account_id), int(pack_id), int(map_id)
    with tx() as conn:
        existed = conn.execute(
            "SELECT 1 FROM map_active WHERE account_id=? AND pack_id=? AND map_id=?",
            (aid, pid, mid),
        ).fetchone()
        conn.execute(
            """INSERT INTO map_active(account_id, pack_id, map_id, active_info, updated_at)
            VALUES(?,?,?,?,?)
            ON CONFLICT(account_id, pack_id, map_id) DO UPDATE SET
                active_info=excluded.active_info, updated_at=excluded.updated_at""",
            (aid, pid, mid, json.dumps([str(x) for x in active_info], ensure_ascii=False), _now()),
        )
    return "update" if existed else "add"
