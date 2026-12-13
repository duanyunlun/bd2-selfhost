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

HERE = os.path.dirname(os.path.abspath(__file__))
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

    def _serve_static(self, path: str) -> None:
        import time as _t
        _t0 = _t.time()
        def _log(status, extra=""):
            log_dir = config.abs_path("logging.dir")
            _append_rotating_log(
                os.path.join(log_dir, "cdn.log"),
                f"{_t.strftime('%H:%M:%S')} {status} {path} {extra} {(_t.time()-_t0)*1000:.0f}ms\n",
            )
        if path.startswith("/ServerData/"):
            # 客户端 CDN URL = https://dl.bd2.pmang.cloud/ServerData/...
            root = config.abs_path("cdn.root_dir")
            rel = self._map_cdn_rel(path.lstrip("/"))
        elif path.startswith("/cdn/"):
            root = config.abs_path("cdn.root_dir")
            rel = self._map_cdn_rel(path[len("/cdn/"):])
        elif path.startswith("/GameData/"):
            # 客户端 dbdata URL = {GameDataInfo}/{GameDataVersion}/release/common-dbdata.*
            root = config.abs_path("cdn.gamedata_root_dir")
            rel = path[len("/GameData/"):]
        else:
            root = config.abs_path("cdn.gamedata_root_dir")
            rel = path[len("/gamedata/"):]
        rel = rel.replace("/", os.sep)
        root_real = os.path.realpath(root)
        full = os.path.realpath(os.path.join(root_real, rel))
        try:
            in_root = os.path.commonpath([root_real, full]) == root_real
        except ValueError:
            in_root = False
        if not in_root or not os.path.isfile(full):
            print(f"[GET]  {path}  (404)")
            _log(404, full[-80:])
            return self._send(Response(b"not found", {"Content-Type": "text/plain"}, 404))

        with open(full, "rb") as f:
            data = f.read()
        is_json = full.lower().endswith(".json")
        if is_json and len(data) >= 2 and data[:2] == b"\x1f\x8b":
            data = gzip.decompress(data)
        size = len(data)
        _log(200, f"{size}B")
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
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(len(chunk)))
                self.end_headers()
                return self.wfile.write(chunk)
            except Exception:
                pass
        self.send_response(200)
        if is_json:
            self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(size))
        self.end_headers()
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
    _backup_on_boot()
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
