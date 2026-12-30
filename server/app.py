#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""BD2 自建服务器入口。

  python app.py                    # 默认 https://0.0.0.0:8443（需 cert/）
  python app.py --port 8080        # 明文 HTTP，配合改客户端 ServerURLTable 或 hosts
  python app.py --tls --port 443   # HTTPS，配合 hosts: 127.0.0.1 mt.bd2.pmang.cloud

协议要点见 protocol.py / docs/PROGRESS.md。
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import re
import ssl
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse


def _ensure_utf8_stdio() -> None:
    """在非 UTF-8 控制台代码页（如英文 Windows cp1252）下避免中文日志抛出 UnicodeEncodeError。"""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


_ensure_utf8_stdio()

HERE = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import context  # noqa: E402
import dispatch  # noqa: E402
import gamedata  # noqa: E402
import protocol  # noqa: E402
import version  # noqa: E402
from config import config  # noqa: E402
from domain import slots  # noqa: E402
from protocol import build_envelope, now_ms  # noqa: E402
from routes import Request, Response, load_routes  # noqa: E402
from state.player import player  # noqa: E402
from state.store import store  # noqa: E402
from store.repos import account_repo  # noqa: E402
from store.uow import UnitOfWork  # noqa: E402
from templates import templates  # noqa: E402

BATCH_ENDPOINTS = {"Batch", "BatchRequest"}
PUBLIC_SESSIONLESS_ENDPOINTS = {
    "LoginUser", "JoinUser", "LogoutUser",
    "ServerInfo", "ServerNowTime", "MaintenanceInfo", "NoticeInfo", "NoticeDetailInfo",
    "UpdateAgeGate", "StateCheckInfoJson", "BalanceVersionCheck",
}
STATIC_PREFIXES = ("/cdn/", "/gamedata/", "/ServerData/", "/GameData/")
JSON_HDR = {"Content-Type": "application/json; charset=utf-8"}


# ------------------------------------------------------------------ 日志
_LOG_ROTATE_LOCK = threading.Lock()


def _append_rotating_log(path: str, line: str, max_bytes: int = 10 * 1024 * 1024) -> None:
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with _LOG_ROTATE_LOCK:
            if os.path.isfile(path) and os.path.getsize(path) >= max_bytes:
                bak = path + ".1"
                try:
                    os.replace(path, bak)
                except OSError:
                    pass
            with open(path, "a", encoding="utf-8") as f:
                f.write(line)
    except Exception:
        pass


class Recorder:
    def __init__(self, max_bytes: int = 20 * 1024 * 1024):
        d = config.abs_path("logging.dir")
        os.makedirs(d, exist_ok=True)
        self.dir = d
        self.max_bytes = max_bytes
        self.path = os.path.join(d, f"requests-{time.strftime('%Y%m%d-%H%M%S')}.jsonl")
        self._lock = threading.Lock()
        self.fh = open(self.path, "a", encoding="utf-8")

    def write(self, rec: dict) -> None:
        rec["ts"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        line = json.dumps(rec, ensure_ascii=False) + "\n"
        with self._lock:
            if not self.fh.closed:
                if os.path.isfile(self.path) and os.path.getsize(self.path) >= self.max_bytes:
                    self.fh.flush()
                    self.fh.close()
                    try:
                        os.replace(self.path, self.path + ".1")
                    except OSError:
                        pass
                    self.fh = open(self.path, "a", encoding="utf-8")
                self.fh.write(line)
                self.fh.flush()

    def close(self) -> None:
        with self._lock:
            if not self.fh.closed:
                self.fh.flush()
                self.fh.close()


REC: Recorder | None = None


def _cookie_token(headers) -> str | None:
    raw = headers.get("cookie") or headers.get("Cookie") or ""
    for part in raw.split(";"):
        part = part.strip()
        if part.startswith("s="):
            return part[2:].strip()
    return None


_TRANSPARENT_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\nIDATx\x9cc\x00\x01"
    b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "BD2Server2/0.1"

    # ------------------------------------------------------------ 基础
    def log_message(self, fmt, *args):  # 关掉标准库默认日志
        return

    def _read_body(self) -> bytes:
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n > 0 else b""

    def _send(self, resp: Response) -> None:
        body = resp.body or b""
        self.send_response(resp.status)
        for k, v in resp.headers.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    # ------------------------------------------------------------ 路由
    def _endpoint(self, path: str) -> str:
        name = path.rstrip("/").rsplit("/", 1)[-1]
        if name.endswith("Request") and name != "BatchRequest":
            name = name[: -len("Request")]
        return name

    def _handle(self, method: str) -> None:
        body = self._read_body()
        parsed = urlparse(self.path)
        path = parsed.path or "/"

        if path.startswith(STATIC_PREFIXES):
            return self._serve_static(path)

        if path.startswith("/auth/") or path == "/login":
            import admin as _admin_mod
            auth_res = _admin_mod.try_handle_auth(method, self.path, self.headers, body)
            if auth_res is not None:
                st, ct, rbody, hdrs = auth_res
                rh = {"Content-Type": ct}
                for hk, hv in hdrs:
                    rh[hk] = hv
                return self._send(Response(rbody, rh, status=st))

        if method in ("GET", "HEAD") and path.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".gif")):
            return self._send(Response(_TRANSPARENT_PNG if method == "GET" else b"", {"Content-Type": "image/png"}))

        endpoint = self._endpoint(path)
        token = _cookie_token(self.headers)
        if REC is not None:
            rec = {"method": method, "path": path, "endpoint": endpoint,
                   "cookie": bool(token), "body_len": len(body)}
            if config.get("logging.record_bodies", True):
                rec["body_head"] = body[:160].decode("utf-8", "replace")
            REC.write(rec)

        t0 = time.time()
        user = None
        req = Request(method=method, path=path, endpoint=endpoint,
                      headers=dict(self.headers), body=body,
                      session_token=token, user=None, ctx=None)
        try:
            with player.lock:
                user = store.user_by_session(token)
                session_acct = None
                if user is not None:
                    if user.get("AccountId"):
                        session_acct = account_repo.get_account_by_id(int(user["AccountId"]))
                    if session_acct is None and user.get("OwnerIndex"):
                        session_acct = account_repo.get_account(int(user["OwnerIndex"]))
                if token and endpoint not in PUBLIC_SESSIONLESS_ENDPOINTS and (user is None or session_acct is None):
                    if user is not None and session_acct is None:
                        store.revoke_session(token)
                    return self._send(Response(
                        build_envelope(endpoint, obj={}, error_type=2, error_message="session invalid or expired"),
                        dict(JSON_HDR),
                    ))
                acct = session_acct if session_acct is not None else slots.get_active_slot()
                req_key = str((user or {}).get("UserKey") or acct["user_key"])
                req_owner = int((user or {}).get("OwnerIndex") or acct["owner_index"])
                readonly = (endpoint not in BATCH_ENDPOINTS) and dispatch.is_readonly_endpoint(endpoint)
                req_uow = UnitOfWork(int(acct["id"]), readonly=readonly)
                req_ctx = context.RequestContext(
                    account_id=int(acct["id"]),
                    owner_index=req_owner,
                    user_key=req_key,
                    uow=req_uow,
                    now_ms=now_ms(),
                    endpoint=endpoint,
                    is_batch=(endpoint in BATCH_ENDPOINTS),
                )
                req = Request(method=method, path=path, endpoint=endpoint,
                              headers=dict(self.headers), body=body,
                              session_token=token, user=user, ctx=req_ctx)
                with context.use_context(req_ctx):
                    if endpoint in BATCH_ENDPOINTS:
                        from routes.batch import batch_request
                        resp = batch_request(req)
                    else:
                        with req_uow:
                            resp = dispatch.dispatch_raw(endpoint, req)
                            if not readonly:
                                et = dispatch.response_error_type(resp)
                                if et not in (0, None):
                                    req_uow.mark_rollback()
        except Exception as exc:
            resp = dispatch.error_response(endpoint, req, exc)

        ms = (time.time() - t0) * 1000

        # 日志用的 Seq / errorType（失败不影响主流程）
        seq = None
        if endpoint not in BATCH_ENDPOINTS and body:
            try:
                seq = protocol.parse_request(endpoint, body,
                                             (user or {}).get("UserKey")).get("Seq")
            except Exception:
                seq = None
        err = None
        try:
            payload = json.loads(resp.body)
            if isinstance(payload, dict):
                err = payload.get("errorType")
            elif isinstance(payload, list):
                bad = sum(1 for it in payload
                          if (it.get("responseData") or {}).get("errorType") not in (0, None))
                err = f"batch[{len(payload)}items/{bad}err]"
        except Exception:
            pass

        if REC is not None:
            REC.write({"kind": "response", "endpoint": endpoint, "seq": seq,
                       "error_type": err, "ms": round(ms, 1),
                       "bytes": len(resp.body)})
        print(f"[{method}] {endpoint or path:26s} seq={str(seq):>5s} {len(body):6d}B -> "
              f"{len(resp.body):6d}B {ms:6.1f}ms err={err} {'(session)' if token else ''}")
        self._send(resp)

    def do_PUT(self):
        self._handle("PUT")

    def do_POST(self):
        self._handle("POST")

    def do_GET(self):
        self._handle("GET")

    def do_HEAD(self):
        self._handle("HEAD")

    # ------------------------------------------------------------ 静态资源
    _DEFAULT_CATALOG_SOUND_BYTES = (
        b'{\n  "catalogVersion": "20261202123633",\n'
        b'  "buildTarget": "StandaloneWindows64",\n  "entries": {}\n}\n'
    )
    _bundle_cache_lock = threading.Lock()
    _bundle_cache_index_sig: tuple[str, float] | None = None
    _bundle_cache_index_map: dict[str, tuple[str, str]] = {}
    _bundle_cache_prefix_map: dict[str, tuple[str, str, str]] = {}
    _BUNDLE_HASH_SUFFIX_RE = re.compile(r"^(.+)_([0-9a-f]{32})$")
    _sa_catalog_hash_lock = threading.Lock()
    _sa_catalog_hash_sig: tuple[str, float, int] | None = None
    _sa_catalog_hash_bytes: bytes | None = None

    @staticmethod
    def _has_unsafe_rel_parts(rel: str) -> bool:
        if not rel or rel.startswith(("/", "\\")) or "\x00" in rel or ":" in rel:
            return True
        norm = rel.replace("\\", "/")
        return any(part == ".." for part in norm.split("/"))

    @staticmethod
    def _safe_join_under(base_dir: str, rel_os_path: str) -> str | None:
        if not base_dir or not rel_os_path:
            return None
        try:
            base_real = os.path.realpath(base_dir)
            full = os.path.realpath(os.path.join(base_real, rel_os_path))
            if os.path.commonpath([base_real, full]) != base_real:
                return None
        except (ValueError, OSError):
            return None
        return full if os.path.isfile(full) else None

    @staticmethod
    def _client_addressables_dirs() -> list[str]:
        cands = [
            os.path.join(_REPO_ROOT, "client", "state", "private", "com.unity.addressables"),
            os.path.join(_REPO_ROOT, "client", "state", "official", "com.unity.addressables"),
            os.path.join(os.path.expanduser("~"), "AppData", "LocalLow", "Gamfs", "BrownDust II", "com.unity.addressables"),
        ]
        out: list[str] = []
        seen: set[str] = set()
        for p in cands:
            if not os.path.isdir(p):
                continue
            rp = os.path.realpath(p).lower()
            if rp not in seen:
                seen.add(rp)
                out.append(p)
        return out

    @staticmethod
    def _resolve_game_dir_for_fallback() -> str:
        env_dir = (os.environ.get("BD2_GAME_DIR") or "").strip()
        if env_dir and os.path.isdir(env_dir):
            return env_dir
        for rel_cfg, key in (
            (os.path.join(_REPO_ROOT, "launcher", "config.json"), "game_dir"),
            (os.path.join(_REPO_ROOT, "client", "manifest.json"), "game_dir"),
        ):
            if os.path.isfile(rel_cfg):
                try:
                    with open(rel_cfg, encoding="utf-8-sig") as f:
                        gd = str((json.load(f) or {}).get(key) or "").strip()
                    if gd and os.path.isdir(gd):
                        return gd
                except Exception:
                    pass
        return ""

    @classmethod
    def _resolve_bundle_cache_roots(cls) -> list[str]:
        cands: list[str] = [os.path.join(_REPO_ROOT, "client", "state", "private", "BundleCache")]
        env_cache = (os.environ.get("BD2_CACHE_DIR") or "").strip()
        if env_cache:
            cands.append(env_cache)
        cfg_path = os.path.join(_REPO_ROOT, "launcher", "config.json")
        if os.path.isfile(cfg_path):
            try:
                with open(cfg_path, encoding="utf-8-sig") as f:
                    cd = str((json.load(f) or {}).get("cache_dir") or "").strip()
                if cd:
                    cands.append(cd)
            except Exception:
                pass
        gd = cls._resolve_game_dir_for_fallback()
        if gd:
            drv = os.path.splitdrive(gd)[0]
            if drv:
                cands.append(os.path.join(drv + os.sep, "Gamfs_BrownDust II"))
        cands.append(os.path.join(os.path.expanduser("~"), "AppData", "LocalLow", "Unity", "Gamfs_BrownDust II"))
        if os.name == "nt":
            try:
                import ctypes
                get_drive_type = ctypes.windll.kernel32.GetDriveTypeW
                for code in range(ord("C"), ord("Z") + 1):
                    root = f"{chr(code)}:\\"
                    if get_drive_type(root) == 3:
                        cands.append(os.path.join(root, "Gamfs_BrownDust II"))
            except Exception:
                pass
        out: list[str] = []
        seen: set[str] = set()
        for p in cands:
            if not p or not os.path.isdir(p):
                continue
            rp = os.path.realpath(p).lower()
            if rp not in seen:
                seen.add(rp)
                out.append(p)
        return out

    @classmethod
    def _lookup_bundle_in_cache_with_tag(cls, readable_name: str) -> tuple[str | None, str]:
        if not readable_name:
            return None, ""
        idx_candidates: list[str] = []
        for ad in cls._client_addressables_dirs():
            fp = os.path.join(ad, "file.json")
            if os.path.isfile(fp):
                idx_candidates.append(fp)
        cdn_root = config.abs_path("cdn.root_dir")
        for res_name in ("HD", "SD"):
            plat_res = os.path.join(cdn_root, "StandaloneWindows64", res_name)
            if os.path.isdir(plat_res):
                for ver_name in sorted(os.listdir(plat_res), reverse=True):
                    cand = os.path.join(plat_res, ver_name, "catalog_alpha_file_hash.json")
                    if os.path.isfile(cand):
                        idx_candidates.append(cand)
                        break

        src_file = None
        best_mtime = -1.0
        for p in idx_candidates:
            try:
                sz = os.path.getsize(p)
                mt = os.path.getmtime(p)
            except OSError:
                continue
            if sz <= 0:
                continue
            if mt > best_mtime:
                best_mtime = mt
                src_file = p
        if not src_file:
            return None, ""
        mtime = best_mtime

        with cls._bundle_cache_lock:
            sig = (os.path.realpath(src_file), mtime)
            if cls._bundle_cache_index_sig != sig:
                try:
                    with open(src_file, "rb") as f:
                        raw = f.read()
                    if len(raw) >= 2 and raw[:2] == b"\x1f\x8b":
                        raw = gzip.decompress(raw)
                    doc = json.loads(raw.decode("utf-8"))
                    new_map: dict[str, tuple[str, str]] = {}
                    prefix_candidates: dict[str, tuple[str, str, str] | None] = {}
                    for b in (doc.get("bundles") or []):
                        rn = str(b.get("readableName") or "")
                        bn = str(b.get("bundleName") or "")
                        bh = str(b.get("hash") or "")
                        if rn and bn and bh:
                            new_map[rn] = (bn, bh)
                            mp = cls._BUNDLE_HASH_SUFFIX_RE.match(rn)
                            if mp:
                                pfx = mp.group(1)
                                existing = prefix_candidates.get(pfx)
                                if pfx not in prefix_candidates:
                                    prefix_candidates[pfx] = (bn, bh, rn)
                                elif existing is not None and existing[:2] != (bn, bh):
                                    prefix_candidates[pfx] = None
                    cls._bundle_cache_index_map = new_map
                    cls._bundle_cache_prefix_map = {
                        k: v for k, v in prefix_candidates.items() if v is not None
                    }
                    cls._bundle_cache_index_sig = sig
                except Exception:
                    return None, ""
            entry = cls._bundle_cache_index_map.get(readable_name)
            matched_tag = "fallback=cache"
            matched_rn = readable_name
            if not entry:
                mp = cls._BUNDLE_HASH_SUFFIX_RE.match(readable_name)
                if mp:
                    pent = cls._bundle_cache_prefix_map.get(mp.group(1))
                    if pent is not None:
                        entry = (pent[0], pent[1])
                        matched_rn = pent[2]
                        matched_tag = "fallback=cache_prefix"

        if not entry:
            return None, ""
        bname, bhash = entry
        if cls._has_unsafe_rel_parts(bname) or cls._has_unsafe_rel_parts(bhash):
            return None, ""
        rel_data = os.path.join(bname, bhash, "__data")
        for cache_root in cls._resolve_bundle_cache_roots():
            hit = cls._safe_join_under(cache_root, rel_data)
            if hit:
                return hit, matched_tag
        if matched_tag == "fallback=cache_prefix" and matched_rn and not cls._has_unsafe_rel_parts(matched_rn):
            rel_bundle = matched_rn.replace("/", os.sep) + ".bundle"
            for res_name in ("HD", "SD"):
                plat_res = os.path.join(cdn_root, "StandaloneWindows64", res_name)
                if os.path.isdir(plat_res):
                    for ver_name in sorted(os.listdir(plat_res), reverse=True):
                        hit = cls._safe_join_under(plat_res, os.path.join(ver_name, rel_bundle))
                        if hit:
                            return hit, matched_tag
        return None, ""

    @classmethod
    def _lookup_bundle_in_cache(cls, readable_name: str) -> str | None:
        hit, _ = cls._lookup_bundle_in_cache_with_tag(readable_name)
        return hit

    def _map_cdn_rel(self, rel: str) -> str:
        """把客户端请求的 CDN 相对路径映射到本地镜像。

        客户端 URL 形如 `StandaloneWindows64/HD/<BundleVersion>/<name>.bundle`，
        而本地镜像是固定版本目录（catalog 的 20261202213558）。版本段做**无关映射**，
        否则版本号一变就要重下 16GB。
        """
        # 兼容两种写法：带 ServerData/ 前缀（客户端 URL）和不带（内部调用）
        m = re.match(r"(?:ServerData/)?(StandaloneWindows64)/(HD|SD)/([^/]+)/(.+)$", rel)
        if not m:
            return rel
        plat, res, ver, rest = m.groups()
        root = config.abs_path("cdn.root_dir")
        # 优先用客户端请求的版本目录；不存在则回退到 mirror_version
        if os.path.isdir(os.path.join(root, plat, res, ver)):
            use = ver
        else:
            use = config.get("cdn.mirror_version") or ver
        return f"{plat}/{res}/{use}/{rest}"

    @classmethod
    def _streaming_catalog_path(cls) -> str | None:
        gd = cls._resolve_game_dir_for_fallback()
        if not gd:
            return None
        return cls._safe_join_under(gd, os.path.join("BrownDust II_Data", "StreamingAssets", "aa", "catalog.json"))

    @classmethod
    def _streaming_catalog_hash_bytes(cls, sa_cat_path: str) -> bytes | None:
        try:
            st = os.stat(sa_cat_path)
            sig = (os.path.realpath(sa_cat_path), st.st_mtime, st.st_size)
        except OSError:
            return None
        with cls._sa_catalog_hash_lock:
            if cls._sa_catalog_hash_sig == sig and cls._sa_catalog_hash_bytes:
                return cls._sa_catalog_hash_bytes
            result: bytes | None = None
            try:
                with open(sa_cat_path, "rb") as f:
                    head = f.read(4096)
                m = re.search(rb'"m_BuildResultHash"\s*:\s*"([0-9a-fA-F]{16,64})"', head)
                if m:
                    result = m.group(1)
                else:
                    h = hashlib.md5()
                    with open(sa_cat_path, "rb") as f:
                        for chunk in iter(lambda: f.read(1024 * 1024), b""):
                            h.update(chunk)
                    result = h.hexdigest().encode("ascii")
            except OSError:
                return None
            cls._sa_catalog_hash_sig = sig
            cls._sa_catalog_hash_bytes = result
            return result

    @classmethod
    def _is_catalog_file_stale_vs_streaming(cls, cat_path: str | None, sa_cat_path: str | None) -> bool:
        if not cat_path or not sa_cat_path or not os.path.isfile(cat_path):
            return False
        try:
            return (
                os.path.getsize(cat_path) < os.path.getsize(sa_cat_path)
                and (os.path.getmtime(sa_cat_path) - os.path.getmtime(cat_path) > 86400)
            )
        except OSError:
            return False

    @classmethod
    def _is_addr_dir_stale_vs_streaming(cls, addr_dir: str, sa_cat_path: str | None) -> bool:
        if not sa_cat_path:
            return False
        addr_cat = cls._safe_join_under(addr_dir, "catalog_alpha.json")
        if not addr_cat:
            return bool(cls._safe_join_under(addr_dir, "catalog_alpha.hash"))
        return cls._is_catalog_file_stale_vs_streaming(addr_cat, sa_cat_path)

    @classmethod
    def _best_fresh_addr_catalog(cls, sa_cat: str | None) -> tuple[str | None, str | None, bool]:
        addr_dirs = cls._client_addressables_dirs()
        fresh_addr_dirs = [ad for ad in addr_dirs if not cls._is_addr_dir_stale_vs_streaming(ad, sa_cat)]
        sa_hash = cls._streaming_catalog_hash_bytes(sa_cat) if sa_cat else None
        first_pair: tuple[str, str] | None = None
        for ad in fresh_addr_dirs:
            hp = cls._safe_join_under(ad, "catalog_alpha.hash")
            cp = cls._safe_join_under(ad, "catalog_alpha.json")
            if not (hp and cp):
                continue
            if first_pair is None:
                first_pair = (hp, cp)
            if sa_hash:
                try:
                    with open(hp, "rb") as f:
                        hval = f.read().strip()
                    if hval and hval != sa_hash:
                        return hp, cp, True
                except OSError:
                    continue
        if first_pair is not None:
            return first_pair[0], first_pair[1], False
        return None, None, False

    @classmethod
    def _resolve_cdn_static(cls, raw_rel: str) -> tuple[str | None, bytes | None, str]:
        if cls._has_unsafe_rel_parts(raw_rel):
            return None, None, "unsafe"
        raw_rel = re.sub(r"/+", "/", raw_rel).lstrip("/")
        cdn_root = config.abs_path("cdn.root_dir")
        direct = cls._safe_join_under(cdn_root, raw_rel.replace("/", os.sep))
        if direct:
            return direct, None, "direct"

        m = re.match(r"^(?:ServerData/)?(StandaloneWindows64)/(HD|SD)/([^/]+)/(.+)$", raw_rel)
        if not m:
            return None, None, "miss"
        plat, res, ver, rest = m.groups()
        if cls._has_unsafe_rel_parts(rest):
            return None, None, "unsafe"
        rest_os = rest.replace("/", os.sep)
        mirror_ver = str(config.get("cdn.mirror_version") or config.get("cdn.version") or "")
        other_res = "SD" if res == "HD" else "HD"

        # 1) 在 CDN_ROOT 中优先匹配精确版本 ver（同清晰度 -> 跨清晰度），再匹配 mirror_version 及其他历史版本目录
        search_pairs: list[tuple[str, str]] = []
        seen_pairs: set[tuple[str, str]] = set()

        def _push_pair(r_c: str, v_c: str) -> None:
            if not v_c or cls._has_unsafe_rel_parts(v_c):
                return
            pair = (r_c, v_c)
            if pair not in seen_pairs:
                seen_pairs.add(pair)
                search_pairs.append(pair)

        for v in (ver, mirror_ver):
            for r_try in (res, other_res):
                _push_pair(r_try, v)
        for r_try in (res, other_res):
            plat_res_dir = os.path.join(cdn_root, plat, r_try)
            if os.path.isdir(plat_res_dir):
                for vdir in sorted(os.listdir(plat_res_dir), reverse=True):
                    if os.path.isdir(os.path.join(plat_res_dir, vdir)):
                        _push_pair(r_try, vdir)
        sa_cat = cls._streaming_catalog_path() if "/" not in rest and rest in ("catalog_alpha.hash", "catalog_alpha.json", "catalog_alpha_file_hash.json") else None
        is_catalog_meta = rest in ("catalog_alpha.hash", "catalog_alpha.json") and "/" not in rest
        sa_hash_bytes = cls._streaming_catalog_hash_bytes(sa_cat) if (is_catalog_meta and sa_cat) else None
        best_addr_hash, best_addr_cat, has_real_hotfix = cls._best_fresh_addr_catalog(sa_cat) if is_catalog_meta else (None, None, False)
        for r_try, v in search_pairs:
            hit = cls._safe_join_under(cdn_root, os.path.join(plat, r_try, v, rest_os))
            if hit:
                if is_catalog_meta:
                    if v != ver and sa_cat:
                        cand_cat = cls._safe_join_under(cdn_root, os.path.join(plat, r_try, v, "catalog_alpha.json"))
                        if cls._is_catalog_file_stale_vs_streaming(cand_cat, sa_cat):
                            continue
                    if has_real_hotfix and sa_hash_bytes:
                        cand_hash = cls._safe_join_under(cdn_root, os.path.join(plat, r_try, v, "catalog_alpha.hash"))
                        if cand_hash:
                            try:
                                with open(cand_hash, "rb") as f:
                                    if f.read().strip() == sa_hash_bytes:
                                        continue
                            except OSError:
                                pass
                tag = f"cdn:{r_try}/{v}" if (r_try != res or v != ver) else ""
                return hit, None, tag

        # 2) 当 CDN_ROOT 尚未填充时（例如全新绿色版或纯英文系统首启），回退到本地 Addressables / StreamingAssets
        if "/" not in rest:
            addr_dirs = cls._client_addressables_dirs()
            if sa_cat is None:
                sa_cat = cls._streaming_catalog_path()
            fresh_addr_dirs = [ad for ad in addr_dirs if not cls._is_addr_dir_stale_vs_streaming(ad, sa_cat)]
            if rest == "catalog_alpha.hash":
                if best_addr_hash:
                    return best_addr_hash, None, "fallback=addr"
                for ad in fresh_addr_dirs:
                    hit = cls._safe_join_under(ad, "catalog_alpha.hash")
                    if hit and (not sa_cat or cls._safe_join_under(ad, "catalog_alpha.json")):
                        return hit, None, "fallback=addr"
                if sa_cat:
                    hbytes = cls._streaming_catalog_hash_bytes(sa_cat)
                    if hbytes:
                        return None, hbytes, "fallback=streamingassets"
            elif rest == "catalog_alpha.json":
                if best_addr_cat:
                    return best_addr_cat, None, "fallback=addr"
                for ad in fresh_addr_dirs:
                    hit = cls._safe_join_under(ad, "catalog_alpha.json")
                    if hit:
                        return hit, None, "fallback=addr"
                if sa_cat:
                    return sa_cat, None, "fallback=streamingassets"
            elif rest == "catalog_alpha_file_hash.json":
                best_fj = None
                best_fj_mt = -1.0
                for ad in (fresh_addr_dirs or addr_dirs):
                    hit = cls._safe_join_under(ad, "file.json")
                    if not hit:
                        continue
                    try:
                        mt = os.path.getmtime(hit)
                    except OSError:
                        mt = 0.0
                    if mt > best_fj_mt:
                        best_fj_mt = mt
                        best_fj = hit
                if best_fj:
                    return best_fj, None, "fallback=addr"
            elif rest == "catalog_sound.json":
                for mode in ("private", "official"):
                    sd_dir = os.path.join(_REPO_ROOT, "client", "state", mode, "SoundData")
                    if os.path.isdir(sd_dir):
                        for fn in ("catalog_sound.json", "catalog_sound_hd.json", "catalog_sound_sd.json"):
                            hit = cls._safe_join_under(sd_dir, fn)
                            if hit:
                                return hit, None, "fallback=sounddata"
                return None, cls._DEFAULT_CATALOG_SOUND_BYTES, "fallback=default_sound"

        # 3) Bundle 请求按 file.json 映射回退到本地 BundleCache __data（支持唯一前缀哈希漂移兜底）
        if rest.endswith(".bundle"):
            hit, hit_tag = cls._lookup_bundle_in_cache_with_tag(rest[: -len(".bundle")])
            if hit:
                return hit, None, hit_tag

        return None, None, "miss"

    @classmethod
    def _resolve_gamedata_static(cls, raw_rel: str) -> tuple[str | None, str]:
        if cls._has_unsafe_rel_parts(raw_rel):
            return None, "unsafe"
        raw_rel = re.sub(r"/+", "/", raw_rel).lstrip("/")
        gd_root = config.abs_path("cdn.gamedata_root_dir")
        direct = cls._safe_join_under(gd_root, raw_rel.replace("/", os.sep))
        if direct:
            return direct, ""
        m = re.match(r"^([^/]+)/release/(common-dbdata\.(?:bin|info))$", raw_rel)
        if m and os.path.isdir(gd_root):
            _, fname = m.groups()
            for vdir in sorted(os.listdir(gd_root), reverse=True):
                hit = cls._safe_join_under(gd_root, os.path.join(vdir, "release", fname))
                if hit:
                    return hit, f"fallback=gd/{vdir}"
        return None, "miss"

    def _serve_static(self, path: str) -> None:
        import time as _t
        _t0 = _t.time()

        def _log(status, extra=""):
            log_dir = config.abs_path("logging.dir")
            _append_rotating_log(
                os.path.join(log_dir, "cdn.log"),
                f"{_t.strftime('%H:%M:%S')} {status} {path} {extra} {(_t.time()-_t0)*1000:.0f}ms\n",
            )

        inline_bytes: bytes | None = None
        full: str | None = None
        tag = ""
        is_json = False
        is_hash = path.lower().endswith(".hash")

        if path.startswith("/ServerData/"):
            raw_rel = path.lstrip("/")
            full, inline_bytes, tag = self._resolve_cdn_static(raw_rel)
            is_json = raw_rel.lower().endswith(".json")
        elif path.startswith("/cdn/"):
            raw_rel = path[len("/cdn/"):]
            full, inline_bytes, tag = self._resolve_cdn_static(raw_rel)
            is_json = raw_rel.lower().endswith(".json")
        elif path.startswith("/GameData/"):
            raw_rel = path[len("/GameData/"):]
            full, tag = self._resolve_gamedata_static(raw_rel)
            is_json = raw_rel.lower().endswith(".json")
        else:
            raw_rel = path[len("/gamedata/"):]
            full, tag = self._resolve_gamedata_static(raw_rel)
            is_json = raw_rel.lower().endswith(".json")

        if full is None and inline_bytes is None:
            print(f"[GET]  {path}  (404)")
            _log(404, tag)
            return self._send(Response(b"not found", {"Content-Type": "text/plain"}, 404))

        if inline_bytes is not None:
            data = inline_bytes
        else:
            with open(full, "rb") as f:
                data = f.read()
            if full.lower().endswith(".json"):
                is_json = True
        if is_json and len(data) >= 2 and data[:2] == b"\x1f\x8b":
            data = gzip.decompress(data)
        size = len(data)
        _log(200, f"{size}B" + (f" {tag}" if tag else ""))
        head_only = (self.command == "HEAD")
        rng = self.headers.get("Range")
        if rng:
            try:
                spec = rng.split("=", 1)[1]
                a, _, b = spec.partition("-")
                start = int(a) if a else 0
                end = int(b) if b else size - 1
                end = min(end, size - 1)
                chunk = data[start:end + 1]
                self.send_response(206)
                if is_json:
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                elif is_hash:
                    self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(len(chunk)))
                self.end_headers()
                if not head_only:
                    self.wfile.write(chunk)
                return
            except Exception:
                pass
        self.send_response(200)
        if is_json:
            self.send_header("Content-Type", "application/json; charset=utf-8")
        elif is_hash:
            self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(size))
        self.end_headers()
        if not head_only:
            self.wfile.write(data)


def _log_save_slots() -> None:
    """启动时展示多存档槽位概览与当前激活存档。"""
    try:
        items = slots.list_slots()
        print(f"  存档槽位总数: {len(items)}")
        for s in items:
            mark = "*" if s["is_active"] else " "
            lock = "[受保护]" if s["is_protected"] else "       "
            c = s["counts"]
            print(
                f"    {mark} slot#{s['id']} {lock} {s['slot_name']} ({s['slot_tag']}) | "
                f"owner={s['owner_index']} pack={s['last_play_pack']} | "
                f"角色={c['characters']} 服装={c['costumes']} 道具={c['items']}"
            )
    except Exception as e:
        print(f"  [!] 存档槽位检查失败: {type(e).__name__}: {e}")


def _backup_on_boot() -> None:
    """启动时先落一份存档备份：之后无论怎么折腾，都能回到"这次启动前"的状态。

    放在 serve_forever 之前、账号播种之后；失败只告警，不阻塞启动。
    """
    try:
        import importlib.util
        path = os.path.join(HERE, "tools", "state_backup.py")
        if not os.path.exists(path):
            return
        spec = importlib.util.spec_from_file_location("state_backup", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        out = mod.do_backup("boot")
        info = mod.summarize(os.path.join(out, "bd2.sqlite3"))
        print(f"  存档已备份: {out}")
        print(f"         账号={info['account'] and info['account'].get('owner_index')} "
              f"pack={info['pack']} 角色={info['characters']} "
              f"道具={info['items']} 服装={info['costumes']}")
        removed = mod.rotate()
        if removed:
            print(f"         已清理旧备份 {len(removed)} 份")
    except Exception as e:
        print(f"  [!] 启动备份失败（不影响运行）: {type(e).__name__}: {e}")


def _checkpoint_on_exit() -> None:
    """退出时把 WAL 合并进主库，保证 bd2.sqlite3 自身就是完整快照。"""
    try:
        import importlib.util
        path = os.path.join(HERE, "tools", "state_backup.py")
        spec = importlib.util.spec_from_file_location("state_backup", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.checkpoint()
        print("  存档已 checkpoint（WAL 已合并）")
    except Exception as e:
        print(f"  [!] 退出 checkpoint 失败: {type(e).__name__}: {e}")


def main() -> None:
    global REC
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=None)
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--tls", action="store_true", help="启用 HTTPS")
    ap.add_argument("--cert", default=None)
    ap.add_argument("--key", default=None)
    ap.add_argument("--config", default=None, help="配置文件路径（默认 config/server.json）")
    args = ap.parse_args()

    if args.config:
        config.path = args.config
        config.reload()

    host = args.host or str(config.get("server.host", "0.0.0.0"))
    port = args.port or int(config.get("server.port", 8443))
    use_tls = bool(args.tls or config.get("server.tls", False))

    load_routes()
    gd_stats = gamedata.validate_startup()
    REC = Recorder()
    active = slots.get_active_slot()
    user = store.user_for_account(active)
    player.seed(templates.obj("LoginUser"))

    print("=" * 74)
    print(f"BD2 自建服务器 v{version.APP_VERSION}  {'https' if use_tls else 'http'}://{host}:{port}/")
    print(f"  游戏服地址(ServerInfo): {config.get('public.base_url')}")
    print(f"  当前存档槽位: #{active['id']} 「{active.get('slot_name')}」 "
          f"OwnerIndex={user['OwnerIndex']} UserId={user['UserId']}")
    print(f"  GameData: {gd_stats} | 模板={len(templates.objects)}  已注册路由={len(load_routes())}")
    print(f"  日志: {REC.path}")
    _log_save_slots()
    print("=" * 74)

    srv = ThreadingHTTPServer((host, port), Handler)
    srv.daemon_threads = True
    if use_tls:
        cert = args.cert or config.abs_path("server.cert")
        key = args.key or config.abs_path("server.key")
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert, key)
        srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    try:
        from admin import start_admin
        start_admin()
    except Exception as e:
        print(f"  Debug 控制台启动失败: {e}")
    threading.Thread(target=_backup_on_boot, name="boot-backup", daemon=True).start()
    try:
        from domain import update_check
        update_check.warm_async()
    except Exception:
        pass
    if bool(config.get("tcp_gateway.enabled", True)):
        try:
            import tcp_gateway
            tcp_gateway.start_in_background()
        except Exception as e:
            print(f"  TCP/UDP 联机网关启动失败: {e}")

    # 任何退出路径都通过优雅停机 -> stop tcp_gateway -> checkpoint -> 关日志
    import atexit
    import signal
    stop_started = threading.Event()
    atexit.register(_checkpoint_on_exit)

    def _on_term(signum, frame):
        if stop_started.is_set():
            return
        stop_started.set()
        print(f"\n收到信号 {signum}，正在优雅停机…")
        threading.Thread(target=srv.shutdown, daemon=True).start()

    for sig in (signal.SIGTERM, getattr(signal, "SIGBREAK", None), getattr(signal, "SIGHUP", None)):
        if sig is not None:
            try:
                signal.signal(sig, _on_term)
            except Exception:
                pass

    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
    finally:
        try:
            import tcp_gateway as _tg
            _tg.stop()
        except Exception:
            pass
        _checkpoint_on_exit()
        if REC is not None:
            REC.close()


if __name__ == "__main__":
    main()
