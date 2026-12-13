# -*- coding: utf-8 -*-
"""阶段 2 复现测试：建档/克隆/重置/删档原子性、联机表清理、auth_user FK 防护与 new_account 保护锁。"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from unittest import mock

from tests.fixtures.sandbox import IsolatedTestCase


class TestSlotLifecycleAtomicity(IsolatedTestCase):
    def test_create_and_clone_rollback_account_row_on_mid_failure(self):
        from domain import slots
        from store.repos import account_repo

        base = self.env.seed_fresh_account("母档", activate=True)
        before_cnt = account_repo.count_accounts()

        # 1) create_fresh_slot 中途 seed_fresh_slot 失败不得留空壳 account
        with mock.patch.object(slots, "seed_fresh_slot", side_effect=RuntimeError("seed boom")):
            with self.assertRaises(RuntimeError):
                slots.create_fresh_slot("半成品新档")
        self.assertEqual(account_repo.count_accounts(), before_cnt, "create_fresh_slot 失败留下了空壳损坏存档！")

        # 2) create_peer_account 中途 seed_fresh_slot 失败不得留空壳 account
        with mock.patch.object(slots, "seed_fresh_slot", side_effect=RuntimeError("peer seed boom")):
            with self.assertRaises(RuntimeError):
                slots.create_peer_account("multi:broken_peer", user_id="BrokenPeer")
        self.assertEqual(account_repo.count_accounts(), before_cnt, "create_peer_account 失败留下了空壳存档！")

        # 3) clone_slot 中途 clone_account_data 失败不得留空壳目标档
        with mock.patch.object(account_repo, "clone_account_data", side_effect=RuntimeError("clone boom")):
            with self.assertRaises(RuntimeError):
                slots.clone_slot(int(base["id"]), "失败克隆档")
        self.assertEqual(account_repo.count_accounts(), before_cnt, "clone_slot 失败留下了空壳目标存档！")

    def test_clone_rewrites_room_info_and_reset_clears_multiplayer_and_guild(self):
        from domain import guild as guild_dom
        from domain import slots
        from domain import social_multiplayer as sm_dom
        from store.repos import account_repo, multiplayer_repo

        main = self.env.seed_fresh_account("主体", activate=True)
        mate = self.env.seed_fresh_account("公会友", activate=False)
        aid = int(main["id"])
        mate_id = int(mate["id"])

        # 让 main 建公会（任会长）且拥有好友关系
        g = guild_dom.guild_create(aid, "AtomGuild", 1, "#FFFFFF", "hi", 0)["GuildInfo"]["GuildBaseInfo"]
        gid = int(g["Id"])
        guild_dom.guild_join(mate_id, gid)
        sm_dom.friend_send(aid, int(mate["owner_index"]))

        # 克隆：应重写 account_profile.extra_contents.RoomInfo，且不带走原档好友/公会（目标 owner 仍独立）
        cloned = slots.clone_slot(aid, "干净副本")
        cid = int(cloned["id"])
        cprof = account_repo.get_profile(cid)
        room = (cprof.get("extra_contents") or {}).get("RoomInfo") or {}
        self.assertEqual(int(room.get("OwnerIndex") or 0), int(cloned["owner_index"]), "克隆档 RoomInfo.OwnerIndex 未重写！")
        self.assertEqual(str(room.get("UserId") or ""), str(cloned["user_id"]), "克隆档 RoomInfo.UserId 未重写！")

        # 解锁后重置 main：必须离会（会长平滑移交给 mate，不留已删除/空心会长）、清好友关系、清联机表
        slots.set_protected(aid, False)
        slots.reset_slot(aid)
        g_after, m_after = multiplayer_repo.get_member_guild(aid)
        self.assertIsNone(m_after, "reset_slot 后仍残留公会成员记录！")
        g_info = multiplayer_repo.get_guild(gid)
        self.assertIsNotNone(g_info)
        self.assertEqual(int(g_info["leader_account_id"]), mate_id, "重置前任会长未把公会移交给剩余成员！")
        self.assertEqual(multiplayer_repo.list_friend_ids(aid, "pending"), [], "reset_slot 漏清好友申请！")
        self.assertEqual(multiplayer_repo.list_friend_ids(aid, "accepted"), [], "reset_slot 漏清好友关系！")

    def test_delete_slot_blocks_auth_bound_save_and_leaves_guild(self):
        from domain import auth_accounts as auth_dom
        from domain import guild as guild_dom
        from domain import slots
        from store.repos import auth_repo, multiplayer_repo

        main = self.env.seed_fresh_account("Admin档", activate=True)
        u = auth_dom.register_user("delguard", "pass12345")
        u_aid = int(u["account_id"])
        u_id = int(u["id"])

        # 试图在无 auth_user_id 鉴权检查或误删用户主绑档时，绝不能 CASCADE 误删 auth_user
        slots.set_protected(u_aid, False)
        with self.assertRaises(ValueError):
            slots.delete_slot(u_aid)
        self.assertIsNotNone(auth_repo.get_by_id(u_id), "delete_slot 误触发 CASCADE 删除了 auth_user！")

        # 新建第二槽位并加入公会，删掉该槽位时应优雅离会不留孤立公会
        extra = slots.create_fresh_slot("待删副档", auth_user_id=u_id)
        eid = int(extra["id"])
        g = guild_dom.guild_create(eid, "TempGuild", 1, "#FFFFFF", "", 0)["GuildInfo"]["GuildBaseInfo"]
        gid = int(g["Id"])
        slots.delete_slot(eid, auth_user_id=u_id, active_account_id=u_aid)
        self.assertIsNone(multiplayer_repo.get_guild(gid), "删档前未离会，留下了僵尸公会！")

    def test_new_account_cli_respects_is_protected_without_force(self):
        import store
        from domain import slots
        slot = self.env.seed_fresh_account("受保护主力", activate=True)
        slots.set_protected(int(slot["id"]), True)
        store.get_conn().commit()
        script = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "tools", "new_account.py")
        proc = subprocess.run(
            [sys.executable, script],
            env=dict(os.environ),
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(proc.returncode, 0, "new_account.py 在无 --force 时竟然覆盖了 is_protected=1 的主档！")
