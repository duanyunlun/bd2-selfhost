# -*- coding: utf-8 -*-
"""阶段 1.2 复现测试：禁止仓储/领域绕过 UnitOfWork 直接提交，确保嵌套 SAVEPOINT 原子可回滚。"""
from __future__ import annotations

import ast
import unittest
from pathlib import Path

from tests.fixtures.sandbox import IsolatedTestCase, SERVER_DIR


class TestDirectCommitBypass(IsolatedTestCase):
    def test_multiplayer_writes_inside_outer_uow_do_not_break_savepoint_and_rollback(self):
        from domain import economy, pvp_arena, social_multiplayer as mp_dom
        from store.repos import economy_repo, multiplayer_repo
        from store.uow import UnitOfWork

        s1 = self.env.seed_fresh_account("玩家A")
        s2 = self.env.seed_fresh_account("玩家B")
        aid1, aid2 = int(s1["id"]), int(s2["id"])
        owner2 = int(s2["owner_index"])

        # 准备好友申请与助战次数
        mp_dom.friend_send(aid1, owner2)
        multiplayer_repo.upsert_supporter(aid1, 1, 1, 1, 1000)
        multiplayer_repo.increment_supporter_usage(aid1, 1)
        gold_before = economy_repo.item_count(aid1, 4, 0)

        # 在外层 UnitOfWork（模拟 BatchRequest）内执行多个联机写操作然后强制回滚
        with self.assertRaises(RuntimeError):
            with UnitOfWork(aid1):
                multiplayer_repo.ensure_pvp_user(aid1)
                mp_dom.friend_send_remove(aid1, owner2)
                mp_dom.supporter_reward(aid1, [1])
                mp_dom.char_vote_save(aid1, 10, 1)
                pvp_arena.pvp_season_reward(aid1)
                raise RuntimeError("abort outer batch")

        # 回滚后：pending 好友申请仍在、supporter 未被标记已领、投票未写入、金币未增加
        self.assertIsNotNone(multiplayer_repo.get_friend_relation(aid1, aid2))
        sups = multiplayer_repo.list_supporters(aid1)
        self.assertEqual(int(sups[0]["reward_count"]), 0, "supporter_reward 绕过外层 UoW 提前提交了")
        self.assertEqual(mp_dom.char_vote_info(aid1)["VoteInfo"], [], "char_vote_save 绕过外层 UoW 提前提交了")
        self.assertEqual(economy_repo.item_count(aid1, 4, 0), gold_before)

    def test_no_bypass_commits_in_runtime_server_code(self):
        """静态检查：运行时代码禁止在 store/uow.py、init/migrate、baseline 备份之外直调 commit/rollback/executescript。"""
        allowed_rel = {
            "store/uow.py",
            "store/__init__.py",
            "store/migrate.py",
            "store/migrate_v2.py",
            "domain/baseline.py",
        }
        violations: list[str] = []
        for py in SERVER_DIR.rglob("*.py"):
            rel = py.relative_to(SERVER_DIR).as_posix()
            if rel.startswith(("tools/", "tests/", "_snapshots/", "state/", "data/", "logs/", "backups/")):
                continue
            if rel in allowed_rel:
                continue
            src = py.read_text(encoding="utf-8", errors="replace")
            tree = ast.parse(src, filename=str(py))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                    if node.func.attr in ("commit", "rollback", "executescript"):
                        violations.append(f"{rel}:{node.lineno} .{node.func.attr}()")
                elif isinstance(node, ast.With):
                    for item in node.items:
                        if isinstance(item.context_expr, ast.Name) and item.context_expr.id == "conn":
                            violations.append(f"{rel}:{node.lineno} with conn:")
        self.assertEqual(violations, [], f"发现绕过 UoW 的直接提交:\n" + "\n".join(violations))


if __name__ == "__main__":
    unittest.main()
