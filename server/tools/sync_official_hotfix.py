# -*- coding: utf-8 -*-
"""将官服非客户端本体/DLL 的热更内容（GameData 配置表、Addressables 资源包、SoundData）增量同步到自建服。

设计目标与安全边界：
1. 严格区分「热更」与「客户端大版本/DLL 更新」：
   - 先校验游戏目录 `Assembly-CSharp.dll` 哈希（必须为 `manifest.json` 记录的原版或当前已打补丁版），
     以及官服最新抓包 `MaintenanceInfo.MarketInfo.Version`（若存在必须等于 `server.json` 的 `market.client_version`）。
   - 若检测到客户端本体/DLL 已更新，立即停止并返回退出码 3，避免旧补丁与新版表混用导致崩溃。
2. 增量高效：
   - 记录 `server/gamedata/_sync_state.json`，无变化时秒级跳过（< 0.5s）。
   - 仅当 `client/state/official/Data/t` 中某加密库 SHA256 发生变化（或目标明文库/JSONL 缺失）时，
     才按 SQLCipher 魔改参数解密并重建该库对应的 `analysis/db/<db>.db` 与 `analysis/export/<db>/*.jsonl`。
   - 同步打包 `server/gamedata/<GameDataVersion>/release/common-dbdata.{bin,info}`，并更新 `server/config/server.json`。
3. 资源隔离（只读引用官服缓存）：
   - 绝不修改 `D:\\Gamfs_BrownDust II` 的文件或 ACL 权限，仅以 NTFS 硬链接方式镜像到 `D:\\BD2CDN`，
     并增量预填/硬链去重到自建服客户端缓存 `client/state/private/BundleCache`（`__data` 硬链共享，`__info` 独立）。
   - 同时同步 `Data/t`（含 `.gamedata_filelist`）、`com.unity.addressables` 与自建服 `PlayerPrefs` 版本键
     （`private/playerprefs.reg` 及活跃状态下的 `HKCU`），使自建服启动时直接跳过热更检查与下载弹窗。
4. 原子写入：
   - `.db`、`.jsonl`、`common-dbdata.bin/.info`、`server.json`、`_sync_state.json` 均先写临时文件再 `os.replace`。

用法：
    python tools/sync_official_hotfix.py                  # 自动增量同步
    python tools/sync_official_hotfix.py --check          # 仅检查是否有可同步更新（不改文件）
    python tools/sync_official_hotfix.py --force          # 强制全量重解包与重打包
    python tools/sync_official_hotfix.py --restart-server # 若有变更且 443 正在监听，自动重启自建服务端
"""
from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import json
import os
import re
import shutil
import socket
import sqlite3
import struct
import subprocess
import sys
import tempfile
import time
import zipfile


def _ensure_utf8_stdio() -> None:
    """确保非 UTF-8 控制台代码页（如英文 Windows cp1252）下中文输出不抛出 UnicodeEncodeError。"""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


_ensure_utf8_stdio()

try:
    import winreg
except ImportError:
    winreg = None

from Crypto.Cipher import AES

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER_DIR = os.path.dirname(HERE)
ROOT_DIR = os.path.dirname(SERVER_DIR)
if SERVER_DIR not in sys.path:
    sys.path.insert(0, SERVER_DIR)

import protocol  # noqa: E402

SERVER_JSON = os.path.join(SERVER_DIR, "config", "server.json")
MANIFEST_JSON = os.path.join(ROOT_DIR, "client", "manifest.json")
OFFICIAL_STATE = os.path.join(ROOT_DIR, "client", "state", "official")
PRIVATE_STATE = os.path.join(ROOT_DIR, "client", "state", "private")
PRIVATE_PROFILE_REG = os.path.join(ROOT_DIR, "client", "profiles", "private", "playerprefs.reg")
LL_GAME_DIR = os.path.join(os.path.expanduser("~"), "AppData", "LocalLow", "Gamfs", "BrownDust II")
UNITY_PREFS_REG_PATH = r"Software\Gamfs\BrownDust II"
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


def _resolve_cdn_root() -> str:
    if os.path.isfile(SERVER_JSON):
        try:
            with open(SERVER_JSON, encoding="utf-8") as f:
                rd = str(((json.load(f) or {}).get("cdn") or {}).get("root_dir") or "").strip()
            if rd:
                return rd if os.path.isabs(rd) else os.path.normpath(os.path.join(SERVER_DIR, rd))
        except Exception:
            pass
    return os.path.join(SERVER_DIR, "cdn") if os.path.isdir(os.path.join(SERVER_DIR, "cdn")) else r"D:\BD2CDN"


def _find_official_bundle_cache(game_dir: str) -> str:
    env_cache = (os.environ.get("BD2_CACHE_DIR") or "").strip()
    if env_cache and os.path.isdir(env_cache):
        return env_cache
    cfg_path = os.path.join(ROOT_DIR, "launcher", "config.json")
    if os.path.isfile(cfg_path):
        try:
            with open(cfg_path, encoding="utf-8") as f:
                cd = str((json.load(f) or {}).get("cache_dir") or "").strip()
            if cd and os.path.isdir(cd):
                return cd
        except Exception:
            pass
    drv = os.path.splitdrive(game_dir)[0]
    if drv:
        cand = os.path.join(drv + os.sep, "Gamfs_BrownDust II")
        if os.path.isdir(cand):
            return cand
    import string
    for letter in string.ascii_uppercase:
        if letter in ("A", "B"):
            continue
        root = f"{letter}:\\"
        if not os.path.isdir(root):
            continue
        cand = os.path.join(root, "Gamfs_BrownDust II")
        if os.path.isdir(cand):
            return cand
    ll_unity = os.path.join(os.path.expanduser("~"), "AppData", "LocalLow", "Unity", "Gamfs_BrownDust II")
    if os.path.isdir(ll_unity):
        return ll_unity
    return os.path.join(drv + os.sep, "Gamfs_BrownDust II") if drv else r"D:\Gamfs_BrownDust II"


GAME_DIR = _resolve_game_dir()
GAME_DLL = os.path.join(GAME_DIR, "BrownDust II_Data", "Managed", "Assembly-CSharp.dll")
TRACE_ROOT = os.path.join(GAME_DIR, "BepInEx", "plugins", "BD2Trace", "traffic")
OFFICIAL_BUNDLE_CACHE = _find_official_bundle_cache(GAME_DIR)
CDN_ROOT = _resolve_cdn_root()
PRIVATE_BUNDLE_CACHE = os.path.join(PRIVATE_STATE, "BundleCache")
ANALYSIS_DB_DIR = os.path.join(ROOT_DIR, "analysis", "db")
ANALYSIS_EXPORT_DIR = os.path.join(ROOT_DIR, "analysis", "export")
DB_INDEX_CSV = os.path.join(ROOT_DIR, "analysis", "db-index.csv")
PROTO_MANIFEST = os.path.join(ROOT_DIR, "data", "protocol", "协议清单.json")
GAMEDATA_OUT_DIR = os.path.join(SERVER_DIR, "gamedata")
SYNC_STATE_PATH = os.path.join(GAMEDATA_OUT_DIR, "_sync_state.json")
SERVER_CTRL_PS1 = os.path.join(SERVER_DIR, "server_ctrl.ps1")

EXIT_DLL_MISMATCH = 3

_DEFAULT_CATALOG_SOUND_BYTES = (
    b'{\n  "catalogVersion": "20261202123633",\n'
    b'  "buildTarget": "StandaloneWindows64",\n  "entries": {}\n}\n'
)

_DB_PASSPHRASE = b"spdhdnlwmrpavmtm"
_DB_SALT_IV = b"SQLite format 3\x00"
_DB_KDF_ITER = 2010
_DB_PAGE_SIZE = 4096


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().upper()


def _atomic_write_bytes(path: str, data: bytes) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.tmp.{os.getpid()}"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def _atomic_write_text(path: str, text: str) -> None:
    _atomic_write_bytes(path, text.encode("utf-8"))


def _read_json(path: str, default):
    if not os.path.isfile(path):
        return default
    with open(path, "rb") as f:
        raw = f.read()
    if len(raw) >= 2 and raw[:2] == b"\x1f\x8b":
        import gzip as _gzip
        raw = _gzip.decompress(raw)
    return json.loads(raw.decode("utf-8"))


def _write_json(path: str, obj) -> None:
    _atomic_write_text(path, json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def _derive_db_key() -> bytes:
    pass_hex = hashlib.sha1(_DB_PASSPHRASE).hexdigest().upper().encode("ascii")
    return hashlib.pbkdf2_hmac("sha1", pass_hex, _DB_SALT_IV, _DB_KDF_ITER, 32)


def _check_client_dll_guard(server_cfg: dict) -> tuple[bool, str]:
    """核对客户端 Assembly-CSharp.dll 是否仍属于当前已适配版本。"""
    manifest = _read_json(MANIFEST_JSON, {})
    official_hash = ""
    for entry in manifest.get("files") or []:
        if str(entry.get("path") or "").endswith("Assembly-CSharp.dll"):
            official_hash = str(entry.get("sha256") or "")[:8].upper()
            break
    patched_hash = str(manifest.get("current_patched") or "")[:8].upper()
    valid_hashes = {h for h in (official_hash, patched_hash) if h}
    if not valid_hashes:
        return True, "manifest.json 未配置 DLL 哈希，跳过 DLL 守卫"
    if not os.path.isfile(GAME_DLL):
        return True, "未找到游戏目录 DLL，跳过本地 DLL 校验"
    actual_hash = _sha256_file(GAME_DLL)[:8].upper()
    if actual_hash not in valid_hashes:
        return False, (
            f"检测到客户端 Assembly-CSharp.dll 哈希已变更为 {actual_hash}"
            f"（已适配原版={official_hash} / 补丁={patched_hash}），属于客户端本体更新，跳过自动热更同步。"
        )
    return True, f"DLL={actual_hash} OK (client_version={server_cfg.get('market', {}).get('client_version', '')})"


def _inspect_latest_official_trace() -> dict[str, str]:
    """从最近的 official-* BD2Trace 会话中提取官服返回的真实版本信息（不发任何网络请求）。"""
    out = {"client_version": "", "bundle_version": "", "gamedata_version": "", "session": ""}
    if not os.path.isdir(TRACE_ROOT):
        return out
    dirs = [
        d for d in sorted(os.listdir(TRACE_ROOT), reverse=True)
        if d.startswith("official-") and os.path.isfile(os.path.join(TRACE_ROOT, d, "traffic.jsonl"))
    ]
    for d in dirs[:5]:
        tpath = os.path.join(TRACE_ROOT, d, "traffic.jsonl")
        found_any = False
        try:
            with open(tpath, encoding="utf-8", errors="ignore") as f:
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
                    url = str(ev.get("url") or "")
                    body = str(ev.get("body") or "")
                    if not body or not body.startswith("{"):
                        continue
                    if url.endswith("/MaintenanceInfo"):
                        try:
                            j = json.loads(body)
                            pb = base64.b64decode(j.get("data") or "")
                            dec = protocol.decode("MaintenanceInfoResponse", pb)
                            mi = dec.get("MarketInfo") or {}
                            if mi.get("Version"):
                                out["client_version"] = str(mi["Version"])
                            if mi.get("BundleVersion"):
                                out["bundle_version"] = str(mi["BundleVersion"])
                            found_any = True
                        except Exception:
                            pass
                    elif url.endswith("/ServerInfo"):
                        try:
                            j = json.loads(body)
                            pb = base64.b64decode(j.get("data") or "")
                            dec = protocol.decode("ServerInfoResponse", pb)
                            infos = dec.get("InfoList") or []
                            if infos and isinstance(infos[0], dict) and infos[0].get("GameDataVersion"):
                                out["gamedata_version"] = str(infos[0]["GameDataVersion"])
                            found_any = True
                        except Exception:
                            pass
            if found_any:
                out["session"] = d
                break
        except Exception:
            continue
    return out


def _build_sha1_to_dbname(proto_msgs: list[dict], target_sha1s: set[str]) -> dict[str, str]:
    """建立加密文件名（SHA1('<db>_v1')）到逻辑库名的映射。"""
    mapping: dict[str, str] = {}
    if os.path.isfile(DB_INDEX_CSV):
        with open(DB_INDEX_CSV, encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                db_name = (row.get("db") or "").strip()
                sha1 = (row.get("file_sha1") or "").strip().upper()
                if db_name and sha1:
                    mapping[sha1] = db_name

    def _register(name: str) -> None:
        s = hashlib.sha1(f"{name}_v1".encode("utf-8")).hexdigest().upper()
        mapping.setdefault(s, name)

    for name in ("common", "block", "FieldObjectSceneData", "Intro", "ClientLocal", "Cache"):
        _register(name)
    for m in proto_msgs:
        ns = str(m.get("ns") or "")
        if ns.startswith("Proto.Design."):
            _register(ns[len("Proto.Design."):])

    missing = [s for s in target_sha1s if s.upper() not in mapping]
    if missing:
        miss_set = {s.upper() for s in missing}
        for i in range(1, 30001):
            name = f"pack{i}"
            s = hashlib.sha1(f"{name}_v1".encode("utf-8")).hexdigest().upper()
            if s in miss_set:
                mapping[s] = name
                miss_set.remove(s)
                if not miss_set:
                    break
    return mapping


def _build_design_schema(proto_msgs: list[dict]) -> dict[tuple[str, str], dict[int, tuple[str, str]]]:
    schema: dict[tuple[str, str], dict[int, tuple[str, str]]] = {}
    for m in proto_msgs:
        ns = str(m.get("ns") or "")
        if not ns.startswith("Proto.Design."):
            continue
        tname = str(m.get("type") or "")
        fields: dict[int, tuple[str, str]] = {}
        for f in m.get("fields") or []:
            fields[int(f[0])] = (str(f[1]), str(f[2]))
        schema[(ns, tname)] = fields
    return schema


def _read_varint(buf: bytes, i: int) -> tuple[int, int]:
    shift = 0
    val = 0
    while True:
        b = buf[i]
        i += 1
        val |= (b & 0x7F) << shift
        if not (b & 0x80):
            return val, i
        shift += 7


def _skip_field(buf: bytes, i: int, wt: int) -> int:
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
    raise ValueError(f"unsupported wire type {wt}")


def _to_i32(v: int) -> int:
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def _decode_design_row(blob: bytes, fields: dict[int, tuple[str, str]]) -> dict:
    """按 Proto.Design.* 字段表将单条记录的 ProtoBuf BLOB 解码为 dict。"""
    out: dict = {}
    i = 0
    n = len(blob)
    while i < n:
        key, i = _read_varint(blob, i)
        fnum = key >> 3
        wt = key & 7
        spec = fields.get(fnum)
        if spec is None:
            i = _skip_field(blob, i, wt)
            continue
        fname, ftype = spec
        if ftype == "int32" and wt == 0:
            v, i = _read_varint(blob, i)
            out[fname] = _to_i32(v)
        elif ftype == "int64" and wt == 0:
            v, i = _read_varint(blob, i)
            out[fname] = v - (1 << 64) if v >= (1 << 63) else v
        elif ftype == "bool" and wt == 0:
            v, i = _read_varint(blob, i)
            out[fname] = bool(v)
        elif ftype == "double" and wt == 1:
            out[fname] = struct.unpack_from("<d", blob, i)[0]
            i += 8
        elif ftype == "float" and wt == 5:
            out[fname] = struct.unpack_from("<f", blob, i)[0]
            i += 4
        elif ftype == "string" and wt == 2:
            ln, i = _read_varint(blob, i)
            out[fname] = blob[i:i + ln].decode("utf-8")
            i += ln
        elif ftype == "repeated int32":
            arr = out.setdefault(fname, [])
            if wt == 2:
                ln, i = _read_varint(blob, i)
                end = i + ln
                while i < end:
                    v, i = _read_varint(blob, i)
                    arr.append(_to_i32(v))
            elif wt == 0:
                v, i = _read_varint(blob, i)
                arr.append(_to_i32(v))
            else:
                i = _skip_field(blob, i, wt)
        elif ftype == "repeated float":
            arr = out.setdefault(fname, [])
            if wt == 2:
                ln, i = _read_varint(blob, i)
                cnt = ln // 4
                arr.extend(struct.unpack_from(f"<{cnt}f", blob, i))
                i += ln
            elif wt == 5:
                arr.append(struct.unpack_from("<f", blob, i)[0])
                i += 4
            else:
                i = _skip_field(blob, i, wt)
        elif ftype == "repeated string" and wt == 2:
            ln, i = _read_varint(blob, i)
            out.setdefault(fname, []).append(blob[i:i + ln].decode("utf-8"))
            i += ln
        else:
            i = _skip_field(blob, i, wt)
    return out


def _decrypt_sqlcipher_db(enc_path: str, out_db_path: str, db_key: bytes) -> None:
    """用项目已验证的 SQLCipher 魔改参数解密单个 DB 并做完整性校验。"""
    with open(enc_path, "rb") as f:
        enc = f.read()
    if len(enc) == 0 or len(enc) % _DB_PAGE_SIZE != 0:
        raise ValueError(f"{os.path.basename(enc_path)} 长度 {len(enc)} 不是 {_DB_PAGE_SIZE} 的整数倍")

    dec = bytearray(len(enc))
    for off in range(0, len(enc), _DB_PAGE_SIZE):
        # 每页必须重新构造 AES 对象，避免 CBC 状态跨页污染
        cipher = AES.new(db_key, AES.MODE_CBC, _DB_SALT_IV)
        dec[off:off + _DB_PAGE_SIZE] = cipher.decrypt(enc[off:off + _DB_PAGE_SIZE])

    if bytes(dec[:16]) != _DB_SALT_IV:
        raise ValueError(f"{os.path.basename(enc_path)} 解密头部不是 SQLite format 3，密钥或格式可能已变更")

    os.makedirs(os.path.dirname(out_db_path), exist_ok=True)
    tmp_db = f"{out_db_path}.tmp.{os.getpid()}"
    with open(tmp_db, "wb") as f:
        f.write(dec)
    try:
        conn = sqlite3.connect(tmp_db)
        try:
            chk = conn.execute("PRAGMA integrity_check").fetchone()
            if not chk or chk[0] != "ok":
                raise ValueError(f"{os.path.basename(out_db_path)} integrity_check={chk}")
        finally:
            conn.close()
        os.replace(tmp_db, out_db_path)
    except Exception:
        if os.path.exists(tmp_db):
            os.remove(tmp_db)
        raise


def _export_db_to_jsonl(
    db_path: str,
    db_name: str,
    schema: dict[tuple[str, str], dict[int, tuple[str, str]]],
) -> tuple[int, int, int]:
    """将一个明文 SQLite 导出到 analysis/export/<db_name>/*.jsonl，返回 (表数, 行数, 失败数)。"""
    out_dir = os.path.join(ANALYSIS_EXPORT_DIR, db_name)
    os.makedirs(out_dir, exist_ok=True)
    ns = f"Proto.Design.{db_name}"
    conn = sqlite3.connect(db_path)
    tables = 0
    rows_total = 0
    errors = 0
    exported_files: set[str] = set()
    try:
        tbl_rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
        for (tname,) in tbl_rows:
            cols_info = conn.execute(f'PRAGMA table_info("{tname}")').fetchall()
            col_names = [c[1] for c in cols_info]
            msg_fields = schema.get((ns, tname))
            out_path = os.path.join(out_dir, f"{tname}.jsonl")
            tmp_path = f"{out_path}.tmp.{os.getpid()}"
            lines: list[str] = []
            if "ProtoBuf" in col_names and msg_fields is not None:
                pb_idx = col_names.index("ProtoBuf")
                for row in conn.execute(f'SELECT * FROM "{tname}"'):
                    blob = row[pb_idx]
                    if not blob:
                        continue
                    try:
                        obj = _decode_design_row(bytes(blob), msg_fields)
                        lines.append(json.dumps(obj, ensure_ascii=False))
                        rows_total += 1
                    except Exception:
                        errors += 1
            else:
                for row in conn.execute(f'SELECT * FROM "{tname}"'):
                    obj = {}
                    for idx, cname in enumerate(col_names):
                        val = row[idx]
                        if isinstance(val, (bytes, bytearray)):
                            val = base64.b64encode(bytes(val)).decode("ascii")
                        obj[cname] = val
                    lines.append(json.dumps(obj, ensure_ascii=False))
                    rows_total += 1
            _atomic_write_text(tmp_path, ("\n".join(lines) + "\n") if lines else "")
            os.replace(tmp_path, out_path)
            exported_files.add(f"{tname}.jsonl")
            tables += 1
    finally:
        conn.close()
    for fn in os.listdir(out_dir):
        if fn.endswith(".jsonl") and fn not in exported_files:
            os.remove(os.path.join(out_dir, fn))
    return tables, rows_total, errors


def _build_gamedata_archive(src_dir: str, gd_version: str) -> tuple[str, int]:
    out_dir = os.path.join(GAMEDATA_OUT_DIR, gd_version, "release")
    os.makedirs(out_dir, exist_ok=True)
    bin_path = os.path.join(out_dir, "common-dbdata.bin")
    info_path = os.path.join(out_dir, "common-dbdata.info")
    tmp_bin = f"{bin_path}.tmp.{os.getpid()}"
    files = [
        fn for fn in sorted(os.listdir(src_dir))
        if os.path.isfile(os.path.join(src_dir, fn)) and not fn.startswith(".")
    ]
    with zipfile.ZipFile(tmp_bin, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for fn in files:
            zf.write(os.path.join(src_dir, fn), arcname=fn)
    os.replace(tmp_bin, bin_path)
    size = os.path.getsize(bin_path)
    _atomic_write_text(info_path, f"{size}\n")
    return bin_path, size


def _is_export_db_stale(src_file_path: str, db_export_dir: str) -> bool:
    """判断 analysis/export/<db> 是否缺失、无 .jsonl 或早于源加密 DB 文件。"""
    if not os.path.isdir(db_export_dir):
        return True
    try:
        src_mtime = os.path.getmtime(src_file_path)
        jsonl_mtimes = [
            os.path.getmtime(os.path.join(db_export_dir, fn))
            for fn in os.listdir(db_export_dir)
            if fn.endswith(".jsonl") and os.path.isfile(os.path.join(db_export_dir, fn))
        ]
    except OSError:
        return True
    if not jsonl_mtimes:
        return True
    return src_mtime > max(jsonl_mtimes) + 2.0


def _sync_gamedata(
    server_cfg: dict,
    trace_info: dict[str, str],
    prev_state: dict,
    *,
    check_only: bool,
    force: bool,
) -> tuple[bool, dict]:
    src_dir = os.path.join(OFFICIAL_STATE, "Data", "t")
    if not os.path.isdir(src_dir):
        print(f"[GameData] 官服目录不存在: {src_dir}")
        return False, {"hashes": prev_state.get("db_hashes") or {}, "version": server_cfg["cdn"]["gamedata_version"]}

    cur_files = [
        fn for fn in sorted(os.listdir(src_dir))
        if os.path.isfile(os.path.join(src_dir, fn)) and not fn.startswith(".")
    ]
    cur_hashes = {fn: _sha256_file(os.path.join(src_dir, fn)) for fn in cur_files}
    prev_hashes: dict[str, str] = dict(prev_state.get("db_hashes") or {})
    cur_ver = str(server_cfg.get("cdn", {}).get("gamedata_version") or "")

    target_ver = trace_info.get("gamedata_version") or ""
    if not target_ver:
        if cur_hashes != prev_hashes and cur_files:
            newest_mtime = max(os.path.getmtime(os.path.join(src_dir, fn)) for fn in cur_files)
            target_ver = time.strftime("%Y%m%d%H%M%S", time.localtime(newest_mtime))
        else:
            target_ver = cur_ver

    bin_path = os.path.join(GAMEDATA_OUT_DIR, target_ver, "release", "common-dbdata.bin")
    info_path = os.path.join(GAMEDATA_OUT_DIR, target_ver, "release", "common-dbdata.info")
    archive_missing = not (os.path.isfile(bin_path) and os.path.isfile(info_path))

    changed_files = [fn for fn in cur_files if cur_hashes[fn] != prev_hashes.get(fn)]
    need_archive = force or cur_hashes != prev_hashes or target_ver != cur_ver or archive_missing

    cur_files_by_upper = {fn.upper(): fn for fn in cur_files}
    common_sha1 = hashlib.sha1(b"common_v1").hexdigest().upper()
    common_fn = cur_files_by_upper.get(common_sha1)
    client_ver = str(server_cfg.get("market", {}).get("client_version") or "").strip()
    is_v241_plus = False
    if client_ver:
        parts = []
        for p in client_ver.split("."):
            try:
                parts.append(int(p))
            except ValueError:
                break
        is_v241_plus = tuple(parts) >= (2, 41)
    idcard_jsonl = os.path.join(ANALYSIS_EXPORT_DIR, "common", "IdCardpictorialBookTable.jsonl")
    missing_required_common = is_v241_plus and (common_fn is not None) and (not os.path.isfile(idcard_jsonl))

    if not need_archive and not changed_files and not missing_required_common:
        return False, {"hashes": cur_hashes, "version": cur_ver, "changed_dbs": 0}

    proto_msgs = _read_json(PROTO_MANIFEST, [])
    sha1_map = _build_sha1_to_dbname(proto_msgs, set(cur_files))
    missing_plain = [
        fn for fn in cur_files
        if not os.path.isdir(os.path.join(ANALYSIS_EXPORT_DIR, sha1_map.get(fn.upper(), fn)))
    ]
    stale_plain = [
        fn for fn in cur_files
        if _is_export_db_stale(
            os.path.join(src_dir, fn),
            os.path.join(ANALYSIS_EXPORT_DIR, sha1_map.get(fn.upper(), fn)),
        )
    ]

    if force:
        todo_files = list(cur_files)
    elif not prev_hashes:
        # 首次建立同步基准（含热更新补丁未带 analysis/export 场景）：若版本变化则全量解包，否则仅解包缺失或旧于 Data/t 的库
        todo_files = list(cur_files) if (target_ver != cur_ver) else sorted(set(missing_plain) | set(stale_plain))
    else:
        todo_files = sorted(set(changed_files) | set(missing_plain) | set(stale_plain))
    if missing_required_common and common_fn and common_fn not in todo_files:
        todo_files = sorted(set(todo_files) | {common_fn})

    if not need_archive and not todo_files:
        return False, {"hashes": cur_hashes, "version": cur_ver, "changed_dbs": 0}

    print(
        f"[GameData] 待同步: version {cur_ver} -> {target_ver}, "
        f"变更/待解包 DB={len(todo_files)}/{len(cur_files)}, archive_missing={archive_missing}, "
        f"missing_idcard={missing_required_common}"
    )
    if check_only:
        return True, {"hashes": cur_hashes, "version": target_ver, "changed_dbs": len(todo_files)}

    t0 = time.time()
    if need_archive:
        packed_path, packed_size = _build_gamedata_archive(src_dir, target_ver)
        print(f"[GameData] 打包完成: {packed_path} ({packed_size} B)")

    if todo_files:
        db_key = _derive_db_key()
        schema = _build_design_schema(proto_msgs)
        total_tables = 0
        total_rows = 0
        total_errs = 0
        for fn in todo_files:
            db_name = sha1_map.get(fn.upper())
            if not db_name:
                raise RuntimeError(f"无法将加密文件名 {fn} 映射到已知 dbName")
            enc_path = os.path.join(src_dir, fn)
            out_db = os.path.join(ANALYSIS_DB_DIR, f"{db_name}.db")
            _decrypt_sqlcipher_db(enc_path, out_db, db_key)
            t_cnt, r_cnt, err_cnt = _export_db_to_jsonl(out_db, db_name, schema)
            total_tables += t_cnt
            total_rows += r_cnt
            total_errs += err_cnt
        if total_errs:
            raise RuntimeError(f"protobuf 解码出现 {total_errs} 条错误，中止更新配置")
        print(
            f"[GameData] 解密并导出 {len(todo_files)} 个 DB -> {total_tables} 张表 / {total_rows} 行 / 0 错误"
            f" ({time.time() - t0:.2f}s)"
        )

    server_cfg.setdefault("cdn", {})["gamedata_version"] = target_ver
    return True, {"hashes": cur_hashes, "version": target_ver, "changed_dbs": len(todo_files)}


def _read_official_playerprefs_bundle_info() -> tuple[str, str]:
    """从官服 PlayerPrefs（official/playerprefs.reg 或活跃状态 HKCU）读取 bundle_catalog_version (HD/ver 或 SD/ver)。"""
    raw_val = ""
    if winreg is not None and not _is_private_mode_active():
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNITY_PREFS_REG_PATH, 0, winreg.KEY_READ)
            try:
                cur_val, _ = winreg.QueryValueEx(key, "bundle_catalog_version_h3949374808")
                if isinstance(cur_val, (bytes, bytearray)):
                    raw_val = bytes(cur_val).split(b"\x00", 1)[0].decode("ascii", errors="ignore").strip()
            finally:
                winreg.CloseKey(key)
        except OSError:
            raw_val = ""

    if not raw_val:
        off_reg = os.path.join(ROOT_DIR, "client", "profiles", "official", "playerprefs.reg")
        if os.path.isfile(off_reg):
            try:
                with open(off_reg, "r", encoding="utf-16", errors="ignore") as f:
                    text = f.read()
                m = re.search(
                    r'^"bundle_catalog_version_h3949374808"=hex:([^\r\n]*(?:\r?\n[ \t]+[^\r\n]*)*)',
                    text,
                    re.MULTILINE,
                )
                if m:
                    cleaned = re.sub(r"[\\\s]+", "", m.group(1))
                    data = bytes(int(tok, 16) for tok in cleaned.split(",") if tok)
                    raw_val = data.split(b"\x00", 1)[0].decode("ascii", errors="ignore").strip()
            except Exception:
                raw_val = ""

    if "/" in raw_val:
        res_part, ver_part = raw_val.split("/", 1)
        res_up = res_part.strip().upper()
        ver_clean = ver_part.strip()
        if res_up in ("HD", "SD") and ver_clean:
            return res_up, ver_clean
    return "", ""


def _is_same_drive(path_a: str, path_b: str) -> bool:
    da = os.path.splitdrive(os.path.abspath(path_a))[0].lower()
    db = os.path.splitdrive(os.path.abspath(path_b))[0].lower()
    if da and db:
        return da == db
    return True


def _link_or_copy(src: str, dst: str) -> None:
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if os.path.exists(dst):
        try:
            if os.path.samefile(src, dst):
                return
        except OSError:
            pass
        os.remove(dst)
    try:
        os.link(src, dst)
    except OSError:
        shutil.copyfile(src, dst)


def _ensure_catalog_sound_file(target_dir: str) -> str:
    sound_dst = os.path.join(target_dir, "catalog_sound.json")
    if os.path.isfile(sound_dst):
        return sound_dst
    for mode in ("official", "private"):
        sd_dir = os.path.join(ROOT_DIR, "client", "state", mode, "SoundData")
        for fn in ("catalog_sound.json", "catalog_sound_hd.json", "catalog_sound_sd.json"):
            cand = os.path.join(sd_dir, fn)
            if os.path.isfile(cand):
                shutil.copyfile(cand, sound_dst)
                return sound_dst
    _atomic_write_bytes(sound_dst, _DEFAULT_CATALOG_SOUND_BYTES)
    return sound_dst


def _extract_streaming_catalog_hash(sa_cat_path: str) -> str:
    try:
        with open(sa_cat_path, "rb") as f:
            head = f.read(4096)
        m = re.search(rb'"m_BuildResultHash"\s*:\s*"([0-9a-fA-F]{16,64})"', head)
        if m:
            return m.group(1).decode("ascii")
        h = hashlib.md5()
        with open(sa_cat_path, "rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return ""


def _count_dir_entries(path: str) -> int:
    """统计缓存目录中 bundleName/hash 子项总数（两级 scandir），能感知已有 bundleName 目录下的新哈希下载。"""
    if not path or not os.path.isdir(path):
        return 0
    total = 0
    try:
        with os.scandir(path) as it:
            for entry in it:
                total += 1
                try:
                    if entry.is_dir(follow_symlinks=False):
                        with os.scandir(entry.path) as sub:
                            total += sum(1 for _ in sub)
                except OSError:
                    pass
    except OSError:
        return total
    return total


def _is_addr_dir_stale_vs_streaming(addr_dir: str, sa_cat: str) -> bool:
    if not sa_cat or not os.path.isfile(sa_cat):
        return False
    cat_path = os.path.join(addr_dir, "catalog_alpha.json")
    hash_path = os.path.join(addr_dir, "catalog_alpha.hash")
    if not os.path.isfile(cat_path):
        return os.path.isfile(hash_path)
    try:
        return (
            os.path.getsize(cat_path) < os.path.getsize(sa_cat)
            and (os.path.getmtime(sa_cat) - os.path.getmtime(cat_path) > 86400)
        )
    except OSError:
        return False


def _select_addressables_source(sa_cat: str) -> tuple[str, str, bool]:
    sa_hash = _extract_streaming_catalog_hash(sa_cat) if (sa_cat and os.path.isfile(sa_cat)) else ""
    raw_cands = [
        os.path.join(OFFICIAL_STATE, "com.unity.addressables"),
        os.path.join(PRIVATE_STATE, "com.unity.addressables"),
        os.path.join(LL_GAME_DIR, "com.unity.addressables"),
    ]
    cands: list[str] = []
    seen: set[str] = set()
    for p in raw_cands:
        if not p or not os.path.isdir(p):
            continue
        rp = os.path.realpath(p).lower()
        if rp not in seen:
            seen.add(rp)
            cands.append(p)

    # 单独挑选最新可用的 file.json
    chosen_fj = ""
    best_fj_mtime = -1.0
    for d in cands:
        fj = os.path.join(d, "file.json")
        if not os.path.isfile(fj):
            continue
        try:
            mt = os.path.getmtime(fj)
        except OSError:
            mt = 0.0
        if mt > best_fj_mtime:
            best_fj_mtime = mt
            chosen_fj = fj

    by_hash: dict[str, tuple[tuple[int, int, float], str, float, int]] = {}
    off_real = os.path.realpath(os.path.join(OFFICIAL_STATE, "com.unity.addressables")).lower()
    for d in cands:
        if _is_addr_dir_stale_vs_streaming(d, sa_cat):
            continue
        hp = os.path.join(d, "catalog_alpha.hash")
        cp = os.path.join(d, "catalog_alpha.json")
        if not (os.path.isfile(hp) and os.path.isfile(cp)):
            continue
        try:
            with open(hp, encoding="utf-8") as f:
                h = f.read().strip()
            mt = os.path.getmtime(cp)
        except OSError:
            continue
        has_fj = 1 if os.path.isfile(os.path.join(d, "file.json")) else 0
        is_off = 1 if os.path.realpath(d).lower() == off_real else 0
        # 相同 hash 下优先有 file.json -> 官方目录 -> 更新时间
        in_group_score = (has_fj, is_off, mt)
        prev = by_hash.get(h)
        if prev is None or in_group_score > prev[0]:
            by_hash[h] = (in_group_score, d, mt, is_off)

    if by_hash:
        # 不同 hash 间优先真实热更（!= sa_hash），其次取最新 mtime（避免旧私服完整目录压过新官服目录）
        best_h = max(
            by_hash.keys(),
            key=lambda h: (1 if (h and h != sa_hash) else 0, by_hash[h][2], by_hash[h][3], by_hash[h][0][0]),
        )
        chosen_dir = by_hash[best_h][1]
        dir_fj = os.path.join(chosen_dir, "file.json")
        return chosen_dir, (dir_fj if os.path.isfile(dir_fj) else ""), False

    if sa_cat and os.path.isfile(sa_cat) and sa_hash:
        return "", chosen_fj, True

    return os.path.join(OFFICIAL_STATE, "com.unity.addressables"), chosen_fj, False


def _sync_addressables(
    server_cfg: dict,
    trace_info: dict[str, str],
    prev_state: dict,
    *,
    check_only: bool,
    force: bool,
) -> tuple[bool, dict]:
    sa_cat = os.path.join(GAME_DIR, "BrownDust II_Data", "StreamingAssets", "aa", "catalog.json")
    chosen_addr_dir, fj_path, use_streaming_fallback = _select_addressables_source(sa_cat)
    cur_off_count = _count_dir_entries(OFFICIAL_BUNDLE_CACHE)
    if use_streaming_fallback:
        off_cat_hash = _extract_streaming_catalog_hash(sa_cat)
        if not off_cat_hash:
            return False, {
                "catalog_hash": prev_state.get("catalog_hash") or "",
                "version": server_cfg["cdn"]["version"],
                "official_cache_entries": cur_off_count,
            }
        hash_path = ""
        cat_path = ""
    else:
        hash_path = os.path.join(chosen_addr_dir, "catalog_alpha.hash")
        cat_path = os.path.join(chosen_addr_dir, "catalog_alpha.json")
        if not os.path.isfile(hash_path):
            return False, {
                "catalog_hash": prev_state.get("catalog_hash") or "",
                "version": server_cfg["cdn"]["version"],
                "official_cache_entries": cur_off_count,
            }
        with open(hash_path, encoding="utf-8") as f:
            off_cat_hash = f.read().strip()
    cur_ver = str(server_cfg.get("cdn", {}).get("version") or "")
    pref_res, pref_ver = _read_official_playerprefs_bundle_info()
    res = pref_res if pref_res in ("HD", "SD") else str(server_cfg.get("cdn", {}).get("resolution") or "HD").upper()
    if res not in ("HD", "SD"):
        res = "HD"
    other_res = "SD" if res == "HD" else "HD"

    cdn_ver_dir = os.path.join(CDN_ROOT, "StandaloneWindows64", res, cur_ver)
    cdn_hash_path = os.path.join(cdn_ver_dir, "catalog_alpha.hash")
    cdn_cat_hash = ""
    if os.path.isfile(cdn_hash_path):
        with open(cdn_hash_path, encoding="utf-8") as f:
            cdn_cat_hash = f.read().strip()

    fj = _read_json(fj_path, {}) if (fj_path and os.path.isfile(fj_path)) else {}
    cand_ver = trace_info.get("bundle_version") or pref_ver or ""
    if use_streaming_fallback and cur_ver and re.match(r"^\d{14}$", cur_ver):
        target_ver = cur_ver
    elif cand_ver:
        if cur_ver and re.match(r"^\d{14}$", cur_ver) and re.match(r"^\d{14}$", cand_ver) and cand_ver < cur_ver:
            target_ver = cur_ver
        else:
            target_ver = cand_ver
    else:
        if not cdn_cat_hash and cur_ver:
            # 首次初始化 CDN 时保留 server.json 原有 BundleVersion（避免误被 file.json 的 build version 覆盖）
            target_ver = cur_ver
        elif off_cat_hash != cdn_cat_hash:
            mtime_src = sa_cat if use_streaming_fallback else hash_path
            target_ver = str(fj.get("version") or "") or time.strftime(
                "%Y%m%d%H%M%S", time.localtime(os.path.getmtime(mtime_src))
            )
        else:
            target_ver = cur_ver

    target_dir = os.path.join(CDN_ROOT, "StandaloneWindows64", res, target_ver)
    sibling_dir = os.path.join(CDN_ROOT, "StandaloneWindows64", other_res, target_ver)
    req_meta = ["catalog_alpha.hash", "catalog_alpha.json", "catalog_sound.json"]
    if fj_path and os.path.isfile(fj_path):
        req_meta.append("catalog_alpha_file_hash.json")
    meta_missing = any(
        not os.path.isfile(os.path.join(d, fname))
        for d in (target_dir, sibling_dir)
        for fname in req_meta
    )

    prev_off_count = int(prev_state.get("official_cache_entries") or 0)
    prev_cdn_missing = int(prev_state.get("cdn_missing_bundles") or 0)
    cache_grew = (cur_off_count > 0) and (prev_cdn_missing > 0 and cur_off_count > prev_off_count)

    need_sync = force or (off_cat_hash != cdn_cat_hash) or (target_ver != cur_ver) or meta_missing or cache_grew
    if not need_sync:
        return False, {
            "catalog_hash": off_cat_hash,
            "version": cur_ver,
            "addr_src_dir": "" if use_streaming_fallback else chosen_addr_dir,
            "missing": prev_cdn_missing,
            "official_cache_entries": cur_off_count,
        }

    bundles = fj.get("bundles") or []
    print(f"[BundleCDN] 待同步: version {cur_ver} -> {target_ver}, catalog_hash={off_cat_hash[:12]}, bundles={len(bundles)}")
    if check_only:
        return True, {
            "catalog_hash": off_cat_hash,
            "version": target_ver,
            "addr_src_dir": "" if use_streaming_fallback else chosen_addr_dir,
            "missing": prev_cdn_missing,
            "official_cache_entries": cur_off_count,
        }

    os.makedirs(target_dir, exist_ok=True)
    os.makedirs(sibling_dir, exist_ok=True)

    prev_hashes_by_name: dict[str, str] = {}
    prev_fj_path = os.path.join(cdn_ver_dir, "catalog_alpha_file_hash.json")
    if os.path.isdir(cdn_ver_dir) and os.path.isfile(prev_fj_path):
        for b in (_read_json(prev_fj_path, {}).get("bundles") or []):
            prev_hashes_by_name[str(b.get("readableName") or "")] = str(b.get("hash") or "")

    linked = 0
    reused = 0
    missing = 0
    skipped_cross_drive = 0
    for b in bundles:
        bname = str(b.get("bundleName") or "")
        bhash = str(b.get("hash") or "")
        rname = str(b.get("readableName") or "")
        if not (bname and bhash and rname):
            continue
        dst = os.path.join(target_dir, rname.replace("/", os.sep) + ".bundle")
        if os.path.isfile(dst) and os.path.getsize(dst) == int(b.get("size") or -1):
            continue
        src_cache = os.path.join(OFFICIAL_BUNDLE_CACHE, bname, bhash, "__data")
        src_prev = os.path.join(cdn_ver_dir, rname.replace("/", os.sep) + ".bundle")
        src = None
        is_reused = False
        if os.path.isfile(src_cache):
            src = src_cache
        elif prev_hashes_by_name.get(rname) == bhash and os.path.isfile(src_prev):
            src = src_prev
            is_reused = True
        if src is None:
            missing += 1
            continue
        if not _is_same_drive(src, dst):
            skipped_cross_drive += 1
            continue
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if os.path.exists(dst):
            try:
                if os.path.samefile(src, dst):
                    continue
            except OSError:
                pass
            os.remove(dst)
        try:
            os.link(src, dst)
        except OSError:
            # 跨盘/不支持硬链时不再整包复制进 server/cdn，由 app.py 直接回退读取官方缓存
            skipped_cross_drive += 1
            continue
        if is_reused:
            reused += 1
        else:
            linked += 1

    if use_streaming_fallback:
        shutil.copyfile(sa_cat, os.path.join(target_dir, "catalog_alpha.json"))
        _atomic_write_bytes(os.path.join(target_dir, "catalog_alpha.hash"), off_cat_hash.encode("ascii"))
        if fj_path and os.path.isfile(fj_path):
            shutil.copyfile(fj_path, os.path.join(target_dir, "catalog_alpha_file_hash.json"))
    else:
        # catalog_alpha.json 若在 Addressables 目录缺失，回退到客户端 StreamingAssets\aa\catalog.json
        cat_src = cat_path if (cat_path and os.path.isfile(cat_path)) else sa_cat
        for src, name in (
            (cat_src, "catalog_alpha.json"),
            (hash_path, "catalog_alpha.hash"),
            (fj_path, "catalog_alpha_file_hash.json"),
        ):
            if src and os.path.isfile(src):
                shutil.copyfile(src, os.path.join(target_dir, name))

    sound_src = _ensure_catalog_sound_file(target_dir)
    for name in ("catalog_alpha.json", "catalog_alpha.hash", "catalog_alpha_file_hash.json", "catalog_sound.json"):
        primary_f = sound_src if name == "catalog_sound.json" else os.path.join(target_dir, name)
        if os.path.isfile(primary_f):
            _link_or_copy(primary_f, os.path.join(sibling_dir, name))

    server_cfg.setdefault("cdn", {})["version"] = target_ver
    server_cfg["cdn"]["version_sd"] = target_ver
    server_cfg["cdn"]["mirror_version"] = target_ver
    extra_cdn = f", 跨盘免拷={skipped_cross_drive}" if skipped_cross_drive else ""
    print(f"[BundleCDN] 同步完成: 新增硬链={linked}, 沿用旧版={reused}, 未下载跳过={missing}{extra_cdn} -> {target_dir} (+ {other_res})")
    return True, {
        "catalog_hash": off_cat_hash,
        "version": target_ver,
        "addr_src_dir": "" if use_streaming_fallback else chosen_addr_dir,
        "missing": missing,
        "official_cache_entries": cur_off_count,
    }


def _sync_private_bundle_cache(
    cdn_info: dict,
    prev_state: dict,
    *,
    check_only: bool,
    force: bool,
    force_cache: bool,
) -> tuple[bool, dict]:
    """将官服/CDN 的 bundle __data 以 NTFS 硬链接增量同步并去重到自建服 BundleCache。"""
    cat_hash = str(cdn_info.get("catalog_hash") or "")
    ver = str(cdn_info.get("version") or "")
    root_info = os.path.join(PRIVATE_BUNDLE_CACHE, "__info")
    prev_cat = str(prev_state.get("bundle_cache_catalog_hash") or "")
    cur_off_count = _count_dir_entries(OFFICIAL_BUNDLE_CACHE)
    cur_priv_count = _count_dir_entries(PRIVATE_BUNDLE_CACHE)
    prev_missing = int(prev_state.get("bundle_cache_missing") or 0)
    prev_off_count = int(prev_state.get("official_cache_entries") or 0)

    fj_cands: list[str] = []
    addr_src_dir = str(cdn_info.get("addr_src_dir") or "")
    if addr_src_dir:
        fj_cands.append(os.path.join(addr_src_dir, "file.json"))
    fj_cands.extend([
        os.path.join(OFFICIAL_STATE, "com.unity.addressables", "file.json"),
        os.path.join(PRIVATE_STATE, "com.unity.addressables", "file.json"),
    ])
    if ver:
        fj_cands.extend([
            os.path.join(CDN_ROOT, "StandaloneWindows64", "HD", ver, "catalog_alpha_file_hash.json"),
            os.path.join(CDN_ROOT, "StandaloneWindows64", "SD", ver, "catalog_alpha_file_hash.json"),
        ])
    fj_path = next((p for p in fj_cands if p and os.path.isfile(p)), "")
    fj = _read_json(fj_path, {}) if fj_path else {}
    bundles = fj.get("bundles") or []
    if not bundles:
        return False, {
            "catalog_hash": prev_cat,
            "linked": 0,
            "deduped": 0,
            "saved_bytes": 0,
            "missing": prev_missing,
            "official_cache_entries": cur_off_count,
        }

    cache_grew = (cur_off_count > 0) and (
        (prev_off_count > 0 and cur_off_count > prev_off_count)
        or (prev_missing > 0 and cur_off_count > prev_off_count)
        or (prev_off_count == 0 and cur_priv_count == 0)
        or (prev_off_count == 0 and cur_off_count > cur_priv_count + 50)
    )

    if not force and not force_cache and not cache_grew and cat_hash and prev_cat == cat_hash and os.path.isfile(root_info):
        return False, {
            "catalog_hash": cat_hash,
            "linked": 0,
            "deduped": 0,
            "saved_bytes": 0,
            "missing": prev_missing,
            "official_cache_entries": cur_off_count,
        }

    linked = 0
    deduped = 0
    already_ok = 0
    missing = 0
    saved_bytes = 0
    now_ts = int(time.time())

    if not check_only:
        os.makedirs(PRIVATE_BUNDLE_CACHE, exist_ok=True)
        if not os.path.isfile(root_info):
            off_root_info = os.path.join(OFFICIAL_BUNDLE_CACHE, "__info")
            if os.path.isfile(off_root_info):
                shutil.copyfile(off_root_info, root_info)
            else:
                _atomic_write_bytes(root_info, f"1809514608\n1\n{now_ts}\n".encode("ascii"))

    for b in bundles:
        bname = str(b.get("bundleName") or "")
        bhash = str(b.get("hash") or "")
        rname = str(b.get("readableName") or "")
        if not (bname and bhash):
            continue

        src_data = os.path.join(OFFICIAL_BUNDLE_CACHE, bname, bhash, "__data")
        if not os.path.isfile(src_data) and ver and rname:
            cand = os.path.join(CDN_ROOT, "StandaloneWindows64", "HD", ver, rname.replace("/", os.sep) + ".bundle")
            if os.path.isfile(cand):
                src_data = cand
        if not os.path.isfile(src_data):
            missing += 1
            continue

        src_stat = os.stat(src_data)
        dst_dir = os.path.join(PRIVATE_BUNDLE_CACHE, bname, bhash)
        dst_data = os.path.join(dst_dir, "__data")
        dst_info = os.path.join(dst_dir, "__info")

        has_dst = os.path.isfile(dst_data)
        dst_stat = os.stat(dst_data) if has_dst else None
        need_data = (
            (not has_dst)
            or (dst_stat.st_ino != src_stat.st_ino)
            or (dst_stat.st_dev != src_stat.st_dev)
        )
        is_dedup = has_dst and need_data
        need_info = not os.path.isfile(dst_info)

        if not need_data and not need_info:
            already_ok += 1
            continue

        if check_only:
            if need_data:
                if is_dedup:
                    deduped += 1
                    saved_bytes += dst_stat.st_size
                else:
                    linked += 1
            continue

        os.makedirs(dst_dir, exist_ok=True)
        if need_data:
            old_size = dst_stat.st_size if dst_stat is not None else 0
            tmp = dst_data + ".hl.tmp"
            if os.path.exists(tmp):
                os.remove(tmp)
            try:
                os.link(src_data, tmp)
                os.replace(tmp, dst_data)
                if is_dedup:
                    deduped += 1
                    saved_bytes += old_size
                else:
                    linked += 1
            except OSError:
                if os.path.exists(tmp):
                    os.remove(tmp)
                if not os.path.isfile(dst_data):
                    shutil.copyfile(src_data, dst_data)
                    linked += 1

        if need_info:
            src_info = os.path.join(OFFICIAL_BUNDLE_CACHE, bname, bhash, "__info")
            if os.path.isfile(src_info):
                shutil.copyfile(src_info, dst_info)
            else:
                _atomic_write_bytes(dst_info, f"-1\n{now_ts}\n1\n__data\n".encode("ascii"))

    print(
        f"[BundleCache] 预填与去重完成: 新增硬链={linked}, 去重={deduped} "
        f"(省空间={saved_bytes / (1024 ** 3):.2f} GB), 已共享={already_ok}, 缺失跳过={missing}"
    )
    info = {
        "catalog_hash": cat_hash,
        "linked": linked,
        "deduped": deduped,
        "saved_bytes": saved_bytes,
        "missing": missing,
        "official_cache_entries": cur_off_count,
    }
    if check_only:
        return (linked > 0 or deduped > 0), info
    return (linked > 0 or deduped > 0 or prev_cat != cat_hash), info


def _sync_sounddata(*, check_only: bool, force: bool) -> tuple[bool, int]:
    off_sd = os.path.join(OFFICIAL_STATE, "SoundData")
    pri_sd = os.path.join(PRIVATE_STATE, "SoundData")
    if not os.path.isdir(off_sd):
        return False, 0

    same_drv = _is_same_drive(off_sd, pri_sd)
    todo: list[tuple[str, str]] = []
    for root, _, files in os.walk(off_sd):
        rel_dir = os.path.relpath(root, off_sd)
        for fn in files:
            src = os.path.join(root, fn)
            dst = os.path.join(pri_sd, rel_dir, fn) if rel_dir != "." else os.path.join(pri_sd, fn)
            if os.path.isfile(dst) and not force:
                try:
                    st_s = os.stat(src)
                    st_d = os.stat(dst)
                    if st_s.st_ino and st_s.st_ino == st_d.st_ino and st_s.st_dev == st_d.st_dev:
                        continue
                    if same_drv and st_s.st_dev == st_d.st_dev and st_s.st_ino and st_d.st_ino:
                        todo.append((src, dst))
                        continue
                except OSError:
                    pass
            if force or not os.path.isfile(dst) or _sha256_file(src) != _sha256_file(dst):
                todo.append((src, dst))

    if not todo:
        return False, 0
    print(f"[SoundData] 待同步文件={len(todo)}")
    if check_only:
        return True, len(todo)

    for src, dst in todo:
        _link_or_copy(src, dst)
    print(f"[SoundData] 同步完成: {len(todo)} 个文件 -> {pri_sd}")
    return True, len(todo)


def _is_private_mode_active() -> bool:
    if not os.path.exists(LL_GAME_DIR):
        return False
    return os.path.realpath(LL_GAME_DIR).rstrip("\\/").lower() == os.path.realpath(PRIVATE_STATE).rstrip("\\/").lower()


def _sync_flat_dir(
    src_dir: str,
    dst_dir: str,
    names: list[str] | None = None,
    *,
    clean_extra: bool = False,
    check_only: bool,
    force: bool,
) -> tuple[bool, int]:
    """增量同步单个目录下的文件（比较大小 + SHA256），可选清理目标多余文件。"""
    if not os.path.isdir(src_dir):
        return False, 0
    src_names = names if names is not None else sorted(
        fn for fn in os.listdir(src_dir) if os.path.isfile(os.path.join(src_dir, fn))
    )
    todo: list[tuple[str, str]] = []
    for fn in src_names:
        src = os.path.join(src_dir, fn)
        dst = os.path.join(dst_dir, fn)
        if not os.path.isfile(src):
            continue
        if force or not os.path.isfile(dst) or os.path.getsize(src) != os.path.getsize(dst) or _sha256_file(src) != _sha256_file(dst):
            todo.append((src, dst))

    extras: list[str] = []
    if clean_extra and os.path.isdir(dst_dir):
        keep = set(src_names)
        for fn in os.listdir(dst_dir):
            p = os.path.join(dst_dir, fn)
            if os.path.isfile(p) and fn not in keep:
                extras.append(p)

    changed_count = len(todo) + len(extras)
    if not changed_count:
        return False, 0
    if check_only:
        return True, changed_count

    os.makedirs(dst_dir, exist_ok=True)
    for src, dst in todo:
        shutil.copyfile(src, dst)
    for p in extras:
        os.remove(p)
    return True, changed_count


def _format_reg_hex_line(name: str, data: bytes) -> str:
    return f'"{name}"=hex:' + ",".join(f"{b:02x}" for b in data)


def _patch_playerprefs_reg_file(reg_path: str, updates: dict[str, bytes], *, check_only: bool) -> bool:
    if not os.path.isfile(reg_path):
        return False
    with open(reg_path, "r", encoding="utf-16") as f:
        text = f.read()

    changed = False
    new_text = text
    for name, raw_bytes in updates.items():
        pat = re.compile(rf'^"{re.escape(name)}"=hex:[^\r\n]*(?:\r?\n[ \t]+[^\r\n]*)*', re.MULTILINE)
        rep_line = _format_reg_hex_line(name, raw_bytes)
        m = pat.search(new_text)
        if m:
            hex_part = m.group(0).split("=hex:", 1)[1]
            cleaned = re.sub(r"[\\\s]+", "", hex_part)
            cur_bytes = bytes(int(tok, 16) for tok in cleaned.split(",") if tok)
            if cur_bytes != raw_bytes:
                new_text = new_text[:m.start()] + rep_line + new_text[m.end():]
                changed = True
        else:
            if not new_text.endswith("\n"):
                new_text += "\r\n"
            new_text += rep_line + "\r\n"
            changed = True

    if changed and not check_only:
        fd, tmp = tempfile.mkstemp(prefix=".bd2prefs-", dir=os.path.dirname(reg_path))
        os.close(fd)
        try:
            with open(tmp, "w", encoding="utf-16", newline="\r\n") as f:
                f.write(new_text.replace("\r\n", "\n"))
            os.replace(tmp, reg_path)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
    return changed


def _patch_live_private_registry(updates: dict[str, bytes], *, check_only: bool) -> bool:
    if winreg is None or not _is_private_mode_active():
        return False
    changed = False
    access = winreg.KEY_READ if check_only else (winreg.KEY_READ | winreg.KEY_SET_VALUE)
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNITY_PREFS_REG_PATH, 0, access)
    except OSError:
        return False
    try:
        for name, raw_bytes in updates.items():
            same = False
            try:
                cur_val, cur_type = winreg.QueryValueEx(key, name)
                same = (cur_type == winreg.REG_BINARY and bytes(cur_val) == raw_bytes)
            except OSError:
                same = False
            if not same:
                changed = True
                if not check_only:
                    winreg.SetValueEx(key, name, 0, winreg.REG_BINARY, raw_bytes)
    finally:
        winreg.CloseKey(key)
    return changed


def _sync_private_client_state(
    server_cfg: dict,
    gd_info: dict,
    cdn_info: dict,
    prev_state: dict,
    *,
    check_only: bool,
    force: bool,
    force_cache: bool,
    sync_gamedata: bool = True,
) -> tuple[bool, dict]:
    """同步客户端本地配置表(Data/t)、Addressables目录与自建服 PlayerPrefs 版本键，彻底免检查免弹窗。"""
    res = str(server_cfg.get("cdn", {}).get("resolution") or "HD").upper()
    bver = str(cdn_info.get("version") or server_cfg.get("cdn", {}).get("version") or "")
    gver = (
        str(gd_info.get("version") or server_cfg.get("cdn", {}).get("gamedata_version") or "")
        if sync_gamedata
        else str(prev_state.get("client_state_gd_ver") or server_cfg.get("cdn", {}).get("gamedata_version") or "")
    )
    cat_hash = str(cdn_info.get("catalog_hash") or "")
    info = {"gd_ver": gver, "bundle_ver": bver, "catalog_hash": cat_hash}

    addr_src_dir = str(cdn_info.get("addr_src_dir") or "") or os.path.join(OFFICIAL_STATE, "com.unity.addressables")
    priv_addr_dir = os.path.join(PRIVATE_STATE, "com.unity.addressables")
    priv_hash_path = os.path.join(priv_addr_dir, "catalog_alpha.hash")
    priv_hash_ok = False
    if cat_hash and os.path.isfile(priv_hash_path):
        try:
            with open(priv_hash_path, encoding="utf-8") as f:
                priv_hash_ok = (f.read().strip() == cat_hash)
        except OSError:
            priv_hash_ok = False

    same_stamp = (
        not force
        and not force_cache
        and bool(bver and cat_hash)
        and (not sync_gamedata or (bool(gver) and prev_state.get("client_state_gd_ver") == gver))
        and prev_state.get("client_state_bundle_ver") == bver
        and prev_state.get("client_state_catalog_hash") == cat_hash
        and priv_hash_ok
    )

    dt_changed, dt_cnt = (False, 0)
    ad_changed, ad_cnt = (False, 0)
    if not same_stamp:
        if sync_gamedata:
            dt_changed, dt_cnt = _sync_flat_dir(
                os.path.join(OFFICIAL_STATE, "Data", "t"),
                os.path.join(PRIVATE_STATE, "Data", "t"),
                clean_extra=True,
                check_only=check_only,
                force=force,
            )
        if os.path.isdir(addr_src_dir) and os.path.realpath(addr_src_dir).lower() != os.path.realpath(priv_addr_dir).lower():
            ad_changed, ad_cnt = _sync_flat_dir(
                addr_src_dir,
                priv_addr_dir,
                names=["catalog_alpha.hash", "catalog_alpha.json", "file.json"],
                check_only=check_only,
                force=force,
            )

    reg_updates: dict[str, bytes] = {}
    if bver:
        reg_updates["bundle_catalog_version_h3949374808"] = f"{res}/{bver}\0".encode("ascii")
        reg_updates["bundle_version_h2128257140"] = f"{res}/{bver}|{res}/{bver}\0".encode("ascii")
    if sync_gamedata and gver:
        reg_updates["game_data_version_h4282896641"] = f"{gver}\0".encode("ascii")

    reg_file_changed = _patch_playerprefs_reg_file(PRIVATE_PROFILE_REG, reg_updates, check_only=check_only) if reg_updates else False
    live_reg_changed = _patch_live_private_registry(reg_updates, check_only=check_only) if reg_updates else False

    changed = dt_changed or ad_changed or reg_file_changed or live_reg_changed or (not same_stamp and bool(cat_hash))
    if dt_changed or ad_changed or reg_file_changed or live_reg_changed:
        print(
            f"[ClientState] Data/t={dt_cnt}, Addressables={ad_cnt}, "
            f"private.reg={reg_file_changed}, live_HKCU={live_reg_changed}"
        )
    return changed, info


def _check_official_cache_freshness(server_cfg: dict) -> tuple[bool, str]:
    """防止用旧版（如 2.40.16）官服缓存覆盖新版（如 2.41.13）自建服资源导致 UI（如珍藏集）闪退。"""
    off_addr_cat = os.path.join(OFFICIAL_STATE, "com.unity.addressables", "catalog_alpha.json")
    sa_cat = os.path.join(GAME_DIR, "BrownDust II_Data", "StreamingAssets", "aa", "catalog.json")
    if os.path.isfile(off_addr_cat) and os.path.isfile(sa_cat):
        try:
            # StreamingAssets/aa/catalog.json 随本体更新；若官服缓存 catalog_alpha.json 明显更旧且更小，提示先开官服热更
            if os.path.getsize(off_addr_cat) < os.path.getsize(sa_cat) and (
                os.path.getmtime(sa_cat) - os.path.getmtime(off_addr_cat) > 86400
            ):
                return False, (
                    "检测到 client\\state\\official\\com.unity.addressables\\catalog_alpha.json 早于游戏本体 "
                    "StreamingAssets\\aa\\catalog.json；请先以【官服】模式启动一次游戏完成热更下载，再切回自建服，"
                    "避免旧版 UI 预制体（如珍藏集）与新版客户端不匹配导致闪退。\n"
                    "[Cache Outdated] client\\state\\official\\com.unity.addressables\\catalog_alpha.json is older than "
                    "StreamingAssets\\aa\\catalog.json. Switch to Official mode once, launch the game to finish downloading "
                    "the hotfix, then close and switch back to Private."
                )
        except OSError:
            pass
    off_common = os.path.join(OFFICIAL_STATE, "Data", "t", hashlib.sha1(b"common_v1").hexdigest().upper())
    if os.path.isfile(off_common) and os.path.isfile(sa_cat):
        try:
            if str(server_cfg.get("market", {}).get("client_version") or "").startswith("2.41.") and (
                os.path.getmtime(sa_cat) - os.path.getmtime(off_common) > 86400 * 2
            ):
                common_plain = os.path.join(ANALYSIS_DB_DIR, "common.db")
                if os.path.isfile(common_plain):
                    conn = sqlite3.connect(common_plain)
                    try:
                        has_idcard_pb = conn.execute(
                            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='IdCardpictorialBookTable'"
                        ).fetchone()
                    finally:
                        conn.close()
                    if not has_idcard_pb:
                        return False, (
                            "检测到 client\\state\\official\\Data\\t 仍为旧版配置表（缺少 2.41.13 新增表 IdCardpictorialBookTable）；"
                            "请先以【官服】模式启动一次完成热更下载，再切回自建服以免珍藏集 UI 异常退出。\n"
                            "[Cache Outdated] client\\state\\official\\Data\\t is still from an older client version "
                            "(missing IdCardpictorialBookTable). Switch to Official mode once, launch the game to update, "
                            "then close and switch back to Private."
                        )
        except Exception:
            pass
    return True, "OK"


def _restart_server_if_running() -> None:
    if not os.path.isfile(SERVER_CTRL_PS1):
        return
    try:
        with socket.create_connection(("127.0.0.1", 443), timeout=1.0):
            pass
    except OSError:
        print("[Sync] 服务端当前未运行，无需重启")
        return
    ps_exe = shutil.which("pwsh") or shutil.which("powershell") or "powershell"
    try:
        print("[Sync] 检测到自建服务端正在运行，正在重启以加载新配置/数据表...")
        subprocess.run(
            [ps_exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", SERVER_CTRL_PS1, "-Action", "restart"],
            check=True,
            timeout=45,
            encoding="utf-8",
            errors="replace",
        )
    except Exception as e:
        print(f"[Sync] 重启服务端告警: {e}")


def main() -> int:
    ap = argparse.ArgumentParser(description="增量同步官服非 DLL 热更内容到自建服")
    ap.add_argument("--check", action="store_true", help="仅检测是否有可同步更新，不落盘修改")
    ap.add_argument("--force", action="store_true", help="强制全量重新解密与打包")
    ap.add_argument("--sync-cache", action="store_true", help="强制扫描并硬链去重自建服 BundleCache")
    ap.add_argument("--restart-server", action="store_true", help="若有同步变更且 443 正在运行则重启服务端")
    ap.add_argument("--skip-templates", action="store_true", help="跳过从最新 official-* 抓包同步运营模板")
    ap.add_argument("--quiet", action="store_true", help="无变更时不输出冗余信息")
    args = ap.parse_args()

    server_cfg = _read_json(SERVER_JSON, {})
    ok, guard_msg = _check_client_dll_guard(server_cfg)
    if not ok:
        print(f"[Sync] [!] {guard_msg}")
        return EXIT_DLL_MISMATCH

    fresh_ok, fresh_msg = _check_official_cache_freshness(server_cfg)
    if not fresh_ok:
        print(f"[Sync] [!] {fresh_msg}")
        return EXIT_DLL_MISMATCH

    trace_info = _inspect_latest_official_trace()
    cfg_client_ver = str(server_cfg.get("market", {}).get("client_version") or "").strip()
    try:
        mf_obj = _read_json(MANIFEST_JSON, {})
        mf_ver = str(mf_obj.get("client_version") or "").strip()
        if mf_ver:
            def _vt(v: str) -> tuple[int, ...]:
                out = []
                for p in v.split("."):
                    try:
                        out.append(int(p))
                    except ValueError:
                        break
                return tuple(out)
            if not cfg_client_ver or _vt(mf_ver) > _vt(cfg_client_ver):
                cfg_client_ver = mf_ver
    except Exception:
        pass
    if trace_info.get("client_version") and cfg_client_ver and trace_info["client_version"] != cfg_client_ver:
        print(
            f"[Sync] [!] 最近官服抓包显示客户端版本已升至 {trace_info['client_version']}"
            f"（当前自建服适配={cfg_client_ver}），跳过自动热更同步。"
        )
        return EXIT_DLL_MISMATCH

    prev_state = _read_json(SYNC_STATE_PATH, {})
    stage_errors: list[str] = []

    gd_failed = False
    gd_changed, gd_info = (
        False,
        {"hashes": prev_state.get("db_hashes") or {}, "version": str(server_cfg.get("cdn", {}).get("gamedata_version") or "")},
    )
    try:
        gd_changed, gd_info = _sync_gamedata(
            server_cfg, trace_info, prev_state, check_only=args.check, force=args.force
        )
    except Exception as e:
        gd_failed = True
        stage_errors.append(f"GameData: {e}")
        print(f"[GameData] [!] 同步失败（不阻塞后续资源目录同步）: {e}")

    cdn_changed, cdn_info = (
        False,
        {"catalog_hash": prev_state.get("catalog_hash") or "", "version": str(server_cfg.get("cdn", {}).get("version") or "")},
    )
    try:
        cdn_changed, cdn_info = _sync_addressables(
            server_cfg, trace_info, prev_state, check_only=args.check, force=args.force
        )
    except Exception as e:
        stage_errors.append(f"BundleCDN: {e}")
        print(f"[BundleCDN] [!] 同步失败: {e}")

    bc_changed, bc_info = (False, {"catalog_hash": prev_state.get("bundle_cache_catalog_hash") or ""})
    try:
        bc_changed, bc_info = _sync_private_bundle_cache(
            cdn_info,
            prev_state,
            check_only=args.check,
            force=args.force,
            force_cache=args.sync_cache,
        )
    except Exception as e:
        stage_errors.append(f"BundleCache: {e}")
        print(f"[BundleCache] [!] 同步失败: {e}")

    sd_changed, sd_count = (False, int(prev_state.get("sound_synced_files") or 0))
    try:
        sd_changed, sd_count = _sync_sounddata(check_only=args.check, force=args.force)
    except Exception as e:
        stage_errors.append(f"SoundData: {e}")
        print(f"[SoundData] [!] 同步失败: {e}")

    cs_changed, cs_info = (
        False,
        {
            "gd_ver": prev_state.get("client_state_gd_ver") or "",
            "bundle_ver": prev_state.get("client_state_bundle_ver") or "",
            "catalog_hash": prev_state.get("client_state_catalog_hash") or "",
        },
    )
    try:
        cs_changed, cs_info = _sync_private_client_state(
            server_cfg,
            gd_info,
            cdn_info,
            prev_state,
            check_only=args.check,
            force=args.force,
            force_cache=args.sync_cache,
            sync_gamedata=(not gd_failed),
        )
    except Exception as e:
        stage_errors.append(f"ClientState: {e}")
        print(f"[ClientState] [!] 同步失败: {e}")

    tpl_changed = False
    tpl_session = str(prev_state.get("templates_trace_session") or "")
    if not args.skip_templates:
        try:
            from tools import sync_official_templates  # type: ignore
            latest_tpl_dir = sync_official_templates.find_latest_official_trace(TRACE_ROOT)
            if latest_tpl_dir:
                cand_session = os.path.basename(os.path.abspath(latest_tpl_dir))
                if args.force or cand_session != tpl_session:
                    if args.check:
                        print(f"[Templates] 待同步: 发现新官服抓包会话 {cand_session}（上次={tpl_session or '无'}）")
                        tpl_changed = True
                    else:
                        tres = sync_official_templates.sync_from_official_trace(
                            latest_tpl_dir,
                            check_only=False,
                            update_live_ops=True,
                        )
                        if tres.get("ok") and tres.get("updated"):
                            tpl_changed = True
                            tpl_session = cand_session
                            print(
                                f"[Templates] 已从 {cand_session} 同步 {len(tres['updated'])} 个脱敏运营模板"
                                f" (失败={len(tres.get('failed') or [])})"
                            )
        except Exception as e:
            stage_errors.append(f"Templates: {e}")
            print(f"[Templates] [!] 运营模板同步失败（不阻塞资源同步）: {e}")

    any_changed = gd_changed or cdn_changed or sd_changed or bc_changed or cs_changed or tpl_changed
    if not any_changed and not stage_errors:
        if not args.quiet:
            print(
                f"[Sync] 官服热更已是最新，无需同步 "
                f"(client={cfg_client_ver}, bundle={cdn_info['version']}, gamedata={gd_info['version']})"
            )
        return 0

    if args.check:
        if any_changed:
            print("[Sync] --check 模式：发现可用热更（未修改本地文件）")
        return 1 if stage_errors else 0

    if gd_changed or cdn_changed:
        _write_json(SERVER_JSON, server_cfg)

    if any_changed:
        new_state = {
            "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "client_version": cfg_client_ver,
            "gamedata_version": gd_info["version"],
            "bundle_version": cdn_info["version"],
            "catalog_hash": cdn_info["catalog_hash"],
            "bundle_cache_catalog_hash": bc_info["catalog_hash"],
            "client_state_gd_ver": cs_info["gd_ver"],
            "client_state_bundle_ver": cs_info["bundle_ver"],
            "client_state_catalog_hash": cs_info["catalog_hash"],
            "trace_session": trace_info.get("session") or "",
            "templates_trace_session": tpl_session,
            "db_hashes": gd_info["hashes"],
            "sound_synced_files": sd_count,
            "cdn_missing_bundles": int(cdn_info.get("missing") or 0),
            "bundle_cache_missing": int(bc_info.get("missing") or 0),
            "official_cache_entries": int(bc_info.get("official_cache_entries") or cdn_info.get("official_cache_entries") or 0),
        }
        _write_json(SYNC_STATE_PATH, new_state)
        print(
            f"[Sync] 同步完成: gamedata={gd_info['version']}, "
            f"bundle={cdn_info['version']}, sound_files={sd_count}, templates={tpl_session or 'unchanged'}"
        )

    if args.restart_server and (gd_changed or cdn_changed or tpl_changed):
        _restart_server_if_running()
    return 1 if stage_errors else 0


if __name__ == "__main__":
    sys.exit(main())
