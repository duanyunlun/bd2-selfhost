# -*- coding: utf-8 -*-
"""GameData 核心表加载、内存缓存与本地化文本基础工具。"""
from __future__ import annotations

import json
import os
import random
import threading


_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


EXPORT_ROOT = os.environ.get("BD2_EXPORT_DIR") or os.path.join(_REPO_ROOT, "analysis", "export")


COMMON_TABLE_DIR = os.path.join(EXPORT_ROOT, "common")


CHAR_NAMES_TSV = os.path.join(
    os.path.expanduser("~"), "AppData", "LocalLow", "Gamfs", "BrownDust II", "bd2_offline", "char_names.tsv"
)


_lock = threading.RLock()


_cache: dict | None = None


_char_names_cache: dict[int, str] | None = None


_base_char_table_cache: list[dict] | None = None


_cooking_cache: dict[int, dict] | None = None


_reward_group_cache: dict[int, dict] | None = None


_talent_skill_cache: dict[tuple[int, int], dict] | None = None


_pack_table_cache: dict[int, dict] | None = None


_common_battle_deck_cache: dict[int, dict] | None = None


_random_box_cache: dict[int, dict] | None = None


_shop_cache: tuple[list[dict], dict[int, list[dict]], dict[tuple[int, int], dict]] | None = None


_sell_item_cache: tuple[dict[int, dict], dict[tuple[int, int], dict]] | None = None


_npc_quiz_cache: dict[tuple[int, int], dict] | None = None


_batch23_caches: dict[str, object] = {}


_pack_field_cache: dict[int, dict] = {}


def _load_jsonl(path: str) -> list[dict]:
    if not os.path.exists(path):
        return []
    rows: list[dict] = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    rows.append(json.loads(line))
    except Exception as e:
        print(f"[gamedata] 读取表失败 {path}: {e}")
    return rows


def _ensure_tables() -> dict:
    global _cache
    if _cache is not None:
        return _cache
    with _lock:
        if _cache is not None:
            return _cache

        names: dict[int, str] = {}
        for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "NameTextTable.jsonl")):
            tid = int(r.get("Id") or 0)
            if tid:
                names[tid] = str(r.get("TextCn") or r.get("TextTw") or r.get("Text") or "")

        char_by_id: dict[int, dict] = {}
        base_by_uid: dict[int, dict] = {}
        for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "CharTable.jsonl")):
            cid = int(r.get("Id") or 0)
            if not cid:
                continue
            char_by_id[cid] = r
            uid = r.get("UniqueCharId")
            if uid is None:
                continue
            uid_i = int(uid)
            gg = int(r.get("Growthgrade") or 999)
            cur = base_by_uid.get(uid_i)
            if cur is None:
                base_by_uid[uid_i] = r
            else:
                cur_gg = int(cur.get("Growthgrade") or 999)
                if (gg, cid) < (cur_gg, int(cur.get("Id") or 0)):
                    base_by_uid[uid_i] = r

        costume_by_id: dict[int, dict] = {}
        playable: list[dict] = []
        for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "CostumeTable.jsonl")):
            coid = int(r.get("Id") or 0)
            if not coid:
                continue
            costume_by_id[coid] = r
            max_lv = int(r.get("MaxLevel") or 0)
            uid = int(r.get("UseUniqueCharId") or 0)
            base_ch = base_by_uid.get(uid)
            if max_lv > 0 and base_ch is not None:
                char_name = names.get(int(base_ch.get("CharNameTextId") or 0), "")
                costume_name = names.get(int(r.get("CostumeNameTextId") or 0), "")
                playable.append({
                    "CostumeId": coid,
                    "CostumeName": costume_name or f"服装 {coid}",
                    "CharId": int(base_ch["Id"]),
                    "UniqueCharId": uid,
                    "CharName": char_name or f"角色 {base_ch['Id']}",
                    "Grade": int(base_ch.get("Grade") or 0),
                    "MaxLevel": max_lv,
                    "DefaultCostumeId": int(base_ch.get("DefaultCostumeId") or 0),
                })

        max_level_by_group: dict[int, int] = {}
        for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "CharLevelTable.jsonl")):
            gid = int(r.get("GroupId") or 0)
            lid = int(r.get("Id") or 0)
            if gid and lid > max_level_by_group.get(gid, 0):
                max_level_by_group[gid] = lid

        playable.sort(key=lambda x: (-x["Grade"], x["UniqueCharId"], x["CostumeId"]))
        _cache = {
            "names": names,
            "char_by_id": char_by_id,
            "base_by_uid": base_by_uid,
            "costume_by_id": costume_by_id,
            "playable": playable,
            "max_level_by_group": max_level_by_group,
        }
        return _cache


def _load_id_map(path: str) -> dict[int, dict]:
    out: dict[int, dict] = {}
    for r in _load_jsonl(path):
        rid = int(r.get("Id") or 0)
        if rid:
            out[rid] = r
    return out


def _cached_table(key: str, loader) -> object:
    v = _batch23_caches.get(key)
    if v is not None:
        return v
    with _lock:
        v = _batch23_caches.get(key)
        if v is None:
            v = loader()
            _batch23_caches[key] = v
        return v


def _load_group_id_map(filename: str) -> dict[tuple[int, int], dict]:
    out: dict[tuple[int, int], dict] = {}
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, filename)):
        gid = int(r.get("GroupId") or 0)
        rid = int(r.get("Id") or 0)
        if gid:
            out[(gid, rid)] = r
    return out


def _load_group_list_map(filename: str) -> dict[int, list[dict]]:
    out: dict[int, list[dict]] = {}
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, filename)):
        gid = int(r.get("GroupId") or 0)
        if gid:
            out.setdefault(gid, []).append(r)
    return out


NON_STACK_REWARD_TYPES = (6, 10, 11)


def normalize_reward_entries(types, ids, counts) -> list[dict]:
    """标准化奖励列表：角色/装备/服装(Type 6/10/11) 数量 0 表示赠送 1 个本体/+0 服装。"""
    ts = list(types or [])
    is_ = list(ids or [])
    cs = list(counts or [])
    out: list[dict] = []
    for idx, t in enumerate(ts):
        rt = int(t or 0)
        if rt <= 0:
            continue
        ri = int(is_[idx] or 0) if idx < len(is_) else 0
        rc = int(cs[idx] or 0) if idx < len(cs) else 0
        if rt in NON_STACK_REWARD_TYPES and rc <= 0:
            rc = 1
        if rc > 0:
            out.append({"Type": rt, "Id": ri, "Count": rc})
    return out


def local_text(text_id: int) -> str:
    tid = int(text_id or 0)
    if tid <= 0:
        return ""
    tbl: dict = _cached_table("local_text", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "LocalTextTable.jsonl")))
    r = tbl.get(tid)
    if not r:
        return ""
    return str(r.get("TextCn") or r.get("TextTw") or r.get("Text") or "")


def name_text(text_id: int) -> str:
    tid = int(text_id or 0)
    if tid <= 0:
        return ""
    return str(_ensure_tables()["names"].get(tid) or "")


def _first_tid(val) -> int:
    if isinstance(val, list):
        return int(val[0] or 0) if val else 0
    return int(val or 0)


def _pick_text(tid: int, *, prefer_name: bool = False) -> str:
    if tid <= 0:
        return ""
    if prefer_name:
        return name_text(tid) or local_text(tid)
    return local_text(tid) or name_text(tid)


def validate_startup() -> dict:
    """启动自检：预热核心只读表并校验初始主角表一致性。"""
    import starter
    starter.validate_starter()
    t = _ensure_tables()
    return {
        "chars": len(t["char_by_id"]),
        "costumes": len(t["costume_by_id"]),
        "playable_costumes": len(t["playable"]),
        "level_groups": len(t["max_level_by_group"]),
    }

