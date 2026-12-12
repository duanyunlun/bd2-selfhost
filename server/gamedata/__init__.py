# -*- coding: utf-8 -*-
"""静态游戏数据层（GameData 只读仓库）。

统一管理所有解包导出表的加载、内存索引与不变量查表：
- CharTable / CostumeTable / CharLevelTable / NameTextTable / char_names.tsv
- 按包表由 packdata 协同提供
"""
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


def char_names_tsv() -> dict[int, str]:
    global _char_names_cache
    if _char_names_cache is not None:
        return _char_names_cache
    out: dict[int, str] = {}
    try:
        with open(CHAR_NAMES_TSV, encoding="utf-8") as f:
            for line in f:
                parts = line.rstrip("\n").split("\t")
                if len(parts) >= 2 and parts[0].isdigit():
                    out.setdefault(int(parts[0]), parts[1])
    except Exception:
        pass
    _char_names_cache = out
    return out


def char_name(char_id: int) -> str:
    row = char_row(char_id)
    if row:
        tid = int(row.get("CharNameTextId") or 0)
        if tid:
            t = _ensure_tables()["names"].get(tid)
            if t:
                return t
    return char_names_tsv().get(int(char_id), str(char_id))


def char_row(char_id: int) -> dict | None:
    return _ensure_tables()["char_by_id"].get(int(char_id))


def is_temp_char(char_id: int) -> bool:
    """CharTable.Type == 1 表示剧情临时同伴，不计入永久名册且随任务 CharGroupId 进退。"""
    row = char_row(char_id)
    return int((row or {}).get("Type") or 0) == 1


def char_grade(char_id: int) -> int:
    row = char_row(char_id)
    return int((row or {}).get("Grade") or 0)


def base_char_for_unique(uid: int) -> dict | None:
    return _ensure_tables()["base_by_uid"].get(int(uid))


def unique_char_id(char_id: int) -> int:
    row = char_row(char_id)
    if row and row.get("UniqueCharId") is not None:
        return int(row["UniqueCharId"])
    return 0


def costume_row(costume_id: int) -> dict | None:
    return _ensure_tables()["costume_by_id"].get(int(costume_id))


def max_level_for_char(char_id: int) -> int:
    tables = _ensure_tables()
    row = tables["char_by_id"].get(int(char_id))
    if row:
        gid = int(row.get("CharGrowthId") or 0)
        mx = tables["max_level_by_group"].get(gid)
        if mx:
            return int(mx)
    return 20


def playable_costumes() -> list[dict]:
    return [dict(r) for r in _ensure_tables()["playable"]]


def base_char_table() -> list[dict]:
    global _base_char_table_cache
    if _base_char_table_cache is not None:
        return [dict(r) for r in _base_char_table_cache]
    tables = _ensure_tables()
    rows = []
    for uid, d in tables["base_by_uid"].items():
        cid = int(d.get("Id") or 0)
        rows.append({
            "Id": cid,
            "UniqueCharId": uid,
            "DefaultCostumeId": d.get("DefaultCostumeId"),
            "Name": char_name(cid),
        })
    rows.sort(key=lambda r: r.get("Id") or 0)
    _base_char_table_cache = rows
    return [dict(r) for r in rows]


def _load_id_map(path: str) -> dict[int, dict]:
    out: dict[int, dict] = {}
    for r in _load_jsonl(path):
        rid = int(r.get("Id") or 0)
        if rid:
            out[rid] = r
    return out


def _cooking_table() -> dict[int, dict]:
    global _cooking_cache
    if _cooking_cache is not None:
        return _cooking_cache
    with _lock:
        if _cooking_cache is None:
            _cooking_cache = _load_id_map(os.path.join(COMMON_TABLE_DIR, "CookingTable.jsonl"))
        return _cooking_cache


def _reward_group_table() -> dict[int, dict]:
    global _reward_group_cache
    if _reward_group_cache is not None:
        return _reward_group_cache
    with _lock:
        if _reward_group_cache is None:
            _reward_group_cache = _load_id_map(os.path.join(COMMON_TABLE_DIR, "RewardGroupTable.jsonl"))
        return _reward_group_cache


def _talent_skill_table() -> dict[tuple[int, int], dict]:
    global _talent_skill_cache
    if _talent_skill_cache is not None:
        return _talent_skill_cache
    with _lock:
        if _talent_skill_cache is None:
            out: dict[tuple[int, int], dict] = {}
            for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "TalentSkillTable.jsonl")):
                gid = int(r.get("GroupId") or 0)
                lid = int(r.get("Id") or 0)
                if gid and lid:
                    out[(gid, lid)] = r
            _talent_skill_cache = out
        return _talent_skill_cache


def _pack_field_tables(pack_id: int) -> dict:
    pid = int(pack_id or 0)
    cached = _pack_field_cache.get(pid)
    if cached is not None:
        return cached
    with _lock:
        cached = _pack_field_cache.get(pid)
        if cached is not None:
            return cached
        pdir = os.path.join(EXPORT_ROOT, f"pack{pid}")
        data = {
            "reward_obj": _load_id_map(os.path.join(pdir, "FieldRewardObjectTable.jsonl")),
            "reward_group": _load_id_map(os.path.join(pdir, "FieldRewardObjectGroupTable.jsonl")),
            "research_obj": _load_id_map(os.path.join(pdir, "FieldResearchObjectTable.jsonl")),
            "quest_obj": _load_id_map(os.path.join(pdir, "FieldQuestObjectTable.jsonl")),
            "battle_deck": _load_id_map(os.path.join(pdir, "BattleDeckTable.jsonl")),
            "field_monster": _load_id_map(os.path.join(pdir, "FieldMonsterTable.jsonl")),
            "hunting_ground": _load_id_map(os.path.join(pdir, "HuntingGroundTable.jsonl")),
        }
        _pack_field_cache[pid] = data
        return data


def _pack_table() -> dict[int, dict]:
    global _pack_table_cache
    if _pack_table_cache is not None:
        return _pack_table_cache
    with _lock:
        if _pack_table_cache is None:
            _pack_table_cache = _load_id_map(os.path.join(COMMON_TABLE_DIR, "PackTable.jsonl"))
        return _pack_table_cache


def pack_row(pack_id: int) -> dict | None:
    return _pack_table().get(int(pack_id or 0))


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


def pack_buy_rewards(pack_id: int) -> list[dict]:
    """查询 PackTable 的 BuyRewardType / BuyRewardId / BuyRewardCount（含 +0 服装/角色/装备）。"""
    row = pack_row(pack_id)
    if not row:
        return []
    return normalize_reward_entries(row.get("BuyRewardType"), row.get("BuyRewardId"), row.get("BuyRewardCount"))


def pack_main_quest_rewards(pack_id: int) -> list[dict]:
    """查询 PackTable 主线通关大奖励 MainQuestReward*。"""
    row = pack_row(pack_id)
    if not row:
        return []
    return normalize_reward_entries(
        row.get("MainQuestRewardType"), row.get("MainQuestRewardId"), row.get("MainQuestRewardCount")
    )


def field_quest_object_rewards(pack_id: int, obj_id: int) -> list[dict]:
    """查询指定卡带 FieldQuestObjectTable 的交互物件奖励。"""
    row = _pack_field_tables(pack_id)["quest_obj"].get(int(obj_id or 0))
    if not row:
        return []
    rt = int(row.get("RewardType") or 0)
    rc = int(row.get("RewardCount") or 0)
    if rt in NON_STACK_REWARD_TYPES and rc <= 0:
        rc = 1
    if rt > 0 and rc > 0:
        return [{"Type": rt, "Id": int(row.get("RewardId") or 0), "Count": rc}]
    return []


def _common_battle_deck_table() -> dict[int, dict]:
    global _common_battle_deck_cache
    if _common_battle_deck_cache is not None:
        return _common_battle_deck_cache
    with _lock:
        if _common_battle_deck_cache is None:
            _common_battle_deck_cache = _load_id_map(os.path.join(COMMON_TABLE_DIR, "BattleDeckTable.jsonl"))
        return _common_battle_deck_cache


def battle_deck_row(pack_id: int, deck_id: int) -> dict | None:
    did = int(deck_id or 0)
    if not did:
        return None
    if int(pack_id or 0) > 0:
        row = _pack_field_tables(pack_id)["battle_deck"].get(did)
        if row:
            return row
    return _common_battle_deck_table().get(did)


def battle_deck_rewards(pack_id: int, deck_id: int) -> tuple[list[dict], int]:
    """查询 BattleDeckTable 的通关掉落 [{Type, Id, Count}] 与账号经验 Exp。"""
    row = battle_deck_row(pack_id, deck_id)
    if not row:
        return ([], 0)
    entries = normalize_reward_entries(row.get("RewardType"), row.get("RewardId"), row.get("RewardCount"))
    return (entries, max(0, int(row.get("Exp") or 0)))


def field_monster_deck_id(pack_id: int, monster_id: int) -> int:
    row = _pack_field_tables(pack_id)["field_monster"].get(int(monster_id or 0))
    if not row:
        return 0
    decks = row.get("BattleDeckId")
    if isinstance(decks, list) and decks:
        return int(decks[0] or 0)
    return int(decks or 0) if decks else 0


def _random_box_table() -> dict[int, dict]:
    global _random_box_cache
    if _random_box_cache is not None:
        return _random_box_cache
    with _lock:
        if _random_box_cache is None:
            _random_box_cache = _load_id_map(os.path.join(COMMON_TABLE_DIR, "RandomBoxTable.jsonl"))
        return _random_box_cache


def random_box_row(box_id: int) -> dict | None:
    return _random_box_table().get(int(box_id or 0))


def is_direct_random_box(box_id: int) -> bool:
    """判断 RandomBox 是否作为实物道具进入背包（带图标/DropType=1/StackCount>0/自选箱），否则开奖直发内容。"""
    box = random_box_row(box_id)
    if not box:
        return True
    rg = reward_group(int(box.get("RewardGroupId") or 0))
    return (
        int(box.get("DropType") or 0) == 1
        or int(box.get("StackCount") or 0) > 0
        or bool(box.get("IconSpriteName"))
        or int((rg or {}).get("DropType") or 0) == 2
    )


def open_random_box(box_id: int, use_count: int = 1, select_value: int = 0, *, _depth: int = 0) -> list[dict]:
    """按 RandomBoxTable -> RewardGroupTable 开启随机箱/自选箱，返回合并后 [{Type, Id, Count}]。"""
    box = random_box_row(box_id)
    if not box:
        return []
    rg_id = int(box.get("RewardGroupId") or 0)
    rg = reward_group(rg_id) if rg_id > 0 else None
    if not rg:
        return []
    cnt = max(1, int(use_count or 1))
    if int(rg.get("DropType") or 0) == 2:
        types = rg.get("ItemType") or []
        ids = rg.get("ItemId") or []
        counts = rg.get("ItemCount") or []
        n = min(len(types), len(ids), len(counts))
        if n <= 0:
            return []
        sel = int(select_value or 0)
        if 0 <= sel < n:
            idx = sel
        elif sel in ids[:n]:
            idx = list(ids[:n]).index(sel)
        else:
            idx = 0
        raw_c = int(counts[idx] or 0)
        t = int(types[idx] or 0)
        if t in (6, 10, 11) and raw_c <= 0:
            raw_c = 1
        iid, c = int(ids[idx] or 0), raw_c * cnt
        if t <= 0 or c <= 0:
            return []
        if t == 9 and _depth < 8 and random_box_row(iid) is not None and not is_direct_random_box(iid):
            return open_random_box(iid, c, _depth=_depth + 1)
        return [{"Type": t, "Id": iid, "Count": c}]
    merged: dict[tuple[int, int], int] = {}
    for _ in range(cnt):
        for e in roll_reward_group(rg_id, _depth=_depth):
            key = (int(e["Type"]), int(e["Id"]))
            merged[key] = merged.get(key, 0) + int(e["Count"])
    return [{"Type": t, "Id": i, "Count": c} for (t, i), c in merged.items() if c > 0]


def _shop_tables() -> tuple[list[dict], dict[int, list[dict]], dict[tuple[int, int], dict]]:
    global _shop_cache
    if _shop_cache is not None:
        return _shop_cache
    with _lock:
        if _shop_cache is None:
            shops = sorted(
                [r for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "ShopTable.jsonl")) if r.get("Id")],
                key=lambda d: int(d["Id"]),
            )
            by_shop: dict[int, list[dict]] = {}
            by_key: dict[tuple[int, int], dict] = {}
            for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "ProductTable.jsonl")):
                gid = int(r.get("GroupId") or 0)
                pid = int(r.get("Id") or 0)
                if gid and pid:
                    by_shop.setdefault(gid, []).append(r)
                    by_key[(gid, pid)] = r
            for gid in by_shop:
                by_shop[gid].sort(key=lambda d: int(d["Id"]))
            _shop_cache = (shops, by_shop, by_key)
        return _shop_cache


def list_shops() -> list[dict]:
    return [dict(r) for r in _shop_tables()[0]]


def shop_products(shop_id: int) -> list[dict]:
    return [dict(r) for r in _shop_tables()[1].get(int(shop_id or 0), [])]


def product_row(shop_id: int, product_id: int) -> dict | None:
    return _shop_tables()[2].get((int(shop_id or 0), int(product_id or 0)))


def _load_cash_product_map() -> tuple[dict[tuple[int, int, int], dict], dict[tuple[int, int], dict]]:
    exact: dict[tuple[int, int, int], dict] = {}
    fallback: dict[tuple[int, int], dict] = {}
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "CashProductTable.jsonl")):
        gid = int(r.get("GroupId") or 0)
        pid = int(r.get("Id") or 0)
        sg = int(r.get("SaleGroup") or 0)
        if gid and pid:
            exact[(gid, pid, sg)] = r
            fallback.setdefault((gid, pid), r)
    return exact, fallback


def cash_product_row(group_id: int, product_id: int, sale_group: int = 0) -> dict | None:
    """Lookup CashProductTable row by (GroupId, Id, SaleGroup) with (GroupId, Id) fallback."""
    exact, fallback = _cached_table("cash_product", _load_cash_product_map)
    gid, pid, sg = int(group_id or 0), int(product_id or 0), int(sale_group or 0)
    return exact.get((gid, pid, sg)) or exact.get((gid, pid, 0)) or fallback.get((gid, pid))


def _sell_item_tables() -> tuple[dict[int, dict], dict[tuple[int, int], dict]]:
    global _sell_item_cache
    if _sell_item_cache is not None:
        return _sell_item_cache
    with _lock:
        if _sell_item_cache is None:
            by_id: dict[int, dict] = {}
            by_type_id: dict[tuple[int, int], dict] = {}
            for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "SellItemTable.jsonl")):
                sid = int(r.get("Id") or 0)
                if sid:
                    by_id[sid] = r
                et = int(r.get("ElementType") or 0)
                eid = int(r.get("ElementId") or 0)
                if et and (et, eid) not in by_type_id:
                    by_type_id[(et, eid)] = r
            _sell_item_cache = (by_id, by_type_id)
        return _sell_item_cache


def sell_item_row(sell_id: int = 0, item_type: int = 0, item_id: int = 0) -> dict | None:
    by_id, by_ti = _sell_item_tables()
    if int(sell_id or 0) > 0 and int(sell_id) in by_id:
        return by_id[int(sell_id)]
    if int(item_type or 0) > 0:
        return by_ti.get((int(item_type), int(item_id or 0)))
    return None


def _npc_quiz_table() -> dict[tuple[int, int], dict]:
    global _npc_quiz_cache
    if _npc_quiz_cache is not None:
        return _npc_quiz_cache
    with _lock:
        if _npc_quiz_cache is None:
            out: dict[tuple[int, int], dict] = {}
            for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "NpcQuizTable.jsonl")):
                gid = int(r.get("GroupId") or 0)
                qid = int(r.get("Id") or 0)
                if gid and qid:
                    out[(gid, qid)] = r
            _npc_quiz_cache = out
        return _npc_quiz_cache


def npc_quiz_rewards(group_id: int, quiz_id: int) -> list[dict]:
    row = _npc_quiz_table().get((int(group_id or 0), int(quiz_id or 0)))
    if not row:
        return []
    return normalize_reward_entries(row.get("RewardType"), row.get("RewardId"), row.get("RewardCount"))


def cooking_row(recipe_id: int) -> dict | None:
    return _cooking_table().get(int(recipe_id or 0))


def reward_group(group_id: int) -> dict | None:
    return _reward_group_table().get(int(group_id or 0))


def roll_reward_group(group_id: int, *, _depth: int = 0) -> list[dict]:
    """按 RewardGroupTable.DropType / DropCount / Ratio 抽取物品，并自动展开非直发子箱。"""
    row = reward_group(group_id)
    if not row:
        return []
    types = row.get("ItemType") or []
    ids = row.get("ItemId") or []
    counts = row.get("ItemCount") or []
    ratios = row.get("Ratio") or []
    n = min(len(types), len(ids), len(counts))
    if n <= 0:
        return []
    drop_type = int(row.get("DropType") or 0)
    drop_count = max(1, int(row.get("DropCount") or 1))
    picked: list[int] = []
    if drop_type == 1:
        raw_ratios = [max(0, int(ratios[i])) if i < len(ratios) else 100 for i in range(n)]
        max_r = max(raw_ratios, default=0)
        for _ in range(drop_count):
            if max_r <= 1:
                picked.extend(range(n))
            else:
                round_picks = [
                    i for i in range(n)
                    if raw_ratios[i] >= 100 or random.randint(1, 100) <= raw_ratios[i]
                ]
                if not round_picks:
                    best_i = max(range(n), key=lambda i: raw_ratios[i])
                    round_picks = [best_i]
                picked.extend(round_picks)
    else:
        weights = [max(0, int(ratios[i])) for i in range(n)] if len(ratios) >= n else []
        if not weights or sum(weights) <= 0:
            weights = [1] * n
        picked = random.choices(range(n), weights=weights, k=drop_count)

    merged: dict[tuple[int, int], int] = {}
    for idx in picked:
        t = int(types[idx] or 0)
        iid = int(ids[idx] or 0)
        cnt = int(counts[idx] or 0)
        if t in (6, 10, 11) and cnt <= 0:
            cnt = 1
        if t <= 0 or cnt <= 0:
            continue
        if t == 9 and _depth < 8 and random_box_row(iid) is not None and not is_direct_random_box(iid):
            for sub in open_random_box(iid, cnt, _depth=_depth + 1):
                skey = (int(sub["Type"]), int(sub["Id"]))
                merged[skey] = merged.get(skey, 0) + int(sub["Count"])
        else:
            key = (t, iid)
            merged[key] = merged.get(key, 0) + cnt
    return [{"Type": t, "Id": iid, "Count": c} for (t, iid), c in merged.items() if c > 0]


def field_object_rewards(pack_id: int, field_object_id: int, field_object_group_id: int = 0) -> list[dict]:
    """查询 FieldRewardObjectTable -> FieldRewardObjectGroupTable -> RewardGroupTable。"""
    tables = _pack_field_tables(pack_id)
    gid = int(field_object_group_id or 0)
    oid = int(field_object_id or 0)
    if gid <= 0 and oid > 0:
        obj = tables["reward_obj"].get(oid)
        if obj:
            gid = int(obj.get("FieldObjectGroupId") or 0)
    if gid > 0:
        grp = tables["reward_group"].get(gid)
        if grp:
            rg_id = int(grp.get("RewardGroupId") or 0)
            if rg_id > 0:
                return roll_reward_group(rg_id)
    if oid > 0:
        qobj = tables["quest_obj"].get(oid)
        if qobj:
            rt = int(qobj.get("RewardType") or 0)
            rc = int(qobj.get("RewardCount") or 0)
            if rt in NON_STACK_REWARD_TYPES and rc <= 0:
                rc = 1
            if rt > 0 and rc > 0:
                return [{"Type": rt, "Id": int(qobj.get("RewardId") or 0), "Count": rc}]
    return []


def field_research_rewards(pack_id: int, object_id: int) -> list[dict]:
    """查询 FieldResearchObjectTable 的调查奖励。"""
    row = _pack_field_tables(pack_id)["research_obj"].get(int(object_id or 0))
    if not row:
        return []
    rt = int(row.get("RewardType") or 0)
    rc = int(row.get("RewardCount") or 0)
    if rt in NON_STACK_REWARD_TYPES and rc <= 0:
        rc = 1
    if rt > 0 and rc > 0:
        return [{"Type": rt, "Id": int(row.get("RewardId") or 0), "Count": rc}]
    return []


def talent_skill_catalyst(group_id: int, talent_level: int = 1) -> tuple[int, int]:
    """返回 (CatalystValue, GetExp)，按 TalentSkillTable 查询。"""
    ts = _talent_skill_table()
    lv = max(1, int(talent_level or 1))
    row = ts.get((int(group_id or 705), lv)) or ts.get((705, lv)) or ts.get((705, 1))
    if not row:
        return (1, 1)
    return (max(0, int(row.get("CatalystValue") or 0)), max(0, int(row.get("GetExp") or 0)))


def cooking_talent_group_for_char(char_id: int) -> int:
    row = char_row(char_id)
    if row and row.get("TalentId") is not None:
        return int(row["TalentId"])
    return 705


# ------------------------------------------------------------------ Batch 2/3 静态表按需索引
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


def alchemy_row(alchemy_id: int) -> dict | None:
    tbl: dict = _cached_table("alchemy", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "AlchemyTable.jsonl")))
    return tbl.get(int(alchemy_id or 0))


def talent_row(talent_id: int) -> dict | None:
    tbl: dict = _cached_table("talent", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "TalentTable.jsonl")))
    return tbl.get(int(talent_id or 0))


def talent_growth_row(group_id: int, level: int) -> dict | None:
    tbl: dict = _cached_table("talent_growth", lambda: _load_group_id_map("TalentGrowthTable.jsonl"))
    return tbl.get((int(group_id or 0), int(level or 1)))


def equip_row(equip_id: int) -> dict | None:
    tbl: dict = _cached_table("equip", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "EquipmentTable.jsonl")))
    return tbl.get(int(equip_id or 0))


def equip_making_row(making_id: int) -> dict | None:
    tbl: dict = _cached_table("equip_making", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "EquipmentMakingTable.jsonl")))
    return tbl.get(int(making_id or 0))


def equip_grade_row(grade_id: int) -> dict | None:
    tbl: dict = _cached_table("equip_grade", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "EquipmentGradeTable.jsonl")))
    return tbl.get(int(grade_id or 0))


def equip_growth_row(group_id: int, level: int) -> dict | None:
    tbl: dict = _cached_table("equip_growth", lambda: _load_group_id_map("EquipmentGrowthTable.jsonl"))
    return tbl.get((int(group_id or 0), int(level or 0)))


def roll_equip_option(group_id: int) -> dict | None:
    gid = int(group_id or 0)
    if gid <= 0:
        return None
    tbl: dict = _cached_table("equip_opt", lambda: _load_group_list_map("EquipmentOptionTable.jsonl"))
    rows = tbl.get(gid) or []
    if not rows:
        return None
    weights = [max(0, int(r.get("GetRatio") or 0)) for r in rows]
    if sum(weights) <= 0:
        weights = [1] * len(rows)
    picked = random.choices(rows, weights=weights, k=1)[0]
    return {"GroupId": gid, "Id": int(picked["Id"])}


def roll_equip_ranks(rank_group_id: int, count: int = 3) -> list[int]:
    gid = int(rank_group_id or 0)
    tbl: dict = _cached_table("equip_rank", lambda: _load_group_id_map("EquipmentRankTable.jsonl"))
    out: list[int] = []
    for slot in range(1, max(1, count) + 1):
        row = tbl.get((gid, slot)) or tbl.get((gid, 1))
        vals = list((row or {}).get("RankValue") or [])
        max_rank = len(vals) if vals else 4
        ratios = [max(0.0, float(x or 0.0)) for x in ((row or {}).get("RankRatio") or [])]
        indices = list(range(1, max_rank + 1))
        if len(ratios) == max_rank and sum(ratios) > 0:
            out.append(int(random.choices(indices, weights=ratios, k=1)[0]))
        else:
            out.append(random.randint(1, max_rank))
    return out


def normalize_equip_ranks(ranks: list | None, rank_group_id: int = 0,
                          sub_opt_count: int | None = None) -> list[int]:
    """Normalize BaseInfo.Rank entries into valid 1-based rank indices (1..4, 0=locked).

    Unity ``EquipRankGradeIcon`` indexes ``BaseInfo.SubOption[i]`` whenever
    ``BaseInfo.Rank[i] > 0``. When ``sub_opt_count`` is provided, slots at or
    beyond ``sub_opt_count`` are zeroed so the client never hits an out-of-range
    ``RepeatedField`` exception.
    """
    raw = list(ranks or [])
    if not raw:
        raw = [0, 0, 0]
    while len(raw) < 3:
        raw.append(0)
    gid = int(rank_group_id or 0)
    tbl: dict = _cached_table("equip_rank", lambda: _load_group_id_map("EquipmentRankTable.jsonl"))
    out: list[int] = []
    for slot_idx, val in enumerate(raw, start=1):
        r = int(val or 0)
        row = tbl.get((gid, slot_idx)) or tbl.get((gid, 1)) if gid > 0 else None
        vals = [int(x or 0) for x in ((row or {}).get("RankValue") or [])]
        max_rank = len(vals) if vals else 4
        if sub_opt_count is not None and (slot_idx - 1) >= int(sub_opt_count):
            out.append(0)
            continue
        if 0 <= r <= max_rank:
            norm = r
        elif vals and r in vals:
            norm = vals.index(r) + 1
        elif r < 0:
            norm = 0
        else:
            norm = max_rank
        if sub_opt_count is not None and (slot_idx - 1) < int(sub_opt_count) and norm <= 0:
            norm = 1
        out.append(norm)
    return out


def equip_rank_score(rank_group_id: int, ranks: list[int]) -> int:
    """Compute EquipmentRankTable score sum from 1-based rank indices."""
    gid = int(rank_group_id or 0)
    tbl: dict = _cached_table("equip_rank", lambda: _load_group_id_map("EquipmentRankTable.jsonl"))
    total = 0
    for slot_idx, raw_r in enumerate(ranks or [], start=1):
        r = int(raw_r or 0)
        if r <= 0:
            continue
        row = tbl.get((gid, slot_idx)) or tbl.get((gid, 1)) if gid > 0 else None
        vals = [int(x or 0) for x in ((row or {}).get("RankValue") or [])]
        if vals and 1 <= r <= len(vals):
            total += vals[r - 1]
        else:
            total += r
    return total


def default_private_option(equip_id: int) -> dict:
    """Resolve an equip's PrivateUniqueOptionGroupId into PrivateOption {GroupId, Id}."""
    row = equip_row(int(equip_id or 0)) or {}
    pg = row.get("PrivateUniqueOptionGroupId") or []
    if pg:
        opt = roll_equip_option(int(pg[0] or 0))
        if isinstance(opt, dict) and int(opt.get("GroupId") or 0) > 0 and int(opt.get("Id") or 0) > 0:
            return {"GroupId": int(opt["GroupId"]), "Id": int(opt["Id"])}
    return {"GroupId": 0, "Id": 0}


def ensure_equip_base(base: dict | None, equip_id: int = 0) -> dict:
    """Normalize EquipBaseInfo and guarantee a non-None PrivateOption dict."""
    out = dict(base or {})
    eid = int(out.get("Id") or equip_id or 0)
    out["Id"] = eid
    out["Level"] = int(out.get("Level") or 0)
    out["MainOption"] = list(out.get("MainOption") or [])
    out["SubOption"] = list(out.get("SubOption") or [])
    out["Rank"] = list(out.get("Rank") or [0, 0, 0])
    priv = out.get("PrivateOption")
    row = equip_row(eid) or {}
    has_pg = bool(row.get("PrivateUniqueOptionGroupId"))
    if not isinstance(priv, dict) or (
        has_pg and (int(priv.get("GroupId") or 0) <= 0 or int(priv.get("Id") or 0) <= 0)
    ):
        out["PrivateOption"] = default_private_option(eid)
    else:
        out["PrivateOption"] = {
            "GroupId": int(priv.get("GroupId") or 0),
            "Id": int(priv.get("Id") or 0),
        }
    return out


def build_new_equip_base(equip_id: int) -> dict:
    row = equip_row(equip_id) or {}
    mains: list[dict] = []
    for gid in (row.get("MainOptionGroupId") or []):
        opt = roll_equip_option(int(gid or 0))
        if opt:
            mains.append(opt)
    return {
        "Id": int(equip_id),
        "Level": 0,
        "MainOption": mains,
        "SubOption": [],
        "PrivateOption": default_private_option(int(equip_id)),
        "Rank": [0, 0, 0],
    }


def char_level_need_exp(group_id: int, level: int) -> int:
    tbl: dict = _cached_table("char_level", lambda: _load_group_id_map("CharLevelTable.jsonl"))
    row = tbl.get((int(group_id or 0), int(level or 1)))
    return max(0, int((row or {}).get("LevelupExp") or 0))


def char_growth_row(growth_id: int) -> dict | None:
    tbl: dict = _cached_table("char_growth", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "CharGrowthTable.jsonl")))
    return tbl.get(int(growth_id or 0))


def char_awake_row(awake_id: int) -> dict | None:
    tbl: dict = _cached_table("char_awake", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "CharAwakeTable.jsonl")))
    return tbl.get(int(awake_id or 0))


def costume_node_row(group_id: int, node_id: int) -> dict | None:
    tbl: dict = _cached_table("costume_node", lambda: _load_group_id_map("CostumeNodeTable.jsonl"))
    return tbl.get((int(group_id or 0), int(node_id or 0)))


def resource_row(item_id: int) -> dict | None:
    """查询 ResourceTable.jsonl 原始行。"""
    tbl: dict = _cached_table("resource", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "ResourceTable.jsonl")))
    r = tbl.get(int(item_id or 0))
    return dict(r) if r else None


def costume_select_row(select_id: int) -> dict | None:
    """查询 CostumeSelectTable.jsonl（服装自选券 MagicValue -> CostumeRewardGroupId）。"""
    tbl: dict = _cached_table("costume_select", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "CostumeSelectTable.jsonl")))
    r = tbl.get(int(select_id or 0))
    return dict(r) if r else None


def costume_mileage_reward(costume_id: int) -> tuple[int, int]:
    """查询服装满破溢出转化为金线（MileageItemType, MileageItemCount）。"""
    def _build():
        out: dict[int, dict] = {}
        for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "CostumeGrowthTable.jsonl")):
            gid = int(r.get("GroupId") or 0)
            if gid > 0 and (gid not in out or int(r.get("MileageItemCount") or 0) > 0):
                out[gid] = r
        return out

    cid = int(costume_id or 0)
    co_row = costume_row(cid) or {}
    gid = int(co_row.get("GrowthGroupId") or cid)
    mp: dict = _cached_table("costume_growth", _build)
    grow = mp.get(gid) or mp.get(cid)
    if grow and int(grow.get("MileageItemCount") or 0) > 0:
        return (int(grow.get("MileageItemType") or 20), int(grow["MileageItemCount"]))
    uid = int(co_row.get("UseUniqueCharId") or 0)
    base_ch = base_char_for_unique(uid) if uid else None
    grade = int((base_ch or {}).get("Grade") or 5)
    if grade >= 5:
        return (20, 300)
    if grade == 4:
        return (20, 20)
    return (20, 2)


def equip_mileage_config() -> dict:
    """读取 EquipmentMileageTable.jsonl 首行配置。"""
    rows: list = _cached_table("equip_mileage_cfg", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "EquipmentMileageTable.jsonl")))
    if rows:
        return dict(rows[0])
    return {"UseItemType": 8, "UseItemId": 10, "UseItemCount": 1000, "MileageItemType": 68, "MileageItemCount": 1}


def resource_exp_value(item_id: int) -> int:
    row = resource_row(item_id) or {}
    return max(0, int(row.get("MagicValue") or 0))


def food_row(food_id: int) -> dict | None:
    tbl: dict = _cached_table("food", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "FoodTable.jsonl")))
    return tbl.get(int(food_id or 0))


def mission_row(group_id: int, mission_id: int) -> dict | None:
    tbl: dict = _cached_table("mission", lambda: _load_group_id_map("MissionTable.jsonl"))
    return tbl.get((int(group_id or 0), int(mission_id or 0)))


def missions_by_group(group_id: int) -> list[dict]:
    def _build():
        by_grp: dict[int, list[dict]] = {}
        for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "MissionTable.jsonl")):
            gid = int(r.get("GroupId") or 0)
            if gid > 0:
                by_grp.setdefault(gid, []).append(r)
        return by_grp
    mp: dict = _cached_table("mission_by_group", _build)
    return [dict(r) for r in mp.get(int(group_id or 0), [])]


def mission_section_reward_row(section_id: int) -> dict | None:
    tbl: dict = _cached_table("mission_section", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "MissionSectionRewardTable.jsonl")))
    return tbl.get(int(section_id or 0))


def list_mission_section_rewards() -> list[dict]:
    tbl: dict = _cached_table("mission_section", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "MissionSectionRewardTable.jsonl")))
    return [dict(tbl[k]) for k in sorted(tbl)]


def achievement_row(group_id: int, ach_id: int) -> dict | None:
    tbl: dict = _cached_table("achievement", lambda: _load_group_id_map("AchievementTable.jsonl"))
    return tbl.get((int(group_id or 0), int(ach_id or 0)))


def achievement_level_row(level_id: int) -> dict | None:
    tbl: dict = _cached_table("ach_level", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "AchievementLevelTable.jsonl")))
    return tbl.get(int(level_id or 0))


def pass_row(pass_id: int) -> dict | None:
    tbl: dict = _cached_table("pass", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "PassTable.jsonl")))
    return tbl.get(int(pass_id or 0))


def pass_level_row(level_group_id: int, level_id: int) -> dict | None:
    tbl: dict = _cached_table("pass_level", lambda: _load_group_id_map("PassLevelTable.jsonl"))
    return tbl.get((int(level_group_id or 0), int(level_id or 0)))


def pass_levels(level_group_id: int) -> list[dict]:
    tbl: dict = _cached_table("pass_level_list", lambda: _load_group_list_map("PassLevelTable.jsonl"))
    return sorted([dict(r) for r in tbl.get(int(level_group_id or 0), [])], key=lambda d: int(d.get("Id") or 0))


def hunt_dispatch_row(group_id: int, dispatch_id: int) -> dict | None:
    tbl: dict = _cached_table("hunt_dispatch", lambda: _load_group_id_map("HuntDispatchTable.jsonl"))
    return tbl.get((int(group_id or 0), int(dispatch_id or 0)))


def hunting_ground_for_dispatch(pack_id: int, difficulty: int = 0) -> dict | None:
    rows = list(_pack_field_tables(pack_id)["hunting_ground"].values())
    if not rows:
        return None
    for r in rows:
        if int(r.get("Difficulty") or 0) == int(difficulty or 0):
            return r
    return rows[0]


def dispatch_row(dispatch_id: int) -> dict | None:
    tbl: dict = _cached_table("dispatch", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "DispatchTable.jsonl")))
    return tbl.get(int(dispatch_id or 0))


def char_group_rows(group_id: int) -> list[dict]:
    """按 GroupId 返回 CharGroupTable 记录（按 Id 升序）。"""
    gid = int(group_id or 0)
    if gid <= 0:
        return []
    tbl: dict = _cached_table("char_group", lambda: _load_group_list_map("CharGroupTable.jsonl"))
    return sorted([dict(r) for r in tbl.get(gid, [])], key=lambda d: int(d.get("Id") or 0))


# ------------------------------------------------------------------ 文本、抽卡、招募、活动与通行证只读查表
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


def gacha_group_rows() -> list[dict]:
    tbl: dict = _cached_table("gacha_group", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "GachaGroupTable.jsonl")))
    return [dict(tbl[k]) for k in sorted(tbl)]


def gacha_group_row(group_id: int) -> dict | None:
    tbl: dict = _cached_table("gacha_group", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "GachaGroupTable.jsonl")))
    r = tbl.get(int(group_id or 0))
    return dict(r) if r else None


def gacha_table_row(gacha_id: int) -> dict | None:
    tbl: dict = _cached_table("gacha_table", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "GachaTable.jsonl")))
    r = tbl.get(int(gacha_id or 0))
    return dict(r) if r else None


def gacha_fixed_row(fixed_id: int) -> dict | None:
    tbl: dict = _cached_table("gacha_fixed", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "GachaFixedTable.jsonl")))
    r = tbl.get(int(fixed_id or 0))
    return dict(r) if r else None


def gacha_group_by_gacha_id(gacha_id: int) -> dict | None:
    gid_i = int(gacha_id or 0)
    if gid_i <= 0:
        return None
    def _build():
        by_gacha: dict[int, dict] = {}
        for row in gacha_group_rows():
            for fk in ("OneTimeGachaId", "TenTimeGachaId"):
                v = int(row.get(fk) or 0)
                if v:
                    by_gacha[v] = row
        return by_gacha
    idx: dict = _cached_table("gacha_by_tid", _build)
    r = idx.get(gid_i)
    return dict(r) if r else None


def gacha_costume_pools() -> dict[int, list[int]]:
    def _build():
        pools: dict[int, list[int]] = {5: [], 4: [], 3: []}
        for c in playable_costumes():
            g = int(c.get("Grade") or 0)
            cid = int(c.get("CostumeId") or 0)
            row = costume_row(cid) or {}
            uid = int(row.get("UseUniqueCharId") or 0)
            if cid and g in pools and uid > 0 and base_char_for_unique(uid) is not None:
                pools[g].append(cid)
        return pools
    cached: dict = _cached_table("gacha_costume_pools", _build)
    return {k: list(v) for k, v in cached.items()}


def gacha_equip_pools() -> dict[int, list[int]]:
    def _build():
        pools: dict[int, list[int]] = {4: [], 3: [], 2: [], 1: []}
        tbl: dict = _cached_table("equip", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "EquipmentTable.jsonl")))
        pic_ids: set[int] = set()
        for pr in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "EquipmentPictorialBookTable.jsonl")):
            peid = pr.get("EquipmentId")
            if isinstance(peid, list):
                pic_ids.update(int(x) for x in peid if x)
            elif peid:
                pic_ids.add(int(peid))
        for eid, row in tbl.items():
            eid_i = int(eid)
            puid = int(row.get("PrivateUniqueCharId") or 0)
            quality = int(row.get("QualityType") or 0)
            g = int(row.get("Grade") or 0)
            if (
                eid_i in pic_ids
                and puid > 0
                and quality == 3
                and g in pools
                and base_char_for_unique(puid) is not None
            ):
                pools[g].append(eid_i)
        for g in pools:
            pools[g].sort()
        return pools
    cached: dict = _cached_table("gacha_equip_pools", _build)
    return {k: list(v) for k, v in cached.items()}


def gacha_catalog() -> list[dict]:
    def _build():
        names = _ensure_tables()["names"]
        costumes = _ensure_tables()["costume_by_id"]
        playable_map = {int(c["CostumeId"]): c for c in playable_costumes()}
        eq_tbl: dict = _cached_table("equip", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "EquipmentTable.jsonl")))
        out: list[dict] = []
        for row in gacha_group_rows():
            gid = int(row.get("Id") or 0)
            gtype = int(row.get("GachaType") or 0)
            pickup = int(row.get("PickUpItemId") or 0)
            pickup_name = ""
            if pickup:
                if gtype == 2 or pickup in eq_tbl:
                    eq = eq_tbl.get(pickup) or {}
                    pickup_name = str(names.get(int(eq.get("ItemNameTextId") or 0)) or f"专武 {pickup}")
                else:
                    pc = playable_map.get(pickup)
                    if pc:
                        pickup_name = f"{pc['CharName']} · {pc['CostumeName']}"
                    elif pickup in costumes:
                        co = costumes[pickup]
                        pickup_name = str(names.get(int(co.get("CostumeNameTextId") or 0)) or f"服装 {pickup}")
                    else:
                        pickup_name = f"服装 {pickup}"
            raw_title = local_text(int(row.get("GachaNameTextId") or 0))
            kind_label = "专武池" if gtype == 2 else ("服装池" if gtype == 1 else "特殊池")
            category = "equip" if gtype == 2 else ("costume" if gtype == 1 else "special")
            title = raw_title or (f"{pickup_name} ({kind_label})" if pickup_name else f"卡池 #{gid} ({kind_label})")
            out.append({
                "GroupId": gid,
                "GachaType": gtype,
                "GachaSubType": int(row.get("GachaSubType") or 0),
                "Category": category,
                "PickUpItemId": pickup,
                "PickUpName": pickup_name,
                "Title": title,
                "OneTimeGachaId": int(row.get("OneTimeGachaId") or 0),
                "TenTimeGachaId": int(row.get("TenTimeGachaId") or 0),
                "FixedId": int(row.get("FixedId") or 0),
                "PickUpExchangeCost": int(row.get("PickUpExchangeCost") or 200),
                "EndGetItemType": int(row.get("EndGetItemType") or 22),
                "SelectCount": int(row.get("SelectCount") or 0),
                "PointCount": int(row.get("PointCount") or 1),
                "SortId": int(row.get("SortId") or 9999),
            })
        out.sort(key=lambda d: (d["SortId"], d["GroupId"]))
        return out
    return list(_cached_table("gacha_catalog", _build))


def mercenary_scout_rows() -> list[dict]:
    tbl: dict = _cached_table("mercenary_scout", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "MercenaryScoutTable.jsonl")))
    return [dict(tbl[k]) for k in sorted(tbl)]


def mercenary_scout_by_id(scout_id: int) -> dict | None:
    tbl: dict = _cached_table("mercenary_scout", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "MercenaryScoutTable.jsonl")))
    r = tbl.get(int(scout_id or 0))
    return dict(r) if r else None


def mercenary_scout_by_pack(pack_id: int) -> list[dict]:
    pid = int(pack_id or 0)
    return [r for r in mercenary_scout_rows() if int(r.get("PackId") or 0) == pid]


def event_catalog() -> list[dict]:
    def _build():
        rows = _load_jsonl(os.path.join(COMMON_TABLE_DIR, "EventTable.jsonl"))
        out: list[dict] = []
        for r in rows:
            eid = int(r.get("Id") or 0)
            if not eid:
                continue
            title = local_text(int(r.get("BannerFontLocalTextId") or 0)) or str(r.get("BannerResouceName") or f"活动 {eid}")
            out.append({
                "Id": eid,
                "EventType": int(r.get("EventType") or 0),
                "EventId": int(r.get("EventId") or 0),
                "EventSubType": int(r.get("EventSubType") or 0),
                "Title": title,
                "BannerResouceName": str(r.get("BannerResouceName") or ""),
                "SortId": int(r.get("SortId") or 9999),
            })
        out.sort(key=lambda d: (d["SortId"], d["Id"]))
        return out
    return list(_cached_table("event_catalog", _build))


def pass_catalog() -> list[dict]:
    def _build():
        tbl: dict = _cached_table("pass", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "PassTable.jsonl")))
        out: list[dict] = []
        for pid in sorted(tbl):
            r = tbl[pid]
            title = local_text(int(r.get("PassNameTextId") or 0)) or str(r.get("PrefabName") or f"通行证 {pid}")
            out.append({
                "Id": int(pid),
                "Title": title,
                "PassType": int(r.get("PassType") or 0),
                "PassLevelGroupId": int(r.get("PassLevelGroupId") or 0),
                "ExpEventMissionGroupId": int(r.get("ExpEventMissionGroupId") or 0),
                "PrefabName": str(r.get("PrefabName") or ""),
                "SortId": int(r.get("SortId") or 9999),
            })
        out.sort(key=lambda d: (d["SortId"], d["Id"]))
        return out
    return list(_cached_table("pass_catalog", _build))


def pass_buy_rows(group_id: int) -> list[dict]:
    tbl: dict = _cached_table("pass_buy", lambda: _load_group_list_map("PassBuyTable.jsonl"))
    return [dict(r) for r in tbl.get(int(group_id or 0), [])]


# ------------------------------------------------------------------ 完整活动分类、定义表与 EventHub 查表
EVENT_TYPE_META: list[dict] = [
    {"type": 0, "code": "EVENT_ALWAYS_ATTENDANCE", "label": "常驻签到", "group": "attendance", "table": "AttendanceAlwaysTable"},
    {"type": 1, "code": "EVENT_LIMIT_ATTENDANCE", "label": "限时签到", "group": "attendance", "table": "AttendanceLimitGroupTable"},
    {"type": 2, "code": "EVENT_WORLD_BUFF", "label": "世界增益", "group": "other", "table": "WorldBuffTable"},
    {"type": 3, "code": "EVENT_WORLD_BUFF_3", "label": "季度增益", "group": "other", "table": "WorldBuffTable"},
    {"type": 4, "code": "EVENT_MISSION", "label": "活动任务", "group": "mission", "table": "EventMissionGroupTable"},
    {"type": 5, "code": "EVENT_PASS", "label": "通行证", "group": "pass", "table": "PassTable"},
    {"type": 6, "code": "EVENT_DROP_ITEM", "label": "额外掉落", "group": "economy", "table": "EventDropTable"},
    {"type": 7, "code": "EVENT_EXCHANGE", "label": "代币兑换", "group": "economy", "table": "EventCoinExchangeGroupTable"},
    {"type": 8, "code": "EVENT_PACK", "label": "活动内容包", "group": "story_battle", "table": "PackTable"},
    {"type": 9, "code": "EVENT_BATTLE", "label": "活动战斗", "group": "story_battle", "table": "PackEventBattleGroupTable"},
    {"type": 10, "code": "EVENT_STORY", "label": "活动剧情", "group": "story_battle", "table": "PackEventStoryGroupTable"},
    {"type": 11, "code": "EVENT_MINI_GAME", "label": "活动小游戏", "group": "minigame", "table": "PackEventMiniGameTable"},
    {"type": 12, "code": "EVENT_MINI_GAME_BOARD", "label": "棋盘掷骰", "group": "minigame", "table": ""},
    {"type": 13, "code": "EVENT_MINI_GAME_BINGO", "label": "宾果小游戏", "group": "minigame", "table": ""},
    {"type": 14, "code": "EVENT_LOST_COIN", "label": "失落金币", "group": "economy", "table": "EventLostCoinTable"},
    {"type": 15, "code": "EVENT_SHOP", "label": "活动商店", "group": "economy", "table": "EventShopTable"},
    {"type": 16, "code": "EVENT_GACHA_STEP_UP", "label": "阶梯抽卡", "group": "other", "table": "GachaStepUpTable"},
    {"type": 17, "code": "EVENT_PUZZLE", "label": "拼图活动", "group": "minigame", "table": "MiniGamePuzzleEventTable"},
    {"type": 18, "code": "EVENT_CHARGE_COST", "label": "体能消耗", "group": "other", "table": ""},
    {"type": 19, "code": "EVENT_MINI_GAME_ROULETTE", "label": "轮盘小游戏", "group": "minigame", "table": ""},
    {"type": 20, "code": "EVENT_TACTICS_BINGO", "label": "策略宾果", "group": "minigame", "table": ""},
    {"type": 21, "code": "EVENT_SPAWN", "label": "野外刷新", "group": "story_battle", "table": "FieldSpawnEventTable"},
    {"type": 22, "code": "EVENT_FIREWORKS", "label": "烟花活动", "group": "other", "table": ""},
    {"type": 23, "code": "EVENT_CHAR_VOTE", "label": "角色人气投票", "group": "other", "table": "VotingEventTable"},
    {"type": 24, "code": "EVENT_FRIENDSHIP_SPECIAL_EPISODE", "label": "好感特别剧情", "group": "story_battle", "table": "PackTable"},
    {"type": 25, "code": "EVENT_USER_ACTIVE_CONTENTS", "label": "玩家激活内容", "group": "other", "table": ""},
]

_EVENT_META_BY_TYPE = {int(m["type"]): m for m in EVENT_TYPE_META}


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


def event_definitions_catalog() -> list[dict]:
    """聚合全部官方活动子表的 (EventType, EventId) 定义与中文名。"""
    def _build():
        specs = [
            (0, "AttendanceAlwaysTable.jsonl", "Id", "TitleLocalTextId", False),
            (4, "EventMissionGroupTable.jsonl", "Id", "EventNameTextId", True),
            (5, "PassTable.jsonl", "Id", "PassNameTextId", False),
            (6, "EventDropTable.jsonl", "Id", "EventNameLocalTextId", False),
            (7, "EventCoinExchangeGroupTable.jsonl", "Id", "EventNameLocalTextId", False),
            (8, "PackTable.jsonl", "Id", "PackNameTextId", True),
            (9, "PackEventBattleGroupTable.jsonl", "Id", "EventNameLocalTextId", False),
            (10, "PackEventStoryGroupTable.jsonl", "Id", "StoryNameLocalTextId", False),
            (11, "PackEventMiniGameTable.jsonl", "Id", "EventNameLocalTextId", False),
            (14, "EventLostCoinTable.jsonl", "Id", "GuideTitleLocalTextId", False),
            (15, "EventShopTable.jsonl", "Id", "EventTextId", False),
            (17, "MiniGamePuzzleEventTable.jsonl", "Id", "TokenTitleLocalTextId", False),
            (21, "FieldSpawnEventTable.jsonl", "GroupId", "EventNameTextId", False),
            (23, "VotingEventTable.jsonl", "Id", "VotingNameTextId", True),
        ]
        seen: set[tuple[int, int]] = set()
        out: list[dict] = []
        for etype, fn, id_key, text_key, prefer_name in specs:
            meta = _EVENT_META_BY_TYPE.get(etype, {})
            tlabel = str(meta.get("label") or f"Type{etype}")
            tgroup = str(meta.get("group") or "other")
            for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, fn)):
                eid = int(r.get(id_key) or 0)
                if eid <= 0 or (etype, eid) in seen:
                    continue
                seen.add((etype, eid))
                tid = _first_tid(r.get(text_key))
                title = _pick_text(tid, prefer_name=prefer_name)
                if not title:
                    fallback_name = str(r.get("PrefabName") or r.get("BundleLabel") or "")
                    title = f"{tlabel} #{eid}" + (f" ({fallback_name})" if fallback_name else "")
                extra_bits: list[str] = []
                if r.get("PackId") and isinstance(r.get("PackId"), int):
                    extra_bits.append(f"Pack={r['PackId']}")
                if r.get("AlwaysGroupId"):
                    extra_bits.append(f"AlwaysGroup={r['AlwaysGroupId']}")
                if r.get("PassType"):
                    extra_bits.append(f"PassType={r['PassType']}")
                out.append({
                    "EventType": etype,
                    "EventId": eid,
                    "TypeLabel": tlabel,
                    "Group": tgroup,
                    "Title": title,
                    "Extra": " | ".join(extra_bits),
                })
        out.sort(key=lambda d: (d["EventType"], d["EventId"]))
        return out
    return list(_cached_table("event_definitions_catalog", _build))


def event_hub_catalog() -> list[dict]:
    """加载 PackEventHubTable 与 PackEventListTable，返回 65 套大活动中心目录。"""
    def _build():
        lists_by_gid = _load_group_list_map("PackEventListTable.jsonl")
        out: list[dict] = []
        for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "PackEventHubTable.jsonl")):
            hid = int(r.get("Id") or 0)
            if hid <= 0:
                continue
            title = _pick_text(int(r.get("EventNameTextId") or 0), prefer_name=True) or str(r.get("Label") or f"Hub #{hid}")
            slots: list[dict] = []
            for s in sorted(lists_by_gid.get(hid, []), key=lambda x: int(x.get("SlotIndex") or x.get("Id") or 0)):
                sname = _pick_text(int(s.get("HubContentLocalTextId") or 0))
                slots.append({
                    "Slot": int(s.get("SlotIndex") or s.get("Id") or 0),
                    "HubContentType": int(s.get("HubContentType") or 0),
                    "HubContentId": int(s.get("HubContentId") or 0),
                    "ActionType": str(s.get("ActionType") or ""),
                    "Name": sname,
                })
            out.append({
                "HubId": hid,
                "Title": title,
                "PackId": int(r.get("PackId") or 0),
                "HubType": int(r.get("HubType") or 0),
                "Label": str(r.get("Label") or ""),
                "Slots": slots,
            })
        out.sort(key=lambda d: d["HubId"])
        return out
    return list(_cached_table("event_hub_catalog", _build))


# ------------------------------------------------------------------ 全品类邮件发放目录
def random_box_text(text_id: int) -> str:
    tid = int(text_id or 0)
    if tid <= 0:
        return ""
    tbl: dict = _cached_table("random_box_text", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "RandomBoxTextTable.jsonl")))
    r = tbl.get(tid)
    if not r:
        return ""
    return str(r.get("TextCn") or r.get("TextTw") or r.get("Text") or "")


def prestige_skin_row(skin_id: int) -> dict | None:
    tbl: dict = _cached_table("prestige_skin", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "PrestigeSkinTable.jsonl")))
    r = tbl.get(int(skin_id or 0))
    return dict(r) if r else None


def _clean_item_name(name: str) -> str:
    s = str(name or "").strip()
    if not s or "不使用" in s or "虚拟" in s or s == "0":
        return ""
    return s


MAIL_CATALOG_CATEGORIES: list[dict] = [
    {
        "key": "costume",
        "label": "角色服装",
        "subcategories": [
            {"key": "all", "label": "全部服装"},
        ],
        "has_grade": True,
    },
    {
        "key": "equip",
        "label": "武器装备",
        "subcategories": [
            {"key": "all", "label": "全部装备"},
            {"key": "exclusive", "label": "专属装备"},
            {"key": "regular", "label": "普通装备"},
        ],
        "has_grade": True,
    },
    {
        "key": "currency",
        "label": "货币体力",
        "subcategories": [
            {"key": "all", "label": "全部货币"},
            {"key": "core", "label": "核心货币"},
            {"key": "ap", "label": "体力票券"},
            {"key": "coin", "label": "玩法代币"},
        ],
        "has_grade": False,
    },
    {
        "key": "material",
        "label": "道具材料",
        "subcategories": [
            {"key": "all", "label": "全部道具材料"},
            {"key": "ticket", "label": "抽卡与兑换券"},
            {"key": "growth", "label": "史莱姆与技能书"},
            {"key": "crystal", "label": "潜能圣石与魔石"},
            {"key": "mat", "label": "强化精炼与活动素材"},
            {"key": "pattern", "label": "服装图样"},
            {"key": "use", "label": "特殊使用道具"},
        ],
        "has_grade": True,
    },
    {
        "key": "food",
        "label": "料理食谱",
        "subcategories": [
            {"key": "all", "label": "全部料理食谱"},
            {"key": "dish", "label": "成品料理"},
            {"key": "ingredient", "label": "料理食材"},
            {"key": "recipe", "label": "料理食谱"},
        ],
        "has_grade": True,
    },
    {
        "key": "box",
        "label": "随机/自选箱",
        "subcategories": [
            {"key": "all", "label": "全部宝箱"},
            {"key": "open", "label": "背包可开/自选箱"},
            {"key": "direct", "label": "直接开启支援箱"},
        ],
        "has_grade": True,
    },
    {
        "key": "cosmetic",
        "label": "皮肤装扮",
        "subcategories": [
            {"key": "all", "label": "全部装扮"},
            {"key": "prestige", "label": "至臻皮肤"},
            {"key": "title", "label": "玩家称号"},
            {"key": "lobby", "label": "大厅背景/特别视频"},
            {"key": "myroom", "label": "小屋家具"},
            {"key": "trophy", "label": "小屋奖杯"},
            {"key": "avatar", "label": "形象外观"},
            {"key": "motion", "label": "形象动作"},
            {"key": "avatar_char", "label": "形象角色"},
            {"key": "avatar_set", "label": "形象套装"},
            {"key": "idcard", "label": "名片装扮"},
        ],
        "has_grade": False,
    },
    {
        "key": "other",
        "label": "票券与其他",
        "subcategories": [
            {"key": "all", "label": "全部其他"},
            {"key": "content_ticket", "label": "玩法/内容包解锁券"},
            {"key": "collection", "label": "图鉴收藏物"},
            {"key": "quest_item", "label": "任务道具"},
            {"key": "fishing", "label": "钓鱼竿与渔具"},
            {"key": "life", "label": "生活系统道具"},
            {"key": "life_object", "label": "领地建筑"},
            {"key": "life_artifact", "label": "生活魔力神器"},
        ],
        "has_grade": True,
    },
]

_EQUIP_SLOT_LABEL: dict[int | None, str] = {
    None: "武器",
    0: "武器",
    1: "铠甲",
    2: "头盔",
    3: "饰品",
    4: "手套",
}

_EQUIP_QUALITY_LABEL: dict[int, str] = {
    0: "I普通",
    1: "II高级",
    2: "III顶级",
    3: "IV传说",
}

_CURRENCY_CATALOG_SPECS: list[tuple[int, str, str, str, int]] = [
    # (ElementType, sub, subLabel, fallbackName, defaultCount)
    (3, "core", "核心货币", "免费钻石", 3000),
    (2, "core", "核心货币", "付费钻石", 3000),
    (4, "core", "核心货币", "金币", 50000),
    (12, "core", "核心货币", "天赋特效药", 500),
    (22, "core", "核心货币", "希望粉末", 200),
    (20, "core", "核心货币", "金线", 1000),
    (68, "core", "核心货币", "精炼痕迹", 500),
    (21, "ap", "体力票券", "米饭", 100),
    (23, "ap", "体力票券", "额外米饭", 100),
    (32, "ap", "体力票券", "火把", 100),
    (33, "ap", "体力票券", "额外火把", 100),
    (15, "ap", "体力票券", "鲜血鸡尾酒", 40),
    (24, "ap", "体力票券", "堆叠鲜血鸡尾酒", 40),
    (30, "ap", "体力票券", "活动体力", 20),
    (31, "ap", "体力票券", "堆叠活动体力", 20),
    (35, "ap", "体力票券", "救赎之钥匙", 10),
    (38, "ap", "体力票券", "堆叠救赎钥匙", 10),
    (41, "ap", "体力票券", "约会体力", 10),
    (42, "ap", "体力票券", "堆叠约会体力", 10),
    (71, "ap", "体力票券", "亲密度谈心次数", 10),
    (72, "ap", "体力票券", "堆叠亲密度谈心次数", 10),
    (52, "ap", "体力票券", "角斗场体力", 20),
    (53, "ap", "体力票券", "堆叠角斗场体力", 20),
    (55, "ap", "体力票券", "大型船只出航许可证", 10),
    (16, "coin", "玩法代币", "斗魂奖牌", 1000),
    (18, "coin", "玩法代币", "魔王币", 1000),
    (39, "coin", "玩法代币", "佣兵联盟证书(公会币)", 1000),
    (40, "coin", "玩法代币", "格鲁菲之星", 10000),
    (43, "coin", "玩法代币", "网络币(小游戏币)", 1000),
    (44, "coin", "玩法代币", "装饰币", 1000),
    (54, "coin", "玩法代币", "幸运银币(钓鱼币)", 1000),
    (60, "coin", "玩法代币", "鎏光金币(角斗场币)", 1000),
    (64, "coin", "玩法代币", "领地积分", 10000),
    (73, "coin", "玩法代币", "魔力结晶", 5000),
    (70, "coin", "玩法代币", "阿勒亚筹码", 1000),
]

_RESOURCE_SUB_META: dict[int, tuple[str, str, int]] = {
    9: ("ticket", "抽卡与兑换券", 10),
    3: ("growth", "史莱姆与技能书", 50),
    4: ("crystal", "潜能圣石与魔石", 100),
    8: ("mat", "强化精炼与素材", 100),
    7: ("pattern", "服装图样", 1),
}


def _build_mail_catalog() -> dict[str, list[dict]]:
    names = _ensure_tables()["names"]

    # 1. costume
    cat_costume: list[dict] = []
    for c in playable_costumes():
        cat_costume.append({
            "Type": 11,
            "Id": int(c["CostumeId"]),
            "Name": f"{c['CharName']} · {c['CostumeName']}",
            "CharId": int(c["CharId"]),
            "CharName": str(c["CharName"]),
            "CostumeName": str(c["CostumeName"]),
            "MaxLevel": int(c["MaxLevel"]),
            "Sub": f"g{int(c['Grade'])}",
            "SubLabel": f"★{int(c['Grade'])} 服装",
            "Desc": f"角色Id={int(c['CharId'])} / 满破+{int(c['MaxLevel'])}",
            "Grade": int(c["Grade"]),
            "DefaultCount": 1,
        })

    # 2. equip
    best_equip: dict[tuple[str, int, str], dict] = {}
    eq_tbl: dict = _cached_table("equip", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "EquipmentTable.jsonl")))
    pic_equip_ids: set[int] = set()
    for pr in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "EquipmentPictorialBookTable.jsonl")):
        peid = pr.get("EquipmentId")
        if isinstance(peid, list):
            pic_equip_ids.update(int(x) for x in peid if x)
        elif peid:
            pic_equip_ids.add(int(peid))
    pic_exclusive_puids: set[int] = {
        int(eq_tbl[peid].get("PrivateUniqueCharId") or 0)
        for peid in pic_equip_ids
        if peid in eq_tbl and int(eq_tbl[peid].get("PrivateUniqueCharId") or 0) > 0
    }
    for eid in sorted(eq_tbl):
        r = eq_tbl[eid]
        nm = _clean_item_name(names.get(int(r.get("ItemNameTextId") or 0), ""))
        if not nm:
            continue
        puid = int(r.get("PrivateUniqueCharId") or 0)
        slot_lbl = _EQUIP_SLOT_LABEL.get(r.get("SlotType"), "装备")
        grade = int(r.get("Grade") or 1)
        quality = int(r.get("QualityType") or 0)
        if puid:
            # 专属装备仅保留官服图鉴正式收录项（或未收录角色兜底的 SR/UR 传说档），过滤非图鉴占位档位避免选发混淆
            if int(eid) not in pic_equip_ids and not (
                puid not in pic_exclusive_puids and quality == 3 and grade in (3, 4)
            ):
                continue
        q_lbl = _EQUIP_QUALITY_LABEL.get(quality, "")
        if puid:
            owner_ch = base_char_for_unique(puid)
            owner_nm = names.get(int((owner_ch or {}).get("CharNameTextId") or 0), f"角色#{puid}")
            sub, sub_lbl = "exclusive", "专属装备"
            desc = f"{owner_nm}专属 · {slot_lbl}"
        else:
            sub, sub_lbl = "regular", "普通装备"
            desc = f"{slot_lbl} · MaxLv={int(r.get('MaxLevel') or 9)}"
        dedup_key = (sub, puid, nm)
        item = {
            "Type": 10,
            "Id": int(eid),
            "Name": nm,
            "Sub": sub,
            "SubLabel": sub_lbl,
            "Desc": desc,
            "Grade": grade,
            "Quality": quality,
            "QualityLabel": q_lbl,
            "DefaultCount": 1,
        }
        prev = best_equip.get(dedup_key)
        if prev is None or (grade, quality, int(eid)) > (prev["Grade"], prev["Quality"], prev["Id"]):
            best_equip[dedup_key] = item
    cat_equip: list[dict] = list(best_equip.values())
    cat_equip.sort(key=lambda x: (x["SubLabel"], x["Name"], -x["Grade"], -x["Quality"], x["Id"]))

    # 3. currency
    cur_tbl: dict = _cached_table("currency", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "CurrencyTable.jsonl")))
    cat_currency: list[dict] = []
    for rtype, sub, sub_lbl, fb_name, dcnt in _CURRENCY_CATALOG_SPECS:
        cr = cur_tbl.get(rtype) or {}
        tbl_name = _clean_item_name(names.get(int(cr.get("ItemNameTextId") or 0), ""))
        if rtype == 3:
            disp = "免费钻石"
        elif rtype == 2:
            disp = "付费钻石"
        elif tbl_name and tbl_name != fb_name and rtype in (23, 24, 31, 33, 38, 42):
            disp = f"{fb_name} ({tbl_name})"
        else:
            disp = tbl_name or fb_name
        desc = _clean_item_name(names.get(int(cr.get("ItemDescNameTextId") or 0), ""))
        cat_currency.append({
            "Type": rtype,
            "Id": 0,
            "Name": disp,
            "Sub": sub,
            "SubLabel": sub_lbl,
            "Desc": desc,
            "Grade": 0,
            "DefaultCount": dcnt,
        })

    # 4. material
    cat_material: list[dict] = []
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "ResourceTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(names.get(int(r.get("ItemNameTextId") or 0), ""))
        if rid <= 0 or not nm:
            continue
        st = int(r.get("SortType") or 8)
        sub, sub_lbl, dcnt = _RESOURCE_SUB_META.get(st, ("mat", "道具材料", 10))
        if rid == 1000:
            dcnt = 50
        desc = _clean_item_name(names.get(int(r.get("ItemDescNameTextId") or 0), ""))
        cat_material.append({
            "Type": 8,
            "Id": rid,
            "Name": nm,
            "Sub": sub,
            "SubLabel": sub_lbl,
            "Desc": desc,
            "Grade": int(r.get("Grade") or 1),
            "DefaultCount": dcnt,
        })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "UseItemTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(names.get(int(r.get("ItemNameTextId") or 0), ""))
        if rid > 0 and nm:
            cat_material.append({
                "Type": 14,
                "Id": rid,
                "Name": nm,
                "Sub": "use",
                "SubLabel": "特殊使用道具",
                "Desc": _clean_item_name(names.get(int(r.get("ItemDescNameTextId") or 0), "")),
                "Grade": int(r.get("Grade") or 1),
                "DefaultCount": 1,
            })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "InstantUseItemTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(names.get(int(r.get("ItemNameTextId") or 0), ""))
        if rid > 0 and nm:
            cat_material.append({
                "Type": 29,
                "Id": rid,
                "Name": nm,
                "Sub": "use",
                "SubLabel": "特殊使用道具",
                "Desc": _clean_item_name(names.get(int(r.get("ItemDescNameTextId") or 0), "")),
                "Grade": 1,
                "DefaultCount": 1,
            })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "EquipmentRankChangeItemTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(names.get(int(r.get("ItemNameTextId") or 0), ""))
        if rid > 0 and nm:
            cat_material.append({
                "Type": 69,
                "Id": rid,
                "Name": nm,
                "Sub": "use",
                "SubLabel": "特殊使用道具",
                "Desc": _clean_item_name(names.get(int(r.get("ItemDescNameTextId") or 0), "")),
                "Grade": 4,
                "DefaultCount": 1,
            })
    cat_material.sort(key=lambda x: (x["Type"], x["Sub"] != "ticket", x["Sub"] != "growth", -x["Grade"], x["Id"]))

    # 5. food
    cat_food: list[dict] = []
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "FoodTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(names.get(int(r.get("ItemNameTextId") or 0), ""))
        if rid <= 0 or not nm:
            continue
        ft = int(r.get("FoodType") or 0)
        sub, sub_lbl, dcnt = ("ingredient", "料理食材", 20) if ft == 2 else ("dish", "成品料理", 5)
        cat_food.append({
            "Type": 5,
            "Id": rid,
            "Name": nm,
            "Sub": sub,
            "SubLabel": sub_lbl,
            "Desc": _clean_item_name(names.get(int(r.get("ItemDescNameTextId") or 0), "")),
            "Grade": int(r.get("Grade") or 1),
            "DefaultCount": dcnt,
        })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "CookingTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(names.get(int(r.get("RecipeNameTextId") or 0), ""))
        if rid <= 0 or not nm:
            continue
        cat_food.append({
            "Type": 7,
            "Id": rid,
            "Name": nm,
            "Sub": "recipe",
            "SubLabel": "料理食谱",
            "Desc": _clean_item_name(names.get(int(r.get("ItemDescNameTextId") or 0), "")),
            "Grade": int(r.get("Grade") or 1),
            "DefaultCount": 1,
        })

    # 6. box
    cat_box: list[dict] = []
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "RandomBoxTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(random_box_text(int(r.get("ItemNameRandomBoxTextId") or 0)))
        if rid <= 0 or not nm:
            continue
        dt = int(r.get("DropType") or 0)
        sub, sub_lbl = ("open", "背包可开/自选箱") if dt == 0 else ("direct", "直接开启支援箱")
        desc = _clean_item_name(random_box_text(int(r.get("ItemDescRandomBoxTextId") or 0)))
        cat_box.append({
            "Type": 9,
            "Id": rid,
            "Name": nm,
            "Sub": sub,
            "SubLabel": sub_lbl,
            "Desc": desc,
            "Grade": int(r.get("Grade") or 1),
            "DefaultCount": 1,
        })
    cat_box.sort(key=lambda x: (-x["Grade"], x["Id"]))

    # 7. cosmetic
    cat_cosmetic: list[dict] = []
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "PrestigeSkinTable.jsonl")):
        rid = int(r.get("Id") or 0)
        coid = int(r.get("CostumeId") or 0)
        nm = _clean_item_name(_pick_text(int(r.get("SkinNameTextId") or 0), prefer_name=True))
        if rid > 0 and nm:
            cat_cosmetic.append({
                "Type": 45,
                "Id": rid,
                "Name": nm,
                "Sub": "prestige",
                "SubLabel": "至臻皮肤",
                "Desc": f"对应服装 CostumeId={coid}",
                "Grade": 5,
                "DefaultCount": 1,
            })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "TitleItemTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(_pick_text(int(r.get("TitleNameTextId") or 0)))
        if rid > 0 and nm:
            cat_cosmetic.append({
                "Type": 26,
                "Id": rid,
                "Name": nm,
                "Sub": "title",
                "SubLabel": "玩家称号",
                "Desc": _clean_item_name(local_text(int(r.get("TitleMissionTextId") or 0))),
                "Grade": int(r.get("Grade") or 1),
                "DefaultCount": 1,
            })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "LobbySettingItemTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(_pick_text(int(r.get("ItemNameTextId") or 0), prefer_name=True))
        if rid > 0 and nm:
            cat_cosmetic.append({
                "Type": 25,
                "Id": rid,
                "Name": nm,
                "Sub": "lobby",
                "SubLabel": "大厅背景/视频",
                "Desc": str(r.get("PrefabName") or ""),
                "Grade": 0,
                "DefaultCount": 1,
            })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "MyRoomItemTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(names.get(int(r.get("ObjectNameTextId") or 0), ""))
        if rid > 0 and nm:
            cat_cosmetic.append({
                "Type": 27,
                "Id": rid,
                "Name": nm,
                "Sub": "myroom",
                "SubLabel": "小屋家具",
                "Desc": _clean_item_name(names.get(int(r.get("ObjectDescNameTextId") or 0), "")),
                "Grade": 0,
                "DefaultCount": 1,
            })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "MyRoomTrophyItemTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(names.get(int(r.get("ObjectNameTextId") or 0), ""))
        if rid > 0 and nm:
            cat_cosmetic.append({
                "Type": 28,
                "Id": rid,
                "Name": nm,
                "Sub": "trophy",
                "SubLabel": "小屋奖杯",
                "Desc": _clean_item_name(names.get(int(r.get("ObjectDescNameTextId") or 0), "")),
                "Grade": 0,
                "DefaultCount": 1,
            })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "AvatarItemTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(names.get(int(r.get("ItemNameTextId") or 0), ""))
        if rid > 0 and nm:
            cat_cosmetic.append({
                "Type": 49,
                "Id": rid,
                "Name": nm,
                "Sub": "avatar",
                "SubLabel": "形象外观",
                "Desc": _clean_item_name(names.get(int(r.get("ItemDescNameTextId") or 0), "")),
                "Grade": 0,
                "DefaultCount": 1,
            })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "AvatarMotionTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(names.get(int(r.get("MotionNameTextId") or 0), ""))
        if rid > 0 and nm:
            cat_cosmetic.append({
                "Type": 50,
                "Id": rid,
                "Name": nm,
                "Sub": "motion",
                "SubLabel": "形象动作",
                "Desc": _clean_item_name(names.get(int(r.get("MotionDescNameTextId") or 0), "")),
                "Grade": 0,
                "DefaultCount": 1,
            })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "AvatarCharTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(names.get(int(r.get("ItemNameTextId") or 0), ""))
        if rid > 0 and nm:
            cat_cosmetic.append({
                "Type": 61,
                "Id": rid,
                "Name": nm,
                "Sub": "avatar_char",
                "SubLabel": "形象角色",
                "Desc": _clean_item_name(names.get(int(r.get("ItemDescNameTextId") or 0), "")),
                "Grade": 0,
                "DefaultCount": 1,
            })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "AvatarSetTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(names.get(int(r.get("ItemNameTextId") or 0), ""))
        if rid > 0 and nm:
            cat_cosmetic.append({
                "Type": 62,
                "Id": rid,
                "Name": nm,
                "Sub": "avatar_set",
                "SubLabel": "形象套装",
                "Desc": _clean_item_name(names.get(int(r.get("ItemDescNameTextId") or 0), "")),
                "Grade": 0,
                "DefaultCount": 1,
            })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "IdCardItemTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(names.get(int(r.get("ItemNameTextId") or 0), ""))
        if rid > 0 and nm:
            sub_nm = _clean_item_name(names.get(int(r.get("ItemSubNameTextId") or 0), ""))
            cat_cosmetic.append({
                "Type": 47,
                "Id": rid,
                "Name": nm,
                "Sub": "idcard",
                "SubLabel": "名片装扮",
                "Desc": sub_nm or _clean_item_name(names.get(int(r.get("FilterNameTextId") or 0), "")),
                "Grade": 0,
                "DefaultCount": 1,
            })

    # 8. other
    cat_other: list[dict] = []
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "ContentTicketTable.jsonl")):
        rid = int(r.get("Id") or 0)
        desc = str(r.get("Description") or "").strip()
        if rid > 0:
            cat_other.append({
                "Type": 19,
                "Id": rid,
                "Name": desc or f"内容券 #{rid}",
                "Sub": "content_ticket",
                "SubLabel": "玩法/内容包解锁券",
                "Desc": f"TicketType={int(r.get('Type') or 0)}",
                "Grade": 0,
                "DefaultCount": 1,
            })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "CollectionTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(names.get(int(r.get("ItemNameTextId") or 0), ""))
        if rid > 0 and nm:
            cat_other.append({
                "Type": 17,
                "Id": rid,
                "Name": nm,
                "Sub": "collection",
                "SubLabel": "图鉴收藏物",
                "Desc": _clean_item_name(names.get(int(r.get("ItemDescNameTextId") or 0), "")),
                "Grade": int(r.get("Grade") or 1),
                "DefaultCount": 1,
            })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "QuestItemTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(names.get(int(r.get("ItemNameTextId") or 0), ""))
        if rid > 0 and nm:
            cat_other.append({
                "Type": 13,
                "Id": rid,
                "Name": nm,
                "Sub": "quest_item",
                "SubLabel": "任务道具",
                "Desc": _clean_item_name(names.get(int(r.get("ItemDescNameTextId") or 0), "")),
                "Grade": 0,
                "DefaultCount": 1,
            })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "FishingRodTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(_pick_text(int(r.get("NameTextId") or 0), prefer_name=True))
        if rid > 0 and nm:
            cat_other.append({
                "Type": 57,
                "Id": rid,
                "Name": nm,
                "Sub": "fishing",
                "SubLabel": "钓鱼竿",
                "Desc": _clean_item_name(_pick_text(int(r.get("DescLocalTextId") or 0))),
                "Grade": 0,
                "DefaultCount": 1,
            })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "FishingItemTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(_pick_text(int(r.get("NameTextId") or 0), prefer_name=True))
        if rid > 0 and nm:
            cat_other.append({
                "Type": 58,
                "Id": rid,
                "Name": nm,
                "Sub": "fishing",
                "SubLabel": "渔具道具",
                "Desc": _clean_item_name(_pick_text(int(r.get("DescLocalTextId") or 0))),
                "Grade": 0,
                "DefaultCount": 1,
            })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "LifeItemTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(_pick_text(int(r.get("NameTextId") or 0), prefer_name=True))
        if rid > 0 and nm:
            cat_other.append({
                "Type": 66,
                "Id": rid,
                "Name": nm,
                "Sub": "life",
                "SubLabel": "生活系统道具",
                "Desc": _clean_item_name(_pick_text(int(r.get("DescLocalTextId") or 0))),
                "Grade": 0,
                "DefaultCount": 10,
            })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "LifeObjectGroupTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(_pick_text(int(r.get("NameTextId") or 0), prefer_name=True))
        if rid > 0 and nm:
            cat_other.append({
                "Type": 65,
                "Id": rid,
                "Name": nm,
                "Sub": "life_object",
                "SubLabel": "领地建筑",
                "Desc": _clean_item_name(_pick_text(int(r.get("DescLocalTextId") or 0))),
                "Grade": 0,
                "DefaultCount": 1,
            })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "LifeActionArtifactTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(names.get(int(r.get("ItemNameTextId") or 0), ""))
        if rid > 0 and nm:
            cat_other.append({
                "Type": 74,
                "Id": rid,
                "Name": nm,
                "Sub": "life_artifact",
                "SubLabel": "生活魔力神器",
                "Desc": _clean_item_name(names.get(int(r.get("ItemDescNameTextId") or 0), "")),
                "Grade": int(r.get("Grade") or 1),
                "DefaultCount": 1,
            })

    return {
        "costume": cat_costume,
        "equip": cat_equip,
        "currency": cat_currency,
        "material": cat_material,
        "food": cat_food,
        "box": cat_box,
        "cosmetic": cat_cosmetic,
        "other": cat_other,
    }


def mail_catalog_meta() -> list[dict]:
    """返回邮件发放全品类目录元数据（含各分类数量与子分类列表）。"""
    by_cat: dict = _cached_table("mail_catalog", _build_mail_catalog)
    out: list[dict] = []
    for meta in MAIL_CATALOG_CATEGORIES:
        items = by_cat.get(meta["key"]) or []
        out.append({
            "key": meta["key"],
            "label": meta["label"],
            "count": len(items),
            "subcategories": list(meta["subcategories"]),
            "has_grade": bool(meta.get("has_grade")),
        })
    return out


def mail_catalog_items(category: str) -> list[dict]:
    """返回指定大类下的所有可发放物品（返回浅拷贝避免污染只读缓存）。"""
    by_cat: dict = _cached_table("mail_catalog", _build_mail_catalog)
    return [dict(r) for r in (by_cat.get(str(category or "").strip()) or [])]


# ------------------------------------------------------------------ 功能开放节点（ContentOpenTable + Type=19）
CONTENT_OPEN_GROUP_META: dict[int, tuple[str, str]] = {
    1: ("pack", "内容包(Pack)"),
    2: ("hunting", "狩猎场"),
    4: ("core_ui", "抽卡系统"),
    5: ("core_ui", "限时活动入口"),
    6: ("core_ui", "商店入口"),
    11: ("core_ui", "魔兽追踪者"),
    13: ("monthly", "月卡与高级签到"),
    14: ("core_ui", "狩猎派遣"),
    16: ("core_ui", "我的小屋"),
    17: ("core_ui", "公会系统"),
    18: ("core_ui", "救赎之塔(肉鸽)"),
    19: ("core_ui", "格鲁菲餐厅(约会)"),
    20: ("core_ui", "钓鱼捕鱼笼"),
    21: ("core_ui", "策略宾果"),
    22: ("core_ui", "角色人气投票"),
    23: ("core_ui", "亲密度系统"),
    24: ("core_ui", "奇幻广场领地"),
}

_MONTHLY_TICKET_NAMES: dict[int, str] = {
    1: "标准月卡签到",
    2: "豪华月卡签到",
    3: "月卡钻石 1",
    4: "月卡钻石 2",
    5: "每日抽卡券月卡 1",
    6: "每日抽卡券月卡 2",
    7: "每日筛选抽卡券月卡 1",
    8: "每日抽卡券月卡 3",
    9: "每日筛选抽卡券月卡 2",
    10: "每日抽卡券月卡 4",
}

CONTENT_OPEN_CORE_UI_TICKETS: list[int] = [
    41, 51, 61, 11, 12, 14, 110, 1101, 13001, 13003, 3007, 42, 800001, 800002,
]


def _strip_rich_tags(text: str) -> str:
    import re
    s = re.sub(r"<[^>]+>", "", str(text or ""))
    return s.replace("\\n", " ").replace("\n", " ").strip()


def content_open_catalog() -> list[dict]:
    """返回全部 90 个官方功能开放节点（按核心UI / 内容包 / 狩猎场 / 月卡分类，带共用票券标注）。"""
    def _build():
        names = _ensure_tables()["names"]
        ct_tbl: dict = _cached_table("content_ticket", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "ContentTicketTable.jsonl")))
        packs = _pack_table()
        raw_rows = _load_jsonl(os.path.join(COMMON_TABLE_DIR, "ContentOpenTable.jsonl"))

        prelim: list[dict] = []
        by_ticket: dict[int, list[str]] = {}
        for r in raw_rows:
            gid = int(r.get("GroupId") or 0)
            eid = int(r.get("Id") or 0)
            tid = int(r.get("TicketId") or 0)
            cat, glabel = CONTENT_OPEN_GROUP_META.get(gid, ("core_ui", f"功能组 {gid}"))
            ct = ct_tbl.get(tid) or {}
            ct_desc = str(ct.get("Description") or "").strip()
            help_txt = _strip_rich_tags(local_text(int(r.get("OpenHelpLocalTextId") or 0)))

            if gid == 1:
                pr = packs.get(eid) or {}
                pnm = _clean_item_name(names.get(int(pr.get("PackNameTextId") or 0), "") or local_text(int(pr.get("PackNameTextId") or 0)))
                title = f"{pnm or f'Pack {eid}'} (Pack {eid})"
            elif gid == 2:
                pr = packs.get(eid) or {}
                pnm = _clean_item_name(names.get(int(pr.get("PackNameTextId") or 0), "") or local_text(int(pr.get("PackNameTextId") or 0)))
                title = f"{pnm or f'故事包 {eid}'} · 狩猎场 (Pack {eid})"
            elif gid == 13:
                title = _MONTHLY_TICKET_NAMES.get(eid, f"月卡/高级签到 #{eid}")
            elif gid == 23:
                title = "亲密度入口解锁" if eid == 1 else "亲密度互动解锁"
            else:
                title = glabel

            row = {
                "GroupId": gid,
                "Id": eid,
                "Category": cat,
                "GroupLabel": glabel,
                "Title": title,
                "TicketId": tid,
                "TicketDesc": ct_desc,
                "HelpText": help_txt,
                "IsTimed": gid == 13,
            }
            prelim.append(row)
            if tid > 0:
                by_ticket.setdefault(tid, []).append(title)

        for row in prelim:
            shared = by_ticket.get(int(row["TicketId"]), [])
            row["SharedCount"] = len(shared)
            others = [t for t in shared if t != row["Title"]]
            row["SharedPreview"] = "、".join(others[:4]) + ("..." if len(others) > 4 else "")

        cat_order = {"core_ui": 0, "pack": 1, "hunting": 2, "monthly": 3}
        prelim.sort(key=lambda x: (cat_order.get(x["Category"], 9), x["GroupId"], x["Id"]))
        return prelim

    return [dict(r) for r in _cached_table("content_open_catalog", _build)]


def content_open_timed_tickets() -> set[int]:
    return {int(r["TicketId"]) for r in content_open_catalog() if r.get("IsTimed") and int(r.get("TicketId") or 0) > 0}


def content_open_ticket_is_timed(ticket_id: int) -> bool:
    return int(ticket_id or 0) in content_open_timed_tickets()


def content_open_preset_tickets(preset: str) -> list[int]:
    p = str(preset or "").strip().lower()
    rows = content_open_catalog()
    if p == "core_ui":
        return list(CONTENT_OPEN_CORE_UI_TICKETS)
    if p == "all_packs":
        return sorted({int(r["TicketId"]) for r in rows if r["Category"] in ("pack", "hunting") and int(r["TicketId"] or 0) > 0})
    if p == "all_monthly":
        return sorted({int(r["TicketId"]) for r in rows if r["IsTimed"] and int(r["TicketId"] or 0) > 0})
    if p == "all_permanent":
        return sorted({int(r["TicketId"]) for r in rows if not r["IsTimed"] and int(r["TicketId"] or 0) > 0})
    return []


# ------------------------------------------------------------------ Batch 1-3 单机玩法查表（只读缓存）
def attendance_always_rows() -> list[dict]:
    tbl: dict = _cached_table("att_always", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "AttendanceAlwaysTable.jsonl")))
    return [dict(tbl[k]) for k in sorted(tbl)]


def attendance_always_rewards(group_id: int) -> list[dict]:
    tbl: dict = _cached_table("att_always_rw", lambda: _load_group_list_map("AttendanceAlwaysRewardTable.jsonl"))
    return sorted([dict(r) for r in tbl.get(int(group_id or 0), [])], key=lambda d: int(d.get("Id") or 0))


def attendance_limit_rewards(group_id: int) -> list[dict]:
    tbl: dict = _cached_table("att_limit_rw", lambda: _load_group_list_map("AttendanceLimitRewardTable.jsonl"))
    return sorted([dict(r) for r in tbl.get(int(group_id or 0), [])], key=lambda d: int(d.get("Id") or 0))


def attendance_rewards(group_id: int) -> list[dict]:
    tbl: dict = _cached_table("att_rw", lambda: _load_group_list_map("AttendanceRewardTable.jsonl"))
    return sorted([dict(r) for r in tbl.get(int(group_id or 0), [])], key=lambda d: int(d.get("Id") or 0))


def event_exchange_group(group_id: int) -> dict | None:
    tbl: dict = _cached_table("ev_ex_grp", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "EventCoinExchangeGroupTable.jsonl")))
    r = tbl.get(int(group_id or 0))
    return dict(r) if r else None


def event_exchange_page_rows(group_id: int, page_id: int) -> list[dict]:
    tbl: dict = _cached_table("ev_ex_rows", lambda: _load_group_list_map("EventCoinExchangeTable.jsonl"))
    pid = int(page_id or 1)
    return sorted(
        [dict(r) for r in tbl.get(int(group_id or 0), []) if int(r.get("PageId") or 1) == pid],
        key=lambda d: int(d.get("Id") or 0),
    )


def pack_event_story_row(group_id: int, story_id: int) -> dict | None:
    tbl: dict = _cached_table("pk_ev_story", lambda: _load_group_id_map("PackEventStoryTable.jsonl"))
    r = tbl.get((int(group_id or 0), int(story_id or 0)))
    return dict(r) if r else None


def pack_event_battle_rows(group_id: int) -> list[dict]:
    tbl: dict = _cached_table("pk_ev_battle", lambda: _load_group_list_map("PackEventBattleTable.jsonl"))
    return sorted([dict(r) for r in tbl.get(int(group_id or 0), [])], key=lambda d: int(d.get("Id") or 0))


def daily_story_row(story_id: int) -> dict | None:
    tbl: dict = _cached_table("daily_story", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "DailyStoryTable.jsonl")))
    r = tbl.get(int(story_id or 0))
    return dict(r) if r else None


def evil_castle_row(stage_index: int) -> dict | None:
    tbl: dict = _cached_table("ec_tbl", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "EvilCastleTable.jsonl")))
    r = tbl.get(int(stage_index or 0))
    return dict(r) if r else None


def evil_castle_daily_reward_row(score: int = 0) -> dict | None:
    def _build():
        return sorted(_load_jsonl(os.path.join(COMMON_TABLE_DIR, "EvilCastleDailyRewardTable.jsonl")),
                      key=lambda d: int(d.get("Score") or 0))
    rows: list = _cached_table("ec_daily_rw", _build)
    if not rows:
        return None
    picked = rows[0]
    for r in rows:
        if int(r.get("Score") or 0) <= int(score or 0):
            picked = r
    return dict(picked)


def evil_castle_tower_rows(tower_type: int) -> list[dict]:
    tmap = {
        2: ("ec_greed", "EvilCastleGreedTowerTable.jsonl"),
        3: ("ec_rage", "EvilCastleRageTowerTable.jsonl"),
        4: ("ec_envy", "EvilCastleEnvyTowerTable.jsonl"),
    }
    key, fn = tmap.get(int(tower_type or 2), ("ec_greed", "EvilCastleGreedTowerTable.jsonl"))
    tbl: dict = _cached_table(key, lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, fn)))
    return [dict(tbl[k]) for k in sorted(tbl)]


def clear_evil_castle_rows() -> list[dict]:
    rows: list = _cached_table("ec_clear", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "ClearEvilCastleTable.jsonl")))
    return [dict(r) for r in rows]


def rl_default() -> dict:
    rows: list = _cached_table("rl_def", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "RLDefaultTable.jsonl")))
    return dict(rows[0]) if rows else {}


def rl_level_row(level: int) -> dict | None:
    tbl: dict = _cached_table("rl_lvl", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "RLLevelTable.jsonl")))
    r = tbl.get(int(level or 1))
    return dict(r) if r else None


def rl_floor_rows(group_id: int) -> list[dict]:
    tbl: dict = _cached_table("rl_flr", lambda: _load_group_list_map("RLFloorTable.jsonl"))
    return sorted([dict(r) for r in tbl.get(int(group_id or 1), [])], key=lambda d: int(d.get("Id") or 0))


def rl_room_rows(group_id: int) -> list[dict]:
    tbl: dict = _cached_table("rl_rm", lambda: _load_group_list_map("RLRoomTable.jsonl"))
    return sorted([dict(r) for r in tbl.get(int(group_id or 0), [])], key=lambda d: int(d.get("Id") or 0))


def rl_relic_row(relic_id: int) -> dict | None:
    tbl: dict = _cached_table("rl_relic", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "RLRelicTable.jsonl")))
    r = tbl.get(int(relic_id or 0))
    return dict(r) if r else None


def rl_relic_ids() -> list[int]:
    tbl: dict = _cached_table("rl_relic", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "RLRelicTable.jsonl")))
    return sorted(int(k) for k in tbl)


def rl_relic_mix_result(m1: int, m2: int) -> int | None:
    def _build():
        mp: dict[tuple[int, int], int] = {}
        for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "RLRelicMixTable.jsonl")):
            a = int(r.get("MixMaterialRelicId1") or 0)
            b = int(r.get("MixMaterialRelicId2") or 0)
            res = int(r.get("MixResultRelicId") or 0)
            if a and b and res:
                mp[(min(a, b), max(a, b))] = res
        return mp
    mp: dict = _cached_table("rl_mix", _build)
    return mp.get((min(int(m1), int(m2)), max(int(m1), int(m2))))


def rl_shop_row(shop_id: int) -> dict | None:
    tbl: dict = _cached_table("rl_shop", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "RLShopTable.jsonl")))
    r = tbl.get(int(shop_id or 0))
    return dict(r) if r else None


def rl_growth_row(growth_type: int, level: int) -> dict | None:
    def _build():
        mp: dict[tuple[int, int], dict] = {}
        for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "RLGrowthTable.jsonl")):
            gt = int(r.get("GrowthType") or 0)
            lv = int(r.get("Id") or 0)
            if gt and lv:
                mp[(gt, lv)] = r
        return mp
    mp: dict = _cached_table("rl_growth", _build)
    r = mp.get((int(growth_type or 0), int(level or 1)))
    return dict(r) if r else None


def rl_event_row(group_id: int, event_id: int) -> dict | None:
    tbl: dict = _cached_table("rl_event", lambda: _load_group_id_map("RLEventTable.jsonl"))
    r = tbl.get((int(group_id or 0), int(event_id or 0)))
    return dict(r) if r else None


def rl_event_first_in_group(group_id: int) -> dict | None:
    tbl: dict = _cached_table("rl_event_list", lambda: _load_group_list_map("RLEventTable.jsonl"))
    rows = tbl.get(int(group_id or 0)) or []
    return dict(rows[0]) if rows else None


def rl_reward_rows() -> list[dict]:
    rows: list = _cached_table("rl_rw", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "RLRewardTable.jsonl")))
    return [dict(r) for r in rows]


def monster_hunt_reward_row(group_id: int, level: int) -> dict | None:
    def _build():
        mp: dict[tuple[int, int], dict] = {}
        for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "MonsterHuntRewardTable.jsonl")):
            g = int(r.get("GroupId") or 0)
            lv = int(r.get("Level") or 0)
            if g and lv:
                mp[(g, lv)] = r
        return mp
    mp: dict = _cached_table("mh_rw", _build)
    r = mp.get((int(group_id or 0), int(level or 1)))
    return dict(r) if r else None


def monster_hunt_rank_row(group_id: int = 1, rank: int = 1) -> dict | None:
    tbl: dict = _cached_table("mh_rank", lambda: _load_group_id_map("MonsterHuntRankTable.jsonl"))
    r = tbl.get((int(group_id or 1), int(rank or 1))) or tbl.get((1, 1))
    return dict(r) if r else None


def total_war_default() -> dict:
    rows: list = _cached_table("tw_def", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "TotalWarDefaultTable.jsonl")))
    return dict(rows[0]) if rows else {}


def total_war_reward_row(score: int) -> dict | None:
    def _build():
        return sorted(_load_jsonl(os.path.join(COMMON_TABLE_DIR, "TotalWarRewardTable.jsonl")),
                      key=lambda d: float(d.get("Score") or 0))
    rows: list = _cached_table("tw_rw", _build)
    if not rows:
        return None
    picked = rows[0]
    for r in rows:
        if float(r.get("Score") or 0) <= float(score or 0):
            picked = r
    return dict(picked)


def cafeteria_default() -> dict:
    rows: list = _cached_table("caf_def", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "CafeteriaDefaultTable.jsonl")))
    return dict(rows[0]) if rows else {}


def cafeteria_level_row(level: int) -> dict | None:
    tbl: dict = _cached_table("caf_lvl", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "CafeteriaLevelTable.jsonl")))
    r = tbl.get(int(level or 1))
    return dict(r) if r else None


def cafeteria_max_level() -> int:
    def _build():
        tbl = _load_id_map(os.path.join(COMMON_TABLE_DIR, "CafeteriaLevelTable.jsonl"))
        return max((int(k) for k in tbl), default=1)
    return int(_cached_table("caf_max_lvl", _build))


def _cafeteria_manage_map() -> dict[tuple[int, int], dict]:
    def _build():
        out: dict[tuple[int, int], dict] = {}
        for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "CafeteriaManageTable.jsonl")):
            gid = int(r.get("GroupId") or 0)
            rid = int(r.get("Id") or 0)
            if rid > 0:
                out[(gid, rid)] = r
        return out
    return _cached_table("caf_mng_gid", _build)


def cafeteria_manage_row(group_id: int, manage_id: int | None = None) -> dict | None:
    if manage_id is None:
        gid, mid = 1, int(group_id or 1)
    else:
        gid, mid = int(group_id or 0), int(manage_id or 0)
    r = _cafeteria_manage_map().get((gid, mid))
    return dict(r) if r else None


def cafeteria_manage_rows(group_id: int) -> list[dict]:
    gid = int(group_id or 0)
    rows = [dict(r) for (g, _), r in _cafeteria_manage_map().items() if g == gid]
    rows.sort(key=lambda r: int(r.get("Id") or 0))
    return rows


def cafeteria_manage_last_id(group_id: int) -> int:
    rows = cafeteria_manage_rows(group_id)
    return max((int(r.get("Id") or 0) for r in rows), default=0)


def cafeteria_costume_ids() -> list[int]:
    def _build():
        seen: set[int] = set()
        out: list[int] = []
        for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "CafeteriaCostumeTable.jsonl")):
            cid = int(r.get("CostumeId") or 0)
            if cid > 0 and cid not in seen:
                seen.add(cid)
                out.append(cid)
        return out
    return list(_cached_table("caf_cos_ids", _build))


def cafeteria_costume_row(costume_id: int) -> dict | None:
    def _build():
        return {int(r.get("CostumeId") or 0): r
                for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "CafeteriaCostumeTable.jsonl"))
                if int(r.get("CostumeId") or 0) > 0}
    mp: dict = _cached_table("caf_cos", _build)
    r = mp.get(int(costume_id or 0))
    return dict(r) if r else None


def cafeteria_event_row(group_id: int, event_id: int) -> dict | None:
    tbl: dict = _cached_table("caf_ev", lambda: _load_group_id_map("CafeteriaEventTable.jsonl"))
    r = tbl.get((int(group_id or 0), int(event_id or 0)))
    return dict(r) if r else None


def cafeteria_npc_row(npc_id: int) -> dict | None:
    tbl: dict = _cached_table("caf_npc", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "CafeteriaNpcTable.jsonl")))
    r = tbl.get(int(npc_id or 0))
    return dict(r) if r else None


def dating_default() -> dict:
    rows: list = _cached_table("dat_def", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "DatingDefaultTable.jsonl")))
    return dict(rows[0]) if rows else {}


def dating_costume_rows() -> list[dict]:
    rows: list = _cached_table("dat_cos", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "DatingCostumeTable.jsonl")))
    return [dict(r) for r in rows]


def dating_costume_by_episode_group(ep_group_id: int) -> dict | None:
    egid = int(ep_group_id or 0)
    for r in dating_costume_rows():
        if int(r.get("EpisodeGroupId") or 0) == egid:
            return r
    return None


def dating_episode_group_for_message_group(msg_group_id: int) -> int:
    def _build():
        mp: dict[int, int] = {}
        for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "DatingEpisodeTable.jsonl")):
            egid = int(r.get("GroupId") or 0)
            if egid <= 0:
                continue
            for k in ("DatingMessage1", "DatingMessage2", "DatingMessage3"):
                mg = int(r.get(k) or 0)
                if mg > 0:
                    mp[mg] = egid
        return mp
    mp: dict = _cached_table("dat_msg_ep_map", _build)
    return int(mp.get(int(msg_group_id or 0)) or 0)


def dating_episode_row(group_id: int, ep_id: int) -> dict | None:
    tbl: dict = _cached_table("dat_ep", lambda: _load_group_id_map("DatingEpisodeTable.jsonl"))
    r = tbl.get((int(group_id or 0), int(ep_id or 0)))
    return dict(r) if r else None


def dating_message_row(group_id: int, msg_id: int) -> dict | None:
    tbl: dict = _cached_table("dat_msg", lambda: _load_group_id_map("DatingMessageTable.jsonl"))
    r = tbl.get((int(group_id or 0), int(msg_id or 0)))
    return dict(r) if r else None


def friendship_default() -> dict:
    rows: list = _cached_table("fr_def", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "FriendshipDefaultTable.jsonl")))
    return dict(rows[0]) if rows else {}


def friendship_gift_row(item_type: int, item_id: int) -> dict | None:
    def _build():
        return {(int(r.get("ItemType") or 0), int(r.get("ItemId") or 0)): r
                for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "FriendshipGiftTable.jsonl"))}
    mp: dict = _cached_table("fr_gift", _build)
    r = mp.get((int(item_type or 0), int(item_id or 0)))
    return dict(r) if r else None


def friendship_level_row(costume_id: int, level: int) -> dict | None:
    tbl: dict = _cached_table("fr_lvl", lambda: _load_group_id_map("FriendshipLevelTable.jsonl"))
    r = tbl.get((int(costume_id or 0), int(level or 1)))
    return dict(r) if r else None


def friendship_special_episode_row(group_id: int, ep_id: int) -> dict | None:
    tbl: dict = _cached_table("fr_sep", lambda: _load_group_id_map("FriendshipSpecialEpisodeTable.jsonl"))
    r = tbl.get((int(group_id or 0), int(ep_id or 0)))
    return dict(r) if r else None


def friendship_costume_ids() -> list[int]:
    def _build():
        seen: set[int] = set()
        out: list[int] = []
        for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "FriendshipCostumeTable.jsonl")):
            cid = int(r.get("CostumeId") or r.get("Id") or 0)
            if cid > 0 and cid not in seen:
                seen.add(cid)
                out.append(cid)
        return out
    return list(_cached_table("fr_costume_ids", _build))


def likability_partner_rows() -> list[dict]:
    rows: list = _cached_table("partner_tbl", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "LikabilityPartnerTable.jsonl")))
    return [dict(r) for r in rows]


def myroom_default() -> dict:
    rows: list = _cached_table("mr_def", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "MyRoomDefaultTable.jsonl")))
    return dict(rows[0]) if rows else {}


def myroom_expand_row(room_id: int) -> dict | None:
    tbl: dict = _cached_table("mr_exp", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "MyRoomExpandTable.jsonl")))
    r = tbl.get(int(room_id or 1))
    return dict(r) if r else None


def myroom_item_row(item_id: int) -> dict | None:
    tbl: dict = _cached_table("mr_item", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "MyRoomItemTable.jsonl")))
    r = tbl.get(int(item_id or 0))
    return dict(r) if r else None


def myroom_default_room_ids() -> list[int]:
    tbl: dict = _cached_table("mr_exp", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "MyRoomExpandTable.jsonl")))
    ids = sorted(int(r.get("Id") or 0) for r in tbl.values() if int(r.get("DefaultRoom") or 0) == 1)
    return ids or [1, 2, 3]


def myroom_shop_row(shop_id: int) -> dict | None:
    tbl: dict = _cached_table("mr_shop", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "MyRoomItemShopTable.jsonl")))
    r = tbl.get(int(shop_id or 0))
    return dict(r) if r else None


def avatar_shop_row(shop_id: int) -> dict | None:
    tbl: dict = _cached_table("av_shop", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "AvatarShopTable.jsonl")))
    r = tbl.get(int(shop_id or 0))
    return dict(r) if r else None


def avatar_motion_shop_row(shop_id: int) -> dict | None:
    tbl: dict = _cached_table("av_mshop", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "AvatarMotionShopTable.jsonl")))
    r = tbl.get(int(shop_id or 0))
    return dict(r) if r else None


def idcard_shop_row(shop_id: int) -> dict | None:
    tbl: dict = _cached_table("idc_shop", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "IdCardItemtShopTable.jsonl")))
    r = tbl.get(int(shop_id or 0))
    return dict(r) if r else None


# ------------------------------------------------------------------ Category 1 QOL loaders
def equip_option_alter_row(equip_id: int, group_id: int = 0, opt_id: int = 0) -> dict | None:
    rows: list = _cached_table("eq_opt_alter", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "EquipOptionAlterTable.jsonl")))
    eid, gid, oid = int(equip_id or 0), int(group_id or 0), int(opt_id or 0)
    for r in rows:
        if eid and int(r.get("EquipId") or 0) != eid:
            continue
        if gid and int(r.get("GroupId") or 0) != gid:
            continue
        if oid and int(r.get("Id") or 0) != oid:
            continue
        return dict(r)
    return None


def costume_burst_rows(group_id: int = 0) -> list[dict]:
    rows: list = _cached_table("cos_burst", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "CostumeBurstTable.jsonl")))
    gid = int(group_id or 0)
    return [dict(r) for r in rows if not gid or int(r.get("GroupId") or 0) == gid]


def skyway_field_rows(group_id: int = 0) -> list[dict]:
    rows: list = _cached_table("skyway_field", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "SkyWayFieldTable.jsonl")))
    gid = int(group_id or 0)
    return [dict(r) for r in rows if not gid or int(r.get("GroupId") or 0) == gid]


def skyway_group_ids() -> list[int]:
    rows: list = _cached_table("skyway_field", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "SkyWayFieldTable.jsonl")))
    return sorted({int(r.get("GroupId") or 0) for r in rows if int(r.get("GroupId") or 0) > 0})


def statue_reward_row(statue_id: int) -> dict | None:
    tbl: dict = _cached_table("statue_rw", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "StatueRewardTable.jsonl")))
    r = tbl.get(int(statue_id or 0))
    return dict(r) if r else None


def pack_jam_event_rows() -> list[dict]:
    rows: list = _cached_table("pack_jam", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "PackJamEventTable.jsonl")))
    return [dict(r) for r in rows]


def field_event_default() -> dict:
    rows: list = _cached_table("fe_def", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "FieldEventDefaultTable.jsonl")))
    return dict(rows[0]) if rows else {}


def field_event_monster_rows(group_id: int = 0) -> list[dict]:
    rows: list = _cached_table("fe_mon", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "FieldEventMonsterTable.jsonl")))
    gid = int(group_id or 0)
    return [dict(r) for r in rows if not gid or int(r.get("GroupId") or 0) == gid]


def spine_interaction_point_row(interaction_group_id: int, group_id: int, point_id: int) -> dict | None:
    rows: list = _cached_table("spine_pt", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "SpineInteractionPointTable.jsonl")))
    ig, g, pid = int(interaction_group_id or 0), int(group_id or 0), int(point_id or 0)
    for r in rows:
        if ig and int(r.get("InteractionGroupId") or 0) != ig:
            continue
        if g and int(r.get("GroupId") or 0) != g:
            continue
        if pid and int(r.get("Id") or 0) != pid:
            continue
        return dict(r)
    return None


def dispatch_rows() -> list[dict]:
    rows: list = _cached_table("disp_tbl", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "DispatchTable.jsonl")))
    return [dict(r) for r in rows]


def hunt_dispatch_rows() -> list[dict]:
    rows: list = _cached_table("hdisp_tbl", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "HuntDispatchTable.jsonl")))
    return [dict(r) for r in rows]


def pictorial_book_entries() -> dict[str, list[dict]]:
    def _build():
        files = {
            "char": "CharacterPictorialBookTable.jsonl",
            "costume": "CostumePictorialBookTable.jsonl",
            "equip": "EquipmentPictorialBookTable.jsonl",
            "item": "ItemPictorialBookTable.jsonl",
            "cooking": "CookingPictorialBookTable.jsonl",
            "alchemy": "AlchemyPictorialBookTable.jsonl",
            "talent": "TalentPictorialBookTable.jsonl",
            "special_skin": "SpecialSkinPictorialBookTable.jsonl",
        }
        return {k: _load_jsonl(os.path.join(COMMON_TABLE_DIR, fn)) for k, fn in files.items()}
    return _cached_table("pic_books", _build)


def adventure_group_buff_map() -> dict[int, dict]:
    """加载并缓存 AdventuregroupBuffTable.jsonl（CollectionBuffId -> {StatType, StatValue}）。"""
    tbl: dict = _cached_table(
        "adv_group_buff",
        lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "AdventuregroupBuffTable.jsonl")),
    )
    return tbl


def buff_item_row(item_id: int) -> dict | None:
    tbl: dict = _cached_table("buff_item", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "BuffItemTable.jsonl")))
    r = tbl.get(int(item_id or 0))
    return dict(r) if r else None


def prestige_skin_row(costume_design_id: int) -> dict | None:
    def _build():
        out = {}
        for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "PrestigeSkinTable.jsonl")):
            did = int(r.get("Id") or 0)
            if did:
                out[did] = r
        return out
    mp: dict = _cached_table("pres_skin", _build)
    r = mp.get(int(costume_design_id or 0))
    return dict(r) if r else None


# ------------------------------------------------------------------ Category 2 Side-games loaders
def fishing_fish_rows() -> list[dict]:
    rows: list = _cached_table("fish_rows", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "FishingFishTable.jsonl")))
    return [dict(r) for r in rows]


def fishing_fish_row(fish_id: int) -> dict | None:
    tbl: dict = _cached_table("fish_by_id", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "FishingFishTable.jsonl")))
    r = tbl.get(int(fish_id or 0))
    return dict(r) if r else None


def fishing_buy_item_row(group_id: int, item_id: int) -> dict | None:
    tbl: dict = _cached_table("fish_buy", lambda: _load_group_id_map("FishingBuyItemTable.jsonl"))
    r = tbl.get((int(group_id or 0), int(item_id or 0)))
    return dict(r) if r else None


def fishing_boat_row(level: int) -> dict | None:
    tbl: dict = _cached_table("fish_boat", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "FishingBoatTable.jsonl")))
    r = tbl.get(int(level or 1))
    return dict(r) if r else None


def life_action_artifact_rows() -> list[dict]:
    rows: list = _cached_table("la_art", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "LifeActionArtifactTable.jsonl")))
    return [dict(r) for r in rows]


def life_action_artifact_row(art_id: int) -> dict | None:
    tbl: dict = _cached_table("la_art_by_id", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "LifeActionArtifactTable.jsonl")))
    r = tbl.get(int(art_id or 0))
    return dict(r) if r else None


def avatar_char_row(char_id: int) -> dict | None:
    tbl: dict = _cached_table("avatar_char_by_id", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "AvatarCharTable.jsonl")))
    r = tbl.get(int(char_id or 0))
    return dict(r) if r else None


def avatar_set_row(set_id: int) -> dict | None:
    tbl: dict = _cached_table("avatar_set_by_id", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "AvatarSetTable.jsonl")))
    r = tbl.get(int(set_id or 0))
    return dict(r) if r else None


def equip_rank_change_row(item_id: int) -> dict | None:
    tbl: dict = _cached_table("equip_rank_chg_by_id", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "EquipmentRankChangeItemTable.jsonl")))
    r = tbl.get(int(item_id or 0))
    return dict(r) if r else None


def equip_rank_change_for_cash_product(group_id: int, product_id: int) -> list[int] | None:
    if int(group_id or 0) <= 0 or int(product_id or 0) <= 0:
        return None
    cp = cash_product_row(int(group_id), int(product_id))
    bid = int((cp or {}).get("RandomboxId") or 0)
    if bid <= 0:
        return None
    rb = random_box_row(bid)
    rgid = int((rb or {}).get("RewardGroupId") or 0)
    rg = reward_group(rgid) if rgid > 0 else None
    if not rg:
        return None
    types = rg.get("ItemType") or []
    ids = rg.get("ItemId") or []
    for idx, t in enumerate(types):
        if int(t or 0) == 69 and idx < len(ids):
            erc = equip_rank_change_row(int(ids[idx] or 0))
            if erc and isinstance(erc.get("RankType"), list) and len(erc["RankType"]) >= 3:
                return [int(x) for x in erc["RankType"][:3]]
    return None


def life_action_stage_row(stage_id: int) -> dict | None:
    tbl: dict = _cached_table("la_stage", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "LifeActionStageTable.jsonl")))
    r = tbl.get(int(stage_id or 1))
    return dict(r) if r else None


def life_cook_row(cook_id: int) -> dict | None:
    tbl: dict = _cached_table("life_cook", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "LifeCookTable.jsonl")))
    r = tbl.get(int(cook_id or 0))
    return dict(r) if r else None


def life_shop_item_row(group_id: int, item_id: int) -> dict | None:
    tbl: dict = _cached_table("life_shop", lambda: _load_group_id_map("LifeShopTable.jsonl"))
    r = tbl.get((int(group_id or 0), int(item_id or 0)))
    return dict(r) if r else None


def ib_dungeon_row(dungeon_id: int) -> dict | None:
    tbl: dict = _cached_table("ib_dgn", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "IBDungeonTable.jsonl")))
    r = tbl.get(int(dungeon_id or 0))
    return dict(r) if r else None


def ib_equip_rows() -> list[dict]:
    rows: list = _cached_table("ib_eq", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "IBEquipItemTable.jsonl")))
    return [dict(r) for r in rows]


def mg_bingo_row(bid: int) -> dict | None:
    tbl: dict = _cached_table("mg_bingo", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "MiniGameBingoTable.jsonl")))
    r = tbl.get(int(bid or 0))
    return dict(r) if r else None


def mg_board_row(bid: int) -> dict | None:
    tbl: dict = _cached_table("mg_board", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "MiniGameBoardTable.jsonl")))
    r = tbl.get(int(bid or 0))
    return dict(r) if r else None


def mg_roulette_row(rid: int) -> dict | None:
    tbl: dict = _cached_table("mg_roul", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "MiniGameRouletteTable.jsonl")))
    r = tbl.get(int(rid or 0))
    return dict(r) if r else None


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
