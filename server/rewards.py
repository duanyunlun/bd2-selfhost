# -*- coding: utf-8 -*-
"""统一发放出口 —— 任何回给客户端的奖励，都必须先写进存档。

为什么要有这个模块
------------------
以前各处直接拼 `RewardInfoBundle` 塞进响应，于是出现过：
  * PackInGameInfo 的首次进入奖励（150 钻石）只回响应、没落库 → 重启就丢
  * QuestTable 的奖励档位被全量累加 → 每个任务多发 3.5 倍金币
  * 角色/服装直接按 `charId*10+1` 硬算，且返回给 bundle 的不是 CharDBInfo / CostumeDBInfo

所以把发放收敛到一个入口：

    bundle = rewards.grant([{"Type": 11, "Id": 60901, "Count": 1}], source="mail")

`grant()` 的语义：
  * 通过导出表（CharTable / CostumeTable / NameTextTable）精确关联角色与服装；
  * 先应用（写 ItemInfo / CharInfo / CostumeInfo），再返回符合 RewardDBInfoBundle proto 的字典：
      - CharInfo: 完整 CharDBInfo
      - CostumeInfo: 完整 CostumeDBInfo（首次发放 Level=0）
      - ItemAutoUpgradeInfo: 重复服装自动突破 +1（上限 CostumeTable.MaxLevel）
      - ItemInfo / ViewItemInfo: 普通道具、货币与增量展示
  * 全部改动一次性 `mark_dirty` + `save()`，失败会抛异常而不是静默吞掉。

奖励类型（来自官方 RewardDBInfo）：
    3  = FreeJewelry（免费钻石，Id 恒 0）
    4  = Gold（金币，Id 恒 0）
    6  = Char（角色，Id = 角色 Id）
    11 = Costume（服装，Id = 服装 Id）
    其它 = 普通道具/材料，按 (Type, Id) 合并计数
"""
from __future__ import annotations

import json
import os
import traceback

from protocol import now_ms
from state.player import player

REWARD_TYPE_CHAR = 6
REWARD_TYPE_COSTUME = 11

SENTINEL_EXPIRY = 18446744073677151616
DEFAULT_MAX_COSTUME_LEVEL = 5

COMMON_TABLE_DIR = r"D:\BD2SelfHost\analysis\export\common"
_ITEM_SECTIONS = ("ItemInfo", "CharInfo", "CostumeInfo")

_tables_cache: dict | None = None


def _load_jsonl(path: str) -> list[dict]:
    if not os.path.exists(path):
        return []
    rows = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    rows.append(json.loads(line))
    except Exception as e:
        print(f"[rewards] 读取表失败 {path}: {e}")
    return rows


def _ensure_tables() -> dict:
    """惰性加载并缓存角色、服装与中文名映射表。"""
    global _tables_cache
    if _tables_cache is not None:
        return _tables_cache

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
    _tables_cache = {
        "names": names,
        "char_by_id": char_by_id,
        "base_by_uid": base_by_uid,
        "costume_by_id": costume_by_id,
        "playable": playable,
        "max_level_by_group": max_level_by_group,
    }
    return _tables_cache


def playable_costumes() -> list[dict]:
    """返回所有可游玩服装目录（共约 193 件，含角色与中文名）。"""
    return [dict(r) for r in _ensure_tables()["playable"]]


def char_row_for_id(char_id: int) -> dict | None:
    return _ensure_tables()["char_by_id"].get(int(char_id))


def base_char_for_unique(uid: int) -> dict | None:
    return _ensure_tables()["base_by_uid"].get(int(uid))


def costume_row_for_id(costume_id: int) -> dict | None:
    return _ensure_tables()["costume_by_id"].get(int(costume_id))


def unique_char_id_of(char_id: int) -> int:
    row = char_row_for_id(char_id)
    if row and row.get("UniqueCharId") is not None:
        return int(row["UniqueCharId"])
    return 0


def max_level_for_char(char_id: int) -> int:
    """按 CharTable.CharGrowthId 查 CharLevelTable 允许的最大等级，防止客户端查表崩溃。"""
    tables = _ensure_tables()
    row = tables["char_by_id"].get(int(char_id))
    if row:
        gid = int(row.get("CharGrowthId") or 0)
        mx = tables["max_level_by_group"].get(gid)
        if mx:
            return int(mx)
    return 20


def sanitize_char_levels() -> int:
    """把存档 CharInfo 里超出 CharLevelTable 上限的 Level 钳制到合法范围，返回修正数。"""
    fixed = 0
    for c in _char_section()["CharInfo"]:
        cid = int(c.get("Id") or 0)
        mx = max_level_for_char(cid)
        lv = int(c.get("Level") or 1)
        clamped = min(max(lv, 1), mx)
        if clamped != lv:
            c["Level"] = clamped
            fixed += 1
    return fixed


def _char_section() -> dict:
    sec = player.data["sections"].setdefault("CharInfo", {})
    sec.setdefault("CharInfo", [])
    return sec


def _costume_section() -> dict:
    sec = player.data["sections"].setdefault("CostumeInfo", {})
    sec.setdefault("CostumeInfo", [])
    return sec


def _item_section() -> dict:
    sec = player.data["sections"].setdefault("ItemInfo", {})
    sec.setdefault("ItemInfo", [])
    return sec


def _find_owned_char(target_char_id: int, target_uid: int) -> dict | None:
    chars = _char_section()["CharInfo"]
    for c in chars:
        cid = int(c.get("Id") or 0)
        if cid == target_char_id:
            return c
        if target_uid and unique_char_id_of(cid) == target_uid:
            return c
    return None


def _find_owned_costume(costume_id: int) -> dict | None:
    for c in _costume_section()["CostumeInfo"]:
        if int(c.get("Id") or 0) == int(costume_id):
            return c
    return None


def _build_char_db(char_id: int, costume_inven: int, connect_costume_id: int,
                   char_row: dict | None = None) -> dict:
    hp = 100
    if char_row and char_row.get("HealthValue"):
        hp = max(int(round(float(char_row["HealthValue"]))), 1)
    return {
        "InvenIndex": player.next_inven_index(),
        "Id": int(char_id),
        "Hp": hp,
        "Level": 1,
        "UseCostume": int(costume_inven),
        "TalentLevel": 1,
        "SolidarityReward": 1,
        "ExpiryTime": SENTINEL_EXPIRY,
        "ConnectPotentialCostume": int(connect_costume_id),
    }


def _build_costume_db(costume_id: int, char_inven: int, level: int = 0) -> dict:
    return {
        "InvenIndex": player.next_inven_index(),
        "Id": int(costume_id),
        "Level": int(level),
        "UseChar": int(char_inven),
        "TimeValue": now_ms(),
    }


def _upgrade_costume(existing: dict, costume_id: int, max_level: int,
                     count: int, bundle: dict) -> int:
    """将已拥有的服装递增升级并返回成功升级的次数。"""
    upgraded = 0
    for _ in range(count):
        before = int(existing.get("Level") or 0)
        if before >= max_level:
            print(f"[rewards] 服装 {costume_id} 已满破 Level={before}/{max_level}，跳过多余重复")
            break
        after = before + 1
        existing["Level"] = after
        bundle.setdefault("ItemAutoUpgradeInfo", []).append({
            "InvenIndex": int(existing.get("InvenIndex") or 0),
            "ItemType": REWARD_TYPE_COSTUME,
            "ItemId": int(costume_id),
            "BeforeLevel": before,
            "AfterLevel": after,
        })
        bundle.setdefault("ViewItemInfo", []).append({
            "Id": int(costume_id),
            "Type": REWARD_TYPE_COSTUME,
            "Count": 1,
        })
        upgraded += 1
    return upgraded


def _grant_costume(costume_id: int, count: int, bundle: dict) -> None:
    """发放服装（Type=11）：若角色未拥有则一并解锁角色；重复服装走 ItemAutoUpgradeInfo。"""
    costume_id = int(costume_id)
    count = max(int(count or 1), 1)
    co_row = costume_row_for_id(costume_id)
    uid = int(co_row.get("UseUniqueCharId") or 0) if co_row else 0
    max_lv = int(co_row.get("MaxLevel") or DEFAULT_MAX_COSTUME_LEVEL) if co_row else DEFAULT_MAX_COSTUME_LEVEL
    base_ch = base_char_for_unique(uid) if uid else None
    target_char_id = int(base_ch["Id"]) if base_ch else (costume_id // 10)
    if not uid and base_ch is None:
        ch_row = char_row_for_id(target_char_id)
        if ch_row:
            base_ch = ch_row
            uid = int(ch_row.get("UniqueCharId") or 0)

    chars = _char_section()["CharInfo"]
    costumes = _costume_section()["CostumeInfo"]

    char_obj = _find_owned_char(target_char_id, uid)
    cos_obj = _find_owned_costume(costume_id)
    remaining = count

    if char_obj is None:
        if cos_obj is None:
            cos_inven = player.next_inven_index()
            connect_id = int((base_ch or {}).get("DefaultCostumeId") or costume_id)
            char_obj = _build_char_db(target_char_id, cos_inven, connect_id, base_ch)
            cos_obj = {
                "InvenIndex": cos_inven,
                "Id": costume_id,
                "Level": 0,
                "UseChar": int(char_obj["InvenIndex"]),
                "TimeValue": now_ms(),
            }
            chars.append(char_obj)
            costumes.append(cos_obj)
            bundle.setdefault("CharInfo", []).append(dict(char_obj))
            bundle.setdefault("CostumeInfo", []).append(dict(cos_obj))
            bundle.setdefault("ViewItemInfo", []).append({
                "Id": costume_id, "Type": REWARD_TYPE_COSTUME, "Count": 1,
            })
            remaining -= 1
        else:
            connect_id = int((base_ch or {}).get("DefaultCostumeId") or costume_id)
            char_obj = _build_char_db(target_char_id, int(cos_obj["InvenIndex"]), connect_id, base_ch)
            cos_obj["UseChar"] = int(char_obj["InvenIndex"])
            chars.append(char_obj)
            bundle.setdefault("CharInfo", []).append(dict(char_obj))
    elif cos_obj is None:
        cos_obj = _build_costume_db(costume_id, int(char_obj["InvenIndex"]), level=0)
        costumes.append(cos_obj)
        bundle.setdefault("CostumeInfo", []).append(dict(cos_obj))
        bundle.setdefault("ViewItemInfo", []).append({
            "Id": costume_id, "Type": REWARD_TYPE_COSTUME, "Count": 1,
        })
        remaining -= 1

    if remaining > 0 and cos_obj is not None:
        _upgrade_costume(cos_obj, costume_id, max_lv, remaining, bundle)


def _grant_char(char_id: int, count: int, bundle: dict) -> None:
    """发放角色（Type=6）：若未拥有则连同默认服装一起解锁，构造合法 CharDBInfo/CostumeDBInfo。"""
    char_id = int(char_id)
    count = max(int(count or 1), 1)
    ch_row = char_row_for_id(char_id)
    uid = int(ch_row.get("UniqueCharId") or 0) if ch_row else 0
    base_ch = base_char_for_unique(uid) if uid else ch_row
    target_char_id = int(base_ch["Id"]) if base_ch else char_id
    default_costume_id = int((ch_row or {}).get("DefaultCostumeId")
                             or (base_ch or {}).get("DefaultCostumeId")
                             or (target_char_id * 10 + 1))

    chars = _char_section()["CharInfo"]
    costumes = _costume_section()["CostumeInfo"]
    co_row = costume_row_for_id(default_costume_id)
    max_lv = int(co_row.get("MaxLevel") or DEFAULT_MAX_COSTUME_LEVEL) if co_row else DEFAULT_MAX_COSTUME_LEVEL

    char_obj = _find_owned_char(target_char_id, uid)
    cos_obj = _find_owned_costume(default_costume_id)

    if char_obj is None:
        if cos_obj is None:
            cos_inven = player.next_inven_index()
            char_obj = _build_char_db(target_char_id, cos_inven, default_costume_id, base_ch)
            cos_obj = {
                "InvenIndex": cos_inven,
                "Id": default_costume_id,
                "Level": 0,
                "UseChar": int(char_obj["InvenIndex"]),
                "TimeValue": now_ms(),
            }
            chars.append(char_obj)
            costumes.append(cos_obj)
            bundle.setdefault("CharInfo", []).append(dict(char_obj))
            bundle.setdefault("CostumeInfo", []).append(dict(cos_obj))
            bundle.setdefault("ViewItemInfo", []).append({
                "Id": default_costume_id, "Type": REWARD_TYPE_COSTUME, "Count": 1,
            })
        else:
            char_obj = _build_char_db(target_char_id, int(cos_obj["InvenIndex"]), default_costume_id, base_ch)
            cos_obj["UseChar"] = int(char_obj["InvenIndex"])
            chars.append(char_obj)
            bundle.setdefault("CharInfo", []).append(dict(char_obj))
        if count > 1 and cos_obj is not None:
            _upgrade_costume(cos_obj, default_costume_id, max_lv, count - 1, bundle)
        return

    # 已拥有角色：优先补齐/突破默认服装，若已满破则保持回传已有 CharInfo 以兼容旧调用
    if cos_obj is None:
        cos_obj = _build_costume_db(default_costume_id, int(char_obj["InvenIndex"]), level=0)
        costumes.append(cos_obj)
        bundle.setdefault("CostumeInfo", []).append(dict(cos_obj))
        bundle.setdefault("ViewItemInfo", []).append({
            "Id": default_costume_id, "Type": REWARD_TYPE_COSTUME, "Count": 1,
        })
        if count > 1:
            _upgrade_costume(cos_obj, default_costume_id, max_lv, count - 1, bundle)
        return

    upgraded = _upgrade_costume(cos_obj, default_costume_id, max_lv, count, bundle)
    if upgraded == 0 and "CharInfo" not in bundle:
        bundle.setdefault("CharInfo", []).append(dict(char_obj))


def _grant_item(rtype: int, rid: int, count: int, bundle: dict) -> dict:
    items = _item_section()["ItemInfo"]
    view = {"Id": int(rid), "Type": int(rtype), "Count": int(count)}
    for it in items:
        if int(it.get("Id") or 0) == rid and int(it.get("Type") or 0) == rtype:
            it["Count"] = int(it.get("Count") or 0) + count
            entry = {"InvenIndex": int(it.get("InvenIndex") or 0), "Id": int(rid),
                     "Type": int(rtype), "Count": int(count)}
            bundle.setdefault("ItemInfo", []).append(entry)
            bundle.setdefault("ViewItemInfo", []).append(view)
            return entry
    inven = player.next_inven_index()
    items.append({"InvenIndex": inven, "Id": int(rid), "Type": int(rtype), "Count": int(count)})
    entry = {"InvenIndex": inven, "Id": int(rid), "Type": int(rtype), "Count": int(count)}
    bundle.setdefault("ItemInfo", []).append(entry)
    bundle.setdefault("ViewItemInfo", []).append(view)
    return entry


def grant_one(entry: dict) -> dict:
    """发一条普通奖励（兼容单条返回；角色/服装建议直接使用 grant() 获取完整 bundle）。"""
    rtype = int(entry.get("Type") or 0)
    rid = int(entry.get("Id") or 0)
    count = int(entry.get("Count") or 0)
    if rtype in (REWARD_TYPE_CHAR, REWARD_TYPE_COSTUME) and count <= 0:
        count = 1
    if count <= 0:
        return {}
    bundle: dict = {}
    if rtype == REWARD_TYPE_CHAR:
        _grant_char(rid, count, bundle)
        rows = bundle.get("CharInfo") or bundle.get("CostumeInfo") or []
        return dict(rows[0]) if rows else {}
    if rtype == REWARD_TYPE_COSTUME:
        _grant_costume(rid, count, bundle)
        rows = bundle.get("CostumeInfo") or bundle.get("ItemAutoUpgradeInfo") or []
        return dict(rows[0]) if rows else {}
    return _grant_item(rtype, rid, count, bundle)


def to_bundle(applied: list[dict]) -> dict:
    """兼容旧辅助接口：把单条条目列表归类到 bundle。"""
    bundle: dict = {}
    for e in applied:
        if not e:
            continue
        if "BeforeLevel" in e and "AfterLevel" in e:
            bundle.setdefault("ItemAutoUpgradeInfo", []).append(e)
            continue
        if "UseCostume" in e or "ConnectPotentialCostume" in e:
            bundle.setdefault("CharInfo", []).append(e)
            continue
        if "UseChar" in e and "Type" not in e:
            bundle.setdefault("CostumeInfo", []).append(e)
            continue
        t = int(e.get("Type") or 0)
        kind = ("CharInfo" if t == REWARD_TYPE_CHAR
                else "CostumeInfo" if t == REWARD_TYPE_COSTUME
                else "ItemInfo")
        bundle.setdefault(kind, []).append(e)
    return bundle


def grant(entries: list[dict], *, source: str = "", save: bool = True) -> dict:
    """统一发放入口：写状态 → 返回 RewardDBInfoBundle。任何异常都会抛出，绝不静默丢奖励。

    save=False 时只改内存、不落库，由调用方在同一个事务里一起保存
    （任务通关/卡带首入/邮件领取这种「进度与奖励必须同生共死」的场景）。
    """
    bundle: dict = {}
    try:
        for e in entries:
            rtype = int(e.get("Type") or 0)
            rid = int(e.get("Id") or 0)
            count = int(e.get("Count") or 0)
            if rtype in (REWARD_TYPE_CHAR, REWARD_TYPE_COSTUME) and count <= 0:
                count = 1
            if count <= 0:
                continue
            if rtype == REWARD_TYPE_CHAR:
                _grant_char(rid, count, bundle)
            elif rtype == REWARD_TYPE_COSTUME:
                _grant_costume(rid, count, bundle)
            else:
                _grant_item(rtype, rid, count, bundle)
        player.mark_dirty(*_ITEM_SECTIONS, save=save)
    except Exception:
        traceback.print_exc()
        raise
    if source:
        summary = {k: len(v) for k, v in bundle.items() if k != "ViewItemInfo"}
        print(f"[rewards] {source}: 发放 {summary}" + ("" if save else "（延后落库）"))
    return bundle


def empty_bundle() -> dict:
    """非空但无实际奖励的 bundle（客户端对 null 会 NRE）。"""
    return {"ItemInfo": [{"Id": 0, "Type": 4, "Count": 0}]}
