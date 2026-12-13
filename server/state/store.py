# -*- coding: utf-8 -*-
"""持久化：账号 / 会话 / 玩家数值（JSON 文件）。

单机私服只需要一个本地账号，但结构上仍按 owner_index 支持多账号，
后续 S3 的背包 / 抽卡状态也挂在这里。
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE_DIR = os.path.join(HERE, "state")


def _now_ms() -> int:
    return int(time.time() * 1000)


class UserStore:
    DEFAULT_SESSION_TTL_MS = 30 * 24 * 3600 * 1000

    def __init__(self, path: str | None = None):
        self._explicit_path = path is not None
        self.path = path or os.environ.get("BD2_USERS_JSON") or os.path.join(STATE_DIR, "users.json")
        self.lock = threading.RLock()
        self.data = {"meta": {"version": 1}, "users": {}, "sessions": {}}
        self._loaded = False
        if self._explicit_path or os.path.isfile(self.path):
            self.load()

    def _resolve_default_path(self) -> str:
        return os.environ.get("BD2_USERS_JSON") or os.path.join(STATE_DIR, "users.json")

    def reload(self, path: str | None = None) -> None:
        with self.lock:
            if path is not None:
                self._explicit_path = True
                self.path = path
            elif not self._explicit_path:
                self.path = self._resolve_default_path()
            self.data = {"meta": {"version": 1}, "users": {}, "sessions": {}}
            self._loaded = False
            if os.path.isfile(self.path):
                self.load()

    # ---------------------------------------------------------------- io
    def load(self) -> None:
        with self.lock:
            try:
                with open(self.path, encoding="utf-8") as f:
                    doc = json.load(f)
                if isinstance(doc, dict):
                    self.data["users"] = doc.get("users", {})
                    self.data["sessions"] = doc.get("sessions", {})
                    self.data["meta"] = doc.get("meta", self.data["meta"])
            except FileNotFoundError:
                pass
            except Exception as e:
                print(f"[state] users.json 读取失败: {e}")
            self._loaded = True

    def save(self) -> None:
        with self.lock:
            os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
            tmp = f"{self.path}.tmp.{os.getpid()}.{threading.get_ident()}"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.path)

    # ---------------------------------------------------------------- users
    def _derive_key(self, owner_index: int) -> str:
        return hashlib.sha256(f"bd2-local:{owner_index}".encode()).hexdigest()[:32]

    def default_user(self, cfg) -> dict:
        owner = int(cfg.get("auth.owner_index", 32000001))
        uid = str(cfg.get("auth.user_id") or f"Guest_{owner}")
        user = {
            "OwnerIndex": owner,
            "UserId": uid,
            "Nickname": cfg.get("auth.nickname") or uid,
            "UserKey": cfg.get("auth.user_key") or self._derive_key(owner),
            "Created": _now_ms(),
            "LastLogin": 0,
        }
        return user

    def ensure_user(self, cfg) -> dict:
        with self.lock:
            owner = str(int(cfg.get("auth.owner_index", 32000001)))
            user = self.data["users"].get(owner)
            if user is None:
                user = self.default_user(cfg)
                self.data["users"][owner] = user
                self.save()
            # 配置里显式写了 UserKey 时以配置为准
            want_key = cfg.get("auth.user_key") or ""
            if want_key and user.get("UserKey") != want_key:
                user["UserKey"] = want_key
                self.save()
            return user

    def create_user(self, cfg) -> dict:
        """单机模式禁用：只允许一个存档，永远走 ensure_user()。

        保留这个方法名是为了让旧的调用点报出明确错误，而不是悄悄孵出第二个号。
        """
        raise RuntimeError(
            "单机模式只允许一个存档，禁止 create_user()；请用 ensure_user(cfg) 取固定账号")

    def user_for_account(self, acct: dict) -> dict:
        """按 SQLite 存档槽位记录同步并获取会话用户对象（支持多存档切换）。"""
        with self.lock:
            owner = int(acct["owner_index"])
            key = str(owner)
            user = self.data["users"].get(key)
            if user is None:
                user = {
                    "AccountId": int(acct["id"]),
                    "OwnerIndex": owner,
                    "UserId": str(acct.get("user_id") or f"Guest_{owner}"),
                    "Nickname": str(acct.get("user_id") or f"Guest_{owner}"),
                    "UserKey": str(acct.get("user_key") or self._derive_key(owner)),
                    "Created": int(acct.get("created_at") or _now_ms()),
                    "LastLogin": int(acct.get("last_login") or 0),
                }
            else:
                user["AccountId"] = int(acct["id"])
                user["OwnerIndex"] = owner
                user["UserId"] = str(acct.get("user_id") or user.get("UserId") or f"Guest_{owner}")
                user["UserKey"] = str(acct.get("user_key") or user.get("UserKey") or self._derive_key(owner))
            self.data["users"][key] = user
            self.save()
            return user

    def clear_sessions(self) -> None:
        """全量清理游戏会话令牌（仅用于快照全库还原等全局重建场景）。"""
        with self.lock:
            if self.data.get("sessions"):
                self.data["sessions"] = {}
                self.save()

    @staticmethod
    def _session_owner(entry) -> int:
        if isinstance(entry, dict):
            return int(entry.get("owner") or 0)
        try:
            return int(entry or 0)
        except Exception:
            return 0

    @staticmethod
    def _is_expired(entry, now: int) -> bool:
        if not isinstance(entry, dict):
            return False
        exp = int(entry.get("expires_at") or 0)
        return exp > 0 and now >= exp

    def _prune_expired_locked(self, now: int) -> bool:
        sessions = self.data.get("sessions") or {}
        dead = [tok for tok, ent in sessions.items() if self._is_expired(ent, now)]
        for tok in dead:
            sessions.pop(tok, None)
        return bool(dead)

    def revoke_session(self, token: str | None) -> bool:
        if not token:
            return False
        with self.lock:
            sessions = self.data.get("sessions") or {}
            if token in sessions:
                sessions.pop(token, None)
                self.save()
                return True
        return False

    def clear_sessions_for_owners(self, owners: list[int] | set[int]) -> int:
        target = {int(o) for o in owners if int(o or 0) > 0}
        if not target:
            return 0
        with self.lock:
            sessions = self.data.get("sessions") or {}
            dead = [tok for tok, ent in sessions.items() if self._session_owner(ent) in target]
            for tok in dead:
                sessions.pop(tok, None)
            if dead:
                self.save()
            return len(dead)

    def touch_login(self, user: dict) -> dict:
        with self.lock:
            user["LastLogin"] = _now_ms()
            self.save()
            return user

    # ---------------------------------------------------------------- sessions
    def new_session(self, user: dict, *, ttl_ms: int | None = None) -> str:
        now = _now_ms()
        ttl = self.DEFAULT_SESSION_TTL_MS if ttl_ms is None else int(ttl_ms)
        token = hashlib.sha256(
            f"{user['OwnerIndex']}:{time.time_ns()}".encode()).hexdigest()[:32]
        with self.lock:
            self._prune_expired_locked(now)
            self.data["sessions"][token] = {
                "owner": int(user["OwnerIndex"]),
                "account_id": int(user.get("AccountId") or 0),
                "created_at": now,
                "expires_at": now + ttl,
            }
            self.save()
        return token

    def user_by_session(self, token: str | None) -> dict | None:
        if not token:
            return None
        now = _now_ms()
        with self.lock:
            entry = self.data["sessions"].get(token)
            if entry is None:
                return None
            if self._is_expired(entry, now):
                self.data["sessions"].pop(token, None)
                self.save()
                return None
            owner = self._session_owner(entry)
            if owner <= 0:
                return None
            return self.data["users"].get(str(owner))


store = UserStore()
