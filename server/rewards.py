# -*- coding: utf-8 -*-
"""统一发放出口 —— 任何回给客户端的奖励，都必须先写进存档。

为什么要有这个模块
------------------
以前各处直接拼 `RewardInfoBundle` 塞进响应，于是出现过：
  * PackInGameInfo 的首次进入奖励（150 钻石）只回响应、没落库 → 重启就丢
  * QuestTable 的奖励档位被全量累加 → 每个任务多发 3.5 倍金币
这类 bug 的共同点是「发了就走过程」。所以把发放收敛到一个入口：

    applied = rewards.grant([{"Type": 4, "Id": 0, "Count": 1500}], source="quest")
    resp_bundle = rewards.to_bundle(applied)

`grant()` 的语义：
  * 先应用（写 ItemInfo / CharInfo / CostumeInfo），再返回给客户端看的条目；
  * 返回的条目是「本次新增」，不是累计值（客户端奖励弹窗要显示增量）；
  * 全部改动一次性 `mark_dirty` + `save()`，失败会抛异常而不是静默吞掉。

奖励类型（来自官方 RewardDBInfo）：
    3  = FreeJewelry（免费钻石，Id 恒 0）
    4  = Gold（金币，Id 恒 0）
    6  = Char（角色，Id = 角色 Id）
    11 = Costume（服装，Id = 服装 Id）
    其它 = 普通道具/材料，按 (Type, Id) 合并计数
"""
from __future__ import annotations

import traceback

from state.player import player

REWARD_TYPE_CHAR = 6
REWARD_TYPE_COSTUME = 11

_ITEM_SECTIONS = ("ItemInfo", "CharInfo", "CostumeInfo")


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


def _ensure_costume(char_id: int, costume_id: int, char_inven: int) -> int:
    costumes = _costume_section()["CostumeInfo"]
    for c in costumes:
        if int(c.get("Id") or 0) == costume_id:
            return int(c.get("InvenIndex") or 0)
    inven = player.next_inven_index()
    costumes.append({"InvenIndex": inven, "Id": costume_id,
                     "UseChar": int(char_inven), "Level": 1, "TimeValue": 0})
    return inven


def grant_one(entry: dict) -> dict:
    """发一条奖励并写进状态，返回给客户端看的条目（本次新增）。"""
    rtype = int(entry.get("Type") or 0)
    rid = int(entry.get("Id") or 0)
    count = int(entry.get("Count") or 0)
    # 角色/服装是"拥有型"奖励，官方表里通常不写 Count；缺省按 1 件处理
    if rtype in (REWARD_TYPE_CHAR, REWARD_TYPE_COSTUME) and count <= 0:
        count = 1
    if count <= 0:
        return {}

    # ---- 角色：连默认服装一起给
    if rtype == REWARD_TYPE_CHAR:
        chars = _char_section()["CharInfo"]
        exist = next((c for c in chars if int(c.get("Id") or 0) == rid), None)
        if exist:
            return {"InvenIndex": int(exist.get("InvenIndex") or 0), "Id": rid,
                    "Type": rtype, "Count": 1}
        inven = player.next_inven_index()
        costume_inven = _ensure_costume(rid, rid * 10 + 1, inven)
        chars.append({
            "InvenIndex": inven, "Id": rid, "Hp": 1000, "Level": 1,
            "UseCostume": costume_inven, "TalentLevel": 1, "SolidarityReward": 1,
            "ExpiryTime": 18446744073677151616,
            "ConnectPotentialCostume": rid * 10 + 1,
        })
        return {"InvenIndex": inven, "Id": rid, "Type": rtype, "Count": 1}

    # ---- 服装：挂到对应角色（服装 Id 约定 charId*10+1）
    if rtype == REWARD_TYPE_COSTUME:
        exists = next((c for c in _costume_section()["CostumeInfo"]
                       if int(c.get("Id") or 0) == rid), None)
        if exists:
            return {"InvenIndex": int(exists.get("InvenIndex") or 0), "Id": rid,
                    "Type": rtype, "Count": 1}
        char_id = rid // 10
        char = next((c for c in _char_section()["CharInfo"]
                     if int(c.get("Id") or 0) == char_id), None)
        char_inven = int(char["InvenIndex"]) if char else 0
        inven = player.next_inven_index()
        _costume_section()["CostumeInfo"].append(
            {"InvenIndex": inven, "Id": rid, "UseChar": char_inven,
             "Level": 1, "TimeValue": 0})
        return {"InvenIndex": inven, "Id": rid, "Type": rtype, "Count": 1}

    # ---- 其余：道具/材料/货币，按 (Type, Id) 合并
    items = _item_section()["ItemInfo"]
    for it in items:
        if int(it.get("Id") or 0) == rid and int(it.get("Type") or 0) == rtype:
            it["Count"] = int(it.get("Count") or 0) + count
            return {"InvenIndex": int(it.get("InvenIndex") or 0), "Id": rid,
                    "Type": rtype, "Count": count}
    inven = player.next_inven_index()
    items.append({"InvenIndex": inven, "Id": rid, "Type": rtype, "Count": count})
    return {"InvenIndex": inven, "Id": rid, "Type": rtype, "Count": count}


def to_bundle(applied: list[dict]) -> dict:
    """把已应用的条目按客户端要的 bundle 结构分组。"""
    bundle: dict = {}
    for e in applied:
        if not e:
            continue
        t = int(e.get("Type") or 0)
        kind = ("CharInfo" if t == REWARD_TYPE_CHAR
                else "CostumeInfo" if t == REWARD_TYPE_COSTUME
                else "ItemInfo")
        bundle.setdefault(kind, []).append(e)
    return bundle


def grant(entries: list[dict], *, source: str = "", save: bool = True) -> dict:
    """统一发放入口：写状态 → 返回 bundle。任何异常都会抛出，绝不静默丢奖励。

    save=False 时只改内存、不落库，由调用方在同一个事务里一起保存
    （任务通关/卡带首入这种「进度与奖励必须同生共死」的场景）。
    """
    applied = []
    try:
        for e in entries:
            got = grant_one(e)
            if got:
                applied.append(got)
        player.mark_dirty(*_ITEM_SECTIONS, save=save)
    except Exception:
        traceback.print_exc()
        raise
    bundle = to_bundle(applied)
    if source:
        print(f"[rewards] {source}: 发放 {len(applied)} 项 -> "
              f"{ {k: len(v) for k, v in bundle.items()} }"
              + ("" if save else "（延后落库）"))
    return bundle


def empty_bundle() -> dict:
    """非空但无实际奖励的 bundle（客户端对 null 会 NRE）。"""
    return {"ItemInfo": [{"Id": 0, "Type": 4, "Count": 0}]}
