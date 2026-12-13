# -*- coding: utf-8 -*-
"""Unit of Work（按连接追踪深度、嵌套 SAVEPOINT 与失败补偿回滚）。

约定：
* 最外层 `with UnitOfWork(account_id):` 开启根事务（`BEGIN IMMEDIATE` 防 WAL 读升写瞬时锁冲突），
  全部成功且未被 `mark_rollback()` 时 `COMMIT`，异常或回滚标记时 `ROLLBACK`。
* 内部仓储调用 `with tx():` 时，若已处于 `UnitOfWork` 中，自动使用唯一递增名 `SAVEPOINT`
  并同步递增该连接的事务深度；若单独调用，也会自动开启并提交根事务。
* 只读接口可使用 `UnitOfWork(account_id, readonly=True)`，不持有写事务。
"""
from __future__ import annotations

import itertools
import sqlite3
import sys
import threading
from contextlib import contextmanager

from . import get_conn, reset_thread_conn

_tls = threading.local()
_sp_counter = itertools.count(1)


def _depths_map() -> dict[int, int]:
    m = getattr(_tls, "depths", None)
    if m is None:
        m = {}
        _tls.depths = m
    return m


def _depth_of(conn: sqlite3.Connection) -> int:
    return int(_depths_map().get(id(conn), 0))


def _set_depth_of(conn: sqlite3.Connection, val: int) -> None:
    m = _depths_map()
    v = max(0, int(val))
    if v == 0:
        m.pop(id(conn), None)
    else:
        m[id(conn)] = v


def reset_conn_depth(conn: sqlite3.Connection | None = None) -> None:
    """连接关闭或切换时重置该连接在本线程的事务深度计数。"""
    m = getattr(_tls, "depths", None)
    if not m:
        return
    if conn is None:
        m.clear()
    else:
        m.pop(id(conn), None)


def _next_sp(prefix: str) -> str:
    return f"{prefix}_{next(_sp_counter)}"


def _rollback_quietly(conn: sqlite3.Connection, mode: str, sp: str, *, reset_on_fail: bool = True) -> None:
    try:
        if mode == "root":
            if getattr(conn, "in_transaction", False):
                conn.rollback()
        elif mode == "sp" and sp:
            conn.execute(f"ROLLBACK TO SAVEPOINT {sp}")
            conn.execute(f"RELEASE SAVEPOINT {sp}")
    except Exception as rb_err:
        print(f"[uow] rollback failed (mode={mode} sp={sp}): {rb_err}", file=sys.stderr)
        if mode == "root" and reset_on_fail:
            try:
                reset_thread_conn()
            except Exception:
                pass


class UnitOfWork:
    """可重入/可嵌套、按连接隔离的 SQLite 事务边界。"""

    def __init__(
        self,
        account_id: int = 0,
        conn: sqlite3.Connection | None = None,
        *,
        immediate: bool = True,
        readonly: bool = False,
    ):
        self.account_id = int(account_id or 0)
        self._explicit_conn = conn
        self.immediate = bool(immediate)
        self.readonly = bool(readonly)
        self.conn: sqlite3.Connection | None = None
        self._mode = "none"
        self._sp = ""
        self._rollback_only = False

    def mark_rollback(self) -> None:
        self._rollback_only = True

    def __enter__(self) -> "UnitOfWork":
        if self.readonly:
            self._mode = "readonly"
            self.conn = self._explicit_conn or get_conn()
            return self

        self.conn = self._explicit_conn or get_conn()
        d = _depth_of(self.conn)
        if d == 0 and not self.conn.in_transaction:
            self.conn.execute("BEGIN IMMEDIATE" if self.immediate else "BEGIN")
            self._mode = "root"
        else:
            self._sp = _next_sp("sp_uow")
            self.conn.execute(f"SAVEPOINT {self._sp}")
            self._mode = "sp"
        _set_depth_of(self.conn, d + 1)
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        if self._mode in ("none", "readonly"):
            return
        conn = self.conn
        if conn is None:
            return
        _set_depth_of(conn, _depth_of(conn) - 1)
        should_rollback = (exc_type is not None) or self._rollback_only
        if not should_rollback:
            try:
                if self._mode == "root":
                    conn.commit()
                elif self._mode == "sp":
                    conn.execute(f"RELEASE SAVEPOINT {self._sp}")
            except Exception as commit_err:
                print(f"[uow] commit/release failed (mode={self._mode} sp={self._sp}): {commit_err}", file=sys.stderr)
                _rollback_quietly(conn, self._mode, self._sp, reset_on_fail=(self._explicit_conn is None))
                raise
        else:
            _rollback_quietly(conn, self._mode, self._sp, reset_on_fail=(self._explicit_conn is None))


@contextmanager
def tx(conn: sqlite3.Connection | None = None, *, immediate: bool = True):
    """仓储写操作统一入口：如果在 UoW 内则参与外层事务，否则独立事务提交。"""
    c = conn or get_conn()
    d = _depth_of(c)
    if d > 0 or c.in_transaction:
        mode = "sp"
        sp = _next_sp("sp_tx")
        c.execute(f"SAVEPOINT {sp}")
    else:
        mode = "root"
        sp = ""
        c.execute("BEGIN IMMEDIATE" if immediate else "BEGIN")
    _set_depth_of(c, d + 1)
    try:
        yield c
        if mode == "root":
            c.commit()
        else:
            c.execute(f"RELEASE SAVEPOINT {sp}")
    except Exception as err:
        _rollback_quietly(c, mode, sp, reset_on_fail=(conn is None))
        raise
    finally:
        _set_depth_of(c, _depth_of(c) - 1)
