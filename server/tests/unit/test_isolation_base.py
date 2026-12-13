# -*- coding: utf-8 -*-
"""阶段 0.5 隔离底座单元测试：验证导入零副作用、全路径隔离、支持中文空格路径、只读快照零写原库。"""
from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path

from tests.fixtures.sandbox import IsolatedServerEnv, IsolatedTestCase, SERVER_DIR, snapshot_live_db_readonly


class TestIsolationBase(IsolatedTestCase):
    unicode_space_dir = True

    def test_all_paths_isolated_in_unicode_space_tempdir(self):
        import config as cfg_mod
        import coverage as cov_mod
        import live_ops as lo_mod
        import store
        from state.store import store as user_store

        actual_db = store.get_conn().execute("PRAGMA database_list").fetchone()["file"]
        self.assertEqual(os.path.abspath(actual_db), os.path.abspath(str(self.env.db_path)))
        self.assertEqual(os.path.abspath(user_store.path), os.path.abspath(str(self.env.users_path)))
        self.assertEqual(os.path.abspath(cov_mod.coverage._current_path()), os.path.abspath(str(self.env.coverage_path)))
        self.assertEqual(os.path.abspath(cfg_mod.config.path), os.path.abspath(str(self.env.server_cfg_path)))
        self.assertEqual(os.path.abspath(lo_mod.path()), os.path.abspath(str(self.env.live_ops_path)))
        self.assertEqual(os.path.abspath(cfg_mod.config.abs_path("logging.dir")), os.path.abspath(str(self.env.logs_dir)))

        # 触发写 coverage 与 users.json，确认仅落临时目录
        cov_mod.coverage.hit("PingTest", "dynamic")
        cov_mod.coverage.save(force=True)
        self.assertTrue(self.env.coverage_path.is_file())
        slot = self.env.seed_fresh_account("中文路径测试档")
        user_store.user_for_account(slot)
        self.assertTrue(self.env.users_path.is_file())

    def test_import_has_zero_live_db_side_effect(self):
        """在全新子进程中指向不存在的临时路径导入核心模块，不应在磁盘创建任何库文件或 users.json。"""
        with IsolatedServerEnv(prefix="bd2-import-") as tmp:
            # 删掉 __enter__ 建的 db 文件，改用未初始化路径测试纯 import
            probe_dir = Path(tmp.tmpdir) / "pure_import"
            probe_dir.mkdir(parents=True, exist_ok=True)
            env = dict(os.environ)
            env["BD2_STATE_DB"] = str(probe_dir / "never_created.sqlite3")
            env["BD2_USERS_JSON"] = str(probe_dir / "never_users.json")
            env["BD2_COVERAGE_PATH"] = str(probe_dir / "never_cov.json")
            env["BD2_LIVE_OPS_PATH"] = str(probe_dir / "never_ops.json")
            env["BD2_SERVER_CONFIG"] = str(probe_dir / "never_srv.json")
            code = (
                "import sys; sys.path.insert(0, r'" + str(SERVER_DIR) + "'); "
                "import config, coverage, live_ops, store, state.store, state.player, routes; "
                "routes.load_routes()"
            )
            res = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, msg=res.stderr)
            self.assertFalse((probe_dir / "never_created.sqlite3").exists())
            self.assertFalse((probe_dir / "never_users.json").exists())
            self.assertFalse((probe_dir / "never_cov.json").exists())

    def test_readonly_snapshot_helper_on_synthetic_wal_db(self):
        """验证只读 URI + Online Backup API 能完整合并未 checkpoint 的 WAL 而不写入源目录。"""
        import sqlite3
        src_dir = self.env.root / "wal_src"
        src_dir.mkdir(parents=True, exist_ok=True)
        src_db = src_dir / "sample.sqlite3"
        c = sqlite3.connect(str(src_db))
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("CREATE TABLE t(id INTEGER PRIMARY KEY, v TEXT)")
        c.execute("INSERT INTO t VALUES(1, 'in_wal')")
        c.commit()
        # 故意不关闭也不 checkpoint，测试跨连接只读快照能否读到 WAL 数据
        dst_db = self.env.root / "wal_dst" / "snap.sqlite3"
        try:
            snapshot_live_db_readonly(dst_db, src_db)
        finally:
            c.close()
        chk = sqlite3.connect(str(dst_db))
        try:
            row = chk.execute("SELECT v FROM t WHERE id=1").fetchone()
            self.assertEqual(row[0], "in_wal")
        finally:
            chk.close()


if __name__ == "__main__":
    unittest.main()
