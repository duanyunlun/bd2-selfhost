# -*- coding: utf-8 -*-
"""经济、背包、装备与统一发奖领域服务。"""
from __future__ import annotations

import random
import time

import gamedata
from store.repos import account_repo, economy_repo, roster_repo
from store.uow import UnitOfWork

REWARD_TYPE_JEWELRY = 2
REWARD_TYPE_FREE_JEWELRY = 3
REWARD_TYPE_GOLD = 4
REWARD_TYPE_FOOD = 5
REWARD_TYPE_CHAR = 6
REWARD_TYPE_COOKING_RECIPE = 7
REWARD_TYPE_RESOURCE = 8
REWARD_TYPE_RANDOM_BOX = 9
REWARD_TYPE_EQUIP = 10
REWARD_TYPE_COSTUME = 11
REWARD_TYPE_CATALYST = 12
REWARD_TYPE_CONTENT_TICKET = 19
REWARD_TYPE_MILEAGE = 20
REWARD_TYPE_LOBBY_DECO = 25
REWARD_TYPE_MY_ROOM_TROPHY = 28
REWARD_TYPE_PRESTIGE_SKIN = 45
SENTINEL_EXPIRY = 18446744073677151616
DEFAULT_MAX_COSTUME_LEVEL = 5

PROFILE_CURRENCY_COL: dict[int, str] = {
    REWARD_TYPE_JEWELRY: "jewelry",
    REWARD_TYPE_FREE_JEWELRY: "free_jewelry",
    REWARD_TYPE_GOLD: "gold",
    REWARD_TYPE_CATALYST: "catalyst",
    REWARD_TYPE_MILEAGE: "mileage",
}

EXTRA_USER_CURRENCY_FIELD: dict[int, str] = {
    15: "PvpTicket",
    16: "Medal",
    18: "EvilCastleCoin",
    21: "FreeHuntingAp",
    22: "HopePowder",
    23: "BonusHuntingAp",
    24: "PvpTicketStack",
    30: "EventApFree",
    31: "EventApStack",
    32: "FreeTorchLightAp",
    33: "TorchLightAp",
    35: "RogueLikeAp",
    38: "RogueLikeApStack",
    39: "GuildCoin",
    40: "CafeteriaCoin",
    41: "DatingApFree",
    42: "DatingApStack",
    43: "MiniGameCoin",
    44: "MyRoomDecoCoin",
    52: "ColosseumApFree",
    53: "ColosseumAp",
    54: "FishingCoin",
    55: "FishingMultiAp",
    60: "ColosseumCoin",
    68: "EquipMileage",
    70: "IbGold",
    71: "FriendshipApFree",
    72: "FriendshipApStack",
}


def _now_ms() -> int:
    return int(time.time() * 1000)


def empty_bundle() -> dict:
    """空 RewardDBInfoBundle（protocol.encode 会写出显式空子消息 `<tag> 0x00`，避免客户端 NRE 且不触发伪造 0 金币弹窗）。"""
    return {}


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


def _pictorial_entry_for_item(item_type: int, item_id: int) -> dict | None:
    it, iid = int(item_type or 0), int(item_id or 0)
    if iid <= 0:
        return None
    books = gamedata.pictorial_book_entries()
    if it == REWARD_TYPE_FOOD:
        for r in books.get("cooking", []):
            if iid in _pictorial_ints(r.get("CookingId")):
                gid = int(r.get("Id") or 0)
                if gid > 0:
                    return {"Id": 4, "GroupId": gid}
    elif it == REWARD_TYPE_RESOURCE:
        for r in books.get("item", []):
            if int(r.get("Category") or 0) == 1 and iid in _pictorial_ints(r.get("ItemId")):
                gid = int(r.get("Id") or 0)
                if gid > 0:
                    return {"Id": 5, "GroupId": gid}
        for r in books.get("alchemy", []):
            if iid in _pictorial_ints(r.get("ItemId")):
                gid = int(r.get("Id") or 0)
                if gid > 0:
                    return {"Id": 6, "GroupId": gid}
    elif it == 17:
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
            cos_bundle = dict(cos_obj)
            pic_cos = _pictorial_entries_for_costume(costume_id)
            if pic_cos:
                cos_bundle["PictorialbookInfo"] = pic_cos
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
            cos_bundle = dict(cos_obj)
            pic_cos = _pictorial_entries_for_costume(default_costume_id)
            if pic_cos:
                cos_bundle["PictorialbookInfo"] = pic_cos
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


def _add_profile_currency(account_id: int, col: str, delta: int) -> int:
    prof = account_repo.get_profile(account_id)
    new_val = max(0, int(prof.get(col) or 0) + int(delta))
    prof[col] = new_val
    account_repo.upsert_profile(account_id, prof)
    return new_val


def _migrate_legacy_extra_currency(account_id: int, rtype: int, field: str, extra: dict) -> int:
    """将早期误落入 player_item(Type=40 等) 的货币余额一次性迁移回 extra_user。"""
    cur = int(extra.get(field) or 0)
    if int(rtype) == 40:
        legacy = economy_repo.item_count(account_id, 40, 0)
        if legacy > 0:
            cur = max(cur, legacy) if cur > 0 else legacy
            extra[field] = cur
            economy_repo.set_item_count(account_id, 40, 0, 0)
    return cur


def _add_extra_user_currency(account_id: int, field: str, delta: int, *, rtype: int = 0) -> int:
    prof = account_repo.get_profile(account_id)
    extra = dict(prof.get("extra_user") or {})
    cur = _migrate_legacy_extra_currency(account_id, rtype, field, extra)
    new_val = max(0, cur + int(delta))
    extra[field] = new_val
    prof["extra_user"] = extra
    account_repo.upsert_profile(account_id, prof)
    return new_val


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
            inven_idx = int(existing["InvenIndex"])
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
    with UnitOfWork(account_id):
        if int(item_type) == REWARD_TYPE_CATALYST:
            new_val = _add_profile_currency(account_id, "catalyst", int(count))
            return {"ok": True, "InvenIndex": 0, "Count": new_val}
        res = economy_repo.add_item(
            account_id, int(item_type), int(item_id), int(count),
            next_inven_fn=lambda: account_repo.next_inven_index(account_id),
        )
    return {"ok": True, "InvenIndex": res["InvenIndex"], "Count": res["Total"]}


# ------------------------------------------------------------------ 料理制作与研发
def _consume_catalyst_and_materials(account_id: int, ch: dict | None, row: dict, cnt: int) -> int:
    """校验并扣减天赋特效药与料理材料，返回单次所需 TalentExp 增量。"""
    talent_group = gamedata.cooking_talent_group_for_char(int(ch["Id"])) if ch else 705
    talent_lv = max(1, int(ch.get("TalentLevel") or 1)) if ch else 1
    cat_per, exp_per = gamedata.talent_skill_catalyst(talent_group, talent_lv)
    cat_need = cat_per * cnt
    if cat_need > 0:
        prof = account_repo.get_profile(account_id)
        have_cat = int(prof.get("catalyst") or 0)
        if have_cat < cat_need:
            raise ValueError(f"Not enough catalyst: need={cat_need}, have={have_cat}")
        prof["catalyst"] = have_cat - cat_need
        account_repo.upsert_profile(account_id, prof)
    for mat_id, mat_cnt in zip(row.get("MaterialItemId") or [], row.get("MaterialItemCount") or []):
        mid, need = int(mat_id or 0), int(mat_cnt or 0) * cnt
        if mid > 0 and need > 0:
            economy_repo.consume_item(account_id, REWARD_TYPE_FOOD, mid, need)
    return exp_per * cnt


def cook(account_id: int, char_inven: int, recipe_id: int, cooking_count: int = 1) -> tuple[list[dict], int]:
    """制作料理：扣减特效药与食材，产出菜肴并增加角色天赋经验。"""
    row = gamedata.cooking_row(recipe_id)
    if not row:
        return ([], 0)
    cnt = max(1, int(cooking_count or 1))
    with UnitOfWork(account_id):
        ch = roster_repo.get_char(account_id, char_inven) if char_inven else None
        add_exp = _consume_catalyst_and_materials(account_id, ch, row, cnt)
        res_id = int(row.get("ResultItemId") or 0)
        res_cnt = max(1, int(row.get("ResultItemCount") or 1)) * cnt
        added = economy_repo.add_item(
            account_id, REWARD_TYPE_FOOD, res_id, res_cnt,
            next_inven_fn=lambda: account_repo.next_inven_index(account_id),
        )
        if ch and add_exp > 0:
            ch["TalentExp"] = int(ch.get("TalentExp") or 0) + add_exp
            roster_repo.upsert_char(account_id, ch)
        produced = {
            "InvenIndex": int(added["InvenIndex"]),
            "Id": res_id,
            "Type": REWARD_TYPE_FOOD,
            "Count": res_cnt,
            "TimeValue": _now_ms(),
        }
    return ([produced], add_exp)


def cooking_research(account_id: int, char_inven: int, recipe_id: int) -> dict | None:
    """料理研发：扣减材料与特效药，解锁配方(Type=7)并产出 1 份成品。"""
    row = gamedata.cooking_row(recipe_id)
    if not row:
        return None
    rid = int(recipe_id)
    with UnitOfWork(account_id):
        ch = roster_repo.get_char(account_id, char_inven) if char_inven else None
        _consume_catalyst_and_materials(account_id, ch, row, 1)
        if rid not in economy_repo.list_recipe_ids(account_id):
            economy_repo.add_item(
                account_id, REWARD_TYPE_COOKING_RECIPE, rid, 1,
                next_inven_fn=lambda: account_repo.next_inven_index(account_id),
            )
        res_id = int(row.get("ResultItemId") or 0)
        res_cnt = max(1, int(row.get("ResultItemCount") or 1))
        added = economy_repo.add_item(
            account_id, REWARD_TYPE_FOOD, res_id, res_cnt,
            next_inven_fn=lambda: account_repo.next_inven_index(account_id),
        )
        return {
            "InvenIndex": int(added["InvenIndex"]),
            "Id": res_id,
            "Type": REWARD_TYPE_FOOD,
            "Count": res_cnt,
            "TimeValue": _now_ms(),
        }


def consume_currency(account_id: int, currency_type: int, amount: int, item_id: int = 0) -> None:
    """原子扣减指定货币/兑换道具，不足时抛出 ValueError（需在 UoW 内或外调用均可）。"""
    need = int(amount or 0)
    if need <= 0:
        return
    ctype = int(currency_type or 0)
    cid = int(item_id or 0)
    with UnitOfWork(account_id):
        if ctype in (REWARD_TYPE_JEWELRY, REWARD_TYPE_CATALYST, REWARD_TYPE_MILEAGE):
            col = PROFILE_CURRENCY_COL[ctype]
            prof = account_repo.get_profile(account_id)
            have = int(prof.get(col) or 0)
            if have < need:
                raise ValueError(f"Not enough {col}: need={need}, have={have}")
            prof[col] = have - need
            account_repo.upsert_profile(account_id, prof)
            return
        if ctype in EXTRA_USER_CURRENCY_FIELD:
            field = EXTRA_USER_CURRENCY_FIELD[ctype]
            prof = account_repo.get_profile(account_id)
            extra = dict(prof.get("extra_user") or {})
            have = _migrate_legacy_extra_currency(account_id, ctype, field, extra)
            if have < need:
                raise ValueError(f"Not enough {field}: need={need}, have={have}")
            extra[field] = have - need
            prof["extra_user"] = extra
            account_repo.upsert_profile(account_id, prof)
            return
        if ctype in (REWARD_TYPE_FREE_JEWELRY, REWARD_TYPE_GOLD):
            col = PROFILE_CURRENCY_COL[ctype]
            prof = account_repo.get_profile(account_id)
            p_val = int(prof.get(col) or 0)
            i_val = economy_repo.item_count(account_id, ctype, 0)
            if p_val > i_val:
                economy_repo.set_item_count(
                    account_id, ctype, 0, p_val,
                    default_inven_fn=lambda: account_repo.next_inven_index(account_id),
                )
            res = economy_repo.consume_item(account_id, ctype, 0, need)
            prof[col] = int(res["Count"])
            account_repo.upsert_profile(account_id, prof)
            return
        economy_repo.consume_item(account_id, ctype, cid, need)


def _resolve_resource_use_entries(iid: int, itype: int, cnt: int, select_value: int) -> list[dict]:
    """按 ItemType / ResourceTable.Type 解析消耗品实际发放结果，防止 Type=8 与 RandomBox ID 冲突。"""
    sel = int(select_value or 0)
    if itype == REWARD_TYPE_RANDOM_BOX:
        return gamedata.open_random_box(iid, cnt, sel)

    if itype == REWARD_TYPE_RESOURCE:
        res_row = gamedata.resource_row(iid)
        if res_row:
            res_type = int(res_row.get("Type") or 0)
            magic = int(res_row.get("MagicValue") or 0)
            if res_type == 6:
                cs = gamedata.costume_select_row(magic) or {}
                rg_id = int(cs.get("CostumeRewardGroupId") or 0)
                rg = gamedata.reward_group(rg_id) if rg_id > 0 else None
                if rg:
                    types = rg.get("ItemType") or []
                    ids = rg.get("ItemId") or []
                    counts = rg.get("ItemCount") or []
                    n = min(len(types), len(ids), len(counts))
                    if sel > 0 and sel in ids[:n]:
                        idx = list(ids[:n]).index(sel)
                        t = int(types[idx] or REWARD_TYPE_COSTUME)
                        raw_c = int(counts[idx] or 0)
                        if t in (REWARD_TYPE_CHAR, REWARD_TYPE_EQUIP, REWARD_TYPE_COSTUME) and raw_c <= 0:
                            raw_c = 1
                        return [{"Type": t, "Id": int(ids[idx]), "Count": max(1, raw_c) * cnt}]
                    if sel > 0 and gamedata.costume_row(sel) is not None:
                        return [{"Type": REWARD_TYPE_COSTUME, "Id": sel, "Count": cnt}]
                    if 0 <= sel < n and int(ids[sel] or 0) > 0:
                        t = int(types[sel] or REWARD_TYPE_COSTUME)
                        raw_c = int(counts[sel] or 0)
                        if t in (REWARD_TYPE_CHAR, REWARD_TYPE_EQUIP, REWARD_TYPE_COSTUME) and raw_c <= 0:
                            raw_c = 1
                        return [{"Type": t, "Id": int(ids[sel]), "Count": max(1, raw_c) * cnt}]
                if sel > 0 and gamedata.costume_row(sel) is not None:
                    return [{"Type": REWARD_TYPE_COSTUME, "Id": sel, "Count": cnt}]
                raise ValueError(f"Invalid costume select value={sel} for ticket={iid}")

            if res_type == 2:
                cid = sel if (sel > 0 and gamedata.costume_row(sel) is not None) else magic
                if cid <= 0:
                    raise ValueError(f"No costume target for resource={iid}")
                return [{"Type": REWARD_TYPE_COSTUME, "Id": cid, "Count": cnt}]

            raise ValueError(f"Unsupported resource item type={itype} id={iid} res_type={res_type}")

        if gamedata.random_box_row(iid) is not None:
            return gamedata.open_random_box(iid, cnt, sel)
        raise ValueError(f"Unknown resource item id={iid}")

    if gamedata.random_box_row(iid) is not None:
        return gamedata.open_random_box(iid, cnt, sel)
    raise ValueError(f"Unsupported item type={itype} id={iid}")


def use_resource_item(account_id: int, inven_index: int, use_count: int = 1, select_value: int = 0) -> dict:
    """使用背包消耗品（自选服装券/碎片）或开启随机箱/自选箱（RandomBoxTable -> RewardGroupTable）。"""
    cnt = max(1, int(use_count or 1))
    with UnitOfWork(account_id):
        item = economy_repo.get_item_by_inven(account_id, int(inven_index))
        if not item:
            raise ValueError(f"Item not found: inven={inven_index}")
        have = int(item.get("Count") or 0)
        if have < cnt:
            raise ValueError(f"Not enough item inven={inven_index}: need={cnt}, have={have}")
        iid = int(item.get("Id") or 0)
        itype = int(item.get("Type") or 0)
        entries = _resolve_resource_use_entries(iid, itype, cnt, int(select_value or 0))
        if not entries:
            raise ValueError(f"Item use produced empty reward: type={itype} id={iid}")
        economy_repo.consume_item_by_inven(account_id, int(inven_index), cnt)
        return grant_rewards(account_id, entries, source=f"use_item type={itype} id={iid} x{cnt}")


def shop_buy(account_id: int, buy_infos: list[dict]) -> tuple[dict, list[dict]]:
    """村镇商店购买：按 ProductTable 校验扣款并发放商品（支持 Live-Ops shop_free 覆盖）。"""
    import live_ops
    if not buy_infos:
        return (empty_bundle(), [])
    shop_free = bool(live_ops.get_overrides().get("shop_free", False))
    with UnitOfWork(account_id):
        reward_entries: list[dict] = []
        shop_infos: list[dict] = []
        for sbi in buy_infos:
            sid = int(sbi.get("ShopId") or 0)
            prod_updates: list[dict] = []
            for it in (sbi.get("ItemInfo") or []):
                pid = int(it.get("Id") or 0)
                qty = max(1, int(it.get("ItemCount") or 1))
                rate = int(it.get("Rate") or 0)
                prod = gamedata.product_row(sid, pid)
                if not prod:
                    raise ValueError(f"Unknown product shop={sid} id={pid}")
                unit_price = int(prod.get("PriceCount") or 0)
                total_cost = max(1, (unit_price * qty * rate) // 100) if (unit_price > 0 and rate > 0) else (unit_price * qty)
                if total_cost > 0 and not shop_free:
                    consume_currency(account_id, int(prod.get("PriceType") or 4), total_cost, int(prod.get("PriceId") or 0))
                et = int(prod.get("ElementType") or 0)
                ei = int(prod.get("ElementId") or 0)
                ec = max(1, int(prod.get("ElementCount") or 1)) * qty
                if et > 0:
                    reward_entries.append({"Type": et, "Id": ei, "Count": ec})
                prod_updates.append({"Id": pid, "BuyCount": qty})
            if sid:
                shop_infos.append({"ShopId": sid, "ShopRemainTime": 86400, "ProductInfo": prod_updates})
        bundle = grant_rewards(account_id, reward_entries, source="shop_buy") if reward_entries else empty_bundle()
    return (bundle, shop_infos)


def cash_shop_buy(account_id: int, group_id: int, buy_infos: list[dict]) -> dict:
    """充值/点数/玩法商店购买：按 CashProductTable + RandomBoxTable 扣费并发放商品。"""
    import live_ops
    if not buy_infos:
        return empty_bundle()
    shop_free = bool(live_ops.get_overrides().get("shop_free", False))
    gid = int(group_id or 0)
    with UnitOfWork(account_id):
        reward_entries: list[dict] = []
        for bi in buy_infos:
            pid = int(bi.get("ProductId") or bi.get("Id") or 0)
            sg = int(bi.get("SaleGroup") or 0)
            qty = max(1, int(bi.get("BuyCount") or bi.get("Count") or 1))
            prod = gamedata.cash_product_row(gid, pid, sg)
            if not prod:
                continue
            ptype = int(prod.get("PriceType") or 0)
            pid_cost = int(prod.get("PriceId") or 0)
            pcnt = int(prod.get("PriceCount") or 0)
            if ptype > 1 and pcnt > 0 and not shop_free:
                consume_currency(account_id, ptype, pcnt * qty, pid_cost)
            rbox_id = int(prod.get("RandomboxId") or 0)
            if rbox_id > 0:
                reward_entries.extend(gamedata.open_random_box(rbox_id, qty))
        bundle = (
            grant_rewards(account_id, reward_entries, source=f"cash_shop_buy g={gid}")
            if reward_entries
            else empty_bundle()
        )
    return bundle


def shop_sell(account_id: int, shop_id: int, sell_items: list[dict]) -> dict:
    """村镇商店出售：按 SellItemTable 扣减物品并返还金币。"""
    if not sell_items:
        return empty_bundle()
    with UnitOfWork(account_id):
        payouts: list[dict] = []
        for si in sell_items:
            inven = int(si.get("InvenIndex") or 0)
            sid = int(si.get("Id") or 0)
            qty = max(1, int(si.get("ItemCount") or 1))
            rate = int(si.get("Rate") or 0)
            owned = economy_repo.get_item_by_inven(account_id, inven) if inven else None
            if inven and owned is not None:
                economy_repo.consume_item_by_inven(account_id, inven, qty)
            row = gamedata.sell_item_row(
                sell_id=sid,
                item_type=int(owned.get("Type") or 0) if owned else 0,
                item_id=int(owned.get("Id") or 0) if owned else 0,
            )
            if row:
                unit = int(row.get("PriceCount") or 0)
                payout = (unit * qty * rate) // 100 if rate > 0 else (unit * qty)
                ptype = int(row.get("PriceType") or 4)
            else:
                payout = qty * 10
                ptype = 4
            if payout > 0:
                payouts.append({"Type": ptype, "Id": 0, "Count": max(1, payout)})
        return grant_rewards(account_id, payouts, source=f"shop_sell shop={shop_id}") if payouts else empty_bundle()


# ------------------------------------------------------------------ 装备操作
def _find_char(account_id: int, char_idx: int) -> dict | None:
    return roster_repo.get_char(account_id, char_idx) if char_idx else None


def _unequip_same_slot(account_id: int, target_equip_inven: int, char_inven: int) -> None:
    """穿戴装备前自动卸下该角色同一部位(SlotType)的旧装备，避免双穿。"""
    target_eq = economy_repo.get_equip(account_id, int(target_equip_inven))
    if not target_eq:
        return
    tid = int((target_eq.get("BaseInfo") or {}).get("Id") or 0)
    target_slot = int((gamedata.equip_row(tid) or {}).get("SlotType") or 0)
    if target_slot <= 0:
        return
    for eq in economy_repo.list_equips(account_id):
        inven = int(eq.get("InvenIndex") or 0)
        if inven == int(target_equip_inven) or int(eq.get("UseChar") or 0) != int(char_inven):
            continue
        eid = int((eq.get("BaseInfo") or {}).get("Id") or 0)
        slot = int((gamedata.equip_row(eid) or {}).get("SlotType") or 0)
        if slot == target_slot:
            economy_repo.update_equip_use_char(account_id, inven, 0)


def equip_use(account_id: int, equip_inven: int, char_inven: int) -> dict | None:
    with UnitOfWork(account_id):
        if equip_inven and char_inven:
            _unequip_same_slot(account_id, int(equip_inven), int(char_inven))
            economy_repo.update_equip_use_char(account_id, equip_inven, char_inven)
        return _find_char(account_id, char_inven)


def equip_clear(account_id: int, equip_inven: int, char_inven: int) -> dict | None:
    with UnitOfWork(account_id):
        if equip_inven:
            economy_repo.update_equip_use_char(account_id, equip_inven, 0)
        return _find_char(account_id, char_inven)


def equip_batch_use(account_id: int, batches: list[dict]) -> list[dict]:
    affected: list[dict] = []
    seen_chars: set[int] = set()
    with UnitOfWork(account_id):
        for b in batches:
            char_idx = int(b.get("CharInvenIndex") or 0)
            for eq_idx in (b.get("EquipInvenIndex") or []):
                if int(eq_idx) and char_idx:
                    _unequip_same_slot(account_id, int(eq_idx), char_idx)
                    economy_repo.update_equip_use_char(account_id, int(eq_idx), char_idx)
            if char_idx and char_idx not in seen_chars:
                seen_chars.add(char_idx)
                ch = _find_char(account_id, char_idx)
                if ch is not None:
                    affected.append(ch)
    return affected


def equip_lock(account_id: int, equip_inven: int, lock_flag: int) -> None:
    if equip_inven:
        with UnitOfWork(account_id):
            economy_repo.update_equip_lock(account_id, equip_inven, lock_flag)


# ------------------------------------------------------------------ 炼金 / 天赋 / 装备制造养成
def alchemy(account_id: int, char_inven: int, alchemy_id: int, count: int = 1) -> tuple[list[dict], int]:
    """炼金合成：扣减天赋特效药与材料，产出成品并增加角色天赋经验。"""
    row = gamedata.alchemy_row(alchemy_id)
    if not row:
        return ([], 0)
    cnt = max(1, int(count or 1))
    with UnitOfWork(account_id):
        ch = _find_char(account_id, char_inven)
        talent_group = gamedata.cooking_talent_group_for_char(int(ch["Id"])) if ch else 705
        talent_lv = max(1, int(ch.get("TalentLevel") or 1)) if ch else 1
        cat_per, exp_per = gamedata.talent_skill_catalyst(talent_group, talent_lv)
        if cat_per * cnt > 0:
            consume_currency(account_id, REWARD_TYPE_CATALYST, cat_per * cnt)
        m_types = row.get("MaterialItemType") or []
        m_ids = row.get("MaterialItemId") or []
        m_cnts = row.get("MaterialItemCount") or []
        for mt, mi, mc in zip(m_types, m_ids, m_cnts):
            if int(mt or 0) > 0 and int(mc or 0) > 0:
                consume_currency(account_id, int(mt), int(mc) * cnt, int(mi or 0))
        res_type = int(row.get("ResultItemType") or 8)
        res_id = int(row.get("ResultItemId") or 0)
        res_cnt = max(1, int(row.get("ResultItemCount") or 1)) * cnt
        added = economy_repo.add_item(
            account_id, res_type, res_id, res_cnt,
            next_inven_fn=lambda: account_repo.next_inven_index(account_id),
        )
        add_exp = exp_per * cnt
        if ch and add_exp > 0:
            ch["TalentExp"] = int(ch.get("TalentExp") or 0) + add_exp
            roster_repo.upsert_char(account_id, ch)
        produced = {
            "InvenIndex": int(added["InvenIndex"]),
            "Id": res_id,
            "Type": res_type,
            "Count": res_cnt,
            "TimeValue": _now_ms(),
        }
    return ([produced], add_exp)


def talent_skill_use(account_id: int, char_inven: int, object_ids: list[int] | None = None,
                     pack_id: int = 0) -> dict:
    """使用地图天赋技能：扣减特效药、增加天赋经验并可拾取目标交互物。"""
    with UnitOfWork(account_id):
        ch = _find_char(account_id, char_inven)
        tgroup = gamedata.cooking_talent_group_for_char(int(ch["Id"])) if ch else 101
        tlv = max(1, int(ch.get("TalentLevel") or 1)) if ch else 1
        cat_cost, add_exp = gamedata.talent_skill_catalyst(tgroup, tlv)
        if cat_cost > 0:
            consume_currency(account_id, REWARD_TYPE_CATALYST, cat_cost)
        if ch and add_exp > 0:
            ch["TalentExp"] = int(ch.get("TalentExp") or 0) + add_exp
            roster_repo.upsert_char(account_id, ch)
        items: list[dict] = []
        if object_ids and pack_id > 0:
            for oid in object_ids:
                entries = gamedata.field_object_rewards(pack_id, int(oid))
                if entries:
                    b = grant_rewards(account_id, entries, source=f"talent_skill pack{pack_id}/{oid}")
                    items.extend(b.get("ItemInfo") or [])
        return {
            "TalentSkillInfo": {"GroupId": tgroup, "EndTime": 0, "CoolTime": 0, "UseCount": 1},
            "ItemInfo": items,
            "AddTalentExp": add_exp,
            "IsSuccess": True,
        }


def talent_skill_upgrade(account_id: int, char_inven: int, items: list[dict] | None = None) -> list[dict]:
    """升级角色天赋等级：优先按客户端 ItemInfo 扣减，空时按 TalentTable -> TalentGrowthTable 扣减。"""
    with UnitOfWork(account_id):
        ch = _find_char(account_id, char_inven)
        if not ch:
            raise ValueError(f"Char not found: {char_inven}")
        tid = gamedata.cooking_talent_group_for_char(int(ch["Id"]))
        trow = gamedata.talent_row(tid) or {}
        max_lv = max(1, int(trow.get("MaxLevel") or 5))
        cur_lv = max(1, int(ch.get("TalentLevel") or 1))
        if cur_lv >= max_lv:
            return []
        if items:
            for it in items:
                ct, ci, cc = int(it.get("Type") or 0), int(it.get("Id") or 0), int(it.get("Count") or 0)
                if ct > 0 and cc > 0:
                    consume_currency(account_id, ct, cc, ci)
        else:
            tg = gamedata.talent_growth_row(int(trow.get("GrowthGroupId") or tid), cur_lv) or {}
            for gt, gi, gc in zip(tg.get("GrowthItemType") or [], tg.get("GrowthItemId") or [], tg.get("GrowthItemCount") or []):
                if int(gt or 0) > 0 and int(gc or 0) > 0:
                    consume_currency(account_id, int(gt), int(gc), int(gi or 0))
        ch["TalentLevel"] = cur_lv + 1
        roster_repo.upsert_char(account_id, ch)
    return []


def equip_making(account_id: int, char_inven: int, making_id: int, count: int = 1) -> tuple[list[dict], int]:
    """装备制作：按 EquipmentMakingTable 扣材料与特效药，通过 RandomBoxTable 生成随机装备实例。"""
    row = gamedata.equip_making_row(making_id)
    if not row:
        return ([], 0)
    cnt = max(1, int(count or 1))
    with UnitOfWork(account_id):
        ch = _find_char(account_id, char_inven)
        tgroup = gamedata.cooking_talent_group_for_char(int(ch["Id"])) if ch else 201
        tlv = max(1, int(ch.get("TalentLevel") or 1)) if ch else 1
        cat_per, exp_per = gamedata.talent_skill_catalyst(tgroup, tlv)
        if cat_per * cnt > 0:
            consume_currency(account_id, REWARD_TYPE_CATALYST, cat_per * cnt)
        for mt, mi, mc in zip(row.get("MaterialItemType") or [], row.get("MaterialItemId") or [], row.get("MaterialItemCount") or []):
            if int(mt or 0) > 0 and int(mc or 0) > 0:
                consume_currency(account_id, int(mt), int(mc) * cnt, int(mi or 0))
        res_id = int(row.get("ResultItemId") or 0)
        res_type = int(row.get("ResultItemType") or 9)
        entries: list[dict] = []
        if res_type == 9 or gamedata.random_box_row(res_id) is not None:
            entries = gamedata.open_random_box(res_id, cnt)
        elif res_type == REWARD_TYPE_EQUIP:
            entries = [{"Type": REWARD_TYPE_EQUIP, "Id": res_id, "Count": cnt}]
        bundle = grant_rewards(account_id, entries, source=f"equip_making {making_id} x{cnt}") if entries else {}
        add_exp = exp_per * cnt
        if ch and add_exp > 0:
            ch["TalentExp"] = int(ch.get("TalentExp") or 0) + add_exp
            roster_repo.upsert_char(account_id, ch)
        return (list(bundle.get("EquipInfo") or []), add_exp)


def equip_upgrade(account_id: int, equip_inven: int, *, target_level: int = 0,
                  max_tries: int = 1, gold_limit: int = 0) -> dict:
    """装备强化 / 连续强化：按 EquipmentGrowthTable 消耗金币材料并提升等级/解锁副词条。"""
    with UnitOfWork(account_id):
        eq = economy_repo.get_equip(account_id, equip_inven)
        if not eq:
            raise ValueError(f"Equip not found: {equip_inven}")
        base = dict(eq.get("BaseInfo") or {})
        eid = int(base.get("Id") or 0)
        erow = gamedata.equip_row(eid) or {}
        max_lv = max(1, int(erow.get("MaxLevel") or 9))
        ggid = int(erow.get("GrowthGroupId") or 10)
        sub_gids = list(erow.get("SubOptionGroupId") or [])
        sub_opts = list(base.get("SubOption") or [])
        rgroup = int(erow.get("RankGroupId") or 10)
        cur_ranks = gamedata.normalize_equip_ranks(base.get("Rank") or [0, 0, 0], rgroup, sub_opt_count=len(sub_opts))
        cur_lv = int(base.get("Level") or 0)
        tries_limit = int(max_tries or 1)
        if tries_limit <= 0:
            tries_limit = 99 if target_level > 0 else 1

        tries = 0
        used_gold = 0
        consumed: dict[tuple[int, int], int] = {}
        result_type = 1  # UPGRADE_FAIL fallback
        lack_items: list[dict] = []

        for _ in range(tries_limit):
            if cur_lv >= max_lv:
                result_type = 2  # UPGRADE_STOP_MAX_LEVEL
                break
            if target_level > 0 and cur_lv >= int(target_level):
                result_type = 6  # UPGRADE_STOP_TARGET_LEVEL
                break
            gr = gamedata.equip_growth_row(ggid, cur_lv) or {}
            u_types = gr.get("UpgradeItemType") or []
            u_ids = gr.get("UpgradeItemId") or []
            u_cnts = gr.get("UpgradeItemCount") or []
            gold_step = sum(int(c or 0) for t, c in zip(u_types, u_cnts) if int(t or 0) == 4)
            if gold_limit > 0 and used_gold + gold_step > gold_limit:
                result_type = 5  # UPGRADE_STOP_GOLD_LIMIT
                break
            try:
                for ut, ui, uc in zip(u_types, u_ids, u_cnts):
                    if int(ut or 0) > 0 and int(uc or 0) > 0:
                        consume_currency(account_id, int(ut), int(uc), int(ui or 0))
                        key = (int(ut), int(ui or 0))
                        consumed[key] = consumed.get(key, 0) + int(uc)
            except ValueError:
                result_type = 4  # UPGRADE_STOP_NOT_ENOUGH
                for ut, ui, uc in zip(u_types, u_ids, u_cnts):
                    if int(ut or 0) > 0 and int(uc or 0) > 0:
                        lack_items.append({"Type": int(ut), "Id": int(ui or 0), "Count": int(uc)})
                break
            used_gold += gold_step
            tries += 1
            ratio = float(gr.get("UpgradeSuccessRatio") or 1.0)
            if random.random() <= ratio:
                cur_lv += 1
                result_type = 0  # UPGRADE_SUCCESS
                if cur_lv in (3, 6, 9):
                    slot = (cur_lv // 3) - 1
                    rolled = gamedata.roll_equip_ranks(rgroup, 3)
                    while len(sub_opts) <= slot and len(sub_opts) < len(sub_gids):
                        opt = gamedata.roll_equip_option(int(sub_gids[len(sub_opts)] or 0))
                        if not opt:
                            break
                        sidx = len(sub_opts)
                        sub_opts.append(opt)
                        if sidx < len(cur_ranks):
                            cur_ranks[sidx] = rolled[sidx] if sidx < len(rolled) else 1
                if target_level > 0 and cur_lv >= int(target_level):
                    result_type = 3  # UPGRADE_STOP_SUCCESS
                    break
            else:
                result_type = 1

        base["Level"] = cur_lv
        base["SubOption"] = sub_opts
        base["Rank"] = gamedata.normalize_equip_ranks(cur_ranks, rgroup, sub_opt_count=len(sub_opts))
        eq["BaseInfo"] = base
        eq = economy_repo.upsert_equip(account_id, eq)
        owner = _find_char(account_id, int(eq.get("UseChar") or 0))
        return {
            "EquipInfo": eq,
            "CharInfo": owner,
            "ResultType": result_type,
            "TryCount": tries,
            "ConsumeItemInfo": [{"Type": t, "Id": i, "Count": c} for (t, i), c in consumed.items()],
            "LackItemInfo": lack_items,
            "UpgradeUsedGold": used_gold,
        }


def equip_smelting(account_id: int, equip_inven: int, *, max_tries: int = 1, target_score: int = 0) -> dict:
    """装备精炼（重随品质Rank）：按 EquipmentGradeTable 扣费并重随 RankValue。"""
    with UnitOfWork(account_id):
        eq = economy_repo.get_equip(account_id, equip_inven)
        if not eq:
            raise ValueError(f"Equip not found: {equip_inven}")
        base = dict(eq.get("BaseInfo") or {})
        erow = gamedata.equip_row(int(base.get("Id") or 0)) or {}
        grade_row = gamedata.equip_grade_row(int(erow.get("Grade") or 1)) or {}
        rgroup = int(erow.get("RankGroupId") or 10)
        sub_count = len(base.get("SubOption") or [])
        cur_ranks = gamedata.normalize_equip_ranks(base.get("Rank") or [0, 0, 0], rgroup, sub_opt_count=sub_count)

        tries = 0
        successes = 0
        consumed: dict[tuple[int, int], int] = {}
        lack_items: list[dict] = []
        result_type = 0
        for _ in range(max(1, int(max_tries or 1))):
            try:
                for st, si, sc in zip(
                    grade_row.get("RankSmeltItemType") or [],
                    grade_row.get("RankSmeltItemId") or [],
                    grade_row.get("RankSmeltItemCount") or [],
                ):
                    if int(st or 0) > 0 and int(sc or 0) > 0:
                        consume_currency(account_id, int(st), int(sc), int(si or 0))
                        key = (int(st), int(si or 0))
                        consumed[key] = consumed.get(key, 0) + int(sc)
            except ValueError:
                result_type = 4
                break
            tries += 1
            rolled = gamedata.roll_equip_ranks(rgroup, max(3, len(cur_ranks)))
            new_ranks = [rolled[i] if i < sub_count else 0 for i in range(max(3, len(cur_ranks)))]
            if gamedata.equip_rank_score(rgroup, new_ranks) >= gamedata.equip_rank_score(rgroup, cur_ranks):
                cur_ranks = new_ranks
                successes += 1
            if target_score > 0 and gamedata.equip_rank_score(rgroup, cur_ranks) >= target_score:
                result_type = 3
                break

        base["Rank"] = cur_ranks
        eq["BaseInfo"] = base
        eq = economy_repo.upsert_equip(account_id, eq)
        owner = _find_char(account_id, int(eq.get("UseChar") or 0))

        from store import repo as legacy_repo
        mcfg = gamedata.equip_mileage_config()
        m_use_type = int(mcfg.get("UseItemType") or 8)
        m_use_id = int(mcfg.get("UseItemId") or 10)
        threshold = max(1, int(mcfg.get("UseItemCount") or 1000))
        m_type = int(mcfg.get("MileageItemType") or 68)
        m_unit = max(1, int(mcfg.get("MileageItemCount") or 1))
        spent_crystal = int(consumed.get((m_use_type, m_use_id), 0))
        sec = dict(legacy_repo.get_section(account_id, "equip:mileage") or {})
        gage = max(0, int(sec.get("gage") or 0)) + spent_crystal
        mileage_bundle = empty_bundle()
        if gage >= threshold:
            award_cnt = (gage // threshold) * m_unit
            gage = gage % threshold
            mileage_bundle = grant_rewards(
                account_id,
                [{"Type": m_type, "Id": 0, "Count": award_cnt}],
                source="equip_smelt_mileage",
            )
        sec["gage"] = gage
        legacy_repo.save_section(account_id, "equip:mileage", sec)

        return {
            "EquipInfo": eq,
            "CharInfo": owner,
            "ResultType": result_type,
            "ResultGrade": cur_ranks,
            "EquipMileageExchangeGage": gage,
            "RewardInfoBundle": mileage_bundle,
            "TryCount": tries,
            "SuccessCount": successes,
            "ConsumeItemInfo": [{"Type": t, "Id": i, "Count": c} for (t, i), c in consumed.items()],
            "LackItemInfo": lack_items,
        }


def equip_break(account_id: int, equip_invens: list[int]) -> dict:
    """装备分解：删除装备并按 EquipmentGrowthTable.BreakResult* 返还精炼粉尘/金币。"""
    entries: list[dict] = []
    with UnitOfWork(account_id):
        for inven in (equip_invens or []):
            eq = economy_repo.get_equip(account_id, int(inven))
            if not eq or int(eq.get("LockFlag") or 0) != 0:
                continue
            base = eq.get("BaseInfo") or {}
            erow = gamedata.equip_row(int(base.get("Id") or 0)) or {}
            gr = gamedata.equip_growth_row(int(erow.get("GrowthGroupId") or 10), int(base.get("Level") or 0)) or {}
            if economy_repo.delete_equip(account_id, int(inven)):
                for bt, bi, bc in zip(
                    gr.get("BreakResultItemType") or [],
                    gr.get("BreakResultItemId") or [],
                    gr.get("BreakResultItemCount") or [],
                ):
                    if int(bt or 0) > 0 and int(bc or 0) > 0:
                        entries.append({"Type": int(bt), "Id": int(bi or 0), "Count": int(bc)})
        return grant_rewards(account_id, entries, source=f"equip_break x{len(equip_invens or [])}") if entries else empty_bundle()


def equip_option_reroll(account_id: int, equip_inven: int, main_locks: list[bool],
                        sub_locks: list[bool], consume_items: list[dict] | None = None) -> tuple[list[dict], list[dict]]:
    """重随装备主/副词条（锁定项保留，结果暂存 user_flag 待 Confirm 确认）。"""
    import json
    with UnitOfWork(account_id):
        eq = economy_repo.get_equip(account_id, equip_inven)
        if not eq:
            raise ValueError(f"Equip not found: {equip_inven}")
        for ci in (consume_items or []):
            ct, cid, cc = int(ci.get("Type") or 0), int(ci.get("Id") or 0), int(ci.get("Count") or 0)
            if ct > 0 and cc > 0:
                consume_currency(account_id, ct, cc, cid)
        base = eq.get("BaseInfo") or {}
        erow = gamedata.equip_row(int(base.get("Id") or 0)) or {}
        old_main = list(base.get("MainOption") or [])
        old_sub = list(base.get("SubOption") or [])
        main_gids = list(erow.get("MainOptionGroupId") or [])
        sub_gids = list(erow.get("SubOptionGroupId") or [])

        new_main: list[dict] = []
        for idx, opt in enumerate(old_main):
            locked = bool(main_locks[idx]) if idx < len(main_locks) else False
            if locked:
                new_main.append(opt)
            else:
                gid = int(main_gids[idx]) if idx < len(main_gids) else int(opt.get("GroupId") or 0)
                new_main.append(gamedata.roll_equip_option(gid) or opt)

        new_sub: list[dict] = []
        for idx, opt in enumerate(old_sub):
            locked = bool(sub_locks[idx]) if idx < len(sub_locks) else False
            if locked:
                new_sub.append(opt)
            else:
                gid = int(sub_gids[idx]) if idx < len(sub_gids) else int(opt.get("GroupId") or 0)
                new_sub.append(gamedata.roll_equip_option(gid) or opt)

        account_repo.set_flag(
            account_id, f"equip_reroll:{int(equip_inven)}",
            json.dumps({"main": new_main, "sub": new_sub}, ensure_ascii=False),
        )
        return (new_main, new_sub)


def equip_option_reroll_confirm(account_id: int, equip_inven: int, is_confirm: bool) -> tuple[dict | None, dict | None]:
    import json
    with UnitOfWork(account_id):
        eq = economy_repo.get_equip(account_id, equip_inven)
        if not eq:
            return (None, None)
        raw = account_repo.get_flag(account_id, f"equip_reroll:{int(equip_inven)}")
        if is_confirm and raw:
            data = json.loads(raw)
            base = dict(eq.get("BaseInfo") or {})
            if data.get("main") is not None:
                base["MainOption"] = data["main"]
            if data.get("sub") is not None:
                base["SubOption"] = data["sub"]
            eq["BaseInfo"] = base
            eq = economy_repo.upsert_equip(account_id, eq)
        account_repo.set_flag(account_id, f"equip_reroll:{int(equip_inven)}", "")
        owner = _find_char(account_id, int(eq.get("UseChar") or 0))
        return (eq, owner)


# ------------------------------------------------------------------ Phase 3：道具锁定/丢弃、仓库存取、装备标记、扩容与商店收藏
def item_lock(account_id: int, locks: list[dict]) -> None:
    with UnitOfWork(account_id):
        for row in (locks or []):
            inven = int(row.get("InvenIndex") or 0)
            kf = int(row.get("KeepFlag") or 0)
            if inven:
                economy_repo.update_item_keep_flag(account_id, inven, kf)


def item_dump(account_id: int, item_info: dict) -> None:
    if not isinstance(item_info, dict):
        return
    inven = int(item_info.get("InvenIndex") or 0)
    cnt = max(1, int(item_info.get("Count") or 1))
    itype = int(item_info.get("Type") or 0)
    iid = int(item_info.get("Id") or 0)
    with UnitOfWork(account_id):
        if inven:
            economy_repo.consume_item_by_inven(account_id, inven, cnt)
        elif itype > 0:
            economy_repo.consume_item(account_id, itype, iid, cnt)


def list_item_storage(account_id: int) -> list[dict]:
    from store import repo
    sec = repo.get_section(account_id, "storage:items")
    if isinstance(sec, dict):
        return [dict(v) for k, v in sorted(sec.items())]
    return []


def item_storage_put(account_id: int, item_info: dict) -> list[dict]:
    from store import repo
    if not isinstance(item_info, dict):
        return []
    inven = int(item_info.get("InvenIndex") or 0)
    cnt = max(1, int(item_info.get("Count") or 1))
    itype = int(item_info.get("Type") or 0)
    iid = int(item_info.get("Id") or 0)
    with UnitOfWork(account_id):
        if inven:
            owned = economy_repo.get_item_by_inven(account_id, inven)
            if not owned:
                raise ValueError(f"Item not found: inven={inven}")
            itype = int(owned.get("Type") or itype)
            iid = int(owned.get("Id") or iid)
            economy_repo.consume_item_by_inven(account_id, inven, cnt)
        else:
            res = economy_repo.consume_item(account_id, itype, iid, cnt)
            inven = int(res.get("InvenIndex") or 0)

        sec = dict(repo.get_section(account_id, "storage:items") or {})
        key = f"{itype}:{iid}"
        cur = dict(sec.get(key) or {
            "InvenIndex": inven or account_repo.next_inven_index(account_id),
            "Id": iid,
            "Type": itype,
            "Count": 0,
            "TimeValue": _now_ms(),
        })
        cur["Count"] = int(cur.get("Count") or 0) + cnt
        sec[key] = cur
        repo.save_section(account_id, "storage:items", sec)
        return [cur]


def item_storage_out(account_id: int, item_info: dict) -> list[dict]:
    from store import repo
    if not isinstance(item_info, dict):
        return []
    inven = int(item_info.get("InvenIndex") or 0)
    cnt = max(1, int(item_info.get("Count") or 1))
    itype = int(item_info.get("Type") or 0)
    iid = int(item_info.get("Id") or 0)
    with UnitOfWork(account_id):
        sec = dict(repo.get_section(account_id, "storage:items") or {})
        target_key = None
        for k, v in sec.items():
            if (inven and int(v.get("InvenIndex") or 0) == inven) or (
                itype and int(v.get("Type") or 0) == itype and int(v.get("Id") or 0) == iid
            ):
                target_key = k
                break
        if not target_key:
            raise ValueError(f"Storage item not found: inven={inven} ({itype},{iid})")
        cur = dict(sec[target_key])
        have = int(cur.get("Count") or 0)
        if have < cnt:
            raise ValueError(f"Not enough storage item: need={cnt}, have={have}")
        st_type = int(cur.get("Type") or itype)
        st_id = int(cur.get("Id") or iid)
        new_cnt = have - cnt
        if new_cnt <= 0:
            sec.pop(target_key, None)
        else:
            cur["Count"] = new_cnt
            sec[target_key] = cur
        repo.save_section(account_id, "storage:items", sec)

        added = economy_repo.add_item(
            account_id, st_type, st_id, cnt,
            next_inven_fn=lambda: account_repo.next_inven_index(account_id),
        )
        return [{
            "InvenIndex": int(added["InvenIndex"]),
            "Id": st_id,
            "Type": st_type,
            "Count": cnt,
            "TimeValue": _now_ms(),
        }]


def item_storage_update(account_id: int, items: list[dict]) -> None:
    from store import repo
    with UnitOfWork(account_id):
        sec: dict[str, dict] = {}
        for it in (items or []):
            if not isinstance(it, dict):
                continue
            t = int(it.get("Type") or 0)
            i = int(it.get("Id") or 0)
            inven = int(it.get("InvenIndex") or 0) or account_repo.next_inven_index(account_id)
            row = dict(it)
            row["InvenIndex"] = inven
            sec[f"{t}:{i}:{inven}"] = row
        repo.save_section(account_id, "storage:items", sec)


def list_equip_storage(account_id: int) -> list[dict]:
    from store import repo
    sec = repo.get_section(account_id, "storage:equips")
    if isinstance(sec, dict):
        return [dict(sec[k]) for k in sorted(sec, key=lambda x: int(x) if str(x).isdigit() else 0)]
    return []


def equip_storage_put(account_id: int, equip_info: dict) -> dict | None:
    from store import repo
    if not isinstance(equip_info, dict):
        return None
    inven = int(equip_info.get("InvenIndex") or 0)
    if not inven:
        return None
    with UnitOfWork(account_id):
        eq = economy_repo.get_equip(account_id, inven)
        if not eq:
            raise ValueError(f"Equip not found: {inven}")
        if int(eq.get("UseChar") or 0) > 0:
            eq["UseChar"] = 0
        economy_repo.delete_equip(account_id, inven)
        sec = dict(repo.get_section(account_id, "storage:equips") or {})
        sec[str(inven)] = dict(eq)
        repo.save_section(account_id, "storage:equips", sec)
        return eq


def equip_storage_out(account_id: int, equip_info: dict) -> dict | None:
    from store import repo
    if not isinstance(equip_info, dict):
        return None
    inven = int(equip_info.get("InvenIndex") or 0)
    if not inven:
        return None
    with UnitOfWork(account_id):
        sec = dict(repo.get_section(account_id, "storage:equips") or {})
        eq = sec.pop(str(inven), None)
        if not isinstance(eq, dict):
            raise ValueError(f"Storage equip not found: {inven}")
        repo.save_section(account_id, "storage:equips", sec)
        return economy_repo.upsert_equip(account_id, eq)


def equip_mark_set(account_id: int, equip_inven: int, mark: str) -> None:
    with UnitOfWork(account_id):
        eq = economy_repo.get_equip(account_id, int(equip_inven))
        if eq:
            eq["Mark"] = str(mark or "")
            economy_repo.upsert_equip(account_id, eq)


def equip_mark_delete(account_id: int, equip_inven: int) -> None:
    with UnitOfWork(account_id):
        eq = economy_repo.get_equip(account_id, int(equip_inven))
        if eq and "Mark" in eq:
            eq.pop("Mark", None)
            economy_repo.upsert_equip(account_id, eq)


def expand_user_slot(account_id: int, field_name: str, add_count: int, default_base: int = 0) -> int:
    inc = max(0, int(add_count or 0))
    with UnitOfWork(account_id):
        prof = account_repo.get_profile(account_id)
        if field_name == "PresetSlot":
            new_val = max(1, int(prof.get("preset_slot") or default_base or 5) + inc)
            prof["preset_slot"] = new_val
            account_repo.upsert_profile(account_id, prof)
            return new_val
        extra = dict(prof.get("extra_user") or {})
        cur = int(extra.get(field_name) if extra.get(field_name) is not None else default_base)
        new_val = cur + inc
        extra[field_name] = new_val
        prof["extra_user"] = extra
        account_repo.upsert_profile(account_id, prof)
        return new_val


def list_shop_favorites(account_id: int) -> list[dict]:
    from store import repo
    sec = repo.get_section(account_id, "shop:favorites") or []
    by_shop: dict[int, list[int]] = {}
    for x in sec:
        if not isinstance(x, dict):
            continue
        sid = int(x.get("ShopId") or 0)
        pids = x.get("ProductId")
        if isinstance(pids, list):
            arr = [int(p) for p in pids if int(p)]
        elif pids:
            arr = [int(pids)]
        else:
            arr = []
        cur = by_shop.setdefault(sid, [])
        for p in arr:
            if p not in cur:
                cur.append(p)
    return [{"ShopId": sid, "ProductId": sorted(pids)} for sid, pids in sorted(by_shop.items()) if pids]


def shop_favorite_save(account_id: int, shop_id: int, product_id: int, is_add: bool) -> list[dict]:
    from store import repo
    sid, pid = int(shop_id or 0), int(product_id or 0)
    with UnitOfWork(account_id):
        cur = list_shop_favorites(account_id)
        by_shop = {int(x["ShopId"]): list(x.get("ProductId") or []) for x in cur}
        arr = by_shop.setdefault(sid, [])
        if is_add:
            if pid and pid not in arr:
                arr.append(pid)
        else:
            by_shop[sid] = [p for p in arr if p != pid]
        out = [{"ShopId": k, "ProductId": sorted(v)} for k, v in sorted(by_shop.items()) if v]
        repo.save_section(account_id, "shop:favorites", out)
        return out


def shop_favorite_migration(account_id: int, favorites: list[dict]) -> list[dict]:
    from store import repo
    clean: list[dict] = []
    for x in (favorites or []):
        if not isinstance(x, dict):
            continue
        pids = x.get("ProductId")
        arr = [int(p) for p in pids if int(p)] if isinstance(pids, list) else ([int(pids)] if pids else [])
        clean.append({"ShopId": int(x.get("ShopId") or 0), "ProductId": sorted(set(arr))})
    with UnitOfWork(account_id):
        repo.save_section(account_id, "shop:favorites", clean)
    return clean


# ------------------------------------------------------------------ 功能开放节点控制（Type=19）
def resolve_content_open_ticket(req_type: int) -> int:
    """根据 ContentOpenRequest.Type 映射到待发放的 ContentTicket Id。"""
    t = int(req_type or 0)
    if t == 1:
        # FriendshipUIBase 访问亲密度系统时发起 ContentOpenRequest(Type=1) -> TicketId=42
        return 42
    rows = gamedata.content_open_catalog()
    for r in rows:
        if int(r.get("TicketId") or 0) == t:
            return t
    matches = [r for r in rows if int(r.get("GroupId") or 0) == t and int(r.get("TicketId") or 0) > 0]
    if len(matches) == 1:
        return int(matches[0]["TicketId"])
    return 0


def get_content_open_status(account_id: int) -> dict:
    import live_ops
    co = live_ops.get_content_open_config()
    owned_tickets: dict[str, dict] = {}
    for it in economy_repo.list_items(account_id):
        if int(it.get("Type") or 0) == REWARD_TYPE_CONTENT_TICKET:
            tid = int(it.get("Id") or 0)
            if tid > 0:
                owned_tickets[str(tid)] = {
                    "Count": max(1, int(it.get("Count") or 1)),
                    "ExpiryTime": int(it.get("ExpiryTime") or SENTINEL_EXPIRY),
                }
    lock_set = {int(x) for x in (co.get("force_lock_tickets") or []) if int(x) > 0}
    open_set = {int(x) for x in (co.get("force_open_tickets") or []) if int(x) > 0}
    if co.get("unlock_all_features"):
        open_set.update(gamedata.content_open_preset_tickets("all_permanent"))
    effective = sorted(({int(k) for k in owned_tickets} - (lock_set - open_set)) | open_set)
    return {
        "config": co,
        "owned_tickets": owned_tickets,
        "effective_tickets": effective,
        "catalog": gamedata.content_open_catalog(),
    }


def set_account_content_tickets(account_id: int, ticket_ids: list[int], unlocked: bool, *,
                                days: int = 365) -> dict:
    tids = sorted({int(x) for x in (ticket_ids or []) if int(x) > 0})
    timed_set = gamedata.content_open_timed_tickets()
    d = max(1, int(days or 365))
    timed_exp = _now_ms() + d * 86400 * 1000
    with UnitOfWork(account_id):
        for tid in tids:
            if unlocked:
                exp = timed_exp if tid in timed_set else SENTINEL_EXPIRY
                economy_repo.upsert_content_ticket(
                    account_id, tid, exp,
                    next_inven_fn=lambda: account_repo.next_inven_index(account_id),
                )
            else:
                economy_repo.delete_item(account_id, REWARD_TYPE_CONTENT_TICKET, tid)
    return get_content_open_status(account_id)


def apply_content_open_preset(account_id: int, preset: str, *, scope: str = "account",
                              via_mail: bool = False, days: int = 365) -> dict:
    import live_ops
    from domain import mail_shop
    p = str(preset or "").strip().lower()
    sc = str(scope or "account").strip().lower()

    if sc == "global":
        if p == "reset_story":
            live_ops.save_content_open_config({
                "unlock_all_features": False,
                "force_open_tickets": [],
                "force_lock_tickets": [],
            })
        elif p == "all_permanent":
            live_ops.save_content_open_config({"unlock_all_features": True})
        else:
            tids = gamedata.content_open_preset_tickets(p)
            cur = live_ops.get_content_open_config()
            merged = sorted(set(int(x) for x in (cur.get("force_open_tickets") or [])) | set(tids))
            live_ops.save_content_open_config({"force_open_tickets": merged})
        return get_content_open_status(account_id)

    if p == "reset_story":
        all_tids = sorted({int(r["TicketId"]) for r in gamedata.content_open_catalog() if int(r.get("TicketId") or 0) > 0})
        return set_account_content_tickets(account_id, all_tids, False)

    tids = gamedata.content_open_preset_tickets(p)
    if via_mail and tids:
        items = [{"Type": REWARD_TYPE_CONTENT_TICKET, "Id": tid, "Count": 1} for tid in tids]
        label_map = {
            "core_ui": "核心功能全开",
            "all_packs": "全部内容包与狩猎场",
            "all_monthly": "全部月卡签到",
            "all_permanent": "全部常驻功能节点",
        }
        mail_shop.send_admin_mail(
            account_id,
            {"title": f"功能开放：{label_map.get(p, p)}（共 {len(tids)} 项）", "items": items},
        )
        return get_content_open_status(account_id)

    return set_account_content_tickets(account_id, tids, True, days=days)
