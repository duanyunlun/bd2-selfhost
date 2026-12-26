# -*- coding: utf-8 -*-
"""Issue #24 (v1.3.19) 回归测试。

覆盖范围：
1. Bug 1：完成探索终点任务后小镇声望更新为 Good(State=2)：
   - TodayQuest 终点 QuestClear 返回 ReputationInfo(GroupId=1, State=2, ElapsedSeconds=0)。
   - ReputationInfo、PackInGameInfo(PackId=1).ReputationInfo、InnOpen、ShopReputationInfo(PackId=1)、
     ShopOpen.PackReputationInfo 均反映 Pack 1 = State=2，且不会泄漏到 Pack 2。
   - InnOpen 不会将已有的 Good(State=2) 降级为 Normal(State=1)。
   - 旧档迁移：本周已清完 TodayQuest 终点但 world:reputation["1"] 仍为 State=1 时，登录/查询自动补发 Good。
   - 超时衰减：StartedMs 超过 DownTime(720h) 后自动回落为 Normal(State=1, ElapsedSeconds=0)。
2. Bug 2：游戏卡珍藏集 NPC 探索进度显示：
   - 完成 Pack 1 主线与 NPC 探索 101..112，推进 301..319 至 305（已清 301..304）。
   - 切到 Pack 2 后请求 PackPreviewInfo(PackId=1)：QuestInfo 含进行中 305，不含已完成 101..112；
     QuestTitleInfo 含 TitleId=1(46)、TitleId=2(112)、TitleId=3(304)。
   - PackSubQuestClearInfo(PackId=[1]) 返回 PackId=1, SubQuestClearCount=16，与 PackInfo.SubQuestCount 一致。
3. Bug 3：常驻服装获得活动任务 (8001..8007)：
   - on_login 激活常驻模板 EventType=4 排期并立即完成 80011..80071 (CT=0)，即使同日已触发过登录任务。
   - 领取 80031；拥有 1★ 鲁 (Id=50, Growthgrade=1) 时不应误判完成 2★/3★ 任务 (80035/80036)。
   - 携带鲁战斗 3 次后 80032 (CT=19, sub=5) 达成 3/3。
   - 通过 char_growth 升至 Lv40 且升星至 3★ (Id=52, Growthgrade=3) 后，80033..80036 全部达成 1/1 并可领奖。
"""
from __future__ import annotations

import base64
import json
from unittest import mock

from tests.fixtures.sandbox import IsolatedTestCase


class TestIssue24Fixes(IsolatedTestCase):
    def setUp(self):
        super().setUp()
        from routes import load_routes
        load_routes()
        self.slot = self.env.seed_fresh_account("Issue24Tester")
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

    def test_bug1_today_quest_reputation_and_backfill_and_decay(self):
        from domain import clock, world_quest as world_dom
        from store import repo
        from store.repos import account_repo
        from store.uow import UnitOfWork

        account_repo.set_last_play_pack(self.aid, 1)

        # 接取并完成 Pack 1 探索任务链 100001 -> 100004
        err, acc = self._call("QuestAccept", {"Seq": 1, "PackId": 1, "QuestId": 100001})
        self.assertEqual(err, 0)
        self.assertEqual(int((acc.get("QuestInfo") or {}).get("Id") or 0), 100001)

        last_resp = {}
        for seq, qid in enumerate((100001, 100002, 100003, 100004), start=2):
            err, last_resp = self._call("QuestClear", {"Seq": seq, "PackId": 1, "QuestId": qid})
            self.assertEqual(err, 0)

        rep_list = last_resp.get("ReputationInfo") or []
        self.assertTrue(
            any(int(r.get("GroupId") or 0) == 1 and int(r.get("State") or 0) == 2 for r in rep_list),
            f"TodayQuest terminal QuestClear must return Good reputation, got {rep_list}",
        )

        # ReputationInfo / PackInGameInfo / InnOpen / ShopReputationInfo / ShopOpen 全链路一致
        err, ri = self._call("ReputationInfo", {"Seq": 10})
        self.assertEqual(err, 0)
        self.assertTrue(
            any(int(r.get("GroupId") or 0) == 1 and int(r.get("State") or 0) == 2 for r in (ri.get("ReputationInfo") or []))
        )

        err, pig1 = self._call("PackInGameInfo", {"Seq": 11, "PackId": 1})
        self.assertEqual(err, 0)
        self.assertTrue(
            any(int(r.get("GroupId") or 0) == 1 and int(r.get("State") or 0) == 2 for r in (pig1.get("ReputationInfo") or []))
        )

        err, inn = self._call("InnOpen", {"Seq": 12})
        self.assertEqual(err, 0)
        self.assertEqual(int(inn.get("ReputationState") or 0), 2, "InnOpen must not downgrade Good reputation")

        err, srep1 = self._call("ShopReputationInfo", {"Seq": 13, "PackId": 1})
        self.assertEqual(err, 0)
        self.assertEqual(int(srep1.get("ReputationState") or 0), 2)

        err, srep2 = self._call("ShopReputationInfo", {"Seq": 14, "PackId": 2})
        self.assertEqual(err, 0)
        self.assertEqual(int(srep2.get("ReputationState") or 0), 1, "Pack 1 reputation must not leak to Pack 2")

        err, shop = self._call("ShopOpen", {"Seq": 15})
        self.assertEqual(err, 0)
        pack_reps = {int(x.get("PackId") or 0): int(x.get("ReputationState") or 0) for x in (shop.get("PackReputationInfo") or [])}
        self.assertEqual(pack_reps.get(1), 2)

        # 切换到 Pack 2 后 PackInGameInfo 不应泄漏 Pack 1 的 Good 声望
        err, pig2 = self._call("PackInGameInfo", {"Seq": 16, "PackId": 2})
        self.assertEqual(err, 0)
        self.assertFalse(
            any(int(r.get("State") or 0) == 2 for r in (pig2.get("ReputationInfo") or [])),
            f"Pack 2 must not inherit Pack 1 Good reputation: {pig2.get('ReputationInfo')}",
        )

        # 过期衰减：超过 DownTime(720h) 后自动回到 Normal(State=1)
        expired_ms = clock.now_ms() - (721 * 3600 * 1000)
        with UnitOfWork(self.aid):
            repo.save_section(self.aid, world_dom.SEC_REPUTATION, {
                "1:1": {"PackId": 1, "GroupId": 1, "State": 2, "StartedMs": expired_ms, "BackfilledWeek": clock.weekly_key()},
            })
        self.assertEqual(world_dom.pack_reputation_state(self.aid, 1), 1)
        decayed = world_dom.list_reputation(self.aid, 1)
        self.assertEqual(len(decayed), 1)
        self.assertEqual(int(decayed[0].get("State") or 0), 1)
        self.assertEqual(int(decayed[0].get("ElapsedSeconds") or 0), 0)

        # 旧档迁移补发：旧键 "1" 为 State=1 且本周已完成 100004
        with UnitOfWork(self.aid):
            repo.save_section(self.aid, world_dom.SEC_REPUTATION, {
                "1": {"GroupId": 1, "State": 1, "ElapsedSeconds": 0},
            })
        world_dom.sync_unlocked_next_packs(self.aid)
        self.assertEqual(world_dom.pack_reputation_state(self.aid, 1), 2)
        err, ri_after = self._call("ReputationInfo", {"Seq": 17})
        self.assertEqual(err, 0)
        account_repo.set_last_play_pack(self.aid, 1)
        err, ri_p1 = self._call("ReputationInfo", {"Seq": 18})
        self.assertEqual(err, 0)
        self.assertTrue(
            any(int(r.get("GroupId") or 0) == 1 and int(r.get("State") or 0) == 2 for r in (ri_p1.get("ReputationInfo") or []))
        )

    def test_bug2_pack_preview_quest_titles_and_sub_quest_clear_info(self):
        import live_ops
        from store.repos import account_repo, world_repo
        from store.uow import UnitOfWork

        with mock.patch.object(live_ops, "get_overrides", return_value={"unlock_all": False}):
            with UnitOfWork(self.aid):
                world_repo.upsert_pack(self.aid, 1, {
                    "is_buy": True,
                    "clear_quest_count": 46,
                    "is_complete": True,
                    "sub_quest_count": 0,
                })
                for qid in range(1, 47):
                    world_repo.mark_quest_cleared_and_advance(self.aid, 1, qid, None, clear_other_active=False)
                # 完成 NPC 支线 101..112 (TitleId=2, 12 条)
                for qid in range(101, 113):
                    world_repo.mark_quest_cleared_and_advance(self.aid, 1, qid, None, clear_other_active=False)
                # 支线 301..319 进行中：已清 301..304 (4 条)，当前激活 305
                for qid in range(301, 305):
                    world_repo.mark_quest_cleared_and_advance(self.aid, 1, qid, None, clear_other_active=False)
                world_repo.upsert_active_quest(self.aid, 1, 305, value=0)
                world_repo.upsert_pack(self.aid, 2, {"is_buy": True, "clear_quest_count": 0})
            account_repo.set_last_play_pack(self.aid, 2)

            err, pp = self._call("PackPreviewInfo", {"Seq": 20, "PackId": 1})
            self.assertEqual(err, 0)
            q_ids = {int(q.get("Id") or 0) for q in (pp.get("QuestInfo") or [])}
            self.assertIn(305, q_ids, f"Active sub quest 305 missing from PackPreviewInfo: {q_ids}")
            self.assertTrue(q_ids.isdisjoint(set(range(101, 113))), f"Cleared sub quests leaked into QuestInfo: {q_ids}")
            self.assertLess(len(q_ids), 10, f"PackPreviewInfo should not dump all 99 quests, got {len(q_ids)}")

            titles = {int(t.get("TitleId") or 0): int(t.get("MaxClearId") or 0) for t in (pp.get("QuestTitleInfo") or [])}
            self.assertEqual(titles.get(1), 46)
            self.assertEqual(titles.get(2), 112)
            self.assertEqual(titles.get(3), 304)

            err, sq = self._call("PackSubQuestClearInfo", {"Seq": 21, "PackId": [1]})
            self.assertEqual(err, 0)
            sq_map = {int(x.get("PackId") or 0): int(x.get("SubQuestClearCount") or 0) for x in (sq.get("SubQuestClearInfo") or [])}
            self.assertEqual(sq_map.get(1), 16)

            err, pi = self._call("PackInfo", {"Seq": 22})
            self.assertEqual(err, 0)
            p1 = next(x for x in (pi.get("PackInfo") or []) if int(x.get("Id") or 0) == 1)
            self.assertEqual(int(p1.get("SubQuestCount") or 0), 16)
            sub_q_ids = {int(q.get("Id") or 0) for q in (pi.get("SubQuestInfo") or [])}
            self.assertIn(305, sub_q_ids)

    def test_bug3_costume_event_missions_8001_to_8007(self):
        from domain import clock, economy as economy_dom, mission_tracker, roster as roster_dom
        from store import repo
        from store.repos import account_repo, economy_repo, mail_mission_repo, roster_repo
        from store.uow import UnitOfWork

        # 模拟同日已登录过一次（last_login_mission_day == today）
        with UnitOfWork(self.aid):
            repo.save_section(self.aid, "daily:state", {"last_login_mission_day": clock.daily_int()})

        mission_tracker.on_login(self.aid)

        err, ev = self._call("EventMissionInfo", {"Seq": 30})
        self.assertEqual(err, 0)
        by_id = {
            (int(m.get("GroupId") or 0), int(m.get("Id") or 0)): m
            for m in (ev.get("MissionInfo") or [])
        }
        for eid in range(8001, 8008):
            mid = eid * 10 + 1
            rec = by_id.get((eid, mid))
            self.assertIsNotNone(rec, f"Permanent event mission ({eid},{mid}) missing after on_login")
            self.assertEqual(int(rec.get("EventId") or 0), eid)
            self.assertEqual(int(rec.get("Value") or 0), 1, f"({eid},{mid}) CT=0 must complete to 1 even same day")

        # 领取 80031（鲁活动首日奖励）
        err, mc1 = self._call("MissionClear", {
            "Seq": 31, "IsAll": False, "GroupType": 2, "GroupId": 8003, "Id": 80031, "EventId": 8003,
        })
        self.assertEqual(err, 0)
        self.assertTrue(bool(mc1.get("RewardInfoBundle")))

        # 发放 1★ 鲁 (CharId=50, UniqueCharId=5, Grade=5, Growthgrade=1)
        rou_inven = 0
        with UnitOfWork(self.aid):
            rou_inven = account_repo.next_inven_index(self.aid)
            roster_repo.upsert_char(self.aid, {
                "InvenIndex": rou_inven, "Id": 50, "Level": 1, "Exp": 0, "Hp": 126,
            })
            economy_dom.grant_rewards(self.aid, [
                {"Type": 8, "Id": 9, "Count": 500},  # 红色史莱姆 (2000 EXP)
            ], source="issue24_test")

        # 1★ 鲁 (Grade=5, Growthgrade=1) 不得误判完成 2★/3★ 任务 (80035/80036)
        mission_tracker.sync_char_growth_missions(self.aid)
        ev_map = {(int(m["GroupId"]), int(m["Id"])): int(m.get("Value") or 0) for m in mail_mission_repo.list_missions(self.aid)}
        self.assertEqual(ev_map.get((8003, 80035), 0), 0, "1-star Rou must NOT satisfy 2-star mission 80035")
        self.assertEqual(ev_map.get((8003, 80036), 0), 0, "1-star Rou must NOT satisfy 3-star mission 80036")

        # 携带鲁参与 3 次战斗（含失败一次验证 MC_BATTLE_MODE_START_TRY 语义）
        for i in range(3):
            err, _ = self._call("BattleEnter", {"Seq": 40 + i * 3, "BattleDeck": 1, "BattleMode": 1})
            self.assertEqual(err, 0)
            err, _ = self._call("BattleStart", {
                "Seq": 41 + i * 3,
                "BattleIndex": 1,
                "BlueCharInfo": [{"UniqueIndex": rou_inven, "Id": 50}],
            })
            self.assertEqual(err, 0)
            err, _ = self._call("BattleEnd", {
                "Seq": 42 + i * 3,
                "PackId": 1,
                "BattleResult": 2 if i == 0 else 1,
            })
            self.assertEqual(err, 0)

        ev_map = {(int(m["GroupId"]), int(m["Id"])): int(m.get("Value") or 0) for m in mail_mission_repo.list_missions(self.aid)}
        self.assertEqual(ev_map.get((8003, 80032), 0), 3, "Rou battle mission 80032 should reach 3/3")

        # 使用 char_growth 一键升至 Lv40 且升星至 3★ (Id=52, Growthgrade=3)
        import gamedata
        items_to_spend = [{"Type": 8, "Id": 9, "Count": 200}]
        for cid in (50, 51):
            crow = gamedata.char_row(cid) or {}
            grow = gamedata.char_growth_row(int(crow.get("CharGrowthId") or 101)) or {}
            for ct, ci, cc in zip(
                grow.get("ClassupItemType") or [],
                grow.get("ClassupItemId") or [],
                grow.get("ClassupItemCount") or [],
            ):
                if int(ct or 0) > 0 and int(cc or 0) > 0:
                    economy_dom.grant_rewards(self.aid, [{"Type": int(ct), "Id": int(ci or 0), "Count": int(cc)}], source="issue24_classup")
                    items_to_spend.append({"Type": int(ct), "Id": int(ci or 0), "Count": int(cc)})

        ch_after, _ = roster_dom.char_growth(self.aid, rou_inven, items_to_spend)
        self.assertIsNotNone(ch_after)
        self.assertEqual(gamedata.char_growth_grade(int(ch_after["Id"])), 3)
        self.assertGreaterEqual(int(ch_after["Level"]), 40)

        ev_map = {(int(m["GroupId"]), int(m["Id"])): int(m.get("Value") or 0) for m in mail_mission_repo.list_missions(self.aid)}
        for mid in (80033, 80034, 80035, 80036):
            self.assertEqual(ev_map.get((8003, mid), 0), 1, f"Rou growth mission {mid} should reach 1/1")

        # 全部领取 8003 活动任务奖励
        err, mc_all = self._call("MissionClear", {
            "Seq": 60, "IsAll": True, "GroupType": 2, "GroupId": 8003, "EventId": 8003,
        })
        self.assertEqual(err, 0)
        self.assertTrue(bool(mc_all.get("RewardInfoBundle")))
        for m in mail_mission_repo.list_missions(self.aid):
            if int(m["GroupId"]) == 8003:
                self.assertTrue(bool(m.get("IsComplete")), f"Mission 8003/{m['Id']} should be claimed")
