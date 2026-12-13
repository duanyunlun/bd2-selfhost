# -*- coding: utf-8 -*-
"""全隔离服务端测试沙箱：保证绝不读写真实 bd2.sqlite3 / users.json / coverage.json / server.json / live_ops.json。"""
from __future__ import annotations

import base64
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = SERVER_DIR.parent

if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))


def snapshot_live_db_readonly(dst_db_path: str | Path, live_db_path: str | Path | None = None) -> Path:
    """使用 SQLite 只读 URI + Online Backup API 导出一致性快照，绝不写入原目录、绝不裸拷 WAL。"""
    src_path = Path(live_db_path or (SERVER_DIR / "state" / "bd2.sqlite3")).resolve()
    dst_path = Path(dst_db_path).resolve()
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    uri = f"file:{src_path.as_posix()}?mode=ro"
    src = sqlite3.connect(uri, uri=True, timeout=10)
    dst = sqlite3.connect(str(dst_path), timeout=10)
    try:
        src.backup(dst)
        dst.execute("PRAGMA journal_mode=DELETE")
        dst.commit()
    finally:
        dst.close()
        src.close()
    return dst_path


class IsolatedServerEnv:
    """在独立临时目录中初始化隔离的服务端状态，退出时恢复环境并清理临时文件。"""

    def __init__(self, prefix: str = "bd2-test-", *, unicode_space_dir: bool = False):
        self.prefix = prefix
        self.unicode_space_dir = unicode_space_dir
        self.tmpdir: str = ""
        self.root: Path | None = None
        self.db_path: Path | None = None
        self.users_path: Path | None = None
        self.coverage_path: Path | None = None
        self.live_ops_path: Path | None = None
        self.server_cfg_path: Path | None = None
        self.backups_dir: Path | None = None
        self.logs_dir: Path | None = None
        self._old_env: dict[str, str | None] = {}

    def __enter__(self) -> "IsolatedServerEnv":
        self.tmpdir = tempfile.mkdtemp(prefix=self.prefix)
        base = Path(self.tmpdir)
        if self.unicode_space_dir:
            base = base / "测试 沙箱 目录"
            base.mkdir(parents=True, exist_ok=True)
        self.root = base
        self.db_path = base / "state" / "bd2.sqlite3"
        self.users_path = base / "state" / "users.json"
        self.coverage_path = base / "state" / "coverage.json"
        self.live_ops_path = base / "config" / "live_ops.json"
        self.server_cfg_path = base / "config" / "server.json"
        self.backups_dir = base / "backups"
        self.logs_dir = base / "logs"

        for d in (self.db_path.parent, self.live_ops_path.parent, self.backups_dir, self.logs_dir):
            d.mkdir(parents=True, exist_ok=True)

        # 复制初始 server.json 模板到隔离目录（防止 baseline restore 写回真实配置）
        real_srv_cfg = SERVER_DIR / "config" / "server.json"
        if real_srv_cfg.is_file():
            shutil.copy2(real_srv_cfg, self.server_cfg_path)
        else:
            self.server_cfg_path.write_text("{}", encoding="utf-8")

        env_updates = {
            "BD2_STATE_DB": str(self.db_path),
            "BD2_USERS_JSON": str(self.users_path),
            "BD2_COVERAGE_PATH": str(self.coverage_path),
            "BD2_LIVE_OPS_PATH": str(self.live_ops_path),
            "BD2_SERVER_CONFIG": str(self.server_cfg_path),
            "BD2_BACKUPS_DIR": str(self.backups_dir),
            "BD2_LOGS_DIR": str(self.logs_dir),
        }
        for k, v in env_updates.items():
            self._old_env[k] = os.environ.get(k)
            os.environ[k] = v

        import config as cfg_mod
        import coverage as cov_mod
        import live_ops as lo_mod
        import store
        from state.player import player
        from state.store import store as user_store

        store.invalidate_db_init(str(self.db_path))
        store.DB_PATH = str(self.db_path)

        cfg_mod.config.reload(str(self.server_cfg_path))
        lo_mod.reload()
        cov_mod.coverage.reset(str(self.coverage_path))
        user_store.reload(str(self.users_path))

        player._account_cache = {}
        player._loaded = False
        player.path = ""

        store.init_db(str(self.db_path))
        from routes import load_routes
        load_routes()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        try:
            import store
            store.reset_thread_conn()
        except Exception:
            pass
        for k, old in self._old_env.items():
            if old is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = old
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def seed_fresh_account(self, slot_name: str = "测试主档", *, activate: bool = True) -> dict:
        from domain import slots
        from store.repos import account_repo
        res = slots.create_fresh_slot(slot_name, activate=activate)
        acct = account_repo.get_account_by_id(int(res["id"])) or {}
        res["user_key"] = str(acct.get("user_key") or "")
        return res

    def make_request(self, endpoint: str, key: str, payload: dict | None = None,
                     *, account_id: int = 0, owner_index: int = 0, session_token: str | None = None):
        import context
        import protocol
        from routes import Request
        from store.uow import UnitOfWork

        body = b""
        if payload is not None:
            raw = protocol.encode(endpoint + "Request", payload)
            inner = base64.b64encode(raw).decode("ascii")
            body = protocol.aes.encrypt(inner, key).encode("ascii")
        ctx = None
        if account_id:
            ctx = context.RequestContext(
                account_id=int(account_id),
                owner_index=int(owner_index),
                user_key=key,
                uow=UnitOfWork(int(account_id)),
                endpoint=endpoint,
            )
        return Request(
            method="PUT",
            path="/" + endpoint,
            endpoint=endpoint,
            headers={},
            body=body,
            session_token=session_token,
            user={"AccountId": account_id, "OwnerIndex": owner_index, "UserKey": key},
            ctx=ctx,
        )

    def decode_response(self, endpoint: str, key: str, resp) -> tuple[dict, dict]:
        import protocol
        env = json.loads(resp.body.decode("utf-8"))
        data = env.get("data") or ""
        if not data:
            return env, {}
        raw = base64.b64decode(protocol.aes.decrypt(data, key).strip())
        return env, protocol.decode(endpoint + "Response", raw)


class IsolatedTestCase(unittest.TestCase):
    """带全隔离临时沙箱的 unittest 基类。"""

    unicode_space_dir = False

    def setUp(self) -> None:
        self.env = IsolatedServerEnv(
            prefix=f"bd2-{self.__class__.__name__}-",
            unicode_space_dir=self.unicode_space_dir,
        )
        self.env.__enter__()

    def tearDown(self) -> None:
        self.env.__exit__(None, None, None)
