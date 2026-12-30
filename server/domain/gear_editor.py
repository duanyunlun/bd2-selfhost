# -*- coding: utf-8 -*-
"""管理台「装备编辑」：只修改角色已穿戴的装备，不新增、不删除、不换人。"""
from __future__ import annotations

import gamedata
from gamedata._core import _cached_table, _ensure_tables, _load_group_id_map, _load_group_list_map
from gamedata.catalogs import _EQUIP_QUALITY_LABEL, _EQUIP_SLOT_LABEL
from store.repos import account_repo, economy_repo, roster_repo
from store.uow import UnitOfWork

# 客户端 Define_CharStatOption
STAT_NAMES = {
    1: "生命力", 2: "生命力%", 3: "攻击力", 4: "攻击力%", 5: "魔法力", 6: "魔法力%",
    7: "防御力%", 8: "魔法抵抗力%", 9: "暴击率", 10: "暴击伤害", 11: "水属性伤害", 12: "火属性伤害",
    13: "风属性伤害", 14: "光属性伤害", 15: "暗属性伤害", 16: "水属性抗性", 17: "火属性抗性",
    18: "风属性抗性", 19: "全属性伤害", 20: "全属性抗性",
}
FLAT_STATS = {1, 3, 5}


def _int(v, label: str) -> int:
    if isinstance(v, bool) or not isinstance(v, int):
        raise ValueError(f"{label} 必须为整数")
    return v


def _option_rows(group_id: int) -> list[dict]:
    tbl = _cached_table("equip_opt", lambda: _load_group_list_map("EquipmentOptionTable.jsonl"))
    return tbl.get(int(group_id or 0)) or []


def _rank_values(group_id: int) -> list[list[int]]:
    """三条副词条各档位的精炼分，例如 [1,2,3,4] / [2,4,6,8] / [3,6,9,12]。"""
    tbl = _cached_table("equip_rank", lambda: _load_group_id_map("EquipmentRankTable.jsonl"))
    return [[int(x or 0) for x in ((tbl.get((group_id, i)) or tbl.get((group_id, 1)) or {}).get("RankValue") or [1, 2, 3, 4])]
            for i in (1, 2, 3)]


def _options(group_id: int) -> list[dict]:
    out = []
    for r in _option_rows(group_id):
        oid = int(r.get("Id") or 0)
        out.append({
            "id": oid, "name": STAT_NAMES.get(oid, f"属性#{oid}"), "flat": oid in FLAT_STATS,
            "base": float(r.get("DefaultValue") or 0), "growth": float(r.get("GrowthValue") or 0),
            "levels": [float(x or 0) for x in (r.get("LevelValue") or [])],
            "ranks": [[float(x or 0) for x in (r.get(f"RankValue{i}") or [])] for i in (1, 2, 3)],
        })
    return sorted(out, key=lambda x: x["id"])


def _sub_slots(level: int, row: dict) -> int:
    """副词条在 +3 / +6 / +9 各开放一条，与强化逻辑一致。"""
    return min(level // 3, len(row.get("SubOptionGroupId") or []))


def _describe(eq: dict, names: dict) -> dict:
    base = gamedata.ensure_equip_base(eq.get("BaseInfo"))
    row = gamedata.equip_row(base["Id"]) or {}
    rgid = int(row.get("RankGroupId") or 0)
    owner = gamedata.base_char_for_unique(int(row.get("PrivateUniqueCharId") or 0)) or {}
    priv = base["PrivateOption"]
    return {
        "inven": int(eq["InvenIndex"]), "id": base["Id"],
        "name": names.get(int(row.get("ItemNameTextId") or 0)) or f"装备#{base['Id']}",
        "slot": _EQUIP_SLOT_LABEL.get(row.get("SlotType"), "装备"), "slot_type": int(row.get("SlotType") or 0),
        "grade": int(row.get("Grade") or 1), "quality": _EQUIP_QUALITY_LABEL.get(int(row.get("QualityType") or 0), ""),
        "exclusive": names.get(int(owner.get("CharNameTextId") or 0), "") if owner else "",
        "level": base["Level"], "max_level": int(row.get("MaxLevel") or 9),
        "main": [int(o.get("Id") or 0) for o in base["MainOption"]],
        "sub": [int(o.get("Id") or 0) for o in base["SubOption"]],
        "ranks": [int(x or 0) for x in base["Rank"]][:3],
        "main_options": [_options(int(g)) for g in row.get("MainOptionGroupId") or []],
        "sub_options": [_options(int(g)) for g in row.get("SubOptionGroupId") or []],
        "rank_values": _rank_values(rgid),
        "private": next((o for o in _options(priv["GroupId"]) if o["id"] == priv["Id"]), None),
    }


def list_equipped(account_id: int) -> dict:
    names = _ensure_tables()["names"]
    worn: dict[int, list[dict]] = {}
    for eq in economy_repo.list_equips(account_id):
        if int(eq.get("UseChar") or 0) > 0:
            worn.setdefault(int(eq["UseChar"]), []).append(_describe(eq, names))
    chars = []
    for ch in roster_repo.list_chars(account_id):
        gear = worn.get(int(ch["InvenIndex"]))
        if not gear:
            continue
        crow = gamedata.char_row(int(ch["Id"])) or {}
        gear.sort(key=lambda g: (g["slot_type"], g["inven"]))
        chars.append({
            "inven": int(ch["InvenIndex"]), "level": int(ch.get("Level") or 1),
            "name": names.get(int(crow.get("CharNameTextId") or 0)) or f"角色#{ch['Id']}", "gear": gear,
        })
    chars.sort(key=lambda c: (-len(c["gear"]), -c["level"], c["name"]))
    return {"account_id": int(account_id), "chars": chars}


def _pick(ids, groups: list, count: int, label: str) -> list[dict]:
    if not isinstance(ids, list) or len(ids) != count:
        raise ValueError(f"{label}数量应为 {count}")
    out = []
    for i, oid in enumerate(ids):
        gid = int(groups[i])
        if not gamedata.equip_option_valid(gid, _int(oid, label)):
            raise ValueError(f"第 {i + 1} 条{label}不适用于这件装备")
        out.append({"GroupId": gid, "Id": oid})
    return out


def edit_equipped(account_id: int, body: dict) -> dict:
    """校验并就地修改一件已穿戴装备；before 与存档不一致（例如游戏内刚改过）时拒绝。"""
    inven = _int(body.get("inven"), "装备编号")
    with UnitOfWork(account_id):
        eq = economy_repo.get_equip(account_id, inven)
        if not eq:
            raise ValueError("找不到这件装备，请刷新")
        if int(eq.get("UseChar") or 0) != _int(body.get("char"), "角色编号") or not eq.get("UseChar"):
            raise ValueError("这件装备已不在该角色身上，请刷新")
        names = _ensure_tables()["names"]
        cur = _describe(eq, names)
        if body.get("before") != {k: cur[k] for k in ("level", "main", "sub", "ranks")}:
            raise ValueError("这件装备在别处已被修改，请刷新后再试")
        row = gamedata.equip_row(cur["id"])
        if not row:
            raise ValueError("未知装备，无法编辑")
        level = _int(body.get("level"), "强化等级")
        if not 0 <= level <= cur["max_level"]:
            raise ValueError(f"强化等级应为 0 到 {cur['max_level']}")
        n = _sub_slots(level, row)
        mains, subs = row.get("MainOptionGroupId") or [], row.get("SubOptionGroupId") or []
        base = gamedata.ensure_equip_base(eq["BaseInfo"])
        base["Level"] = level
        base["MainOption"] = _pick(body.get("main"), mains, len(mains), "主词条")
        base["SubOption"] = _pick(body.get("sub"), subs, n, "副词条")
        ranks = body.get("ranks")
        if not isinstance(ranks, list) or len(ranks) != n:
            raise ValueError(f"精炼档位数量应为 {n}")
        for i, r in enumerate(ranks):
            if not 1 <= _int(r, "精炼档位") <= len(cur["rank_values"][i]):
                raise ValueError(f"第 {i + 1} 条精炼档位超出范围")
        base["Rank"] = ranks + [0] * (3 - n)
        # 作废游戏内未确认的洗练结果，避免之后覆盖本次修改
        if account_repo.get_flag(account_id, f"equip_reroll:{inven}"):
            account_repo.set_flag(account_id, f"equip_reroll:{inven}", "")
        saved = economy_repo.upsert_equip(account_id, {**eq, "BaseInfo": base})
        return _describe(saved, names)
