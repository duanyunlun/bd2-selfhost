# -*- coding: utf-8 -*-
"""玩家状态门面（v2 兼容层）。

核心实体（角色/服装/道具/装备/队伍/预设/卡带/任务/邮件/引导/档案）已迁入 SQLite v2 正规表；
本模块保留 `player` 并发锁、`next_inven_index`、`section`/`raw_if_clean`（供边缘模板路由与旧工具兼容）。
"""
from __future__ import annotations

import copy
import os
import threading

import context
import protocol
from config import config
import store
from store import init_db
from store import repo
from store.repos import account_repo, roster_repo

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATES = os.path.join(HERE, "data", "templates")

SECTIONS = {
    "CharInfo": "CharInfoResponse",
    "CostumeInfo": "CostumeInfoResponse",
    "ItemInfo": "ItemInfoResponse",
    "EquipInfo": "EquipInfoResponse",
    "DeckInfo": "DeckInfoResponse",
    "GachaInfo": "GachaInfoResponse",
    "MailInfo": "MailInfoResponse",
    "MissionInfo": "MissionInfoResponse",
    "Attendance": "AttendanceResponse",
    "AttendanceInfo": "AttendanceInfoResponse",
    "AchievementInfo": "AchievementInfoResponse",
    "UserContentsInfo": "UserContentsInfoResponse",
    "EventScheduleInfo": "EventScheduleInfoResponse",
    "ScheduleInfo": "ScheduleInfoResponse",
    "ChargeCostInfo": "ChargeCostInfoResponse",
    "PackInfo": "PackInfoResponse",
    "QuestMaxClearInfo": "QuestMaxClearInfoResponse",
    "PassInfo": "PassInfoResponse",
    "CashShopInfo": "CashShopInfoResponse",
    "TutorialInfo": "TutorialInfoResponse",
    "CharPartnerInfo": "CharPartnerInfoResponse",
    "PackInGameInfo": "PackInGameInfoResponse",
    "FieldDeckInfo": "FieldDeckInfoResponse",
}


class PlayerState:
    def __init__(self, path: str | None = None):
        self._explicit_path = path is not None
        self._path = path or ""
        self.lock = threading.RLock()
        self._account_cache: dict = {}
        self._data: dict = {
            "meta": {"version": 2, "seeded": False, "dirty": []},
            "user": {},
            "sections": {},
            "progress": {},
            "counters": {"next_inven_index": 552133984},
        }
        self._loaded = False
        if self._explicit_path:
            self.load()

    @property
    def path(self) -> str:
        return self._path or store.DB_PATH

    @path.setter
    def path(self, value: str) -> None:
        self._path = value

    @property
    def account(self) -> dict:
        if not self._loaded:
            self.load()
        return self._account_cache

    @account.setter
    def account(self, value: dict) -> None:
        self._account_cache = value

    @property
    def data(self) -> dict:
        if not self._loaded:
            self.load()
        return self._data

    @data.setter
    def data(self, value: dict) -> None:
        self._data = value
        self._loaded = True

    def _account(self) -> dict:
        ctx = context.current_context()
        if ctx is not None and ctx.account_id:
            acct = account_repo.get_account_by_id(ctx.account_id)
            if acct is not None:
                self._account_cache = acct
                return acct
        if self._account_cache:
            fresh = account_repo.get_account_by_id(int(self._account_cache["id"]))
            if fresh is not None:
                self._account_cache = fresh
                return fresh
        init_db(self._path if (self._explicit_path and self._path.endswith(".sqlite3")) else None)
        self._path = store.DB_PATH
        aid = account_repo.current_account_id()
        acct = account_repo.get_account_by_id(aid) if aid else None
        if acct is None:
            from store.migrate import LEGACY, migrate
            if os.path.exists(LEGACY) and not account_repo.list_accounts():
                migrate()
                aid = account_repo.current_account_id()
                acct = account_repo.get_account_by_id(aid) if aid else None
        if acct is None:
            owner = int(config.get("auth.owner_index", 32000001))
            key = str(config.get("auth.user_key") or "0123456789abcdef0123456789abcdef")
            acct = account_repo.create_account(
                owner, f"Guest_{owner}", key, 21,
                slot_name="主力存档", slot_tag="main", is_protected=1,
            )
            account_repo.set_current_account(int(acct["id"]))
        self._account_cache = acct
        return acct

    def load(self) -> None:
        with self.lock:
            acct = self._account()
            aid = int(acct["id"])
            sections = repo.all_sections(aid)
            self._data["sections"] = {k: v for k, v in sections.items() if k not in ("user", "progress", "counters")}
            self._data["user"] = sections.get("user") or {}
            self._data["progress"] = sections.get("progress") or {}
            self._data["counters"] = {"next_inven_index": int(acct.get("next_inven_index") or 552133984)}
            self._data["meta"]["fresh"] = bool(acct.get("is_fresh", 1))
            dirty_raw = account_repo.get_flag(aid, "_dirty") or ""
            self._data["meta"]["dirty"] = dirty_raw.split(",") if dirty_raw else []
            self._loaded = True

    def save(self) -> None:
        with self.lock:
            acct = self._account()
            aid = int(acct["id"])
            if self.data["sections"]:
                repo.save_sections(aid, dict(self.data["sections"]))
            dirty = self.data["meta"].get("dirty") or []
            account_repo.set_flag(aid, "_dirty", ",".join(dirty))

    def save_atomic(self, *, reward_kind: str | None = None, reward_ref: int | None = None) -> bool:
        with self.lock:
            acct = self._account()
            dirty = self.data["meta"].get("dirty") or []
            return repo.save_sections_atomic(
                int(acct["id"]), dict(self.data["sections"]), ",".join(dirty), reward_kind, reward_ref
            )

    def reset_data(self, *, force: bool = False) -> None:
        with self.lock:
            acct = self._account()
            if not force and bool(acct.get("is_protected")):
                raise ValueError("受保护存档禁止通过 PlayerState.reset_data 清空")
            account_repo.clear_account_data(int(acct["id"]))
            self.data = {
                "meta": {"version": 2, "seeded": False, "dirty": []},
                "user": {},
                "sections": {},
                "progress": {},
                "counters": {"next_inven_index": 552133984},
            }

    def reload(self) -> None:
        with self.lock:
            self._account_cache = {}
            self._loaded = False
            self.load()

    def _template_obj(self, endpoint: str, msg: str) -> dict | None:
        path = os.path.join(TEMPLATES, endpoint + ".bin")
        if not os.path.exists(path):
            return None
        with open(path, "rb") as f:
            raw = f.read()
        if not raw:
            return {}
        try:
            return protocol.decode(msg, raw)
        except Exception as e:
            print(f"[state] {endpoint} 模板解码失败: {e}")
            return None

    def seed(self, login_obj: dict | None = None) -> None:
        with self.lock:
            self._account()
            changed = False
            for ep, msg in SECTIONS.items():
                if ep in (
                    "CharInfo", "CostumeInfo", "ItemInfo", "EquipInfo", "DeckInfo",
                    "FieldDeckInfo", "PackInfo", "QuestMaxClearInfo", "PackInGameInfo",
                    "TutorialInfo", "UserContentsInfo", "MailInfo", "MissionInfo",
                ):
                    continue
                if ep in self.data["sections"]:
                    continue
                obj = self._template_obj(ep, msg)
                if obj is not None:
                    self.data["sections"][ep] = obj
                    changed = True
            self.data["meta"]["seeded"] = True
            self.data["meta"].setdefault("dirty", [])
            if changed:
                self.save()

    def section(self, endpoint: str, deep: bool = True) -> dict:
        obj = self.data["sections"].get(endpoint) or {}
        if not obj:
            msg = SECTIONS.get(endpoint)
            if msg:
                obj = self._template_obj(endpoint, msg) or {}
                self.data["sections"][endpoint] = obj
        return copy.deepcopy(obj) if deep else obj

    def raw_if_clean(self, endpoint: str) -> bytes | None:
        if endpoint in (self.data["meta"].get("dirty") or []):
            return None
        path = os.path.join(TEMPLATES, endpoint + ".bin")
        if not os.path.exists(path):
            return None
        try:
            with open(path, "rb") as f:
                return f.read()
        except Exception:
            return None

    def mark_dirty(self, *endpoints: str, save: bool = True) -> None:
        with self.lock:
            dirty = set(self.data["meta"].get("dirty") or [])
            dirty.update(endpoints)
            self.data["meta"]["dirty"] = sorted(dirty)
            if save:
                self.save()

    @property
    def user(self) -> dict:
        return self.data["user"]

    @property
    def account_id(self) -> int:
        ctx = context.current_context()
        if ctx is not None and ctx.account_id:
            return int(ctx.account_id)
        return int(self._account()["id"])

    @property
    def owner_index(self) -> int:
        ctx = context.current_context()
        if ctx is not None and ctx.owner_index:
            return int(ctx.owner_index)
        return int(self._account()["owner_index"])

    @property
    def characters(self) -> list:
        return roster_repo.list_chars(self.account_id)

    def next_inven_index(self) -> int:
        return account_repo.next_inven_index(self.account_id)

    def flag(self, key: str, default: str | None = None) -> str | None:
        return account_repo.get_flag(self.account_id, key, default)

    def set_flag(self, key: str, value: str = "1") -> None:
        account_repo.set_flag(self.account_id, key, value)

    def grant_once(self, kind: str, ref_id: int) -> bool:
        from store.repos import economy_repo
        return economy_repo.grant_once(self.account_id, kind, ref_id)


player = PlayerState()
