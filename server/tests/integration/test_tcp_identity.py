# -*- coding: utf-8 -*-
"""阶段 1.3 复现测试：tcp_gateway 必须区分 owner_index 与 account_id，且不得因 FK 崩溃断线。"""
from __future__ import annotations

import asyncio
import unittest

from tests.fixtures.sandbox import IsolatedTestCase


class _FakeWriter:
    def __init__(self):
        self.sent: list[bytes] = []
        self.closed = False

    def write(self, data: bytes) -> None:
        self.sent.append(data)

    async def drain(self) -> None:
        return None

    def is_closing(self) -> bool:
        return self.closed

    def close(self) -> None:
        self.closed = True

    async def wait_closed(self) -> None:
        return None


class TestTcpIdentity(IsolatedTestCase):
    def test_tcp_gateway_maps_owner_index_to_account_id_for_chat_and_guild(self):
        import tcp_gateway
        from domain import guild as guild_dom
        from store.repos import account_repo, multiplayer_repo

        slot = self.env.seed_fresh_account("TCP身份测试")
        aid = int(slot["id"])
        owner = int(slot["owner_index"])
        self.assertNotEqual(aid, owner, "测试前提：account_id 与 owner_index 不相等")

        account_repo.upsert_profile(aid, {
            **account_repo.get_profile(aid),
            "portrait_costume_id": 64701,
            "title_id": 88,
        })
        g = guild_dom.guild_create(aid, "TcpGuild", 1, "#FFFFFF", "hi", 0)["GuildInfo"]["GuildBaseInfo"]
        gid = int(g["Id"])

        gw = tcp_gateway.RealtimeGateway()
        writer = _FakeWriter()
        sess = tcp_gateway.GatewaySession(writer=writer, peer_ip="127.0.0.1", peer_port=12345)

        # 触发 CSChatSettingUpdateRequest：经真实 wire decode/encode 路径，确保不会因误传 owner_index 给 account_id 外键表而失败
        hdr = {"OwnerIndex": owner, "UserInfo": {"OwnerIndex": owner}}
        mid = tcp_gateway.msg_id("CSChatSettingUpdateRequest")
        payload = tcp_gateway.encode_tcp_msg(
            "CSChatSettingUpdateRequest",
            {"Header": hdr, "AutoTranslateFlag": 1, "GlobalChatFlag": 0, "VisualFlag": 1},
        )
        asyncio.run(gw._dispatch_tcp(
            sess,
            mid,
            seq=1,
            header_owner=owner,
            payload=payload,
        ))
        self.assertEqual(sess.account_id, aid)
        self.assertEqual(sess.guild_id, gid, "tcp_gateway 未能按 account_id 识别玩家公会")
        self.assertEqual(int(sess.user_info.get("PortraitCostumeId") or 0), 64701)
        self.assertEqual(int(sess.user_info.get("TitleId") or 0), 88)
        st = multiplayer_repo.ensure_chat_state(aid)
        self.assertEqual(int(st["auto_translate"]), 1)
        self.assertEqual(int(st["global_chat"]), 0)
        self.assertEqual(len(writer.sent), 1, "CSChatSettingUpdateRequest 未返回响应（可能异常崩溃）")

        # 切房应退出旧房
        asyncio.run(gw._dispatch_msg(
            sess,
            "CSCreateRoomRequest",
            {"Header": hdr, "RoomCode": "ROOM_A"},
            seq=2,
            header_owner=owner,
        ))
        asyncio.run(gw._dispatch_msg(
            sess,
            "CSCreateRoomRequest",
            {"Header": hdr, "RoomCode": "ROOM_B"},
            seq=3,
            header_owner=owner,
        ))
        self.assertNotIn("ROOM_A", gw.rooms)
        self.assertIn("ROOM_B", gw.rooms)
        self.assertEqual(sess.room_code, "ROOM_B")


if __name__ == "__main__":
    unittest.main()
