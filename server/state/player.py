# -*- coding: utf-8 -*-
"""玩家状态门面（SQLite 后端）。

对外保持原来的 API（`.data` / `.user` / `.section()` / `.mark_dirty()` / `.save()`），
但**所有持久化都走 `store.repo`**（SQLite），不再读写 `player.json`。

数据布局：
* `account`      —— 账号主记录（owner_index/user_key/last_play_pack/position）
* `section`      —— 大型嵌套结构（CharInfo/CostumeInfo/ItemInfo/... 分节 JSON）
* `quest` / `pack_progress` / `map_active` —— 语义化表（任务/卡带/地图激活）
* `user_flag` / `reward_log` —— 一次性标记 / 幂等发奖
"""
from __future__ import annotations

import copy
import os
import threading

import protocol
from config import config
from store import get_conn, init_db
from store import repo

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
        self.path = path or os.path.join(HERE, "state", "bd2.sqlite3")
        self.lock = threading.RLock()
        self.account: dict = {}
        self.data = {"meta": {"version": 2, "seeded": False, "dirty": []},
                     "user": {}, "sections": {}, "progress": {},
                     "counters": {"next_inven_index": 0}}
        self.load()

    # ---------------------------------------------------------------- 账号
    def _account(self) -> dict:
        if self.account:
            return self.account
        init_db(self.path if self.path.endswith(".sqlite3") else None)
        aid = repo.current_account_id()
        acct = repo.get_account_by_id(aid) if aid else None
        if acct is None:
            # 有旧 player.json 且库里没账号 -> 先迁移，别急着建新号
            from store.migrate import LEGACY, migrate
            if os.path.exists(LEGACY) and not repo.list_accounts():
                migrate()
                aid = repo.current_account_id()
                acct = repo.get_account_by_id(aid) if aid else None
                if acct is not None:
                    self.account = acct
                    return acct
        if acct is None:
            owner = int(config.get("auth.owner_index", 32000001))
            key = str(config.get("auth.user_key") or "0123456789abcdef0123456789abcdef")
            acct = repo.get_account(owner) or repo.create_account(
                owner, f"Guest_{owner}", key, int(config.get("state.fresh", {}).get("level", 1) and 21))
            repo.set_current_account(acct["id"])
        self.account = acct
        return acct

    # ---------------------------------------------------------------- io
    def load(self) -> None:
        acct = self._account()
        sections = repo.all_sections(acct["id"])
        self.data["sections"] = {k: v for k, v in sections.items()
                                 if k not in ("user", "progress", "counters")}
        self.data["user"] = sections.get("user") or {}
        self.data["progress"] = sections.get("progress") or {}
        self.data["counters"] = sections.get("counters") or {"next_inven_index": 0}
        self.data["meta"]["fresh"] = bool(self.data["progress"].get("_fresh"))
        self.data["meta"]["dirty"] = list(
            (repo.get_flag(acct["id"], "_dirty") or "").split(",")) if repo.get_flag(
                acct["id"], "_dirty") else []

    def save(self) -> None:
        with self.lock:
            acct = self._account()
            payload = dict(self.data["sections"])
            payload["user"] = self.data["user"]
            payload["progress"] = self.data["progress"]
            payload["counters"] = self.data["counters"]
            repo.save_sections(acct["id"], payload)
            dirty = self.data["meta"].get("dirty") or []
            repo.set_flag(acct["id"], "_dirty", ",".join(dirty))

    def save_atomic(self, *, reward_kind: str | None = None,
                    reward_ref: int | None = None) -> bool:
        """一次事务保存全部状态；可选同时占用一条发奖记录。

        返回 reward_log 是否本次首次占用。用于「进度 + 奖励」必须同生共死的场景
        （任务通关、卡带首入），避免出现"任务已清但奖励没发"的坏档。
        """
        with self.lock:
            acct = self._account()
            payload = dict(self.data["sections"])
            payload["user"] = self.data["user"]
            payload["progress"] = self.data["progress"]
            payload["counters"] = self.data["counters"]
            dirty = self.data["meta"].get("dirty") or []
            return repo.save_sections_atomic(acct["id"], payload, ",".join(dirty),
                                             reward_kind, reward_ref)

    def reset_data(self) -> None:
        """清空当前账号的全部衍生数据（fresh 重开）。"""
        with self.lock:
            repo.delete_account_data(self.account_id)
            self.data = {"meta": {"version": 2, "seeded": False, "dirty": []},
                         "user": {}, "sections": {}, "progress": {},
                         "counters": {"next_inven_index": 0}}

    def reload(self) -> None:
        self.account = {}
        self.load()

    # ---------------------------------------------------------------- 播种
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
            acct = self._account()
            changed = False
            for ep, msg in SECTIONS.items():
                if ep in self.data["sections"]:
                    continue
                obj = self._template_obj(ep, msg)
                if obj is not None:
                    self.data["sections"][ep] = obj
                    changed = True
            if not self.data["user"]:
                info = ((login_obj or {}).get("UserInfo") or {})
                self.data["user"] = {k: v for k, v in info.items()
                                     if k not in ("OwnerIndex", "UserId", "UserKey",
                                                  "LoginDate", "JoinTime")}
                changed = True
            if not self.data["counters"].get("next_inven_index"):
                chars = (self.data["sections"].get("CharInfo") or {}).get("CharInfo") or []
                max_idx = max([int(c.get("InvenIndex", 0)) for c in chars] or [0])
                self.data["counters"]["next_inven_index"] = max_idx + 1
                changed = True
            self.data["meta"]["seeded"] = True
            self.data["meta"].setdefault("dirty", [])
            if changed:
                self.save()

    # ---------------------------------------------------------------- 访问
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
        """标记这些分节已被定制。save=False 时只改内存，由调用方统一落库。"""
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
        return int(self._account()["id"])

    @property
    def owner_index(self) -> int:
        return int(self._account()["owner_index"])

    @property
    def characters(self) -> list:
        return (self.data["sections"].get("CharInfo") or {}).get("CharInfo") or []

    def next_inven_index(self) -> int:
        with self.lock:
            n = int(self.data["counters"].get("next_inven_index") or 1)
            self.data["counters"]["next_inven_index"] = n + 1
            self.save()
            return n

    # ---------------------------------------------------------------- 语义化表
    def flag(self, key: str, default: str | None = None) -> str | None:
        return repo.get_flag(self.account_id, key, default)

    def set_flag(self, key: str, value: str = "1") -> None:
        repo.set_flag(self.account_id, key, value)

    def grant_once(self, kind: str, ref_id: int) -> bool:
        return repo.grant_once(self.account_id, kind, ref_id)


player = PlayerState()
