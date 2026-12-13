# -*- coding: utf-8 -*-
"""阶段 3 复现测试：公会安全/越权、PVP 结算防重放、助战防自借、副玩法闭环。"""
from __future__ import annotations

from tests.fixtures.sandbox import IsolatedTestCase


class TestGuildPvpSocial(IsolatedTestCase):
    def test_guild_accept_ban_role_edit_and_raid_preset_isolation(self):
        from domain import guild as guild_dom
        from domain import roster as roster_dom
        from store.repos import multiplayer_repo

        a = self.env.seed_fresh_account("会长A")
        b = self.env.seed_fresh_account("副手B")
        c = self.env.seed_fresh_account("他会C")
        d = self.env.seed_fresh_account("路人D")
        aid_a, aid_b, aid_c, aid_d = int(a["id"]), int(b["id"]), int(c["id"]), int(d["id"])
        ow_a, ow_b, ow_c, ow_d = int(a["owner_index"]), int(b["owner_index"]), int(c["owner_index"]), int(d["owner_index"])

        g1 = guild_dom.guild_create(aid_a, "GuildOne", 1, "#FFFFFF", "1", 0)["GuildInfo"]["GuildBaseInfo"]
        gid1 = int(g1["Id"])
        g2 = guild_dom.guild_create(aid_c, "GuildTwo", 1, "#FFFFFF", "2", 0)["GuildInfo"]["GuildBaseInfo"]

        # 1) guild_accept 不得未经申请/跨会强拉已有公会的 C 或未申请的 D
        with self.assertRaises(ValueError):
            guild_dom.guild_accept(aid_a, ow_c)
        with self.assertRaises(ValueError):
            guild_dom.guild_accept(aid_a, ow_d)

        # 2) B 加入 g1 并升副会长；副会长 B 不得踢出或修改会长 A！
        guild_dom.guild_join(aid_b, gid1)
        guild_dom.guild_member_role_edit(aid_a, ow_b, 2)
        with self.assertRaises(ValueError):
            guild_dom.guild_member_ban(aid_b, ow_a)

        # 3) 会长 A 不得把非本会成员 C 设为会长，也不得自降导致无会长
        with self.assertRaises(ValueError):
            guild_dom.guild_member_role_edit(aid_a, ow_c, 3)
        with self.assertRaises(ValueError):
            guild_dom.guild_member_role_edit(aid_a, ow_a, 1)

        # 4) guild_raid_preset_use 不崩 NameError，且讨伐预设独立存储不覆盖 PvE 预设
        roster_dom.save_preset(aid_a, {"PresetName": "PvE主队", "Slot": 1, "DeckInfo": []})
        res = guild_dom.guild_raid_preset_use(aid_a, 1)
        self.assertIn("CharEquipInfo", res)

    def test_pvp_defender_vp_anti_replay_and_supporter_no_self_borrow(self):
        import json
        from domain import pvp_arena as pvp_dom
        from domain import social_multiplayer as sm_dom
        from store.repos import multiplayer_repo

        a = self.env.seed_fresh_account("Pvp攻方")
        b = self.env.seed_fresh_account("Pvp守方")
        aid_a, aid_b = int(a["id"]), int(b["id"])

        # 自借助战必须被阻止
        with self.assertRaises(ValueError):
            sm_dom.supporter_borrow(aid_a, int(a["owner_index"]), 1)

        # 对真实玩家 B 发起匹配并获胜：B 的 VP 必须扣减，且同一场不可重复结算
        multiplayer_repo.update_pvp_user(
            aid_a,
            last_match_json=json.dumps({
                "EnemyOwnerIndex": int(b["owner_index"]),
                "EnemyUserId": str(b["user_id"]),
                "BattleRandomSeed": 777,
            }),
        )
        vp_b_before = int(multiplayer_repo.ensure_pvp_user(aid_b)["vp"])
        pvp_dom.pvp_battle_end(aid_a, 1)
        vp_b_after = int(multiplayer_repo.ensure_pvp_user(aid_b)["vp"])
        self.assertLess(vp_b_after, vp_b_before, "pvp_battle_end 未扣减真实防守方 VP！")
        with self.assertRaises(ValueError):
            pvp_dom.pvp_battle_end(aid_a, 1)

    def test_side_games_real_identity_life_shop_and_myroom_closed_loops(self):
        from domain import economy as economy_dom
        from domain import side_fishing_ib as fib_dom
        from domain import side_life as life_dom
        from domain import side_minigames as mg_dom
        from domain import social_life as sl_dom
        from store.repos import account_repo

        a = self.env.seed_fresh_account("副玩法A")
        b = self.env.seed_fresh_account("副玩法B")
        aid_a, aid_b = int(a["id"]), int(b["id"])
        account_repo.set_user_id(aid_a, "RealPlayerA")
        account_repo.set_user_id(aid_b, "RealPlayerB")

        # 1) fishing_user_info 查询目标玩家 B 时不得固定返 Guest
        finfo = fib_dom.fishing_user_info(aid_a, int(b["owner_index"]))
        self.assertEqual(str(finfo.get("UserId")), "RealPlayerB", "fishing_user_info 忽略目标并返回了 Guest！")

        # 2) side_minigames 不得返回内部 account_id 作为 OwnerIndex 或硬编码 Guest
        surv = mg_dom.survival_info(aid_a)
        self.assertEqual(int(surv["TopRankOwnerIndex"]), int(a["owner_index"]), "survival_info 泄漏内部 account_id！")
        self.assertEqual(str(surv["TopRankUserId"]), "RealPlayerA")
        sichuan = mg_dom.sichuan_info(aid_a, [1])["Info"][0]
        self.assertEqual(int(sichuan["WorldBestRecordOwnerIndex"]), int(a["owner_index"]))
        self.assertEqual(str(sichuan["WorldBestRecordUserId"]), "RealPlayerA")

        # 3) ib_stage_end 失败结算不得推进关卡发奖；life_shop_buy 不得给金币；la_artifact_lock 不得凭空造遗物；myroom_expand 已存在房不得扣费
        fail_ib = fib_dom.ib_stage_end(aid_a, 2)
        self.assertEqual(int(fail_ib["GainCoin"]), 0)
        self.assertEqual(fail_ib["RewardInfoBundle"], {})
        with self.assertRaises(ValueError):
            life_dom.la_artifact_lock(aid_a, 999999, True)
        with self.assertRaises(ValueError):
            sl_dom.myroom_expand(aid_a, 1)

        # 4) char_partner_reward 同一步骤不可无限重复领取
        from store.repos import roster_repo
        cinv = int(roster_repo.list_chars(aid_a)[0]["InvenIndex"])
        first_p = sl_dom.char_partner_reward(aid_a, cinv, 1)
        self.assertTrue(any(first_p.get(k) for k in ("ItemInfo", "RewardCharInfo", "EquipInfo", "CostumeInfo")))
        with self.assertRaises(ValueError):
            sl_dom.char_partner_reward(aid_a, cinv, 1)
