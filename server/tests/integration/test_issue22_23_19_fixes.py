# -*- coding: utf-8 -*-
"""Issues #23 / #22 / #19 (v1.3.18) 回归测试。

覆盖范围：
1. Issue #23：剧情普通/困难/超困难 BattleDeck 偏移 (+100000 / +200000)：
   - Pack 1 普通 BattleEnter -> 1；困难 -> 100001；超困难 -> 200001；BattleStart 不降级；狩猎场(BattleMode=5)不偏移。
   - Pack 22 困难阶段战：BattleEnter -> 100008，BattlePhaseChange -> 100009，BattleRetry -> 100008。
2. Issue #22：AlchemyBatch 多阶材料递归升阶合成与原子回滚：
   - 持有少量中间布料 311(x2) 与充足底层布料 301(x200)，合成 3 个 321(AlchemyId=302)：
     消耗 2 个 311 + 自动升阶 28 个 311（消耗 140 个 301），按阶扣减天赋神药并增加经验。
   - 材料不足时返回 errorType=1 且 Catalyst/材料原子回滚不变。
3. Issue #19：指南通行证 STEP 1..8 排期、MissionUpdate 事件解析与 Notify、CT=40/24/34/41/44/45 追踪、
   以及领完 STEP 1 全部基础奖励后 NewbiePassStep 自动推进为 2。
"""
from __future__ import annotations

import base64
import json
from unittest import mock

from tests.fixtures.sandbox import IsolatedTestCase


class TestIssue22_23_19Fixes(IsolatedTestCase):
    def setUp(self):
        super().setUp()
        from routes import load_routes
        load_routes()
        self.slot = self.env.seed_fresh_account("Issue22_23_19Tester")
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

    def test_issue23_story_difficulty_battle_deck_scaling(self):
        import live_ops
        from store.repos import account_repo, world_repo
        from store.uow import UnitOfWork

        with mock.patch.object(live_ops, "get_overrides", return_value={"unlock_all": False}):
            # 完成 Pack 1 普通，确保可以接取困难/超困难
            with UnitOfWork(self.aid):
                world_repo.upsert_pack(self.aid, 1, {"is_buy": True, "clear_quest_count": 46, "is_complete": True})
                world_repo.mark_quest_cleared_and_advance(self.aid, 1, 46, None, clear_other_active=False)
                world_repo.upsert_pack(self.aid, 22, {"is_buy": True, "clear_quest_count": 35, "is_complete": True})
                world_repo.mark_quest_cleared_and_advance(self.aid, 22, 35, None, clear_other_active=False)

            account_repo.set_last_play_pack(self.aid, 1)
            # 普通模式
            err, be0 = self._call("BattleEnter", {"Seq": 1, "MonsterId": 1, "BattleDeck": 1, "BattleMode": 1})
            self.assertEqual(err, 0)
            self.assertEqual(int(be0.get("BattleDeck") or 0), 1)

            # 困难模式 (QuestLevel=1) -> +100000
            err, _ = self._call("QuestAccept", {"Seq": 2, "PackId": 1, "QuestId": 1, "QuestLevel": 1, "IsRetry": False})
            self.assertEqual(err, 0)
            err, be1 = self._call("BattleEnter", {"Seq": 3, "MonsterId": 1, "BattleDeck": 1, "BattleMode": 1})
            self.assertEqual(err, 0)
            self.assertEqual(int(be1.get("BattleDeck") or 0), 100001)

            # BattleStart 传入未偏移的 BattleIndex=1 不得降级保存的 BattleDeck
            from store.repos import mail_mission_repo
            err, _ = self._call("BattleStart", {"Seq": 4, "BattleIndex": 1})
            self.assertEqual(err, 0)
            saved = mail_mission_repo.get_battle(self.aid) or {}
            self.assertEqual(int((saved.get("payload") or {}).get("BattleDeck") or 0), 100001)

            # 狩猎场 BattleMode=5 不偏移
            err, be_hg = self._call("BattleEnter", {"Seq": 5, "MonsterId": 201, "BattleDeck": 201, "BattleMode": 5})
            self.assertEqual(err, 0)
            self.assertEqual(int(be_hg.get("BattleDeck") or 0), 201)

            # 超困难模式 (QuestLevel=2) -> +200000
            err, _ = self._call("QuestGiveUp", {"Seq": 6, "PackId": 1, "QuestId": 1})
            self.assertEqual(err, 0)
            err, _ = self._call("QuestAccept", {"Seq": 7, "PackId": 1, "QuestId": 1, "QuestLevel": 2, "IsRetry": False})
            self.assertEqual(err, 0)
            err, be2 = self._call("BattleEnter", {"Seq": 8, "MonsterId": 1, "BattleDeck": 1, "BattleMode": 1})
            self.assertEqual(err, 0)
            self.assertEqual(int(be2.get("BattleDeck") or 0), 200001)

            # Pack 22 困难阶段战 (BattleDeck 8 -> 100008, Phase 2 -> 100009, Retry -> 100008)
            account_repo.set_last_play_pack(self.aid, 22)
            err, _ = self._call("QuestAccept", {"Seq": 9, "PackId": 22, "QuestId": 1, "QuestLevel": 1, "IsRetry": False})
            self.assertEqual(err, 0)
            err, p22_be = self._call("BattleEnter", {"Seq": 10, "BattleDeck": 8, "BattleMode": 1})
            self.assertEqual(err, 0)
            self.assertEqual(int(p22_be.get("BattleDeck") or 0), 100008)
            err, p22_ph = self._call("BattlePhaseChange", {"Seq": 11})
            self.assertEqual(err, 0)
            self.assertEqual(int(p22_ph.get("BattleIndex") or 0), 100009)
            err, p22_rt = self._call("BattleRetry", {"Seq": 12, "BattleIndex": 8})
            self.assertEqual(err, 0)
            self.assertEqual(int(p22_rt.get("BattleIndex") or 0), 100008)

    def test_issue22_alchemy_batch_multi_tier_and_rollback(self):
        import gamedata
        from domain import economy
        from store.repos import account_repo, economy_repo, roster_repo
        from store.uow import UnitOfWork

        # 找一个炼金角色 (TalentGroup 805) 或直接将角色 1 天赋组作为基准
        chars = roster_repo.list_chars(self.aid)
        ch = chars[0]
        ch_inven = int(ch["InvenIndex"])
        tgroup = gamedata.cooking_talent_group_for_char(int(ch["Id"]))
        cat_lv1, exp_lv1 = gamedata.talent_skill_catalyst(tgroup, 1)
        cat_lv3, exp_lv3 = gamedata.talent_skill_catalyst(tgroup, 3)

        with UnitOfWork(self.aid):
            ch_upd = dict(ch)
            ch_upd["TalentLevel"] = 5
            ch_upd["TalentExp"] = 0
            roster_repo.upsert_char(self.aid, ch_upd)
            economy.grant_rewards(
                self.aid,
                [
                    {"Type": 12, "Id": 0, "Count": 500},
                    {"Type": 8, "Id": 301, "Count": 200},
                    {"Type": 8, "Id": 311, "Count": 2},
                ],
                source="seed_issue22_alchemy",
            )

        cat_before = int(account_repo.get_profile(self.aid).get("catalyst") or 0)
        # AlchemyId=302: 10x 311 -> 1x 321 (TalLv=3); AlchemyId=101: 5x 301 -> 1x 311 (TalLv=1)
        # 合成 3 个 321 需 30 个 311 -> 扣已有 2 个 311 + 自动升阶 28 个 311 (消耗 140 个 301)
        err, resp = self._call("AlchemyBatch", {
            "Seq": 1,
            "InvenIndex": ch_inven,
            "AlchemyId": 302,
            "AlchemyCount": 3,
        })
        self.assertEqual(err, 0)
        self.assertEqual(economy_repo.item_count(self.aid, 8, 321), 3)
        self.assertEqual(economy_repo.item_count(self.aid, 8, 311), 0)
        self.assertEqual(economy_repo.item_count(self.aid, 8, 301), 60)
        expected_cat = 3 * cat_lv3 + 28 * cat_lv1
        expected_exp = 3 * exp_lv3 + 28 * exp_lv1
        cat_after = int(account_repo.get_profile(self.aid).get("catalyst") or 0)
        self.assertEqual(cat_before - cat_after, expected_cat)
        self.assertEqual(int(resp.get("AddTalentExp") or 0), expected_exp)

        # 材料不足时报错并原子回滚（不动剩余 60 个 301 和 Catalyst）
        err_fail, _ = self._call("AlchemyBatch", {
            "Seq": 2,
            "InvenIndex": ch_inven,
            "AlchemyId": 302,
            "AlchemyCount": 50,
        })
        self.assertEqual(err_fail, 1)
        self.assertEqual(economy_repo.item_count(self.aid, 8, 301), 60)
        self.assertEqual(int(account_repo.get_profile(self.aid).get("catalyst") or 0), cat_after)

    def test_issue19_guide_pass_schedules_missions_and_step_progression(self):
        from domain import pass_service
        from store.repos import account_repo

        # 1) EventScheduleInfo 必须包含 7001..7008 常驻激活排期
        err, es = self._call("EventScheduleInfo", {"Seq": 1})
        self.assertEqual(err, 0)
        active_ev_ids = {
            int(ev.get("EventId") or 0)
            for ev in (es.get("EventScheduleInfo") or [])
            if int(ev.get("EventType") or 0) == 4 and ev.get("IsActive")
        }
        self.assertTrue(set(range(7001, 7009)).issubset(active_ev_ids), active_ev_ids)

        # 2) MissionUpdate 未传 EventId 时应自动补齐 7001 并落库到 EventMissionInfo
        err, _ = self._call("MissionUpdate", {
            "Seq": 2,
            "UpdateInfo": [{"GroupId": 303, "Id": 3038, "Value": 1, "EventId": 0}],
        })
        self.assertEqual(err, 0)
        _, emi = self._call("EventMissionInfo", {"Seq": 3})
        m3038 = next((m for m in (emi.get("MissionInfo") or []) if int(m.get("Id") or 0) == 3038), None)
        self.assertIsNotNone(m3038)
        self.assertEqual(int(m3038.get("EventId") or 0), 7001)
        self.assertEqual(int(m3038.get("Value") or 0), 1)

        # 3) DatingInfo 触发 CT=40 -> 3019 完成
        err, _ = self._call("DatingInfo", {"Seq": 4})
        self.assertEqual(err, 0)
        _, emi_d = self._call("EventMissionInfo", {"Seq": 5})
        m3019 = next((m for m in (emi_d.get("MissionInfo") or []) if int(m.get("Id") or 0) == 3019), None)
        self.assertIsNotNone(m3019)
        self.assertGreaterEqual(int(m3019.get("Value") or 0), 1)

        # 4) SkyWay Boss 击杀推进 CT=24 (哥布林普通 3098、史莱姆困难 3172、火圣石极难 3226)
        # 确保 STEP 4..6 的排期均已激活 -> _active_event_ids 覆盖 7001..7008
        prof = account_repo.get_profile(self.aid)
        prof["newbie_pass_step"] = 6
        account_repo.upsert_profile(self.aid, prof)

        account_repo.set_last_play_pack(self.aid, 3004)
        self._call("SkyWayEnter", {"Seq": 6, "PackId": 3004, "GroupId": 1, "Id": 10})
        self._call("Overwhelm", {"Seq": 7, "MonsterInfo": [{"MonsterId": 2005, "BattleMode": 9}], "QuestInfo": []})
        self._call("SkyWayEnter", {"Seq": 8, "PackId": 3004, "GroupId": 2, "Id": 21})
        self._call("Overwhelm", {"Seq": 9, "MonsterInfo": [{"MonsterId": 1015, "BattleMode": 9}], "QuestInfo": []})
        self._call("SkyWayEnter", {"Seq": 10, "PackId": 3004, "GroupId": 3, "Id": 32})
        self._call("Overwhelm", {"Seq": 11, "MonsterInfo": [{"MonsterId": 4025, "BattleMode": 9}], "QuestInfo": []})

        _, emi_sw = self._call("EventMissionInfo", {"Seq": 12})
        by_mid = {int(m.get("Id") or 0): int(m.get("Value") or 0) for m in (emi_sw.get("MissionInfo") or [])}
        self.assertGreaterEqual(by_mid.get(3098, 0), 1, "哥布林普通 3098")
        self.assertGreaterEqual(by_mid.get(3172, 0), 1, "史莱姆困难 3172")
        self.assertGreaterEqual(by_mid.get(3226, 0), 1, "圣石极难 3226")
        self.assertEqual(by_mid.get(3173, 0), 0, "仅通哥布林普通不应完成哥布林困难 3173")

        # 5) MyRoomUserInfo / GuildInfo 触发 CT=34 (3049) & CT=41 (3147)
        self._call("MyRoomUserInfo", {"Seq": 13, "TargetOwnerIndex": 0})
        self._call("GuildInfo", {"Seq": 14, "Id": 0})
        _, emi_ui = self._call("EventMissionInfo", {"Seq": 15})
        by_mid2 = {int(m.get("Id") or 0): int(m.get("Value") or 0) for m in (emi_ui.get("MissionInfo") or [])}
        self.assertGreaterEqual(by_mid2.get(3049, 0), 1, "MyRoom 访问 3049")
        self.assertGreaterEqual(by_mid2.get(3147, 0), 1, "公会菜单 3147")

        # 6) 领取 Pass 76 (STEP 1) 全部 5 级基础奖励后 NewbiePassStep 从 1 推进到 2
        prof["newbie_pass_step"] = 1
        account_repo.upsert_profile(self.aid, prof)
        pass_service.add_pass_exp(self.aid, 76, 500)
        err, pr = self._call("PassReward", {
            "Seq": 16,
            "IsAll": True,
            "PassId": 76,
            "Id": 0,
            "RewardType": 0,
        })
        self.assertEqual(err, 0)
        self.assertEqual(int(pr.get("NewbiePassStep") or 0), 2)
        self.assertEqual(int(account_repo.get_profile(self.aid).get("newbie_pass_step") or 0), 2)
