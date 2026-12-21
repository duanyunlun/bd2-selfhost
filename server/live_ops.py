# -*- coding: utf-8 -*-
"""运营配置中心（Live-Ops）：独立于玩家存档的服务器运营级开关与排期配置。

* 存储位置：默认 `server/config/live_ops.json`（可通过环境变量 `BD2_LIVE_OPS_PATH` 覆盖以支持测试隔离）；
* 首次加载时自动从 `config/server.json` 与 `data/profile/*.json` 提取默认卡池/活动/公告模板；
* 任何过期卡池在自动初始化时会安全顺延至 `now + 90 天`，避免玩家首次进入抽卡界面空无一物；
* 线程安全（RLock）且使用临时文件 `os.replace` 原子写盘。
"""
from __future__ import annotations

import copy
import json
import os
import threading
import time

from config import config
from templates import templates

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_PATH = os.path.join(HERE, "config", "live_ops.json")
DEFAULT_BANNER_DURATION_MS = 90 * 86400 * 1000
MAX_RATE_MULTIPLIER = 100.0

_lock = threading.RLock()
_cache: dict | None = None
_cache_path: str | None = None


def _signed_ms(v) -> int:
    val = int(v or 0)
    if val > (1 << 63):
        val -= (1 << 64)
    return val


def _now_ms() -> int:
    return int(time.time() * 1000)


def path() -> str:
    env = os.environ.get("BD2_LIVE_OPS_PATH", "").strip()
    return env or DEFAULT_PATH


def _default_data() -> dict:
    now = _now_ms()
    default_end = now + DEFAULT_BANNER_DURATION_MS

    # 从模板提取官方抽卡排期，过期则顺延窗口确保默认可玩
    banners: list[dict] = []
    tpl_gacha = templates.obj("GachaInfo") or {}
    seen_groups: set[int] = set()
    for row in (tpl_gacha.get("ScheduleInfo") or []):
        gid = int(row.get("GroupId") or 0)
        if gid <= 0 or gid in seen_groups:
            continue
        seen_groups.add(gid)
        start = _signed_ms(row.get("StartTime")) or now
        end = _signed_ms(row.get("EndTime")) or default_end
        if end <= now:
            start = min(start, now) if start > 0 else now
            end = default_end
        banners.append({
            "GroupId": gid,
            "StartTime": start,
            "EndTime": end,
            "IsActive": True,
            "IsGachaFreeCountBonus": bool(row.get("IsGachaFreeCountBonus", False)),
            "IsGachaCashCountBonus": bool(row.get("IsGachaCashCountBonus", False)),
        })

    # 若模板没有任何卡池，挑 2 个官方常驻/精选卡池作为默认示例
    if not banners:
        banners = [
            {
                "GroupId": 41,
                "StartTime": now,
                "EndTime": default_end,
                "IsActive": True,
                "IsGachaFreeCountBonus": False,
                "IsGachaCashCountBonus": False,
            },
            {
                "GroupId": 9,
                "StartTime": now,
                "EndTime": default_end,
                "IsActive": True,
                "IsGachaFreeCountBonus": False,
                "IsGachaCashCountBonus": False,
            },
        ]

    # 从模板提取活动排期
    events: list[dict] = []
    tpl_events = templates.obj("EventScheduleInfo") or {}
    for ev in (tpl_events.get("EventScheduleInfo") or []):
        eid = int(ev.get("Id") or 0)
        if eid <= 0:
            continue
        events.append({
            "Id": eid,
            "EventType": int(ev.get("EventType") or 0),
            "EventId": int(ev.get("EventId") or 0),
            "EventSubId": int(ev.get("EventSubId") or 0),
            "StartDate": _signed_ms(ev.get("StartDate")) or now,
            "EndDate": _signed_ms(ev.get("EndDate")) or default_end,
            "IsActive": bool(ev.get("IsActive", True)),
        })

    # 从模板提取大活动中心 EventHubInfo
    hubs: list[dict] = []
    tpl_hubs = templates.obj("EventHubInfo") or {}
    for h in (tpl_hubs.get("EventHubInfo") or []):
        uid = int(h.get("Uid") or 0)
        hid = int(h.get("HubId") or 0)
        if uid <= 0 or hid <= 0:
            continue
        start_t = _signed_ms(h.get("StartTime")) or now
        end_t = _signed_ms(h.get("EndTime")) or default_end
        play_t = _signed_ms(h.get("PlayEndTime")) or end_t
        if end_t <= now:
            end_t = default_end
            play_t = default_end
        hubs.append({
            "Uid": uid,
            "HubId": hid,
            "StartTime": start_t,
            "PlayEndTime": play_t,
            "EndTime": end_t,
            "IsActive": True,
            "SettingInfo": [
                {
                    "Slot": int(s.get("Slot") or 0),
                    "HubContentType": int(s.get("HubContentType") or 0),
                    "EventUid": [int(x) for x in (s.get("EventUid") or []) if int(x)],
                }
                for s in (h.get("SettingInfo") or []) if isinstance(s, dict)
            ],
        })

    # 公告
    notices_items: list[dict] = []
    tpl_notice = templates.obj("NoticeInfo") or {}
    for n in (tpl_notice.get("NoticeInfo") or []):
        if not isinstance(n, dict) or not n.get("Id"):
            continue
        notices_items.append(copy.deepcopy(n))

    gacha_mode = "table"

    return {
        "version": 1,
        "gacha": {
            "enabled": bool(config.get("gacha.enabled", True)),
            "mode": gacha_mode,
            "free": bool(config.get("gacha.free", True)),
            "fixed_char_id": int(config.get("gacha.fixed_char_id", 6090) or 6090),
            "rate_multiplier": float(config.get("gacha.rate_multiplier", 1.0) or 1.0),
            "schedules": banners,
        },
        "events": {
            "schedules": events,
            "hubs": hubs,
        },
        "passes": {
            "active_ids": [],
            "free_premium": True,
        },
        "notices": {
            "mode": str(config.get("notice.mode", "template") or "template"),
            "items": notices_items,
            "seq": max([int(x.get("Id") or 0) for x in notices_items] or [0]),
        },
        "overrides": {
            "unlock_all": None,
            "shop_free": False,
        },
        "content_open": {
            "unlock_all_features": False,
            "force_open_tickets": [],
            "force_lock_tickets": [],
        },
    }


def _normalize(raw: dict | None) -> dict:
    base = _default_data()
    if not isinstance(raw, dict):
        return base

    out = copy.deepcopy(base)
    if isinstance(raw.get("gacha"), dict):
        g = raw["gacha"]
        og = out["gacha"]
        if "enabled" in g:
            og["enabled"] = bool(g["enabled"])
        if str(g.get("mode") or "") in ("table", "fixed"):
            og["mode"] = str(g["mode"])
        if "free" in g:
            og["free"] = bool(g["free"])
        if g.get("fixed_char_id"):
            og["fixed_char_id"] = int(g["fixed_char_id"])
        if "rate_multiplier" in g and g["rate_multiplier"] is not None:
            og["rate_multiplier"] = max(0.01, min(MAX_RATE_MULTIPLIER, float(g["rate_multiplier"])))
        if isinstance(g.get("schedules"), list):
            clean_banners: list[dict] = []
            seen: set[int] = set()
            for row in g["schedules"]:
                if not isinstance(row, dict):
                    continue
                gid = int(row.get("GroupId") or 0)
                if gid <= 0 or gid in seen:
                    continue
                seen.add(gid)
                clean_banners.append({
                    "GroupId": gid,
                    "StartTime": int(row.get("StartTime") or 0),
                    "EndTime": int(row.get("EndTime") or 0),
                    "IsActive": bool(row.get("IsActive", True)),
                    "IsGachaFreeCountBonus": bool(row.get("IsGachaFreeCountBonus", False)),
                    "IsGachaCashCountBonus": bool(row.get("IsGachaCashCountBonus", False)),
                })
            og["schedules"] = clean_banners

    if isinstance(raw.get("events"), dict):
        if isinstance(raw["events"].get("schedules"), list):
            clean_ev: list[dict] = []
            seen_ev: set[int] = set()
            for ev in raw["events"]["schedules"]:
                if not isinstance(ev, dict):
                    continue
                eid = int(ev.get("Id") or 0)
                if eid <= 0 or eid in seen_ev:
                    continue
                seen_ev.add(eid)
                clean_ev.append({
                    "Id": eid,
                    "EventType": int(ev.get("EventType") or 0),
                    "EventId": int(ev.get("EventId") or 0),
                    "EventSubId": int(ev.get("EventSubId") or 0),
                    "StartDate": int(ev.get("StartDate") or 0),
                    "EndDate": int(ev.get("EndDate") or 0),
                    "IsActive": bool(ev.get("IsActive", True)),
                })
            out["events"]["schedules"] = clean_ev
        if isinstance(raw["events"].get("hubs"), list):
            clean_hubs: list[dict] = []
            seen_h: set[int] = set()
            for h in raw["events"]["hubs"]:
                if not isinstance(h, dict):
                    continue
                uid = int(h.get("Uid") or 0)
                hid = int(h.get("HubId") or 0)
                if uid <= 0 or hid <= 0 or uid in seen_h:
                    continue
                seen_h.add(uid)
                clean_hubs.append({
                    "Uid": uid,
                    "HubId": hid,
                    "StartTime": int(h.get("StartTime") or 0),
                    "PlayEndTime": int(h.get("PlayEndTime") or 0),
                    "EndTime": int(h.get("EndTime") or 0),
                    "IsActive": bool(h.get("IsActive", True)),
                    "SettingInfo": [
                        {
                            "Slot": int(s.get("Slot") or 0),
                            "HubContentType": int(s.get("HubContentType") or 0),
                            "EventUid": [int(x) for x in (s.get("EventUid") or []) if int(x)],
                        }
                        for s in (h.get("SettingInfo") or []) if isinstance(s, dict)
                    ],
                })
            out["events"]["hubs"] = clean_hubs

    if isinstance(raw.get("passes"), dict):
        p = raw["passes"]
        if isinstance(p.get("active_ids"), list):
            out["passes"]["active_ids"] = sorted({int(x) for x in p["active_ids"] if int(x) > 0})
        if "free_premium" in p:
            out["passes"]["free_premium"] = bool(p["free_premium"])

    if isinstance(raw.get("notices"), dict):
        n = raw["notices"]
        mode = str(n.get("mode") or out["notices"]["mode"]).strip().lower()
        if mode in ("template", "custom", "empty"):
            out["notices"]["mode"] = mode
        if isinstance(n.get("items"), list):
            out["notices"]["items"] = [copy.deepcopy(x) for x in n["items"] if isinstance(x, dict)]
        max_nid = max([int(x.get("Id") or 0) for x in out["notices"]["items"]] or [0])
        out["notices"]["seq"] = max(int(n.get("seq") or 0), max_nid)

    if isinstance(raw.get("overrides"), dict):
        ov = raw["overrides"]
        if "unlock_all" in ov:
            out["overrides"]["unlock_all"] = None if ov["unlock_all"] is None else bool(ov["unlock_all"])
        if "shop_free" in ov:
            out["overrides"]["shop_free"] = bool(ov["shop_free"])

    if isinstance(raw.get("content_open"), dict):
        co = raw["content_open"]
        oco = out["content_open"]
        if "unlock_all_features" in co:
            oco["unlock_all_features"] = bool(co["unlock_all_features"])
        if isinstance(co.get("force_open_tickets"), list):
            oco["force_open_tickets"] = sorted({int(x) for x in co["force_open_tickets"] if int(x) > 0})
        if isinstance(co.get("force_lock_tickets"), list):
            open_set = set(oco["force_open_tickets"])
            oco["force_lock_tickets"] = sorted({
                int(x) for x in co["force_lock_tickets"]
                if int(x) > 0 and int(x) not in open_set
            })

    return out


def _save_locked(data: dict) -> dict:
    global _cache, _cache_path
    p = path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = f"{p}.tmp.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)
    _cache = copy.deepcopy(data)
    _cache_path = p
    return copy.deepcopy(data)


def _ensure_loaded() -> dict:
    global _cache, _cache_path
    p = path()
    with _lock:
        if _cache is not None and _cache_path == p:
            return _cache
        if os.path.exists(p):
            try:
                with open(p, encoding="utf-8") as f:
                    raw = json.load(f)
                _cache = _normalize(raw)
                _cache_path = p
                return _cache
            except Exception as e:
                print(f"[live_ops] 读取 {p} 失败，使用默认配置: {e}")
        data = _default_data()
        _save_locked(data)
        return _cache  # type: ignore[return-value]


def reload() -> dict:
    global _cache
    with _lock:
        _cache = None
        return copy.deepcopy(_ensure_loaded())


def reset_to_default() -> dict:
    """将 Live-Ops 配置重置为默认纯净基线并原子持久化。"""
    with _lock:
        data = _default_data()
        return _save_locked(data)


def sync_from_templates(preserve_custom_notices: bool = True, sync_passes: bool = True) -> dict:
    """热重载官方模板后刷新排期/EventHub/通行证/公告，保留个性化开关与全局覆盖。"""
    with _lock:
        templates.reload()
        data = copy.deepcopy(_ensure_loaded())
        fresh = _default_data()

        data["gacha"]["schedules"] = fresh["gacha"]["schedules"]
        data["events"]["schedules"] = fresh["events"]["schedules"]
        data["events"]["hubs"] = fresh["events"]["hubs"]

        notice_mode = str(data["notices"].get("mode") or "").strip().lower()
        preserved_custom = bool(preserve_custom_notices and notice_mode == "custom")
        if not preserved_custom:
            data["notices"]["items"] = fresh["notices"]["items"]
            _bump_notice_seq(data["notices"])

        if sync_passes:
            tpl_pass = templates.obj("PassInfo") or {}
            pass_ids = sorted({
                int(row.get("Id") or 0)
                for row in (tpl_pass.get("PassInfo") or [])
                if isinstance(row, dict) and int(row.get("Id") or 0) > 0
            })
            if pass_ids:
                data["passes"]["active_ids"] = pass_ids

        saved = _save_locked(data)
        return {
            "ops": saved,
            "summary": {
                "gacha_schedules": len(saved["gacha"]["schedules"]),
                "event_schedules": len(saved["events"]["schedules"]),
                "event_hubs": len(saved["events"]["hubs"]),
                "pass_ids": list(saved["passes"]["active_ids"]),
                "notices": len(saved["notices"]["items"]),
                "notices_preserved_custom": preserved_custom,
            },
        }


def get_all() -> dict:
    with _lock:
        return copy.deepcopy(_ensure_loaded())


# ------------------------------------------------------------------ 抽卡运营配置
def get_gacha_config() -> dict:
    with _lock:
        return copy.deepcopy(_ensure_loaded()["gacha"])


def update_gacha_config(patch: dict) -> dict:
    with _lock:
        data = copy.deepcopy(_ensure_loaded())
        g = data["gacha"]
        if "enabled" in patch:
            g["enabled"] = bool(patch["enabled"])
        if "mode" in patch and str(patch["mode"]) in ("table", "fixed"):
            g["mode"] = str(patch["mode"])
        if "free" in patch:
            g["free"] = bool(patch["free"])
        if "fixed_char_id" in patch and patch["fixed_char_id"]:
            g["fixed_char_id"] = int(patch["fixed_char_id"])
        if "rate_multiplier" in patch and patch["rate_multiplier"] is not None:
            g["rate_multiplier"] = max(0.01, min(MAX_RATE_MULTIPLIER, float(patch["rate_multiplier"])))
        saved = _save_locked(data)
        return copy.deepcopy(saved["gacha"])


def _is_stepup_gacha_group(group_id: int) -> bool:
    try:
        import gamedata
        row = gamedata.gacha_group_row(int(group_id or 0))
        return bool(row and int(row.get("GachaSubType") or 0) == 4)
    except Exception:
        return False


def upsert_gacha_banner(banner: dict) -> dict:
    with _lock:
        gid = int(banner.get("GroupId") or 0)
        if gid <= 0:
            raise ValueError("GroupId 必须大于 0")
        if _is_stepup_gacha_group(gid):
            raise ValueError(f"GroupId={gid} 为进阶抽卡子阶段（StepUp），不能上架到普通卡池排期")
        now = _now_ms()
        days = int(banner.get("duration_days") or 0)
        start = int(banner.get("StartTime") or 0) or now
        if days > 0 and not banner.get("EndTime"):
            end = start + days * 86400 * 1000
        else:
            end = int(banner.get("EndTime") or 0) or (start + DEFAULT_BANNER_DURATION_MS)
        item = {
            "GroupId": gid,
            "StartTime": start,
            "EndTime": end,
            "IsActive": bool(banner.get("IsActive", True)),
            "IsGachaFreeCountBonus": bool(banner.get("IsGachaFreeCountBonus", False)),
            "IsGachaCashCountBonus": bool(banner.get("IsGachaCashCountBonus", False)),
        }
        data = copy.deepcopy(_ensure_loaded())
        lst = [b for b in data["gacha"]["schedules"] if int(b["GroupId"]) != gid]
        lst.append(item)
        lst.sort(key=lambda d: int(d["GroupId"]))
        data["gacha"]["schedules"] = lst
        _save_locked(data)
        return item


def delete_gacha_banner(group_id: int) -> bool:
    gid = int(group_id or 0)
    with _lock:
        data = copy.deepcopy(_ensure_loaded())
        before = len(data["gacha"]["schedules"])
        data["gacha"]["schedules"] = [b for b in data["gacha"]["schedules"] if int(b["GroupId"]) != gid]
        changed = len(data["gacha"]["schedules"]) != before
        if changed:
            _save_locked(data)
        return changed


def active_gacha_schedules(now_ms_val: int | None = None) -> list[dict]:
    now = int(now_ms_val or _now_ms())
    with _lock:
        g = _ensure_loaded()["gacha"]
        if not g.get("enabled", True):
            return []
        out: list[dict] = []
        for b in g.get("schedules") or []:
            if not b.get("IsActive", True):
                continue
            gid = int(b["GroupId"])
            if _is_stepup_gacha_group(gid):
                continue
            start = int(b.get("StartTime") or 0)
            end = int(b.get("EndTime") or 0)
            if start and now < start:
                continue
            if end and now > end:
                continue
            entry = {
                "GroupId": int(b["GroupId"]),
                "StartTime": start or now,
                "EndTime": end or (now + DEFAULT_BANNER_DURATION_MS),
            }
            if b.get("IsGachaFreeCountBonus"):
                entry["IsGachaFreeCountBonus"] = True
            if b.get("IsGachaCashCountBonus"):
                entry["IsGachaCashCountBonus"] = True
            out.append(entry)
        return out


# ------------------------------------------------------------------ 活动排期
def list_event_schedules() -> list[dict]:
    with _lock:
        return copy.deepcopy(_ensure_loaded()["events"]["schedules"])


def upsert_event_schedule(ev: dict) -> dict:
    with _lock:
        data = copy.deepcopy(_ensure_loaded())
        cur_list = data["events"]["schedules"]
        orig_id = int(ev.get("orig_id") or 0)
        eid = int(ev.get("Id") or 0)
        if eid <= 0:
            eid = max([int(e.get("Id") or 0) for e in cur_list] or [2000]) + 1
        now = _now_ms()
        days = int(ev.get("duration_days") or 0)
        start = int(ev.get("StartDate") or 0) or now
        if days > 0 and not ev.get("EndDate"):
            end = start + days * 86400 * 1000
        else:
            end = int(ev.get("EndDate") or 0) or (start + DEFAULT_BANNER_DURATION_MS)
        item = {
            "Id": eid,
            "EventType": int(ev.get("EventType") or 0),
            "EventId": int(ev.get("EventId") or 0),
            "EventSubId": int(ev.get("EventSubId") or 0),
            "StartDate": start,
            "EndDate": end,
            "IsActive": bool(ev.get("IsActive", True)),
        }
        drop_ids = {eid}
        if orig_id > 0:
            drop_ids.add(orig_id)
        lst = [e for e in cur_list if int(e["Id"]) not in drop_ids]
        lst.append(item)
        lst.sort(key=lambda d: int(d["Id"]))
        data["events"]["schedules"] = lst
        _save_locked(data)
        return item


def delete_event_schedule(ev_id: int) -> bool:
    eid = int(ev_id or 0)
    with _lock:
        data = copy.deepcopy(_ensure_loaded())
        before = len(data["events"]["schedules"])
        data["events"]["schedules"] = [e for e in data["events"]["schedules"] if int(e["Id"]) != eid]
        changed = len(data["events"]["schedules"]) != before
        if changed:
            _save_locked(data)
        return changed


# ------------------------------------------------------------------ 赛季大活动中心 (EventHubInfo)
def list_event_hubs() -> list[dict]:
    with _lock:
        return copy.deepcopy(_ensure_loaded()["events"].get("hubs") or [])


def active_event_hubs(now_ms_val: int | None = None) -> list[dict]:
    now = int(now_ms_val or _now_ms())
    with _lock:
        hubs = _ensure_loaded()["events"].get("hubs") or []
        out: list[dict] = []
        for h in hubs:
            if not h.get("IsActive", True):
                continue
            start = int(h.get("StartTime") or 0)
            end = int(h.get("EndTime") or 0)
            if start and now < start:
                continue
            if end and now > end:
                continue
            out.append({
                "Uid": int(h["Uid"]),
                "HubId": int(h["HubId"]),
                "StartTime": start or now,
                "PlayEndTime": int(h.get("PlayEndTime") or end or (now + DEFAULT_BANNER_DURATION_MS)),
                "EndTime": end or (now + DEFAULT_BANNER_DURATION_MS),
                "SettingInfo": copy.deepcopy(h.get("SettingInfo") or []),
            })
        return out


def upsert_event_hub(hub: dict) -> dict:
    with _lock:
        data = copy.deepcopy(_ensure_loaded())
        cur_list = list(data["events"].get("hubs") or [])
        orig_uid = int(hub.get("orig_uid") or 0)
        uid = int(hub.get("Uid") or 0)
        if uid <= 0:
            uid = max([int(h.get("Uid") or 0) for h in cur_list] or [100]) + 1
        hid = int(hub.get("HubId") or 0)
        if hid <= 0:
            raise ValueError("HubId 必须大于 0")
        now = _now_ms()
        days = int(hub.get("duration_days") or 0)
        start = int(hub.get("StartTime") or 0) or now
        if days > 0 and not hub.get("EndTime"):
            end = start + days * 86400 * 1000
        else:
            end = int(hub.get("EndTime") or 0) or (start + DEFAULT_BANNER_DURATION_MS)
        play_end = int(hub.get("PlayEndTime") or 0) or end
        settings = []
        for s in (hub.get("SettingInfo") or []):
            if not isinstance(s, dict):
                continue
            settings.append({
                "Slot": int(s.get("Slot") or 0),
                "HubContentType": int(s.get("HubContentType") or 0),
                "EventUid": [int(x) for x in (s.get("EventUid") or []) if int(x)],
            })
        item = {
            "Uid": uid,
            "HubId": hid,
            "StartTime": start,
            "PlayEndTime": play_end,
            "EndTime": end,
            "IsActive": bool(hub.get("IsActive", True)),
            "SettingInfo": settings,
        }
        drop_uids = {uid}
        if orig_uid > 0:
            drop_uids.add(orig_uid)
        lst = [h for h in cur_list if int(h["Uid"]) not in drop_uids]
        lst.append(item)
        lst.sort(key=lambda d: int(d["Uid"]))
        data["events"]["hubs"] = lst
        _save_locked(data)
        return item


def delete_event_hub(uid: int) -> bool:
    u = int(uid or 0)
    with _lock:
        data = copy.deepcopy(_ensure_loaded())
        cur = list(data["events"].get("hubs") or [])
        after = [h for h in cur if int(h["Uid"]) != u]
        changed = len(after) != len(cur)
        if changed:
            data["events"]["hubs"] = after
            _save_locked(data)
        return changed


# ------------------------------------------------------------------ 通行证
def get_pass_config() -> dict:
    with _lock:
        return copy.deepcopy(_ensure_loaded()["passes"])


def save_pass_config(patch: dict) -> dict:
    with _lock:
        data = copy.deepcopy(_ensure_loaded())
        p = data["passes"]
        if "active_ids" in patch and isinstance(patch["active_ids"], list):
            p["active_ids"] = sorted({int(x) for x in patch["active_ids"] if int(x) > 0})
        if "free_premium" in patch:
            p["free_premium"] = bool(patch["free_premium"])
        saved = _save_locked(data)
        return copy.deepcopy(saved["passes"])


# ------------------------------------------------------------------ 游戏公告
def _bump_notice_seq(notices: dict) -> int:
    max_nid = max([int(x.get("Id") or 0) for x in (notices.get("items") or [])] or [0])
    cur = max(int(notices.get("seq") or 0), max_nid, 1)
    notices["seq"] = cur + 1
    return notices["seq"]


def get_notice_config() -> dict:
    with _lock:
        return copy.deepcopy(_ensure_loaded()["notices"])


def get_notice_seq() -> int:
    with _lock:
        n = _ensure_loaded()["notices"]
        if str(n.get("mode") or "template").lower() == "empty":
            return 0
        max_nid = max([int(x.get("Id") or 0) for x in (n.get("items") or [])] or [0])
        return max(int(n.get("seq") or 0), max_nid, 1)


def save_notice_mode(mode: str) -> dict:
    m = str(mode or "template").strip().lower()
    if m not in ("template", "custom", "empty"):
        raise ValueError(f"不支持的公告模式: {mode}")
    with _lock:
        data = copy.deepcopy(_ensure_loaded())
        data["notices"]["mode"] = m
        _bump_notice_seq(data["notices"])
        saved = _save_locked(data)
        return copy.deepcopy(saved["notices"])


def upsert_notice(item: dict) -> dict:
    with _lock:
        data = copy.deepcopy(_ensure_loaded())
        items = list(data["notices"]["items"])
        nid = int(item.get("Id") or 0)
        if nid <= 0:
            nid = max([int(x.get("Id") or 0) for x in items] or [9000]) + 1
        now = _now_ms()
        contents = item.get("NoticeContentsInfo")
        if contents is None and item.get("Contents") is not None:
            # Define_NoticeContentsType: 0=NCT_TEXT, 1=NCT_IMAGE
            contents = [{"Type": 0, "Value": str(item.get("Contents") or "")}]
        ntype = item.get("NoticeType")
        clean = {
            "Id": nid,
            "NoticeType": 0 if ntype is None else int(ntype),
            "Title": str(item.get("Title") or f"公告 #{nid}"),
            "Thumbnail": str(item.get("Thumbnail") or ""),
            "StartTime": int(item.get("StartTime") or 0) or now,
            "EndTime": int(item.get("EndTime") or 0) or (now + DEFAULT_BANNER_DURATION_MS),
            "WebUrl": str(item.get("WebUrl") or ""),
            "NoticeContentsInfo": list(contents or []),
            "IsPin": bool(item.get("IsPin", False)),
            "Sort": int(item.get("Sort") or 1),
        }
        items = [x for x in items if int(x.get("Id") or 0) != nid]
        items.append(clean)
        items.sort(key=lambda d: (int(d.get("Sort") or 999), -int(d.get("Id") or 0)))
        data["notices"]["items"] = items
        _bump_notice_seq(data["notices"])
        _save_locked(data)
        return clean


def delete_notice(notice_id: int) -> bool:
    nid = int(notice_id or 0)
    with _lock:
        data = copy.deepcopy(_ensure_loaded())
        before = len(data["notices"]["items"])
        data["notices"]["items"] = [x for x in data["notices"]["items"] if int(x.get("Id") or 0) != nid]
        changed = len(data["notices"]["items"]) != before
        if changed:
            _bump_notice_seq(data["notices"])
            _save_locked(data)
        return changed


# ------------------------------------------------------------------ 全局运行覆盖项
def get_overrides() -> dict:
    with _lock:
        return copy.deepcopy(_ensure_loaded()["overrides"])


def save_overrides(patch: dict) -> dict:
    with _lock:
        data = copy.deepcopy(_ensure_loaded())
        ov = data["overrides"]
        if "unlock_all" in patch:
            ov["unlock_all"] = None if patch["unlock_all"] is None else bool(patch["unlock_all"])
        if "shop_free" in patch:
            ov["shop_free"] = bool(patch["shop_free"])
        saved = _save_locked(data)
        return copy.deepcopy(saved["overrides"])


# ------------------------------------------------------------------ 功能开放节点（ContentOpen / Type=19）
def get_content_open_config() -> dict:
    with _lock:
        return copy.deepcopy(_ensure_loaded()["content_open"])


def save_content_open_config(patch: dict) -> dict:
    with _lock:
        data = copy.deepcopy(_ensure_loaded())
        co = data["content_open"]
        open_set = set(int(x) for x in (co.get("force_open_tickets") or []) if int(x) > 0)
        lock_set = set(int(x) for x in (co.get("force_lock_tickets") or []) if int(x) > 0)

        if "unlock_all_features" in patch:
            co["unlock_all_features"] = bool(patch["unlock_all_features"])
        if isinstance(patch.get("force_open_tickets"), list):
            open_set = {int(x) for x in patch["force_open_tickets"] if int(x) > 0}
            lock_set -= open_set
        if isinstance(patch.get("force_lock_tickets"), list):
            lock_set = {int(x) for x in patch["force_lock_tickets"] if int(x) > 0}
            open_set -= lock_set

        tog_open = int(patch.get("toggle_open") or 0)
        if tog_open > 0:
            if tog_open in open_set:
                open_set.discard(tog_open)
            else:
                open_set.add(tog_open)
                lock_set.discard(tog_open)

        tog_lock = int(patch.get("toggle_lock") or 0)
        if tog_lock > 0:
            if tog_lock in lock_set:
                lock_set.discard(tog_lock)
            else:
                lock_set.add(tog_lock)
                open_set.discard(tog_lock)

        co["force_open_tickets"] = sorted(open_set)
        co["force_lock_tickets"] = sorted(lock_set)
        saved = _save_locked(data)
        return copy.deepcopy(saved["content_open"])
