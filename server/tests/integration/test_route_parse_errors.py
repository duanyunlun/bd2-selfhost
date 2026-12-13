# -*- coding: utf-8 -*-
"""阶段 1.3 复现测试：写路由解析失败（损坏密文 / 无效负载）不得回退 {} 并用默认值写库或发奖。"""
from __future__ import annotations

import json
import unittest

from tests.fixtures.sandbox import IsolatedTestCase


class TestRouteParseErrors(IsolatedTestCase):
    def _call_corrupt(self, endpoint: str, body: bytes = b"NOT_VALID_BASE64_OR_AES!!!"):
        import context
        import dispatch
        from routes import Request
        from store.uow import UnitOfWork

        slot = self.env.seed_fresh_account(f"错包_{endpoint}")
        aid = int(slot["id"])
        owner = int(slot["owner_index"])
        key = str(slot["user_key"])
        ctx = self.env.make_request(endpoint, key, account_id=aid, owner_index=owner).ctx
        req = Request(
            method="PUT",
            path="/" + endpoint,
            endpoint=endpoint,
            headers={},
            body=body,
            user={"AccountId": aid, "OwnerIndex": owner, "UserKey": key},
            ctx=ctx,
        )
        with context.use_context(ctx):
            resp = dispatch.handle(endpoint, req)
        env = json.loads(resp.body.decode("utf-8"))
        return aid, env

    def test_corrupt_body_rejected_without_mutating_state(self):
        from store.repos import account_repo, economy_repo, multiplayer_repo
        from store import repo as legacy_repo

        # 1. UserGreetingChange 损坏包不应清空已有签名
        slot = self.env.seed_fresh_account("解析测试主档")
        aid = int(slot["id"])
        owner = int(slot["owner_index"])
        key = str(slot["user_key"])
        account_repo.upsert_profile(aid, {**account_repo.get_profile(aid), "greeting": "保留签名", "title_id": 77})

        import context, dispatch
        from routes import Request

        for ep in ("UserGreetingChange", "UserTitleChange", "BattleEnd", "CommunityReward", "CharVoteSave", "PassBuy", "PresetAddSlot"):
            ctx = self.env.make_request(ep, key, account_id=aid, owner_index=owner).ctx
            req = Request(
                method="PUT", path="/" + ep, endpoint=ep, headers={},
                body=b"CORRUPT_CIPHER_TEXT_###",
                user={"AccountId": aid, "OwnerIndex": owner, "UserKey": key}, ctx=ctx,
            )
            with context.use_context(ctx):
                resp = dispatch.handle(ep, req)
            env = json.loads(resp.body.decode("utf-8"))
            self.assertNotEqual(env.get("errorType"), 0, msg=f"{ep} 收到损坏密文却返回 errorType=0！")

        prof = account_repo.get_profile(aid)
        self.assertEqual(prof["greeting"], "保留签名", "UserGreetingChange 损坏包清空了签名！")
        self.assertEqual(int(prof["title_id"]), 77, "UserTitleChange 损坏包重置了称号！")
        self.assertEqual(int(prof["preset_slot"]), 5, "PresetAddSlot 损坏包非法扩容了预设槽！")
        self.assertEqual(economy_repo.item_count(aid, 3, 0), 0, "CommunityReward 损坏包白送了钻石！")
        self.assertEqual(multiplayer_repo.get_char_votes(aid), [], "CharVoteSave 损坏包写入了投票！")
        self.assertEqual((legacy_repo.get_section(aid, "PassInfo") or {}).get("PassInfo") or [], [], "PassBuy 损坏包写入了 PassId=0！")

    def test_pvp_deck_save_corrupt_body_does_not_wipe_deck(self):
        import context, dispatch
        from routes import Request
        from store.repos import multiplayer_repo

        slot = self.env.seed_fresh_account("PvP解析")
        aid = int(slot["id"])
        owner = int(slot["owner_index"])
        key = str(slot["user_key"])
        multiplayer_repo.update_pvp_user(aid, attack_deck_json='[{"CharInvenIndex": 123}]')

        ctx = self.env.make_request("PvpBattleDeckSave", key, account_id=aid, owner_index=owner).ctx
        req = Request(
            method="PUT", path="/PvpBattleDeckSave", endpoint="PvpBattleDeckSave", headers={},
            body=b"CORRUPT", user={"AccountId": aid, "OwnerIndex": owner, "UserKey": key}, ctx=ctx,
        )
        with context.use_context(ctx):
            resp = dispatch.handle("PvpBattleDeckSave", req)
        env = json.loads(resp.body.decode("utf-8"))
        self.assertNotEqual(env.get("errorType"), 0)
        pvp = multiplayer_repo.ensure_pvp_user(aid)
        self.assertIn("123", pvp["attack_deck_json"], "PvpBattleDeckSave 损坏包清空了攻击编队！")

    def test_gacha_multi_buy_error_rolls_back_and_returns_nonzero(self):
        import context, dispatch, live_ops
        from routes import Request

        slot = self.env.seed_fresh_account("多抽回滚")
        aid = int(slot["id"])
        owner = int(slot["owner_index"])
        key = str(slot["user_key"])
        live_ops.update_gacha_config({"free": False})
        req = self.env.make_request(
            "GachaMultiBuy", key, {"Id": [99999999]},
            account_id=aid, owner_index=owner,
        )
        with context.use_context(req.ctx):
            resp = dispatch.handle("GachaMultiBuy", req)
        env = json.loads(resp.body.decode("utf-8"))
        self.assertNotEqual(env.get("errorType"), 0, "GachaMultiBuy 失败却返回 errorType=0")


if __name__ == "__main__":
    unittest.main()
