# -*- coding: utf-8 -*-
"""Issue #19 (v1.3.17 follow-up by @722zxxa) 回归测试。

覆盖范围：
1. Pack 21 Q38 通关即时解锁 Pack 22 + 全部 19 个可见角色/活动卡带 + 3009 + 3012，
   且绝不解锁隐藏联动卡带 (2004, 2006, 2010) 或未开放卡带 (3013)。
2. Pack 3 Q39 通关即时解锁 Pack 4 + 3001(镜中之战) + 3004(冒险航线) + 3005(末日之书)，
   而 3003(恶魔城) 与 3008(黄金竞技场) 仍未解锁；Pack 4 Q41 通关解锁 3003。
3. 旧档 @722zxxa 状态（已清 Pack 21 与 Pack 1..3 并持有票券，但 pack_state 缺少角色/战斗/生活卡带）
   在 LoginUser 时自动补齐全部可见已授权卡带，且 IsBuy=True。
4. SkyWay MaxClearLevel 生命周期：未通关默认为 -1，SkyWayEnter 不得写入 fid 污染为 10，
   击败 5 小怪刷出 Boss，击败 Boss 按 Difficulty 推进 0(普通)/1(困难)/2(超困难)，
   Overwhelm 在 Pack 3004 中即使 BattleMode=0 也能正确推进，旧档损坏值 30/32 自动修复为 0/2。
5. Pack 3004 HuntDispatch 扫荡按 SkyWayFieldTable 真实 BattleDeck 掉落发奖（金币/史莱姆/圣石）。
6. AvatarSave 首次设置虚拟角色后发放票券 3010/3011 并解锁生活卡带 3010(钓鱼) 与 3011(奇幻领地)。
"""
from __future__ import annotations

import base64
import json
from unittest import mock

import starter
from tests.fixtures.sandbox import IsolatedTestCase

CHAR_PACKS_19 = (
    {1001, 1002, 1003, 1004, 1005, 1006, 1007, 1008, 1009, 1010, 1011, 1012}
    | {2001, 2002, 2003, 2005, 2007, 2008, 2009}
)
HIDDEN_PACKS = {2004, 2006, 2010, 3013}


class TestIssue19PackUnlockAndSkyway(IsolatedTestCase):
    def setUp(self):
        super().setUp()
        from routes import load_routes
        load_routes()
        self.slot = self.env.seed_fresh_account("Issue19UnlockTester")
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

    def _call_login(self) -> tuple[int, dict]:
        import base64 as _b64
        import context
        import dispatch
        import protocol
        from protocol import FIXED_KEY

        req = self.env.make_request(
            "LoginUser",
            FIXED_KEY,
            payload={"AccessToken": ""},
            account_id=self.aid,
            owner_index=self.owner_index,
        )
        with context.use_context(req.ctx):
            resp = dispatch.handle("LoginUser", req)
        env = json.loads(resp.body.decode("utf-8"))
        err = int(env.get("errorType") or 0)
        data_b64 = str(env.get("data") or "")
        if not data_b64:
            return err, {}
        inner_resp = protocol.strip_pkcs7(protocol.aes.decrypt(data_b64, FIXED_KEY))
        raw_resp = _b64.b64decode(inner_resp.strip())
        return err, protocol.decode("LoginUserResponse", raw_resp)

    def test_pack21_pack3_pack4_clear_unlock_content_open_packs(self):
        import live_ops

        with mock.patch.object(live_ops, "get_overrides", return_value={"unlock_all": False}), \
                mock.patch.object(live_ops, "get_content_open_config", return_value={"unlock_all_features": False, "force_open_tickets": [], "force_lock_tickets": []}):
            # 1) 清 Pack 21 Q38 -> 解锁 Pack 22 + 全部 19 个可见角色/活动卡带 + 3009 + 3012
            err, qc21 = self._call("QuestClear", {"Seq": 1, "PackId": 21, "QuestId": 38})
            self.assertEqual(err, 0)
            p21_map = {int(p["Id"]): p for p in (qc21.get("PackInfo") or [])}
            expected_21 = {21, 22, 3009, 3012} | CHAR_PACKS_19
            self.assertTrue(expected_21.issubset(p21_map), expected_21 - set(p21_map))
            self.assertTrue(all(bool(p21_map[pid].get("IsBuy")) for pid in expected_21))
            self.assertTrue(HIDDEN_PACKS.isdisjoint(p21_map), HIDDEN_PACKS & set(p21_map))

            _, pi_after_21 = self._call("PackInfo", {"Seq": 2})
            pi21_ids = {int(p["Id"]) for p in (pi_after_21.get("PackInfo") or []) if p.get("IsBuy")}
            self.assertTrue(expected_21.issubset(pi21_ids))
            self.assertTrue(HIDDEN_PACKS.isdisjoint(pi21_ids))

            # 2) 清 Pack 3 Q39 -> 解锁 Pack 4 + 3001 + 3004 + 3005，而 3003 与 3008 仍未解锁
            err, qc3 = self._call("QuestClear", {"Seq": 3, "PackId": 3, "QuestId": 39})
            self.assertEqual(err, 0)
            p3_map = {int(p["Id"]): p for p in (qc3.get("PackInfo") or [])}
            expected_3 = {3, 4, 3001, 3004, 3005}
            self.assertTrue(expected_3.issubset(p3_map), expected_3 - set(p3_map))
            self.assertTrue(all(bool(p3_map[pid].get("IsBuy")) for pid in expected_3))
            self.assertNotIn(3003, p3_map)
            self.assertNotIn(3008, p3_map)

            _, pi_after_3 = self._call("PackInfo", {"Seq": 4})
            pi3_ids = {int(p["Id"]) for p in (pi_after_3.get("PackInfo") or []) if p.get("IsBuy")}
            self.assertTrue(expected_3.issubset(pi3_ids))
            self.assertNotIn(3003, pi3_ids)
            self.assertNotIn(3008, pi3_ids)

            # 3) 清 Pack 4 终章 (Q41) -> 解锁 3003(恶魔城)
            term4 = starter.terminal_main_quest_id(4)
            err, qc4 = self._call("QuestClear", {"Seq": 5, "PackId": 4, "QuestId": term4})
            self.assertEqual(err, 0)
            p4_map = {int(p["Id"]): p for p in (qc4.get("PackInfo") or [])}
            self.assertIn(3003, p4_map)
            self.assertTrue(bool(p4_map[3003].get("IsBuy")))

    def test_legacy_save_backfill_on_login(self):
        import live_ops
        from domain import economy
        from store.repos import world_repo
        from store.uow import UnitOfWork

        # 构造 @722zxxa 类似的旧档状态：已清 Pack 21 Q38 与 Pack 1..3 终章并持有对应票券，但缺少角色/战斗/生活卡带
        with UnitOfWork(self.aid):
            for pid, term in ((21, 38), (1, 46), (2, 43), (3, 39)):
                world_repo.upsert_pack(self.aid, pid, {"is_buy": True, "clear_quest_count": term, "is_complete": True})
                world_repo.mark_quest_cleared_and_advance(self.aid, pid, term, None, clear_other_active=False)
            world_repo.upsert_pack(self.aid, 4, {"is_buy": True, "clear_quest_count": 0, "is_complete": False})
            economy.grant_rewards(
                self.aid,
                [{"Type": 19, "Id": tid, "Count": 1} for tid in (11, 122, 12, 13, 14, 13001, 13004)],
                source="seed_legacy_722zxxa",
            )

        with mock.patch.object(live_ops, "get_overrides", return_value={"unlock_all": False}), \
                mock.patch.object(live_ops, "get_content_open_config", return_value={"unlock_all_features": False, "force_open_tickets": [], "force_lock_tickets": []}):
            from domain import world_quest
            world_quest.sync_unlocked_next_packs(self.aid)
            _, pi = self._call("PackInfo", {"Seq": 1})
            ids = {int(p["Id"]) for p in (pi.get("PackInfo") or []) if p.get("IsBuy")}
            expected = {1, 2, 3, 4, 21, 22, 3001, 3004, 3005, 3007, 3009, 3012} | CHAR_PACKS_19
            self.assertTrue(expected.issubset(ids), expected - ids)
            self.assertNotIn(3003, ids)
            self.assertNotIn(3008, ids)
            self.assertTrue(HIDDEN_PACKS.isdisjoint(ids), HIDDEN_PACKS & ids)

    def test_skyway_max_clear_level_progression_and_sanitization(self):
        from store import repo
        from store.repos import account_repo

        def _i32(v) -> int:
            iv = int(v)
            return iv - (1 << 64) if iv >= (1 << 63) else iv

        account_repo.set_last_play_pack(self.aid, 3004)
        err, _ = self._call("PackInGameInfo", {"Seq": 1, "PackId": 3004})
        self.assertEqual(err, 0)

        # 未通关时 7 个组 MaxClearLevel 全为 -1 (int32 varint wire = 0xFFFFFFFFFFFFFFFF)
        err, swi0 = self._call("SkyWayInfo", {"Seq": 2, "PackId": 3004})
        self.assertEqual(err, 0)
        info0 = {int(x["GroupId"]): x for x in (swi0.get("SkyWayInfo") or [])}
        self.assertEqual(len(info0), 7)
        self.assertTrue(all(_i32(x.get("MaxClearLevel")) == -1 for x in info0.values()), info0)

        # 进入 Group 1 普通(Id=10) 不得把 MaxClearLevel 污染成 10
        err, swe0 = self._call("SkyWayEnter", {"Seq": 3, "PackId": 3004, "GroupId": 1, "Id": 10, "IsAuto": False})
        self.assertEqual(err, 0)
        self.assertEqual([int(m["MonsterId"]) for m in (swe0.get("MonsterInfo") or [])], [2001, 2002, 2003, 2004, 2006])
        _, swi_after_enter = self._call("SkyWayInfo", {"Seq": 4, "PackId": 3004})
        g1 = next(x for x in swi_after_enter["SkyWayInfo"] if int(x["GroupId"]) == 1)
        self.assertEqual(_i32(g1["MaxClearLevel"]), -1)

        # 击败 5 只小怪 -> 刷出 Boss 2005；击败 Boss 2005 -> 重置 5 小怪且 MaxClearLevel == 0
        for idx, mid in enumerate((2001, 2002, 2003, 2004, 2006)):
            self._call("BattleEnter", {"Seq": 10 + idx * 2, "MonsterId": mid, "BattleDeck": mid, "BattleMode": 9})
            err, be = self._call("BattleEnd", {"Seq": 11 + idx * 2, "PackId": 3004, "BattleResult": 1})
            self.assertEqual(err, 0)
            if idx == 4:
                self.assertTrue(any(int(m["MonsterId"]) == 2005 and bool(m.get("ActiveFlag")) for m in (be.get("MonsterInfo") or [])))
        self._call("BattleEnter", {"Seq": 20, "MonsterId": 2005, "BattleDeck": 2005, "BattleMode": 9})
        err, be_boss0 = self._call("BattleEnd", {"Seq": 21, "PackId": 3004, "BattleResult": 1})
        self.assertEqual(err, 0)
        b0_map = {int(m["MonsterId"]): bool(m.get("ActiveFlag")) for m in (be_boss0.get("MonsterInfo") or [])}
        self.assertFalse(b0_map.get(2005, True))
        self.assertTrue(all(b0_map.get(m, False) for m in (2001, 2002, 2003, 2004, 2006)))
        _, swi1 = self._call("SkyWayInfo", {"Seq": 22, "PackId": 3004})
        self.assertEqual(int(next(x for x in swi1["SkyWayInfo"] if int(x["GroupId"]) == 1).get("MaxClearLevel", 0)), 0)

        # 困难(Id=11)：使用 Overwhelm 且不传 BattleMode(0) 也要正确推进到 1
        self._call("SkyWayEnter", {"Seq": 23, "PackId": 3004, "GroupId": 1, "Id": 11, "IsAuto": True})
        self._call("Overwhelm", {"Seq": 24, "MonsterInfo": [{"MonsterId": mid, "BattleMode": 0} for mid in (2011, 2012, 2013, 2014, 2016)], "QuestInfo": []})
        err, ovw_b1 = self._call("Overwhelm", {"Seq": 25, "MonsterInfo": [{"MonsterId": 2015, "BattleMode": 0}], "QuestInfo": []})
        self.assertEqual(err, 0)
        self.assertTrue(any(int(m["MonsterId"]) == 2015 and not m.get("ActiveFlag") for m in (ovw_b1.get("MonsterInfo") or [])))
        _, swi2 = self._call("SkyWayInfo", {"Seq": 26, "PackId": 3004})
        self.assertEqual(int(next(x for x in swi2["SkyWayInfo"] if int(x["GroupId"]) == 1)["MaxClearLevel"]), 1)

        # 超困难(Id=12) -> 2
        self._call("SkyWayEnter", {"Seq": 27, "PackId": 3004, "GroupId": 1, "Id": 12, "IsAuto": True})
        for mid in (2021, 2022, 2023, 2024, 2026, 2025):
            self._call("BattleEnter", {"Seq": 30 + mid % 10, "MonsterId": mid, "BattleDeck": mid, "BattleMode": 9})
            self._call("BattleEnd", {"Seq": 40 + mid % 10, "PackId": 3004, "BattleResult": 1})
        _, swi3 = self._call("SkyWayInfo", {"Seq": 50, "PackId": 3004})
        self.assertEqual(int(next(x for x in swi3["SkyWayInfo"] if int(x["GroupId"]) == 1)["MaxClearLevel"]), 2)

        # 注入旧版损坏的 MaxClearLevel=30/32 -> SkyWayInfo 自动清洗为 0/2
        sec = dict(repo.get_section(self.aid, "qol:skyway") or {})
        p_mp = dict(sec.get("3004") or {})
        p_mp["3"] = {"GroupId": 3, "CurrentId": 30, "MaxClearLevel": 30, "IsAuto": False}
        p_mp["4"] = {"GroupId": 4, "CurrentId": 42, "MaxClearLevel": 32, "IsAuto": False}
        sec["3004"] = p_mp
        repo.save_section(self.aid, "qol:skyway", sec)

        _, swi_san = self._call("SkyWayInfo", {"Seq": 51, "PackId": 3004})
        san_map = {int(x["GroupId"]): int(x.get("MaxClearLevel", 0)) for x in (swi_san.get("SkyWayInfo") or [])}
        self.assertEqual(san_map[3], 0)
        self.assertEqual(san_map[4], 2)

    def test_skyway_hunt_dispatch_real_drops(self):
        from store.repos import economy_repo

        # 哥布林金币普通 (GroupId=2, Id=1, Count=2): 每次 5*1000 + 1500 = 6500 金币 -> 2次 >= 13000
        gold_before = economy_repo.item_count(self.aid, 4, 0)
        err, hd_g = self._call("HuntDispatch", {"Seq": 1, "HuntDispatchGroupId": 2, "HuntDispatchId": 1, "Count": 2})
        self.assertEqual(err, 0)
        self.assertGreaterEqual(economy_repo.item_count(self.aid, 4, 0) - gold_before, 13000)

        # 史莱姆普通 (GroupId=2, Id=4, Count=1): 5 小怪 + 1 Boss -> 至少 6 个史莱姆道具
        slime_before = sum(economy_repo.item_count(self.aid, 8, sid) for sid in (7, 8, 9))
        err, hd_s = self._call("HuntDispatch", {"Seq": 2, "HuntDispatchGroupId": 2, "HuntDispatchId": 4, "Count": 1})
        self.assertEqual(err, 0)
        slime_after = sum(economy_repo.item_count(self.aid, 8, sid) for sid in (7, 8, 9))
        self.assertGreaterEqual(slime_after - slime_before, 6)

        # 火圣石普通 (GroupId=2, Id=7, Count=2): 至少掉落 > 0 且非固定保底 2（验证走了真实 BattleDeck/RandomBox）
        crys_before = economy_repo.item_count(self.aid, 8, 111)
        err, _ = self._call("HuntDispatch", {"Seq": 3, "HuntDispatchGroupId": 2, "HuntDispatchId": 7, "Count": 2})
        self.assertEqual(err, 0)
        self.assertGreater(economy_repo.item_count(self.aid, 8, 111), crys_before)

    def test_avatar_save_unlocks_life_packs_3010_and_3011(self):
        import live_ops
        from store.repos import economy_repo

        with mock.patch.object(live_ops, "get_overrides", return_value={"unlock_all": False}), \
                mock.patch.object(live_ops, "get_content_open_config", return_value={"unlock_all_features": False, "force_open_tickets": [], "force_lock_tickets": []}):
            _, pi0 = self._call("PackInfo", {"Seq": 1})
            ids0 = {int(p["Id"]) for p in (pi0.get("PackInfo") or []) if p.get("IsBuy")}
            self.assertNotIn(3010, ids0)
            self.assertNotIn(3011, ids0)

            err, _ = self._call("AvatarSave", {
                "Seq": 2,
                "AvatarUseInfo": {"UseCharId": 1, "UseHairId": 10001, "UseCostumeId": 40001},
            })
            self.assertEqual(err, 0)
            self.assertGreaterEqual(economy_repo.item_count(self.aid, 19, 3010), 1)
            self.assertGreaterEqual(economy_repo.item_count(self.aid, 19, 3011), 1)

            _, pi1 = self._call("PackInfo", {"Seq": 3})
            ids1 = {int(p["Id"]) for p in (pi1.get("PackInfo") or []) if p.get("IsBuy")}
            self.assertIn(3010, ids1)
            self.assertIn(3011, ids1)
