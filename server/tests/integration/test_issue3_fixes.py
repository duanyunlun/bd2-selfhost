# -*- coding: utf-8 -*-
"""Issue #3 全部 4 项玩法 Bug 的端到端集成回归测试。

覆盖范围：
1. 图鉴/珍藏集 Buff：BattleEnter / TotalWarBattleStart / GuildRaidBossBattleEnter / Pvp / Colosseum 返回真实珍藏集属性而非硬编码 2% 模板。
2. 商店打包壳 RandomBox（如蓝色史莱姆 400109）：CashShopBuy / grant_rewards 直接拆包发放真实道具（Type=8 Id=8），不再作为 Type=9 塞入背包；
   真实可堆叠宝箱（如 225006）/自选箱仍保留在背包可正常 UseRandomBox / UseResourceItem 开启；旧存档遗留打包壳在 LoginUser 时自动拆包。
3. 卡带难度（困难 QuestLevel=1 / 超困难 QuestLevel=2）与故事重播（IsRetry=True）：
   QuestAccept / PackInGameInfo / QuestUpdate / QuestClear / QuestGiveUp / PackInfo 状态机互不污染、不误判重播、奖励与 QuestLevelInfo/QuestRetryInfo 精确落库回传。
4. 卡带通关顺序解锁：Normal 终章通关不再被旧 ps 覆盖 ClearQuestCount，写入 NextPackId 解锁并经 QuestClearResponse.PackInfo 立即下发，
   且旧档已通关终章时在 LoginUser 自检补齐解锁。
"""
from __future__ import annotations

import base64
import json
from unittest import mock

from tests.fixtures.sandbox import IsolatedTestCase


class TestIssue3Fixes(IsolatedTestCase):
    def setUp(self):
        super().setUp()
        from routes import load_routes
        load_routes()
        self.slot = self.env.seed_fresh_account("Issue3测试")
        self.aid = int(self.slot["id"])
        self.owner_index = int(self.slot["owner_index"])
        self.key = str(self.slot["user_key"])

    def _call(
        self,
        endpoint: str,
        payload: dict | None = None,
        *,
        plain_req: bool = False,
        resp_key: str | None = None,
        allow_error: bool = False,
    ) -> tuple[int, dict]:
        import context
        import dispatch
        import protocol
        from routes import Request

        key = self.key
        use_resp_key = protocol.FIXED_KEY if plain_req else (resp_key or key)
        if payload is None:
            body_bytes = b""
        else:
            raw_pb = protocol.encode(f"{endpoint}Request", payload)
            inner_b64 = base64.b64encode(raw_pb).decode("ascii")
            if plain_req:
                body_bytes = inner_b64.encode("ascii")
            else:
                enc_key = protocol.FIXED_KEY if endpoint in protocol.FIXED_KEY_PACKETS else key
                body_bytes = protocol.aes.encrypt(inner_b64, enc_key).encode("ascii")

        req_tpl = self.env.make_request(endpoint, key, account_id=self.aid, owner_index=self.owner_index)
        req = Request(
            method="PUT",
            path=f"/{endpoint}",
            endpoint=endpoint,
            headers={},
            body=body_bytes,
            user=req_tpl.user,
            ctx=req_tpl.ctx,
        )
        with context.use_context(req.ctx):
            resp = dispatch.handle(endpoint, req)
        env = json.loads(resp.body.decode("utf-8"))
        err = int(env.get("errorType") or 0)
        if not allow_error:
            self.assertEqual(err, 0, f"{endpoint} 返回错误: {env}")
        data_b64 = str(env.get("data") or "")
        if not data_b64:
            return err, {}
        if plain_req or endpoint in protocol.PLAIN_PACKETS:
            raw_resp = base64.b64decode(data_b64)
        else:
            dec_key = protocol.FIXED_KEY if endpoint in protocol.FIXED_KEY_PACKETS else use_resp_key
            inner_resp = protocol.strip_pkcs7(protocol.aes.decrypt(data_b64, dec_key))
            raw_resp = base64.b64decode(inner_resp.strip())
        return err, protocol.decode(f"{endpoint}Response", raw_resp)

    def _assert_buff_maps_close(self, actual_list: list[dict], expected_map: dict[tuple[int, int], float]) -> None:
        actual_map = {
            (int(x.get("BuffCategory") or 0), int(x.get("StatType") or 0)): float(x.get("StatValue") or 0.0)
            for x in (actual_list or [])
        }
        self.assertEqual(set(actual_map.keys()), set(expected_map.keys()))
        for k, ev in expected_map.items():
            self.assertAlmostEqual(actual_map[k], ev, places=4, msg=f"Stat mismatch for {k}")

    def test_1_collection_buff_stats_injected_into_battle_modes(self):
        from domain import progression
        from domain import singleplayer_qol as qol_dom

        # 满收集珍藏集（复现 Issue #3 第 1 项场景）
        progression.apply_progression(self.aid, single_module="pictorial", auto_backup=False)
        expected = qol_dom.pictorial_buff_stats(self.aid)
        expected_map = {
            (int(x.get("BuffCategory") or 0), int(x.get("StatType") or 0)): float(x.get("StatValue") or 0.0)
            for x in expected
        }
        self.assertGreater(expected_map.get((0, 2), 0.0), 1.0, "满收集 HP Buff 应超过 100%（模板 2.5% 是 bug）")
        self.assertGreater(expected_map.get((0, 4), 0.0), 1.0, "满收集 ATK Buff 应超过 100%（模板 2.08% 是 bug）")

        # BattleEnter 必须返回真实 BuffStatInfo 而非模板 0.025 / 0.0208
        _, be = self._call("BattleEnter", {"Seq": 1, "BattleDeck": 1, "BattleMode": 1})
        self._assert_buff_maps_close(be.get("BuffStatInfo") or [], expected_map)

        # TotalWarBattleStart / GuildRaidBossBattleEnter / PvpBattleMatching / ColosseumBattleStart
        _, tw = self._call("TotalWarBattleStart", {"Seq": 2})
        self._assert_buff_maps_close(tw.get("BuffStatInfo") or [], expected_map)

        # 创建工会并进入公会联合战演习
        self._call("GuildCreate", {"Seq": 3, "Name": "BuffGuild", "Icon": 1, "IconColor": "#FFFFFF"})
        _, gr = self._call("GuildRaidBossBattleEnter", {"Seq": 4, "BossLevel": 1})
        self._assert_buff_maps_close(gr.get("BuffStatInfo") or [], expected_map)

        _, pvp = self._call("PvpBattleMatching", {"Seq": 5})
        self._assert_buff_maps_close(pvp.get("UserBuffStatInfo") or [], expected_map)
        self._assert_buff_maps_close(pvp.get("EnemyBuffStatInfo") or [], expected_map)

        _, col_m = self._call("ColosseumBattleMatching", {"Seq": 6, "IsReload": False})
        enemy_idx = int(((col_m.get("EnemyInfo") or [{}])[0]).get("EnemyOwnerIndex") or 0)
        _, col_s = self._call("ColosseumBattleStart", {"Seq": 7, "EnemyOwnerIndex": enemy_idx})
        self._assert_buff_maps_close(col_s.get("UserBuffStatInfo") or [], expected_map)

    def test_2_shop_wrapper_boxes_unpack_directly_and_legacy_backfill(self):
        import gamedata
        from domain import economy as economy_dom
        from store.repos import economy_repo
        from store.uow import UnitOfWork

        # 确认分类逻辑：打包壳 400109/400050/400057 -> False，真实可堆叠宝箱 225006 -> True
        for wid in (400109, 400050, 400057):
            self.assertFalse(gamedata.is_direct_random_box(wid), f"商店打包壳 {wid} 不应直接进背包")
        self.assertTrue(gamedata.is_direct_random_box(225006), "真实宝箱 225006 应直接进背包")

        with UnitOfWork(self.aid):
            # 发放金线/PvP币/恶魔城币用于商店购买
            economy_dom.grant_rewards(
                self.aid,
                [
                    {"Type": 20, "Id": 0, "Count": 1000},   # Golden Thread
                    {"Type": 16, "Id": 0, "Count": 1000},   # PvP Medal
                    {"Type": 18, "Id": 0, "Count": 1000},   # Evil Castle Coin
                ],
                source="issue3_shop_currency",
            )

        slime_before = economy_repo.item_count(self.aid, 8, 8)
        # 金线商店 蓝色史莱姆 (GroupId=600001, ProductId=9 -> RandomboxId=400109, x5 per unit)
        self._call("CashShopBuy", {"Seq": 10, "GroupId": 600001, "BuyInfo": [{"ProductId": 9, "BuyCount": 2}]})
        # PvP商店 蓝色史莱姆 (GroupId=1200001, ProductId=5 -> RandomboxId=400050, x1 per unit)
        self._call("CashShopBuy", {"Seq": 11, "GroupId": 1200001, "BuyInfo": [{"ProductId": 5, "BuyCount": 1}]})
        # 恶魔城商店 蓝色史莱姆 (GroupId=1300001, ProductId=4 -> RandomboxId=400057, x1 per unit)
        self._call("CashShopBuy", {"Seq": 12, "GroupId": 1300001, "BuyInfo": [{"ProductId": 4, "BuyCount": 1}]})

        self.assertEqual(economy_repo.item_count(self.aid, 9, 400109), 0)
        self.assertEqual(economy_repo.item_count(self.aid, 9, 400050), 0)
        self.assertEqual(economy_repo.item_count(self.aid, 9, 400057), 0)
        self.assertEqual(economy_repo.item_count(self.aid, 8, 8), slime_before + 12)

        # 真实可堆叠随机箱 (225006) 与自选箱仍进背包并可 UseRandomBox 开启
        with UnitOfWork(self.aid):
            economy_dom.grant_rewards(self.aid, [{"Type": 9, "Id": 225006, "Count": 1}], source="real_box_test")
        box_row = next(
            it for it in economy_repo.list_items(self.aid)
            if int(it.get("Type") or 0) == 9 and int(it.get("Id") or 0) == 225006
        )
        _, urb = self._call(
            "UseRandomBox",
            {"Seq": 13, "InvenIndex": int(box_row["InvenIndex"]), "UseCount": 1, "SelectRewardIndex": 0},
        )
        self.assertEqual(economy_repo.item_count(self.aid, 9, 225006), 0)
        self.assertTrue(bool((urb.get("RewardInfoBundle") or {}).get("ItemInfo")))

        # 旧存档遗留未拆包的 400109 (x3 = 15 史莱姆) -> LoginUser 自动拆包
        with UnitOfWork(self.aid):
            economy_dom.grant_rewards(
                self.aid, [{"Type": 9, "Id": 400109, "Count": 3}],
                source="legacy_wrapper_seed", auto_open_boxes=False,
            )
        self.assertEqual(economy_repo.item_count(self.aid, 9, 400109), 3)
        self._call("LoginUser", {"Seq": 14})
        self.assertEqual(economy_repo.item_count(self.aid, 9, 400109), 0)
        self.assertEqual(economy_repo.item_count(self.aid, 8, 8), slime_before + 12 + 15)

    def test_3_and_4_pack_unlock_progression_hard_veryhard_and_replay(self):
        import live_ops
        import protocol
        from domain import world_quest as world_dom
        from store.repos import economy_repo, world_repo
        from store.uow import UnitOfWork

        # 关闭 unlock_all 以验证真实渐进通关与卡带解锁链路
        with mock.patch.object(live_ops, "get_overrides", return_value={"unlock_all": False}):
            # 初始仅拥有卡带 1 与 21，尚无卡带 2
            _, pi0 = self._call("PackInfo", {"Seq": 20})
            pids0 = {int(p["Id"]) for p in (pi0.get("PackInfo") or [])}
            self.assertIn(1, pids0)
            self.assertIn(21, pids0)
            self.assertNotIn(2, pids0)

            # 按序推进卡带 1：先清前面并最终通关 Q46
            _, qc45 = self._call("QuestClear", {"Seq": 21, "PackId": 1, "QuestId": 45})
            self.assertEqual(int((qc45.get("QuestInfo") or {}).get("Id") or 0), 46)
            self.assertEqual(qc45.get("PackInfo") or [], [], "非终章不应下发 PackInfo")

            _, qc46 = self._call("QuestClear", {"Seq": 22, "PackId": 1, "QuestId": 46})
            # 验证 Bug #4：PackInfo 非空、ClearQuestCount=46 未被覆盖、IsPackComplete=True、卡带 2 已解锁，且券 12 到账
            p_map = {int(p["Id"]): p for p in (qc46.get("PackInfo") or [])}
            self.assertIn(1, p_map)
            self.assertIn(2, p_map)
            self.assertEqual(int(p_map[1].get("ClearQuestCount") or 0), 46)
            self.assertTrue(bool(p_map[1].get("IsPackComplete")))
            self.assertTrue(bool(p_map[2].get("IsBuy")))
            self.assertGreaterEqual(economy_repo.item_count(self.aid, 19, 12), 1, "应发放卡带2解锁券(19, 12)")

            _, pi1 = self._call("PackInfo", {"Seq": 23})
            pi1_map = {int(p["Id"]): p for p in (pi1.get("PackInfo") or [])}
            self.assertIn(2, pi1_map)
            self.assertEqual(int(pi1_map[1].get("ClearQuestCount") or 0), 46)
            self.assertTrue(bool(pi1_map[1].get("IsPackComplete")))

            _, qmc = self._call("QuestMaxClearInfo", {"Seq": 24})
            qmc_map = {int(x["PackId"]): int(x["MaxClearId"]) for x in (qmc.get("MaxClearInfo") or [])}
            self.assertEqual(qmc_map.get(1), 46)

            # 清卡带 2 终章 Q43 -> 解锁卡带 3 及券 13
            _, p2_end = self._call("QuestClear", {"Seq": 25, "PackId": 2, "QuestId": 43})
            p2_map = {int(p["Id"]): p for p in (p2_end.get("PackInfo") or [])}
            self.assertIn(3, p2_map)
            self.assertGreaterEqual(economy_repo.item_count(self.aid, 19, 13), 1, "应发放卡带3解锁券(19, 13)")

            # 验证 Bug #3a：接取卡带 1 困难模式 (QuestLevel=1, IsRetry=False)
            _, qa_hard = self._call(
                "QuestAccept",
                {"Seq": 26, "PackId": 1, "QuestId": 1, "QuestLevel": 1, "QuestOpt": 0, "IsRetry": False},
            )
            self.assertNotIn("QuestRetryInfo", qa_hard, "困难模式绝对不能返回 QuestRetryInfo（否则客户端误判重播）")
            self.assertEqual(int((qa_hard.get("QuestInfo") or {}).get("Id") or 0), 1)
            self.assertEqual(int((qa_hard.get("QuestInfo") or {}).get("QuestLevel") or 0), 1)

            # 重进卡带仍应保持困难 Q1 且保留 Normal ClearQuestIds
            _, pig_hard = self._call("PackInGameInfo", {"Seq": 27, "PackId": 1})
            self.assertIn(46, pig_hard.get("ClearQuestIds") or [])
            self.assertTrue(
                any(int(q.get("Id") or 0) == 1 and int(q.get("QuestLevel") or 0) == 1
                    for q in (pig_hard.get("QuestInfo") or []))
            )

            # 推进并完成困难 Q1 -> 应进入困难 Q2、返回 QuestLevelInfo、发放困难 RewardCount1 (580金)，且不返回 QuestRetryInfo
            gold_before = economy_repo.item_count(self.aid, 4, 0)
            self._call("QuestUpdate", {"Seq": 28, "PackId": 1, "QuestId": 1, "QuestValue": [1]})
            _, qc_h1 = self._call("QuestClear", {"Seq": 29, "PackId": 1, "QuestId": 1})
            self.assertNotIn("QuestRetryInfo", qc_h1)
            self.assertEqual(int((qc_h1.get("QuestInfo") or {}).get("Id") or 0), 2)
            self.assertEqual(int((qc_h1.get("QuestInfo") or {}).get("QuestLevel") or 0), 1)
            ql_h1 = qc_h1.get("QuestLevelInfo") or {}
            self.assertEqual((int(ql_h1.get("PackId") or 0), int(ql_h1.get("QuestLevel") or 0), int(ql_h1.get("ClearQuest") or 0)), (1, 1, 1))
            self.assertFalse(bool(ql_h1.get("IsLevelComplete")))
            self.assertEqual(economy_repo.item_count(self.aid, 4, 0), gold_before + 580)

            # 放弃困难 Q2 应回退 pack.QuestLevel，再重新接取困难 Q2 -> Q46 通关
            _, qg_h2 = self._call("QuestGiveUp", {"Seq": 30, "PackId": 1, "QuestId": 2})
            self.assertNotIn("QuestRetryInfo", qg_h2)
            _, pi_after_giveup = self._call("PackInfo", {"Seq": 31})
            p1_ag = next(p for p in pi_after_giveup["PackInfo"] if int(p["Id"]) == 1)
            self.assertEqual(int(p1_ag.get("QuestLevel") or 0), 0)

            self._call("QuestAccept", {"Seq": 32, "PackId": 1, "QuestId": 2, "QuestLevel": 1, "IsRetry": False})
            dia_before = economy_repo.item_count(self.aid, 3, 0)
            _, qc_h46 = self._call("QuestClear", {"Seq": 33, "PackId": 1, "QuestId": 46})
            ql_h46 = qc_h46.get("QuestLevelInfo") or {}
            self.assertTrue(bool(ql_h46.get("IsLevelComplete")), "困难终章完成后 IsLevelComplete 必须为 True")
            self.assertEqual(economy_repo.item_count(self.aid, 3, 0), dia_before + 150, "困难终章应发放 MainQuestRewardCount1=150 钻")

            # 超困难 (QuestLevel=2) 通关 -> 发放 RewardCount2 (650金) 与终章 200 钻
            self._call("QuestAccept", {"Seq": 34, "PackId": 1, "QuestId": 1, "QuestLevel": 2, "IsRetry": False})
            gold_vh0 = economy_repo.item_count(self.aid, 4, 0)
            _, qc_vh1 = self._call("QuestClear", {"Seq": 35, "PackId": 1, "QuestId": 1})
            self.assertEqual(economy_repo.item_count(self.aid, 4, 0), gold_vh0 + 650)
            self.assertEqual(int((qc_vh1.get("QuestLevelInfo") or {}).get("QuestLevel") or 0), 2)
            dia_vh0 = economy_repo.item_count(self.aid, 3, 0)
            _, qc_vh46 = self._call("QuestClear", {"Seq": 36, "PackId": 1, "QuestId": 46})
            self.assertTrue(bool((qc_vh46.get("QuestLevelInfo") or {}).get("IsLevelComplete")))
            self.assertEqual(economy_repo.item_count(self.aid, 3, 0), dia_vh0 + 200)

            # PackInfoResponse 必须携带 Hard/VeryHard 两档 QuestLevelInfo
            _, pi_lv = self._call("PackInfo", {"Seq": 37})
            lv_map = {(int(x["PackId"]), int(x["QuestLevel"])): x for x in (pi_lv.get("QuestLevelInfo") or [])}
            self.assertTrue(bool(lv_map[(1, 1)]["IsLevelComplete"]))
            self.assertTrue(bool(lv_map[(1, 2)]["IsLevelComplete"]))

            # 验证 Bug #3b：真正的故事重播 (IsRetry=True)
            _, pig_before_r = self._call("PackInGameInfo", {"Seq": 371, "PackId": 1})
            normal_clears_before_r = list(pig_before_r.get("ClearQuestIds") or [])
            _, qa_retry = self._call(
                "QuestAccept",
                {"Seq": 38, "PackId": 1, "QuestId": 1, "QuestLevel": 0, "IsRetry": True, "IsBattleSkip": True},
            )
            self.assertIn("QuestRetryInfo", qa_retry)
            self.assertEqual(int((qa_retry["QuestRetryInfo"]).get("QuestId") or 0), 1)
            self.assertTrue(bool(qa_retry["QuestRetryInfo"].get("IsBattleSkip")))

            _, pi_retry = self._call("PackInfo", {"Seq": 39})
            p1_r = next(p for p in pi_retry["PackInfo"] if int(p["Id"]) == 1)
            self.assertTrue(bool(p1_r.get("IsRetry")))
            self.assertEqual(len(pi_retry.get("QuestRetryInfo") or []), 1)

            gold_r0 = economy_repo.item_count(self.aid, 4, 0)
            _, qc_r1 = self._call("QuestClear", {"Seq": 40, "PackId": 1, "QuestId": 1})
            self.assertEqual(economy_repo.item_count(self.aid, 4, 0), gold_r0, "重播不重复发放首通奖励")
            self.assertEqual(int((qc_r1.get("QuestRetryInfo") or {}).get("QuestId") or 0), 2)

            # 重复重发已推进过的重播 QuestClear(Q1) 不得破坏普通主线 ClearQuestIds（P1 防回归）
            _, qc_r1_dup = self._call("QuestClear", {"Seq": 401, "PackId": 1, "QuestId": 1})
            self.assertEqual(int((qc_r1_dup.get("QuestRetryInfo") or {}).get("QuestId") or 0), 2)

            _, qg_r2 = self._call("QuestGiveUp", {"Seq": 41, "PackId": 1, "QuestId": 2})
            self.assertIn("QuestRetryInfo", qg_r2)
            self.assertEqual(int((qg_r2["QuestRetryInfo"]).get("QuestId") or 0), 0)

            _, pig_after_r = self._call("PackInGameInfo", {"Seq": 411, "PackId": 1})
            self.assertEqual(pig_after_r.get("ClearQuestIds") or [], normal_clears_before_r, "重播重发+放弃后普通 ClearQuestIds 必须完好无损")
            self.assertEqual(pig_after_r.get("QuestInfo") or [], [], "放弃重播后普通任务不应被错误激活")

            _, pi_after_r = self._call("PackInfo", {"Seq": 42})
            p1_ar = next(p for p in pi_after_r["PackInfo"] if int(p["Id"]) == 1)
            self.assertFalse(bool(p1_ar.get("IsRetry")))
            self.assertEqual(pi_after_r.get("QuestRetryInfo") or [], [])

        # 验证旧档损坏状态（已清 Q46 但 clear_quest_count=45、is_complete=0、无卡带 2/券12）
        # 以及旧档已接取困难 Q1（quest_level=1 且 quest 表 Q1 为 active）在 LoginUser 自动迁移修复
        slot2 = self.env.seed_fresh_account("Issue3旧档修复")
        aid2 = int(slot2["id"])
        orig_slot = self.slot
        try:
            self.slot = slot2
            self.aid = aid2
            self.owner_index = int(slot2["owner_index"])
            self.key = str(slot2["user_key"])
            with UnitOfWork(aid2):
                for q in range(2, 47):
                    world_repo.mark_quest_cleared_and_advance(aid2, 1, q, None, clear_other_active=False)
                world_repo.upsert_active_quest(aid2, 1, 1, value=0)
                world_repo.upsert_pack(aid2, 1, {"is_buy": True, "clear_quest_count": 45, "is_complete": False, "quest_level": 1})
                # 确认初始没有 pack 2 与券 12
                self.assertIsNone(world_repo.get_pack(aid2, 2))
                self.assertEqual(economy_repo.item_count(aid2, 19, 12), 0)
            self._call("LoginUser", {"Seq": 1})
            p1_repaired = world_repo.get_pack(aid2, 1)
            p2_repaired = world_repo.get_pack(aid2, 2)
            self.assertTrue(bool(p1_repaired and p1_repaired.get("is_complete")))
            self.assertEqual(int((p1_repaired or {}).get("clear_quest_count") or 0), 46)
            self.assertTrue(bool(p2_repaired and p2_repaired.get("is_buy")))
            self.assertGreaterEqual(economy_repo.item_count(aid2, 19, 12), 1)

            # 迁移后困难 Q1 必须按困难模式结算（580 金 + QuestLevelInfo，且普通 46 条通关记录完整保留）
            g2_before = economy_repo.item_count(aid2, 4, 0)
            _, qc_migrated = self._call("QuestClear", {"Seq": 2, "PackId": 1, "QuestId": 1})
            self.assertEqual(economy_repo.item_count(aid2, 4, 0), g2_before + 580)
            self.assertEqual(int((qc_migrated.get("QuestLevelInfo") or {}).get("QuestLevel") or 0), 1)
            _, pig_migrated = self._call("PackInGameInfo", {"Seq": 3, "PackId": 1})
            self.assertEqual(len(pig_migrated.get("ClearQuestIds") or []), 46)
        finally:
            self.slot = orig_slot
            self.aid = int(orig_slot["id"])
            self.owner_index = int(orig_slot["owner_index"])
            self.key = str(orig_slot["user_key"])
