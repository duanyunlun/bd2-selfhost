# -*- coding: utf-8 -*-
"""GM 调试与作弊状态聚合（支撑 Admin 控制台及 8 个官方调试/作弊接口）。"""
from __future__ import annotations

import os
import threading
import time
from collections import deque

import gamedata
from domain import endgame as eg_dom
from domain import mission_battle as mb_dom
from domain import side_fishing_ib as fish_dom
from domain import side_life as life_dom
from domain import social_life as sl_dom
from store.repos import account_repo

_LOG_LOCK = threading.Lock()
_CLIENT_LOGS: deque[dict] = deque(maxlen=200)


def _should_persist_log_file() -> bool:
    """隔离测试运行临时 DB 时不污染正式日志目录。"""
    db_env = os.environ.get("BD2_STATE_DB", "")
    return not bool(db_env)


def _log_file_path() -> str:
    srv_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(srv_dir, "logs", "client_custom.jsonl")


def record_client_custom_log(account_id: int, log_data: str, *, source: str = "client") -> dict:
    acct = account_repo.get_account_by_id(account_id) or {}
    entry = {
        "ts": int(time.time() * 1000),
        "account_id": int(account_id),
        "owner_index": int(acct.get("owner_index") or 0),
        "source": source,
        "log_data": str(log_data or ""),
    }
    with _LOG_LOCK:
        _CLIENT_LOGS.appendleft(entry)
    if _should_persist_log_file():
        try:
            import json
            p = _log_file_path()
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except Exception:
            pass
    return entry


def list_client_custom_logs(limit: int = 50, *, account_id: int | None = None) -> list[dict]:
    with _LOG_LOCK:
        items = list(_CLIENT_LOGS)
    if account_id is not None and int(account_id) > 0:
        aid = int(account_id)
        items = [x for x in items if int(x.get("account_id") or 0) == aid]
    return items[:max(1, int(limit or 50))]


def clear_client_custom_logs(*, account_id: int | None = None) -> None:
    with _LOG_LOCK:
        if account_id is not None and int(account_id) > 0:
            aid = int(account_id)
            kept = [x for x in _CLIENT_LOGS if int(x.get("account_id") or 0) != aid]
            _CLIENT_LOGS.clear()
            _CLIENT_LOGS.extend(kept)
        else:
            _CLIENT_LOGS.clear()


def _fish_catalog(limit: int = 120) -> list[dict]:
    out: list[dict] = []
    for r in gamedata.fishing_fish_rows()[:limit]:
        fid = int(r.get("Id") or 0)
        if fid <= 0:
            continue
        out.append({
            "Id": fid,
            "Grade": int(r.get("Grade") or 1),
            "MinSize": int(r.get("MinSize") or 10),
            "MaxSize": int(r.get("MaxSize") or 100),
            "Exp": int(r.get("Exp") or 0),
            "PrefabName": str(r.get("PrefabName") or f"Fish_{fid}"),
        })
    return out


def admin_battle_end_test(account_id: int, pack_id: int = 1, battle_result: int = 1) -> dict:
    res = mb_dom.battle_end(account_id, {"PackId": int(pack_id or 1), "BattleResult": int(battle_result or 1)})
    rb = res.get("RewardBundle") or {}
    return {
        "BattleResult": int(res.get("BattleResult") or battle_result or 1),
        "Rank": int(res.get("Rank") or 0),
        "UserLevelExp": int(res.get("UserLevelExp") or 0),
        "RewardItemCount": len(rb.get("ItemInfo") or []),
        "CharCount": len(res.get("CharInfo") or []),
    }


def get_cheat_state(account_id: int) -> dict:
    now = int(time.time() * 1000)
    caf, _ = sl_dom._caf_state(account_id)
    last_rt = int(caf.get("reward_receipt_time") or now)
    accum_mins = max(0, (now - last_rt) // 60_000)

    fish = fish_dom._fish_state(account_id)
    life = life_dom._life_state(account_id)
    places = life.get("places") or {}
    obj_cnt = sum(len((p or {}).get("Object") or []) for p in places.values() if isinstance(p, dict))
    ec = eg_dom._ec_state(account_id)

    return {
        "cafeteria": {
            "level": int(caf.get("level") or 1),
            "reward_receipt_time": last_rt,
            "accumulated_minutes": accum_mins,
            "daily_npc_currency": int(caf.get("daily_npc_currency") or 0),
            "daily_regular_costumes": list(caf.get("daily_regular_costumes") or []),
            "rewarded_daily_regular_count": len(caf.get("rewarded_daily_regular") or []),
            "spawn_time": int(caf.get("spawn_time") or now),
        },
        "fishing": {
            "level": int(fish.get("level") or 1),
            "exp": int(fish.get("exp") or 0),
            "forced_fish_id": int(fish.get("forced_fish_id") or 0),
            "forced_fish_persist": bool(fish.get("forced_fish_persist", False)),
            "active_bite": fish.get("active_bite"),
            "collection_count": len(fish.get("collections") or {}),
            "catalog": _fish_catalog(),
        },
        "life": {
            "chunk_count": len(places),
            "placed_object_count": obj_cnt,
            "regen_at": int(life.get("regen_at") or 0),
        },
        "evil_castle": {
            "last_ping": ec.get("last_ping"),
            "stage_count": len(ec.get("stages") or {}),
        },
        "client_logs": list_client_custom_logs(50, account_id=account_id),
    }
