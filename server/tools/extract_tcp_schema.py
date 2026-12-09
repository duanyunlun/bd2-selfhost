# -*- coding: utf-8 -*-
"""从 decompiled/Assembly-CSharp/Network/TCP/*Reflection.cs 提取 TCP/UDP Protobuf Schema 到 server/data/tcp_schema.json。"""
from __future__ import annotations

import base64
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TCP_DECOMPILED = ROOT.parent / "decompiled" / "Assembly-CSharp" / "Network" / "TCP"
OUT_PATH = ROOT / "data" / "tcp_schema.json"

FIELD_TYPE_MAP = {
    1: "double",
    2: "float",
    3: "int64",
    4: "uint64",
    5: "int32",
    6: "uint64",   # fixed64
    7: "uint32",   # fixed32
    8: "bool",
    9: "string",
    11: "message",
    12: "bytes",
    13: "uint32",
    14: "enum",
    15: "int32",   # sfixed32
    16: "int64",   # sfixed64
    17: "int32",   # sint32 (handled as varint unless marked; proto3 descriptor records type=17)
    18: "int64",   # sint64
}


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
    raise ValueError(f"Unsupported wire type {wt}")


def _iter_fields(buf: bytes):
    i = 0
    n = len(buf)
    while i < n:
        key, i = _read_varint(buf, i)
        num = key >> 3
        wt = key & 7
        if wt == 0:
            val, i = _read_varint(buf, i)
        elif wt == 1:
            val = buf[i:i + 8]
            i += 8
        elif wt == 2:
            ln, i = _read_varint(buf, i)
            val = buf[i:i + ln]
            i += ln
        elif wt == 5:
            val = buf[i:i + 4]
            i += 4
        else:
            raise ValueError(f"Unknown wt={wt}")
        yield num, wt, val


def _to_pascal(name: str) -> str:
    if not name:
        return name
    parts = [p for p in name.split("_") if p]
    return "".join(p[0].upper() + p[1:] for p in parts)


def _decode_enum(buf: bytes) -> tuple[str, dict[str, int]]:
    ename = ""
    values: dict[str, int] = {}
    for num, wt, val in _iter_fields(buf):
        if num == 1 and wt == 2:
            ename = val.decode("utf-8", "replace")
        elif num == 2 and wt == 2:
            vname, vnum = "", 0
            for v_n, v_w, v_val in _iter_fields(val):
                if v_n == 1 and v_w == 2:
                    vname = v_val.decode("utf-8", "replace")
                elif v_n == 2 and v_w == 0:
                    # int32 signed two's complement if >= 2^31
                    vnum = int(v_val)
                    if vnum >= 0x80000000:
                        vnum -= 0x100000000
            if vname:
                values[vname] = vnum
    return ename, values


def _decode_field(buf: bytes) -> dict:
    info = {"name": "", "number": 0, "label": 1, "type": 5, "type_name": "", "json_name": ""}
    for num, wt, val in _iter_fields(buf):
        if num == 1 and wt == 2:
            info["name"] = val.decode("utf-8", "replace")
        elif num == 3 and wt == 0:
            info["number"] = int(val)
        elif num == 4 and wt == 0:
            info["label"] = int(val)
        elif num == 5 and wt == 0:
            info["type"] = int(val)
        elif num == 6 and wt == 2:
            info["type_name"] = val.decode("utf-8", "replace")
        elif num == 10 and wt == 2:
            info["json_name"] = val.decode("utf-8", "replace")
    return info


def _decode_descriptor(buf: bytes, prefix: str = "", clr_props: dict[str, list[str]] | None = None):
    mname = ""
    raw_fields: list[dict] = []
    nested_msgs: list[bytes] = []
    nested_enums: list[bytes] = []
    is_map_entry = False

    for num, wt, val in _iter_fields(buf):
        if num == 1 and wt == 2:
            mname = val.decode("utf-8", "replace")
        elif num == 2 and wt == 2:
            raw_fields.append(_decode_field(val))
        elif num == 3 and wt == 2:
            nested_msgs.append(val)
        elif num == 4 and wt == 2:
            nested_enums.append(val)
        elif num == 7 and wt == 2:
            for o_n, o_w, o_val in _iter_fields(val):
                if o_n == 7 and o_w == 0 and int(o_val) == 1:
                    is_map_entry = True

    full_name = f"{prefix}.{mname}" if prefix else mname
    out_msgs: dict[str, dict] = {}
    out_enums: dict[str, dict[str, int]] = {}

    for eb in nested_enums:
        en, ev = _decode_enum(eb)
        if en:
            out_enums[f"{full_name}.{en}"] = ev

    map_entries: dict[str, dict] = {}
    for nb in nested_msgs:
        sub_m, sub_e = _decode_descriptor(nb, full_name, clr_props)
        out_msgs.update(sub_m)
        out_enums.update(sub_e)

    prop_names = (clr_props or {}).get(mname) or []
    fields_out: dict[str, dict] = {}
    for idx, f in enumerate(raw_fields):
        # Resolve exact C# property name when available
        pname = prop_names[idx] if idx < len(prop_names) else _to_pascal(f["name"])
        base_type = FIELD_TYPE_MAP.get(f["type"], "int32")
        tname = f["type_name"]
        if tname.startswith(".Network.TCP."):
            tname = tname[len(".Network.TCP."):]
        elif tname.startswith("."):
            tname = tname[1:]

        if base_type == "message":
            ftype = f"message:{tname}"
        elif base_type == "enum":
            ftype = f"enum:{tname}"
        elif f["type"] == 17:
            ftype = "sint32"
        elif f["type"] == 18:
            ftype = "sint64"
        else:
            ftype = base_type

        if f["label"] == 3:
            ftype = f"repeated:{ftype}"

        fields_out[str(f["number"])] = {
            "name": pname,
            "proto_name": f["name"],
            "type": ftype,
        }

    out_msgs[full_name] = {
        "fields": fields_out,
        **({"map_entry": True} if is_map_entry else {}),
    }
    return out_msgs, out_enums


def _parse_clr_props(cs_text: str) -> dict[str, list[str]]:
    props: dict[str, list[str]] = {}
    pat = re.compile(
        r"new GeneratedClrTypeInfo\(typeof\(([A-Za-z0-9_.]+)\),\s*[^,]+,\s*new string\[\]\s*\{([^}]*)\}"
    )
    for m in pat.finditer(cs_text):
        cls = m.group(1).split(".")[-1]
        items = re.findall(r'"([^"]+)"', m.group(2))
        props[cls] = items
    return props


def _extract_b64(cs_text: str) -> bytes:
    m = re.search(
        r"FromGeneratedCode\(Convert\.FromBase64String\((.*?)\)\s*,\s*new FileDescriptor\[",
        cs_text,
        re.S,
    )
    if not m:
        raise ValueError("Cannot locate FromBase64String block")
    chunks = re.findall(r'"([^"]*)"', m.group(1))
    return base64.b64decode("".join(chunks))


def _decode_file_descriptor(buf: bytes, clr_props: dict[str, list[str]]):
    msgs: dict[str, dict] = {}
    enums: dict[str, dict[str, int]] = {}
    for num, wt, val in _iter_fields(buf):
        if num == 4 and wt == 2:
            m, e = _decode_descriptor(val, "", clr_props)
            msgs.update(m)
            enums.update(e)
        elif num == 5 and wt == 2:
            en, ev = _decode_enum(val)
            if en:
                enums[en] = ev
    return msgs, enums


def main() -> int:
    if not TCP_DECOMPILED.exists():
        print(f"ERROR: {TCP_DECOMPILED} not found", file=sys.stderr)
        return 1

    all_msgs: dict[str, dict] = {}
    all_enums: dict[str, dict[str, int]] = {}

    files = sorted(TCP_DECOMPILED.glob("*Reflection.cs"))
    for p in files:
        txt = p.read_text(encoding="utf-8", errors="replace")
        raw = _extract_b64(txt)
        clr = _parse_clr_props(txt)
        msgs, enums = _decode_file_descriptor(raw, clr)
        all_msgs.update(msgs)
        all_enums.update(enums)

    # Parse exact C# enum names from ENetMsg.cs when present
    enet_cs_path = TCP_DECOMPILED / "ENetMsg.cs"
    enet_cs_enum: dict[str, int] = {}
    if enet_cs_path.exists():
        etxt = enet_cs_path.read_text(encoding="utf-8", errors="replace")
        for m in re.finditer(r"OriginalName\(\"[^\"]+\"\)\]\s*\n\s*([A-Za-z0-9_]+)(?:\s*=\s*(\d+))?\s*,?", etxt):
            cname = m.group(1)
            if m.group(2) is not None:
                cur_val = int(m.group(2))
            else:
                cur_val = len(enet_cs_enum)
            enet_cs_enum[cname] = cur_val
        # Handle initial None without explicit number or explicit "= 0"
        if "None" not in enet_cs_enum:
            m_all = re.findall(r"^\s*([A-Za-z0-9_]+)(?:\s*=\s*(\d+))?,?\s*$", etxt, re.M)
            val_counter = 0
            for cname, explicit in m_all:
                if cname in ("namespace", "public", "enum"):
                    continue
                if explicit:
                    val_counter = int(explicit)
                enet_cs_enum[cname] = val_counter
                val_counter += 1

    enet_proto = all_enums.get("ENetMsg", {})
    enet = enet_cs_enum or enet_proto
    if enet_cs_enum:
        all_enums["ENetMsg"] = enet_cs_enum

    norm_msg_lookup = {k.lower(): k for k in all_msgs}
    msg_id_to_name: dict[str, str] = {}
    name_to_msg_id: dict[str, int] = dict(enet)
    unmapped: list[str] = []

    for enum_name, mid in sorted(enet.items(), key=lambda x: x[1]):
        if mid <= 0:
            continue
        norm = enum_name.replace("_", "").lower()
        exact = enum_name if enum_name in all_msgs else norm_msg_lookup.get(norm)
        if exact:
            msg_id_to_name[str(mid)] = exact
            name_to_msg_id.setdefault(exact, mid)
        else:
            unmapped.append(f"{mid}:{enum_name}")

    doc = {
        "source": str(TCP_DECOMPILED),
        "reflection_files": len(files),
        "message_count": len(all_msgs),
        "enum_count": len(all_enums),
        "enetmsg_count": len(enet),
        "unmapped_enetmsg": unmapped,
        "msg_id_to_name": msg_id_to_name,
        "name_to_msg_id": name_to_msg_id,
        "enums": all_enums,
        "messages": all_msgs,
    }
    OUT_PATH.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"Extracted {len(files)} reflection files -> {OUT_PATH}: "
        f"messages={len(all_msgs)}, enums={len(all_enums)}, "
        f"ENetMsg={len(enet)}, mapped={len(msg_id_to_name)}, unmapped={len(unmapped)}"
    )
    if unmapped:
        print("Unmapped ENetMsg:", unmapped[:20])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
