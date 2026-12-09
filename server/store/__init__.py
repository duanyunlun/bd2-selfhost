# -*- coding: utf-8 -*-
"""SQLite 存储层：连接管理 + schema v2 初始化 + 无损自动迁移。

* 标准库 `sqlite3`，零依赖；库文件 `state/bd2.sqlite3`，WAL 模式。
* 每个线程一个连接（`ThreadingHTTPServer` 是多线程的）。
* 修改 `store.DB_PATH` 后，当前线程会自动重连到新的数据库路径，防止测试脚本误写主存档。
"""
from __future__ import annotations

import os
import sqlite3
import threading

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# 可用环境变量覆盖（测试/演练时必须指到临时库，避免动真实存档）
DB_PATH = os.environ.get("BD2_STATE_DB") or os.path.join(HERE, "state", "bd2.sqlite3")
SCHEMA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema_v2.sql")
MP_SCHEMA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema_multiplayer.sql")
SCHEMA_VERSION = 2

_local = threading.local()
_init_lock = threading.Lock()
_initialized_paths: set[str] = set()


def connect(path: str | None = None) -> sqlite3.Connection:
    path = os.path.abspath(path or DB_PATH)
    conn = sqlite3.connect(path, check_same_thread=False, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def get_conn() -> sqlite3.Connection:
    """当前线程的连接（若 DB_PATH 变更则自动切换到新路径）。"""
    target = os.path.abspath(DB_PATH)
    conn = getattr(_local, "conn", None)
    cur_path = getattr(_local, "db_path", None)
    if conn is None or cur_path != target:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
        conn = connect(target)
        _local.conn = conn
        _local.db_path = target
    return conn


def reset_thread_conn() -> None:
    conn = getattr(_local, "conn", None)
    if conn is not None:
        try:
            conn.close()
        except Exception:
            pass
    _local.conn = None
    _local.db_path = None


def init_db(path: str | None = None) -> sqlite3.Connection:
    """建库建表并自动从 v1 无损迁移到 v2（幂等），返回当前线程连接。"""
    global DB_PATH
    if path is not None:
        DB_PATH = path
    target = os.path.abspath(DB_PATH)
    with _init_lock:
        os.makedirs(os.path.dirname(target), exist_ok=True)
        conn = get_conn()
        from .migrate_v2 import ensure_v2
        ensure_v2(conn)
        if os.path.isfile(MP_SCHEMA_PATH):
            with open(MP_SCHEMA_PATH, encoding="utf-8") as mf:
                conn.executescript(mf.read())
        cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(account)").fetchall()}
        if "auth_user_id" not in cols:
            conn.execute("ALTER TABLE account ADD COLUMN auth_user_id INTEGER NOT NULL DEFAULT 0")
        conn.execute(
            "UPDATE account SET auth_user_id = ("
            "  SELECT id FROM auth_user WHERE auth_user.account_id = account.id LIMIT 1"
            ") WHERE auth_user_id = 0 AND EXISTS ("
            "  SELECT 1 FROM auth_user WHERE auth_user.account_id = account.id"
            ")"
        )
        adm = conn.execute("SELECT id FROM auth_user WHERE role='admin' ORDER BY id LIMIT 1").fetchone()
        if adm is not None:
            conn.execute(
                "UPDATE account SET auth_user_id=? WHERE auth_user_id=0 AND slot_tag!='peer'",
                (int(adm["id"]),),
            )
        conn.commit()
        _initialized_paths.add(target)
        return conn


def get_meta(key: str, default: str = "") -> str:
    row = get_conn().execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def set_meta(key: str, value: str) -> None:
    conn = get_conn()
    conn.execute(
        "INSERT INTO meta(key,value) VALUES(?,?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )
    conn.commit()
