# -*- coding: utf-8 -*-
"""从 fixtures 恢复"官方响应原始 protobuf 字节"，写入 data/templates/<Endpoint>.bin。

原理
----
fixtures 里 `response.data` 是官方服务器用当时会话的 UserKey 加密的
`Base64(AES(Base64(protobuf)))`。会话日志 `_session-*.jsonl` 里每个会话的
LoginUser/JoinUser 响应带 UserKey，把它收集起来，对每个 fixture 逐个尝试：

    AES 解密 -> 去掉 PKCS7 -> 内层 base64 -> protobuf 字节

校验：内层长度必须等于信封的 `length`，且能被 schema 解码。
找到后用**我们自己的 UserKey** 重新加密返回，客户端完全无感。

用法：python tools/build_templates.py [--include-big]
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(HERE)
FIXTURES = os.path.join(ROOT, "fixtures")
OUT_DIR = os.path.join(HERE, "data", "templates")

sys.path.insert(0, HERE)
import protocol  # noqa: E402

PLAIN = {"MaintenanceInfo", "ServerInfo", "ServerNowTime", "NoticeInfo"}
FIXED = {"LoginUser", "JoinUser"}
SKIP = {"Batch", "BatchRequest", "StateCheckInfoJson",
        "common-dbdata.bin", "common-dbdata.info",
        "news_thum_banner_90.png", "news_thum_banner_91.png",
        "news_thum_banner_93.png", "news_thum_banner_95.png"}


# ------------------------------------------------------------------ UserKey 收集
def harvest_keys(include_big: bool) -> list[str]:
    keys: set[str] = set()

    def add(k, src=""):
        if isinstance(k, str) and re.fullmatch(r"[0-9a-fA-F]{32}", k):
            keys.add(k)

    for p in glob.glob(os.path.join(FIXTURES, "*.json")):
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
        except Exception:
            continue
        r = d.get("response")
        if not isinstance(r, dict):
            continue
        ui = ((r.get("decoded") or {}).get("UserInfo") or {})
        add(ui.get("UserKey"))

    for p in glob.glob(os.path.join(FIXTURES, "_session-*.jsonl")):
        if not include_big and os.path.getsize(p) > 50_000_000:
            continue
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                for line in f:
                    if "LoginUser" not in line and "JoinUser" not in line:
                        continue
                    try:
                        d = json.loads(line)
                    except Exception:
                        continue
                    if d.get("name") not in ("LoginUser", "JoinUser"):
                        continue
                    r = d.get("response") or {}
                    ui = ((r.get("decoded") or {}).get("UserInfo") or {})
                    add(ui.get("UserKey"))
                    m = re.search(r"UserKey=([0-9a-fA-F]{32})", r.get("note") or "")
                    if m:
                        add(m.group(1))
        except Exception as e:
            print(f"  跳过 {os.path.basename(p)}: {e}")
    return sorted(keys)


# ------------------------------------------------------------------ 解密
def try_decrypt(data_b64: str, length: int | None, keys: list[str]):
    for k in keys:
        try:
            raw = protocol.aes.decrypt(data_b64, k)
        except Exception:
            continue
        raw = protocol.strip_pkcs7(raw)
        if length is not None:
            if length > len(raw):
                continue
            raw = raw[:length]
        text = raw.decode("ascii", "replace")
        try:
            import base64
            proto_raw = base64.b64decode(text, validate=True)
        except Exception:
            continue
        return k, proto_raw
    return None


def decodes(msg: str, raw: bytes) -> bool:
    try:
        protocol.decode(msg, raw)
        return True
    except Exception:
        return False


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--include-big", action="store_true", help="也扫 273MB 的会话日志")
    args = ap.parse_args()

    keys = harvest_keys(args.include_big)
    print(f"收集到 {len(keys)} 个 UserKey")
    os.makedirs(OUT_DIR, exist_ok=True)

    index = {}
    ok = fail = skipped = 0
    for p in sorted(glob.glob(os.path.join(FIXTURES, "*.json"))):
        name = os.path.splitext(os.path.basename(p))[0]
        if name.startswith("_") or name in SKIP:
            skipped += 1
            continue
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        r = d.get("response")
        if not isinstance(r, dict) or not r.get("raw_b64"):
            fail += 1
            print(f"  [fail] {name}: 无响应")
            continue
        import base64
        try:
            env = json.loads(base64.b64decode(r["raw_b64"]).decode("utf-8"))
        except Exception as e:
            fail += 1
            print(f"  [fail] {name}: 信封解析失败 {e}")
            continue
        if not isinstance(env, dict):
            fail += 1
            print(f"  [fail] {name}: 信封不是 JSON 对象")
            continue

        data = env.get("data") or ""
        length = env.get("length")
        resp_msg = name + "Response"

        if name in PLAIN:
            try:
                proto_raw = base64.b64decode(data)
            except Exception:
                fail += 1
                continue
            key_used = "(plain)"
        elif name in FIXED:
            try:
                inner = protocol.strip_pkcs7(protocol.aes.decrypt(data, protocol.FIXED_KEY))
                if length is not None:
                    inner = inner[:length]
                proto_raw = base64.b64decode(inner)
            except Exception as e:
                fail += 1
                print(f"  [fail] {name}: 固定 key 解密失败 {e}")
                continue
            key_used = "(fixed)"
        else:
            res = try_decrypt(data, length, keys)
            if res is None:
                fail += 1
                print(f"  [fail] {name}: 没有可用的 UserKey")
                continue
            key_used, proto_raw = res

        with open(os.path.join(OUT_DIR, name + ".bin"), "wb") as f:
            f.write(proto_raw)
        good = decodes(resp_msg, proto_raw)
        index[name] = {
            "source": os.path.basename(p),
            "ts": d.get("ts"),
            "key": key_used,
            "bytes": len(proto_raw),
            "packetCode": env.get("packetCode"),
            "errorType": env.get("errorType", 0),
            "length": len(base64.b64encode(proto_raw).decode()),
            "schema_ok": good,
        }
        ok += 1
        if not good:
            print(f"  [warn] {name}: 字节已保存，但 schema 解码不完整（{len(proto_raw)}B）")

    with open(os.path.join(OUT_DIR, "index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=1)
    print(f"完成：ok={ok} fail={fail} skipped={skipped} -> {OUT_DIR}")


if __name__ == "__main__":
    main()
