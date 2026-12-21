# -*- coding: utf-8 -*-
"""主动向官服公开无鉴权接口查询客户端 / 资源 / 配表更新状态（无需登录官服或启动游戏）。

用法：
    python server/tools/check_official_update.py
    python server/tools/check_official_update.py --json
    python server/tools/check_official_update.py --game-dir <游戏目录>
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import sys
import urllib.request

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER_DIR = os.path.dirname(HERE)
ROOT_DIR = os.path.dirname(SERVER_DIR)
if SERVER_DIR not in sys.path:
    sys.path.insert(0, SERVER_DIR)

import protocol  # noqa: E402


def _parse_semver(v: str) -> tuple[int, ...]:
    raw = (v or "").strip().lstrip("vV")
    if not raw:
        return ()
    for sep in ("-", "+"):
        if sep in raw:
            raw = raw.split(sep, 1)[0]
    nums: list[int] = []
    for part in raw.split("."):
        p = part.strip()
        digits = ""
        for ch in p:
            if ch.isdigit():
                digits += ch
            else:
                break
        if not digits:
            break
        nums.append(int(digits))
    return tuple(nums)


def _semver_gt(a: str, b: str) -> bool:
    pa = list(_parse_semver(a))
    pb = list(_parse_semver(b))
    n = max(len(pa), len(pb))
    pa.extend([0] * (n - len(pa)))
    pb.extend([0] * (n - len(pb)))
    return tuple(pa) > tuple(pb)


def _sha256_head8(path: str) -> str:
    if not path or not os.path.isfile(path):
        return ""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()[:8].upper()


def _put_plain(url: str, msg_name: str, payload_obj: dict, timeout: float = 6.0) -> dict:
    raw = protocol.encode(msg_name, payload_obj)
    req = urllib.request.Request(url, data=base64.b64encode(raw), method="PUT")
    req.add_header("Content-Type", "application/octet-stream")
    req.add_header("User-Agent", "BD2SelfHost-OfficialCheck")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        env = json.loads(resp.read().decode("utf-8"))
    data_b64 = env.get("data") or ""
    if not data_b64:
        raise RuntimeError(f"Empty data envelope from {url}")
    resp_name = protocol.response_name(msg_name.removesuffix("Request"))
    return protocol.decode(resp_name, base64.b64decode(data_b64))


def check_official_update(game_dir: str = "", base_url: str = "") -> dict:
    srv_json = os.path.join(SERVER_DIR, "config", "server.json")
    mf_json = os.path.join(ROOT_DIR, "client", "manifest.json")

    local_client_ver = ""
    local_bundle_ver = ""
    local_gd_ver = ""
    if os.path.isfile(srv_json):
        with open(srv_json, encoding="utf-8") as f:
            sc = json.load(f) or {}
        local_client_ver = str(((sc.get("market") or {}).get("client_version")) or "").strip()
        local_bundle_ver = str(((sc.get("cdn") or {}).get("version")) or "").strip()
        local_gd_ver = str(((sc.get("cdn") or {}).get("gamedata_version")) or "").strip()

    mf_official_h8 = ""
    mf_patched_h8 = ""
    mf_game_dir = ""
    if os.path.isfile(mf_json):
        with open(mf_json, encoding="utf-8") as f:
            mf = json.load(f) or {}
        mf_client_ver = str(mf.get("client_version") or "").strip()
        if mf_client_ver:
            def _vt(v: str) -> tuple[int, ...]:
                parts = []
                for p in v.split("."):
                    try:
                        parts.append(int(p))
                    except ValueError:
                        break
                return tuple(parts)
            if not local_client_ver or _vt(mf_client_ver) > _vt(local_client_ver):
                local_client_ver = mf_client_ver
        mf_patched_h8 = str(mf.get("current_patched") or "").strip().upper()
        mf_game_dir = str(mf.get("game_dir") or "").strip()
        files = mf.get("files") or []
        if files and isinstance(files[0], dict):
            mf_official_h8 = str(files[0].get("sha256") or "")[:8].upper()

    eff_game_dir = (game_dir or os.environ.get("BD2_GAME_DIR") or mf_game_dir or "").strip()
    if not eff_game_dir:
        cfg_path = os.path.join(ROOT_DIR, "launcher", "config.json")
        if os.path.isfile(cfg_path):
            with open(cfg_path, encoding="utf-8") as f:
                eff_game_dir = str((json.load(f) or {}).get("game_dir") or "").strip()
    dll_path = os.path.join(eff_game_dir, "BrownDust II_Data", "Managed", "Assembly-CSharp.dll") if eff_game_dir else ""
    local_dll_h8 = _sha256_head8(dll_path)
    local_dll_mismatch = bool(
        local_dll_h8 and mf_official_h8 and local_dll_h8 not in {mf_official_h8, mf_patched_h8}
    )

    eff_base = (base_url or os.environ.get("BD2_OFFICIAL_CHECK_URL") or "https://mt.bd2.pmang.cloud").rstrip("/")
    maint = _put_plain(
        f"{eff_base}/MaintenanceInfo",
        "MaintenanceInfoRequest",
        {"Seq": 1, "MarketType": 12, "Version": local_client_ver or "2.41.13", "LanguageType": 5},
    )
    mi = maint.get("MarketInfo") or {}
    remote_client_ver = str(mi.get("Version") or "").strip()
    remote_bundle_ver = str(mi.get("BundleVersion") or "").strip()
    maint_type = int(mi.get("MaintenanceType") or 0)
    connect_type = int(maint.get("ConnectType") or 0)
    download_url = str(mi.get("DownloadUrl") or "https://www.browndust2.com/").strip()

    remote_gd_ver = ""
    try:
        sinfo = _put_plain(f"{eff_base}/ServerInfo", "ServerInfoRequest", {"Seq": 1})
        info_list = sinfo.get("InfoList") or []
        if info_list and isinstance(info_list[0], dict):
            remote_gd_ver = str(info_list[0].get("GameDataVersion") or "").strip()
    except Exception:
        pass

    has_client = bool(remote_client_ver and local_client_ver and _semver_gt(remote_client_ver, local_client_ver))
    has_bundle = bool(remote_bundle_ver and local_bundle_ver and remote_bundle_ver > local_bundle_ver)
    has_gd = bool(remote_gd_ver and local_gd_ver and remote_gd_ver > local_gd_ver)

    if has_client:
        status = "client_update_available"
    elif local_dll_mismatch:
        status = "local_dll_mismatch"
    elif has_bundle or has_gd:
        status = "hotfix_available"
    else:
        status = "up_to_date"

    return {
        "status": status,
        "local": {
            "client_version": local_client_ver,
            "bundle_version": local_bundle_ver,
            "gamedata_version": local_gd_ver,
            "dll_hash8": local_dll_h8,
            "manifest_official_hash8": mf_official_h8,
            "manifest_patched_hash8": mf_patched_h8,
            "dll_mismatch": local_dll_mismatch,
        },
        "remote": {
            "client_version": remote_client_ver,
            "bundle_version": remote_bundle_ver,
            "gamedata_version": remote_gd_ver,
            "maintenance_type": maint_type,
            "connect_type": connect_type,
            "download_url": download_url,
        },
        "flags": {
            "has_client_update": has_client,
            "has_bundle_update": has_bundle,
            "has_gamedata_update": has_gd,
            "has_hotfix_update": has_bundle or has_gd,
            "local_dll_mismatch": local_dll_mismatch,
        },
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Check official Brown Dust II client/hotfix updates without login.")
    ap.add_argument("--game-dir", default="", help="Optional game directory to inspect Assembly-CSharp.dll hash.")
    ap.add_argument("--base-url", default="", help="Optional override endpoint (default: https://mt.bd2.pmang.cloud).")
    ap.add_argument("--json", action="store_true", help="Output structured JSON.")
    args = ap.parse_args()

    try:
        res = check_official_update(game_dir=args.game_dir, base_url=args.base_url)
    except Exception as exc:
        if args.json:
            print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False))
        else:
            print(f"[错误] 无法连接官服版本接口: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    loc = res["local"]
    rem = res["remote"]
    print(f"状态: {res['status']}")
    print(f"客户端版本: 官服 {rem['client_version']}  |  自建服适配 {loc['client_version']}")
    print(f"资源 Bundle: 官服 {rem['bundle_version']}  |  本地同步 {loc['bundle_version']}")
    print(f"配表 GameData: 官服 {rem['gamedata_version']}  |  本地同步 {loc['gamedata_version']}")
    print(f"维护状态: MaintenanceType={rem['maintenance_type']}  ConnectType={rem['connect_type']}")
    if loc["dll_hash8"]:
        flag = " [已偏离清单!]" if loc["dll_mismatch"] else " [匹配清单]"
        print(f"本机 DLL 哈希: {loc['dll_hash8']} (基准官服={loc['manifest_official_hash8']} / 补丁={loc['manifest_patched_hash8']}){flag}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
