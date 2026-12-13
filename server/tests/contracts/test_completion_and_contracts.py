"""阶段 6：协议契约、路由可调用性、刻意未实现清单与 L0-L5 完成度回归测试。"""

import os
import sys
import unittest

SERVER_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if SERVER_DIR not in sys.path:
    sys.path.insert(0, SERVER_DIR)

from routes import ROUTES  # noqa: E402
from tools import audit_completion  # noqa: E402


class TestCompletionAndContracts(unittest.TestCase):
    def test_routes_registry_and_completion_audit(self):
        self.assertGreaterEqual(len(ROUTES), 670, "ROUTES 已注册路由数不应回退")
        for ep, fn in ROUTES.items():
            self.assertTrue(callable(fn), f"路由不可调用: {ep}")

        rep = audit_completion.compute_report()
        counts = rep["counts"]
        total = sum(counts.values())
        self.assertEqual(total, rep["all_tracked"])
        self.assertGreater(counts["L5"], 77, f"Phase 1/3 严格校验与 Domain 收敛后 L5 应高于基线 77: {counts}")
        self.assertEqual(len(rep["intentionally_unimplemented"]), 11)
        for ep in rep["intentionally_unimplemented"]:
            self.assertNotIn(ep, ROUTES, f"刻意未实现端点不应伪装进 ROUTES: {ep}")


if __name__ == "__main__":
    unittest.main()
