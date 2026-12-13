# -*- coding: utf-8 -*-
"""联机社交与排行领域服务：好友、助战、小屋串门、全服榜单、角色投票、聊天HTTP与房间信息。"""
from __future__ import annotations

import base64
import json
import time

import gamedata
import protocol
from config import config
from domain import economy
from domain import social_life as sl_dom
from store.repos import account_repo, economy_repo, multiplayer_repo, roster_repo
from store.uow import UnitOfWork


def _now_ms() -> int:
    return int(time.time() * 1000)


def guild_base_for_account(account_id: int) -> dict:
    """构造客户端非空要求的 GuildBaseDBInfo（未入会则返回全默认值）。"""
    g, _m = multiplayer_repo.get_member_guild(account_id)
    if g is None:
        return {"Id": 0, "Name": "", "Icon": 0, "IconColor": "", "Grade": 0}
    return {
        "Id": int(g["id"]),
        "Name": str(g.get("name") or ""),
        "Icon": int(g.get("icon") or 1),
        "IconColor": str(g.get("icon_color") or "#FFFFFF"),
        "Grade": int(g.get("level") or 1),
    }


def _costume_base_list(account_id: int, limit: int = 3) -> list[dict]:
    slots = multiplayer_repo.list_supporters(account_id)
    out: list[dict] = []
    if slots:
        costumes = {int(c["InvenIndex"]): c for c in roster_repo.list_costumes(account_id)}
        for s in slots[:limit]:
            c = costumes.get(int(s["costume_inven_index"]))
            if c:
                out.append({
                    "Id": int(c.get("Id") or 0),
                    "Level": int(c.get("Level") or 0),
                    "DesignId": int(c.get("DesignId") or 0),
                })
    if not out:
        for c in roster_repo.list_costumes(account_id)[:limit]:
            out.append({
                "Id": int(c.get("Id") or 0),
                "Level": int(c.get("Level") or 0),
                "DesignId": int(c.get("DesignId") or 0),
            })
    return out


def build_friend_db_info(account_id: int, date_ms: int = 0) -> dict:
    acct = account_repo.get_account_by_id(account_id)
    if acct is None:
        return {
            "OwnerIndex": 0,
            "PortraitCostumeId": 0,
            "PortraitCostumeDesignId": 0,
            "UserId": "",
            "TitleId": 0,
            "Date": int(date_ms or 0),
            "GuildBaseInfo": {"Id": 0, "Name": "", "Icon": 0, "IconColor": "", "Grade": 0},
            "LastLoginDate": 0,
            "SupporterInfo": [],
        }
    prof = account_repo.get_profile(account_id)
    return {
        "OwnerIndex": int(acct["owner_index"]),
        "PortraitCostumeId": int(prof.get("portrait_costume_id") or 64701),
        "PortraitCostumeDesignId": int(prof.get("portrait_costume_design_id") or 0),
        "UserId": str(acct.get("user_id") or f"Player_{acct['owner_index']}"),
        "TitleId": int(prof.get("title_id") or 0),
        "Date": int(date_ms or acct.get("created_at") or _now_ms()),
        "GuildBaseInfo": guild_base_for_account(account_id),
        "LastLoginDate": int(acct.get("last_login") or _now_ms()),
        "SupporterInfo": _costume_base_list(account_id, 3),
    }


# ------------------------------------------------------------------ 好友 (10)
def friend_info_list(account_id: int, include_all: bool = True) -> dict:
    friends = [build_friend_db_info(tid) for tid in multiplayer_repo.list_friend_ids(account_id, "accepted")]
    if not include_all:
        return {"FriendInfo": friends, "FriendRecv": [], "FriendSend": []}
    recv = [build_friend_db_info(oid) for oid in multiplayer_repo.list_incoming_friend_ids(account_id, "pending")]
    send = [build_friend_db_info(tid) for tid in multiplayer_repo.list_friend_ids(account_id, "pending")]
    return {"FriendInfo": friends, "FriendRecv": recv, "FriendSend": send}


def friend_receive_list(account_id: int) -> dict:
    return {"FriendInfo": [build_friend_db_info(oid) for oid in multiplayer_repo.list_incoming_friend_ids(account_id, "pending")]}


def friend_send_list(account_id: int) -> dict:
    return {"FriendInfo": [build_friend_db_info(tid) for tid in multiplayer_repo.list_friend_ids(account_id, "pending")]}


def friend_recommend(account_id: int) -> dict:
    exclude = set(multiplayer_repo.list_friend_ids(account_id, "accepted"))
    exclude |= set(multiplayer_repo.list_friend_ids(account_id, "pending"))
    exclude |= set(multiplayer_repo.list_incoming_friend_ids(account_id, "pending"))
    exclude.add(int(account_id))
    rec = [build_friend_db_info(int(a["id"])) for a in account_repo.list_accounts() if int(a["id"]) not in exclude][:20]
    return {"FriendInfo": rec}


def friend_search(target_owner_index: int) -> dict:
    acct = account_repo.get_account(int(target_owner_index or 0))
    if acct is None:
        return {"FriendInfo": build_friend_db_info(0)}
    return {"FriendInfo": build_friend_db_info(int(acct["id"]))}


def friend_send(account_id: int, target_owner_index: int) -> None:
    with UnitOfWork(account_id):
        target = account_repo.get_account(int(target_owner_index or 0))
        if target is None or int(target["id"]) == int(account_id):
            raise ValueError("目标玩家不存在或不能添加自己")
        tid = int(target["id"])
        cur = multiplayer_repo.get_friend_relation(account_id, tid)
        if cur and cur["status"] == "accepted":
            return
        # 若对方已经发过申请，则直接双向成为好友
        rev = multiplayer_repo.get_friend_relation(tid, account_id)
        if rev and rev["status"] == "pending":
            multiplayer_repo.upsert_friend_relation(account_id, tid, "accepted")
            multiplayer_repo.upsert_friend_relation(tid, account_id, "accepted")
        else:
            multiplayer_repo.upsert_friend_relation(account_id, tid, "pending")


def friend_accept(account_id: int, target_owner_index: int) -> dict:
    with UnitOfWork(account_id):
        target = account_repo.get_account(int(target_owner_index or 0))
        if target is None or int(target["id"]) == int(account_id):
            raise ValueError("目标玩家不存在")
        tid = int(target["id"])
        rev = multiplayer_repo.get_friend_relation(tid, account_id)
        if rev is None or rev["status"] != "pending":
            raise ValueError("未找到待处理的好友申请")
        multiplayer_repo.upsert_friend_relation(tid, account_id, "accepted")
        multiplayer_repo.upsert_friend_relation(account_id, tid, "accepted")
    return {"FriendInfo": build_friend_db_info(tid, _now_ms())}


def friend_refuse(account_id: int, target_owner_index: int) -> None:
    target = account_repo.get_account(int(target_owner_index or 0))
    if target is not None:
        tid = int(target["id"])
        rev = multiplayer_repo.get_friend_relation(tid, account_id)
        if rev and rev["status"] == "pending":
            multiplayer_repo.delete_friend_pair(account_id, tid)


def friend_remove(account_id: int, target_owner_index: int) -> None:
    target = account_repo.get_account(int(target_owner_index or 0))
    if target is not None:
        multiplayer_repo.delete_friend_pair(account_id, int(target["id"]))


def friend_send_remove(account_id: int, target_owner_index: int) -> None:
    target = account_repo.get_account(int(target_owner_index or 0))
    if target is not None:
        multiplayer_repo.delete_pending_friend_send(int(account_id), int(target["id"]))


# ------------------------------------------------------------------ 助战 (7)
def build_supporter_battle_char(account_id: int, char_inven: int, costume_inven: int) -> dict:
    ch = roster_repo.get_char(account_id, char_inven)
    if ch is None:
        chars = roster_repo.list_chars(account_id)
        ch = chars[0] if chars else protocol.fill_defaults("CharDBInfo")
    uid = gamedata.unique_char_id(int(ch.get("Id") or 0))
    costumes = [
        c for c in roster_repo.list_costumes(account_id)
        if int(c.get("InvenIndex") or 0) == int(costume_inven)
        or (uid and gamedata.unique_char_id(int((gamedata.costume_row(int(c.get("Id") or 0)) or {}).get("UseChar") or 0)) == uid)
    ]
    if not costumes:
        all_c = roster_repo.list_costumes(account_id)
        if all_c:
            costumes = [all_c[0]]
    equips = [e for e in economy_repo.list_equips(account_id) if int(e.get("UseChar") or 0) == int(ch.get("InvenIndex") or 0)]
    return {
        "CharInfo": ch,
        "CostumeInfo": costumes[:5],
        "EquipInfo": equips[:5],
        "AwakeInfo": {
            "UniqueCharId": int(uid or 0),
            "ImprintSlot1Level": 0,
            "ImprintSlot2Level": 0,
            "ImprintSlot3Level": 0,
            "IsAwake": False,
            "OwnerIndex": int((account_repo.get_account_by_id(account_id) or {}).get("owner_index") or 0),
        },
    }


def _supporter_char_proto_b64(bundle: dict) -> str:
    raw = protocol.encode("GuildSupporterBattleCharInfo", bundle)
    return base64.b64encode(raw).decode("ascii")


def _slot_info_dict(account_id: int, slot_row: dict) -> dict:
    acct = account_repo.get_account_by_id(account_id) or {}
    c = roster_repo.get_costume(account_id, int(slot_row["costume_inven_index"]))
    if c is None:
        cs = roster_repo.list_costumes(account_id)
        c = cs[0] if cs else {"Id": 64701}
    bundle = build_supporter_battle_char(account_id, int(slot_row["char_inven_index"]), int(slot_row["costume_inven_index"]))
    return {
        "OwnerIndex": int(acct.get("owner_index") or 0),
        "SlotIndex": int(slot_row["slot_index"]),
        "CostumeId": int(c.get("Id") or 64701),
        "Power": int(slot_row.get("power") or 1500),
        "BattleUseCount": int(slot_row.get("usage_count") or 0),
        "SupporterCharInfo": _supporter_char_proto_b64(bundle),
        "Date": int(slot_row.get("updated_at") or _now_ms()),
    }


def _build_supporter_deck(caller_aid: int, target_aid: int, friend_set: set[int]) -> dict | None:
    slots = multiplayer_repo.list_supporters(target_aid)
    if not slots:
        # 若对方未显式登记助战，取其前 1 个可用角色作为默认推荐助战
        chars = roster_repo.list_chars(target_aid)
        if not chars:
            return None
        ch = chars[0]
        c_inv = int(ch.get("UseCostume") or 0)
        if not c_inv:
            cs = roster_repo.list_costumes(target_aid)
            c_inv = int(cs[0]["InvenIndex"]) if cs else 0
        slots = [{
            "slot_index": 1,
            "char_inven_index": int(ch["InvenIndex"]),
            "costume_inven_index": c_inv,
            "power": max(1200, int(ch.get("Level") or 1) * 150),
            "usage_count": 0,
            "updated_at": _now_ms(),
        }]
    acct = account_repo.get_account_by_id(target_aid) or {}
    prof = account_repo.get_profile(target_aid)
    slot_infos = [_slot_info_dict(target_aid, s) for s in slots[:3]]
    return {
        "OwnerIndex": int(acct.get("owner_index") or 0),
        "UserId": str(acct.get("user_id") or ""),
        "TitleId": int(prof.get("title_id") or 0),
        "PortraitCostumeId": int(prof.get("portrait_costume_id") or 64701),
        "Greeting": str(prof.get("greeting") or ""),
        "IsFriend": int(target_aid) in friend_set,
        "GuildBaseInfo": guild_base_for_account(target_aid),
        "PortraitCostumeDesignId": int(prof.get("portrait_costume_design_id") or 0),
        "SupporterSlots": slot_infos,
        "UsageCount": sum(int(s.get("usage_count") or 0) for s in slots),
    }


def supporter_battle_info(account_id: int, battle_mode: int = 0) -> dict:
    _ = battle_mode
    fids = set(multiplayer_repo.list_friend_ids(account_id, "accepted"))
    friend_decks: list[dict] = []
    rec_decks: list[dict] = []
    for acct in account_repo.list_accounts():
        aid = int(acct["id"])
        if aid == int(account_id):
            continue
        deck = _build_supporter_deck(account_id, aid, fids)
        if deck is None:
            continue
        if aid in fids:
            friend_decks.append(deck)
        else:
            rec_decks.append(deck)
    return {"FriendSupporterInfo": friend_decks, "RecommendedSupporterInfo": rec_decks[:15]}


def supporter_register(account_id: int, slot_index: int, char_inven: int, costume_inven: int, power: int = 0) -> dict:
    slot = max(1, min(3, int(slot_index or 1)))
    ch = roster_repo.get_char(account_id, int(char_inven or 0))
    if ch is None:
        chars = roster_repo.list_chars(account_id)
        if not chars:
            raise ValueError("没有可登记的角色")
        ch = chars[0]
        char_inven = int(ch["InvenIndex"])
    if not costume_inven:
        costume_inven = int(ch.get("UseCostume") or 0)
    pw = int(power or max(1500, int(ch.get("Level") or 1) * 180))
    multiplayer_repo.upsert_supporter(account_id, slot, int(char_inven), int(costume_inven), pw)
    rows = [s for s in multiplayer_repo.list_supporters(account_id) if int(s["slot_index"]) == slot]
    return {"SupporterSlot": _slot_info_dict(account_id, rows[0])}


def supporter_remove(account_id: int, slot_index: int) -> None:
    multiplayer_repo.delete_supporter(account_id, int(slot_index or 1))


def supporter_detail(target_owner_index: int, slot_index: int) -> dict:
    target = account_repo.get_account(int(target_owner_index or 0))
    if target is None:
        return {"SupporterInfo": protocol.fill_defaults("SupporterSlotInfo")}
    tid = int(target["id"])
    rows = [s for s in multiplayer_repo.list_supporters(tid) if int(s["slot_index"]) == int(slot_index or 1)]
    if not rows:
        rows = multiplayer_repo.list_supporters(tid)
    if not rows:
        ch = (roster_repo.list_chars(tid) or [{}])[0]
        row = {
            "slot_index": int(slot_index or 1),
            "char_inven_index": int(ch.get("InvenIndex") or 0),
            "costume_inven_index": int(ch.get("UseCostume") or 0),
            "power": 1500,
            "usage_count": 0,
            "updated_at": _now_ms(),
        }
    else:
        row = rows[0]
    return {"SupporterInfo": _slot_info_dict(tid, row)}


def supporter_borrow(caller_aid: int, target_owner_index: int, slot_index: int) -> dict:
    target = account_repo.get_account(int(target_owner_index or 0))
    if target is None:
        raise ValueError("助战玩家不存在")
    tid = int(target["id"])
    if tid == int(caller_aid):
        raise ValueError("不能借用自己的助战角色")
    slot = int(slot_index or 1)
    multiplayer_repo.increment_supporter_usage(tid, slot)
    fids = set(multiplayer_repo.list_friend_ids(caller_aid, "accepted"))
    deck = _build_supporter_deck(caller_aid, tid, fids) or protocol.fill_defaults("SupporterDeckInfo")
    rows = [s for s in multiplayer_repo.list_supporters(tid) if int(s["slot_index"]) == slot]
    if rows:
        c_inv, co_inv = int(rows[0]["char_inven_index"]), int(rows[0]["costume_inven_index"])
    else:
        ch = (roster_repo.list_chars(tid) or [{}])[0]
        c_inv, co_inv = int(ch.get("InvenIndex") or 0), int(ch.get("UseCostume") or 0)
    return {
        "SupporterInfo": deck,
        "CanRequestFriend": (tid != caller_aid) and (tid not in fids),
        "SupporterCharInfo": build_supporter_battle_char(tid, c_inv, co_inv),
    }


def supporter_reward(account_id: int, ids: list[int] | None = None) -> dict:
    with UnitOfWork(account_id):
        pending = multiplayer_repo.claim_supporter_rewards(account_id)
        cnt = max(1, pending) if pending > 0 else 0
        bundle = economy.grant_rewards(account_id, [{"Type": 4, "Id": 0, "Count": cnt * 1000}], source="supporter_reward") if cnt else economy.empty_bundle()
    return {"Id": list(ids or []), "RewardBundle": bundle}


def supporter_info(account_id: int) -> dict:
    st = supporter_status(account_id)
    return {
        "SupporterInfo": st["SupporterInfo"],
        "GuildSupporterInfo": st["GuildSupporterInfo"],
    }


def supporter_status(account_id: int) -> dict:
    slots = multiplayer_repo.list_supporters(account_id)
    pending = sum(max(0, int(s.get("usage_count") or 0) - int(s.get("reward_count") or 0)) for s in slots)
    history = []
    for s in slots:
        if int(s.get("usage_count") or 0) > 0:
            c = roster_repo.get_costume(account_id, int(s["costume_inven_index"])) or {}
            history.append({
                "Id": int(s["slot_index"]),
                "UserId": (account_repo.get_account_by_id(account_id) or {}).get("user_id") or "",
                "CostumeId": int(c.get("Id") or 64701),
                "Date": int(s.get("updated_at") or _now_ms()),
            })
    sup_costumes = _costume_base_list(account_id, 3)
    g_sup: list[dict] = []
    g, _ = multiplayer_repo.get_member_guild(account_id)
    if g is not None:
        for gs in multiplayer_repo.list_guild_supporters(int(g["id"]), account_id):
            c = roster_repo.get_costume(account_id, int(gs["costume_inven_index"]))
            if c:
                g_sup.append({"Id": int(c.get("Id") or 0), "Level": int(c.get("Level") or 0), "DesignId": int(c.get("DesignId") or 0)})
    return {
        "SupporterRentalHistory": history,
        "SupporterInfo": sup_costumes,
        "GuildSupporterInfo": g_sup,
        "DailyRewardClaimCount": pending,
    }


# ------------------------------------------------------------------ 小屋串门 (3)
def myroom_search_friend(account_id: int) -> dict:
    rooms = [sl_dom.myroom_user_info(fid)["RoomInfo"] for fid in multiplayer_repo.list_friend_ids(account_id, "accepted")]
    return {"RoomInfo": rooms}


def myroom_search_guild(account_id: int) -> dict:
    g, _ = multiplayer_repo.get_member_guild(account_id)
    if g is None:
        return {"RoomInfo": []}
    rooms = []
    for m in multiplayer_repo.list_guild_members(int(g["id"])):
        maid = int(m["account_id"])
        if maid != int(account_id):
            rooms.append(sl_dom.myroom_user_info(maid)["RoomInfo"])
    return {"RoomInfo": rooms}


def myroom_search_recommend(account_id: int, rec_type: int = 0) -> dict:
    _ = rec_type
    rooms = [
        sl_dom.myroom_user_info(int(a["id"]))["RoomInfo"]
        for a in account_repo.list_accounts()
        if int(a["id"]) != int(account_id)
    ][:20]
    return {"RoomInfo": rooms}


# ------------------------------------------------------------------ 全服榜单 / 人气投票 / 推荐配队 / 社区奖励 (18)
def total_ranking() -> dict:
    pvp_rows = []
    for rank, r in enumerate(multiplayer_repo.list_pvp_leaderboard(20), 1):
        aid = int(r["account_id"])
        prof = account_repo.get_profile(aid)
        pvp_rows.append({
            "OwnerIndex": int(r["owner_index"]),
            "UserId": str(r["user_id"]),
            "UserExp": int(prof.get("exp") or 1),
            "PortraitCostumeId": int(prof.get("portrait_costume_id") or 64701),
            "PortraitCostumeDesignId": int(prof.get("portrait_costume_design_id") or 0),
            "GuildBaseInfo": guild_base_for_account(aid),
            "BaseInfo": {"Vp": int(r["vp"]), "Rank": rank, "WinCount": int(r["win_count"]), "LoseCount": int(r["lose_count"])},
            "TitleId": int(prof.get("title_id") or 0),
        })
    col_rows = []
    for rank, r in enumerate(multiplayer_repo.list_colosseum_leaderboard(20), 1):
        aid = int(r["account_id"])
        prof = account_repo.get_profile(aid)
        col_rows.append({
            "OwnerIndex": int(r["owner_index"]),
            "UserId": str(r["user_id"]),
            "UserExp": int(prof.get("exp") or 1),
            "PortraitCostumeId": int(prof.get("portrait_costume_id") or 64701),
            "PortraitCostumeDesignId": int(prof.get("portrait_costume_design_id") or 0),
            "GuildBaseInfo": guild_base_for_account(aid),
            "BaseInfo": {"Vp": int(r["vp"]), "Rank": rank, "WinCount": int(r["win_count"]), "LoseCount": int(r["lose_count"]), "TopPercent": 1.0},
            "TitleId": int(prof.get("title_id") or 0),
        })
    return {
        "PvpUserRankingInfo": pvp_rows,
        "MonsterHuntUserRankInfo": [],
        "GuildRankInfo": [],
        "ScheduleHistoryInfo": [],
        "ColosseumUserRankingInfo": col_rows,
        "PvpSeason": 1,
        "MonsterHuntSeason": 1,
        "GuildRaidSeason": 1,
        "ColosseumSeason": 1,
    }


def _evil_rank_user(account_id: int, rank: int, point: int) -> dict:
    acct = account_repo.get_account_by_id(account_id) or {}
    prof = account_repo.get_profile(account_id)
    return {
        "OwnerIndex": int(acct.get("owner_index") or 0),
        "UserId": str(acct.get("user_id") or ""),
        "UserExp": int(prof.get("exp") or 1),
        "PortraitCostumeId": int(prof.get("portrait_costume_id") or 64701),
        "PortraitCostumeDesignId": int(prof.get("portrait_costume_design_id") or 0),
        "GuildBaseInfo": guild_base_for_account(account_id),
        "Rank": int(rank),
        "Point": int(point),
        "TitleId": int(prof.get("title_id") or 0),
        "Date": int(prof.get("updated_at") or _now_ms()),
    }


def evil_castle_ranking_info(account_id: int, pack_id: int, season: int, stage_index: int) -> dict:
    _ = (pack_id, season, stage_index)
    rows = []
    my_row = None
    ranked = sorted(
        [(int(a["id"]), int(account_repo.get_profile(int(a["id"])).get("total_battle_power") or 1000)) for a in account_repo.list_accounts()],
        key=lambda x: -x[1],
    )
    for idx, (aid, pt) in enumerate(ranked[:50], 1):
        entry = _evil_rank_user(aid, idx, pt)
        rows.append(entry)
        if aid == int(account_id):
            my_row = entry
    if my_row is None:
        my_row = _evil_rank_user(account_id, len(rows) + 1, 1000)
    return {"UserRankingInfo": rows, "MyRankingInfo": my_row}


def evil_castle_stage_ranking_info(account_id: int, pack_id: int, season: int, stage_index: int) -> dict:
    res = evil_castle_ranking_info(account_id, pack_id, season, stage_index)
    my = res["MyRankingInfo"]
    return {
        "Rank": int(my["Rank"]),
        "Point": int(my["Point"]),
        "TotalRank": int(my["Rank"]),
        "TotalPoint": int(my["Point"]),
    }


def evil_castle_roguelike_rank_info(account_id: int) -> dict:
    acct = account_repo.get_account_by_id(account_id) or {}
    prof = account_repo.get_profile(account_id)
    my_row = {
        "OwnerIndex": int(acct.get("owner_index") or 0),
        "UserId": str(acct.get("user_id") or ""),
        "UserExp": int(prof.get("exp") or 1),
        "PortraitCostumeId": int(prof.get("portrait_costume_id") or 64701),
        "PortraitCostumeDesignId": int(prof.get("portrait_costume_design_id") or 0),
        "GuildBaseInfo": guild_base_for_account(account_id),
        "Rank": 1,
        "Score": int(prof.get("total_battle_power") or 1000),
        "TitleId": int(prof.get("title_id") or 0),
        "CrystalDamage": 0,
    }
    return {"UserRankInfo": [my_row], "MyRankInfo": my_row}


def monster_hunt_rank_info(account_id: int) -> dict:
    acct = account_repo.get_account_by_id(account_id) or {}
    prof = account_repo.get_profile(account_id)
    my_row = {
        "OwnerIndex": int(acct.get("owner_index") or 0),
        "UserId": str(acct.get("user_id") or ""),
        "UserExp": int(prof.get("exp") or 1),
        "PortraitCostumeId": int(prof.get("portrait_costume_id") or 64701),
        "PortraitCostumeDesignId": int(prof.get("portrait_costume_design_id") or 0),
        "GuildBaseInfo": guild_base_for_account(account_id),
        "Rank": 1,
        "Score": float(prof.get("total_battle_power") or 1000),
        "TitleId": int(prof.get("title_id") or 0),
        "RankTopPercent": 1.0,
    }
    return {"UserRankInfo": [my_row], "MyRankInfo": my_row}


def _vote_candidates() -> list[int]:
    cids = sorted({int(c.get("UniqueCharId") or 0) for c in gamedata.base_char_table() if int(c.get("UniqueCharId") or 0) > 0})
    return cids[:50] if cids else [1, 2, 3, 4, 5]


def char_vote_info(account_id: int) -> dict:
    rows = multiplayer_repo.get_char_votes(account_id, season=1)
    v_info = [
        {
            "Round": 1,
            "CandidateId": int(r["char_id"]),
            "TotalCount": int(r["votes"]),
            "NormalCount": int(r["votes"]),
            "AdditionalCount": 0,
        }
        for r in rows
        if int(r["votes"]) > 0
    ]
    favs = [int(r["char_id"]) for r in rows if int(r["is_favorite"]) > 0]
    voted = [int(r["char_id"]) for r in rows if int(r["votes"]) > 0]
    now = _now_ms()
    return {
        "CurrentRound": 1,
        "CandidateId": _vote_candidates(),
        "VoteInfo": v_info,
        "RewardInfo": [],
        "FavoriteCandidateId": favs,
        "NormalVoteCandidateId": voted,
        "NextDailyResetTime": now + 86400 * 1000,
        "IsDailyReset": False,
        "RoundScheduleInfo": [{"Round": 1, "StartTime": now - 86400 * 1000, "EndTime": now + 30 * 86400 * 1000}],
    }


def char_vote_save(account_id: int, candidate_id: int, vote_count: int) -> dict:
    cid = int(candidate_id or 1)
    cnt = max(1, int(vote_count or 1))
    with UnitOfWork(account_id):
        multiplayer_repo.upsert_char_vote(account_id, 1, cid, add_votes=cnt)
        bundle = economy.grant_rewards(account_id, [{"Type": 4, "Id": 0, "Count": 1000}], source=f"char_vote {cid}")
    rows = [r for r in multiplayer_repo.get_char_votes(account_id, 1) if int(r["char_id"]) == cid]
    total = int(rows[0]["votes"]) if rows else cnt
    return {
        "RewardInfoBundle": bundle,
        "NewRewardInfo": [],
        "ConsumeItemInfo": [],
        "VoteInfo": {"Round": 1, "CandidateId": cid, "TotalCount": total, "NormalCount": total, "AdditionalCount": 0},
    }


def char_vote_favorite(account_id: int, candidate_id: int, favorite: bool) -> None:
    multiplayer_repo.upsert_char_vote(account_id, 1, int(candidate_id or 1), add_votes=0, is_favorite=(1 if favorite else 0))


def char_vote_ranking() -> dict:
    totals = multiplayer_repo.char_vote_totals(1)
    ranking = [
        {"CandidateId": int(r["char_id"]), "VoteCount": int(r["total_votes"]), "Rank": idx, "LastRound": 1}
        for idx, r in enumerate(totals, 1)
    ]
    return {"EventId": 1, "CurrentRound": 1, "RankingInfo": ranking}


def char_vote_season_ranking() -> dict:
    totals = multiplayer_repo.char_vote_totals()
    out = [
        {"EventId": 1, "CandidateId": int(r["char_id"]), "TotalVoteCount": int(r["total_votes"]), "VoteCount": int(r["total_votes"])}
        for r in totals
    ]
    return {"SeasonRankingInfo": out}


def popular_costume_info(account_id: int) -> dict:
    rows = []
    for idx, c in enumerate(roster_repo.list_costumes(account_id)[:20], 1):
        rows.append({"Id": int(c.get("Id") or 0), "CountType0": max(10, 200 - idx), "CountType1": 50, "CountType2": 20, "Rank": idx, "Cost": 2})
    return {"Info": rows, "BattleCountInfo": {"CountType0": 1000, "CountType1": 500, "CountType2": 200}}


def popular_equip_info(unique_char_id: int) -> dict:
    return {"Info": []}


def recommend_deck_info() -> dict:
    return {"RecommendDeckInfo": []}


def community_reward_info(account_id: int) -> dict:
    raw = account_repo.get_flag(account_id, "community_rewards") or "[]"
    try:
        items = json.loads(raw)
    except Exception:
        items = []
    return {"CommunityRewardInfo": items}


def community_reward_claim(account_id: int, rtype: int, subtype: int) -> dict:
    with UnitOfWork(account_id):
        raw = account_repo.get_flag(account_id, "community_rewards") or "[]"
        try:
            items = json.loads(raw)
        except Exception:
            items = []
        pair = {"Type": int(rtype), "SubType": int(subtype)}
        if pair not in items:
            items.append(pair)
            account_repo.set_flag(account_id, "community_rewards", json.dumps(items))
            bundle = economy.grant_rewards(account_id, [{"Type": 3, "Id": 0, "Count": 300}], source=f"community_reward {rtype}/{subtype}")
        else:
            bundle = economy.empty_bundle()
    return {"RewardInfoBundle": bundle}


# ------------------------------------------------------------------ 聊天与多人小游戏房间信息 (8)
def chat_setting_update(account_id: int, auto_translate: int, global_chat: int, visual_flag: int) -> None:
    multiplayer_repo.update_chat_state(
        account_id,
        auto_translate=int(auto_translate or 0),
        global_chat=int(global_chat or 0),
        visual_flag=int(visual_flag or 0),
    )


def room_chat_block_add(account_id: int, target_owner_index: int) -> None:
    st = multiplayer_repo.ensure_chat_state(account_id)
    blocks = json.loads(st.get("blocks_json") or "[]")
    target = account_repo.get_account(int(target_owner_index or 0))
    uid = str((target or {}).get("user_id") or f"User_{target_owner_index}")
    blocks = [b for b in blocks if int(b.get("TargetOwnerIndex") or 0) != int(target_owner_index)]
    blocks.append({"TargetOwnerIndex": int(target_owner_index), "TargetUserId": uid, "BlockDate": _now_ms()})
    multiplayer_repo.update_chat_state(account_id, blocks_json=json.dumps(blocks, ensure_ascii=False))


def room_chat_block_remove(account_id: int, target_owner_index: int) -> None:
    st = multiplayer_repo.ensure_chat_state(account_id)
    blocks = json.loads(st.get("blocks_json") or "[]")
    blocks = [b for b in blocks if int(b.get("TargetOwnerIndex") or 0) != int(target_owner_index)]
    multiplayer_repo.update_chat_state(account_id, blocks_json=json.dumps(blocks, ensure_ascii=False))


def room_chat_report(account_id: int, target_owner_index: int, report_id: int, text: str, reason: str, chat_time: int) -> None:
    st = multiplayer_repo.ensure_chat_state(account_id)
    reports = json.loads(st.get("reports_json") or "[]")
    reports.append({
        "TargetOwnerIndex": int(target_owner_index or 0),
        "ReportId": int(report_id or 0),
        "Text": str(text or ""),
        "Reason": str(reason or ""),
        "ChatTime": int(chat_time or _now_ms()),
    })
    multiplayer_repo.update_chat_state(account_id, reports_json=json.dumps(reports, ensure_ascii=False))


def room_chat_report_and_block_info(account_id: int) -> dict:
    st = multiplayer_repo.ensure_chat_state(account_id)
    blocks = json.loads(st.get("blocks_json") or "[]")
    reports = json.loads(st.get("reports_json") or "[]")
    return {
        "ChatBlockInfo": blocks,
        "ReportUserInfo": {"ReportCount": len(reports), "ReportCountResetTime": _now_ms() + 86400 * 1000},
        "PenaltyInfo": {"StartTime": 0, "EndTime": 0, "ReportId": 0},
    }


def minigame_relay_server_info() -> dict:
    host = str(config.get("tcp_gateway.public_host", "127.0.0.1") or "127.0.0.1")
    port = str(int(config.get("tcp_gateway.port", 9900)))
    return {"ServerInfo": [{"Region": "LOCAL", "Ip": host, "Port": port}]}


def fishing_multi_room_info() -> dict:
    try:
        import tcp_gateway
        rooms = tcp_gateway.list_fishing_rooms()
    except Exception:
        rooms = []
    return {"RoomInfo": rooms}
