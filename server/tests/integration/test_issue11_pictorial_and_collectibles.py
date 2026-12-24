# -*- coding: utf-8 -*-
"""Issue #11 端到端集成回归测试：珍藏册食谱增益、剧情/探索收集品与任务道具图鉴。

覆盖范围：
1. CookingPictorialBookTable (Id=4)：Type=5 成品料理不得误激活，Type=7 食谱（单独发放 / 料理研发 / 满练度工坊）正确解锁 50/50 并激活增益。
2. QuestClear（如 Pack 1 Quest 6, CollectionId=[101] + RewardType=[4,7]）：发放 Type=17 并附带 PictorialbookInfo={"Id":5,"GroupId":1}，同步生效增益；困难难度不重复发放 CollectionId。
3. FieldObjectResearch（如 Pack 1 Obj 401, RewardType=4 + CollectionId=103）：同时返回金币与 Type=17 收藏品并解锁图鉴。
4. 任务道具 Type=13（如 Pack 1 Quest 1 GiveQuestItemId=[2]）：进包 / QuestAccept / QuestClear 正确发放并解锁 Item Category=1 (Id=5, GroupId=101)；Type=8 材料不再误匹配 Item Category=1（仍匹配 Alchemy Id=6）。
5. 旧档回填：仅写入 quest(is_cleared=1) 与 pack_field_object(object_kind='research') 而 player_item 无对应 Type=17/13 时，只读事务下调用 pictorial_book_info / pictorial_buff_stats 仍自动解锁对应收集品与增益。
"""
from __future__ import annotations

import base64
import json

from tests.fixtures.sandbox import IsolatedTestCase


class TestIssue11PictorialAndCollectibles(IsolatedTestCase):
    def setUp(self):
        super().setUp()
        from routes import load_routes
        load_routes()
        self.slot = self.env.seed_fresh_account("Issue11测试")
        self.aid = int(self.slot["id"])
        self.owner_index = int(self.slot["owner_index"])
        self.key = str(self.slot["user_key"])

    def _call(self, endpoint: str, payload: dict | None = None) -> tuple[int, dict]:
        import context
        import dispatch
        import protocol
        from routes import Request

        key = self.key
        if payload is None:
            body_bytes = b""
        else:
            raw_pb = protocol.encode(f"{endpoint}Request", payload)
            inner_b64 = base64.b64encode(raw_pb).decode("ascii")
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
        self.assertEqual(err, 0, f"{endpoint} 返回错误: {env}")
        data_b64 = str(env.get("data") or "")
        if not data_b64:
            return err, {}
        dec_key = protocol.FIXED_KEY if endpoint in protocol.FIXED_KEY_PACKETS else key
        inner_resp = protocol.strip_pkcs7(protocol.aes.decrypt(data_b64, dec_key))
        raw_resp = base64.b64decode(inner_resp.strip())
        return err, protocol.decode(f"{endpoint}Response", raw_resp)

    def _pictorial_pairs(self, req_id: int = 0) -> set[tuple[int, int]]:
        _, pb = self._call("PictorialBookInfo", {"Seq": 1, "Id": req_id})
        return {
            (int(e.get("Id") or 0), int(e.get("GroupId") or 0))
            for e in (pb.get("PictorialbookInfo") or [])
        }

    def test_cooking_recipe_type7_activates_pictorial_and_buffs(self):
        import gamedata
        from domain import economy, progression, singleplayer_qol as qol
        from store.repos import economy_repo
        from store.uow import UnitOfWork

        # 回归：初始 STARTER_ITEMS 中的食谱 (Type=7, Id=101) 无 InvenIndex，重复发放不得抛 KeyError 且数量保持 1
        dup_starter = economy.grant_rewards(self.aid, [{"Type": 7, "Id": 101, "Count": 1}], source="test_starter_recipe_dup")
        self.assertEqual(economy_repo.item_count(self.aid, 7, 101), 1)
        self.assertEqual(dup_starter["ItemInfo"][0].get("PictorialbookInfo"), {"Id": 4, "GroupId": 1})

        # 初始仅清空食谱（含持久化图鉴解锁记录）并给一份 Type=5 同 ID/普通料理，不应误激活 Id=4
        from store import repo as legacy_repo
        with UnitOfWork(self.aid):
            for r in economy_repo.list_items(self.aid):
                if int(r.get("Type") or 0) == 7:
                    economy_repo.delete_item(self.aid, 7, int(r.get("Id") or 0))
            unlocked = dict(legacy_repo.get_section(self.aid, qol.SEC_PICTORIAL_UNLOCKED) or {})
            if "cooking" in unlocked:
                unlocked.pop("cooking", None)
                legacy_repo.save_section(self.aid, qol.SEC_PICTORIAL_UNLOCKED, unlocked)
            economy_repo.add_item(self.aid, 5, 101, 1, next_inven_fn=lambda: 990001)

        self.assertEqual({g for i, g in self._pictorial_pairs(4) if i == 4}, set())
        base_stats = {
            (int(s.get("BuffCategory") or 0), int(s.get("StatType") or 0)): float(s.get("StatValue") or 0.0)
            for s in qol.pictorial_buff_stats(self.aid)
        }

        # 发放食谱 Type=7 Id=101：应幂等上限 1，并即时附带 PictorialbookInfo={Id:4, GroupId:1}
        b1 = economy.grant_rewards(self.aid, [{"Type": 7, "Id": 101, "Count": 2}], source="test_recipe")
        self.assertEqual(economy_repo.item_count(self.aid, 7, 101), 1)
        it1 = b1["ItemInfo"][0]
        self.assertEqual(it1.get("PictorialbookInfo"), {"Id": 4, "GroupId": 1})
        # 重复发放不应叠加数量
        economy.grant_rewards(self.aid, [{"Type": 7, "Id": 101, "Count": 1}], source="test_recipe_dup")
        self.assertEqual(economy_repo.item_count(self.aid, 7, 101), 1)

        self.assertIn((4, 1), self._pictorial_pairs(4))
        after_one = {
            (int(s.get("BuffCategory") or 0), int(s.get("StatType") or 0)): float(s.get("StatValue") or 0.0)
            for s in qol.pictorial_buff_stats(self.aid)
        }
        self.assertNotEqual(after_one, base_stats)

        # 料理研发（Type=7 Id=102）：若研发新食谱，返回的 ItemInfo 应附带 PictorialbookInfo
        r102 = gamedata.cooking_row(102)
        self.assertIsNotNone(r102)
        with UnitOfWork(self.aid):
            from store.repos import account_repo
            prof = account_repo.get_profile(self.aid)
            prof["catalyst"] = 999
            account_repo.upsert_profile(self.aid, prof)
            for mid, mcnt in zip(r102.get("MaterialItemId") or [], r102.get("MaterialItemCount") or []):
                if int(mid or 0) > 0 and int(mcnt or 0) > 0:
                    economy_repo.add_item(self.aid, 5, int(mid), int(mcnt), next_inven_fn=lambda: account_repo.next_inven_index(self.aid))
        res_item = economy.cooking_research(self.aid, 0, 102)
        self.assertIsNotNone(res_item)
        self.assertEqual(res_item.get("PictorialbookInfo"), {"Id": 4, "GroupId": 2})
        self.assertIn((4, 2), self._pictorial_pairs(4))

        # 控制台满练度工坊全解锁料理和食谱 -> 50/50 全部激活
        progression.max_items(self.aid, {"core_materials": False, "food_and_recipes": True, "costume_patterns": False})
        cooking_pairs = {g for i, g in self._pictorial_pairs(4) if i == 4}
        self.assertEqual(len(cooking_pairs), len(gamedata.pictorial_book_entries()["cooking"]))

    def test_quest_clear_and_field_research_grant_collectibles(self):
        import starter
        from domain import singleplayer_qol as qol
        from store.repos import economy_repo

        # 确认 Pack 1 Quest 6 有 CollectionId=[101] 且普通难度奖励含 Type=17, 困难不含
        self.assertEqual(starter.quest_collection_ids(1, 6), [101])
        self.assertTrue(any(e["Type"] == 17 and e["Id"] == 101 for e in starter.quest_rewards(1, 6, quest_level=0)))
        self.assertFalse(any(e["Type"] == 17 for e in starter.quest_rewards(1, 6, quest_level=1)))

        _, qc = self._call("QuestClear", {"Seq": 10, "PackId": 1, "QuestId": 6})
        items = (qc.get("RewardInfoBundle") or {}).get("ItemInfo") or []
        coll = next((it for it in items if int(it.get("Type") or 0) == 17 and int(it.get("Id") or 0) == 101), None)
        self.assertIsNotNone(coll, f"QuestClear 应发放 CollectionId=101: {items}")
        self.assertEqual(coll.get("PictorialbookInfo"), {"Id": 5, "GroupId": 1})
        self.assertEqual(economy_repo.item_count(self.aid, 17, 101), 1)
        self.assertIn((5, 1), self._pictorial_pairs(5))
        self.assertTrue(qol.pictorial_buff_stats(self.aid))

        # Pack 1 FieldResearchObject 401：金币 + CollectionId=103
        _, fr = self._call("FieldObjectResearch", {"Seq": 11, "PackId": 1, "ObjectId": 401})
        ritems = fr.get("RewardItem") or []
        self.assertTrue(any(int(it.get("Type") or 0) == 4 for it in ritems), f"应包含金币: {ritems}")
        coll_fr = next((it for it in ritems if int(it.get("Type") or 0) == 17 and int(it.get("Id") or 0) == 103), None)
        self.assertIsNotNone(coll_fr, f"FieldObjectResearch 应返回 CollectionId=103: {ritems}")
        self.assertEqual(coll_fr.get("PictorialbookInfo"), {"Id": 5, "GroupId": 3})
        self.assertIn((5, 3), self._pictorial_pairs(5))

    def test_quest_item_type13_and_type8_no_cross_match(self):
        from domain import economy
        from store.repos import economy_repo

        # Type=8 Id=2 不得误激活 Item Category=1 (Id=5, GroupId=101)；但炼金材料 (如 Id=301) 仍激活 Alchemy Id=6
        economy.grant_rewards(self.aid, [{"Type": 8, "Id": 2, "Count": 1}], source="test_mat_no_false_match")
        self.assertNotIn((5, 101), self._pictorial_pairs(5))

        b_alch = economy.grant_rewards(self.aid, [{"Type": 8, "Id": 301, "Count": 1}], source="test_alchemy")
        self.assertEqual(b_alch["ItemInfo"][0].get("PictorialbookInfo"), {"Id": 6, "GroupId": 1})
        self.assertIn((6, 1), self._pictorial_pairs(6))

        # Pack 1 Quest 1 GiveQuestItemId=[2]：通过 QuestAccept 发放 Type=13 Id=2 并附带 {Id:5, GroupId:101}
        _, qa = self._call("QuestAccept", {"Seq": 20, "PackId": 1, "QuestId": 1})
        given = qa.get("GiveQuestItem") or []
        gi = next((it for it in given if int(it.get("Type") or 0) == 13 and int(it.get("Id") or 0) == 2), None)
        self.assertIsNotNone(gi, f"QuestAccept 应返回 GiveQuestItem Id=2: {given}")
        self.assertEqual(gi.get("PictorialbookInfo"), {"Id": 5, "GroupId": 101})
        self.assertEqual(economy_repo.item_count(self.aid, 13, 2), 1)
        self.assertIn((5, 101), self._pictorial_pairs(5))

    def test_old_save_readonly_backfill(self):
        from domain import singleplayer_qol as qol
        from store.repos import world_repo
        from store.uow import UnitOfWork

        # 模拟老存档：仅通关任务与调查物件，但背包 player_item 里没有任何 Type=17 / Type=13
        with UnitOfWork(self.aid):
            world_repo.mark_quest_cleared_and_advance(self.aid, 1, 6, None, clear_other_active=False)
            world_repo.add_field_object(self.aid, 1, "research", 401)
            world_repo.upsert_active_quest(self.aid, 1, 1, value=0)

        # 只读事务下仍能正确识别收集品与任务道具图鉴及增益，且不抛写库异常
        with UnitOfWork(self.aid, readonly=True):
            pic_info = qol.pictorial_book_info(self.aid, 5)
            pairs = {(int(e.get("Id") or 0), int(e.get("GroupId") or 0)) for e in (pic_info.get("PictorialbookInfo") or [])}
            self.assertIn((5, 1), pairs)    # Quest 6 CollectionId=101
            self.assertIn((5, 3), pairs)    # FR 401 CollectionId=103
            self.assertIn((5, 101), pairs)  # Quest 1 GiveQuestItemId=2
            stats = qol.pictorial_buff_stats(self.aid)
            self.assertTrue(len(stats) > 0)
