# -*- coding: utf-8 -*-
"""解析 BepInEx BD2TrafficDump 的 traffic.log，解码官方新号流程。

输出：docs/OFFICIAL_NEWACCOUNT_TRACE.md

用法：python tools/extract_official_trace.py [--log PATH]
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import protocol  # noqa: E402

DEFAULT_LOG = r"D:\Neowiz\Browndust2\BrownDust2_10000002\BepInEx\plugins\BD2TrafficDump\traffic.log"
OUT = os.path.join(HERE, "docs", "OFFICIAL_NEWACCOUNT_TRACE.md")

import json as _json
with open(os.path.join(HERE, "data", "packet_codes.json"), encoding="utf-8") as _f:
    _CODES = _json.load(_f)["codes"]
CODE2NAME = {}
for _n, _c in _CODES.items():
    CODE2NAME.setdefault(_c, _n)

HEAD = re.compile(r"^#### (\d+) (\S+) (\S+)(?: \[(.*?)\])? len=(\d+)")
KEY_ENDPOINTS = ["LoginUser", "JoinUser", "CharInfo", "CostumeInfo", "ItemInfo", "DeckInfo",
                 "DeckSave", "FieldDeckInfo", "PackInGameInfo", "TutorialInfo",
                 "TutorialClear", "QuestClear", "ActiveMap", "BatchRequest", "PackInfo",
                 "UserContentsInfo", "Attendance", "MissionInfo"]


def parse_entries(lines: list[str]) -> list[dict]:
    entries = []
    cur = None
    for line in lines:
        m = HEAD.match(line)
        if m:
            if cur:
                entries.append(cur)
            cur = {"idx": int(m.group(1)), "time": m.group(2), "kind": m.group(3),
                   "url": m.group(4) or "", "len": int(m.group(5)), "body": []}
            continue
        if cur is not None:
            cur["body"].append(line)
    if cur:
        entries.append(cur)
    return entries


def endpoint_of(url: str) -> str:
    name = url.rstrip("/").rsplit("/", 1)[-1]
    return name[:-7] if name.endswith("Request") else name


def decode_pb(msg: str, raw: bytes):
    try:
        return protocol.decode(msg, raw)
    except Exception:
        return None


def wire_dump(raw: bytes) -> str:
    out, i, n = [], 0, len(raw)
    while i < n:
        try:
            key, i = protocol.read_varint(raw, i)
        except Exception:
            break
        num, wt = key >> 3, key & 7
        try:
            if wt == 0:
                v, i = protocol.read_varint(raw, i)
                out.append(f"f{num}:varint={v}")
            elif wt == 2:
                ln, i = protocol.read_varint(raw, i)
                chunk = raw[i:i + ln]
                i += ln
                txt = chunk.decode("utf-8", "replace")
                if all(32 <= ord(c) < 127 for c in txt[:20]) and txt:
                    out.append(f"f{num}:str[{ln}]={txt[:60]!r}")
                else:
                    out.append(f"f{num}:bytes[{ln}]")
            elif wt == 1:
                out.append(f"f{num}:double"); i += 8
            elif wt == 5:
                out.append(f"f{num}:float"); i += 4
            else:
                out.append(f"f{num}:wt{wt}"); break
        except Exception:
            break
    return ", ".join(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", default=DEFAULT_LOG)
    args = ap.parse_args()
    if not os.path.exists(args.log):
        print(f"找不到 {args.log}")
        sys.exit(2)

    with open(args.log, encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()
    entries = parse_entries(lines)

    # 把 HDR-INJECT 的 URL 归到后面的 SEND / HTTPTEXT 上
    last_url = ""
    for e in entries:
        if e["kind"] == "HDR-INJECT":
            last_url = "".join(e["body"]).strip()
        elif e["kind"] in ("SEND", "HTTPTEXT", "RECV") and not e["url"] and last_url:
            e["url"] = last_url
        e["body_text"] = "".join(e["body"]).strip()

    # 1) 先解 JoinUser 拿 UserKey
    user_key = None
    join_resp = None
    for e in entries:
        if e["kind"] != "HTTPTEXT":
            continue
        try:
            env = json.loads(e["body_text"])
        except Exception:
            continue
        if env.get("packetCode") != 2:
            continue
        try:
            inner = protocol.strip_pkcs7(protocol.aes.decrypt(env["data"], protocol.FIXED_KEY))
            obj = protocol.decode("JoinUserResponse", base64.b64decode(inner))
        except Exception:
            continue
        user_key = obj["UserInfo"]["UserKey"]
        join_resp = obj
        e["decoded"] = obj
        e["endpoint"] = "JoinUser"
        break

    # 2) 解所有 api.bd2 的请求/响应
    for e in entries:
        if e["kind"] not in ("HTTPTEXT", "SEND"):
            continue
        ep = e.get("endpoint") or endpoint_of(e["url"])
        if "bd2.pmang.cloud" not in e["url"] and not ep:
            continue
        fixed = ep in ("LoginUser", "JoinUser")
        key = protocol.FIXED_KEY if fixed else user_key
        if not key:
            continue

        if e["kind"] == "HTTPTEXT":
            try:
                env = json.loads(e["body_text"])
            except Exception:
                continue
            if isinstance(env, list):
                # Batch 响应是明文 JSON 数组
                e["decoded"] = env
                e["batch"] = True
                continue
            if env.get("packetCode") in CODE2NAME:
                ep = CODE2NAME[env["packetCode"]]
                e["endpoint"] = ep
            if env.get("errorType", 0) != 0 or not env.get("data"):
                e["envelope"] = {k: env.get(k) for k in
                                 ("packetCode", "errorType", "length", "serverNowTime")}
                continue
            e["envelope"] = {k: env.get(k) for k in
                             ("packetCode", "errorType", "length", "serverNowTime")}
            data = env["data"]
            try:
                inner = protocol.strip_pkcs7(protocol.aes.decrypt(data, key))
                inner = inner[:env.get("length") or None]
                pb = base64.b64decode(inner)
            except Exception:
                continue
            if ep == "BatchRequest" or (env.get("packetCode") in (0,) and e["url"].endswith("Batch")):
                try:
                    e["decoded"] = json.loads(pb.decode("utf-8"))
                    e["batch"] = True
                except Exception:
                    e["wire"] = wire_dump(pb)
                continue
            obj = decode_pb(ep + "Response", pb)
            if obj is None:
                e["wire"] = wire_dump(pb)
            else:
                e["decoded"] = obj
        else:  # SEND 请求
            try:
                body = e["body_text"]
                inner = protocol.strip_pkcs7(protocol.aes.decrypt(body, key))
                pb = base64.b64decode(inner)
            except Exception:
                continue
            obj = decode_pb(ep + "Request", pb)
            if obj is not None:
                e["decoded"] = obj
            else:
                e["wire"] = wire_dump(pb)

    # 3) 生成文档
    api = [e for e in entries if e["kind"] in ("HTTPTEXT", "SEND")
           and ("bd2.pmang.cloud" in e.get("url", "") or e.get("endpoint"))]
    lines_out = ["# 官方新号建号流程抓包解码", "",
                 f"> 来源：`{os.path.basename(args.log)}`（BepInEx BD2TrafficDump）",
                 f"> 条目数 {len(entries)}，api.bd2 请求/响应 {len(api)} 条", ""]

    if join_resp:
        ui = join_resp["UserInfo"]
        lines_out += ["## 0. JoinUser（新号建号响应）", "",
                      f"- OwnerIndex={ui.get('OwnerIndex')} UserId={ui.get('UserId')} "
                      f"UserKey={ui.get('UserKey')}",
                      f"- 初始槽位：InvenSlot={ui.get('InvenSlot')} EquipSlot={ui.get('EquipSlot')} "
                      f"PresetSlot={ui.get('PresetSlot')} LevelReward={ui.get('LevelReward')} "
                      f"NewbiePassStep={ui.get('NewbiePassStep')}",
                      ""]
        bundle = join_resp.get("RewardInfoBundle") or {}
        for k in ("CharInfo", "CostumeInfo", "ItemInfo", "ViewItemInfo"):
            rows = bundle.get(k) or []
            lines_out.append(f"- RewardInfoBundle.{k}：**{len(rows)}** 条")
            for r in rows[:8]:
                lines_out.append(f"  - `{json.dumps(r, ensure_ascii=False)}`")
        lines_out.append("")

    lines_out += ["## 1. 关键端点", ""]
    for ep in KEY_ENDPOINTS:
        hits = [e for e in api if endpoint_of(e["url"]) == ep]
        if not hits:
            continue
        lines_out.append(f"### {ep}")
        for e in hits[:3]:
            lines_out.append(f"- `#{e['idx']} {e['kind']}` url={e['url']} len={e['len']}")
            if "envelope" in e:
                lines_out.append(f"  - envelope: `{json.dumps(e['envelope'], ensure_ascii=False)}`")
            if "decoded" in e:
                txt = json.dumps(e["decoded"], ensure_ascii=False)
                lines_out.append(f"  - decoded: `{txt[:1800]}`")
            elif "wire" in e:
                lines_out.append(f"  - wire: `{e['wire'][:600]}`")
            else:
                lines_out.append("  - （未能解码）")
        lines_out.append("")

    lines_out += ["## 2. 全部 api 端点（按时间）", "",
                  "| # | 方向 | 端点 | envelope | 解出字段 |", "|---|---|---|---|---|"]
    for e in api:
        ep = e.get("endpoint") or endpoint_of(e["url"]) or "?"
        env = e.get("envelope") or {}
        dec = e.get("decoded")
        fields = ""
        if isinstance(dec, dict):
            fields = ", ".join(f"{k}={len(v) if isinstance(v, list) else v}"
                               for k, v in list(dec.items())[:6])
        elif isinstance(dec, list):
            fields = f"list[{len(dec)}]"
        lines_out.append(f"| {e['idx']} | {e['kind']} | {ep} | "
                         f"pc={env.get('packetCode')} err={env.get('errorType')} "
                         f"len={env.get('length')} | {fields[:120]} |")

    lines_out += ["", "## 3. 与我们实现的差异（人工核对）", "",
                  "| 项 | 官方抓包 | 我们当前 | 结论 |", "|---|---|---|---|"]
    if join_resp:
        bundle = join_resp.get("RewardInfoBundle") or {}
        lines_out.append(f"| JoinUser.CharInfo | {len(bundle.get('CharInfo') or [])} | "
                         f"种子 CharInfo | 见下 |")
    lines_out += [
        "| CharInfo 数量 | 见 §1 | 6（拉德尔+5） | 待改回官方 5 人 |",
        "| DeckInfo 槽数 | 见 §1 | 0 | 待改回 5 槽 |",
        "| FieldDeckInfo 槽数 | 见 §1 | 0 | 待改回 |",
        "| 主控 | 剧情演出接管 | 塞 deck | 不应硬塞 |",
        "",
    ]

    with open(OUT, "w", encoding="utf-8") as f:
        f.write("\n".join(lines_out) + "\n")
    print(f"已生成 {OUT}")
    print(f"JoinUser UserKey={user_key}")
    print(f"api 条目 {len(api)}，其中解出 {sum(1 for e in api if 'decoded' in e)} 条")


if __name__ == "__main__":
    main()
