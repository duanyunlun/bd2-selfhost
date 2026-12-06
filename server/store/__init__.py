# -*- coding: utf-8 -*-
"""SQLite 存储层：连接管理 + schema 初始化 + 版本。

* 标准库 `sqlite3`，零依赖；库文件 `state/bd2.sqlite3`，WAL 模式。
* 每个线程一个连接（`ThreadingHTTPServer` 是多线程的）。
* schema 版本记在 `meta.schema_version`，后续加字段走 `migrate.py`。
"""
from __future__ import annotations

import os
import sqlite3
import threading

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# 可用环境变量覆盖（测试/演练时必须指到临时库，避免动真实存档）
DB_PATH = os.environ.get("BD2_STATE_DB") or os.path.join(HERE, "state", "bd2.sqlite3")
SCHEMA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema.sql")
SCHEMA_VERSION = 1

_local = threading.local()
_init_lock = threading.Lock()
_initialized = False


def connect(path: str | None = None) -> sqlite3.Connection:
    # 注意：默认值**不能**写成 `path: str = DB_PATH`——默认参数在函数定义时就求值了，
    # 之后改 store.DB_PATH 不会生效，测试会误写真实存档（踩过）。
    path = path or DB_PATH
    conn = sqlite3.connect(path, check_same_thread=False, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def get_conn() -> sqlite3.Connection:
    """当前线程的连接（懒创建）。"""
    conn = getattr(_local, "conn", None)
    if conn is None:
        conn = connect()
        _local.conn = conn
    return conn


def init_db(path: str | None = None) -> sqlite3.Connection:
    """建库建表（幂等），返回当前线程连接。"""
    global _initialized
    path = path or DB_PATH
    with _init_lock:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        conn = get_conn()
        with open(SCHEMA_PATH, encoding="utf-8") as f:
            conn.executescript(f.read())
        cur = conn.execute("SELECT value FROM meta WHERE key='schema_version'")
        row = cur.fetchone()
        if row is None:
            conn.execute("INSERT INTO meta(key,value) VALUES('schema_version',?)",
                         (str(SCHEMA_VERSION),))
        conn.commit()
        _initialized = True
    return conn


def get_meta(key: str, default: str = "") -> str:
    row = get_conn().execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def set_meta(key: str, value: str) -> None:
    conn = get_conn()
    conn.execute("INSERT INTO meta(key,value) VALUES(?,?) "
                 "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
    conn.commit()
