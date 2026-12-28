# -*- coding: utf-8 -*-
"""Issue #25 (v1.3.20) 回归测试。

覆盖范围：
1. 主线 Pack 22 塔纳二阶段第 3 轮起无法扣血：
   - BattleEnter 强制返回 EngineType=0 (BattleEngineV1 单轨)，包括普通关卡与 Pack 22 普通/困难阶段战；
   - Pack 22 BattleEnter -> BattleStart -> BattlePhaseChange -> BattleRetry 链路完整（8->9 / 100008->100009）。
2. 钓鱼卡带 Pack 3010 89%/90% 崩溃与死循环：
   - 新鲜账号无 Type==57 物品时，FishingInfo.UseRodInvenIndex 必在 FishingItemInfo.RodInfo 内（非硬编码 2514379），
     ItemInfo 为空（零模板饵料混入），FishingUserInfo.RodId == 1；
   - 模拟 v1.3.19 卡死老存档（rod_inven=2514379/0、last_play_pack=3010、已解锁 3010），
     sanitize_fishing_state 自动修复，FishingInfo/FishingItemInfo/AvatarInfo 均可安全加载；
   - 商店/发奖获得真实 Type==57 鱼竿后，UseRodInvenIndex 自动对齐真实库存 InvenIndex。
"""
from __future__ import annotations

import base64
import json

from tests.fixtures.sandbox import IsolatedTestCase


class TestIssue25Fixes(IsolatedTestCase):
    def setUp(self):
        super().setUp()
        from routes import load_routes
        load_routes()
        self.slot = self.env.seed_fresh_account("Issue25Tester")
        self.aid = int(self.slot["id"])
        self.owner_index = int(self.slot["owner_index"])
        self.key = str(self.slot["user_key"])

    def _call(self, endpoint: str, payload: dict | None = None) -> tuple[int, dict]:
        import context
        import dispatch
        import protocol

        req = self.env.make_request(
            endpoint,
            self.key,
            payload=payload,
            account_id=self.aid,
            owner_index=self.owner_index,
        )
        with context.use_context(req.ctx):
            resp = dispatch.handle(endpoint, req)
        env = json.loads(resp.body.decode("utf-8"))
        err = int(env.get("errorType") or 0)
        data_b64 = str(env.get("data") or "")
        if not data_b64:
            return err, {}
        inner_resp = protocol.strip_pkcs7(protocol.aes.decrypt(data_b64, self.key))
        raw_resp = base64.b64decode(inner_resp.strip())
        obj = protocol.decode(f"{endpoint}Response", raw_resp)
        return err, obj

    def test_battle_enter_uses_engine_v1_and_phase2_pack22(self):
        from store.repos import account_repo

        # 普通关卡 BattleEnter 也返回 EngineType=0
        account_repo.set_last_play_pack(self.aid, 1)
        err, be_norm = self._call("BattleEnter", {"Seq": 1, "MonsterId": 1, "BattleDeck": 1, "BattleMode": 0})
        self.assertEqual(err, 0)
        self.assertEqual(int(be_norm.get("EngineType") or 0), 0)

        # Pack 22 普通难度阶段战 (8 -> 9 -> Retry 8)
        account_repo.set_last_play_pack(self.aid, 22)
        err, be0 = self._call("BattleEnter", {"Seq": 2, "BattleDeck": 8, "BattleMode": 0})
        self.assertEqual(err, 0)
        self.assertEqual(int(be0.get("EngineType") or 0), 0)
        self.assertEqual(int(be0.get("BattleDeck") or 0), 8)

        err, _ = self._call("BattleStart", {"Seq": 3, "BattleIndex": 8})
        self.assertEqual(err, 0)

        err, pc0 = self._call("BattlePhaseChange", {"Seq": 4})
        self.assertEqual(err, 0)
        self.assertGreater(int(pc0.get("CurrentPhaseGroupId") or 0), 0)
        self.assertEqual(int(pc0.get("CurrentPhaseId") or 0), 2)
        self.assertEqual(int(pc0.get("BattleIndex") or 0), 9)
        self.assertFalse(bool(pc0.get("IsBattleVerifyOn", False)))

        err, rt0 = self._call("BattleRetry", {"Seq": 5, "BattleIndex": 9})
        self.assertEqual(err, 0)
        self.assertEqual(int(rt0.get("BattleIndex") or 0), 8)

        # Pack 22 困难难度阶段战 (100008 -> 100009 -> Retry 100008)
        err, _ = self._call("QuestAccept", {"Seq": 6, "PackId": 22, "QuestId": 1, "QuestLevel": 1, "IsRetry": False})
        self.assertEqual(err, 0)
        err, be1 = self._call("BattleEnter", {"Seq": 7, "BattleDeck": 8, "BattleMode": 1})
        self.assertEqual(err, 0)
        self.assertEqual(int(be1.get("EngineType") or 0), 0)
        self.assertEqual(int(be1.get("BattleDeck") or 0), 100008)

        err, _ = self._call("BattleStart", {"Seq": 8, "BattleIndex": 100008})
        self.assertEqual(err, 0)

        err, pc1 = self._call("BattlePhaseChange", {"Seq": 9})
        self.assertEqual(err, 0)
        self.assertGreater(int(pc1.get("CurrentPhaseGroupId") or 0), 0)
        self.assertEqual(int(pc1.get("CurrentPhaseId") or 0), 2)
        self.assertEqual(int(pc1.get("BattleIndex") or 0), 100009)
        self.assertFalse(bool(pc1.get("IsBattleVerifyOn", False)))

        err, rt1 = self._call("BattleRetry", {"Seq": 10, "BattleIndex": 8})
        self.assertEqual(err, 0)
        self.assertEqual(int(rt1.get("BattleIndex") or 0), 100008)

    def test_fishing_rod_ssot_fresh_shop_buy_and_stuck_save_recovery(self):
        from domain import economy, side_fishing_ib, world_quest
        from store import repo
        from store.repos import account_repo, economy_repo
        from store.uow import UnitOfWork

        # (a) 新鲜账号：无 Type==57 / Type==58 物品
        for it in economy_repo.list_items(self.aid):
            if int(it.get("Type") or 0) in (57, 58):
                economy_repo.consume_item_by_inven(self.aid, int(it["InvenIndex"]), int(it.get("Count") or 1))

        err, fi0 = self._call("FishingInfo", {"Seq": 1})
        self.assertEqual(err, 0)
        err, fii0 = self._call("FishingItemInfo", {"Seq": 2})
        self.assertEqual(err, 0)
        err, fui0 = self._call("FishingUserInfo", {"Seq": 3, "TargetOwnerIndex": self.owner_index})
        self.assertEqual(err, 0)

        rods0 = fii0.get("RodInfo") or []
        rod_invens0 = {int(r["InvenIndex"]) for r in rods0}
        use_rod0 = int((fi0.get("FishInfo") or {}).get("UseRodInvenIndex") or 0)
        self.assertTrue(rod_invens0)
        self.assertIn(use_rod0, rod_invens0)
        self.assertNotEqual(use_rod0, 2514379)
        self.assertEqual(fii0.get("ItemInfo") or [], [])
        self.assertEqual(int(fui0.get("RodId") or 0), 1)

        # (b) 模拟 v1.3.19 卡死在 Pack 3010 90% 的老存档 (rod_inven=2514379 / 0)
        with UnitOfWork(self.aid):
            world_quest.unlock_packs_for_tickets(self.aid, (3010,))
            account_repo.set_last_play_pack(self.aid, 3010)
            repo.save_section(self.aid, side_fishing_ib.SEC_FISHING, {
                "exp": 0,
                "level": 1,
                "boat_level": 1,
                "boat_skin_id": 1,
                "rod_inven": 2514379,
                "maps": [1],
                "skins": [1],
                "collections": {},
                "locks": {},
                "trap_time": 1,
                "shop_buys": {},
                "active_bite": None,
                "voyage_map": 1,
            })

        repaired = side_fishing_ib.sanitize_fishing_state(self.aid)
        self.assertTrue(repaired)
        saved_st = repo.get_section(self.aid, side_fishing_ib.SEC_FISHING)
        self.assertIn(int(saved_st.get("rod_inven") or 0), rod_invens0)

        # 再测 rod_inven=0 的极端破损存档
        with UnitOfWork(self.aid):
            bad_st = dict(saved_st)
            bad_st["rod_inven"] = 0
            repo.save_section(self.aid, side_fishing_ib.SEC_FISHING, bad_st)
        self.assertTrue(side_fishing_ib.sanitize_fishing_state(self.aid))

        err, fi1 = self._call("FishingInfo", {"Seq": 4})
        self.assertEqual(err, 0)
        err, fii1 = self._call("FishingItemInfo", {"Seq": 5})
        self.assertEqual(err, 0)
        err, av = self._call("AvatarInfo", {"Seq": 6})
        self.assertEqual(err, 0)
        rod_invens1 = {int(r["InvenIndex"]) for r in (fii1.get("RodInfo") or [])}
        self.assertIn(int((fi1.get("FishInfo") or {}).get("UseRodInvenIndex") or 0), rod_invens1)
        self.assertGreater(int((av.get("AvatarUseInfo") or {}).get("UseCharId") or 0), 0)

        # (c) 玩家获得真实 Type==57 鱼竿 (Id=2) 后，UseRodInvenIndex 自动对齐真实库存 InvenIndex
        with UnitOfWork(self.aid):
            economy.grant_rewards(self.aid, [{"Type": 57, "Id": 2, "Count": 1}], source="test_issue25_rod")

        err, fi2 = self._call("FishingInfo", {"Seq": 7})
        self.assertEqual(err, 0)
        err, fii2 = self._call("FishingItemInfo", {"Seq": 8})
        self.assertEqual(err, 0)
        err, fui2 = self._call("FishingUserInfo", {"Seq": 9, "TargetOwnerIndex": self.owner_index})
        self.assertEqual(err, 0)

        rods2 = fii2.get("RodInfo") or []
        rod_invens2 = {int(r["InvenIndex"]) for r in rods2}
        use_rod2 = int((fi2.get("FishInfo") or {}).get("UseRodInvenIndex") or 0)
        self.assertIn(use_rod2, rod_invens2)
        self.assertNotEqual(use_rod2, 2496008)
        self.assertEqual(int(fui2.get("RodId") or 0), 2)
