# -*- coding: utf-8 -*-
"""角色、服装、招募、图鉴、至臻皮肤与形象装扮静态配表查询。"""
from __future__ import annotations

import os

from ._core import (
    CHAR_NAMES_TSV,
    COMMON_TABLE_DIR,
    _cached_table,
    _ensure_tables,
    _load_group_id_map,
    _load_group_list_map,
    _load_id_map,
    _load_jsonl,
)
import gamedata._core as _core


def char_names_tsv() -> dict[int, str]:
    if _core._char_names_cache is not None:
        return _core._char_names_cache
    out: dict[int, str] = {}
    try:
        with open(CHAR_NAMES_TSV, encoding="utf-8") as f:
            for line in f:
                parts = line.rstrip("\n").split("\t")
                if len(parts) >= 2 and parts[0].isdigit():
                    out.setdefault(int(parts[0]), parts[1])
    except Exception:
        pass
    _core._char_names_cache = out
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


def char_growth_grade(char_id: int) -> int:
    """角色当前养成星级（CharTable.Growthgrade，1..5），对应升星/ClassUp 进度。"""
    row = char_row(char_id)
    return int((row or {}).get("Growthgrade") or 1)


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


def playable_unique_char_ids() -> list[int]:
    return sorted({int(r["UniqueCharId"]) for r in playable_costumes() if int(r.get("UniqueCharId") or 0) > 0})


def char_max_star_id(char_id: int) -> int:
    """最多沿 NextCharId 前进十次；断链、环路或超限时保留原角色。"""
    start = cid = int(char_id)
    seen = set()
    for _ in range(11):
        row = char_row(cid)
        if not row or cid in seen:
            return start
        seen.add(cid)
        next_id = int(row.get("NextCharId") or 0)
        if next_id <= 0:
            return cid
        cid = next_id
    return start


def char_max_talent_level(char_id: int) -> int:
    from .items import talent_row

    tid = int((char_row(char_id) or {}).get("TalentId") or 0)
    talent = talent_row(tid) if tid > 0 else None
    return max(1, int((talent or {}).get("MaxLevel") or 1))


def char_imprint_max_levels(unique_char_id: int) -> tuple[int, int, int]:
    awake = char_awake_row(unique_char_id) or {}
    tbl = _cached_table("char_imprint", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "CharImprintTable.jsonl")))

    def _level(slot: int) -> int:
        imprint = tbl.get(int(awake.get(f"ImprintSlot{slot}") or 0)) or {}
        return len(imprint.get("GrowthId") or []) or 10

    return _level(1), _level(2), _level(3)


def solidarity_max_level() -> int:
    def _build() -> int:
        return max(_load_id_map(os.path.join(COMMON_TABLE_DIR, "SolidarityLevelTable.jsonl")), default=10)

    return _cached_table("solidarity_max_level", _build)


def costume_node_ids(group_id: int) -> list[int]:
    def _build() -> dict[int, list[int]]:
        nodes = _cached_table("costume_node", lambda: _load_group_id_map("CostumeNodeTable.jsonl"))
        groups: dict[int, list[int]] = {}
        for gid, nid in nodes:
            groups.setdefault(gid, []).append(nid)
        for ids in groups.values():
            ids.sort()
        return groups

    return list(_cached_table("costume_node_ids", _build).get(int(group_id or 0), []))


def base_char_table() -> list[dict]:
    if _core._base_char_table_cache is not None:
        return [dict(r) for r in _core._base_char_table_cache]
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
    _core._base_char_table_cache = rows
    return [dict(r) for r in rows]


def cooking_talent_group_for_char(char_id: int) -> int:
    row = char_row(char_id)
    if row and row.get("TalentId") is not None:
        return int(row["TalentId"])
    return 705


def char_level_row(group_id: int, level: int) -> dict | None:
    tbl: dict = _cached_table("char_level", lambda: _load_group_id_map("CharLevelTable.jsonl"))
    row = tbl.get((int(group_id or 0), int(level or 1)))
    return dict(row) if row else None


def char_level_need_exp(group_id: int, level: int) -> int:
    row = char_level_row(group_id, level)
    return max(0, int((row or {}).get("LevelupExp") or 0))


def char_growth_row(growth_id: int) -> dict | None:
    tbl: dict = _cached_table("char_growth", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "CharGrowthTable.jsonl")))
    return tbl.get(int(growth_id or 0))


def char_awake_row(awake_id: int) -> dict | None:
    tbl: dict = _cached_table("char_awake", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "CharAwakeTable.jsonl")))
    return tbl.get(int(awake_id or 0))


def char_imprint_row(imprint_id: int) -> dict | None:
    tbl: dict = _cached_table("char_imprint", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "CharImprintTable.jsonl")))
    row = tbl.get(int(imprint_id or 0))
    return dict(row) if row else None


def char_awake_growth_row(growth_id: int) -> dict | None:
    tbl: dict = _cached_table("char_awake_growth", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "CharAwakeGrowthTable.jsonl")))
    row = tbl.get(int(growth_id or 0))
    return dict(row) if row else None


def costume_node_row(group_id: int, node_id: int) -> dict | None:
    tbl: dict = _cached_table("costume_node", lambda: _load_group_id_map("CostumeNodeTable.jsonl"))
    return tbl.get((int(group_id or 0), int(node_id or 0)))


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


def char_group_rows(group_id: int) -> list[dict]:
    """按 GroupId 返回 CharGroupTable 记录（按 Id 升序）。"""
    gid = int(group_id or 0)
    if gid <= 0:
        return []
    tbl: dict = _cached_table("char_group", lambda: _load_group_list_map("CharGroupTable.jsonl"))
    return sorted([dict(r) for r in tbl.get(gid, [])], key=lambda d: int(d.get("Id") or 0))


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
            "id_card": "IdCardpictorialBookTable.jsonl",
        }
        return {k: _load_jsonl(os.path.join(COMMON_TABLE_DIR, fn)) for k, fn in files.items()}
    return _cached_table("pic_books", _build)


def prestige_skin_rows() -> list[dict]:
    rows = _cached_table("pres_skin_rows", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "PrestigeSkinTable.jsonl")))
    return [dict(r) for r in rows]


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


def costume_burst_rows(group_id: int = 0) -> list[dict]:
    rows: list = _cached_table("cos_burst", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "CostumeBurstTable.jsonl")))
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


def avatar_char_row(char_id: int) -> dict | None:
    tbl: dict = _cached_table("avatar_char_by_id", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "AvatarCharTable.jsonl")))
    r = tbl.get(int(char_id or 0))
    return dict(r) if r else None


def avatar_set_row(set_id: int) -> dict | None:
    tbl: dict = _cached_table("avatar_set_by_id", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "AvatarSetTable.jsonl")))
    r = tbl.get(int(set_id or 0))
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

