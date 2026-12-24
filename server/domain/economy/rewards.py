# -*- coding: utf-8 -*-
"""统一发奖管线（角色/服装/装备/道具/图鉴/至臻皮肤/管理员发放）。"""
from __future__ import annotations

import gamedata
from store.repos import account_repo, economy_repo, roster_repo
from store.uow import UnitOfWork

from .currencies import (
    DEFAULT_MAX_COSTUME_LEVEL,
    EXTRA_USER_CURRENCY_FIELD,
    PROFILE_CURRENCY_COL,
    REWARD_TYPE_CATALYST,
    REWARD_TYPE_CHAR,
    REWARD_TYPE_COLLECTION,
    REWARD_TYPE_CONTENT_TICKET,
    REWARD_TYPE_COOKING_RECIPE,
    REWARD_TYPE_COSTUME,
    REWARD_TYPE_EQUIP,
    REWARD_TYPE_FOOD,
    REWARD_TYPE_FREE_JEWELRY,
    REWARD_TYPE_GOLD,
    REWARD_TYPE_JEWELRY,
    REWARD_TYPE_LOBBY_DECO,
    REWARD_TYPE_MILEAGE,
    REWARD_TYPE_MY_ROOM_TROPHY,
    REWARD_TYPE_PRESTIGE_SKIN,
    REWARD_TYPE_QUEST_ITEM,
    REWARD_TYPE_RANDOM_BOX,
    REWARD_TYPE_RESOURCE,
    SENTINEL_EXPIRY,
    _add_extra_user_currency,
    _add_profile_currency,
    _now_ms,
    empty_bundle,
)


def _find_owned_char(chars: list[dict], target_char_id: int, target_uid: int) -> dict | None:
    for c in chars:
        cid = int(c.get("Id") or 0)
        if cid == target_char_id:
            return c
        if target_uid and gamedata.unique_char_id(cid) == target_uid:
            return c
    return None


def _pictorial_ints(v) -> list[int]:
    if isinstance(v, list):
        return [int(x) for x in v if int(x or 0) > 0]
    iv = int(v or 0)
    return [iv] if iv > 0 else []


def _pictorial_entries_for_char(account_id: int, char_id: int) -> list[dict]:
    books = gamedata.pictorial_book_entries()
    owned_uids = {
        gamedata.unique_char_id(int(c.get("Id") or 0))
        for c in roster_repo.list_chars(account_id)
    } - {0}
    target_uid = gamedata.unique_char_id(int(char_id or 0))
    crow = gamedata.char_row(int(char_id or 0)) or {}
    target_tid = int(crow.get("TalentId") or 0)
    out: list[dict] = []
    if target_uid > 0:
        owned_uids.add(target_uid)
        for r in books.get("char", []):
            req_uids = _pictorial_ints(r.get("CharId"))
            if req_uids and target_uid in req_uids and all(u in owned_uids for u in req_uids):
                eid = int(r.get("Id") or 0)
                if eid > 0:
                    out.append({"Id": 1, "GroupId": eid})
    if target_tid > 0:
        for r in books.get("talent", []):
            if target_tid in _pictorial_ints(r.get("TalentId")):
                eid = int(r.get("Id") or 0)
                if eid > 0:
                    out.append({"Id": 2, "GroupId": eid})
    return out


def _pictorial_entries_for_costume(costume_id: int) -> list[dict]:
    cid = int(costume_id or 0)
    if cid <= 0:
        return []
    out: list[dict] = []
    for r in gamedata.pictorial_book_entries().get("costume", []):
        if cid in _pictorial_ints(r.get("CostumeID")):
            eid = int(r.get("Id") or 0)
            if eid > 0:
                out.append({"Id": 7, "GroupId": eid})
    return out


def _pictorial_entry_for_equip(equip_id: int) -> dict | None:
    eid_i = int(equip_id or 0)
    if eid_i <= 0:
        return None
    for r in gamedata.pictorial_book_entries().get("equip", []):
        if eid_i in _pictorial_ints(r.get("EquipmentId")):
            gid = int(r.get("Id") or 0)
            if gid > 0:
                return {"Id": 3, "GroupId": gid}
    return None


SEC_PICTORIAL_UNLOCKED = "pictorial:unlocked"


def _persist_pictorial_unlock(
    account_id: int,
    group_key: str,
    entry_ids: list[int] | None = None,
    *,
    costume_levels: dict[int, int] | None = None,
) -> None:
    """持久化图鉴解锁记录，防止装备分解或道具消耗后重登丢失点亮状态。"""
    from store import repo

    if group_key == "costume":
        clean_lv = {int(k): int(v) for k, v in (costume_levels or {}).items() if int(k) > 0 and int(v) >= 0}
        if not clean_lv:
            return
        books = dict(repo.get_section(account_id, SEC_PICTORIAL_UNLOCKED) or {})
        levels = dict(books.get("costume") or {})
        changed = False
        for eid, lv in clean_lv.items():
            sk = str(eid)
            prev = int(levels.get(sk, -1))
            if lv > prev:
                levels[sk] = lv
                changed = True
        if changed:
            books["costume"] = levels
            repo.save_section(account_id, SEC_PICTORIAL_UNLOCKED, books)
        return

    clean_ids = {int(x) for x in (entry_ids or []) if int(x or 0) > 0}
    if not clean_ids:
        return
    books = dict(repo.get_section(account_id, SEC_PICTORIAL_UNLOCKED) or {})
    cur = {int(x) for x in (books.get(group_key) or []) if int(x or 0) > 0}
    if clean_ids.issubset(cur):
        return
    books[group_key] = sorted(cur | clean_ids)
    repo.save_section(account_id, SEC_PICTORIAL_UNLOCKED, books)


def _persist_pictorial_entries(account_id: int, entries: list[dict], *, costume_level: int = 0) -> None:
    by_key: dict[str, list[int]] = {}
    cos_levels: dict[int, int] = {}
    for e in entries:
        mid = int(e.get("Id") or 0)
        gid = int(e.get("GroupId") or 0)
        if gid <= 0:
            continue
        if mid == 1:
            by_key.setdefault("char", []).append(gid)
        elif mid == 2:
            by_key.setdefault("talent", []).append(gid)
        elif mid == 3:
            by_key.setdefault("equip", []).append(gid)
        elif mid == 4:
            by_key.setdefault("cooking", []).append(gid)
        elif mid == 5:
            by_key.setdefault("item", []).append(gid)
        elif mid == 6:
            by_key.setdefault("alchemy", []).append(gid)
        elif mid == 7:
            cos_levels[gid] = max(cos_levels.get(gid, -1), int(costume_level))
        elif mid == 8:
            by_key.setdefault("special_skin", []).append(gid)
        elif mid == 9:
            by_key.setdefault("id_card", []).append(gid)
    for k, ids in by_key.items():
        _persist_pictorial_unlock(account_id, k, ids)
    if cos_levels:
        _persist_pictorial_unlock(account_id, "costume", costume_levels=cos_levels)


def _pictorial_entry_for_special_skin(skin_id: int) -> list[int]:
    sid = int(skin_id or 0)
    if sid <= 0:
        return []
    out: list[int] = []
    for r in gamedata.pictorial_book_entries().get("special_skin", []):
        if sid in _pictorial_ints(r.get("PrestigeSkin")):
            eid = int(r.get("Id") or 0)
            if eid > 0:
                out.append(eid)
    return out


def _pictorial_entry_for_id_card(item_id: int) -> list[int]:
    iid = int(item_id or 0)
    if iid <= 0:
        return []
    out: list[int] = []
    for r in gamedata.pictorial_book_entries().get("id_card", []):
        if int(r.get("Type") or 0) == 4 and int(r.get("Id") or 0) == iid:
            out.append(iid)
    return out


def _pictorial_entry_for_item(item_type: int, item_id: int) -> dict | None:
    it, iid = int(item_type or 0), int(item_id or 0)
    if iid <= 0:
        return None
    books = gamedata.pictorial_book_entries()
    if it == REWARD_TYPE_COOKING_RECIPE:
        for r in books.get("cooking", []):
            if iid in _pictorial_ints(r.get("CookingId")):
                gid = int(r.get("Id") or 0)
                if gid > 0:
                    return {"Id": 4, "GroupId": gid}
    elif it == REWARD_TYPE_QUEST_ITEM:
        for r in books.get("item", []):
            if int(r.get("Category") or 0) == 1 and iid in _pictorial_ints(r.get("ItemId")):
                gid = int(r.get("Id") or 0)
                if gid > 0:
                    return {"Id": 5, "GroupId": gid}
    elif it == REWARD_TYPE_RESOURCE:
        for r in books.get("alchemy", []):
            if iid in _pictorial_ints(r.get("ItemId")):
                gid = int(r.get("Id") or 0)
                if gid > 0:
                    return {"Id": 6, "GroupId": gid}
    elif it == REWARD_TYPE_COLLECTION:
        for r in books.get("item", []):
            if int(r.get("Category") or 0) == 0 and iid in _pictorial_ints(r.get("ItemId")):
                gid = int(r.get("Id") or 0)
                if gid > 0:
                    return {"Id": 5, "GroupId": gid}
    return None


def _build_char_db(account_id: int, char_id: int, costume_inven: int,
                   connect_costume_id: int, char_row: dict | None = None) -> dict:
    hp = 100
    if char_row and char_row.get("HealthValue"):
        hp = max(int(round(float(char_row["HealthValue"]))), 1)
    return {
        "InvenIndex": account_repo.next_inven_index(account_id),
        "Id": int(char_id),
        "Hp": hp,
        "Level": 1,
        "UseCostume": int(costume_inven),
        "TalentLevel": 1,
        "SolidarityReward": 1,
        "ExpiryTime": SENTINEL_EXPIRY,
        "ConnectPotentialCostume": int(connect_costume_id),
    }


def _upgrade_costume(account_id: int, existing: dict, costume_id: int,
                     max_level: int, count: int, bundle: dict) -> int:
    upgraded = 0
    for _ in range(count):
        before = int(existing.get("Level") or 0)
        if before >= max_level:
            mtype, mcnt = gamedata.costume_mileage_reward(costume_id)
            _grant_item(account_id, mtype, 0, mcnt, bundle)
            bundle.setdefault("ItemAutoExchangeInfo", []).append({
                "OriginalItemType": REWARD_TYPE_COSTUME,
                "OriginalItemId": int(costume_id),
                "OriginalItemCount": 1,
                "ExchangeItemType": int(mtype),
                "ExchangeItemId": 0,
                "ExchangeItemCount": int(mcnt),
                "SortId": 0,
            })
            continue
        after = before + 1
        existing["Level"] = after
        roster_repo.update_costume_fields(account_id, int(existing["InvenIndex"]), level=after)
        pic_cos = _pictorial_entries_for_costume(costume_id)
        if pic_cos:
            _persist_pictorial_entries(account_id, pic_cos, costume_level=after)
        bundle.setdefault("ItemAutoUpgradeInfo", []).append({
            "InvenIndex": int(existing["InvenIndex"]),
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


def _grant_costume(account_id: int, costume_id: int, count: int, bundle: dict) -> None:
    costume_id = int(costume_id)
    count = max(int(count or 1), 1)
    co_row = gamedata.costume_row(costume_id)
    uid = int(co_row.get("UseUniqueCharId") or 0) if co_row else 0
    max_lv = int(co_row.get("MaxLevel") or DEFAULT_MAX_COSTUME_LEVEL) if co_row else DEFAULT_MAX_COSTUME_LEVEL
    base_ch = gamedata.base_char_for_unique(uid) if uid else None
    target_char_id = int(base_ch["Id"]) if base_ch else (costume_id // 10)
    if not uid and base_ch is None:
        ch_row = gamedata.char_row(target_char_id)
        if ch_row:
            base_ch = ch_row
            uid = int(ch_row.get("UniqueCharId") or 0)

    chars = roster_repo.list_chars(account_id)
    costumes = roster_repo.list_costumes(account_id)
    char_obj = _find_owned_char(chars, target_char_id, uid)
    cos_obj = next((c for c in costumes if int(c.get("Id") or 0) == costume_id), None)
    remaining = count

    if char_obj is None:
        if cos_obj is None:
            cos_inven = account_repo.next_inven_index(account_id)
            connect_id = int((base_ch or {}).get("DefaultCostumeId") or costume_id)
            char_obj = _build_char_db(account_id, target_char_id, cos_inven, connect_id, base_ch)
            char_obj = roster_repo.upsert_char(account_id, char_obj)
            cos_obj = roster_repo.upsert_costume(account_id, {
                "InvenIndex": cos_inven,
                "Id": costume_id,
                "Level": 0,
                "UseChar": int(char_obj["InvenIndex"]),
                "TimeValue": _now_ms(),
            })
            char_bundle = dict(char_obj)
            pic_char = _pictorial_entries_for_char(account_id, target_char_id)
            if pic_char:
                char_bundle["PictorialbookInfo"] = pic_char
                _persist_pictorial_entries(account_id, pic_char)
            cos_bundle = dict(cos_obj)
            pic_cos = _pictorial_entries_for_costume(costume_id)
            if pic_cos:
                cos_bundle["PictorialbookInfo"] = pic_cos
                _persist_pictorial_entries(account_id, pic_cos, costume_level=0)
            bundle.setdefault("CharInfo", []).append(char_bundle)
            bundle.setdefault("CostumeInfo", []).append(cos_bundle)
            bundle.setdefault("ViewItemInfo", []).append({
                "Id": costume_id, "Type": REWARD_TYPE_COSTUME, "Count": 1,
            })
            remaining -= 1
        else:
            connect_id = int((base_ch or {}).get("DefaultCostumeId") or costume_id)
            char_obj = _build_char_db(account_id, target_char_id, int(cos_obj["InvenIndex"]), connect_id, base_ch)
            char_obj = roster_repo.upsert_char(account_id, char_obj)
            roster_repo.update_costume_fields(account_id, int(cos_obj["InvenIndex"]), use_char=int(char_obj["InvenIndex"]))
            char_bundle = dict(char_obj)
            pic_char = _pictorial_entries_for_char(account_id, target_char_id)
            if pic_char:
                char_bundle["PictorialbookInfo"] = pic_char
                _persist_pictorial_entries(account_id, pic_char)
            bundle.setdefault("CharInfo", []).append(char_bundle)
    elif cos_obj is None:
        cos_inven = account_repo.next_inven_index(account_id)
        cos_obj = roster_repo.upsert_costume(account_id, {
            "InvenIndex": cos_inven,
            "Id": costume_id,
            "Level": 0,
            "UseChar": int(char_obj["InvenIndex"]),
            "TimeValue": _now_ms(),
        })
        cos_bundle = dict(cos_obj)
        pic_cos = _pictorial_entries_for_costume(costume_id)
        if pic_cos:
            cos_bundle["PictorialbookInfo"] = pic_cos
            _persist_pictorial_entries(account_id, pic_cos, costume_level=0)
        bundle.setdefault("CostumeInfo", []).append(cos_bundle)
        bundle.setdefault("ViewItemInfo", []).append({
            "Id": costume_id, "Type": REWARD_TYPE_COSTUME, "Count": 1,
        })
        remaining -= 1

    if remaining > 0 and cos_obj is not None:
        _upgrade_costume(account_id, cos_obj, costume_id, max_lv, remaining, bundle)


def _grant_char(account_id: int, char_id: int, count: int, bundle: dict) -> None:
    char_id = int(char_id)
    count = max(int(count or 1), 1)
    ch_row = gamedata.char_row(char_id)
    uid = int(ch_row.get("UniqueCharId") or 0) if ch_row else 0
    base_ch = gamedata.base_char_for_unique(uid) if uid else ch_row
    target_char_id = int(base_ch["Id"]) if base_ch else char_id
    default_costume_id = int(
        (ch_row or {}).get("DefaultCostumeId")
        or (base_ch or {}).get("DefaultCostumeId")
        or (target_char_id * 10 + 1)
    )

    chars = roster_repo.list_chars(account_id)
    costumes = roster_repo.list_costumes(account_id)
    co_row = gamedata.costume_row(default_costume_id)
    max_lv = int(co_row.get("MaxLevel") or DEFAULT_MAX_COSTUME_LEVEL) if co_row else DEFAULT_MAX_COSTUME_LEVEL

    char_obj = _find_owned_char(chars, target_char_id, uid)
    cos_obj = next((c for c in costumes if int(c.get("Id") or 0) == default_costume_id), None)

    if char_obj is None:
        if cos_obj is None:
            cos_inven = account_repo.next_inven_index(account_id)
            char_obj = _build_char_db(account_id, target_char_id, cos_inven, default_costume_id, base_ch)
            char_obj = roster_repo.upsert_char(account_id, char_obj)
            cos_obj = roster_repo.upsert_costume(account_id, {
                "InvenIndex": cos_inven,
                "Id": default_costume_id,
                "Level": 0,
                "UseChar": int(char_obj["InvenIndex"]),
                "TimeValue": _now_ms(),
            })
            char_bundle = dict(char_obj)
            pic_char = _pictorial_entries_for_char(account_id, target_char_id)
            if pic_char:
                char_bundle["PictorialbookInfo"] = pic_char
                _persist_pictorial_entries(account_id, pic_char)
            cos_bundle = dict(cos_obj)
            pic_cos = _pictorial_entries_for_costume(default_costume_id)
            if pic_cos:
                cos_bundle["PictorialbookInfo"] = pic_cos
                _persist_pictorial_entries(account_id, pic_cos, costume_level=0)
            bundle.setdefault("CharInfo", []).append(char_bundle)
            bundle.setdefault("CostumeInfo", []).append(cos_bundle)
            bundle.setdefault("ViewItemInfo", []).append({
                "Id": default_costume_id, "Type": REWARD_TYPE_COSTUME, "Count": 1,
            })
        else:
            char_obj = _build_char_db(account_id, target_char_id, int(cos_obj["InvenIndex"]), default_costume_id, base_ch)
            char_obj = roster_repo.upsert_char(account_id, char_obj)
            roster_repo.update_costume_fields(account_id, int(cos_obj["InvenIndex"]), use_char=int(char_obj["InvenIndex"]))
            char_bundle = dict(char_obj)
            pic_char = _pictorial_entries_for_char(account_id, target_char_id)
            if pic_char:
                char_bundle["PictorialbookInfo"] = pic_char
                _persist_pictorial_entries(account_id, pic_char)
            bundle.setdefault("CharInfo", []).append(char_bundle)
        if count > 1 and cos_obj is not None:
            _upgrade_costume(account_id, cos_obj, default_costume_id, max_lv, count - 1, bundle)
        return

    if cos_obj is None:
        cos_inven = account_repo.next_inven_index(account_id)
        cos_obj = roster_repo.upsert_costume(account_id, {
            "InvenIndex": cos_inven,
            "Id": default_costume_id,
            "Level": 0,
            "UseChar": int(char_obj["InvenIndex"]),
            "TimeValue": _now_ms(),
        })
        cos_bundle = dict(cos_obj)
        pic_cos = _pictorial_entries_for_costume(default_costume_id)
        if pic_cos:
            cos_bundle["PictorialbookInfo"] = pic_cos
            _persist_pictorial_entries(account_id, pic_cos, costume_level=0)
        bundle.setdefault("CostumeInfo", []).append(cos_bundle)
        bundle.setdefault("ViewItemInfo", []).append({
            "Id": default_costume_id, "Type": REWARD_TYPE_COSTUME, "Count": 1,
        })
        if count > 1:
            _upgrade_costume(account_id, cos_obj, default_costume_id, max_lv, count - 1, bundle)
        return

    upgraded = _upgrade_costume(account_id, cos_obj, default_costume_id, max_lv, count, bundle)
    if upgraded == 0 and "CharInfo" not in bundle and not bundle.get("ItemAutoExchangeInfo"):
        bundle.setdefault("CharInfo", []).append(dict(char_obj))


def _grant_item(account_id: int, rtype: int, rid: int, count: int, bundle: dict) -> dict:
    from store import repo

    rt = int(rtype)
    ri = int(rid)
    cnt = int(count)

    # 免费钻 / 金币：同时写入 player_item 与 account_profile，保证 LoginUser 与 ItemInfo 双端一致
    if rt in (REWARD_TYPE_FREE_JEWELRY, REWARD_TYPE_GOLD):
        col = PROFILE_CURRENCY_COL[rt]
        prof = account_repo.get_profile(account_id)
        prof_before = int(prof.get(col) or 0)
        res = economy_repo.add_item(
            account_id, rt, 0, cnt,
            next_inven_fn=lambda: account_repo.next_inven_index(account_id),
        )
        total = max(prof_before + cnt, int(res["Total"]))
        prof[col] = total
        account_repo.upsert_profile(account_id, prof)
        if total > int(res["Total"]):
            economy_repo.set_item_count(
                account_id, rt, 0, total,
                default_inven_fn=lambda: account_repo.next_inven_index(account_id),
            )
        entry = {"InvenIndex": int(res["InvenIndex"]), "Id": 0, "Type": rt, "Count": cnt}
        bundle.setdefault("ItemInfo", []).append(entry)
        bundle.setdefault("ViewItemInfo", []).append({"Id": 0, "Type": rt, "Count": cnt})
        return entry

    # 付费钻 / 天赋特效药 / 金线：单一事实来源为 account_profile，不写入 player_item 以免登录叠加双倍
    if rt in (REWARD_TYPE_JEWELRY, REWARD_TYPE_CATALYST, REWARD_TYPE_MILEAGE):
        _add_profile_currency(account_id, PROFILE_CURRENCY_COL[rt], cnt)
        entry = {"InvenIndex": 0, "Id": ri, "Type": rt, "Count": cnt}
        bundle.setdefault("ItemInfo", []).append(entry)
        bundle.setdefault("ViewItemInfo", []).append({"Id": ri, "Type": rt, "Count": cnt})
        return entry

    # 其余 UserDBInfo 货币与行动力：直接累加到 account_profile.extra_user
    if rt in EXTRA_USER_CURRENCY_FIELD:
        _add_extra_user_currency(account_id, EXTRA_USER_CURRENCY_FIELD[rt], cnt, rtype=rt)
        entry = {"InvenIndex": 0, "Id": ri, "Type": rt, "Count": cnt}
        bundle.setdefault("ItemInfo", []).append(entry)
        bundle.setdefault("ViewItemInfo", []).append({"Id": ri, "Type": rt, "Count": cnt})
        return entry

    # 领地积分 (64) / 魔力结晶 (73) / 生活魔力神器 (74)：同步写入生活系统状态
    if rt == 64:
        from . import side_life
        side_life.add_life_coin(account_id, cnt)
        entry = {"InvenIndex": 0, "Id": ri, "Type": rt, "Count": cnt}
        bundle.setdefault("ItemInfo", []).append(entry)
        bundle.setdefault("ViewItemInfo", []).append({"Id": ri, "Type": rt, "Count": cnt})
        return entry

    if rt == 73:
        from . import side_life
        side_life.add_mana_crystal(account_id, cnt)
        entry = {"InvenIndex": 0, "Id": ri, "Type": rt, "Count": cnt}
        bundle.setdefault("ItemInfo", []).append(entry)
        bundle.setdefault("ViewItemInfo", []).append({"Id": ri, "Type": rt, "Count": cnt})
        return entry

    if rt == 74:
        from . import side_life
        side_life.grant_life_artifact(account_id, ri, cnt)
        entry = {"InvenIndex": 0, "Id": ri, "Type": rt, "Count": cnt}
        bundle.setdefault("ItemInfo", []).append(entry)
        bundle.setdefault("ViewItemInfo", []).append({"Id": ri, "Type": rt, "Count": cnt})
        return entry

    # 形象角色 (61)：写入背包（上限 1）并附带解锁其默认搭配部件
    if rt == 61:
        existing = next(
            (it for it in economy_repo.list_items(account_id)
             if int(it.get("Type") or 0) == 61 and int(it.get("Id") or 0) == ri),
            None,
        )
        if existing is None:
            res = economy_repo.add_item(
                account_id, 61, ri, 1,
                next_inven_fn=lambda: account_repo.next_inven_index(account_id),
            )
            inven_idx = int(res["InvenIndex"])
        else:
            inven_idx = int(existing.get("InvenIndex") or 0)
        entry = {"InvenIndex": inven_idx, "Id": ri, "Type": 61, "Count": 1}
        bundle.setdefault("ItemInfo", []).append(entry)
        bundle.setdefault("ViewItemInfo", []).append({"Id": ri, "Type": 61, "Count": 1})
        char_row = gamedata.avatar_char_row(ri) or {}
        for sub_e in gamedata.normalize_reward_entries(
            char_row.get("RewardType"), char_row.get("RewardID"), char_row.get("RewardCount")
        ):
            st, sid, scnt = int(sub_e["Type"]), int(sub_e["Id"]), max(1, int(sub_e["Count"]))
            if economy_repo.item_count(account_id, st, sid) <= 0:
                _grant_item(account_id, st, sid, scnt, bundle)
        return entry

    # 小屋奖杯：落库到 myroom:trophies 并返回 MyRoomTrophyInfo
    if rt == REWARD_TYPE_MY_ROOM_TROPHY:
        res = economy_repo.add_item(
            account_id, rt, ri, cnt,
            next_inven_fn=lambda: account_repo.next_inven_index(account_id),
        )
        sec = dict(repo.get_section(account_id, "myroom:trophies") or {})
        trophy = {
            "InvenIndex": int(res["InvenIndex"]),
            "Id": ri,
            "ContentsType": 0,
            "Season": 0,
            "UseCount": 0,
        }
        sec[str(ri)] = trophy
        repo.save_section(account_id, "myroom:trophies", sec)
        bundle.setdefault("MyRoomTrophyInfo", []).append(trophy)
        bundle.setdefault("ViewItemInfo", []).append({"Id": ri, "Type": rt, "Count": cnt})
        return {"InvenIndex": int(res["InvenIndex"]), "Id": ri, "Type": rt, "Count": cnt}

    # 至臻皮肤：落库到 prestige:skins 并在 ItemInfo + ViewItemInfo 中返回，同时发放配套大厅互动道具 (Type=25)
    if rt == REWARD_TYPE_PRESTIGE_SKIN:
        row = gamedata.prestige_skin_row(ri) or {}
        costume_id = int(row.get("CostumeId") or 0)
        sec = dict(repo.get_section(account_id, "prestige:skins") or {})
        sec[str(ri)] = {
            "CostumeId": costume_id,
            "CostumeDesignId": ri,
            "IsSet": False,
            "TimeValue": _now_ms(),
        }
        repo.save_section(account_id, "prestige:skins", sec)
        skin_pic_ids = _pictorial_entry_for_special_skin(ri)
        if skin_pic_ids:
            _persist_pictorial_unlock(account_id, "special_skin", skin_pic_ids)
        res = economy_repo.add_item(
            account_id, rt, ri, max(1, cnt),
            next_inven_fn=lambda: account_repo.next_inven_index(account_id),
        )
        entry = {"InvenIndex": int(res["InvenIndex"]), "Id": ri, "Type": rt, "Count": max(1, cnt)}
        bundle.setdefault("ItemInfo", []).append(entry)
        bundle.setdefault("ViewItemInfo", []).append({"Id": ri, "Type": rt, "Count": max(1, cnt)})
        lobby_id = int(row.get("LobbySettingItemId") or 0)
        if lobby_id > 0 and economy_repo.item_count(account_id, REWARD_TYPE_LOBBY_DECO, lobby_id) <= 0:
            lobby_res = economy_repo.add_item(
                account_id, REWARD_TYPE_LOBBY_DECO, lobby_id, 1,
                next_inven_fn=lambda: account_repo.next_inven_index(account_id),
            )
            bundle.setdefault("ItemInfo", []).append({
                "InvenIndex": int(lobby_res["InvenIndex"]),
                "Id": lobby_id,
                "Type": REWARD_TYPE_LOBBY_DECO,
                "Count": 1,
            })
        return entry

    # 功能开放票券：设置对应有效期限（月卡类为未来毫秒时间戳，其余为 SENTINEL_EXPIRY）
    if rt == REWARD_TYPE_CONTENT_TICKET:
        exp = (_now_ms() + 365 * 86400 * 1000) if gamedata.content_open_ticket_is_timed(ri) else SENTINEL_EXPIRY
        res = economy_repo.upsert_content_ticket(
            account_id, ri, exp,
            next_inven_fn=lambda: account_repo.next_inven_index(account_id),
        )
        entry = {
            "InvenIndex": int(res["InvenIndex"]),
            "Id": ri,
            "Type": rt,
            "Count": 1,
            "ExpiryTime": int(res["ExpiryTime"]),
        }
        bundle.setdefault("ItemInfo", []).append(entry)
        bundle.setdefault("ViewItemInfo", []).append({"Id": ri, "Type": rt, "Count": 1})
        return entry

    # 料理食谱 (7) / 收藏品 (17)：唯一解锁类道具，上限 1 幂等写入并附带图鉴信息
    if rt in (REWARD_TYPE_COOKING_RECIPE, REWARD_TYPE_COLLECTION):
        existing = next(
            (it for it in economy_repo.list_items(account_id)
             if int(it.get("Type") or 0) == rt and int(it.get("Id") or 0) == ri and int(it.get("Count") or 0) > 0),
            None,
        )
        if existing is None:
            res = economy_repo.add_item(
                account_id, rt, ri, 1,
                next_inven_fn=lambda: account_repo.next_inven_index(account_id),
            )
            inven_idx = int(res["InvenIndex"])
        else:
            inven_idx = int(existing.get("InvenIndex") or 0)
        entry = {"InvenIndex": inven_idx, "Id": ri, "Type": rt, "Count": 1}
        pic_item = _pictorial_entry_for_item(rt, ri)
        if pic_item:
            entry["PictorialbookInfo"] = pic_item
            _persist_pictorial_entries(account_id, [pic_item])
        bundle.setdefault("ItemInfo", []).append(entry)
        bundle.setdefault("ViewItemInfo", []).append({"Id": ri, "Type": rt, "Count": 1})
        return entry

    res = economy_repo.add_item(
        account_id, rt, ri, cnt,
        next_inven_fn=lambda: account_repo.next_inven_index(account_id),
    )
    entry = {
        "InvenIndex": int(res["InvenIndex"]),
        "Id": ri,
        "Type": rt,
        "Count": cnt,
    }
    pic_item = _pictorial_entry_for_item(rt, ri)
    if pic_item:
        entry["PictorialbookInfo"] = pic_item
        _persist_pictorial_entries(account_id, [pic_item])
    elif rt == 47:
        idc_ids = _pictorial_entry_for_id_card(ri)
        if idc_ids:
            _persist_pictorial_unlock(account_id, "id_card", idc_ids)
    bundle.setdefault("ItemInfo", []).append(entry)
    bundle.setdefault("ViewItemInfo", []).append({"Id": ri, "Type": rt, "Count": cnt})
    return entry


def sync_prestige_skin_lobby_items(account_id: int) -> list[dict]:
    """为已持有至臻皮肤补齐配套的大厅互动道具 (Type=25 LobbySettingItemId)。"""
    from store import repo

    owned = repo.get_section(account_id, "prestige:skins") or {}
    if not isinstance(owned, dict) or not owned:
        return []
    lobby_ids: set[int] = set()
    for k, row in owned.items():
        if not isinstance(row, dict):
            continue
        sid = int(row.get("CostumeDesignId") or (k if str(k).isdigit() else 0) or 0)
        if sid <= 0:
            continue
        p_row = gamedata.prestige_skin_row(sid) or {}
        lid = int(p_row.get("LobbySettingItemId") or 0)
        if lid > 0:
            lobby_ids.add(lid)
    if not lobby_ids:
        return []
    missing = [
        lid for lid in sorted(lobby_ids)
        if economy_repo.item_count(account_id, REWARD_TYPE_LOBBY_DECO, lid) <= 0
    ]
    if not missing:
        return []
    added: list[dict] = []
    with UnitOfWork(account_id):
        for lid in missing:
            if economy_repo.item_count(account_id, REWARD_TYPE_LOBBY_DECO, lid) <= 0:
                res = economy_repo.add_item(
                    account_id, REWARD_TYPE_LOBBY_DECO, lid, 1,
                    next_inven_fn=lambda: account_repo.next_inven_index(account_id),
                )
                added.append({
                    "InvenIndex": int(res["InvenIndex"]),
                    "Id": lid,
                    "Type": REWARD_TYPE_LOBBY_DECO,
                    "Count": 1,
                })
    return added


def sanitize_unshipped_lobby_items(account_id: int) -> int:
    """自动移除旧存档中官方客户端缺失资源的大厅条目 (Type=25, 如 Id=211)。"""
    bad_ids = sorted(gamedata.unshipped_lobby_setting_ids())
    if not bad_ids:
        return 0
    removed = 0
    with UnitOfWork(account_id):
        for lid in bad_ids:
            if economy_repo.item_count(account_id, REWARD_TYPE_LOBBY_DECO, lid) > 0:
                economy_repo.delete_item(account_id, REWARD_TYPE_LOBBY_DECO, lid)
                removed += 1
    if removed:
        print(f"[rewards] account={account_id} 自动清理官方缺失资源的大厅条目 {removed} 项")
    return removed


def unpack_stale_wrapper_boxes(account_id: int) -> int:
    """将旧存档中误入背包的商店打包壳 RandomBox (Type=9, is_direct_random_box=False) 自动拆包成实际道具。"""
    converted = 0
    items = economy_repo.list_items(account_id)
    candidates: list[tuple[int, int, int, list[dict]]] = []
    for it in items:
        if int(it.get("Type") or 0) != REWARD_TYPE_RANDOM_BOX:
            continue
        iid = int(it.get("Id") or 0)
        cnt = int(it.get("Count") or 0)
        inven = int(it.get("InvenIndex") or 0)
        if iid <= 0 or cnt <= 0 or inven <= 0:
            continue
        if gamedata.random_box_row(iid) is None or gamedata.is_direct_random_box(iid):
            continue
        entries = gamedata.open_random_box(iid, cnt)
        if entries:
            candidates.append((inven, iid, cnt, entries))
    if not candidates:
        return 0
    with UnitOfWork(account_id):
        for inven, iid, cnt, entries in candidates:
            cur = economy_repo.get_item_by_inven(account_id, inven)
            if not cur or int(cur.get("Count") or 0) < cnt:
                continue
            economy_repo.consume_item_by_inven(account_id, inven, cnt)
            grant_rewards(account_id, entries, source=f"migrate_wrapper_box:{iid}")
            converted += 1
    if converted:
        print(f"[rewards] account={account_id} 自动拆包旧商店打包壳 {converted} 项")
    return converted


def _grant_equip(account_id: int, equip_id: int, count: int, bundle: dict) -> None:
    eq_row = gamedata.equip_row(equip_id)
    if not eq_row:
        return
    for _ in range(max(1, int(count or 1))):
        inven = account_repo.next_inven_index(account_id)
        base_info = gamedata.build_new_equip_base(int(equip_id))
        eq_obj = economy_repo.upsert_equip(account_id, {
            "InvenIndex": inven,
            "UseChar": 0,
            "KeepFlag": 0,
            "LockFlag": 0,
            "BaseInfo": base_info,
        })
        eq_bundle = dict(eq_obj)
        pic_eq = _pictorial_entry_for_equip(int(equip_id))
        if pic_eq:
            eq_bundle["PictorialbookInfo"] = pic_eq
            _persist_pictorial_unlock(account_id, "equip", [int(pic_eq["GroupId"])])
        bundle.setdefault("EquipInfo", []).append(eq_bundle)
        bundle.setdefault("ViewItemInfo", []).append({
            "Id": int(equip_id), "Type": REWARD_TYPE_EQUIP, "Count": 1,
        })


def _grant_entry(account_id: int, rtype: int, rid: int, count: int, bundle: dict,
                 *, auto_open_boxes: bool = True, _depth: int = 0) -> None:
    if rtype in (REWARD_TYPE_CHAR, REWARD_TYPE_EQUIP, REWARD_TYPE_COSTUME, 61, 62) and count <= 0:
        count = 1
    if count <= 0:
        return
    if rtype == 62:
        set_row = gamedata.avatar_set_row(rid) or {}
        sub_entries = gamedata.normalize_reward_entries(
            set_row.get("ElementType"), set_row.get("ElementId"), set_row.get("ElementCount")
        )
        def_cid = int(set_row.get("DefaultAvatarCharId") or 0)
        if def_cid > 0 and economy_repo.item_count(account_id, 61, def_cid) <= 0:
            _grant_entry(account_id, 61, def_cid, 1, bundle, auto_open_boxes=auto_open_boxes, _depth=_depth + 1)
        for sub in sub_entries:
            _grant_entry(
                account_id, int(sub["Type"]), int(sub["Id"]), max(1, int(sub["Count"])),
                bundle, auto_open_boxes=auto_open_boxes, _depth=_depth + 1,
            )
        return
    if (
        rtype == REWARD_TYPE_RANDOM_BOX
        and auto_open_boxes
        and _depth < 8
        and gamedata.random_box_row(rid) is not None
        and not gamedata.is_direct_random_box(rid)
    ):
        expanded = gamedata.open_random_box(rid, count)
        for sub in expanded:
            _grant_entry(
                account_id,
                int(sub.get("Type") or 0),
                int(sub.get("Id") or 0),
                int(sub.get("Count") or 0),
                bundle,
                auto_open_boxes=True,
                _depth=_depth + 1,
            )
        return
    if rtype == REWARD_TYPE_CHAR:
        _grant_char(account_id, rid, count, bundle)
    elif rtype == REWARD_TYPE_COSTUME:
        _grant_costume(account_id, rid, count, bundle)
    elif rtype == REWARD_TYPE_EQUIP:
        _grant_equip(account_id, rid, count, bundle)
    else:
        _grant_item(account_id, rtype, rid, count, bundle)


def grant_rewards(account_id: int, entries: list[dict], *, source: str = "",
                  auto_open_boxes: bool = True) -> dict:
    """统一发奖出口（在 UoW 原子事务内直写正规表并构造 RewardDBInfoBundle）。"""
    bundle: dict = {}
    with UnitOfWork(account_id):
        for e in entries:
            rtype = int(e.get("Type") or 0)
            rid = int(e.get("Id") or 0)
            count = int(e.get("Count") or 0)
            _grant_entry(
                account_id, rtype, rid, count, bundle,
                auto_open_boxes=auto_open_boxes,
            )
    if source:
        summary = {k: len(v) for k, v in bundle.items() if k != "ViewItemInfo"}
        print(f"[rewards] {source}: 发放 {summary}")
    return bundle


def grant_item_admin(account_id: int, item_id: int, count: int = 1, item_type: int = 1) -> dict:
    cnt = int(count)
    itype = int(item_type)
    iid = int(item_id)
    if cnt <= 0:
        raise ValueError(f"发放数量必须大于 0: count={cnt}")
    with UnitOfWork(account_id):
        bundle = grant_rewards(
            account_id,
            [{"Type": itype, "Id": iid, "Count": cnt}],
            source=f"admin_grant type={itype} id={iid} x{cnt}",
        )
        if itype in PROFILE_CURRENCY_COL:
            col = PROFILE_CURRENCY_COL[itype]
            total = int(account_repo.get_profile(account_id).get(col) or 0)
            inven = 0
            if itype in (REWARD_TYPE_FREE_JEWELRY, REWARD_TYPE_GOLD):
                inven = int(((bundle.get("ItemInfo") or [{}])[0]).get("InvenIndex") or 0)
            return {"ok": True, "InvenIndex": inven, "Count": total}
        if itype in EXTRA_USER_CURRENCY_FIELD:
            field = EXTRA_USER_CURRENCY_FIELD[itype]
            extra = (account_repo.get_profile(account_id).get("extra_user") or {})
            return {"ok": True, "InvenIndex": 0, "Count": int(extra.get(field) or 0)}
        items = bundle.get("ItemInfo") or []
        inven = int(items[0].get("InvenIndex") or 0) if items else 0
        total = economy_repo.item_count(account_id, itype, iid) if itype not in (REWARD_TYPE_CHAR, REWARD_TYPE_EQUIP, REWARD_TYPE_COSTUME) else cnt
        return {"ok": True, "InvenIndex": inven, "Count": total}

