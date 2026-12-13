# -*- coding: utf-8 -*-
"""SQLite 存储层：连接管理 + schema v2/v3 初始化 + 无损自动迁移。

* 标准库 `sqlite3`，零依赖；库文件 `state/bd2.sqlite3`，WAL 模式。
* 每个线程一个连接（`ThreadingHTTPServer` 是多线程的）。
* 修改 `store.DB_PATH` 或调用 `invalidate_db_init()` 后，工作线程会自动重连并清理旧事务深度。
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
SCHEMA_VERSION = 3

_local = threading.local()
_init_lock = threading.Lock()
_initialized_paths: set[str] = set()
_db_generation: int = 0


def connect(path: str | None = None) -> sqlite3.Connection:
    path = os.path.abspath(path or DB_PATH)
    conn = sqlite3.connect(path, check_same_thread=False, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=10000")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def _reset_uow_depth(conn: sqlite3.Connection | None) -> None:
    try:
        from . import uow as uow_mod
        uow_mod.reset_conn_depth(conn)
    except Exception:
        pass


def get_conn() -> sqlite3.Connection:
    """当前线程的连接（若 DB_PATH 变更或数据库代际失效则自动重连）。"""
    target = os.path.abspath(DB_PATH)
    conn = getattr(_local, "conn", None)
    cur_path = getattr(_local, "db_path", None)
    cur_gen = getattr(_local, "db_gen", -1)
    if conn is None or cur_path != target or cur_gen != _db_generation:
        if conn is not None:
            _reset_uow_depth(conn)
            try:
                conn.close()
            except Exception:
                pass
        conn = connect(target)
        _local.conn = conn
        _local.db_path = target
        _local.db_gen = _db_generation
    return conn


def reset_thread_conn() -> None:
    conn = getattr(_local, "conn", None)
    if conn is not None:
        _reset_uow_depth(conn)
        try:
            conn.close()
        except Exception:
            pass
    _local.conn = None
    _local.db_path = None
    _local.db_gen = -1


def invalidate_db_init(path: str | None = None) -> None:
    """在数据库文件被外部替换/还原后，使初始化缓存及全部工作线程的连接失效。"""
    global _db_generation
    with _init_lock:
        _db_generation += 1
        if path is None:
            _initialized_paths.clear()
        else:
            _initialized_paths.discard(os.path.abspath(path))
    reset_thread_conn()


def init_db(path: str | None = None, *, force: bool = False) -> sqlite3.Connection:
    """建库建表并自动从 v1 无损迁移到 v2（带路径缓存去重），返回当前线程连接。"""
    global DB_PATH
    if path is not None:
        DB_PATH = path
    target = os.path.abspath(DB_PATH)
    with _init_lock:
        if not force and target in _initialized_paths and os.path.isfile(target):
            return get_conn()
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
        import time as _t
        with open(SCHEMA_PATH, encoding="utf-8") as sf:
            for stmt in sf.read().split(";"):
                st = stmt.strip()
                if st.upper().startswith("CREATE TABLE IF NOT EXISTS SCHEMA_META") or st.upper().startswith("CREATE INDEX"):
                    conn.execute(st)
        conn.execute(
            "INSERT INTO schema_meta(key, value, updated_at) VALUES('schema_version', ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
            (str(SCHEMA_VERSION), int(_t.time())),
        )
        conn.commit()
        _initialized_paths.add(target)
        return conn


def get_meta(key: str, default: str = "") -> str:
    row = get_conn().execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def set_meta(key: str, value: str) -> None:
    from .uow import tx
    with tx() as conn:
        conn.execute(
            "INSERT INTO meta(key,value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )
