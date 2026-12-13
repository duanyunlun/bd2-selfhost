# -*- coding: utf-8 -*-
"""阶段 2 复现测试：baseline.py 与 state_backup.py 快照校验、Web 会话保留与还原一致性。"""
from __future__ import annotations

import json
import os
import sqlite3
from unittest import mock

from tests.fixtures.sandbox import IsolatedTestCase


class TestBaselineRestore(IsolatedTestCase):
    def test_restore_baseline_preserves_auth_web_session_and_reloads_caches(self):
        import live_ops
        import store
        from domain import auth_accounts as auth_dom
        from domain import baseline as baseline_dom
        from state.store import store as user_store
        from store.repos import account_repo, auth_repo

        main = self.env.seed_fresh_account("基线主档", activate=True)
        aid = int(main["id"])
        adm = auth_dom.ensure_default_admin()
        sid = auth_dom.create_web_session(int(adm["id"]))

        # 设置基线状态
        account_repo.set_last_play_pack(aid, 5)
        live_ops.save_notice_mode("custom")
        live_ops.upsert_notice({"Id": 777, "Title": "BaselineNotice"})
        snap = baseline_dom.save_baseline("基线V1", "测试快照", include_db=True)

        # 修改状态后，为某个玩家签发旧游戏会话，再执行还原
        account_repo.set_last_play_pack(aid, 99)
        live_ops.save_notice_mode("template")
        stale_game_tok = user_store.new_session(user_store.user_for_account(main))

        res = baseline_dom.restore_baseline(
            snap["id"],
            restore_ops=True,
            restore_db=True,
            preserve_session_id=sid,
        )
        self.assertEqual(res["restored"], snap["id"])
        # 1) 必须保留当前管理员的 auth_web_session（旧代码错查不存在的 auth_session）
        self.assertIsNotNone(auth_repo.get_session(sid), "restore_baseline 未保留 auth_web_session！")
        # 2) DB 与 live_ops 都回到基线
        self.assertEqual(int(account_repo.get_account_by_id(aid)["last_play_pack"]), 5)
        self.assertEqual(live_ops.get_notice_config()["mode"], "custom")
        # 3) 还原后旧游戏会话应已清理避免串档
        self.assertIsNone(user_store.user_by_session(stale_game_tok), "restore_baseline 未清理过期游戏 Cookie！")

    def test_restore_failure_rolls_back_config_and_rejects_corrupt_snapshot(self):
        import live_ops
        from domain import baseline as baseline_dom
        from store.repos import account_repo

        main = self.env.seed_fresh_account("异常回滚档", activate=True)
        aid = int(main["id"])
        # 设置基线状态
        account_repo.set_last_play_pack(aid, 3)
        live_ops.save_notice_mode("template")
        snap = baseline_dom.save_baseline("目标快照", include_db=True)

        # 在当前库与配置修改后，故意注入 _sqlite_restore_from_file 失败，验证 live_ops 不得停留在快照配置（不能形成混合态）
        account_repo.set_last_play_pack(aid, 44)
        live_ops.save_notice_mode("custom")
        live_ops.upsert_notice({"Id": 999, "Title": "LiveNotice"})

        with mock.patch.object(baseline_dom, "_sqlite_restore_from_file", side_effect=RuntimeError("db restore fail")):
            with self.assertRaises(RuntimeError):
                baseline_dom.restore_baseline(snap["id"], restore_ops=True, restore_db=True)

        self.assertEqual(live_ops.get_notice_config()["mode"], "custom", "DB 还原失败时竟提前覆盖了 live_ops 配置，造成混合态！")
        self.assertEqual(int(account_repo.get_account_by_id(aid)["last_play_pack"]), 44)

        # 损坏快照的 sqlite3 文件必须在还原前被 integrity_check 拦截，不得破坏当前库
        bad_snap = baseline_dom.save_baseline("损坏快照", include_db=True)
        bad_db = os.path.join(baseline_dom.backups_dir(), bad_snap["id"], "bd2.sqlite3")
        with open(bad_db, "wb") as f:
            f.write(b"NOT_A_VALID_SQLITE_FILE")
        with self.assertRaises(Exception):
            baseline_dom.restore_baseline(bad_snap["id"], restore_ops=True, restore_db=True)
        self.assertEqual(int(account_repo.get_account_by_id(aid)["last_play_pack"]), 44)

    def test_state_backup_cli_isolated_restore_and_rejects_corrupt(self):
        import importlib
        import store
        from tools import state_backup

        self.env.seed_fresh_account("CLI备份档", activate=True)
        store.get_conn().commit()
        os.environ["BD2_BACKUP_ROOT"] = os.path.join(self.env.root, "state_backups")
        importlib.reload(state_backup)

        bdir = state_backup.do_backup("iso_test")
        bname = os.path.basename(bdir)
        self.assertTrue(state_backup.verify(bname))

        # 破坏快照 sqlite3 后 restore 必须报错退出且保留原库
        with open(os.path.join(bdir, "bd2.sqlite3"), "wb") as f:
            f.write(b"corrupted")
        with self.assertRaises(SystemExit):
            state_backup.restore(bname)
        self.assertTrue(state_backup.summarize(self.env.db_path)["ok"])
