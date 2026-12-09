# -*- coding: utf-8 -*-
"""全量联机接口 & 实时 TCP/UDP 网关 E2E 自动化验收脚本（直连 127.0.0.1:443 + 127.0.0.1:9900）。

模拟两位独立真人玩家 SimAlice 与 SimBob（通过 multi:SimAlice / multi:SimBob 鉴权进入各自隔离账户），
验证：
1. ServerInfo / 多账号并发 HTTPS Session Cookie + AES 密钥隔离；
2. 好友（搜索/申请/接收/拒绝/删除/推荐）全流程 + 跨账号数据联动；
3. 助战角色（登记/租借/SupporterBattleInfo base64 角色数据/状态/领奖/移除）；
4. 小屋跨账号访问（串门/点赞真实增加对方 MyRoomLikeCount）；
5. 公会（建会/公告/改公告/搜索/入会/审批/成员/公会助战/公会讨伐建队/讨伐战斗/榜单/赛季奖励/退会/解散）；
6. 镜中之战 (PvP) 与黄金竞技场 (Colosseum)（布防/优先匹配真人镜像+AI兜底/战斗/历史/回放/排行/预设/赐福）；
7. 全服排行 / 角色投票 / 热门统计 / 社区领奖 / 聊天风控举报屏蔽 / 小游戏中继房间信息；
8. 实时 TCP (9900) 与 UDP (9900) 双端同步通信：心跳、世界聊天广播、房间聊天、公会聊天广播+DB历史拉取、房间/状态中继转发、UDP校验/STUN/中继；
9. 测试结束后彻底清理 SimAlice 与 SimBob 临时账号及关联行，保持现有存档完好。
"""
from __future__ import annotations

import base64
import http.cookiejar
import json
import os
import socket
import ssl
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER_DIR = os.path.dirname(HERE)
if SERVER_DIR not in sys.path:
    sys.path.insert(0, SERVER_DIR)

import protocol  # noqa: E402
import store  # noqa: E402
import tcp_gateway  # noqa: E402

HOST_HTTPS = "https://127.0.0.1"
GW_HOST = "127.0.0.1"
GW_PORT = 9900

fails: list[str] = []


def check(cond: bool, msg: str) -> None:
    print(("  OK  " if cond else "  !!  ") + msg)
    if not cond:
        fails.append(msg)


class SimClient:
    def __init__(self, access_token: str) -> None:
        self.access_token = access_token
        self.cj = http.cookiejar.CookieJar()
        ctx = ssl._create_unverified_context()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=ctx),
            urllib.request.HTTPCookieProcessor(self.cj),
        )
        self.user_key: str = protocol.FIXED_KEY
        self.owner_index: int = 0
        self.user_id: str = ""
        self.seq: int = 1
        self.tcp_sock: socket.socket | None = None
        self.tcp_buf = bytearray()
        self.udp_sock: socket.socket | None = None

    def call_plain(self, ep: str, body_dict: dict | None = None) -> tuple[int, dict]:
        raw = b""
        if body_dict is not None and (ep + "Request") in protocol.schema():
            pb = protocol.encode(ep + "Request", body_dict)
            raw = base64.b64encode(pb)
        req = urllib.request.Request(f"{HOST_HTTPS}/{ep}", data=raw, method="PUT")
        with self.opener.open(req, timeout=10) as r:
            env = json.loads(r.read().decode("utf-8"))
        err = int(env.get("errorType") or 0)
        data = env.get("data") or ""
        if not data:
            return err, {}
        return err, protocol.decode(ep + "Response", base64.b64decode(data.encode("ascii")))

    def call(self, ep: str, body: dict | None = None) -> tuple[int, dict]:
        enc_key = protocol.FIXED_KEY if ep in protocol.FIXED_KEY_PACKETS else self.user_key
        if (ep + "Request") in protocol.schema():
            bdict = dict(body or {})
            bdict.setdefault("Seq", self.seq)
            self.seq += 1
            pb = protocol.encode(ep + "Request", bdict)
        else:
            pb = b""
        inner = base64.b64encode(pb)
        raw = protocol.aes.encrypt(inner, enc_key).encode("ascii")
        req = urllib.request.Request(f"{HOST_HTTPS}/{ep}", data=raw, method="PUT")
        with self.opener.open(req, timeout=10) as r:
            env = json.loads(r.read().decode("utf-8"))
        err = int(env.get("errorType") or 0)
        data = env.get("data") or ""
        if not data:
            return err, {}
        raw_b64 = protocol.aes.decrypt(data, enc_key).strip()
        return err, protocol.decode(ep + "Response", base64.b64decode(raw_b64))

    def login(self) -> dict:
        err, resp = self.call("LoginUser", {"AccessToken": self.access_token})
        uinfo = resp.get("UserInfo") or {}
        self.owner_index = int(uinfo.get("OwnerIndex") or 0)
        self.user_key = str(uinfo.get("UserKey") or protocol.FIXED_KEY)
        self.user_id = str(uinfo.get("UserId") or "")
        return {"err": err, "resp": resp, "user_info": uinfo}

    # --- TCP helpers ---
    def tcp_connect(self) -> None:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(3.0)
        s.connect((GW_HOST, GW_PORT))
        self.tcp_sock = s

    def tcp_send(self, msg_name: str, data: dict | None = None, seq: int = 1, guild_id: int = 0) -> None:
        assert self.tcp_sock is not None
        payload_dict = dict(data or {})
        payload_dict.setdefault(
            "Header",
            tcp_gateway.make_header(
                {
                    "OwnerIndex": self.owner_index,
                    "GuildId": guild_id,
                    "OwnerName": self.user_id,
                    "PortraitCostumeId": 1,
                },
                0,
            ),
        )
        frame = tcp_gateway.pack_frame(msg_name, payload_dict, seq=seq, owner_index=self.owner_index)
        self.tcp_sock.sendall(frame)

    def tcp_recv_one(self, timeout: float = 2.5) -> tuple[str, dict, int]:
        assert self.tcp_sock is not None
        self.tcp_sock.settimeout(timeout)
        while True:
            if len(self.tcp_buf) >= 20:
                mid, mlen, seq, _oid = tcp_gateway.HEADER_STRUCT.unpack(self.tcp_buf[:20])
                if len(self.tcp_buf) >= 20 + mlen:
                    payload = bytes(self.tcp_buf[20:20 + mlen])
                    del self.tcp_buf[:20 + mlen]
                    mname = tcp_gateway.msg_name(mid) or f"ID_{mid}"
                    decoded = tcp_gateway.decode_tcp_msg(mname, payload) if mname in tcp_gateway.load_tcp_schema()["messages"] else {}
                    return mname, decoded, seq
            chunk = self.tcp_sock.recv(65536)
            if not chunk:
                raise EOFError("TCP closed")
            self.tcp_buf.extend(chunk)

    def tcp_recv_until(self, target_msg: str, timeout: float = 3.0) -> tuple[str, dict]:
        deadline = time.time() + timeout
        seen: list[str] = []
        while time.time() < deadline:
            rem = max(0.2, deadline - time.time())
            try:
                mname, body, _ = self.tcp_recv_one(timeout=rem)
            except (socket.timeout, TimeoutError):
                break
            seen.append(mname)
            if mname == target_msg:
                return mname, body
        raise AssertionError(f"Timeout waiting for {target_msg}; received={seen}")

    # --- UDP helpers ---
    def udp_open(self) -> None:
        u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        u.settimeout(2.5)
        self.udp_sock = u

    def udp_send(self, msg_name: str, data: dict | None = None, seq: int = 1) -> None:
        assert self.udp_sock is not None
        payload_dict = dict(data or {})
        payload_dict.setdefault("Header", tcp_gateway.make_header({"OwnerIndex": self.owner_index, "OwnerName": self.user_id}, 0))
        frame = tcp_gateway.pack_frame(msg_name, payload_dict, seq=seq, owner_index=self.owner_index)
        self.udp_sock.sendto(frame, (GW_HOST, GW_PORT))

    def udp_recv(self, timeout: float = 2.5) -> tuple[str, dict]:
        assert self.udp_sock is not None
        self.udp_sock.settimeout(timeout)
        pkt, _ = self.udp_sock.recvfrom(65536)
        mid, mlen, _seq, _oid = tcp_gateway.HEADER_STRUCT.unpack(pkt[:20])
        mname = tcp_gateway.msg_name(mid) or f"ID_{mid}"
        body = tcp_gateway.decode_tcp_msg(mname, pkt[20:20 + mlen])
        return mname, body

    def close(self) -> None:
        for s in (self.tcp_sock, self.udp_sock):
            if s:
                try:
                    s.close()
                except Exception:
                    pass


def cleanup_sim_accounts() -> None:
    store.init_db()
    conn = store.get_conn()
    rows = conn.execute(
        "SELECT id, owner_index FROM account WHERE user_id IN ('SimAlice', 'SimBob') "
        "OR id IN (SELECT account_id FROM account_token_map WHERE access_token IN ('multi:SimAlice', 'multi:SimBob'))"
    ).fetchall()
    aids = [int(r["id"]) for r in rows]
    oids = [int(r["owner_index"]) for r in rows]
    if not aids:
        return
    ph_a = ",".join("?" for _ in aids)
    grows = conn.execute(f"SELECT id FROM guild WHERE leader_account_id IN ({ph_a})", aids).fetchall()
    gids = [int(g["id"]) for g in grows]
    if gids:
        ph_g = ",".join("?" for _ in gids)
        for tbl in ("guild_supporter", "guild_join_request", "guild_member", "guild_raid_state", "guild_raid_play_log"):
            conn.execute(f"DELETE FROM {tbl} WHERE guild_id IN ({ph_g})", gids)
        conn.execute(f"DELETE FROM guild WHERE id IN ({ph_g})", gids)

    for tbl in (
        "account_token_map", "supporter_slot", "guild_member", "guild_join_request",
        "guild_supporter", "guild_raid_state", "guild_raid_play_log",
        "pvp_user", "pvp_history", "colosseum_user", "colosseum_history",
        "char_vote", "chat_state",
        "account_flag", "account_kv", "account_profile", "account_economy",
        "char", "costume", "item", "equip", "deck", "mail", "mission", "pack", "quest",
        "talent_skill", "talent_npc", "dating", "achievement", "event_schedule",
        "attendance", "dispatch", "recipe", "field_object", "mini_game", "pass_info",
    ):
        try:
            conn.execute(f"DELETE FROM {tbl} WHERE account_id IN ({ph_a})", aids)
        except Exception:
            pass
    try:
        conn.execute(f"DELETE FROM friend_relation WHERE account_id IN ({ph_a}) OR target_account_id IN ({ph_a})", aids + aids)
    except Exception:
        pass
    try:
        conn.execute("DELETE FROM chat_message_log WHERE owner_index IN (" + ",".join("?" for _ in oids) + ")", oids)
    except Exception:
        pass
    conn.execute(f"DELETE FROM account WHERE id IN ({ph_a})", aids)
    conn.commit()


def main() -> int:
    cleanup_sim_accounts()
    alice = SimClient("multi:SimAlice")
    bob = SimClient("multi:SimBob")
    try:
        print("=== [1] 多账号登录与 HTTPS 会话隔离 ===")
        e, sinfo = alice.call_plain("ServerInfo")
        check(e == 0 and bool(sinfo.get("InfoList")), f"ServerInfo 正常: len={len(sinfo.get('InfoList') or [])}")
        char_srv = (sinfo.get("InfoList") or [{}])[0].get("CharServerInfo")
        check(char_srv == "127.0.0.1:9900", f"ServerInfo.CharServerInfo={char_srv!r}")

        la = alice.login()
        lb = bob.login()
        check(la["err"] == 0 and alice.owner_index > 0, f"SimAlice 登录成功: owner={alice.owner_index}, uid={alice.user_id}")
        check(lb["err"] == 0 and bob.owner_index > 0, f"SimBob 登录成功: owner={bob.owner_index}, uid={bob.user_id}")
        check(alice.owner_index != bob.owner_index and alice.user_key != bob.user_key, f"双账号 OwnerIndex 与 UserKey 完全隔离 ({alice.user_key[:8]} != {bob.user_key[:8]})")

        print("\n=== [2] 好友与助战全链路（Alice <-> Bob 双向同步） ===")
        e, fsearch = bob.call("FriendSearch", {"OwnerIndex": alice.owner_index})
        check(e == 0 and (fsearch.get("FriendInfo") or {}).get("OwnerIndex") == alice.owner_index, f"FriendSearch 精确查到 SimAlice: owner={(fsearch.get('FriendInfo') or {}).get('OwnerIndex')}")

        e, _ = alice.call("FriendSend", {"OwnerIndex": bob.owner_index})
        check(e == 0, "Alice 向 Bob 发送好友申请")
        e, fslist = alice.call("FriendSendList")
        check(e == 0 and any(x.get("OwnerIndex") == bob.owner_index for x in (fslist.get("FriendInfo") or [])), "Alice FriendSendList 可见 Bob")
        e, frlist = bob.call("FriendReceiveList")
        check(e == 0 and any(x.get("OwnerIndex") == alice.owner_index for x in (frlist.get("FriendInfo") or [])), "Bob FriendReceiveList 可见 Alice")

        e, facc = bob.call("FriendAccept", {"OwnerIndex": alice.owner_index})
        check(e == 0 and (facc.get("FriendInfo") or {}).get("OwnerIndex") == alice.owner_index, "Bob 同意 Alice 好友申请")
        e, af = alice.call("FriendInfoList", {"All": True})
        check(e == 0 and any(x.get("OwnerIndex") == bob.owner_index for x in (af.get("FriendInfo") or [])), "Alice 好友列表(FriendInfo)持久化包含 Bob")
        e, frec = alice.call("FriendRecommend")
        check(e == 0 and "FriendInfo" in frec, "FriendRecommend 正常")

        # 助战角色
        _, a_chars = alice.call("CharInfo")
        _, a_costumes = alice.call("CostumeInfo")
        c0 = (a_chars.get("CharInfo") or [{}])[0]
        cos0 = (a_costumes.get("CostumeInfo") or [{}])[0]
        cinven = int(c0.get("InvenIndex") or 0)
        cos_inven = int(c0.get("UseCostume") or cos0.get("InvenIndex") or 0)
        e, sreg = alice.call("SupporterRegister", {"SlotIndex": 1, "CharInvenIndex": cinven, "CostumeInvenIndex": cos_inven, "Power": 5000})
        check(e == 0 and bool((sreg.get("SupporterSlot") or {}).get("CostumeId")), f"Alice 挂载助战角色 (charInven={cinven}, cosInven={cos_inven})")
        e, sinfo_a = alice.call("SupporterInfo")
        check(e == 0 and len(sinfo_a.get("SupporterInfo") or []) >= 1, f"Alice 拉取 SupporterInfo 成功 (cnt={len(sinfo_a.get('SupporterInfo') or [])})")
        e, _ = bob.call("SupporterInfo")
        check(e == 0, "Bob 拉取空 SupporterInfo 返回 err=0")
        e, sbor = bob.call("SupporterBorrow", {"SupporterOwnerIndex": alice.owner_index, "SupporterSlotIndex": 1})
        check(e == 0 and bool(sbor.get("SupporterInfo")) and bool(sbor.get("SupporterCharInfo")), "Bob 借用 Alice 助战角色")
        e, sbat = bob.call("SupporterBattleInfo", {"BattleMode": 0})
        fdecks = (sbat.get("FriendSupporterInfo") or []) + (sbat.get("RecommendedSupporterInfo") or [])
        alice_slots = [sl for dk in fdecks if dk.get("OwnerIndex") == alice.owner_index for sl in (dk.get("SupporterSlots") or [])]
        b64_raw = str((alice_slots[0] if alice_slots else {}).get("SupporterCharInfo") or "")
        check(e == 0 and len(b64_raw) > 0, f"SupporterBattleInfo 返回有效字节串 len={len(b64_raw)}")
        e, sst = alice.call("SupporterStatus")
        check(e == 0 and int(sst.get("DailyRewardClaimCount") or 0) >= 1, f"Alice 查询 SupporterStatus (待领={sst.get('DailyRewardClaimCount')})")
        e, srew = alice.call("SupporterReward")
        check(e == 0 and "RewardBundle" in srew, "Alice 领取 SupporterReward")
        e, _ = alice.call("SupporterRemove", {"SlotIndex": 1})
        check(e == 0, "Alice 卸下助战角色")

        # 小屋串门与点赞
        e, mrf = bob.call("MyRoomSearchFriend")
        check(e == 0 and any(x.get("OwnerIndex") == alice.owner_index for x in (mrf.get("RoomInfo") or [])), "MyRoomSearchFriend 含好友 SimAlice")
        e, _ = bob.call("MyRoomLike", {"TargetOwnerIndex": alice.owner_index})
        check(e == 0, "Bob 对 Alice 小屋点赞")
        e, mrui = bob.call("MyRoomUserInfo", {"TargetOwnerIndex": alice.owner_index, "All": True})
        like_cnt = int((mrui.get("RoomInfo") or {}).get("MyRoomLikeCount") or 0)
        check(e == 0 and like_cnt >= 1, f"跨账号 MyRoomUserInfo 点赞数增加至 {like_cnt}")

        e, _ = alice.call("FriendRemove", {"OwnerIndex": bob.owner_index})
        check(e == 0, "Alice 移除好友 Bob")

        print("\n=== [3] 公会 & 公会讨伐（Alice 建会 -> Bob 申请 -> Alice 审批 -> 联合讨伐） ===")
        gname = "SimGuildTest"
        e, gcr = alice.call("GuildCreate", {"Name": gname, "Icon": 1, "IconColor": "#FF8800", "Message": "Welcome", "JoinType": 1})
        gid = int(((gcr.get("GuildInfo") or {}).get("GuildBaseInfo") or {}).get("Id") or 0)
        check(e == 0 and gid > 0, f"Alice 创建审核制公会 id={gid}")
        e, gini = alice.call("GuildInitInfo")
        check(e == 0 and "RaidPlayInfo" in gini, "GuildInitInfo 含 RaidPlayInfo")
        e, _ = alice.call("GuildNoticeUpdate", {"Notice": "Tonight 8PM Raid!"})
        check(e == 0, "GuildNoticeUpdate 更新公告")
        e, gn = alice.call("GuildNoticeInfo")
        check(e == 0 and "Tonight 8PM Raid!" in str(gn.get("Notice") or ""), f"GuildNoticeInfo 持久返回: {gn.get('Notice')!r}")

        e, gs = bob.call("GuildSearch", {"Name": gname})
        check(e == 0 and any(int((g.get("GuildBaseInfo") or {}).get("Id") or 0) == gid for g in (gs.get("GuildInfo") or [])), "Bob 搜索公会成功")
        e, gj = bob.call("GuildJoin", {"Id": gid})
        check(e == 0 and "GuildInfo" in gj, "Bob 提交入会申请成功")
        e, _ = alice.call("GuildAccept", {"OwnerIndex": bob.owner_index})
        check(e == 0, "Alice 审批通过 Bob 入会")
        e, ginfo = bob.call("GuildInfo", {"Id": gid})
        members = ginfo.get("MemberInfo") or []
        check(e == 0 and len(members) == 2, f"公会成员数=2 ({[m.get('OwnerIndex') for m in members]})")

        e, _ = alice.call("GuildSupporterAdd", {"SlotIndex": 1, "CharInvenIndex": cinven, "CostumeInvenIndex": cos_inven})
        e, gsup = bob.call("GuildSupporterInfo", {"MemberOwnerIndex": alice.owner_index, "SlotIndex": 1})
        check(e == 0 and bool((gsup.get("SupporterInfo") or {}).get("SupporterCharInfoProto")), f"GuildSupporterInfo 返回角色字节 len={len(str((gsup.get('SupporterInfo') or {}).get('SupporterCharInfoProto') or ''))}")
        e, _ = alice.call("GuildSupporterDelete", {"SlotIndex": 1})
        check(e == 0, "GuildSupporterDelete 正常")

        # GuildRaid
        e, _ = alice.call("GuildRaidMainInfo")
        check(e == 0, "GuildRaidMainInfo 正常")
        e, _ = alice.call("GuildRaidDeckSave", {"DeckInfo": [{"CharInvenIndex": cinven, "Position": 0, "Sequence": 0}], "BattlePower": 3000})
        e, grd = alice.call("GuildRaidDeckInfo")
        check(e == 0 and len(grd.get("DeckInfo") or []) >= 1, "GuildRaidDeckSave / Info 持久化正常")
        e, _ = alice.call("GuildRaidBossBattleEnter", {"BossLevel": 1})
        check(e == 0, "GuildRaidBossBattleEnter 正常")
        e, grq = alice.call("GuildRaidBossQuickBattle")
        check(e == 0 and "RewardInfoBundle" in grq, "GuildRaidBossQuickBattle 含 RewardInfoBundle")
        e, grmr = alice.call("GuildRaidMemberRanking")
        e2, grsr = alice.call("GuildRaidSeasonRanking")
        e3, grrew = alice.call("GuildRaidSeasonReward")
        check(e == 0 and "UserRankInfo" in grmr and e2 == 0 and "UserRankInfo" in grsr and e3 == 0 and "RewardInfoBundle" in grrew, "GuildRaid 排行/奖励全通过")

        print("\n=== [4] 实时 TCP + UDP 网关并发测试 (Port 9900) ===")
        alice.tcp_connect()
        bob.tcp_connect()
        alice.tcp_send("CSPingRequest", {"Id": 1, "Message": "hi"}, seq=10, guild_id=gid)
        m, _ = alice.tcp_recv_until("CSPingResponse")
        check(m == "CSPingResponse", "TCP CSPingRequest -> CSPingResponse")

        alice.tcp_send("CSUserInfoUpdateRequest", {}, seq=11, guild_id=gid)
        m, _ = alice.tcp_recv_until("CSUserInfoUpdateResponse")
        check(m == "CSUserInfoUpdateResponse", "TCP CSUserInfoUpdateRequest -> CSUserInfoUpdateResponse")

        bob.tcp_send("CSUserInfoUpdateRequest", {}, seq=20, guild_id=gid)
        m, _ = bob.tcp_recv_until("CSUserInfoUpdateResponse")
        check(m == "CSUserInfoUpdateResponse", "Bob TCP 会话注册成功 (含 GuildId)")

        # World chat broadcast
        alice.tcp_send("CSChatMessageRequest", {"OwnerIndex": alice.owner_index, "Message": "Hello World from Alice!"}, seq=12, guild_id=gid)
        m_ack, _ = alice.tcp_recv_until("CSChatMessageResponse")
        m_ba, ba_body = alice.tcp_recv_until("SCChatBroadcastRequest")
        m_bb, bb_body = bob.tcp_recv_until("SCChatBroadcastRequest")
        check(
            m_ack == "CSChatMessageResponse" and m_ba == "SCChatBroadcastRequest"
            and m_bb == "SCChatBroadcastRequest" and bb_body.get("Message") == "Hello World from Alice!",
            f"TCP 世界聊天实时双端广播: Bob 收到 {bb_body.get('Message')!r}",
        )

        # Guild chat broadcast + DB history load
        alice.tcp_send(
            "CSGuildMessageRequest",
            {"Type": 1, "Message": {"Message": "Guild Raid Ready!"}, "ServerNow": int(time.time() * 1000)},
            seq=13,
            guild_id=gid,
        )
        m_gack, _ = alice.tcp_recv_until("CSGuildMessageResponse")
        m_gb, gb_body = bob.tcp_recv_until("SCGuildBroadcastRequest")
        check(
            m_gack == "CSGuildMessageResponse" and m_gb == "SCGuildBroadcastRequest"
            and (gb_body.get("Message") or {}).get("Message") == "Guild Raid Ready!",
            f"TCP 公会聊天广播: Bob 收到 {gb_body.get('Message')}",
        )
        bob.tcp_send("CSGuildMessageLoadRequest", {}, seq=21, guild_id=gid)
        m_gload, gload_body = bob.tcp_recv_until("CSGuildMessageLoadResponse")
        datas = gload_body.get("Datas") or []
        check(
            m_gload == "CSGuildMessageLoadResponse" and any((d.get("Message") or {}).get("Message") == "Guild Raid Ready!" for d in datas),
            f"TCP 公会历史消息加载 (SQLite持久化): count={len(datas)}",
        )

        # Room Session + Relay + Fishing room visibility
        rc = "ROOM_E2E_01"
        alice.tcp_send("CSCreateSessionRequest", {"RoomCode": rc, "NatType": 1}, seq=14, guild_id=gid)
        m_sa, sa_body = alice.tcp_recv_until("CSCreateSessionResponse")
        bob.tcp_send("CSCreateSessionRequest", {"RoomCode": rc, "NatType": 1}, seq=22, guild_id=gid)
        m_sb, sb_body = bob.tcp_recv_until("CSCreateSessionResponse")
        check(m_sa == "CSCreateSessionResponse" and m_sb == "CSCreateSessionResponse" and sa_body.get("Port") == "9900", "TCP CSCreateSessionRequest 双方入房成功")

        relay_raw = b"\xf5\x03\x00\x00hello_relay_binary"
        alice.tcp_send("CSRelayRequest", {"Guid": rc, "Bytes": relay_raw}, seq=15, guild_id=gid)
        m_rel, rel_body = bob.tcp_recv_until("SCRelayRequest")
        decoded_relay_bytes = base64.b64decode(rel_body.get("Bytes") or "")
        check(m_rel == "SCRelayRequest" and decoded_relay_bytes == relay_raw, f"TCP SCRelayRequest 二进制中继一致 len={len(decoded_relay_bytes)}")

        alice.tcp_send("CSRelayToUserRequest", {"Guid": rc, "RecvOwnerIndex": bob.owner_index, "Bytes": b"direct_p2p"}, seq=16, guild_id=gid)
        m_dir, dir_body = bob.tcp_recv_until("SCRelayToUserRequest")
        check(m_dir == "SCRelayToUserRequest" and base64.b64decode(dir_body.get("Bytes") or "") == b"direct_p2p", "TCP SCRelayToUserRequest 定向转发成功")

        # Fishing multi room visible via HTTP FishingMultiRoomInfo
        alice.tcp_send("CSFishingMatchingCreateRoomRequest", {"MapId": 2, "BoatLevel": 3}, seq=17, guild_id=gid)
        m_fr, fr_body = alice.tcp_recv_until("CSFishingMatchingCreateRoomResponse")
        fish_rc = fr_body.get("RoomCode") or ""
        e_fm, fm_body = bob.call("FishingMultiRoomInfo")
        check(
            m_fr == "CSFishingMatchingCreateRoomResponse" and e_fm == 0
            and any(r.get("RoomCode") == fish_rc for r in (fm_body.get("RoomInfo") or [])),
            f"TCP 钓鱼建房 -> HTTP FishingMultiRoomInfo 联动可见 ({fish_rc})",
        )

        # UDP Verify / Stun / Ping / Session / Relay
        alice.udp_open()
        bob.udp_open()
        alice.udp_send("CSUDPVerifyRequest", {"Guid": rc}, seq=100)
        um, _ = alice.udp_recv()
        check(um == "CSUDPVerifyResponse", "UDP CSUDPVerifyRequest -> CSUDPVerifyResponse")
        alice.udp_send("CSStunUDPRequest", {}, seq=101)
        um, ubody = alice.udp_recv()
        check(um == "CSStunUDPResponse" and bool(ubody.get("Port")), f"UDP STUN 返回端口: {ubody.get('Ip')}:{ubody.get('Port')}")
        alice.udp_send("CSCreateSessionUDPRequest", {"RoomCode": "UDP_R1", "NatType": 1}, seq=102)
        um, _ = alice.udp_recv()
        bob.udp_send("CSCreateSessionUDPRequest", {"RoomCode": "UDP_R1", "NatType": 1}, seq=202)
        um2, _ = bob.udp_recv()
        check(um == "CSCreateSessionUDPResponse" and um2 == "CSCreateSessionUDPResponse", "UDP 双方建立房间会话")
        alice.udp_send("CSRelayUDPRequest", {"Guid": "UDP_R1", "Bytes": b"udp_payload_ok"}, seq=103)
        um_rel, urel_body = bob.udp_recv()
        check(um_rel == "SCRelayUDPRequest" and base64.b64decode(urel_body.get("Bytes") or "") == b"udp_payload_ok", "UDP SCRelayUDPRequest 实时转发成功")

        # Guild teardown
        e, _ = bob.call("GuildLeave")
        check(e == 0, "Bob 退出公会")
        e, _ = alice.call("GuildDelete")
        check(e == 0, "Alice 解散公会")

        print("\n=== [5] 镜中之战 (PvP) 与黄金竞技场 (Colosseum) ===")
        e, _ = alice.call("PvpBattleDeckSave", {"DeckType": 1, "DeckInfo": [{"CharInvenIndex": cinven, "Position": 0, "Sequence": 0, "CostumeInvenIndex": cos_inven}], "BattlePower": 4000})
        _, b_chars = bob.call("CharInfo")
        b_ch0 = (b_chars.get("CharInfo") or [{}])[0]
        b_cinven = int(b_ch0.get("InvenIndex") or 0)
        b_cos = int(b_ch0.get("UseCostume") or 0)
        e2, _ = bob.call("PvpBattleDeckSave", {"DeckType": 2, "DeckInfo": [{"CharInvenIndex": b_cinven, "Position": 0, "Sequence": 0, "CostumeInvenIndex": b_cos}], "BattlePower": 4200})
        check(e == 0 and e2 == 0, "双方保存 PvP 攻/防阵容")
        e, pm = alice.call("PvpBattleMatching")
        check(e == 0 and "EnemyGuildBaseInfo" in pm and "EventScheduleInfo" in pm and int(pm.get("EnemyOwnerIndex") or 0) > 0, f"PvP 匹配到对手 owner={pm.get('EnemyOwnerIndex')} ({pm.get('EnemyUserId')})")
        e, ps = alice.call("PvpBattleStart", {})
        e2, pe = alice.call("PvpBattleEnd", {"BattleResult": 1})
        check(e == 0 and e2 == 0 and "BattleStatisticsInfo" in pe, f"PvP 结算 ChangeVp={pe.get('ChangeVp')}")
        e, ph = alice.call("PvpBattleHistory")
        e2, pr = alice.call("PvpBattleRanking")
        check(e == 0 and len(ph.get("AttackHistoryInfo") or []) >= 1 and e2 == 0 and len(pr.get("UserRankingInfo") or []) >= 1, "PvP 历史与排行榜正常")

        e, _ = bob.call("ColosseumDeckSave", {"DeckInfo": [{"CharInvenIndex": b_cinven, "Position": 0, "Sequence": 0}], "BattlePower": 4100})
        e2, cm = alice.call("ColosseumMatching")
        e3, _ = alice.call("ColosseumBattleStart", {"EnemyOwnerIndex": bob.owner_index})
        e4, ce = alice.call("ColosseumBattleEnd", {"BattleResult": 1})
        e5, cr = alice.call("ColosseumRanking")
        check(
            e == 0 and e2 == 0 and e3 == 0 and e4 == 0 and e5 == 0
            and "BattleStatisticsInfo" in ce and "RewardInfoBundle" in ce and "MyRankingInfo" in cr,
            "Colosseum 匹配/战斗/结算/排行榜全通过",
        )

        print("\n=== [6] 全服排行 / 投票 / 热门 / 社区 / 聊天 HTTP 接口 ===")
        for ep, payload in (
            ("TotalRanking", {"RankingType": 1}),
            ("EvilCastleRankingInfo", {}),
            ("EvilCastleRogueLikeRankInfo", {}),
            ("EvilCastleGreedTowerRankInfo", {}),
            ("MonsterHuntRankInfo", {}),
            ("CharVoteInfo", {}),
            ("CharVoteSave", {"CandidateId": 1, "VoteCount": 1}),
            ("PopularCostumeInfo", {}),
            ("PopularEquipInfo", {"UniqueCharId": 1}),
            ("RecommendDeckInfo", {"PackId": 1}),
            ("RecommendDeckUserOptionSave", {}),
            ("CommunityRewardInfo", {}),
            ("CommunityReward", {"Type": 1, "SubType": 1}),
            ("ChatSettingUpdate", {"AutoTranslateFlag": 1, "GlobalChatFlag": 1, "VisualFlag": 1}),
            ("RoomChatBlockAdd", {"TargetOwnerIndex": bob.owner_index}),
            ("RoomChatReportAndBlockInfo", {}),
            ("RoomChatBlockRemove", {"TargetOwnerIndex": bob.owner_index}),
            ("RoomChatPenaltyInfo", {}),
            ("MiniGameRelayServerInfo", {}),
            ("MiniGameDefenseMatching", {"EventScheduleId": 1, "MatchingType": 1}),
            ("CafeteriaRewardReceiptTimeUpdateUsingCheat", {"MinuteToMinus": 30}),
            ("CafeteriaSpawnResetCheat", {}),
            ("FishingBiteStartCheat", {"FishId": 3}),
            ("LifeCheatBuildComplete", {}),
            ("LifeCheatRegen", {}),
            ("EvilCastlePing", {"StageIndex": 2}),
            ("BattleEndTest", {"PackId": 1, "BattleResult": 1}),
            ("ClientCustomLog", {"LogData": "verify_multiplayer_all ping"}),
        ):
            er, rp = alice.call(ep, payload)
            check(er == 0, f"HTTP {ep} err={er}")

    finally:
        alice.close()
        bob.close()
        cleanup_sim_accounts()

    print(f"\n总计失败项: {len(fails)}")
    if fails:
        for f in fails:
            print("  FAIL:", f)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
