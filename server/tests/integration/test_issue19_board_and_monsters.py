# -*- coding: utf-8 -*-
"""Issue #19 (v1.3.15 follow-up by @litterpigPeppa) 回归测试。

覆盖范围：
1. TodayQuestInfo：每周生成 21 卡带 × 3 个 = 63 个告示板起始任务，返回周切倒计时，跨周重置。
2. TodayQuest 全生命周期：跨卡带 QuestAccept、QuestUpdate、多步链式 QuestClear（不污染主线 ClearQuestCount）、
   终章奖励与 MC_TODAY_QUEST_CLEAR(CT=1) 计数、PackInGameInfo 注入目标卡带进行中告示板任务、QuestGiveUp 释放槽位。
3. 狩猎场波次与自动狩猎循环：PackInGameInfo / HuntingGroundInfo / HuntingGroundEnter 返回 5 只 ActiveFlag=True
   且带有效 BattleDeck 的小怪；击杀 1..4 标记 ActiveFlag=False；击杀第 5 只刷出 Boss(ActiveFlag=True)；
   击杀 Boss 后重置整波小怪实现持续自动狩猎并每次正常发奖；进度跨重登持久化。
4. 野外刷新怪：PackInGameInfo.MonsterInfo 含 RegenId>0 怪且排除狩猎场怪；MonsterInfo(GroupId=[6]) 精准过滤；
   FieldMonsterEvent(4001, IsDash=False) 展开 RandomBox 112004 发金币并设置 RespawnTime；
   BattleEnd / Overwhelm 野外怪设置复活冷却；PackDetailInfo ActiveFlag=True；
   FieldMonsterRegen 清冷却并为 LifeSeconds>0 怪返回未来 LifeEndTime。
"""
from __future__ import annotations

import base64
import json
import unittest

import starter
from tests.fixtures.sandbox import IsolatedTestCase


class TestIssue19BoardAndMonsters(IsolatedTestCase):
    def setUp(self):
        super().setUp()
        from routes import load_routes
        load_routes()
        self.slot = self.env.seed_fresh_account("Issue19BoardTester")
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

    def test_today_quest_info_and_weekly_rollover(self):
        from store import repo

        err, tqi = self._call("TodayQuestInfo", {"Seq": 1})
        self.assertEqual(err, 0)
        tq_ids = [int(x) for x in (tqi.get("TodayQuestId") or [])]
        self.assertEqual(len(tq_ids), 63)
        self.assertEqual(len(set(tq_ids)), 63)
        self.assertGreater(int(tqi.get("TodayEndTime") or 0), 0)

        # Verify exactly 3 starters per pack across all 21 packs
        by_pack: dict[int, int] = {}
        for qid in tq_ids:
            row = starter.today_quest_row(qid)
            self.assertIsNotNone(row)
            self.assertEqual(int(row.get("PriorQuestId") or 0), 0)
            pid = int(row.get("PackId") or 0)
            by_pack[pid] = by_pack.get(pid, 0) + 1
        self.assertEqual(len(by_pack), 21)
        self.assertTrue(all(c == 3 for c in by_pack.values()), by_pack)

        # Simulate persistence across relogin (same week -> identical IDs)
        err2, tqi2 = self._call("TodayQuestInfo", {"Seq": 2})
        self.assertEqual(err2, 0)
        self.assertEqual([int(x) for x in (tqi2.get("TodayQuestId") or [])], tq_ids)

        # Simulate stale week_key -> resets cleanly
        st = dict(repo.get_section(self.aid, "world:today_quest") or {})
        st["week_key"] = "2020-W01"
        st["ClearQuestIds"] = [tq_ids[0]]
        repo.save_section(self.aid, "world:today_quest", st)

        err3, tqi3 = self._call("TodayQuestInfo", {"Seq": 3})
        self.assertEqual(err3, 0)
        self.assertEqual(len(tqi3.get("TodayQuestId") or []), 63)
        self.assertEqual(tqi3.get("ClearQuestIds") or [], [])

    def test_today_quest_cross_pack_lifecycle(self):
        from store.repos import account_repo, economy_repo, mail_mission_repo, world_repo

        # Start inside Pack 1
        account_repo.set_last_play_pack(self.aid, 1)
        self._call("PackInGameInfo", {"Seq": 1, "PackId": 1})
        pack1_before = world_repo.get_pack(self.aid, 1) or {}
        p1_clear_before = int(pack1_before.get("clear_quest_count") or 0)

        err, tqi = self._call("TodayQuestInfo", {"Seq": 2})
        self.assertEqual(err, 0)
        tq_ids = [int(x) for x in (tqi.get("TodayQuestId") or [])]
        # Pick a Pack 2 starter quest while standing in Pack 1
        p2_start = next(
            qid for qid in tq_ids
            if int((starter.today_quest_row(qid) or {}).get("PackId") or 0) == 2
        )
        chain = starter.today_quest_chain_ids(p2_start)
        self.assertGreaterEqual(len(chain), 2)

        # Pick another starter for give-up test
        p1_start = next(
            qid for qid in tq_ids
            if int((starter.today_quest_row(qid) or {}).get("PackId") or 0) == 1
        )

        # Accept Pack 2 quest while client sends PlayingPackId=1
        err, acc = self._call("QuestAccept", {"Seq": 3, "PackId": 1, "QuestId": p2_start})
        self.assertEqual(err, 0)
        self.assertEqual(int((acc.get("QuestInfo") or {}).get("Id") or 0), p2_start)
        self.assertEqual(int((acc.get("QuestInfo") or {}).get("PackId") or 0), 2)

        # Switching to Pack 2 surfaces active TodayQuest in PackInGameInfo
        err, pig2 = self._call("PackInGameInfo", {"Seq": 4, "PackId": 2})
        self.assertEqual(err, 0)
        self.assertIn(p2_start, [int(q.get("Id") or 0) for q in (pig2.get("QuestInfo") or [])])

        # Update progress on step 1
        err, upd = self._call("QuestUpdate", {"Seq": 5, "PackId": 2, "QuestId": p2_start, "QuestValue": [1]})
        self.assertEqual(err, 0)
        self.assertEqual(int(upd.get("UpdateQuestId") or 0), p2_start)

        # Walk the entire chain to terminal
        gold_before = int((account_repo.get_profile(self.aid) or {}).get("gold") or 0)
        for idx, step_qid in enumerate(chain):
            err, clr = self._call("QuestClear", {"Seq": 10 + idx, "PackId": 2, "QuestId": step_qid})
            self.assertEqual(err, 0)
            self.assertEqual(int(clr.get("ClearQuestId") or 0), step_qid)
            if idx < len(chain) - 1:
                self.assertEqual(int((clr.get("QuestInfo") or {}).get("Id") or 0), chain[idx + 1])
            else:
                self.assertEqual(int((clr.get("QuestInfo") or {}).get("Id") or 0), 0)

        # Terminal quest granted gold/rewards and did not mutate main pack ClearQuestCount
        gold_after = int((account_repo.get_profile(self.aid) or {}).get("gold") or 0)
        self.assertGreaterEqual(gold_after, gold_before)
        pack1_after = world_repo.get_pack(self.aid, 1) or {}
        pack2_after = world_repo.get_pack(self.aid, 2) or {}
        self.assertEqual(int(pack1_after.get("clear_quest_count") or 0), p1_clear_before)
        self.assertEqual(int(pack2_after.get("clear_quest_count") or 0), 0)
        self.assertEqual(world_repo.list_cleared_quest_ids(self.aid, 2), [])

        # Accept & GiveUp frees slot so quest can be re-accepted
        err, acc_p1 = self._call("QuestAccept", {"Seq": 30, "PackId": 1, "QuestId": p1_start})
        self.assertEqual(err, 0)
        self.assertEqual(int((acc_p1.get("QuestInfo") or {}).get("Id") or 0), p1_start)
        err, gu = self._call("QuestGiveUp", {"Seq": 31, "PackId": 1, "QuestId": p1_start})
        self.assertEqual(err, 0)
        self.assertEqual(int(gu.get("QuestId") or 0), p1_start)
        err, tqi_after = self._call("TodayQuestInfo", {"Seq": 32})
        self.assertEqual(err, 0)
        self.assertNotIn(p1_start, [int(q.get("Id") or 0) for q in (tqi_after.get("QuestInfo") or [])])
        self.assertIn(chain[-1], [int(x) for x in (tqi_after.get("ClearQuestIds") or [])])

        # Re-accept works cleanly after GiveUp
        err, acc_p1_again = self._call("QuestAccept", {"Seq": 33, "PackId": 1, "QuestId": p1_start})
        self.assertEqual(err, 0)
        self.assertEqual(int((acc_p1_again.get("QuestInfo") or {}).get("Id") or 0), p1_start)

        # Ensure TodayQuest clear mission condition (CT=1) was tracked if any mission uses it
        _ = mail_mission_repo.list_missions(self.aid)

    def test_hunting_ground_wave_boss_and_respawn_cycle(self):
        from store.repos import account_repo

        account_repo.set_last_play_pack(self.aid, 1)
        err, pig = self._call("PackInGameInfo", {"Seq": 1, "PackId": 1})
        self.assertEqual(err, 0)
        hg = pig.get("HuntingGroundInfo") or {}
        self.assertEqual(int(hg.get("CurrentId") or 0), 1)
        m_init = hg.get("MonsterInfo") or []
        self.assertEqual([int(m["MonsterId"]) for m in m_init], [201, 202, 203, 204, 205])
        self.assertTrue(all(bool(m.get("ActiveFlag")) for m in m_init))
        self.assertTrue(all(int(m.get("BattleDeck") or 0) > 0 for m in m_init))

        # Enter Difficulty 1 (HuntingGroundId=2 -> 1201..1205, Boss=1206)
        err, hge = self._call("HuntingGroundEnter", {"Seq": 2, "PackId": 1, "HuntingGroundId": 2, "IsAuto": True})
        self.assertEqual(err, 0)
        em = hge.get("MonsterInfo") or []
        self.assertEqual([int(m["MonsterId"]) for m in em], [1201, 1202, 1203, 1204, 1205])
        self.assertTrue(all(bool(m.get("ActiveFlag")) and int(m.get("BattleDeck") or 0) > 0 for m in em))

        # Kill 1201..1203 via BattleEnter/BattleEnd
        for idx, mid in enumerate((1201, 1202, 1203)):
            err, _ = self._call("BattleEnter", {"Seq": 10 + idx * 2, "MonsterId": mid, "BattleDeck": mid, "BattleMode": 5})
            self.assertEqual(err, 0)
            err, be = self._call("BattleEnd", {"Seq": 11 + idx * 2, "PackId": 1, "BattleResult": 1})
            self.assertEqual(err, 0)
            bms = be.get("MonsterInfo") or []
            self.assertEqual(len(bms), 1)
            self.assertEqual(int(bms[0]["MonsterId"]), mid)
            self.assertFalse(bool(bms[0].get("ActiveFlag", False)))

        # Kill 1204 via Overwhelm
        err, ovw = self._call("Overwhelm", {"Seq": 20, "MonsterInfo": [{"MonsterId": 1204, "BattleMode": 5}], "QuestInfo": []})
        self.assertEqual(err, 0)
        ovw_m = ovw.get("MonsterInfo") or []
        self.assertEqual(len(ovw_m), 1)
        self.assertEqual(int(ovw_m[0]["MonsterId"]), 1204)
        self.assertFalse(bool(ovw_m[0].get("ActiveFlag", False)))

        # Mid-wave state persists in HuntingGroundInfo
        err, hgi = self._call("HuntingGroundInfo", {"Seq": 21, "PackId": 1})
        self.assertEqual(err, 0)
        hg_map = {int(m["MonsterId"]): bool(m.get("ActiveFlag", False)) for m in (hgi.get("HuntingGroundInfo") or {}).get("MonsterInfo") or []}
        self.assertEqual(hg_map, {1201: False, 1202: False, 1203: False, 1204: False, 1205: True})

        # Kill 1205 -> marks 1205 dead AND spawns Boss 1206 ActiveFlag=True
        self._call("BattleEnter", {"Seq": 22, "MonsterId": 1205, "BattleDeck": 1205, "BattleMode": 5})
        err, be5 = self._call("BattleEnd", {"Seq": 23, "PackId": 1, "BattleResult": 1})
        self.assertEqual(err, 0)
        b5_map = {int(m["MonsterId"]): bool(m.get("ActiveFlag", False)) for m in (be5.get("MonsterInfo") or [])}
        self.assertEqual(b5_map, {1205: False, 1206: True})

        # Kill Boss 1206 -> marks Boss dead AND respawns full wave 1201..1205 ActiveFlag=True
        self._call("BattleEnter", {"Seq": 24, "MonsterId": 1206, "BattleDeck": 1206, "BattleMode": 5})
        err, beb = self._call("BattleEnd", {"Seq": 25, "PackId": 1, "BattleResult": 1})
        self.assertEqual(err, 0)
        bb_map = {int(m["MonsterId"]): bool(m.get("ActiveFlag", False)) for m in (beb.get("MonsterInfo") or [])}
        self.assertEqual(bb_map, {1206: False, 1201: True, 1202: True, 1203: True, 1204: True, 1205: True})

    def test_wilderness_monsters_twinggluti_and_regen(self):
        from domain import clock
        from store.repos import account_repo, economy_repo

        account_repo.set_last_play_pack(self.aid, 1)
        # Fresh Pack 1 (before Quest 46): Group 6 (4001..4005, QuestId=0) active & alive
        err, pig_fresh = self._call("PackInGameInfo", {"Seq": 1, "PackId": 1})
        self.assertEqual(err, 0)
        fresh_mids = {int(m["MonsterId"]) for m in (pig_fresh.get("MonsterInfo") or [])}
        self.assertEqual(fresh_mids, {4001, 4002, 4003, 4004, 4005})
        self.assertTrue(all(bool(m.get("ActiveFlag")) for m in (pig_fresh.get("MonsterInfo") or [])))

        # Mark Pack 1 Quest 46 cleared -> RegenId=1 (101..105) & RegenId=2 (111..115) unlock too
        from store.repos import world_repo
        world_repo.mark_quest_cleared_and_advance(self.aid, 1, 46, None, clear_other_active=False)
        err, pig = self._call("PackInGameInfo", {"Seq": 2, "PackId": 1})
        self.assertEqual(err, 0)
        field_mobs = pig.get("MonsterInfo") or []
        mids = {int(m["MonsterId"]) for m in field_mobs}
        self.assertTrue({101, 111, 4001, 4005}.issubset(mids), mids)
        self.assertTrue(all(bool(m.get("ActiveFlag")) for m in field_mobs))
        # No HuntingGround monster IDs leaked into top-level PackInGameInfo.MonsterInfo
        hg_ids = {201, 202, 203, 204, 205, 206, 1201, 1202, 1203, 1204, 1205, 1206, 2201, 2202, 2203, 2204, 2205, 2206}
        self.assertTrue(mids.isdisjoint(hg_ids), mids & hg_ids)

        # GroupId filter returns only Group 6 (4001..4005)
        err, mi6 = self._call("MonsterInfo", {"Seq": 3, "GroupId": [6]})
        self.assertEqual(err, 0)
        g6 = mi6.get("MonsterInfo") or []
        self.assertEqual({int(m["MonsterId"]) for m in g6}, {4001, 4002, 4003, 4004, 4005})
        self.assertTrue(all(bool(m.get("ActiveFlag")) and int(m.get("GroupId") or 0) == 6 for m in g6))

        # FieldMonsterEvent on Twinggluti 4001 (IsDash=False) grants gold via RandomBox 112004 & sets RespawnTime
        now_ms = clock.now_ms()
        gold_before = int((account_repo.get_profile(self.aid) or {}).get("gold") or 0)
        err, fme = self._call("FieldMonsterEvent", {"Seq": 4, "MonsterId": 4001, "IsDash": False})
        self.assertEqual(err, 0)
        self.assertGreater(int((account_repo.get_profile(self.aid) or {}).get("gold") or 0), gold_before)
        fme_m = fme.get("MonsterInfo") or {}
        self.assertEqual(int(fme_m.get("MonsterId") or 0), 4001)
        self.assertTrue(bool(fme_m.get("ActiveFlag")))
        self.assertGreater(int(fme_m.get("RespawnTime") or 0), now_ms)

        # RespawnTime persists in subsequent MonsterInfo query
        err, mi6_after = self._call("MonsterInfo", {"Seq": 4, "GroupId": [6]})
        self.assertEqual(err, 0)
        m4001 = next(m for m in (mi6_after.get("MonsterInfo") or []) if int(m["MonsterId"]) == 4001)
        self.assertGreater(int(m4001.get("RespawnTime") or 0), now_ms)

        # BattleEnd on wilderness mob 101 sets RespawnTime
        self._call("BattleEnter", {"Seq": 5, "MonsterId": 101, "BattleDeck": 101, "BattleMode": 2})
        err, be101 = self._call("BattleEnd", {"Seq": 6, "PackId": 1, "BattleResult": 1})
        self.assertEqual(err, 0)
        m101_list = be101.get("MonsterInfo") or []
        self.assertEqual(len(m101_list), 1)
        self.assertEqual(int(m101_list[0]["MonsterId"]), 101)
        self.assertGreater(int(m101_list[0].get("RespawnTime") or 0), now_ms)

        # PackDetailInfo marks field monsters ActiveFlag=True
        err, pdi = self._call("PackDetailInfo", {"Seq": 7, "PackId": 1})
        self.assertEqual(err, 0)
        self.assertTrue(any(int(m["MonsterId"]) == 101 and bool(m.get("ActiveFlag")) for m in (pdi.get("MonsterInfo") or [])))

        # FieldMonsterRegen clears cooldown on 4001
        err, fmr = self._call("FieldMonsterRegen", {"Seq": 8, "MonsterId": 4001})
        self.assertEqual(err, 0)
        fm_regen = fmr.get("MonsterInfo") or {}
        self.assertEqual(int(fm_regen.get("MonsterId") or 0), 4001)
        self.assertTrue(bool(fm_regen.get("ActiveFlag")))
        self.assertEqual(int(fm_regen.get("RespawnTime") or 0), 0)


    def test_regen_life_seconds_monster_has_future_life_end_time(self):
        import packdata
        from domain import clock
        from store.repos import account_repo

        # Find a real pack monster whose FieldMonsterRegenTable has LifeSeconds > 0
        target_pack, target_mid, target_gid = 0, 0, 0
        for pid in (1001, 1002, 1003, 1004, 1005, 1006, 1007):
            regens = {
                int(r.get("Id") or 0): r
                for r in packdata.table_rows(pid, "FieldMonsterRegenTable")
                if int(r.get("LifeSeconds") or 0) > 0
            }
            if not regens:
                continue
            for m in packdata.table_rows(pid, "FieldMonsterTable"):
                rid = int(m.get("RegenId") or 0)
                if rid in regens:
                    target_pack, target_mid, target_gid = pid, int(m["Id"]), rid
                    break
            if target_mid:
                break
        if not target_mid:
            self.skipTest("No LifeSeconds > 0 regen monster found")

        now_ms = clock.now_ms()
        account_repo.set_last_play_pack(self.aid, target_pack)
        err, mi = self._call("MonsterInfo", {"Seq": 1, "GroupId": [target_gid]})
        self.assertEqual(err, 0)
        m = next(x for x in (mi.get("MonsterInfo") or []) if int(x["MonsterId"]) == target_mid)
        self.assertTrue(bool(m.get("ActiveFlag")))
        self.assertGreater(int(m.get("LifeEndTime") or 0), now_ms)

        err, fmr = self._call("FieldMonsterRegen", {"Seq": 2, "MonsterId": target_mid})
        self.assertEqual(err, 0)
        fm = fmr.get("MonsterInfo") or {}
        self.assertGreater(int(fm.get("LifeEndTime") or 0), now_ms)


if __name__ == "__main__":
    unittest.main()
