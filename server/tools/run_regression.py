# -*- coding: utf-8 -*-
"""BD2SelfHost 统一自动化回归测试入口。

用法示例：
  python server/tools/run_regression.py --suite quick
  python server/tools/run_regression.py --suite all
  python server/tools/run_regression.py --suite tx
  python server/tools/run_regression.py --suite all --with-live-snapshot

特性：
1. 明确报告 PASS / FAIL / SKIP / NOT RUN，禁止把 SKIP/NOT RUN 当成 PASS；
2. 运行前后自动核验真实存档与配置（bd2.sqlite3* / users.json / coverage.json / server.json / live_ops.json）
   的 mtime 与长度未发生任何变化，若发生污染立即报 ISOLATION_BREACH 并返回非零退出码。
"""
from __future__ import annotations

import argparse
import os
import sys
import time
import unittest
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parents[1]
TESTS_DIR = SERVER_DIR / "tests"
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

SUITES: dict[str, list[str]] = {
    "quick": ["unit"],
    "tx": ["unit/test_uow*", "integration/test_direct_commit_bypass*", "integration/test_request_and_batch_tx*", "integration/test_route_parse_errors*", "integration/test_tcp_identity*"],
    "saves": ["integration/test_multi_account*", "integration/test_slot_lifecycle*", "integration/test_baseline_restore*", "regression/test_v1_migration*"],
    "economy": ["integration/test_economy*", "integration/test_ssot*"],
    "multiaccount": ["integration/test_multi_account*"],
    "multiplayer": ["integration/test_guild_pvp_social*", "integration/test_tcp_identity*"],
    "protocol": ["contracts"],
    "admin": ["integration/test_admin*"],
    "progression": ["integration/test_progression_workshop*"],
    "launcher": ["regression/test_client_and_updater*"],
    "arch": ["regression/test_architecture_boundaries*"],
    "all": ["unit", "integration", "contracts", "regression"],
    "release-check": ["unit", "integration", "contracts", "regression"],
}

WATCHED_REAL_FILES = [
    SERVER_DIR / "state" / "bd2.sqlite3",
    SERVER_DIR / "state" / "bd2.sqlite3-wal",
    SERVER_DIR / "state" / "users.json",
    SERVER_DIR / "state" / "coverage.json",
    SERVER_DIR / "config" / "server.json",
    SERVER_DIR / "config" / "live_ops.json",
]


def _snapshot_fingerprints() -> dict[Path, tuple[bool, int, int]]:
    out: dict[Path, tuple[bool, int, int]] = {}
    for p in WATCHED_REAL_FILES:
        if p.exists():
            st = p.stat()
            out[p] = (True, int(st.st_size), int(st.st_mtime_ns))
        else:
            out[p] = (False, 0, 0)
    return out


class _CountingResult(unittest.TextTestResult):
    def __init__(self, stream, descriptions, verbosity):
        super().__init__(stream, descriptions, verbosity)
        self.passed = 0

    def addSuccess(self, test):
        super().addSuccess(test)
        self.passed += 1


def _discover_suite(suite_name: str) -> tuple[unittest.TestSuite, list[str]]:
    specs = SUITES[suite_name]
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    not_run_notes: list[str] = []

    for spec in specs:
        if "/" in spec:
            sub_dir, pat = spec.split("/", 1)
            target_dir = TESTS_DIR / sub_dir
            pattern = pat if pat.endswith(".py") else f"{pat}.py"
        else:
            target_dir = TESTS_DIR / spec
            pattern = "test_*.py"
        if not target_dir.is_dir():
            not_run_notes.append(f"{spec} (目录不存在)")
            continue
        found = loader.discover(start_dir=str(target_dir), pattern=pattern, top_level_dir=str(SERVER_DIR))
        if found.countTestCases() == 0:
            not_run_notes.append(f"{spec} (暂无匹配用例)")
        else:
            suite.addTests(found)
    return suite, not_run_notes


def main() -> int:
    ap = argparse.ArgumentParser(description="BD2SelfHost 统一回归测试入口")
    ap.add_argument("--suite", choices=sorted(SUITES.keys()), default="quick")
    ap.add_argument("--with-live-snapshot", action="store_true", help="显式允许通过只读 SQLite Backup API 拍一份真实存档临时副本验证迁移兼容性")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    if args.with_live_snapshot:
        os.environ["BD2_WITH_LIVE_SNAPSHOT"] = "1"
    else:
        os.environ.pop("BD2_WITH_LIVE_SNAPSHOT", None)

    before_fp = _snapshot_fingerprints()
    suite, not_run_notes = _discover_suite(args.suite)
    total = suite.countTestCases()

    print("=" * 72)
    print(f"BD2SelfHost 回归套件: {args.suite}  (发现用例: {total})")
    print("=" * 72)

    t0 = time.time()
    runner = unittest.TextTestRunner(
        verbosity=2 if args.verbose else 1,
        resultclass=_CountingResult,
    )
    res: _CountingResult = runner.run(suite)  # type: ignore[assignment]
    elapsed = time.time() - t0

    after_fp = _snapshot_fingerprints()
    breaches: list[str] = []
    for p, b_val in before_fp.items():
        a_val = after_fp[p]
        if a_val != b_val:
            breaches.append(f"{p}: before={b_val} after={a_val}")

    failed = len(res.failures) + len(res.errors)
    skipped = len(res.skipped)
    passed = res.passed
    not_run_cnt = len(not_run_notes)

    print("-" * 72)
    print(f"耗时: {elapsed:.2f}s | PASS={passed} | FAIL={failed} | SKIP={skipped} | NOT RUN={not_run_cnt}")
    if res.skipped:
        for test, reason in res.skipped:
            print(f"  [SKIP] {test}: {reason}")
    for note in not_run_notes:
        print(f"  [NOT RUN] {note}")
    if breaches:
        print("  [ISOLATION_BREACH] 检测到真实运行文件被测试修改：")
        for b in breaches:
            print(f"    - {b}")
        return 2
    print("真实存档与配置隔离校验: PASS (零变化)")
    if total == 0:
        print("结果: FAIL (未发现任何可执行测试)")
        return 1
    if failed > 0:
        print("结果: FAIL")
        return 1
    print("结果: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
