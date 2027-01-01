# -*- coding: utf-8 -*-
"""从 BD2Trace 官服会话抓包（official-*/traffic.jsonl）自动提取、脱敏并刷新运营模板与 live_ops.json。

安全边界：
1. 严格白名单机制：只读取全局运营排期与需脱敏归零玩家进度的运营种子端点，
   绝不落盘任何个人账号/角色/装备/背包/好友/公会/邮箱响应或 UserKey。
2. 原子写入：同时更新 `server/data/templates/<Endpoint>.bin`（原始/重编码 protobuf 字节）
   与 `server/data/profile/<Endpoint>.json`（解码对象），保证 templates.raw_bytes() 与
   templates.obj() 完全一致。
3. 同步刷新 `live_ops.json`（保留个人抽卡开关、全局覆盖项与 custom 公告模式）。

用法：
    python server/tools/sync_official_templates.py
    python server/tools/sync_official_templates.py --trace-dir PATH
    python server/tools/sync_official_templates.py --check
    python server/tools/sync_official_templates.py --sync-live-ops-only
"""
from __future__ import annotations

import argparse
import base64
import copy
import json
import os
import re
import sys
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER_DIR = os.path.dirname(HERE)
ROOT_DIR = os.path.dirname(SERVER_DIR)
if SERVER_DIR not in sys.path:
    sys.path.insert(0, SERVER_DIR)

import protocol  # noqa: E402
from templates import templates  # noqa: E402

DEFAULT_PROFILE_DIR = os.path.join(SERVER_DIR, "data", "profile")
DEFAULT_TEMPLATES_DIR = os.path.join(SERVER_DIR, "data", "templates")
MANIFEST_JSON = os.path.join(ROOT_DIR, "client", "manifest.json")
PACKET_CODES_JSON = os.path.join(SERVER_DIR, "data", "packet_codes.json")

PLAIN_ENDPOINTS = frozenset({"MaintenanceInfo", "NoticeInfo"})
FIXED_KEY_ENDPOINTS = frozenset({"LoginUser", "JoinUser"})
ALLOW_EMPTY_ENDPOINTS = frozenset({"MiniEventHubInfo", "LoginEvent"})

PURE_OPS_ENDPOINTS = (
    "GachaInfo",
    "EventScheduleInfo",
    "EventHubInfo",
    "MiniEventHubInfo",
    "MiniGameHubInfo",
    "NoticeInfo",
    "ScheduleInfo",
    "MonsterHuntScheduleInfo",
    "SkyWayScheduleInfo",
    "MaintenanceInfo",
    "CashShopInfo",
    "LoginEvent",
)

SANITIZED_OPS_ENDPOINTS = (
    "Attendance",
    "AttendanceInfo",
    "EventExchangeInfo",
    "EventMissionInfo",
    "PassInfo",
    "MonsterHuntUserInfo",
)

ALLOWED_ENDPOINTS = frozenset(PURE_OPS_ENDPOINTS) | frozenset(SANITIZED_OPS_ENDPOINTS)
_USERKEY_RE = re.compile(r"^[0-9a-fA-F]{32}$")


def _ensure_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


_ensure_utf8_stdio()


def _resolve_game_dir() -> str:
    env_dir = (os.environ.get("BD2_GAME_DIR") or "").strip()
    if env_dir and os.path.isdir(env_dir):
        return env_dir
    cfg_path = os.path.join(ROOT_DIR, "launcher", "config.json")
    if os.path.isfile(cfg_path):
        try:
            with open(cfg_path, encoding="utf-8") as f:
                gd = str((json.load(f) or {}).get("game_dir") or "").strip()
            if gd and os.path.isdir(gd):
                return gd
        except Exception:
            pass
    if os.path.isfile(MANIFEST_JSON):
        try:
            with open(MANIFEST_JSON, encoding="utf-8") as f:
                gd = str((json.load(f) or {}).get("game_dir") or "").strip()
            if gd and os.path.isdir(gd):
                return gd
        except Exception:
            pass
    return r"D:\Neowiz\Browndust2\BrownDust2_10000002"


def default_trace_root() -> str:
    return os.path.join(_resolve_game_dir(), "BepInEx", "plugins", "BD2Trace", "traffic")


def _load_code_to_name() -> dict[int, str]:
    mapping: dict[int, str] = {}
    if not os.path.isfile(PACKET_CODES_JSON):
        return mapping
    try:
        with open(PACKET_CODES_JSON, encoding="utf-8") as f:
            raw = json.load(f)
        codes = raw.get("codes") if isinstance(raw, dict) else {}
        if isinstance(codes, dict):
            for name, code in codes.items():
                try:
                    c_int = int(code)
                except Exception:
                    continue
                if c_int > 0 and c_int not in mapping:
                    mapping[c_int] = str(name)
    except Exception:
        pass
    return mapping


def _atomic_write_bytes(path: str, data: bytes) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.tmp.{os.getpid()}"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def _atomic_write_json(path: str, obj: Any) -> None:
    text = json.dumps(obj, ensure_ascii=False, indent=2) + "\n"
    _atomic_write_bytes(path, text.encode("utf-8"))


def _endpoint_from_url(url: str) -> str:
    clean = str(url or "").split("?", 1)[0].rstrip("/")
    if not clean:
        return ""
    leaf = clean.rsplit("/", 1)[-1]
    if leaf.endswith("Request"):
        leaf = leaf[:-7]
    return leaf


def _has_auth_response(traffic_path: str, code_to_name: dict[int, str]) -> bool:
    try:
        with open(traffic_path, encoding="utf-8", errors="replace") as f:
            for line in f:
                if "LoginUser" not in line and "JoinUser" not in line and '"packetCode":2' not in line:
                    continue
                try:
                    ev = json.loads(line)
                except Exception:
                    continue
                if ev.get("kind") != "resp" or int(ev.get("status") or 0) != 200:
                    continue
                body = str(ev.get("body") or "").strip()
                if not body.startswith("{"):
                    continue
                ep = _endpoint_from_url(str(ev.get("url") or ""))
                if ep in FIXED_KEY_ENDPOINTS:
                    return True
                try:
                    env = json.loads(body)
                except Exception:
                    continue
                if isinstance(env, dict) and code_to_name.get(int(env.get("packetCode") or 0)) in FIXED_KEY_ENDPOINTS:
                    return True
    except Exception:
        return False
    return False


def find_latest_official_trace(trace_root: str | None = None) -> str | None:
    root = trace_root or default_trace_root()
    if not os.path.isdir(root):
        return None
    code_to_name = _load_code_to_name()
    candidates: list[tuple[float, str, str]] = []
    for entry in os.listdir(root):
        if not entry.startswith("official-"):
            continue
        full = os.path.join(root, entry)
        tpath = os.path.join(full, "traffic.jsonl")
        if os.path.isdir(full) and os.path.isfile(tpath):
            try:
                mtime = os.path.getmtime(tpath)
            except OSError:
                mtime = 0.0
            candidates.append((mtime, entry, full))
    candidates.sort(key=lambda x: (x[0], x[1]), reverse=True)
    for _, _, full in candidates:
        if _has_auth_response(os.path.join(full, "traffic.jsonl"), code_to_name):
            return full
    return None


def _decrypt_envelope_bytes(
    data_b64: str,
    length: int | None,
    key: str,
) -> bytes | None:
    try:
        inner = protocol.strip_pkcs7(protocol.aes.decrypt(data_b64, key))
        if length is not None and int(length) >= 0:
            ln = int(length)
            if ln > len(inner):
                return None
            inner = inner[:ln]
        text = inner.decode("ascii", "strict")
        return base64.b64decode(text, validate=True)
    except Exception:
        return None


def _decode_proto_safe(msg: str, raw: bytes) -> dict | None:
    try:
        obj = protocol.decode(msg, raw)
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def sanitize_ops_payload(endpoint: str, obj: dict) -> dict:
    """对含个人进度的运营端点执行脱敏，仅保留全局结构/ID 并归零玩家进度。"""
    src = copy.deepcopy(obj) if isinstance(obj, dict) else {}

    if endpoint == "Attendance":
        always_out = []
        for row in (src.get("AttendanceAlwaysInfo") or []):
            if not isinstance(row, dict):
                continue
            item = {
                "EventScheduleId": int(row.get("EventScheduleId") or 0),
                "AttendanceGroupId": int(row.get("AttendanceGroupId") or 0),
                "AttendanceCount": 0,
            }
            always_out.append(item)

        limit_out = []
        for grp in (src.get("AttendanceLimitInfo") or []):
            if not isinstance(grp, dict):
                continue
            sub_out = []
            for s in (grp.get("AttendanceLimitInfo") or []):
                if not isinstance(s, dict):
                    continue
                sub_out.append({
                    "GroupId": int(s.get("GroupId") or 0),
                    "Id": 0,
                })
            limit_out.append({
                "LimitEventScheduleId": int(grp.get("LimitEventScheduleId") or 0),
                "AttendanceLimitInfo": sub_out,
            })

        login_pass_out = []
        for row in (src.get("LoginPassPackageInfo") or []):
            if not isinstance(row, dict):
                continue
            gid = int(row.get("GroupId") or 0)
            if gid > 0:
                login_pass_out.append({"GroupId": gid, "Id": 0})

        return {
            "AttendanceAlwaysInfo": always_out,
            "AttendanceLimitInfo": limit_out,
            "SubscribeAttendanceInfo": [],
            "AttendancePackageInfo": [],
            "AttendanceEventRewardObtainInfo": [],
            "LoginPassPackageInfo": login_pass_out,
            "AttendanceInfo": {},
            "MembershipRewardInfo": [],
        }

    if endpoint == "AttendanceInfo":
        return {"AttendanceTime": []}

    if endpoint == "EventExchangeInfo":
        ex_out = []
        for row in (src.get("EventExchangeInfo") or []):
            if not isinstance(row, dict):
                continue
            ex_out.append({
                "EventUid": int(row.get("EventUid") or 0),
                "GroupId": int(row.get("GroupId") or 0),
                "Page": 1,
                "KeyCount": 0,
                "FreeRemainCount": int(row.get("FreeRemainCount") or 0),
                "FreeResetTime": int(row.get("FreeResetTime") or 0),
            })
        return {
            "EventExchangeInfo": ex_out,
            "EventExchangeRewardInfo": [],
        }

    if endpoint == "EventMissionInfo":
        m_out = []
        for m in (src.get("MissionInfo") or []):
            if not isinstance(m, dict):
                continue
            m_out.append({
                "GroupId": int(m.get("GroupId") or 0),
                "Id": int(m.get("Id") or 0),
                "GroupType": int(m.get("GroupType") or 0),
                "Value": 0,
                "IsComplete": False,
            })
        return {"MissionInfo": m_out}

    if endpoint == "PassInfo":
        p_out = []
        for row in (src.get("PassInfo") or []):
            if not isinstance(row, dict):
                continue
            pid = int(row.get("Id") or 0)
            if pid <= 0:
                continue
            p_out.append({
                "Id": pid,
                "Exp": 0,
                "ActivePremium1": False,
            })
        return {
            "PassInfo": p_out,
            "PassRewardInfo": [],
        }

    if endpoint == "MonsterHuntUserInfo":
        u = src.get("MonsterHuntUserInfo") if isinstance(src.get("MonsterHuntUserInfo"), dict) else {}
        return {
            "MonsterHuntUserInfo": {
                "Season": int(u.get("Season") or 0),
                "MonsterHuntId": int(u.get("MonsterHuntId") or 0),
                "Level": 1,
                "StartHp": int(u.get("StartHp") or 1000000),
                "HighestFirstTurnDamage": 0,
                "HighestHp": 0,
                "HighestHpDate": 0,
                "CurrentLevelHighestDamage": 0,
                "DailyHighestDamage": 0,
                "SeasonReward": False,
                "DailyRewardLevel": 0,
                "DailyRewardDate": 0,
            }
        }

    return src


def _load_resp_events(traffic_path: str, code_to_name: dict[int, str]) -> list[tuple[str, dict, str]]:
    """读取 traffic.jsonl 中所有 status=200 的 JSON 信封响应：(endpoint, envelope, ts)。"""
    out: list[tuple[str, dict, str]] = []
    with open(traffic_path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except Exception:
                continue
            if ev.get("kind") != "resp" or int(ev.get("status") or 0) != 200:
                continue
            body = str(ev.get("body") or "").strip()
            if not body.startswith("{"):
                continue
            try:
                env = json.loads(body)
            except Exception:
                continue
            if not isinstance(env, dict):
                continue
            ep = _endpoint_from_url(str(ev.get("url") or ""))
            if not ep:
                try:
                    ep = code_to_name.get(int(env.get("packetCode") or 0), "")
                except Exception:
                    ep = ""
            if ep:
                out.append((ep, env, str(ev.get("ts") or "")))
    return out


def _harvest_user_keys(events: list[tuple[str, dict, str]]) -> list[str]:
    keys: set[str] = set()
    for ep, env, _ in events:
        if ep not in FIXED_KEY_ENDPOINTS:
            continue
        if int(env.get("errorType") or 0) != 0:
            continue
        data = str(env.get("data") or "")
        if not data:
            continue
        pb = _decrypt_envelope_bytes(data, env.get("length"), protocol.FIXED_KEY)
        if pb is None:
            continue
        dec = _decode_proto_safe(ep + "Response", pb)
        if not dec:
            continue
        ui = dec.get("UserInfo") if isinstance(dec.get("UserInfo"), dict) else {}
        uk = str(ui.get("UserKey") or "").strip()
        if _USERKEY_RE.fullmatch(uk):
            keys.add(uk)
    return sorted(keys)


def _decode_event_for_endpoint(
    ep: str,
    env: dict,
    user_keys: list[str],
) -> tuple[bytes, dict, str] | None:
    data = str(env.get("data") or "")
    length = env.get("length")
    resp_msg = ep + "Response"

    if not data:
        if ep in ALLOW_EMPTY_ENDPOINTS:
            return b"", {}, "(plain)"
        return None

    if ep in PLAIN_ENDPOINTS:
        try:
            pb = base64.b64decode(data)
            dec = _decode_proto_safe(resp_msg, pb)
            if dec is not None:
                return pb, dec, "(plain)"
        except Exception:
            pass

    for uk in user_keys:
        pb = _decrypt_envelope_bytes(data, length, uk)
        if pb is None:
            continue
        dec = _decode_proto_safe(resp_msg, pb)
        if dec is not None:
            return pb, dec, "(official-trace)"
    return None


def _sync_live_ops_safe(use_baseline: bool) -> dict:
    import live_ops
    if use_baseline:
        try:
            from domain import baseline as baseline_dom
            return baseline_dom.sync_ops_from_templates(preserve_custom_notices=True, sync_passes=True)
        except Exception as e:
            print(f"[TemplatesSync] [!] 自动备份写入失败，回退为直接同步 live_ops.json: {e}")
    res = live_ops.sync_from_templates(preserve_custom_notices=True, sync_passes=True)
    return {"synced": True, "auto_backup_id": "", **res}


def sync_from_official_trace(
    trace_dir: str | None = None,
    *,
    profile_dir: str = DEFAULT_PROFILE_DIR,
    templates_dir: str = DEFAULT_TEMPLATES_DIR,
    check_only: bool = False,
    update_live_ops: bool = True,
) -> dict:
    """从官服 BD2Trace 会话目录提取白名单运营模板并可选同步 live_ops.json。"""
    target_dir = trace_dir or find_latest_official_trace()
    if not target_dir or not os.path.isdir(target_dir):
        return {
            "ok": False,
            "reason": "no_official_trace",
            "session": "",
            "updated": [],
            "skipped": [],
            "failed": [],
        }

    traffic_path = os.path.join(target_dir, "traffic.jsonl")
    if not os.path.isfile(traffic_path):
        return {
            "ok": False,
            "reason": "missing_traffic_jsonl",
            "session": os.path.basename(target_dir.rstrip("\\/")),
            "updated": [],
            "skipped": [],
            "failed": [],
        }

    session_name = os.path.basename(os.path.abspath(target_dir))
    code_to_name = _load_code_to_name()
    events = _load_resp_events(traffic_path, code_to_name)
    user_keys = _harvest_user_keys(events)

    # 仅保留白名单内 errorType == 0 的最后一条响应
    latest_by_ep: dict[str, tuple[dict, str]] = {}
    ignored_count = 0
    for ep, env, ts in events:
        if ep not in ALLOWED_ENDPOINTS:
            ignored_count += 1
            continue
        if int(env.get("errorType") or 0) != 0:
            continue
        latest_by_ep[ep] = (env, ts)

    index_path = os.path.join(templates_dir, "index.json")
    index: dict[str, Any] = {}
    if os.path.isfile(index_path):
        try:
            with open(index_path, encoding="utf-8") as f:
                loaded_idx = json.load(f)
            if isinstance(loaded_idx, dict):
                index = loaded_idx
        except Exception:
            index = {}

    updated: list[str] = []
    skipped: list[str] = []
    failed: list[str] = []
    now_iso = time.strftime("%Y-%m-%dT%H:%M:%S")

    for ep in sorted(latest_by_ep):
        env, _ = latest_by_ep[ep]
        decoded = _decode_event_for_endpoint(ep, env, user_keys)
        if decoded is None:
            failed.append(ep)
            continue
        proto_raw, obj, key_label = decoded
        sanitized = ep in SANITIZED_OPS_ENDPOINTS
        if sanitized:
            obj = sanitize_ops_payload(ep, obj)
            proto_raw = protocol.encode(ep + "Response", obj)

        if check_only:
            updated.append(ep)
            continue

        _atomic_write_bytes(os.path.join(templates_dir, f"{ep}.bin"), proto_raw)
        _atomic_write_json(os.path.join(profile_dir, f"{ep}.json"), obj)
        index[ep] = {
            "source": session_name,
            "ts": now_iso,
            "key": key_label,
            "bytes": len(proto_raw),
            "packetCode": env.get("packetCode"),
            "errorType": 0,
            "length": len(base64.b64encode(proto_raw).decode("ascii")),
            "schema_ok": True,
            "sanitized": sanitized,
        }
        updated.append(ep)

    for ep in sorted(ALLOWED_ENDPOINTS - set(latest_by_ep)):
        skipped.append(ep)

    live_ops_res = None
    if not check_only and updated:
        _atomic_write_json(index_path, index)
        is_default_dirs = (
            os.path.abspath(profile_dir) == os.path.abspath(DEFAULT_PROFILE_DIR)
            and os.path.abspath(templates_dir) == os.path.abspath(DEFAULT_TEMPLATES_DIR)
        )
        if is_default_dirs:
            templates.reload()
            if update_live_ops:
                live_ops_res = _sync_live_ops_safe(use_baseline=True)

    return {
        "ok": True,
        "session": session_name,
        "trace_dir": target_dir,
        "user_keys_found": len(user_keys),
        "updated": updated,
        "skipped": skipped,
        "failed": failed,
        "ignored_non_ops_events": ignored_count,
        "live_ops": live_ops_res,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="从 BD2Trace 官服抓包提取并刷新脱敏运营模板与 live_ops.json")
    ap.add_argument("--trace-dir", default="", help="指定 official-* 抓包目录（默认自动选择最新含登录响应的目录）")
    ap.add_argument("--profile-dir", default=DEFAULT_PROFILE_DIR, help="输出 JSON 模板目录")
    ap.add_argument("--templates-dir", default=DEFAULT_TEMPLATES_DIR, help="输出 BIN 模板目录")
    ap.add_argument("--check", action="store_true", help="仅检测可更新的运营模板，不写入文件")
    ap.add_argument("--no-live-ops", action="store_true", help="仅更新模板文件，不同步 live_ops.json")
    ap.add_argument("--sync-live-ops-only", action="store_true", help="跳过抓包解析，直接从现有模板同步 live_ops.json")
    args = ap.parse_args()

    if args.sync_live_ops_only:
        if args.check:
            print("[TemplatesSync] [CHECK] --sync-live-ops-only 仅检测，未写入 live_ops.json")
            return 0
        res = _sync_live_ops_safe(use_baseline=True)
        print(f"[TemplatesSync] live_ops.json 已同步: {json.dumps(res.get('summary'), ensure_ascii=False)}")
        return 0

    res = sync_from_official_trace(
        args.trace_dir or None,
        profile_dir=args.profile_dir,
        templates_dir=args.templates_dir,
        check_only=args.check,
        update_live_ops=(not args.no_live_ops),
    )
    if not res.get("ok"):
        print(f"[TemplatesSync] 未找到可用官服抓包会话 ({res.get('reason')})")
        return 2

    mode_tag = "[CHECK]" if args.check else "[OK]"
    print(
        f"[TemplatesSync] {mode_tag} 会话={res['session']} "
        f"更新={len(res['updated'])} 跳过(未捕获)={len(res['skipped'])} 失败={len(res['failed'])} "
        f"已忽略非运营事件={res['ignored_non_ops_events']}"
    )
    if res["updated"]:
        print(f"  已提取: {', '.join(res['updated'])}")
    if res["failed"]:
        print(f"  解密/解码失败: {', '.join(res['failed'])}")
    if res.get("live_ops") and res["live_ops"].get("summary"):
        print(f"  live_ops.json: {json.dumps(res['live_ops']['summary'], ensure_ascii=False)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
