"""阶段 6：多账号多线程并发请求隔离与锁安全性集成测试。"""

import os
import sys
import threading
import unittest

SERVER_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if SERVER_DIR not in sys.path:
    sys.path.insert(0, SERVER_DIR)

import context  # noqa: E402
import dispatch  # noqa: E402
import store  # noqa: E402
from domain import economy as economy_dom, slots as slots_dom  # noqa: E402
from state.player import player  # noqa: E402
from store.repos import account_repo, economy_repo  # noqa: E402
from store.uow import UnitOfWork  # noqa: E402
from tests.fixtures.sandbox import IsolatedServerEnv  # noqa: E402


class TestMultiAccountConcurrency(unittest.TestCase):
    def test_concurrent_interleaved_requests_across_two_accounts_zero_leak_zero_busy(self):
        """4 并发线程交替对两个独立账号执行读/写/购买/装备制造请求，零异常、零 SQLITE_BUSY、零串号。"""
        with IsolatedServerEnv("conc-2acct") as env:
            s1 = env.seed_fresh_account()
            s2 = slots_dom.create_fresh_slot("ConcSlotB", activate=False)
            aid1, ow1, key1 = int(s1["id"]), int(s1["owner_index"]), str(s1["user_key"])
            acct2 = account_repo.get_account_by_id(int(s2["id"]))
            aid2, ow2, key2 = int(acct2["id"]), int(acct2["owner_index"]), str(acct2["user_key"])

            # 给账号 1 初始 20000 金币，账号 2 初始 50000 金币，区分余额并避免混号
            with UnitOfWork(aid1):
                account_repo.upsert_profile(aid1, {"gold": 20000})
                economy_repo.set_item_count(aid1, 4, 0, 20000)
            with UnitOfWork(aid2):
                account_repo.upsert_profile(aid2, {"gold": 50000})
                economy_repo.set_item_count(aid2, 4, 0, 50000)

            errors: list[str] = []
            seen_owners: dict[int, set[int]] = {aid1: set(), aid2: set()}
            seen_lock = threading.Lock()
            barrier = threading.Barrier(4)

            def _call(aid: int, ow: int, key: str, ep: str, body: dict):
                raw_req = env.make_request(ep, key, body, account_id=aid, owner_index=ow)
                with player.lock:
                    with context.use_context(raw_req.ctx):
                        resp = dispatch.handle(ep, raw_req)
                if resp.status != 200:
                    raise AssertionError(f"{ep} status={resp.status}")
                env_obj, obj = env.decode_response(ep, key, resp)
                err_type = int(env_obj.get("errorType") or 0)
                if err_type != 0:
                    raise AssertionError(f"{ep} errorType={err_type} msg={env_obj.get('errorMessage')}")
                return obj

            def worker(tid: int, aid: int, ow: int, key: str, buy_times: int):
                try:
                    barrier.wait(timeout=5)
                    for step in range(buy_times):
                        u_obj = _call(aid, ow, key, "UserContentsInfo", {})
                        resp_ow = int(u_obj.get("OwnerIndex") or 0)
                        with seen_lock:
                            seen_owners[aid].add(resp_ow)
                        # 每次买商店 1 号无上限商品 1（50 金币 -> 1 天赋特效药）
                        _call(aid, ow, key, "ShopBuy", {
                            "ShopBuyInfo": [{"ShopId": 1, "ItemInfo": [{"Id": 1, "ItemCount": 1}]}],
                        })
                        # 查询背包与商店限购状态
                        _call(aid, ow, key, "ShopInfo", {"ShopId": 1})
                        if step % 2 == 0:
                            _call(aid, ow, key, "ItemInfo", {})
                except Exception as exc:
                    with seen_lock:
                        errors.append(f"worker-{tid}(aid={aid}): {type(exc).__name__}: {exc}")
                finally:
                    store.reset_thread_conn()

            threads = [
                threading.Thread(target=worker, args=(0, aid1, ow1, key1, 5)),
                threading.Thread(target=worker, args=(1, aid1, ow1, key1, 5)),
                threading.Thread(target=worker, args=(2, aid2, ow2, key2, 5)),
                threading.Thread(target=worker, args=(3, aid2, ow2, key2, 5)),
            ]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=30)

            store.reset_thread_conn()
            self.assertEqual(errors, [], f"并发测试出现异常: {errors}")
            self.assertEqual(seen_owners[aid1], {ow1}, f"账号 1 UserContentsInfo 返回了错误 OwnerIndex: {seen_owners[aid1]}")
            self.assertEqual(seen_owners[aid2], {ow2}, f"账号 2 UserContentsInfo 返回了错误 OwnerIndex: {seen_owners[aid2]}")

            # 验证两个账号各消费 10 * 50 = 500 金币，精确落库无丢失更新
            p1 = account_repo.get_profile(aid1)
            p2 = account_repo.get_profile(aid2)
            g1 = int(p1["gold"])
            g2 = int(p2["gold"])
            self.assertEqual(g1, 19500, f"账号 1 并发购买后金币应为 19500，实际={g1}")
            self.assertEqual(g2, 49500, f"账号 2 并发购买后金币应为 49500，实际={g2}")
            self.assertEqual(g1, economy_repo.item_count(aid1, 4, 0))
            self.assertEqual(g2, economy_repo.item_count(aid2, 4, 0))


if __name__ == "__main__":
    unittest.main()
