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
    def __init__(self, path: str | None = None):
        self.path = path or os.path.join(STATE_DIR, "users.json")
        self.lock = threading.RLock()
        self.data = {"meta": {"version": 1}, "users": {}, "sessions": {}}
        self.load()

    # ---------------------------------------------------------------- io
    def load(self) -> None:
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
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

    def save(self) -> None:
        with self.lock:
            tmp = self.path + ".tmp"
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
        """切换存档槽位时清理旧会话令牌，避免旧 Cookie 串档。"""
        with self.lock:
            if self.data.get("sessions"):
                self.data["sessions"] = {}
                self.save()

    def touch_login(self, user: dict) -> dict:
        with self.lock:
            user["LastLogin"] = _now_ms()
            self.save()
            return user

    # ---------------------------------------------------------------- sessions
    def new_session(self, user: dict) -> str:
        token = hashlib.sha256(
            f"{user['OwnerIndex']}:{time.time_ns()}".encode()).hexdigest()[:32]
        with self.lock:
            self.data["sessions"][token] = int(user["OwnerIndex"])
            self.save()
        return token

    def user_by_session(self, token: str | None) -> dict | None:
        if not token:
            return None
        with self.lock:
            owner = self.data["sessions"].get(token)
            if owner is None:
                return None
            return self.data["users"].get(str(owner))


store = UserStore()
