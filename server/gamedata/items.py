# -*- coding: utf-8 -*-
"""道具、装备、商店、随机箱、炼金、料理、天赋与抽卡静态配表查询。"""
from __future__ import annotations

import os
import random

from ._core import (
    COMMON_TABLE_DIR,
    _cached_table,
    _ensure_tables,
    _load_group_id_map,
    _load_group_list_map,
    _load_id_map,
    _load_jsonl,
    local_text,
)
from .roster import base_char_for_unique, costume_row, playable_costumes
import gamedata._core as _core


def _cooking_table() -> dict[int, dict]:
    if _core._cooking_cache is not None:
        return _core._cooking_cache
    with _core._lock:
        if _core._cooking_cache is None:
            _core._cooking_cache = _load_id_map(os.path.join(COMMON_TABLE_DIR, "CookingTable.jsonl"))
        return _core._cooking_cache


def cooking_row(recipe_id: int) -> dict | None:
    return _cooking_table().get(int(recipe_id or 0))


def _reward_group_table() -> dict[int, dict]:
    if _core._reward_group_cache is not None:
        return _core._reward_group_cache
    with _core._lock:
        if _core._reward_group_cache is None:
            _core._reward_group_cache = _load_id_map(os.path.join(COMMON_TABLE_DIR, "RewardGroupTable.jsonl"))
        return _core._reward_group_cache


def reward_group(group_id: int) -> dict | None:
    return _reward_group_table().get(int(group_id or 0))


def _talent_skill_table() -> dict[tuple[int, int], dict]:
    if _core._talent_skill_cache is not None:
        return _core._talent_skill_cache
    with _core._lock:
        if _core._talent_skill_cache is None:
            out: dict[tuple[int, int], dict] = {}
            for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "TalentSkillTable.jsonl")):
                gid = int(r.get("GroupId") or 0)
                lid = int(r.get("Id") or 0)
                if gid and lid:
                    out[(gid, lid)] = r
            _core._talent_skill_cache = out
        return _core._talent_skill_cache


def talent_skill_row(group_id: int, talent_level: int = 1) -> dict | None:
    """按 (GroupId, Id) 查询 TalentSkillTable，等级越界时回退到同组最大可用等级或 Id=1。"""
    ts = _talent_skill_table()
    gid = int(group_id or 0)
    if gid <= 0:
        return None
    lv = max(1, int(talent_level or 1))
    row = ts.get((gid, lv))
    if row:
        return dict(row)
    cands = [r for (g, _), r in ts.items() if g == gid]
    if not cands:
        return None
    lower = [r for r in cands if int(r.get("Id") or 0) <= lv]
    if lower:
        return dict(max(lower, key=lambda r: int(r.get("Id") or 0)))
    return dict(min(cands, key=lambda r: int(r.get("Id") or 0)))


def talent_skill_catalyst(group_id: int, talent_level: int = 1) -> tuple[int, int]:
    """返回 (CatalystValue, GetExp)，按 TalentSkillTable 查询。"""
    ts = _talent_skill_table()
    lv = max(1, int(talent_level or 1))
    row = ts.get((int(group_id or 705), lv)) or ts.get((705, lv)) or ts.get((705, 1))
    if not row:
        return (1, 1)
    return (max(0, int(row.get("CatalystValue") or 0)), max(0, int(row.get("GetExp") or 0)))


def _random_box_table() -> dict[int, dict]:
    if _core._random_box_cache is not None:
        return _core._random_box_cache
    with _core._lock:
        if _core._random_box_cache is None:
            _core._random_box_cache = _load_id_map(os.path.join(COMMON_TABLE_DIR, "RandomBoxTable.jsonl"))
        return _core._random_box_cache


def random_box_row(box_id: int) -> dict | None:
    return _random_box_table().get(int(box_id or 0))


def is_direct_random_box(box_id: int) -> bool:
    """判断 RandomBox 是否作为实物道具进入背包（可堆叠实物箱 StackCount>0 或自选箱 rg.DropType==2），
    否则为商店/发奖打包壳，应开奖直发内容。"""
    box = random_box_row(box_id)
    if not box:
        return True
    rg = reward_group(int(box.get("RewardGroupId") or 0))
    return (
        int(box.get("StackCount") or 0) > 0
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


def _shop_tables() -> tuple[list[dict], dict[int, list[dict]], dict[tuple[int, int], dict]]:
    if _core._shop_cache is not None:
        return _core._shop_cache
    with _core._lock:
        if _core._shop_cache is None:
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
            _core._shop_cache = (shops, by_shop, by_key)
        return _core._shop_cache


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
    if _core._sell_item_cache is not None:
        return _core._sell_item_cache
    with _core._lock:
        if _core._sell_item_cache is None:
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
            _core._sell_item_cache = (by_id, by_type_id)
        return _core._sell_item_cache


def sell_item_row(sell_id: int = 0, item_type: int = 0, item_id: int = 0) -> dict | None:
    by_id, by_ti = _sell_item_tables()
    if int(sell_id or 0) > 0 and int(sell_id) in by_id:
        return by_id[int(sell_id)]
    if int(item_type or 0) > 0:
        return by_ti.get((int(item_type), int(item_id or 0)))
    return None


def alchemy_row(alchemy_id: int) -> dict | None:
    tbl: dict = _cached_table("alchemy", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "AlchemyTable.jsonl")))
    return tbl.get(int(alchemy_id or 0))


def alchemy_upgrade_by_result(result_item_type: int, result_item_id: int) -> dict | None:
    """按产出 (ResultItemType, ResultItemId) 反查炼金升阶配方（AlchemyCategory == 1）。"""
    def _build() -> dict[tuple[int, int], dict]:
        mp: dict[tuple[int, int], dict] = {}
        for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "AlchemyTable.jsonl")):
            if int(r.get("AlchemyCategory") or 0) != 1:
                continue
            rt = int(r.get("ResultItemType") or 8)
            ri = int(r.get("ResultItemId") or 0)
            if rt > 0 and ri > 0 and (rt, ri) not in mp:
                mp[(rt, ri)] = r
        return mp

    mp: dict[tuple[int, int], dict] = _cached_table("alchemy_upgrade_by_res", _build)
    row = mp.get((int(result_item_type or 0), int(result_item_id or 0)))
    return dict(row) if row is not None else None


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


def equip_option_row(group_id: int, option_id: int) -> dict | None:
    """按 (GroupId, Id) 查询 EquipmentOptionTable 行。"""
    gid, oid = int(group_id or 0), int(option_id or 0)
    if gid <= 0 or oid <= 0:
        return None
    tbl: dict = _cached_table("equip_opt", lambda: _load_group_list_map("EquipmentOptionTable.jsonl"))
    for row in tbl.get(gid, []):
        if int(row.get("Id") or 0) == oid:
            return dict(row)
    return None


def equip_option_valid(group_id: int, option_id: int) -> bool:
    """校验现有词条是否属于指定组，不以抽取权重判断合法性。"""
    gid, oid = int(group_id or 0), int(option_id or 0)
    if gid <= 0 or oid <= 0:
        return False
    tbl: dict = _cached_table("equip_opt", lambda: _load_group_list_map("EquipmentOptionTable.jsonl"))
    return any(int(row.get("Id") or 0) == oid for row in tbl.get(gid, []))


def equip_max_ranks(rank_group_id: int, sub_count: int = 3) -> list[int]:
    """取三槽各自的最高 1-based 档位，未开放的副词条槽保持 0。"""
    gid = int(rank_group_id or 0)
    tbl: dict = _cached_table("equip_rank", lambda: _load_group_id_map("EquipmentRankTable.jsonl"))
    ranks = []
    for slot in range(1, 4):
        row = tbl.get((gid, slot)) or tbl.get((gid, 1)) or {}
        ranks.append(len(row.get("RankValue") or []) or 4)
    return normalize_equip_ranks(ranks, gid, sub_opt_count=sub_count)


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


def resource_row(item_id: int) -> dict | None:
    """查询 ResourceTable.jsonl 原始行。"""
    tbl: dict = _cached_table("resource", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "ResourceTable.jsonl")))
    r = tbl.get(int(item_id or 0))
    return dict(r) if r else None


def progression_equip_catalog() -> dict[str, list[int]]:
    """复用邮件目录的名称清洗、图鉴专属判定和同名最优档筛选。"""
    from .catalogs import mail_catalog_items

    result: dict[str, list[int]] = {"exclusive": [], "regular_ur4": [], "regular_ur3": []}
    for item in mail_catalog_items("equip"):
        if item["Grade"] != 4:
            continue
        quality = item["Quality"]
        if item["Sub"] == "exclusive" and quality == 3:
            result["exclusive"].append(item["Id"])
        elif item["Sub"] == "regular" and quality in (2, 3):
            result["regular_ur4" if quality == 3 else "regular_ur3"].append(item["Id"])
    for ids in result.values():
        ids.sort()
    return result


def progression_item_catalog() -> dict[str, list[dict]]:
    """从已清洗的邮件目录按白名单选取常驻道具；料理和图样独立发放。"""
    from .catalogs import mail_catalog_items

    result: dict[str, list[dict]] = {"core": [], "food": [], "patterns": []}
    counts = {8: 9999, 14: 10, 69: 99, 5: 9999, 7: 1}
    for item in mail_catalog_items("material") + mail_catalog_items("food"):
        typ, iid = item["Type"], item["Id"]
        if typ not in counts:
            continue
        category = "food" if typ in (5, 7) else "core"
        if typ == 8:
            sort_type = int((resource_row(iid) or {}).get("SortType") or 0)
            if sort_type == 7:
                category = "patterns"
            elif not (
                sort_type == 3
                or (sort_type == 4 and iid != 602)
                or (sort_type == 8 and (iid in {1, 2, 10, 16, 17, 1002, 1003, 1004} or iid >= 7000))
                or (sort_type == 9 and iid == 1000)
            ):
                continue
        result[category].append({"Type": typ, "Id": iid, "DefaultCount": counts[typ], "Name": item["Name"]})
    for rows in result.values():
        rows.sort(key=lambda row: (row["Type"], row["Id"]))
    return result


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


def gacha_rate_display_rows(group_id: int) -> list[dict]:
    def _build():
        by_grp: dict[int, list[dict]] = {}
        for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "GachaRateDisplayTable.jsonl")):
            gid = int(r.get("GachaGroupId") or 0)
            if gid > 0:
                by_grp.setdefault(gid, []).append(r)
        return by_grp
    mp: dict = _cached_table("gacha_rate_display", _build)
    return [dict(r) for r in mp.get(int(group_id or 0), [])]


def gacha_costume_pools_by_element() -> dict[int, dict[int, list[int]]]:
    def _build():
        pools: dict[int, dict[int, list[int]]] = {
            el: {5: [], 4: [], 3: []} for el in range(5)
        }
        for c in playable_costumes():
            g = int(c.get("Grade") or 0)
            cid = int(c.get("CostumeId") or 0)
            row = costume_row(cid) or {}
            uid = int(row.get("UseUniqueCharId") or 0)
            base_ch = base_char_for_unique(uid) if uid > 0 else None
            if not cid or g not in (3, 4, 5) or base_ch is None:
                continue
            el = int(base_ch.get("Element") or 0)
            pools.setdefault(el, {5: [], 4: [], 3: []})[g].append(cid)
        for el in pools:
            for g in pools[el]:
                pools[el][g].sort()
        return pools
    cached: dict = _cached_table("gacha_costume_pools_by_element", _build)
    return {el: {g: list(ids) for g, ids in gmap.items()} for el, gmap in cached.items()}


def gacha_exclusive_equip_pools_by_char_grade() -> dict[int, dict[int, list[int]]]:
    def _build():
        pools: dict[int, dict[int, list[int]]] = {
            eg: {5: [], 4: [], 3: []} for eg in (4, 3, 2)
        }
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
            eg = int(row.get("Grade") or 0)
            if eid_i not in pic_ids or puid <= 0 or quality != 3 or eg not in pools:
                continue
            base_ch = base_char_for_unique(puid)
            if base_ch is None:
                continue
            cg = int(base_ch.get("Grade") or 0)
            if cg in (3, 4, 5):
                pools[eg][cg].append(eid_i)
        for eg in pools:
            for cg in pools[eg]:
                pools[eg][cg].sort()
        return pools
    cached: dict = _cached_table("gacha_excl_equip_pools_by_char_grade", _build)
    return {eg: {cg: list(ids) for cg, ids in cmap.items()} for eg, cmap in cached.items()}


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
            gsub = int(row.get("GachaSubType") or 0)
            # 跳过 Step-Up 进阶抽卡子阶段（GachaSubType=4），避免进入普通 ScheduleInfo 造成重复与点击崩溃
            if gsub == 4:
                continue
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
            ntid = int(row.get("GachaNameTextId") or 0)
            raw_title = str(names.get(ntid) or local_text(ntid) or "").strip()
            kind_label = "专武池" if gtype == 2 else ("服装池" if gtype == 1 else "特殊池")
            category = "equip" if gtype == 2 else ("costume" if gtype == 1 else "special")
            title = raw_title or (f"{pickup_name} ({kind_label})" if pickup_name else f"卡池 #{gid} ({kind_label})")
            img = str(row.get("GachaBannerImage") or "").strip()
            bg = str(row.get("GachaBannerBg") or "").strip()
            has_banner_art = bool(img and bg and ("dummy" not in img.lower()) and ("dummy" not in bg.lower()))
            out.append({
                "GroupId": gid,
                "GachaType": gtype,
                "GachaSubType": gsub,
                "Category": category,
                "PickUpItemId": pickup,
                "PickUpName": pickup_name,
                "Title": title,
                "HasBannerArt": has_banner_art,
                "BannerImage": img,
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


def random_box_text(text_id: int) -> str:
    tid = int(text_id or 0)
    if tid <= 0:
        return ""
    tbl: dict = _cached_table("random_box_text", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "RandomBoxTextTable.jsonl")))
    r = tbl.get(tid)
    if not r:
        return ""
    return str(r.get("TextCn") or r.get("TextTw") or r.get("Text") or "")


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


def buff_item_row(item_id: int) -> dict | None:
    tbl: dict = _cached_table("buff_item", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "BuffItemTable.jsonl")))
    r = tbl.get(int(item_id or 0))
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

