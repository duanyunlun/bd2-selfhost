# -*- coding: utf-8 -*-
"""活动奖励、现金商店已购次数、登录签到/登录通行证与武器换装回归测试。"""
from __future__ import annotations

from unittest import mock

from tests.fixtures.sandbox import IsolatedTestCase


class TestRewardAndPurchaseFixes(IsolatedTestCase):
    def setUp(self):
        super().setUp()
        from routes import load_routes
        load_routes()
        self.aid = int(self.env.seed_fresh_account("RewardTester")["id"])

    def test_swapping_weapon_unequips_the_old_one(self):
        """武器的 SlotType 在导出表中省略（=0），直接换武器时旧武器也必须卸下。"""
        import gamedata
        from domain.economy import equipment
        from gamedata._core import _load_id_map, COMMON_TABLE_DIR
        import os
        from store.repos import economy_repo, roster_repo

        table = _load_id_map(os.path.join(COMMON_TABLE_DIR, "EquipmentTable.jsonl"))
        weapons = [i for i, r in table.items() if not int(r.get("SlotType") or 0)][:2]
        armor = next(i for i, r in table.items() if int(r.get("SlotType") or 0) == 1)
        char = int(roster_repo.list_chars(self.aid)[0]["InvenIndex"])
        for inven, eid in ((910001, weapons[0]), (910002, weapons[1]), (910003, armor)):
            economy_repo.upsert_equip(self.aid, {
                "InvenIndex": inven, "UseChar": 0, "BaseInfo": gamedata.ensure_equip_base({"Id": eid})})
        for inven in (910001, 910003, 910002):
            equipment.equip_use(self.aid, inven, char)
        worn = {i for i in (910001, 910002, 910003)
                if int(economy_repo.get_equip(self.aid, i).get("UseChar") or 0) == char}
        self.assertEqual(worn, {910002, 910003})

    def test_daily_event_mission_pays_again_next_day(self):
        """按日重置的活动任务，次日再次领取必须再次发奖，同一天内仍只发一次。"""
        from domain import clock, mission_battle
        from store.repos import economy_repo, mail_mission_repo

        keys = []
        real = economy_repo.grant_once

        def spy(aid, kind, rid, *a, **k):
            ok = real(aid, kind, rid, *a, **k)
            if str(kind).startswith("mission:2080"):
                keys.append(ok)
            return ok

        gid, mid = 2080, 20801  # 赛季通行证每日任务组（EventMissionType=1）
        for day in (20270101, 20270101, 20270102):
            mail_mission_repo.reset_mission_groups(self.aid, [gid])
            mail_mission_repo.upsert_mission(self.aid, gid, mid, 999, group_type=2, event_id=gid)
            with mock.patch.object(clock, "daily_key", return_value=day), \
                    mock.patch.object(economy_repo, "grant_once", side_effect=spy):
                mission_battle.claim_mission(self.aid, False, 2, gid, mid, gid)
        self.assertEqual(keys, [True, False, True])

    def test_cash_purchase_counts_only_current_period(self):
        import gamedata
        from domain.economy import shop
        from store.repos import economy_repo

        prod = gamedata.cash_product_row(310001, 569, 0)
        self.assertTrue(prod)
        key = shop._cash_limit_period_key(int(prod.get("PurchaseLimitType") or 0))
        economy_repo.add_shop_buy_count(self.aid, "cash", 310001, 569, key, 1)
        economy_repo.add_shop_buy_count(self.aid, "cash", 310001, 569, "p:old", 1)
        hits = [x for x in shop.cash_purchase_counts(self.aid) if (x["GroupId"], x["Id"]) == (310001, 569)]
        self.assertEqual([h["Count"] for h in hits], [1])

    def test_attendance_history_marks_every_day_reached(self):
        """EventRewardHistory 必须包含每个已到达的签到日，且重复登录不会重复发奖。"""
        from domain import events_daily
        from store.repos import mail_mission_repo

        first = events_daily.attendance_history(self.aid)
        self.assertTrue(first)
        for row in first:
            self.assertEqual(row["RewardId"], list(range(1, len(row["RewardId"]) + 1)))
            self.assertGreaterEqual(len(row["RewardId"]), 1)
        mails = len(mail_mission_repo.list_all_mails(self.aid))
        self.assertEqual(events_daily.attendance_history(self.aid), first)
        self.assertEqual(len(mail_mission_repo.list_all_mails(self.aid)), mails)
