# -*- coding: utf-8 -*-
"""阶段 1.1 单元测试：UnitOfWork 健壮性与 init_db 缓存防重入验证。"""
from __future__ import annotations

import os
import sqlite3
import unittest
from pathlib import Path
from unittest import mock

from tests.fixtures.sandbox import IsolatedTestCase


class TestUowAndDbInit(IsolatedTestCase):
    def test_multi_connection_uow_depths_do_not_interfere(self):
        """conn1 已在 UoW 中时，conn2 上开启 UoW 应独立用 BEGIN/COMMIT，而非误用 SAVEPOINT。"""
        import store
        from store.uow import UnitOfWork

        c2_path = str(self.env.root / "extra.sqlite3")
        c2 = store.connect(c2_path)
        c2.execute("CREATE TABLE t(x INTEGER)")
        c2.commit()
        try:
            with UnitOfWork(1):
                with UnitOfWork(1, conn=c2) as u2:
                    self.assertEqual(u2._mode, "root", "第二条独立连接应开启 root 事务，不应共享主连接 depth")
                    c2.execute("INSERT INTO t(x) VALUES(42)")
                # u2 退出后 c2 应已提交且退出事务态
                self.assertFalse(c2.in_transaction)
            chk = store.connect(c2_path)
            try:
                self.assertEqual(chk.execute("SELECT x FROM t").fetchone()[0], 42)
            finally:
                chk.close()
        finally:
            c2.close()

    def test_tx_nested_with_uow_tracks_depth_accurately(self):
        """tx() 内部再进 UnitOfWork 应准确递增深度并使用唯一 SAVEPOINT 名。"""
        import store
        from store.uow import UnitOfWork, tx

        c = store.get_conn()
        with tx(c):
            with UnitOfWork(1, conn=c) as u_inner:
                self.assertEqual(u_inner._mode, "sp")
                c.execute("INSERT INTO meta(key, value) VALUES('t_outer', '1')")
                try:
                    with UnitOfWork(1, conn=c) as u_deep:
                        self.assertEqual(u_deep._mode, "sp")
                        c.execute("INSERT INTO meta(key, value) VALUES('t_deep', 'v')")
                        raise RuntimeError("abort deep")
                except RuntimeError:
                    pass
                self.assertIsNone(c.execute("SELECT value FROM meta WHERE key='t_deep'").fetchone())
                self.assertIsNotNone(c.execute("SELECT value FROM meta WHERE key='t_outer'").fetchone())
        self.assertFalse(c.in_transaction)

    def test_commit_failure_rolls_back_instead_of_zombie_transaction(self):
        """当 commit() 抛异常时，__exit__ 必须清理连接事务态（绝不留 in_transaction=True 僵尸事务）。"""
        import store
        from store.uow import UnitOfWork

        c = store.connect(str(self.env.root / "commit_fail.sqlite3"))
        c.execute("CREATE TABLE t(id INTEGER PRIMARY KEY)")
        c.commit()

        class FailingConn:
            def __init__(self, inner):
                self._inner = inner

            @property
            def in_transaction(self):
                return self._inner.in_transaction

            def execute(self, *args, **kwargs):
                return self._inner.execute(*args, **kwargs)

            def commit(self):
                raise sqlite3.OperationalError("simulated commit failure")

            def rollback(self):
                return self._inner.rollback()

            def close(self):
                return self._inner.close()

        fc = FailingConn(c)
        try:
            with self.assertRaises(sqlite3.OperationalError):
                with UnitOfWork(1, conn=fc):  # type: ignore[arg-type]
                    c.execute("INSERT INTO t(id) VALUES(1)")
                    self.assertTrue(c.in_transaction)
            self.assertFalse(c.in_transaction, "commit 失败后连接仍处于僵尸 in_transaction=True 状态")
            self.assertEqual(c.execute("SELECT COUNT(*) FROM t").fetchone()[0], 0)
        finally:
            c.close()

    def test_reset_thread_conn_clears_uow_depth(self):
        """异常切换或重置线程连接后，新的连接应能正常开启 root 事务（depth=0）。"""
        import store
        from store.uow import UnitOfWork

        u = UnitOfWork(1)
        u.__enter__()
        try:
            self.assertEqual(u._mode, "root")
            store.reset_thread_conn()
            with UnitOfWork(1) as u_new:
                self.assertEqual(u_new._mode, "root", "reset_thread_conn 后残留了旧 depth")
        finally:
            # 清理可能残留的 u
            try:
                u.__exit__(RuntimeError, RuntimeError("cleanup"), None)
            except Exception:
                pass

    def test_init_db_is_cached_and_does_not_implicitly_commit_active_uow(self):
        """已初始化的路径再次调用 init_db() 时不应执行 executescript 隐式提交外层在途事务。"""
        import store
        from store.uow import UnitOfWork

        # 先准备一个账号外键载体
        with UnitOfWork(0):
            store.get_conn().execute(
                "INSERT INTO meta(key, value) VALUES('init_test_pre', '1')"
            )

        with self.assertRaises(RuntimeError):
            with UnitOfWork(0):
                store.get_conn().execute(
                    "INSERT INTO meta(key, value) VALUES('should_rollback', '1')"
                )
                # 在事务中再次调用 init_db()，若它跑了 executescript 会把上面的 INSERT 提前提交！
                store.init_db()
                raise RuntimeError("trigger rollback")

        row = store.get_conn().execute("SELECT value FROM meta WHERE key='should_rollback'").fetchone()
        self.assertIsNone(row, "init_db() 在已初始化路径上触发了隐式 COMMIT，破坏了外层事务回滚")

    def test_invalidate_db_init_re_runs_migrations_after_db_file_replaced(self):
        """当同路径数据库被替换（如快照还原）并调用 invalidate_db_init 后，init_db 必须重新运行校验与迁移。"""
        import store

        target = str(self.env.db_path)
        with mock.patch("store.migrate_v2.ensure_v2", wraps=__import__("store.migrate_v2", fromlist=["ensure_v2"]).ensure_v2) as spy:
            store.init_db()  # 已缓存，不应再调 ensure_v2
            self.assertEqual(spy.call_count, 0)
            store.invalidate_db_init(target)
            store.init_db()  # 失效后应重新跑一次
            self.assertEqual(spy.call_count, 1)


if __name__ == "__main__":
    unittest.main()
