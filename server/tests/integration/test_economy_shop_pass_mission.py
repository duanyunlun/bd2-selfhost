# -*- coding: utf-8 -*-
"""阶段 3 复现测试：经济原子性、商店限购/定价、通行证域服务、任务周期与统一时钟。"""
from __future__ import annotations

from unittest import mock

import live_ops
from tests.fixtures.sandbox import IsolatedTestCase


class TestEconomyShopPassMission(IsolatedTestCase):
    def _set_overrides(self, *, shop_free: bool = False, free_premium: bool = False) -> None:
        live_ops.save_overrides({"shop_free": shop_free})
        live_ops.save_pass_config({
            "active_ids": [48],
            "free_premium": free_premium,
        })

    def test_cash_shop_buy_validates_box_before_charge_and_keeps_direct_box_as_item(self):
        import gamedata
        from domain import economy as economy_dom
        from store.repos import account_repo, economy_repo

        slot = self.env.seed_fresh_account("点数商店")
        aid = int(slot["id"])
        self._set_overrides(shop_free=False)
        economy_dom.grant_rewards(aid, [{"Type": 3, "Id": 0, "Count": 5000}], source="test_seed")

        # 1) 缺失商品不得静默成功
        with self.assertRaises(ValueError):
            economy_dom.cash_shop_buy(aid, 999999, [{"ProductId": 999999, "BuyCount": 1}])

        # 2) 非法购买数量 <= 0 不得强行按 1 扣款发奖
        with self.assertRaises(ValueError):
            economy_dom.cash_shop_buy(aid, 400001, [{"ProductId": 1, "BuyCount": 0}])

        # 3) 随机箱配置/奖励组缺失时不得扣掉玩家货币！
        before_gem = account_repo.get_profile(aid)["free_jewelry"]
        with mock.patch.object(gamedata, "is_direct_random_box", return_value=False), \
             mock.patch.object(gamedata, "open_random_box", return_value=[]):
            with self.assertRaises(ValueError):
                economy_dom.cash_shop_buy(aid, 310001, [{"ProductId": 182, "BuyCount": 1}])
        after_gem = account_repo.get_profile(aid)["free_jewelry"]
        self.assertEqual(after_gem, before_gem, "RandomBox 无奖励却错误扣款！")

        # 4) 商店打包壳 (GroupId=400001, Id=1, RandomboxId=400008, PriceCount=170) 自动拆包直发 Type=24，不留 Type=9 壳在背包；
        #    真正可堆叠实物随机箱 (StackCount>0，如 225006) 则保留为 Type=9 入包而非强开
        before_pvp_stack = int((account_repo.get_profile(aid).get("extra_user") or {}).get("PvpTicketStack") or 0)
        bundle = economy_dom.cash_shop_buy(aid, 400001, [{"ProductId": 1, "BuyCount": 2}])
        self.assertEqual(account_repo.get_profile(aid)["free_jewelry"], before_gem - 340)
        self.assertEqual(economy_repo.item_count(aid, 9, 400008), 0, "商店打包壳 400008 不应作为 Type=9 遗留背包")
        after_pvp_stack = int((account_repo.get_profile(aid).get("extra_user") or {}).get("PvpTicketStack") or 0)
        self.assertEqual(after_pvp_stack, before_pvp_stack + 80)
        self.assertTrue(any(int(x.get("Type") or 0) == 24 and int(x.get("Count") or 0) == 80 for x in (bundle.get("ItemInfo") or [])))

        economy_dom.grant_rewards(aid, [{"Type": 9, "Id": 225006, "Count": 2}], source="direct_box_test")
        self.assertEqual(economy_repo.item_count(aid, 9, 225006), 2, "DirectRandomBox 被强开，未以 Type=9 存入背包！")

    def test_equip_smelting_rolls_back_first_material_when_second_lacks(self):
        from domain import economy as economy_dom
        from store.repos import account_repo, economy_repo

        slot = self.env.seed_fresh_account("精炼原子")
        aid = int(slot["id"])
        # 发放 1 件 1 级装备(Id=10010, Grade=1) + 100 金币，但不发精炼粉(Type=8, Id=10)
        b = economy_dom.grant_rewards(aid, [{"Type": 10, "Id": 10010, "Count": 1}, {"Type": 4, "Id": 0, "Count": 100}], source="test_equip")
        eq_inven = int(b["EquipInfo"][0]["InvenIndex"])
        gold_before = int(account_repo.get_profile(aid)["gold"])
        self.assertEqual(economy_repo.item_count(aid, 8, 10), 0)

        res = economy_dom.equip_smelting(aid, eq_inven, max_tries=1)
        self.assertEqual(int(res["ResultType"]), 4)
        self.assertEqual(int(account_repo.get_profile(aid)["gold"]), gold_before, "equip_smelting 第 2 材料不足时吞掉了第 1 材料(金币)！")

    def test_shop_buy_limit_persisted_in_shop_info_and_shop_sell_requires_stock(self):
        import projectors
        from domain import economy as economy_dom
        from store.repos import account_repo, economy_repo

        slot = self.env.seed_fresh_account("商店限购")
        aid = int(slot["id"])
        self._set_overrides(shop_free=False)
        gold_before = int(account_repo.get_profile(aid)["gold"])
        economy_dom.grant_rewards(aid, [{"Type": 4, "Id": 0, "Count": 10000}], source="shop_gold")

        # 1) 购买限购商品 ShopId=1, ProductId=2 (PriceCount=27, BuyMaxCount=400)，伪造 Rate=1 不应按 1% 打折
        economy_dom.shop_buy(aid, [{"ShopId": 1, "ItemInfo": [{"Id": 2, "ItemCount": 10, "Rate": 1}]}])
        self.assertEqual(account_repo.get_profile(aid)["gold"], gold_before + 10000 - 270, "shop_buy 信任了客户端伪造 Rate！")

        # 2) 重新查询 ShopInfo，BuyCount 必须回读为 10（绝非固定 0）
        sinfo = projectors.project_shop_info(aid)
        shop1 = next(s for s in sinfo["ShopInfo"] if int(s["ShopId"]) == 1)
        prod2 = next(p for p in shop1["ProductInfo"] if int(p["Id"]) == 2)
        self.assertEqual(int(prod2["BuyCount"]), 10, "ShopInfo 回读 BuyCount 固定为 0，未持久化限购！")

        # 3) 超出 BuyMaxCount=400 必须报错拒买
        with self.assertRaises(ValueError):
            economy_dom.shop_buy(aid, [{"ShopId": 1, "ItemInfo": [{"Id": 2, "ItemCount": 395}]}])

        # 4) shop_sell 不存在/未持有物品必须拒卖，不能无中生有刷金币
        with self.assertRaises(ValueError):
            economy_dom.shop_sell(aid, 1, [{"InvenIndex": 999999999, "Id": 1, "ItemCount": 5}])

    def test_grant_item_admin_syncs_currencies_and_storage_keys_roundtrip(self):
        from domain import economy as economy_dom
        from store.repos import account_repo, economy_repo

        slot = self.env.seed_fresh_account("资产与仓库")
        aid = int(slot["id"])

        gold_0 = int(account_repo.get_profile(aid)["gold"])
        # 1) grant_item_admin 发放 paid jewelry(2), free(3), gold(4), mileage(20) 必须直接同步 account_profile 且不写负值
        economy_dom.grant_item_admin(aid, 0, 100, 2)
        economy_dom.grant_item_admin(aid, 0, 200, 3)
        economy_dom.grant_item_admin(aid, 0, 300, 4)
        economy_dom.grant_item_admin(aid, 0, 40, 20)
        prof = account_repo.get_profile(aid)
        self.assertEqual(int(prof["jewelry"]), 100, "grant_item_admin(Type=2) 未同步 account_profile.jewelry！")
        self.assertEqual(int(prof["free_jewelry"]), 200)
        self.assertEqual(int(prof["gold"]), gold_0 + 300)
        self.assertEqual(int(prof["mileage"]), 40, "grant_item_admin(Type=20) 未同步 account_profile.mileage！")
        with self.assertRaises(ValueError):
            economy_dom.grant_item_admin(aid, 0, -50, 4)

        # 2) item_storage_put -> item_storage_update -> item_storage_out 往返不冲突不丢物
        economy_dom.grant_rewards(aid, [{"Type": 8, "Id": 10, "Count": 5}], source="storage_mat")
        it = next(x for x in economy_repo.list_items(aid) if int(x["Type"]) == 8 and int(x["Id"]) == 10)
        stored = economy_dom.item_storage_put(aid, {"InvenIndex": int(it["InvenIndex"]), "Count": 5})
        economy_dom.item_storage_update(aid, stored)
        # 再 put 同一道具 2 个，必须合并计数而不是在 storage 中分裂两份 key
        economy_dom.grant_rewards(aid, [{"Type": 8, "Id": 10, "Count": 2}], source="storage_mat2")
        it2 = next(x for x in economy_repo.list_items(aid) if int(x["Type"]) == 8 and int(x["Id"]) == 10)
        economy_dom.item_storage_put(aid, {"InvenIndex": int(it2["InvenIndex"]), "Count": 2})
        all_stored = [x for x in economy_dom.list_item_storage(aid) if int(x["Type"]) == 8 and int(x["Id"]) == 10]
        self.assertEqual(len(all_stored), 1, "item_storage_update 与 item_storage_put 键格式冲突导致同物品分裂！")
        self.assertEqual(int(all_stored[0]["Count"]), 7)

    def test_mission_section_reward_respects_group_type_activity_and_period_reset(self):
        from domain import clock as clock_dom
        from domain import events_daily as ed_dom
        from domain import mission_battle as mb_dom
        from store.repos import mail_mission_repo

        slot = self.env.seed_fresh_account("任务阶段")
        aid = int(slot["id"])

        # 活跃度为 0 时领每日(group_type=0)阶段奖必须什么都不发
        empty_rw = mb_dom.claim_mission_section_reward(aid, 0, True, 0)
        self.assertEqual(empty_rw, {}, "未完成任何任务却白领了全套阶段奖励！")

        # 完成 1 个 group_type=0 的日常任务后，仅可领 group_type=0 SectionValue<=1 的 101 阶段（不能串领周常 201）
        mail_mission_repo.mark_mission_complete(aid, 1, 101, 0)
        rw1 = mb_dom.claim_mission_section_reward(aid, 0, True, 0)
        self.assertTrue(len(rw1.get("ItemInfo") or []) == 1, f"每日 1 活跃度领奖异常: {rw1}")
        # 不能用 group_type=0 顺便把 group_type=1 的奖励领了
        self.assertEqual(mb_dom.claim_mission_section_reward(aid, 1, True, 0), {}, "group_type=0 误领了周常或虚空发奖！")

        # 跨日刷新后，前一天日常任务重置且今日仍可再领阶段奖（不被 grant_once 永久锁死）
        day2_ms = clock_dom.next_daily_ms() + 1000
        with mock.patch("domain.clock.now_ms", return_value=day2_ms):
            ed_dom.ensure_daily_reset(aid)
            missions_day2 = mail_mission_repo.list_missions(aid)
            m101 = next(m for m in missions_day2 if int(m["GroupId"]) == 1 and int(m["Id"]) == 101)
            self.assertFalse(m101["IsComplete"], "跨日未重置日常 player_mission！")
            mail_mission_repo.mark_mission_complete(aid, 1, 101, 0)
            rw2 = mb_dom.claim_mission_section_reward(aid, 0, True, 0)
            self.assertTrue(bool(rw2.get("ItemInfo")), "grant_once 永久锁死了跨日任务阶段奖励！")

    def test_pass_service_validates_config_type_and_reward_gates(self):
        import context
        import dispatch
        from domain import economy as economy_dom

        slot = self.env.seed_fresh_account("通行证")
        aid = int(slot["id"])
        owner = int(slot["owner_index"])
        key = str(slot["user_key"])
        self._set_overrides(shop_free=False, free_premium=False)

        # 1) 不存在的 PassId=999999 购买不得激活高级并返成功
        req_bad = self.env.make_request("PassBuy", key, {"PassId": 999999, "PassBuyType": 1}, account_id=aid, owner_index=owner)
        with context.use_context(req_bad.ctx):
            resp_bad = dispatch.handle("PassBuy", req_bad)
        env_bad, _ = self.env.decode_response("PassBuy", key, resp_bad)
        self.assertNotEqual(env_bad.get("errorType"), 0, "PassBuy 缺失配置竟然返回成功并激活！")

        # 2) 未买高级前，领 PassId=48 高级奖励(RewardType=1)必须被拒绝
        req_prem = self.env.make_request("PassReward", key, {"IsAll": False, "PassId": 48, "Id": 1, "RewardType": 1}, account_id=aid, owner_index=owner)
        with context.use_context(req_prem.ctx):
            resp_prem = dispatch.handle("PassReward", req_prem)
        env_prem, _ = self.env.decode_response("PassReward", key, resp_prem)
        self.assertNotEqual(env_prem.get("errorType"), 0, "未买高级通行证竟然领取了高级奖励！")

        # 3) PassBuyType=0 是购等级，不应激活 ActivePremium1；余额足时 PassBuyType=1 激活高级
        economy_dom.grant_rewards(aid, [{"Type": 3, "Id": 0, "Count": 5000}], source="pass_gem")
        req_lv = self.env.make_request("PassBuy", key, {"PassId": 48, "PassBuyType": 0}, account_id=aid, owner_index=owner)
        with context.use_context(req_lv.ctx):
            dispatch.handle("PassBuy", req_lv)
        req_info = self.env.make_request("PassInfo", key, account_id=aid, owner_index=owner)
        with context.use_context(req_info.ctx):
            _, pinfo = self.env.decode_response("PassInfo", key, dispatch.handle("PassInfo", req_info))
        p48 = next(x for x in pinfo["PassInfo"] if int(x["Id"]) == 48)
        self.assertFalse(bool(p48.get("ActivePremium1")), "PassBuyType=0 不应激活高级通行证！")

        req_buy = self.env.make_request("PassBuy", key, {"PassId": 48, "PassBuyType": 1}, account_id=aid, owner_index=owner)
        with context.use_context(req_buy.ctx):
            dispatch.handle("PassBuy", req_buy)
        with context.use_context(req_info.ctx):
            _, pinfo2 = self.env.decode_response("PassInfo", key, dispatch.handle("PassInfo", req_info))
        p48_2 = next(x for x in pinfo2["PassInfo"] if int(x["Id"]) == 48)
        self.assertTrue(p48_2["ActivePremium1"])

    def test_qol_and_event_exchange_reject_insufficient_or_empty_pool(self):
        import gamedata
        from domain import economy as economy_dom
        from domain import events_daily as ed_dom
        from domain import singleplayer_qol as qol_dom
        from store.repos import account_repo, roster_repo

        slot = self.env.seed_fresh_account("防白嫖")
        aid = int(slot["id"])
        cos = roster_repo.list_costumes(aid)[0]
        cos_inven = int(cos["InvenIndex"])
        lv_before = int(cos.get("Level") or 0)

        # 材料不足时 costume_all_rounder_upgrade / costume_burst / equip_rank_upgrade_buy 不得吞 ValueError 白嫖
        with self.assertRaises(ValueError):
            qol_dom.costume_all_rounder_upgrade(aid, cos_inven, [{"Type": 8, "Id": 99999, "Count": 5}])
        self.assertEqual(int(roster_repo.get_costume(aid, cos_inven).get("Level") or 0), lv_before)

        # event_exchange_reward 兑换池为空时不扣货币
        economy_dom.grant_rewards(aid, [{"Type": 3, "Id": 0, "Count": 500}], source="ex_gem")
        gem_before = account_repo.get_profile(aid)["free_jewelry"]
        with mock.patch.object(gamedata, "event_exchange_page_rows", return_value=[]):
            with self.assertRaises(ValueError):
                ed_dom.event_exchange_reward(aid, 1, 1, use_items=[{"Type": 3, "Id": 0, "Count": 100}])
        self.assertEqual(account_repo.get_profile(aid)["free_jewelry"], gem_before, "活动兑换池空却扣了玩家货币！")
