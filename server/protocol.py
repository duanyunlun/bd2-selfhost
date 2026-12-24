# -*- coding: utf-8 -*-
"""BD2 协议层：schema 驱动的 protobuf 编解码 + AES-256-CBC + 响应信封。

所有结论均来自真实客户端反编译（见 docs/PROGRESS.md 引用的资料）：

* 传输：HTTP PUT，路径 = base + 消息名去掉 "Request"（base 必须以 "/" 结尾）
* 请求体：Base64( AES256CBC_PKCS7( Base64(protobuf) ) )
* 响应体：JSON 信封
      {packetCode, errorType, errorMessage, length, data, serverNowTime, notify, ip}
* 响应 data：Base64( AES256CBC_PKCS7( Base64(protobuf) ) )，length = 内层 base64 的字符数
* 不加密的 4 个包：MaintenanceInfo / ServerInfo / ServerNowTime / NoticeInfo
* LoginUser / JoinUser 用固定 key "abcdefghijkrstuv024680wxyzlmnopq"
* AES：CBC / IV = 16 个 0x00 / key = UTF8(UserKey)（必须 32 字节）

与旧实现（server/proto_codec.py）的差异（均为 bug 修复）：
  * float/double 的 tag 用 varint 写入（旧实现 struct.pack("<B") 在字段号 >= 32 时溢出）
  * 未知消息返回空消息而不是抛异常（164 个 *Response 在 schema 里没有定义）
  * 解码支持 packed repeated enum/bool，map 字段降级为原始 bytes（并记录告警）
"""
from __future__ import annotations

import base64
import json
import os
import struct
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(HERE, "data")

# ------------------------------------------------------------------ 常量
IV = b"\x00" * 16                                     # NetworkManager.cs:1178
FIXED_KEY = "abcdefghijkrstuv024680wxyzlmnopq"        # LoginUser / JoinUser 专用
PLAIN_PACKETS = frozenset({"MaintenanceInfo", "ServerInfo", "ServerNowTime", "NoticeInfo"})
FIXED_KEY_PACKETS = frozenset({"LoginUser", "JoinUser"})

_schema = None
_schema_lock = threading.Lock()


# ------------------------------------------------------------------ schema
def schema() -> dict:
    global _schema
    if _schema is None:
        with _schema_lock:
            if _schema is None:
                with open(os.path.join(DATA_DIR, "schema.json"), encoding="utf-8") as f:
                    _schema = json.load(f)["messages"]
    return _schema


def has_message(name: str) -> bool:
    return name in schema()


def response_name(endpoint: str) -> str:
    """CharInfo -> CharInfoResponse（若已经带 Response 则原样返回）。"""
    if endpoint.endswith("Response"):
        return endpoint
    return endpoint + "Response"


def request_name(endpoint: str) -> str:
    if endpoint.endswith("Request"):
        return endpoint
    return endpoint + "Request"


# ------------------------------------------------------------------ varint
def write_varint(out: bytearray, v: int) -> None:
    if v < 0:
        v += 1 << 64
    while True:
        b = v & 0x7F
        v >>= 7
        if v:
            out.append(b | 0x80)
        else:
            out.append(b)
            return


def read_varint(buf: bytes, i: int):
    shift = 0
    result = 0
    while True:
        b = buf[i]
        i += 1
        result |= (b & 0x7F) << shift
        if not (b & 0x80):
            return result, i
        shift += 7


# ------------------------------------------------------------------ 编码
def encode(msg_name: str, data: dict | None) -> bytes:
    """按 schema 编码。schema 里没有的消息（空 Response）编码成 0 字节。

    与官方 C# 序列化一致：**默认值字段不写入**（proto3 语义），否则响应会凭空变长，
    客户端虽然能解析，但和真实样本对不上。
    """
    spec = schema().get(msg_name)
    if spec is None:
        if data:
            raise KeyError(f"schema 中无此消息类型: {msg_name}")
        return b""
    if msg_name == "EquipBaseInfo" and isinstance(data, dict) and not isinstance(data.get("PrivateOption"), dict):
        data = dict(data)
        data["PrivateOption"] = {}
    if msg_name == "QuestClearResponse" and isinstance(data, dict) and not isinstance(data.get("QuestInfo"), dict):
        data = dict(data)
        data["QuestInfo"] = {}
    out = bytearray()
    for num_s, f in spec["fields"].items():
        key = f["name"]
        if not isinstance(data, dict) or key not in data or data[key] is None:
            continue
        if _is_default(f["type"], data[key]):
            continue
        _encode_field(out, int(num_s), f["type"], data[key])
    return bytes(out)


def _is_default(ftype: str, v) -> bool:
    if ftype.startswith("repeated:"):
        return not v
    if ftype == "map":
        return not v
    if ftype.startswith("message:"):
        return not isinstance(v, dict)
    if ftype in ("string", "bytes"):
        return v == "" or v == b""
    if ftype in ("float", "double"):
        return float(v) == 0.0
    if ftype == "bool":
        return not v
    if ftype.startswith("enum:"):
        return int(v) == 0
    return int(v) == 0


def _encode_field(out: bytearray, num: int, ftype: str, value) -> None:
    if ftype.startswith("repeated:"):
        inner = ftype[len("repeated:"):]
        if isinstance(value, (str, bytes, dict)) or not hasattr(value, "__iter__"):
            value = [value]          # 手写状态里写成单值也能容错
        for v in value:
            _encode_single(out, num, inner, v)
        return
    if ftype == "map":
        # schema 里 map 丢失了 key/value 类型，无法可靠编码：跳过并让上层知晓
        _warn(f"map 字段 {num} 未编码（schema 缺 key/value 类型）")
        return
    _encode_single(out, num, ftype, value)


def _encode_single(out: bytearray, num: int, ftype: str, value) -> None:
    if ftype.startswith("message:"):
        body = encode(ftype[len("message:"):], value if isinstance(value, dict) else {})
        write_varint(out, (num << 3) | 2)
        write_varint(out, len(body))
        out += body
    elif ftype.startswith("enum:"):
        write_varint(out, (num << 3) | 0)
        write_varint(out, int(value))
    elif ftype == "string":
        b = value.encode("utf-8") if isinstance(value, str) else bytes(value)
        write_varint(out, (num << 3) | 2)
        write_varint(out, len(b))
        out += b
    elif ftype == "bytes":
        b = value.encode("utf-8") if isinstance(value, str) else bytes(value)
        write_varint(out, (num << 3) | 2)
        write_varint(out, len(b))
        out += b
    elif ftype == "float":
        write_varint(out, (num << 3) | 5)
        out += struct.pack("<f", float(value))
    elif ftype == "double":
        write_varint(out, (num << 3) | 1)
        out += struct.pack("<d", float(value))
    elif ftype == "bool":
        write_varint(out, (num << 3) | 0)
        write_varint(out, 1 if value else 0)
    else:  # int32 / int64 / uint32 / uint64
        write_varint(out, (num << 3) | 0)
        write_varint(out, int(value))


# ------------------------------------------------------------------ 解码
def decode(msg_name: str, buf: bytes) -> dict:
    spec = schema().get(msg_name)
    if spec is None:
        return {}
    fields = {int(k): v for k, v in spec["fields"].items()}
    out: dict = {}
    i = 0
    n = len(buf)
    while i < n:
        key, i = read_varint(buf, i)
        num = key >> 3
        wt = key & 7
        f = fields.get(num)
        if f is None:
            i = _skip(buf, i, wt)
            continue
        ftype = f["type"]
        name = f["name"]
        if ftype == "map":
            # 类型信息缺失：保留原始 bytes（不做结构解释）
            if wt == 2:
                ln, i = read_varint(buf, i)
                out.setdefault(name, []).append(_b64(buf[i:i + ln]))
                i += ln
            else:
                i = _skip(buf, i, wt)
            continue
        if ftype.startswith("repeated:"):
            inner = ftype[len("repeated:"):]
            if wt == 2 and inner not in ("string", "bytes") and not inner.startswith("message:"):
                ln, i = read_varint(buf, i)
                end = i + ln
                vals = out.setdefault(name, [])
                while i < end:
                    v, i = read_varint(buf, i)
                    vals.append(bool(v) if inner == "bool" else v)
            else:
                v, i = _read_value(buf, i, wt, inner)
                out.setdefault(name, []).append(v)
        else:
            v, i = _read_value(buf, i, wt, ftype)
            out[name] = v
    return out


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _read_value(buf: bytes, i: int, wt: int, ftype: str):
    if wt == 0:
        v, i = read_varint(buf, i)
        if ftype == "bool":
            return bool(v), i
        return v, i
    if wt == 1:
        return struct.unpack("<d", buf[i:i + 8])[0], i + 8
    if wt == 5:
        return struct.unpack("<f", buf[i:i + 4])[0], i + 4
    if wt == 2:
        ln, i = read_varint(buf, i)
        raw = buf[i:i + ln]
        i += ln
        if ftype == "string":
            return raw.decode("utf-8", "replace"), i
        if ftype == "bytes":
            return _b64(raw), i
        if ftype.startswith("message:"):
            return decode(ftype[len("message:"):], raw), i
        return _b64(raw), i
    raise ValueError(f"不支持的 wire type {wt}")


def _skip(buf: bytes, i: int, wt: int) -> int:
    if wt == 0:
        _, i = read_varint(buf, i)
        return i
    if wt == 1:
        return i + 8
    if wt == 5:
        return i + 4
    if wt == 2:
        ln, i = read_varint(buf, i)
        return i + ln
    if wt == 3:
        while i < len(buf):
            tag, i = read_varint(buf, i)
            w = tag & 7
            if w == 4:
                return i
            i = _skip(buf, i, w)
        return i
    if wt == 4:
        return i
    raise ValueError(f"不支持跳过 wire type {wt}")


# ------------------------------------------------------------------ 默认值
def fill_defaults(msg_name: str, depth: int = 0, max_depth: int = 4) -> dict:
    """按 schema 生成"字段齐全、值为默认"的消息，避免客户端读 null 崩溃。"""
    spec = schema().get(msg_name)
    if spec is None or depth > max_depth:
        return {}
    out: dict = {}
    for num_s, f in spec["fields"].items():
        t = f["type"]
        name = f["name"]
        if t.startswith("repeated:"):
            out[name] = []
        elif t == "map":
            out[name] = []
        elif t.startswith("message:"):
            # proto3 子消息默认缺省（None），避免把空对象 {} 自动写入所有响应字段
            continue
        elif t == "string":
            out[name] = ""
        elif t == "bytes":
            out[name] = ""
        elif t in ("float", "double"):
            out[name] = 0.0
        elif t == "bool":
            out[name] = False
        else:
            out[name] = 0
    return out


# ------------------------------------------------------------------ AES
class AESCipher:
    """AES-256-CBC，IV 全 0，加密 PKCS7 / 解密按 length 截断。"""

    def __init__(self, iv: bytes = IV):
        if len(iv) != 16:
            raise ValueError("IV 必须是 16 字节")
        self.iv = iv

    def encrypt(self, plaintext: str | bytes, key: str | bytes) -> str:
        from Crypto.Cipher import AES
        from Crypto.Util.Padding import pad

        if isinstance(plaintext, str):
            plaintext = plaintext.encode("utf-8")
        if isinstance(key, str):
            key = key.encode("utf-8")
        if len(key) != 32:
            raise ValueError(f"AES-256 key 必须 32 字节，当前 {len(key)}")
        return base64.b64encode(AES.new(key, AES.MODE_CBC, self.iv).encrypt(
            pad(plaintext, 16))).decode("ascii")

    def decrypt(self, ciphertext_b64: str | bytes, key: str | bytes, length: int | None = None) -> bytes:
        from Crypto.Cipher import AES

        if isinstance(ciphertext_b64, str):
            ciphertext_b64 = ciphertext_b64.encode("ascii")
        if isinstance(key, str):
            key = key.encode("utf-8")
        if len(key) != 32:
            raise ValueError(f"AES-256 key 必须 32 字节，当前 {len(key)}")
        out = AES.new(key, AES.MODE_CBC, self.iv).decrypt(base64.b64decode(ciphertext_b64))
        return out[:length] if length is not None else out


aes = AESCipher()


def strip_pkcs7(raw: bytes) -> bytes:
    """去掉 PKCS7 填充（客户端请求体是加密时填充过的）。"""
    if not raw:
        return raw
    n = raw[-1]
    if 1 <= n <= 16 and raw[-n:] == bytes([n]) * n:
        return raw[:-n]
    return raw


# ------------------------------------------------------------------ 包码
_packet_codes = None


def packet_codes() -> dict:
    global _packet_codes
    if _packet_codes is None:
        path = os.path.join(DATA_DIR, "packet_codes.json")
        try:
            with open(path, encoding="utf-8") as f:
                doc = json.load(f)
            _packet_codes = doc.get("codes", doc)
        except Exception:
            _packet_codes = {}
    return _packet_codes


def packet_code_of(endpoint: str) -> int:
    return int(packet_codes().get(endpoint, 0))


# ------------------------------------------------------------------ 信封
def now_ms() -> int:
    return int(time.time() * 1000)


def _encode_mission_update_info_map(id_vals: dict[int, int]) -> bytes:
    """MissionUpdateInfoMap { map<int32, int32> MissionInfo = 1; }"""
    out = bytearray()
    for mid, val in sorted(id_vals.items()):
        entry = bytearray()
        write_varint(entry, 8)
        write_varint(entry, int(mid))
        write_varint(entry, 16)
        write_varint(entry, int(val))
        write_varint(out, 10)
        write_varint(out, len(entry))
        out += entry
    return bytes(out)


def _encode_event_mission_info_map(grp_map: dict[int, dict[int, int]]) -> bytes:
    """EventMissionInfoMap { map<int32, MissionUpdateInfoMap> MissionGroupInfo = 1; }"""
    out = bytearray()
    for gid, id_vals in sorted(grp_map.items()):
        inner = _encode_mission_update_info_map(id_vals)
        entry = bytearray()
        write_varint(entry, 8)
        write_varint(entry, int(gid))
        write_varint(entry, 18)
        write_varint(entry, len(inner))
        entry += inner
        write_varint(out, 10)
        write_varint(out, len(entry))
        out += entry
    return bytes(out)


def encode_notify(
    notice_seq: int = 0,
    mission_updates: dict[int, dict[int, int]] | None = None,
    event_mission_updates: dict[int, dict[int, dict[int, int]]] | None = None,
) -> bytes:
    """编码 Notify 信封载荷（字段 3/4 为 protobuf map，直接按 C# Proto 定义写入 wire tags）。"""
    out = bytearray()
    if mission_updates:
        for gid, id_vals in sorted(mission_updates.items()):
            if not id_vals:
                continue
            inner = _encode_mission_update_info_map(id_vals)
            entry = bytearray()
            write_varint(entry, 8)
            write_varint(entry, int(gid))
            write_varint(entry, 18)
            write_varint(entry, len(inner))
            entry += inner
            write_varint(out, 26)  # field 3, wire type 2
            write_varint(out, len(entry))
            out += entry
    if event_mission_updates:
        for eid, grp_map in sorted(event_mission_updates.items()):
            if not grp_map:
                continue
            inner = _encode_event_mission_info_map(grp_map)
            entry = bytearray()
            write_varint(entry, 8)
            write_varint(entry, int(eid))
            write_varint(entry, 18)
            write_varint(entry, len(inner))
            entry += inner
            write_varint(out, 34)  # field 4, wire type 2
            write_varint(out, len(entry))
            out += entry
    nseq = int(notice_seq or 0)
    if nseq > 0:
        write_varint(out, 64)  # field 8, wire type 0
        write_varint(out, nseq)
    return bytes(out)


def build_envelope(endpoint: str, *, raw: bytes | None = None, obj: dict | None = None,
                   key: str | None = None, plain: bool | None = None,
                   packet_code: int | None = None, error_type: int = 0,
                   error_message: str = "") -> bytes:
    """构造响应 JSON 信封（bytes）。"""
    name = response_name(endpoint)
    if raw is None:
        if obj is None:
            obj = {}
        try:
            raw = encode(name, obj)
        except KeyError:
            raw = b""

    inner = base64.b64encode(raw).decode("ascii")
    if plain is None:
        plain = endpoint in PLAIN_PACKETS
    if plain:
        data = inner
    else:
        k = FIXED_KEY if endpoint in FIXED_KEY_PACKETS else (key or "")
        if error_type != 0 and not k:
            data = ""
        else:
            data = aes.encrypt(inner, k)

    notify_b64 = ""
    if not plain and error_type == 0:
        try:
            import live_ops
            nseq = int(live_ops.get_notice_seq() or 0) if endpoint not in FIXED_KEY_PACKETS else 0
            m_upd = None
            ev_upd = None
            try:
                import context
                ctx = context.current_context()
                if ctx is not None:
                    if getattr(ctx, "pending_mission_updates", None):
                        m_upd = {k: dict(v) for k, v in ctx.pending_mission_updates.items()}
                        ctx.pending_mission_updates.clear()
                    if getattr(ctx, "pending_event_mission_updates", None):
                        ev_upd = {
                            ek: {gk: dict(gv) for gk, gv in ev.items()}
                            for ek, ev in ctx.pending_event_mission_updates.items()
                        }
                        ctx.pending_event_mission_updates.clear()
            except Exception:
                pass
            if nseq > 0 or m_upd or ev_upd:
                notify_raw = encode_notify(nseq, m_upd, ev_upd)
                if notify_raw:
                    notify_b64 = base64.b64encode(notify_raw).decode("ascii")
        except Exception:
            notify_b64 = ""

    env = {
        "packetCode": packet_code_of(endpoint) if packet_code is None else packet_code,
        "errorType": error_type,
        "errorMessage": error_message,
        "length": len(inner),
        "data": data,
        "serverNowTime": now_ms(),
        "notify": notify_b64,
        "ip": "",
    }
    return json.dumps(env, ensure_ascii=False).encode("utf-8")


def decode_request(endpoint: str, body: bytes, key: str | None = None) -> bytes:
    """把 HTTP 请求体解成 protobuf 字节（失败返回 b""）。"""
    if not body:
        return b""
    text = body.decode("utf-8", "replace").strip()
    try:
        if endpoint in PLAIN_PACKETS:
            return base64.b64decode(text)
        k = FIXED_KEY if endpoint in FIXED_KEY_PACKETS else (key or "")
        inner = strip_pkcs7(aes.decrypt(text, k))
        return base64.b64decode(inner.strip())
    except Exception:
        return b""


def decode_request_strict(endpoint: str, body: bytes, key: str | None = None) -> bytes:
    """严格解码请求体：解密/Base64/填充失败时直接抛异常，而不是静默返回 b""。"""
    if not body:
        return b""
    text = body.decode("utf-8", "strict").strip()
    if not text:
        return b""
    if endpoint in PLAIN_PACKETS:
        return base64.b64decode(text, validate=True)
    k = FIXED_KEY if endpoint in FIXED_KEY_PACKETS else (key or "")
    raw_cipher = base64.b64decode(text, validate=True)
    if not raw_cipher or len(raw_cipher) % 16 != 0:
        raise ValueError(f"invalid ciphertext length={len(raw_cipher)}")
    from Crypto.Cipher import AES
    key_b = k.encode("utf-8") if isinstance(k, str) else k
    if len(key_b) != 32:
        raise ValueError(f"AES-256 key 必须 32 字节，当前 {len(key_b)}")
    decrypted = AES.new(key_b, AES.MODE_CBC, aes.iv).decrypt(raw_cipher)
    pad = decrypted[-1]
    if not (1 <= pad <= 16 and decrypted[-pad:] == bytes([pad]) * pad):
        raise ValueError("invalid PKCS7 padding")
    inner = decrypted[:-pad].strip()
    if not inner:
        return b""
    return base64.b64decode(inner, validate=True)


def parse_request_strict(endpoint: str, body: bytes, key: str | None = None) -> dict:
    raw = decode_request_strict(endpoint, body, key)
    name = request_name(endpoint)
    return decode(name, raw) if raw else {}


def parse_request(endpoint: str, body: bytes, key: str | None = None) -> dict:
    raw = decode_request(endpoint, body, key)
    name = request_name(endpoint)
    try:
        return decode(name, raw) if raw else {}
    except Exception:
        return {}


# ------------------------------------------------------------------ 杂项
_quiet = False


def set_quiet(v: bool) -> None:
    global _quiet
    _quiet = v


def _warn(msg: str) -> None:
    if not _quiet:
        print(f"[protocol] {msg}")
