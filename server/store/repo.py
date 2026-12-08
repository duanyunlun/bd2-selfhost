# -*- coding: utf-8 -*-
"""仓储层：所有实体读写都走这里，路由不直接碰 SQL。

约定：
* `account_id` 是内部主键；`owner_index` 是对外的账号号（UserInfo.OwnerIndex）。
* 写操作使用调用方连接上的事务（`with conn:`）保证一次请求内多写原子。
"""
from __future__ import annotations

import json
import time

from . import get_conn
from .uow import tx
from .repos import account_repo as _acct
from .repos import economy_repo as _econ


def now() -> int:
    return int(time.time() * 1000)


# ------------------------------------------------------------------ account
def list_accounts() -> list[dict]:
    rows = get_conn().execute("SELECT * FROM account ORDER BY id").fetchall()
    return [dict(r) for r in rows]


def count_accounts() -> int:
    return int(get_conn().execute("SELECT COUNT(*) FROM account").fetchone()[0])


def get_account(owner_index: int) -> dict | None:
    row = get_conn().execute("SELECT * FROM account WHERE owner_index=?",
                             (int(owner_index),)).fetchone()
    return dict(row) if row else None


def get_account_by_id(account_id: int) -> dict | None:
    row = get_conn().execute("SELECT * FROM account WHERE id=?",
                             (int(account_id),)).fetchone()
    return dict(row) if row else None


def create_account(owner_index: int, user_id: str, user_key: str,
                   last_play_pack: int = 21) -> dict:
    """登录兜底：若库里已有账号直接返回既有账号，防止协议路径隐式新建第二个号。"""
    return _acct.create_account(owner_index, user_id, user_key, last_play_pack)


def touch_login(account_id: int) -> None:
    _acct.touch_login(account_id)


def set_last_play_pack(account_id: int, pack_id: int) -> None:
    _acct.set_last_play_pack(account_id, pack_id)


def set_position(account_id: int, position_json: str) -> None:
    _acct.set_position(account_id, position_json)


def current_account_id() -> int:
    return _acct.current_account_id()


def set_current_account(account_id: int) -> None:
    _acct.set_current_account(account_id)


# ------------------------------------------------------------------ section
def get_section(account_id: int, name: str) -> dict | None:
    row = get_conn().execute("SELECT payload FROM section WHERE account_id=? AND name=?",
                             (int(account_id), name)).fetchone()
    if not row:
        return None
    try:
        return json.loads(row["payload"])
    except Exception:
        return None


def all_sections(account_id: int) -> dict[str, dict]:
    rows = get_conn().execute("SELECT name,payload FROM section WHERE account_id=?",
                              (int(account_id),)).fetchall()
    out = {}
    for r in rows:
        try:
            out[r["name"]] = json.loads(r["payload"])
        except Exception:
            pass
    return out


def save_section(account_id: int, name: str, payload: dict) -> None:
    with tx() as conn:
        conn.execute(
            "INSERT INTO section(account_id,name,payload,updated_at) VALUES(?,?,?,?) "
            "ON CONFLICT(account_id,name) DO UPDATE SET payload=excluded.payload,"
            "updated_at=excluded.updated_at",
            (int(account_id), name, json.dumps(payload, ensure_ascii=False), now()))


def save_sections(account_id: int, sections: dict[str, dict]) -> None:
    ts = now()
    with tx() as conn:
        for name, payload in sections.items():
            conn.execute(
                "INSERT INTO section(account_id,name,payload,updated_at) VALUES(?,?,?,?) "
                "ON CONFLICT(account_id,name) DO UPDATE SET payload=excluded.payload,"
                "updated_at=excluded.updated_at",
                (int(account_id), name, json.dumps(payload, ensure_ascii=False), ts))


def save_sections_atomic(account_id: int, sections: dict[str, dict],
                         dirty: str | None = None,
                         reward_kind: str | None = None,
                         reward_ref: int | None = None, *,
                         reset_pack: int | None = None) -> bool:
    """一个事务里完成：占发奖记录 + 写全部分节 + 写 _dirty 标记。"""
    ts = now()
    newly = False
    with tx() as conn:
        if reset_pack is not None:
            _delete_account_data(conn, account_id)
            conn.execute("UPDATE account SET last_play_pack=?, position_json='' WHERE id=?",
                         (int(reset_pack), int(account_id)))
        if reward_kind is not None and reward_ref is not None:
            cur = conn.execute(
                "INSERT OR IGNORE INTO reward_log(account_id,kind,ref_id,granted_at) "
                "VALUES(?,?,?,?)",
                (int(account_id), str(reward_kind), int(reward_ref), ts))
            newly = cur.rowcount > 0
        for name, payload in sections.items():
            conn.execute(
                "INSERT INTO section(account_id,name,payload,updated_at) VALUES(?,?,?,?) "
                "ON CONFLICT(account_id,name) DO UPDATE SET payload=excluded.payload,"
                "updated_at=excluded.updated_at",
                (int(account_id), name, json.dumps(payload, ensure_ascii=False), ts))
        if dirty is not None:
            conn.execute(
                "INSERT INTO user_flag(account_id,key,value,updated_at) VALUES(?,?,?,?) "
                "ON CONFLICT(account_id,key) DO UPDATE SET value=excluded.value,"
                "updated_at=excluded.updated_at",
                (int(account_id), "_dirty", str(dirty), ts))
    return newly


def delete_sections(account_id: int) -> None:
    with tx() as conn:
        conn.execute("DELETE FROM section WHERE account_id=?", (int(account_id),))


# ------------------------------------------------------------------ user_flag
def get_flag(account_id: int, key: str, default: str | None = None) -> str | None:
    return _acct.get_flag(account_id, key, default)


def set_flag(account_id: int, key: str, value: str = "1") -> None:
    _acct.set_flag(account_id, key, value)


def all_flags(account_id: int) -> dict[str, str]:
    rows = get_conn().execute("SELECT key,value FROM user_flag WHERE account_id=?",
                              (int(account_id),)).fetchall()
    return {r["key"]: r["value"] for r in rows}


# ------------------------------------------------------------------ reward_log
def grant_once(account_id: int, kind: str, ref_id: int) -> bool:
    return _econ.grant_once(account_id, kind, ref_id)


def granted(account_id: int, kind: str, ref_id: int) -> bool:
    return _econ.granted(account_id, kind, ref_id)


def list_rewards(account_id: int) -> list[dict]:
    return _econ.list_rewards(account_id)


# ------------------------------------------------------------------ quest
def list_quests(account_id: int, pack_id: int) -> list[dict]:
    rows = get_conn().execute(
        "SELECT * FROM quest WHERE account_id=? AND pack_id=? ORDER BY quest_id",
        (int(account_id), int(pack_id))).fetchall()
    out = []
    for r in rows:
        out.append({"Id": r["quest_id"], "PackId": r["pack_id"], "Value": r["value"],
                    "ObjectId": json.loads(r["object_ids"] or "[]"),
                    "IsCleared": bool(r["is_cleared"])})
    return out


def upsert_quest(account_id: int, pack_id: int, quest_id: int, value: int = 0,
                 object_ids: list[int] | None = None, is_cleared: bool | None = None) -> None:
    conn = get_conn()
    cur = conn.execute(
        "SELECT object_ids,is_cleared,value FROM quest WHERE account_id=? AND pack_id=? AND quest_id=?",
        (int(account_id), int(pack_id), int(quest_id))).fetchone()
    oids = json.dumps(object_ids if object_ids is not None else
                      (json.loads(cur["object_ids"]) if cur else []))
    cleared = int(is_cleared) if is_cleared is not None else (cur["is_cleared"] if cur else 0)
    val = int(value) if value is not None else (cur["value"] if cur else 0)
    with conn:
        conn.execute(
            "INSERT INTO quest(account_id,pack_id,quest_id,value,object_ids,is_cleared,updated_at) "
            "VALUES(?,?,?,?,?,?,?) ON CONFLICT(account_id,pack_id,quest_id) DO UPDATE SET "
            "value=excluded.value,object_ids=excluded.object_ids,"
            "is_cleared=excluded.is_cleared,updated_at=excluded.updated_at",
            (int(account_id), int(pack_id), int(quest_id), val, oids, cleared, now()))


def cleared_quest_ids(account_id: int, pack_id: int) -> list[int]:
    rows = get_conn().execute(
        "SELECT quest_id FROM quest WHERE account_id=? AND pack_id=? AND is_cleared=1 "
        "ORDER BY quest_id", (int(account_id), int(pack_id))).fetchall()
    return [int(r["quest_id"]) for r in rows]


# ------------------------------------------------------------------ pack_progress
def get_pack_progress(account_id: int, pack_id: int) -> dict | None:
    row = get_conn().execute(
        "SELECT * FROM pack_progress WHERE account_id=? AND pack_id=?",
        (int(account_id), int(pack_id))).fetchone()
    return dict(row) if row else None


def list_pack_progress(account_id: int) -> list[dict]:
    rows = get_conn().execute(
        "SELECT * FROM pack_progress WHERE account_id=? ORDER BY pack_id",
        (int(account_id),)).fetchall()
    return [dict(r) for r in rows]


def upsert_pack_progress(account_id: int, pack_id: int, clear_quest_count: int) -> None:
    conn = get_conn()
    with conn:
        conn.execute(
            "INSERT INTO pack_progress(account_id,pack_id,clear_quest_count,updated_at) "
            "VALUES(?,?,?,?) ON CONFLICT(account_id,pack_id) DO UPDATE SET "
            "clear_quest_count=MAX(pack_progress.clear_quest_count,excluded.clear_quest_count),"
            "updated_at=excluded.updated_at",
            (int(account_id), int(pack_id), int(clear_quest_count), now()))


# ------------------------------------------------------------------ map_active
def list_map_active(account_id: int, pack_id: int) -> list[dict]:
    rows = get_conn().execute(
        "SELECT map_id,active_info FROM map_active WHERE account_id=? AND pack_id=? ORDER BY map_id",
        (int(account_id), int(pack_id))).fetchall()
    return [{"MapId": r["map_id"], "ActiveInfo": json.loads(r["active_info"] or "[]")}
            for r in rows]


def upsert_map_active(account_id: int, pack_id: int, map_id: int,
                      active_info: list[str]) -> None:
    conn = get_conn()
    with conn:
        conn.execute(
            "INSERT INTO map_active(account_id,pack_id,map_id,active_info,updated_at) "
            "VALUES(?,?,?,?,?) ON CONFLICT(account_id,pack_id,map_id) DO UPDATE SET "
            "active_info=excluded.active_info,updated_at=excluded.updated_at",
            (int(account_id), int(pack_id), int(map_id),
             json.dumps(active_info, ensure_ascii=False), now()))


# ------------------------------------------------------------------ battle
def get_battle(account_id: int) -> dict | None:
    row = get_conn().execute(
        "SELECT * FROM battle_state WHERE account_id=? ORDER BY battle_id DESC LIMIT 1",
        (int(account_id),)).fetchone()
    if not row:
        return None
    d = dict(row)
    d["payload"] = json.loads(d["payload"] or "{}")
    return d


def save_battle(account_id: int, battle_id: int, phase: int, payload: dict) -> None:
    conn = get_conn()
    with conn:
        conn.execute(
            "INSERT INTO battle_state(account_id,battle_id,phase,payload) VALUES(?,?,?,?) "
            "ON CONFLICT(account_id,battle_id) DO UPDATE SET phase=excluded.phase,"
            "payload=excluded.payload",
            (int(account_id), int(battle_id), int(phase),
             json.dumps(payload, ensure_ascii=False)))

def _delete_account_data(conn, account_id: int) -> None:
    _acct.clear_account_data_in_conn(conn, account_id)


def delete_account_data(account_id: int) -> None:
    """清空账号衍生数据（fresh 重开用）。"""
    _acct.clear_account_data(account_id)


def reset_account_row(account_id: int, last_play_pack: int = 21) -> None:
    _acct.reset_account_row(account_id, last_play_pack)
