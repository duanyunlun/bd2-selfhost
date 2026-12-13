# -*- coding: utf-8 -*-
"""实时 TCP + UDP 联机网关（端口默认 9900）：世界聊天、公会聊天、房间匹配、动作/钓鱼/塔防状态中继与 STUN/UDP 穿透。

线协议经反编译客户端 (ὪὤὥὬὥὨὬὩὫὯὯ / ὫὡὤὠὢὫὤὯὫὪὦ / ὮὥὬὧὦὡὮὦὣὩὮ) 实证确认：
- TCP 与 UDP 均使用 20 字节小端定长头：`<iiiq` = (messageType, messageLength, sequenceNumber, ownerIndex)
- Header 后紧跟 messageLength 字节标准 Protobuf3 消息体（无压缩无加密），所有枚举/消息定义见 server/data/tcp_schema.json。
"""
from __future__ import annotations

import asyncio
import base64
import json
import struct
import sys
import threading
import time
import traceback
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import store
from config import config
from store.repos import account_repo, multiplayer_repo

HEADER_STRUCT = struct.Struct("<iiiq")  # msg_type, msg_len, seq, owner_index (20 bytes)
SCHEMA_PATH = Path(__file__).resolve().parent / "data" / "tcp_schema.json"

_SCHEMA_CACHE: dict | None = None


def load_tcp_schema() -> dict:
    global _SCHEMA_CACHE
    if _SCHEMA_CACHE is None:
        _SCHEMA_CACHE = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return _SCHEMA_CACHE


# ------------------------------------------------------------------ Protobuf 编解码（基于 tcp_schema.json）
def _write_varint(out: bytearray, v: int) -> None:
    if v < 0:
        v &= 0xFFFFFFFFFFFFFFFF
    while True:
        b = v & 0x7F
        v >>= 7
        if v:
            out.append(b | 0x80)
        else:
            out.append(b)
            return


def _read_varint(buf: bytes, i: int) -> tuple[int, int]:
    res = 0
    shift = 0
    while True:
        b = buf[i]
        i += 1
        res |= (b & 0x7F) << shift
        if not (b & 0x80):
            return res, i
        shift += 7


def _encode_zigzag(v: int, bits: int = 32) -> int:
    if bits == 64:
        return (v << 1) ^ (v >> 63)
    return (v << 1) ^ (v >> 31)


def _decode_zigzag(v: int) -> int:
    return (v >> 1) ^ -(v & 1)


def _is_default(ftype: str, val: Any) -> bool:
    if ftype.startswith("repeated:"):
        return not val
    if ftype.startswith("message:"):
        return not isinstance(val, dict)
    if ftype in ("string", "bytes"):
        return val in ("", b"", None)
    if ftype in ("float", "double"):
        return float(val) == 0.0
    if ftype == "bool":
        return not val
    return int(val) == 0


def encode_tcp_msg(msg_name: str, data: dict | None) -> bytes:
    if not data:
        return b""
    msgs = load_tcp_schema()["messages"]
    spec = msgs.get(msg_name)
    if spec is None:
        return b""
    out = bytearray()
    for num_s, f in spec["fields"].items():
        key = f["name"]
        if key not in data or data[key] is None:
            continue
        val = data[key]
        ftype = f["type"]
        if _is_default(ftype, val):
            continue
        _encode_tcp_field(out, int(num_s), ftype, val)
    return bytes(out)


def _encode_tcp_field(out: bytearray, num: int, ftype: str, val: Any) -> None:
    if ftype.startswith("repeated:"):
        inner = ftype[len("repeated:"):]
        if isinstance(val, (str, bytes, dict)) or not hasattr(val, "__iter__"):
            val = [val]
        for item in val:
            _encode_tcp_single(out, num, inner, item)
        return
    _encode_tcp_single(out, num, ftype, val)


def _encode_tcp_single(out: bytearray, num: int, ftype: str, val: Any) -> None:
    if ftype.startswith("message:"):
        sub_name = ftype[len("message:"):]
        body = encode_tcp_msg(sub_name, val if isinstance(val, dict) else {})
        _write_varint(out, (num << 3) | 2)
        _write_varint(out, len(body))
        out += body
    elif ftype.startswith("enum:"):
        _write_varint(out, (num << 3) | 0)
        _write_varint(out, int(val))
    elif ftype == "string":
        b = val.encode("utf-8") if isinstance(val, str) else bytes(val)
        _write_varint(out, (num << 3) | 2)
        _write_varint(out, len(b))
        out += b
    elif ftype == "bytes":
        if isinstance(val, (bytes, bytearray)):
            b = bytes(val)
        elif isinstance(val, str):
            try:
                b = base64.b64decode(val)
            except Exception:
                b = val.encode("utf-8")
        else:
            b = b""
        _write_varint(out, (num << 3) | 2)
        _write_varint(out, len(b))
        out += b
    elif ftype == "float":
        _write_varint(out, (num << 3) | 5)
        out += struct.pack("<f", float(val))
    elif ftype == "double":
        _write_varint(out, (num << 3) | 1)
        out += struct.pack("<d", float(val))
    elif ftype == "bool":
        _write_varint(out, (num << 3) | 0)
        _write_varint(out, 1 if val else 0)
    elif ftype == "sint32":
        _write_varint(out, (num << 3) | 0)
        _write_varint(out, _encode_zigzag(int(val), 32))
    elif ftype == "sint64":
        _write_varint(out, (num << 3) | 0)
        _write_varint(out, _encode_zigzag(int(val), 64))
    else:
        _write_varint(out, (num << 3) | 0)
        _write_varint(out, int(val))


def decode_tcp_msg(msg_name: str, buf: bytes) -> dict:
    msgs = load_tcp_schema()["messages"]
    spec = msgs.get(msg_name)
    if spec is None or not buf:
        return {}
    fields = {int(k): v for k, v in spec["fields"].items()}
    out: dict = {}
    i = 0
    n = len(buf)
    while i < n:
        key, i = _read_varint(buf, i)
        num = key >> 3
        wt = key & 7
        f = fields.get(num)
        if f is None:
            i = _skip(buf, i, wt)
            continue
        ftype = f["type"]
        name = f["name"]
        if ftype.startswith("repeated:"):
            inner = ftype[len("repeated:"):]
            if wt == 2 and inner not in ("string", "bytes") and not inner.startswith("message:"):
                ln, i = _read_varint(buf, i)
                end = i + ln
                vals = out.setdefault(name, [])
                while i < end:
                    if inner == "float":
                        vals.append(struct.unpack("<f", buf[i:i + 4])[0])
                        i += 4
                    elif inner == "double":
                        vals.append(struct.unpack("<d", buf[i:i + 8])[0])
                        i += 8
                    else:
                        v, i = _read_varint(buf, i)
                        if inner == "bool":
                            vals.append(bool(v))
                        elif inner in ("sint32", "sint64"):
                            vals.append(_decode_zigzag(v))
                        else:
                            vals.append(v)
            else:
                v, i = _read_tcp_value(buf, i, wt, inner)
                out.setdefault(name, []).append(v)
        else:
            v, i = _read_tcp_value(buf, i, wt, ftype)
            out[name] = v
    return out


def _read_tcp_value(buf: bytes, i: int, wt: int, ftype: str):
    if wt == 0:
        v, i = _read_varint(buf, i)
        if ftype == "bool":
            return bool(v), i
        if ftype in ("sint32", "sint64"):
            return _decode_zigzag(v), i
        if ftype in ("int32", "enum:") or ftype.startswith("enum:"):
            if v >= 0x80000000 and v <= 0xFFFFFFFF:
                v -= 0x100000000
        elif ftype == "int64":
            if v >= 0x8000000000000000:
                v -= 0x10000000000000000
        return v, i
    if wt == 1:
        return struct.unpack("<d", buf[i:i + 8])[0], i + 8
    if wt == 5:
        return struct.unpack("<f", buf[i:i + 4])[0], i + 4
    if wt == 2:
        ln, i = _read_varint(buf, i)
        raw = buf[i:i + ln]
        i += ln
        if ftype == "string":
            return raw.decode("utf-8", "replace"), i
        if ftype == "bytes":
            return base64.b64encode(raw).decode("ascii"), i
        if ftype.startswith("message:"):
            return decode_tcp_msg(ftype[len("message:"):], raw), i
        return base64.b64encode(raw).decode("ascii"), i
    raise ValueError(f"Unsupported wire type {wt}")


def _skip(buf: bytes, i: int, wt: int) -> int:
    if wt == 0:
        _, i = _read_varint(buf, i)
        return i
    if wt == 1:
        return i + 8
    if wt == 2:
        ln, i = _read_varint(buf, i)
        return i + ln
    if wt == 5:
        return i + 4
    return len(buf)


_NAME_LOWER_TO_ID: dict[str, int] | None = None


def msg_id(name: str) -> int:
    global _NAME_LOWER_TO_ID
    s = load_tcp_schema()["name_to_msg_id"]
    if name in s:
        return int(s[name])
    if _NAME_LOWER_TO_ID is None:
        _NAME_LOWER_TO_ID = {k.lower(): int(v) for k, v in s.items()}
    return int(_NAME_LOWER_TO_ID.get(name.lower(), 0))


def msg_name(mid: int) -> str:
    return str(load_tcp_schema()["msg_id_to_name"].get(str(mid), ""))


def pack_frame(msg_name_or_id: str | int, data: dict | None = None, seq: int = 0, owner_index: int = 0) -> bytes:
    if isinstance(msg_name_or_id, int):
        mid = msg_name_or_id
        mname = msg_name(mid)
    else:
        mname = msg_name_or_id
        mid = msg_id(mname)
    payload = encode_tcp_msg(mname, data) if mname else b""
    return HEADER_STRUCT.pack(mid, len(payload), int(seq), int(owner_index)) + payload


def make_header(user_info: dict | None = None, code: int = 0) -> dict:
    return {
        "Now": int(time.time() * 1000),
        "Code": int(code),
        "UserInfo": user_info or {},
    }


# ------------------------------------------------------------------ 网关会话与房间状态
@dataclass(eq=False)
class GatewaySession:
    writer: asyncio.StreamWriter
    peer_ip: str
    peer_port: int
    owner_index: int = 0
    account_id: int = 0
    guild_id: int = 0
    user_info: dict = field(default_factory=dict)
    room_code: str = ""
    guid: str = ""
    nat_type: int = 0
    connected_at: int = field(default_factory=lambda: int(time.time() * 1000))


@dataclass
class GameRoom:
    room_code: str
    kind: str  # "chat" | "relay" | "defense" | "action" | "fishing" | "square"
    host_owner_index: int = 0
    map_id: int = 1
    boat_level: int = 1
    boat_skin_id: int = 0
    action_monster: int = 0
    members: dict[int, dict] = field(default_factory=dict)
    created_at: int = field(default_factory=lambda: int(time.time() * 1000))


class RealtimeGateway:
    def __init__(self) -> None:
        self.sessions: set[GatewaySession] = set()
        self.by_owner: dict[int, GatewaySession] = {}
        self.rooms: dict[str, GameRoom] = {}
        self.udp_peers: dict[int, tuple[tuple[str, int], str, int]] = {}  # owner -> (addr, room_code, nat_type)
        self.udp_transport: asyncio.DatagramTransport | None = None
        self.tcp_server: asyncio.AbstractServer | None = None
        self.loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._msg_count = 0

    def public_host(self) -> str:
        return str(config.get("tcp_gateway.public_host", "127.0.0.1") or "127.0.0.1")

    def port(self) -> int:
        return int(config.get("tcp_gateway.port", 9900) or 9900)

    def _new_room_code(self, prefix: str = "R") -> str:
        return f"{prefix}_{uuid.uuid4().hex[:8].upper()}"

    def _get_or_create_room(self, room_code: str, kind: str = "relay", host: int = 0) -> GameRoom:
        with self._lock:
            room = self.rooms.get(room_code)
            if room is None:
                room = GameRoom(room_code=room_code, kind=kind, host_owner_index=host)
                self.rooms[room_code] = room
            return room

    def _enter_room(
        self,
        sess: GatewaySession,
        room_code: str,
        kind: str,
        oid: int,
        member_info: dict,
        *,
        map_id: int = 0,
        boat_level: int = 0,
        boat_skin_id: int = 0,
        action_monster: int = 0,
    ) -> tuple[GameRoom, list[tuple[int, dict]]]:
        with self._lock:
            if sess.room_code and sess.room_code != room_code:
                self._leave_room_locked(sess, sess.room_code)
            room = self.rooms.get(room_code)
            if room is None:
                room = GameRoom(room_code=room_code, kind=kind, host_owner_index=oid)
                self.rooms[room_code] = room
            if map_id:
                room.map_id = map_id
            if boat_level:
                room.boat_level = boat_level
            if boat_skin_id:
                room.boat_skin_id = boat_skin_id
            if action_monster or (kind == "action" and not room.action_monster):
                room.action_monster = action_monster or room.action_monster or 1
            sess.room_code = room_code
            entry = dict(member_info)
            if "IsRoomMaster" in entry:
                entry["IsRoomMaster"] = (room.host_owner_index == oid)
            room.members[oid] = entry
            return room, list(room.members.items())

    def list_fishing_rooms(self) -> list[dict]:
        with self._lock:
            return [
                {
                    "RoomCode": r.room_code,
                    "MapId": int(r.map_id),
                    "BoatLevel": int(r.boat_level),
                    "PlayUserCount": len(r.members),
                }
                for r in self.rooms.values()
                if r.kind == "fishing" and len(r.members) > 0
            ]

    def stats(self) -> dict:
        with self._lock:
            return {
                "tcp_sessions": len(self.sessions),
                "bound_owners": len(self.by_owner),
                "rooms": len(self.rooms),
                "udp_peers": len(self.udp_peers),
                "messages_handled": self._msg_count,
            }

    def _sync_session_identity(self, sess: GatewaySession, header_owner: int, header_dict: dict | None) -> None:
        h = header_dict or {}
        u = dict(h.get("UserInfo") or {})
        oid = int(u.get("OwnerIndex") or header_owner or sess.owner_index or 0)
        aid = int(sess.account_id or 0)
        if oid > 0:
            u["OwnerIndex"] = oid
            acct = account_repo.get_account(oid)
            if acct is not None:
                aid = int(acct["id"])
                if not u.get("OwnerName"):
                    u["OwnerName"] = str(acct.get("user_id") or f"User_{oid}")
            if aid > 0 and (
                not u.get("PortraitCostumeId")
                or not u.get("PortraitCostumeDesignId")
                or not u.get("TitleId")
            ):
                prof = account_repo.get_profile(aid) or {}
                u.setdefault("PortraitCostumeId", int(prof.get("portrait_costume_id") or 0))
                u.setdefault("PortraitCostumeDesignId", int(prof.get("portrait_costume_design_id") or 0))
                u.setdefault("TitleId", int(prof.get("title_id") or 0))
            if not u.get("GuildId") and aid > 0:
                g, _m = multiplayer_repo.get_member_guild(aid)
                if g:
                    u["GuildId"] = int(g["id"])
            with self._lock:
                sess.owner_index = oid
                sess.account_id = aid
                sess.guild_id = int(u.get("GuildId") or sess.guild_id or 0)
                if u.get("RoomCode"):
                    sess.room_code = str(u["RoomCode"])
                sess.user_info = u
                self.by_owner[oid] = sess
        elif u:
            with self._lock:
                sess.user_info.update(u)

    def _send(self, sess: GatewaySession, mname: str, data: dict | None = None, seq: int = 0, owner_override: int | None = None) -> None:
        if sess.writer.is_closing():
            return
        oid = sess.owner_index if owner_override is None else owner_override
        frame = pack_frame(mname, data, seq=seq, owner_index=oid)
        sess.writer.write(frame)

    def _broadcast_all(self, mname: str, data: dict, seq: int = 0, exclude: GatewaySession | None = None) -> None:
        with self._lock:
            targets = list(self.sessions)
        for s in targets:
            if exclude is not None and s is exclude:
                continue
            try:
                self._send(s, mname, data, seq=seq)
            except Exception as e:
                print(f"[tcp_gateway] broadcast_all send failed: {e}", file=sys.stderr)

    def _broadcast_guild(self, guild_id: int, mname: str, data: dict, seq: int = 0) -> None:
        if guild_id <= 0:
            return
        with self._lock:
            targets = list(self.sessions)
        for s in targets:
            s_gid = int(s.guild_id or (s.user_info or {}).get("GuildId") or 0)
            if s_gid <= 0 and s.account_id > 0:
                g, _m = multiplayer_repo.get_member_guild(s.account_id)
                if g:
                    s_gid = int(g["id"])
                    s.guild_id = s_gid
            if s_gid == guild_id:
                try:
                    self._send(s, mname, data, seq=seq)
                except Exception as e:
                    print(f"[tcp_gateway] broadcast_guild send failed: {e}", file=sys.stderr)

    def _broadcast_room(self, room_code: str, mname: str, data: dict, seq: int = 0, exclude_owner: int | None = None) -> None:
        if not room_code:
            return
        with self._lock:
            room = self.rooms.get(room_code)
            member_ids = set(room.members.keys()) if room else set()
            targets = list(self.sessions)
        for s in targets:
            if exclude_owner is not None and s.owner_index == exclude_owner:
                continue
            if s.room_code == room_code or (s.owner_index in member_ids and member_ids):
                try:
                    self._send(s, mname, data, seq=seq)
                except Exception as e:
                    print(f"[tcp_gateway] broadcast_room send failed: {e}", file=sys.stderr)

    def _resolve_room_code(self, sess: GatewaySession, guid_or_rc: str = "") -> str:
        with self._lock:
            if sess.room_code and sess.room_code in self.rooms:
                return sess.room_code
            if guid_or_rc:
                if guid_or_rc in self.rooms:
                    return guid_or_rc
                for rc, room in self.rooms.items():
                    for mem in room.members.values():
                        if mem.get("Guid") == guid_or_rc:
                            return rc
        return sess.room_code or guid_or_rc

    def _leave_room_locked(self, sess: GatewaySession, room_code: str = "") -> None:
        rc = room_code or sess.room_code
        if not rc:
            return
        room = self.rooms.get(rc)
        if room and sess.owner_index in room.members:
            del room.members[sess.owner_index]
            if not room.members:
                self.rooms.pop(rc, None)
            elif room.host_owner_index == sess.owner_index:
                room.host_owner_index = next(iter(room.members))
        if sess.room_code == rc:
            sess.room_code = ""

    def _leave_room(self, sess: GatewaySession, room_code: str = "") -> None:
        with self._lock:
            self._leave_room_locked(sess, room_code)

    # ------------------------------------------------------------------ TCP 客户端处理循环
    async def handle_tcp_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        peer = writer.get_extra_info("peername") or ("127.0.0.1", 0)
        sess = GatewaySession(writer=writer, peer_ip=str(peer[0]), peer_port=int(peer[1] or 0))
        with self._lock:
            self.sessions.add(sess)
        try:
            while True:
                try:
                    hdr = await reader.readexactly(HEADER_STRUCT.size)
                except asyncio.IncompleteReadError:
                    break
                mid, mlen, seq, owner_idx = HEADER_STRUCT.unpack(hdr)
                if mlen < 0 or mlen > 16 * 1024 * 1024:
                    break
                payload = await reader.readexactly(mlen) if mlen > 0 else b""
                await self._dispatch_tcp(sess, mid, seq, owner_idx, payload)
                await writer.drain()
        except (ConnectionResetError, BrokenPipeError, asyncio.CancelledError):
            pass
        except Exception as e:
            print(f"[tcp_gateway] client {sess.peer_ip}:{sess.peer_port} error: {e}", file=sys.stderr)
            traceback.print_exc(file=sys.stderr)
        finally:
            with self._lock:
                self._leave_room_locked(sess)
                self.sessions.discard(sess)
                if sess.owner_index and self.by_owner.get(sess.owner_index) is sess:
                    self.by_owner.pop(sess.owner_index, None)
                if sess.owner_index:
                    self.udp_peers.pop(sess.owner_index, None)
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass

    async def _dispatch_tcp(self, sess: GatewaySession, mid: int, seq: int, header_owner: int, payload: bytes) -> None:
        with self._lock:
            self._msg_count += 1
        mname = msg_name(mid)
        if not mname:
            # Handle unmapped legacy ENetMsg ids (CSDeviceInfoRequest=5, CSJoinRoomRequest=41)
            if mid == 5:
                self._send(sess, "CSDeviceInfoResponse", None, seq=seq)
            elif mid == 41:
                self._send(sess, "CSJoinRoomResponse", None, seq=seq)
            return

        req = decode_tcp_msg(mname, payload)
        await self._dispatch_msg(sess, mname, req, seq=seq, header_owner=header_owner)

    async def _dispatch_msg(self, sess: GatewaySession, mname: str, req: dict, seq: int = 0, header_owner: int = 0) -> None:
        self._sync_session_identity(sess, header_owner, req.get("Header"))
        hdr = make_header(sess.user_info, 0)
        oid = sess.owner_index or header_owner
        aid = int(sess.account_id or 0)

        # 1. 心跳 & 基础状态
        if mname == "CSPingRequest":
            self._send(sess, "CSPingResponse", {"Header": hdr}, seq=seq)
            return
        if mname == "CSUserInfoUpdateRequest":
            self._send(sess, "CSUserInfoUpdateResponse", {"Header": hdr}, seq=seq)
            return
        if mname == "CSSetNetworkStateRequest":
            self._send(sess, "CSSetNetworkStateResponse", {"Header": hdr, "State": int(req.get("State") or 0)}, seq=seq)
            return
        if mname == "CSRelayServerPingRequest":
            self._send(sess, "CSRelayServerPingResponse", {"Header": hdr, "SendTime": int(req.get("SendTime") or hdr["Now"])}, seq=seq)
            return
        if mname == "CSChatSettingUpdateRequest":
            if aid > 0:
                multiplayer_repo.update_chat_state(
                    aid,
                    auto_translate=int(req.get("AutoTranslateFlag") or 0),
                    global_chat=int(req.get("GlobalChatFlag") or 0),
                    visual_flag=int(req.get("VisualFlag") or 0),
                )
            self._send(sess, "CSChatSettingUpdateResponse", {"Header": hdr}, seq=seq)
            return

        # 2. 世界聊天
        if mname == "CSChatMessageRequest":
            sender = int(req.get("OwnerIndex") or oid)
            text = str(req.get("Message") or "")
            if sender > 0:
                multiplayer_repo.append_chat_message(
                    1,
                    "world",
                    sender,
                    str(sess.user_info.get("OwnerName") or f"User_{sender}"),
                    int(sess.user_info.get("PortraitCostumeId") or 0),
                    int(sess.user_info.get("TitleId") or 0),
                    text,
                    extra={"UserInfo": sess.user_info},
                )
            self._send(sess, "CSChatMessageResponse", {"Header": hdr}, seq=seq)
            self._broadcast_all(
                "SCChatBroadcastRequest",
                {"Header": make_header(sess.user_info, 0), "OwnerIndex": sender, "Message": text},
                seq=seq,
            )
            return

        # 3. 房间聊天
        if mname == "CSRoomMessageRequest":
            rc = str(req.get("RoomCode") or sess.room_code or "global")
            self._enter_room(sess, rc, "chat", oid, {"UserInfo": sess.user_info})
            now_ms = int(time.time() * 1000)
            if oid > 0:
                multiplayer_repo.append_chat_message(
                    3,
                    rc,
                    oid,
                    str(sess.user_info.get("OwnerName") or f"User_{oid}"),
                    int(sess.user_info.get("PortraitCostumeId") or 0),
                    int(sess.user_info.get("TitleId") or 0),
                    str(req.get("Message") or ""),
                    extra=req,
                )
            self._send(sess, "CSRoomMessageResponse", {"Header": hdr}, seq=seq)
            self._broadcast_room(
                rc,
                "SCRoomBroadcastRequest",
                {
                    "Header": make_header(sess.user_info, 0),
                    "Type": int(req.get("Type") or 0),
                    "Message": str(req.get("Message") or ""),
                    "Emoticon": int(req.get("Emoticon") or 0),
                    "Keyword": int(req.get("Keyword") or 0),
                    "ServerNow": now_ms,
                    "LanguageType": int(sess.user_info.get("LanguageType") or 0),
                    "RoomCode": rc,
                },
                seq=seq,
            )
            return

        if mname == "CSRoomTranslateRequest":
            self._send(
                sess,
                "CSRoomTranslateResponse",
                {
                    "Header": hdr,
                    "Message": str(req.get("Message") or ""),
                    "ServerNow": int(req.get("ServerNow") or hdr["Now"]),
                    "RoomCode": str(req.get("RoomCode") or sess.room_code),
                },
                seq=seq,
            )
            return

        if mname == "CSExitChatRoomRequest":
            rc = str(req.get("RoomCode") or req.get("MiniGameRoomCode") or sess.room_code)
            self._leave_room(sess, rc)
            self._send(sess, "CSExitChatRoomResponse", {"Header": hdr}, seq=seq)
            return

        # 4. 公会聊天
        if mname == "CSGuildMessageLoadRequest":
            gid = int(sess.guild_id or sess.user_info.get("GuildId") or 0)
            if gid <= 0 and aid > 0:
                g, _m = multiplayer_repo.get_member_guild(aid)
                gid = int(g["id"]) if g else 0
            datas = []
            if gid > 0:
                for row in multiplayer_repo.list_chat_messages(2, str(gid), limit=50):
                    try:
                        extra = json.loads(row.get("extra_json") or "{}")
                    except Exception:
                        extra = {}
                    uinfo = extra.get("UserInfo") or {
                        "OwnerIndex": int(row["owner_index"]),
                        "GuildId": gid,
                        "OwnerName": str(row.get("user_id") or ""),
                        "PortraitCostumeId": int(row.get("portrait_costume_id") or 0),
                        "TitleId": int(row.get("title_id") or 0),
                    }
                    datas.append({
                        "Header": {"Now": int(row["created_at"]), "Code": 0, "UserInfo": uinfo},
                        "Type": int(extra.get("Type") or 0),
                        "Message": extra.get("Message") or {"Message": str(row.get("message") or "")},
                        "Emotion": extra.get("Emotion") or {},
                        "Deck": extra.get("Deck") or {},
                        "Notify": extra.get("Notify") or {},
                        "ServerNow": int(extra.get("ServerNow") or row["created_at"]),
                    })
            self._send(sess, "CSGuildMessageLoadResponse", {"Header": hdr, "Datas": datas}, seq=seq)
            return

        if mname == "CSGuildMessageRequest":
            gid = int(sess.guild_id or sess.user_info.get("GuildId") or 0)
            if gid <= 0 and aid > 0:
                g, _m = multiplayer_repo.get_member_guild(aid)
                gid = int(g["id"]) if g else 0
            now_ms = int(time.time() * 1000)
            msg_text = str(((req.get("Message") or {}).get("Message")) or "")
            if gid > 0 and oid > 0:
                save_extra = {
                    "Type": int(req.get("Type") or 0),
                    "Message": req.get("Message") or {"Message": msg_text},
                    "Emotion": req.get("Emotion") or {},
                    "Deck": req.get("Deck") or {},
                    "Notify": req.get("Notify") or {},
                    "ServerNow": now_ms,
                    "UserInfo": sess.user_info,
                }
                multiplayer_repo.append_chat_message(
                    2,
                    str(gid),
                    oid,
                    str(sess.user_info.get("OwnerName") or f"User_{oid}"),
                    int(sess.user_info.get("PortraitCostumeId") or 0),
                    int(sess.user_info.get("TitleId") or 0),
                    msg_text,
                    extra=save_extra,
                )
            self._send(sess, "CSGuildMessageResponse", {"Header": hdr}, seq=seq)
            self._broadcast_guild(
                gid,
                "SCGuildBroadcastRequest",
                {
                    "Header": make_header(sess.user_info, 0),
                    "Type": int(req.get("Type") or 0),
                    "Message": req.get("Message") or {},
                    "Emotion": req.get("Emotion") or {},
                    "Deck": req.get("Deck") or {},
                    "Notify": req.get("Notify") or {},
                    "ServerNow": now_ms,
                },
                seq=seq,
            )
            return

        if mname == "CSGuildChatTranslateRequest":
            self._send(
                sess,
                "CSGuildChatTranslateResponse",
                {"Header": hdr, "Message": str(req.get("Message") or ""), "ServerNow": int(req.get("ServerNow") or hdr["Now"])},
                seq=seq,
            )
            return

        # 5. 会话 & 中继（通用 / Relay / RelayToUser）
        if mname == "CSCreateSessionRequest":
            rc = str(req.get("RoomCode") or sess.room_code or self._new_room_code("S"))
            sess.guid = sess.guid or uuid.uuid4().hex
            sess.nat_type = int(req.get("NatType") or 0)
            self._enter_room(sess, rc, "relay", oid, {"OwnerIndex": oid, "Guid": sess.guid, "EnterTime": hdr["Now"], "UserInfo": sess.user_info})
            self._send(
                sess,
                "CSCreateSessionResponse",
                {"Header": hdr, "Ip": self.public_host(), "Port": str(self.port()), "Guid": sess.guid},
                seq=seq,
            )
            return

        if mname == "CSCreateRoomRequest":
            rc = str(req.get("RoomCode") or self._new_room_code("RM"))
            sess.guid = sess.guid or uuid.uuid4().hex
            _room, mem_items = self._enter_room(
                sess, rc, "relay", oid,
                {"OwnerIndex": oid, "Guid": sess.guid, "EnterTime": hdr["Now"], "UserInfo": sess.user_info},
            )
            self._send(
                sess,
                "CSCreateRoomResponse",
                {
                    "Header": hdr,
                    "RoomCode": rc,
                    "User": [{"OwnerIndex": int(k), "Guid": str(v.get("Guid") or ""), "EnterTime": int(v.get("EnterTime") or hdr["Now"])} for k, v in mem_items],
                },
                seq=seq,
            )
            return

        if mname == "CSGameReadyRequest":
            rc = sess.room_code
            self._broadcast_room(rc, "SCGameReadyRequest", {"Header": hdr, "OwnerIndex": oid, "State": 1}, seq=seq)
            self._broadcast_room(rc, "SCGameStartRequest", {"Header": hdr, "StartTime": hdr["Now"]}, seq=seq)
            return

        if mname == "CSGameExitRequest":
            rc = sess.room_code
            self._send(sess, "CSGameExitResponse", {"Header": hdr, "State": 1}, seq=seq)
            self._broadcast_room(rc, "SCGameExitRequest", {"Header": hdr, "OwnerIndex": oid, "State": 1}, seq=seq, exclude_owner=oid)
            self._leave_room(sess, rc)
            return

        if mname == "CSRelayRequest":
            rc = self._resolve_room_code(sess, str(req.get("Guid") or ""))
            raw_b = req.get("Bytes") or b""
            self._broadcast_room(
                rc,
                "SCRelayRequest",
                {"Header": make_header(sess.user_info, 0), "OwnerIndex": oid, "Bytes": raw_b},
                seq=seq,
                exclude_owner=oid,
            )
            return

        if mname == "CSRelayToUserRequest":
            target = int(req.get("RecvOwnerIndex") or 0)
            with self._lock:
                target_sess = self.by_owner.get(target)
            if target_sess:
                self._send(
                    target_sess,
                    "SCRelayToUserRequest",
                    {"Header": make_header(sess.user_info, 0), "OwnerIndex": oid, "Bytes": req.get("Bytes") or b""},
                    seq=seq,
                )
            return

        if mname in ("CSSquareEnterChannelRequest", "CSSquareEnterRoomRequest"):
            rc = str(req.get("RoomCode") or req.get("ChannelId") or "SQ_1")
            sess.guid = sess.guid or uuid.uuid4().hex
            self._enter_room(sess, rc, "square", oid, {"UserInfo": sess.user_info, "Guid": sess.guid, "EnterTime": hdr["Now"]})
            self._send(sess, mname.replace("Request", "Response"), {"Header": hdr}, seq=seq)
            return

        if mname == "CSAvatarStateUpdateRequest":
            rc = self._resolve_room_code(sess, str(req.get("Guid") or ""))
            if req.get("IsBroadCast"):
                sq_info = dict(req.get("Info") or {})
                sq_info.setdefault("OwnerIndex", oid)
                self._broadcast_room(rc, "SCSqueareStateUpdateRequest", {"Header": hdr, "Info": [sq_info]}, seq=seq, exclude_owner=oid)
            return

        if mname == "CSFishingAvatarStateUpdateRequest":
            rc = self._resolve_room_code(sess, str(req.get("Guid") or ""))
            if req.get("IsBroadCast"):
                self._broadcast_room(
                    rc,
                    "SCFishingAvatarStateUpdateRequest",
                    {"Header": hdr, "OwnerIndex": oid, "Info": req.get("Info") or {}},
                    seq=seq,
                    exclude_owner=oid,
                )
            return

        # 6. 小游戏匹配 / 钓鱼 / 动作 / 广场房间管理
        if mname == "CSMiniGameRelayServerInfoRequest":
            self._send(
                sess,
                "CSMiniGameRelayServerInfoResponse",
                {"Header": hdr, "ServerInfo": [{"Region": "LOCAL", "Ip": self.public_host(), "Port": self.port()}]},
                seq=seq,
            )
            return

        if mname in ("CSFishingMatchingCreateRoomRequest", "CSFishingMatchingAutoMatchRequest", "CSFishingMatchingJoinRoomRequest", "CSFishingMatchingReconnectRoomRequest"):
            rc = str(req.get("RoomCode") or "")
            if not rc:
                if "AutoMatch" in mname:
                    with self._lock:
                        existing = [r.room_code for r in self.rooms.values() if r.kind == "fishing"]
                    rc = existing[0] if existing else self._new_room_code("FISH")
                else:
                    rc = self._new_room_code("FISH")
            sess.guid = sess.guid or uuid.uuid4().hex
            room, mem_items = self._enter_room(
                sess,
                rc,
                "fishing",
                oid,
                {"UserInfo": sess.user_info, "IsRoomMaster": False, "EnterTime": hdr["Now"], "Guid": sess.guid},
                map_id=int(req.get("MapId") or 0),
                boat_level=int(req.get("BoatLevel") or 0),
                boat_skin_id=int(req.get("BoatSkinId") or 0),
            )
            users = [{"UserInfo": m["UserInfo"], "IsRoomMaster": bool(m["IsRoomMaster"]), "EnterTime": int(m["EnterTime"]), "Guid": m["Guid"], "AvatarUseInfo": {"OwnerIndex": int(k)}} for k, m in mem_items]
            resp_name = mname.replace("Request", "Response")
            self._send(sess, resp_name, {"Header": hdr, "RoomCode": rc, "FishingMatchingUserInfo": users, "MapId": room.map_id, "BoatLevel": room.boat_level, "BoatSkinId": room.boat_skin_id}, seq=seq)
            return

        if mname == "CSFishingEnterRoomRequest":
            rc = str(req.get("RoomCode") or sess.room_code or self._new_room_code("FISH"))
            sess.guid = sess.guid or uuid.uuid4().hex
            room, mem_items = self._enter_room(
                sess,
                rc,
                "fishing",
                oid,
                {"UserInfo": sess.user_info, "IsRoomMaster": False, "EnterTime": hdr["Now"], "Guid": sess.guid},
            )
            finfo = [{"UserInfo": m["UserInfo"], "RodId": 1, "AvatarUseInfo": {"OwnerIndex": int(k)}} for k, m in mem_items]
            self._send(sess, "CSFishingEnterRoomResponse", {"Header": hdr, "FishingInfo": finfo, "BuffInfo": [], "StartTime": room.created_at}, seq=seq)
            return

        if mname in ("CSFishingMatchingExitRoomRequest", "CSFishingExitUserRequest"):
            rc = sess.room_code
            self._leave_room(sess, rc)
            self._send(sess, mname.replace("Request", "Response"), {"Header": hdr}, seq=seq)
            return

        if mname == "CSMiniGameDefenseMatchingRequest":
            rc = str(req.get("RoomCode") or self._new_room_code("DEF"))
            sess.guid = sess.guid or uuid.uuid4().hex
            _room, mem_items = self._enter_room(
                sess,
                rc,
                "defense",
                oid,
                {"UserInfo": sess.user_info, "IsRoomMaster": False, "EnterTime": hdr["Now"], "Guid": sess.guid},
            )
            users = [{"UserInfo": m["UserInfo"], "IsRoomMaster": bool(m["IsRoomMaster"]), "EnterTime": int(m["EnterTime"]), "Guid": m["Guid"]} for _k, m in mem_items]
            self._send(sess, "CSMiniGameDefenseMatchingResponse", {"Header": hdr, "MatchingType": int(req.get("MatchingType") or 1), "RoomCode": rc, "MatchingUserInfo": users}, seq=seq)
            self._send(sess, "SCGameMatchingCompleteRequest", {"Header": hdr, "RoomCode": rc, "MatchingUserInfo": users, "ServerIp": self.public_host(), "ServerTCPPort": str(self.port()), "ServerUDPPort": str(self.port())}, seq=seq)
            return

        if mname in ("CSMiniGameActionMatchingCreateRoomRequest", "CSMiniGameActionMatchingAutoMatchRequest", "CSMiniGameActionMatchingJoinRoomRequest", "CSMiniGameActionMatchingReconnectRequest"):
            rc = str(req.get("RoomCode") or self._new_room_code("ACT"))
            sess.guid = sess.guid or uuid.uuid4().hex
            room, mem_items = self._enter_room(
                sess,
                rc,
                "action",
                oid,
                {"UserInfo": sess.user_info, "IsRoomMaster": False, "EnterTime": hdr["Now"], "Guid": sess.guid, "ActionChar": int(req.get("ActionChar") or 1)},
                action_monster=int(req.get("ActionMonster") or 0),
            )
            users = [{"UserInfo": m["UserInfo"], "IsRoomMaster": bool(m["IsRoomMaster"]), "EnterTime": int(m["EnterTime"]), "Guid": m["Guid"], "ActionChar": int(m.get("ActionChar") or 1)} for _k, m in mem_items]
            self._send(sess, mname.replace("Request", "Response"), {"Header": hdr, "MatchingType": int(req.get("MatchingType") or 2), "RoomCode": rc, "ActionMatchingUserInfo": users, "ActionMonster": room.action_monster}, seq=seq)
            return

        # 7. 兜底通用 CS*Request -> CS*Response（仅回 CommonHeader ACK，防止客户端协程超时）
        if mname.endswith("Request"):
            cand = mname[:-len("Request")] + "Response"
            if msg_id(cand) > 0:
                self._send(sess, cand, {"Header": hdr}, seq=seq)

    # ------------------------------------------------------------------ UDP 处理
    def handle_udp_datagram(self, data: bytes, addr: tuple[str, int]) -> None:
        if len(data) < HEADER_STRUCT.size or self.udp_transport is None:
            return
        mid, mlen, seq, owner_idx = HEADER_STRUCT.unpack(data[:HEADER_STRUCT.size])
        payload = data[HEADER_STRUCT.size:HEADER_STRUCT.size + mlen]
        mname = msg_name(mid)
        if not mname:
            return
        req = decode_tcp_msg(mname, payload)
        uinfo = dict((req.get("Header") or {}).get("UserInfo") or {})
        oid = int(uinfo.get("OwnerIndex") or owner_idx or 0)
        hdr = make_header(uinfo, 0)

        def _reply_udp(resp_name: str, body: dict | None) -> None:
            if self.udp_transport is not None:
                self.udp_transport.sendto(pack_frame(resp_name, body, seq=seq, owner_index=oid), addr)

        if mname == "CSUDPVerifyRequest":
            _reply_udp("CSUDPVerifyResponse", {"Header": hdr})
            return
        if mname == "CSStunUDPRequest":
            _reply_udp("CSStunUDPResponse", {"Header": hdr, "Ip": str(addr[0]), "Port": str(addr[1])})
            return
        if mname == "CSRelayServerPingUDPRequest":
            _reply_udp("CSRelayServerPingUDPResponse", {"Header": hdr, "SendTime": int(req.get("SendTime") or hdr["Now"])})
            return
        if mname == "CSCreateSessionUDPRequest":
            rc = str(req.get("RoomCode") or "UDP_DEFAULT")
            nat = int(req.get("NatType") or 0)
            if oid > 0:
                with self._lock:
                    self.udp_peers[oid] = (addr, rc, nat)
            _reply_udp("CSCreateSessionUDPResponse", {"Header": hdr, "Ip": str(addr[0]), "Port": str(addr[1]), "Guid": rc})
            return
        if mname in ("CSNatUpdateUDPRequest", "CSRoomUserUDPRequest"):
            with self._lock:
                prev = self.udp_peers.get(oid, (addr, "", 0))
                rc = str(req.get("Guid") or prev[1])
                if oid > 0 and rc:
                    nat = int(req.get("NatType") or prev[2])
                    self.udp_peers[oid] = (addr, rc, nat)
                room_users = [
                    {"OwnerIndex": int(k), "Ip": str(p_addr[0]), "Port": str(p_addr[1]), "NatType": int(p_nat)}
                    for k, (p_addr, p_rc, p_nat) in self.udp_peers.items()
                    if p_rc == rc
                ]
            if mname == "CSRoomUserUDPRequest":
                _reply_udp("CSRoomUserUDPResponse", {"Header": hdr, "UserInfo": room_users})
            else:
                me = next((u for u in room_users if u["OwnerIndex"] == oid), {"OwnerIndex": oid, "Ip": str(addr[0]), "Port": str(addr[1]), "NatType": int(req.get("NatType") or 0)})
                _reply_udp("CSNatUpdateUDPResponse", {"Header": hdr, "UserInfo": me})
            return
        if mname == "CSRelayUDPRequest":
            with self._lock:
                rc = str(req.get("Guid") or (self.udp_peers.get(oid, (None, "", 0))[1]))
                peers = list(self.udp_peers.items())
            raw_b = req.get("Bytes") or b""
            frame = pack_frame("SCRelayUDPRequest", {"Header": hdr, "OwnerIndex": oid, "Bytes": raw_b}, seq=seq, owner_index=oid)
            for k, (p_addr, p_rc, _) in peers:
                if k != oid and p_rc == rc and self.udp_transport is not None:
                    self.udp_transport.sendto(frame, p_addr)
            return
        if mname == "CSRelayToUserUDPRequest":
            target = int(req.get("RecvOwnerIndex") or 0)
            with self._lock:
                peer = self.udp_peers.get(target)
            if peer and self.udp_transport is not None:
                frame = pack_frame("SCRelayToUserUDPRequest", {"Header": hdr, "OwnerIndex": oid, "Bytes": req.get("Bytes") or b""}, seq=seq, owner_index=oid)
                self.udp_transport.sendto(frame, peer[0])
            return

    # ------------------------------------------------------------------ 生命周期
    async def _run_servers(self) -> None:
        host = str(config.get("tcp_gateway.host", "0.0.0.0") or "0.0.0.0")
        port = self.port()
        loop = asyncio.get_running_loop()
        self.tcp_server = await asyncio.start_server(self.handle_tcp_client, host, port)
        gw = self

        class _UdpProto(asyncio.DatagramProtocol):
            def connection_made(self, transport: asyncio.BaseTransport) -> None:
                gw.udp_transport = transport  # type: ignore[assignment]

            def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
                try:
                    gw.handle_udp_datagram(data, addr)
                except Exception as e:
                    print(f"[tcp_gateway] udp datagram error: {e}", file=sys.stderr)

        try:
            await loop.create_datagram_endpoint(_UdpProto, local_addr=(host, port))
        except Exception:
            self.tcp_server.close()
            try:
                await self.tcp_server.wait_closed()
            except Exception:
                pass
            raise
        print(f"[tcp_gateway] listening on TCP+UDP {host}:{port}", flush=True)
        async with self.tcp_server:
            await self.tcp_server.serve_forever()

    def start_in_background(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        load_tcp_schema()

        def _worker() -> None:
            loop = asyncio.new_event_loop()
            self.loop = loop
            asyncio.set_event_loop(loop)
            try:
                loop.run_until_complete(self._run_servers())
            except Exception as e:
                print(f"[tcp_gateway] stopped: {e}", flush=True)
            finally:
                store.reset_thread_conn()

        self._thread = threading.Thread(target=_worker, name="BD2TcpGateway", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self.loop is None:
            return
        try:
            if self.tcp_server is not None and not self.loop.is_closed():
                self.loop.call_soon_threadsafe(self.tcp_server.close)
            if self.udp_transport is not None and not self.loop.is_closed():
                self.loop.call_soon_threadsafe(self.udp_transport.close)
        except Exception:
            pass


_GATEWAY = RealtimeGateway()


def start_in_background() -> None:
    _GATEWAY.start_in_background()


def stop() -> None:
    _GATEWAY.stop()


def list_fishing_rooms() -> list[dict]:
    return _GATEWAY.list_fishing_rooms()


def get_stats() -> dict:
    return _GATEWAY.stats()
