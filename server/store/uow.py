# -*- coding: utf-8 -*-
"""Unit of Work（请求级/Batch 级原子事务与嵌套 SAVEPOINT 管理）。

约定：
* 最外层 `with UnitOfWork(account_id):` 开启事务（或复用外部已开启连接），
  全部成功则 `COMMIT`，任意异常则 `ROLLBACK`。
* 内部仓储调用 `with tx():` 时，如果已处于 `UnitOfWork` 中，自动使用嵌套
  `SAVEPOINT` 并在最外层统一提交；如果单独调用，也会自动开启并提交事务。
* 这样 `BatchRequest` 里的多个写接口和 `QuestClear` / `MailOpen` 等复合操作
  共享同一个原子边界，不会写出半截脏数据。
"""
from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager

from . import get_conn

_tls = threading.local()


def _depth() -> int:
    return int(getattr(_tls, "depth", 0))


def _set_depth(v: int) -> None:
    _tls.depth = v


class UnitOfWork:
    """可重入/可嵌套的 SQLite 事务边界。"""

    def __init__(self, account_id: int = 0, conn: sqlite3.Connection | None = None):
        self.account_id = int(account_id or 0)
        self._explicit_conn = conn
        self.conn: sqlite3.Connection | None = None
        self._mode = "none"
        self._sp = ""

    def __enter__(self) -> "UnitOfWork":
        self.conn = self._explicit_conn or get_conn()
        d = _depth()
        if d == 0 and not self.conn.in_transaction:
            self.conn.execute("BEGIN")
            self._mode = "root"
        else:
            self._sp = f"sp_uow_{d + 1}"
            self.conn.execute(f"SAVEPOINT {self._sp}")
            self._mode = "sp"
        _set_depth(d + 1)
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        d = max(0, _depth() - 1)
        _set_depth(d)
        conn = self.conn
        if conn is None:
            return
        if exc_type is None:
            if self._mode == "root":
                conn.commit()
            elif self._mode == "sp":
                conn.execute(f"RELEASE SAVEPOINT {self._sp}")
        else:
            try:
                if self._mode == "root":
                    conn.rollback()
                elif self._mode == "sp":
                    conn.execute(f"ROLLBACK TO SAVEPOINT {self._sp}")
                    conn.execute(f"RELEASE SAVEPOINT {self._sp}")
            except Exception:
                pass


@contextmanager
def tx(conn: sqlite3.Connection | None = None):
    """仓储写操作统一入口：如果在 UoW 内则参与外层事务，否则独立事务提交。"""
    c = conn or get_conn()
    d = _depth()
    if d > 0 or c.in_transaction:
        sp = f"sp_tx_{d + 1}"
        c.execute(f"SAVEPOINT {sp}")
        try:
            yield c
            c.execute(f"RELEASE SAVEPOINT {sp}")
        except Exception:
            try:
                c.execute(f"ROLLBACK TO SAVEPOINT {sp}")
                c.execute(f"RELEASE SAVEPOINT {sp}")
            except Exception:
                pass
            raise
    else:
        c.execute("BEGIN")
        try:
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise
