# -*- coding: utf-8 -*-
"""静态提取客户端全量 RPC 契约（699 接口），生成 `server/data/client_contracts.json`。

从两份真实来源交叉反推：
1. `server/data/schema.json`：全部 *Request / *Response protobuf 字段与类型定义；
2. `decompiled/Assembly-CSharp/`（跳过 `Proto*` 与 `PacketTest.cs`）：客户端真实发包
   （`new *Request`）与收包（`*Response`）位置、实际读取字段、空指针敏感子消息
   （`non_null_submsgs`）、以及关联的 `RawDataManager` 本地配置表。

用法：
    python tools/extract_client_contracts.py
"""
from __future__ import annotations

import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER_DIR = os.path.dirname(HERE)
ROOT_DIR = os.path.dirname(SERVER_DIR)
if SERVER_DIR not in sys.path:
    sys.path.insert(0, SERVER_DIR)

SCHEMA_PATH = os.path.join(SERVER_DIR, "data", "schema.json")
OUT_PATH = os.path.join(SERVER_DIR, "data", "client_contracts.json")
DECOMPILED_DIR = os.path.join(ROOT_DIR, "decompiled", "Assembly-CSharp")

_SCALAR_PREFIXES = ("int", "uint", "sint", "fixed", "sfixed", "float", "double", "bool", "string", "enum:")


def _is_scalar(ftype: str) -> bool:
    return ftype.startswith(_SCALAR_PREFIXES)


def _compatible_scalar(t1: str, t2: str) -> bool:
    if t1 == t2:
        return True
    int_like = {"int32", "int64", "uint32", "uint64", "sint32", "sint64"}
    if (t1 in int_like or t1.startswith("enum:")) and (t2 in int_like or t2.startswith("enum:")):
        return True
    return False


def _subsystem_of(ep: str) -> str:
    low = ep.lower()
    groups = [
        ("Pack/Quest/Field", ("pack", "quest", "field", "map", "waypoint", "skyway", "hunting", "reputation", "statue", "trap", "monster", "story")),
        ("Char/Costume/Deck/Equip", ("char", "costume", "deck", "preset", "talent", "cook", "alchemy", "equip", "food", "pictorial", "solidarity", "awake", "imprint")),
        ("Battle/Combat", ("battle", "stage", "tower", "evilcastle", "monsterhunt", "totalwar", "roguelike", "colosseum", "pvp", "mirror")),
        ("Economy/Shop/Gacha/Mail/Mission", ("shop", "gacha", "mail", "mission", "achievement", "pass", "attendance", "coupon", "cash", "charge", "purchase", "item", "reward", "event", "notice", "mileage", "point")),
        ("Social/Guild/Friend/Chat", ("guild", "friend", "chat", "rank", "user", "profile", "idcard", "support", "recommend", "block", "report")),
        ("Life/MyRoom/Square/Fishing/Dating", ("myroom", "square", "fishing", "dating", "cafeteria", "minigame", "packman", "rhythm", "sichuan", "hopscotch", "bingo", "life", "avatar", "actiongame", "dispatch", "glupy", "interaction", "voice")),
    ]
    for name, kws in groups:
        if any(k in low for k in kws):
            return name
    return "Other/System"


def _implemented_endpoints() -> set[str]:
    import routes
    return set(routes.load_routes().keys())


def _scan_window_fields(chunk: str, fields: dict[str, str]) -> tuple[set[str], set[str], set[str]]:
    """在一段 C# 源码窗口内提取字段读取、显式判空、以及未判空成员解引用。"""
    read: set[str] = set()
    null_checked: set[str] = set()
    derefed: set[str] = set()
    for fname, ftype in fields.items():
        if re.search(rf"(?:\.|->){re.escape(fname)}\b", chunk):
            read.add(fname)
            if ftype.startswith("message:"):
                if re.search(rf"\.{re.escape(fname)}\s*(?:!=|==)\s*null\b|\.{re.escape(fname)}\?\.", chunk):
                    null_checked.add(fname)
                if re.search(rf"\.{re.escape(fname)}\.[A-Za-z_]", chunk):
                    derefed.add(fname)
    return read, null_checked, derefed


def main() -> int:
    with open(SCHEMA_PATH, encoding="utf-8") as f:
        schema = json.load(f)["messages"]

    req_msgs = {k[:-7]: k for k in schema if k.endswith("Request")}
    resp_msgs = {k[:-8]: k for k in schema if k.endswith("Response")}
    all_eps = sorted(set(req_msgs) | set(resp_msgs))
    implemented = _implemented_endpoints()

    req_by_type = {v: k for k, v in req_msgs.items()}
    resp_by_type = {v: k for k, v in resp_msgs.items()}

    ep_data: dict[str, dict] = {}
    for ep in all_eps:
        req_f = {
            f["name"]: f["type"]
            for f in (schema.get(req_msgs.get(ep, ""), {}).get("fields") or {}).values()
        }
        resp_f = {
            f["name"]: f["type"]
            for f in (schema.get(resp_msgs.get(ep, ""), {}).get("fields") or {}).values()
        }
        ep_data[ep] = {
            "endpoint": ep,
            "has_request_schema": ep in req_msgs,
            "has_response_schema": ep in resp_msgs,
            "implemented": ep in implemented,
            "subsystem": _subsystem_of(ep),
            "req_fields": req_f,
            "resp_fields": resp_f,
            "client_send_files": set(),
            "client_recv_files": set(),
            "req_fields_written": set(),
            "resp_fields_read": set(),
            "null_checked_submsgs": set(),
            "derefed_submsgs": set(),
            "non_null_submsgs_handlers": set(),
            "tables_hint": set(),
        }

    req_pat = re.compile(r"\b([A-Z][A-Za-z0-9_]+Request)\b")
    resp_pat = re.compile(r"\b([A-Z][A-Za-z0-9_]+Response)\b")
    table_pat = re.compile(r"\bGet([A-Z][A-Za-z0-9_]+Table)\b")

    cs_count = 0
    for dirpath, dirnames, filenames in os.walk(DECOMPILED_DIR):
        rel_dir = os.path.relpath(dirpath, DECOMPILED_DIR)
        if rel_dir.startswith("Proto"):
            dirnames[:] = []
            continue
        for fn in filenames:
            if not fn.endswith(".cs") or fn == "PacketTest.cs":
                continue
            cs_count += 1
            fp = os.path.join(dirpath, fn)
            rel_path = os.path.relpath(fp, DECOMPILED_DIR).replace("\\", "/")
            txt = open(fp, encoding="utf-8", errors="ignore").read()
            lines = txt.splitlines()

            file_reqs = {m for m in req_pat.findall(txt) if m in req_by_type}
            file_resps = {m for m in resp_pat.findall(txt) if m in resp_by_type}
            if not file_reqs and not file_resps:
                continue

            for rtype in file_reqs:
                ep = req_by_type[rtype]
                d = ep_data[ep]
                if f"new {rtype}" in txt:
                    d["client_send_files"].add(rel_path)
                for idx, l in enumerate(lines):
                    if rtype not in l:
                        continue
                    chunk = "\n".join(lines[idx:min(len(lines), idx + 45)])
                    for fname in d["req_fields"]:
                        if re.search(rf"\b{re.escape(fname)}\s*=|\.{re.escape(fname)}\b", chunk):
                            d["req_fields_written"].add(fname)
                    for tbl in table_pat.findall(chunk):
                        d["tables_hint"].add(tbl)

            for rtype in file_resps:
                ep = resp_by_type[rtype]
                d = ep_data[ep]
                d["client_recv_files"].add(rel_path)
                for idx, l in enumerate(lines):
                    if rtype not in l:
                        continue
                    chunk = "\n".join(lines[idx:min(len(lines), idx + 110)])
                    read, null_chk, derefed = _scan_window_fields(chunk, d["resp_fields"])
                    d["resp_fields_read"].update(read)
                    d["null_checked_submsgs"].update(null_chk)
                    d["derefed_submsgs"].update(derefed)
                    for fname in derefed:
                        if fname not in null_chk:
                            d["non_null_submsgs_handlers"].add(fname)
                    for tbl in table_pat.findall(chunk):
                        d["tables_hint"].add(tbl)

    # 检测 Info / Save(Update/Change) 成对关系
    pair_map: dict[str, set[str]] = {ep: set() for ep in all_eps}
    ep_set = set(all_eps)
    for ep in all_eps:
        if not ep.endswith("Info"):
            continue
        stem = ep[:-4]
        for suf in ("Save", "Update", "Change", "SettingSave", "Use"):
            partner = stem + suf
            if partner in ep_set:
                info_f = set(ep_data[ep]["resp_fields"].keys()) - {"Seq"}
                save_f = set(ep_data[partner]["req_fields"].keys()) - {"Seq"}
                if info_f and save_f and (info_f & save_f):
                    pair_map[ep].add(partner)
                    pair_map[partner].add(ep)

    out_endpoints: dict[str, dict] = {}
    cat_counts: dict[str, int] = {}
    sub_counts: dict[str, int] = {}
    referenced_cnt = 0
    hazard_cnt = 0

    for ep in all_eps:
        d = ep_data[ep]
        req_f = d["req_fields"]
        resp_f = d["resp_fields"]
        echo_fields = [
            fname for fname, ftype in sorted(resp_f.items())
            if _is_scalar(ftype)
            and fname in req_f
            and _is_scalar(req_f[fname])
            and _compatible_scalar(req_f[fname], ftype)
        ]
        singular_submsgs = sorted(k for k, v in resp_f.items() if v.startswith("message:"))
        # 既包含未判空直接解引用 .Field.Sub，也包含“在客户端读取了该奇异子消息但完全没判空”的情况
        unread_or_unchecked = sorted(
            fname for fname in singular_submsgs
            if (fname in d["non_null_submsgs_handlers"])
            or (fname in d["resp_fields_read"] and fname not in d["null_checked_submsgs"])
        )
        has_reward = any(
            v == "message:RewardDBInfoBundle" or k.endswith("RewardInfoBundle")
            for k, v in resp_f.items()
        )

        is_referenced = bool(d["client_send_files"] or d["client_recv_files"])
        if is_referenced:
            referenced_cnt += 1
        if unread_or_unchecked:
            hazard_cnt += 1

        if not is_referenced:
            cat = "dead_unused"
        elif (not d["has_response_schema"]) or (len(resp_f) == 0) or (len(d["resp_fields_read"]) == 0):
            cat = "pure_ack"
        elif has_reward:
            cat = "reward_action"
        elif pair_map[ep]:
            cat = "crud_pair"
        elif ep.endswith(("Info", "List", "Status", "History", "Rank", "Search")):
            cat = "stateful_query"
        else:
            cat = "stateful_action"

        cat_counts[cat] = cat_counts.get(cat, 0) + 1
        sub_counts[d["subsystem"]] = sub_counts.get(d["subsystem"], 0) + 1

        out_endpoints[ep] = {
            "implemented": d["implemented"],
            "subsystem": d["subsystem"],
            "category": cat,
            "has_request_schema": d["has_request_schema"],
            "has_response_schema": d["has_response_schema"],
            "has_reward_bundle": has_reward,
            "req_fields": req_f,
            "resp_fields": resp_f,
            "req_fields_written": sorted(d["req_fields_written"]),
            "resp_fields_read": sorted(d["resp_fields_read"]),
            "singular_submsgs": singular_submsgs,
            "null_checked_submsgs": sorted(d["null_checked_submsgs"]),
            "non_null_submsgs": unread_or_unchecked,
            "echo_fields": echo_fields,
            "crud_pair_with": sorted(pair_map[ep]),
            "tables_hint": sorted(d["tables_hint"]),
            "client_send_files": sorted(d["client_send_files"]),
            "client_recv_files": sorted(d["client_recv_files"]),
        }

    doc = {
        "summary": {
            "cs_files_scanned": cs_count,
            "total_endpoints": len(all_eps),
            "referenced_endpoints": referenced_cnt,
            "implemented_endpoints": len(implemented),
            "non_null_submsg_hazards": hazard_cnt,
            "crud_pair_endpoints": sum(1 for ep in all_eps if pair_map[ep]),
            "by_category": cat_counts,
            "by_subsystem": sub_counts,
        },
        "endpoints": out_endpoints,
    }

    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    tmp = f"{OUT_PATH}.tmp.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, OUT_PATH)

    print(f"[contracts] 已扫描 {cs_count} 个 C# 文件 -> {OUT_PATH}")
    print(f"  总接口: {len(all_eps)} | 客户端实际引用: {referenced_cnt} | 已实现路由: {len(implemented)}")
    print(f"  未判空子消息高危接口: {hazard_cnt} | 成对 CRUD 候选接口: {doc['summary']['crud_pair_endpoints']}")
    print(f"  分类分布: {cat_counts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
