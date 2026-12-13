# -*- coding: utf-8 -*-
"""阶段 1.3 复现测试：单请求事务边界 & Batch 子请求 SAVEPOINT 隔离与异常/非零 errorType 回滚。"""
from __future__ import annotations

import base64
import json
import unittest
from unittest import mock

from tests.fixtures.sandbox import IsolatedTestCase


class TestRequestAndBatchTx(IsolatedTestCase):
    def _encrypt_batch(self, key: str, items: list[dict]) -> bytes:
        import protocol
        plain = json.dumps(items, ensure_ascii=False).encode("utf-8")
        return protocol.aes.encrypt(plain, key).encode("ascii")

    def _encrypt_payload(self, endpoint: str, key: str, payload: dict) -> str:
        import protocol
        raw = protocol.encode(endpoint + "Request", payload)
        return base64.b64encode(raw).decode("ascii")

    def test_single_request_dispatch_rolls_back_on_mid_execution_exception(self):
        """单请求写路由内部未使用 UoW 时，dispatch.handle 外层事务也必须保证半途中止全回滚。"""
        import context
        import dispatch
        from routes import Request, ROUTES
        from store.repos import economy_repo
        from store.uow import UnitOfWork

        slot = self.env.seed_fresh_account("单请求事务测试")
        aid = int(slot["id"])
        key = str(slot["user_key"])
        gold_before = economy_repo.item_count(aid, 4, 0)

        def broken_partial_write(req: Request):
            # 故意在没有内部 UnitOfWork 的情况下直接改 DB，然后抛异常
            economy_repo.add_item(aid, 4, 0, 9999, next_inven_fn=lambda: account_repo.next_inven_index(aid))
            raise RuntimeError("mid-request crash")

        req = self.env.make_request("UnitTxProbeWrite", key, account_id=aid, owner_index=int(slot["owner_index"]))
        with mock.patch.dict(ROUTES, {"UnitTxProbeWrite": broken_partial_write}):
            with context.use_context(req.ctx):
                resp = dispatch.handle("UnitTxProbeWrite", req)

        env = json.loads(resp.body.decode("utf-8"))
        self.assertEqual(env["errorType"], -1)
        self.assertEqual(economy_repo.item_count(aid, 4, 0), gold_before, "单请求异常未回滚半途写入的金币")

    def test_batch_subrequest_exception_rolls_back_partial_writes_in_failing_item(self):
        """Batch 第 1 项成功、第 2 项在内部写入后抛异常：第 1 项保留，第 2 项必须被 SAVEPOINT 回滚！"""
        import context
        from routes import Request, ROUTES
        from routes.batch import batch_request
        from store.repos import account_repo, economy_repo

        slot = self.env.seed_fresh_account("Batch回滚测试")
        aid = int(slot["id"])
        key = str(slot["user_key"])
        gold_before = economy_repo.item_count(aid, 4, 0)

        def item_ok(req: Request):
            economy_repo.add_item(aid, 4, 0, 500, next_inven_fn=lambda: account_repo.next_inven_index(aid))
            from routes._util import reply
            return reply(req, "ServerNowTime", {"ServerTime": 1})

        def item_partial_fail(req: Request):
            # 没有包内层 UoW 的写操作写了一半后崩溃
            account_repo.set_flag(aid, "dirty_partial_flag", "should_not_exist")
            economy_repo.add_item(aid, 4, 0, 88888, next_inven_fn=lambda: account_repo.next_inven_index(aid))
            raise RuntimeError("subrequest mid-write crash")

        items = [
            {"path": "/ProbeOk", "requestData": ""},
            {"path": "/ProbeFail", "requestData": ""},
        ]
        req = Request(
            method="PUT",
            path="/BatchRequest",
            endpoint="BatchRequest",
            headers={},
            body=self._encrypt_batch(key, items),
            user={"AccountId": aid, "OwnerIndex": int(slot["owner_index"]), "UserKey": key},
        )
        with mock.patch.dict(ROUTES, {"ProbeOk": item_ok, "ProbeFail": item_partial_fail}):
            req_ctx = self.env.make_request("BatchRequest", key, account_id=aid, owner_index=int(slot["owner_index"])).ctx
            req.ctx = req_ctx
            with context.use_context(req_ctx):
                resp = batch_request(req)

        arr = json.loads(resp.body.decode("utf-8"))
        self.assertEqual(len(arr), 2)
        self.assertEqual(arr[0]["responseData"]["errorType"], 0)
        self.assertNotEqual(arr[1]["responseData"]["errorType"], 0)
        self.assertIsNone(account_repo.get_flag(aid, "dirty_partial_flag"), "Batch 失败子请求的写入未被 SAVEPOINT 回滚！")
        self.assertEqual(economy_repo.item_count(aid, 4, 0), gold_before + 500)

    def test_batch_subrequest_nonzero_error_type_rolls_back_its_writes(self):
        """Batch 子请求返回非零 errorType（例如部分写后返回 error_type=1），必须在释放 SAVEPOINT 前回滚该子请求。"""
        import context
        from routes import Request, ROUTES
        from routes._util import reply
        from routes.batch import batch_request
        from store.repos import account_repo

        slot = self.env.seed_fresh_account("Batch非零回滚")
        aid = int(slot["id"])
        key = str(slot["user_key"])

        def item_nonzero(req: Request):
            account_repo.set_flag(aid, "nonzero_err_flag", "leaked")
            return reply(req, "ServerNowTime", {"ServerTime": 1}, error_type=1)

        items = [{"path": "/ProbeNonZero", "requestData": ""}]
        req = Request(
            method="PUT",
            path="/BatchRequest",
            endpoint="BatchRequest",
            headers={},
            body=self._encrypt_batch(key, items),
            user={"AccountId": aid, "OwnerIndex": int(slot["owner_index"]), "UserKey": key},
        )
        with mock.patch.dict(ROUTES, {"ProbeNonZero": item_nonzero}):
            req_ctx = self.env.make_request("BatchRequest", key, account_id=aid, owner_index=int(slot["owner_index"])).ctx
            req.ctx = req_ctx
            with context.use_context(req_ctx):
                resp = batch_request(req)

        arr = json.loads(resp.body.decode("utf-8"))
        self.assertEqual(arr[0]["responseData"]["errorType"], 1)
        self.assertIsNone(account_repo.get_flag(aid, "nonzero_err_flag"), "返回 errorType=1 的子请求写入未被回滚！")

    def test_batch_cold_start_mix_does_not_crash_on_lazy_init_writes(self):
        """冷启动 Batch 混合 ColosseumUserInfo / PvpBattleUserInfo / GuildInitInfo / RoomChatReportAndBlockInfo 不崩溃且完整提交。"""
        import context
        from routes import Request
        from routes.batch import batch_request

        slot = self.env.seed_fresh_account("冷启动Batch")
        aid = int(slot["id"])
        key = str(slot["user_key"])

        items = [
            {"path": "/ColosseumUserInfo", "requestData": ""},
            {"path": "/PvpBattleUserInfo", "requestData": ""},
            {"path": "/GuildInitInfo", "requestData": ""},
            {"path": "/RoomChatReportAndBlockInfo", "requestData": ""},
            {"path": "/GuildRaidSeasonReward", "requestData": ""},
        ]
        req_ctx = self.env.make_request("BatchRequest", key, account_id=aid, owner_index=int(slot["owner_index"])).ctx
        req = Request(
            method="PUT",
            path="/BatchRequest",
            endpoint="BatchRequest",
            headers={},
            body=self._encrypt_batch(key, items),
            user={"AccountId": aid, "OwnerIndex": int(slot["owner_index"]), "UserKey": key},
            ctx=req_ctx,
        )
        with context.use_context(req_ctx):
            resp = batch_request(req)

        arr = json.loads(resp.body.decode("utf-8"))
        self.assertEqual(len(arr), 5)
        for it in arr:
            self.assertEqual(it["responseData"]["errorType"], 0, msg=f"Batch item failed: {it}")


if __name__ == "__main__":
    unittest.main()
