# -*- coding: utf-8 -*-
"""协议投影器（SSOT -> Protobuf Response DTO）。

所有需要向客户端回传状态的响应一律由本层从 v2 正规表统一组装，
确保同一事实在多个接口（例如 CharInfo 与 FieldDeckInfo、PackPreviewInfo 与 PackInGameInfo）保持 100% 同步。
"""
from __future__ import annotations

import copy
import time

import gamedata
import packdata
import protocol
import starter
from config import config
from domain import roster as roster_dom
from domain import world_quest as world_dom
from protocol import fill_defaults, now_ms
from store.repos import account_repo, economy_repo, mail_mission_repo, roster_repo, world_repo
from templates import templates


def _next_reset(now_ms_val: int, period_days: int) -> int:
    sec = now_ms_val // 1000
    day = sec // 86400
    target = day * 86400 + 20 * 3600
    while target <= sec:
        target += 86400 * period_days
    return target * 1000


def _user_db_info(account_id: int, acct: dict | None = None, profile: dict | None = None, *,
                  join_now: bool = False) -> dict:
    acct = acct or account_repo.get_account_by_id(account_id) or {}
    prof = profile or account_repo.get_profile(account_id)
    info = fill_defaults("UserDBInfo")
    for k, v in (prof.get("extra_user") or {}).items():
        if v not in (None, ""):
            info[k] = v

    info.update({
        "Gold": max(int(prof.get("gold") or 0), economy_repo.item_count(account_id, 4, 0)),
        "FreeJewelry": max(int(prof.get("free_jewelry") or 0), economy_repo.item_count(account_id, 3, 0)),
        "Jewelry": int(prof.get("jewelry") or 0),
        "Catalyst": int(prof.get("catalyst") or 0),
        "Mileage": int(prof.get("mileage") or 0),
        "CafeteriaCoin": max(int((prof.get("extra_user") or {}).get("CafeteriaCoin") or 0), economy_repo.item_count(account_id, 40, 0)),
        "DatingApFree": max(999, int((prof.get("extra_user") or {}).get("DatingApFree") or 0)),
        "Exp": int(prof.get("exp") or 0),
        "LevelReward": int(prof.get("level_reward") or 1),
        "NewbiePassStep": int(prof.get("newbie_pass_step") or 1),
        "PresetSlot": int(prof.get("preset_slot") or 5),
        "GuildRaidPresetSlot": int(prof.get("guild_raid_preset_slot") or 5),
        "LastPlayPackId": int(acct.get("last_play_pack") or 21),
        "OwnerIndex": int(acct["owner_index"]),
        "UserId": str(acct["user_id"]),
        "UserKey": str(acct["user_key"]),
        "LoginDate": now_ms(),
        "UnregDate": 0,
        "BlockDate": 0,
        "UserType": 0,
    })
    if prof.get("portrait_costume_id"):
        info["PortraitCostumeId"] = int(prof["portrait_costume_id"])
    if prof.get("portrait_costume_design_id"):
        info["PortraitCostumeDesignId"] = int(prof["portrait_costume_design_id"])
    if prof.get("title_id"):
        info["TitleId"] = int(prof["title_id"])
    if prof.get("greeting"):
        info["Greeting"] = str(prof["greeting"])
    if prof.get("total_battle_power"):
        info["TotalBattlePower"] = int(prof["total_battle_power"])
    if join_now:
        info["JoinTime"] = now_ms()

    for k in ("Gold", "FreeJewelry", "Jewelry", "Catalyst", "Exp", "Mileage",
              "PvpTicket", "FreeHuntingAp", "DatingApFree", "EventApFree",
              "FreeTorchLightAp", "RogueLikeAp", "FishingMultiAp",
              "FriendshipApFree", "FriendshipApStack",
              "CafeteriaCoin"):
        info.setdefault(k, 0)
    return info


def project_login_user(account_id: int) -> dict:
    obj = fill_defaults("LoginUserResponse")
    obj["UserInfo"] = _user_db_info(account_id)
    obj["RewardInfoBundle"] = {}
    obj["NeedsAgeVerification"] = bool(config.get("auth.needs_age_verification", False))
    for k, v in (("AutoTranslateFlag", 1), ("GlobalChatFlag", 1), ("VisualFlag", 1)):
        if k not in obj:
            obj[k] = v
    return obj


def project_join_user(account_id: int) -> dict:
    return {
        "UserInfo": _user_db_info(account_id, join_now=True),
        "RewardInfoBundle": starter.join_reward_bundle(),
    }


def project_user_contents_info(account_id: int) -> dict:
    acct = account_repo.get_account_by_id(account_id) or {}
    prof = account_repo.get_profile(account_id)
    owner = int(acct.get("owner_index") or int(config.get("auth.owner_index", 32000001)))
    uid = str(acct.get("user_id") or f"Guest_{owner}")

    obj = copy.deepcopy(prof.get("extra_contents") or {})
    if not obj:
        raw = templates.raw_bytes("UserContentsInfo")
        if raw:
            try:
                obj = protocol.decode("UserContentsInfoResponse", raw)
            except Exception:
                obj = {}
        else:
            obj = copy.deepcopy(templates.obj("UserContentsInfo") or {})

    obj["OwnerIndex"] = owner
    obj["UserId"] = uid
    obj["PortraitCostumeId"] = int(prof.get("portrait_costume_id") or 0)
    obj["PortraitCostumeDesignId"] = int(prof.get("portrait_costume_design_id") or 0)
    obj["TitleId"] = int(prof.get("title_id") or 0)
    obj["Greeting"] = str(prof.get("greeting") or "")
    obj["TotalBattlePower"] = int(prof.get("total_battle_power") or 0)
    obj["IsAllPrivate"] = bool(prof.get("is_all_private"))
    obj["Options"] = [int(x) for x in (prof.get("privacy_options") or [])]
    obj["SortId"] = [int(x) for x in (prof.get("sort_ids") or [])]

    room = obj.get("RoomInfo")
    if isinstance(room, dict):
        room["OwnerIndex"] = owner
        room["UserId"] = uid
        if obj.get("PortraitCostumeId"):
            room["PortraitCostumeId"] = int(obj["PortraitCostumeId"])
    return obj


def project_master_title_info(account_id: int) -> dict:
    prof = account_repo.get_profile(account_id)
    return {
        "Name": str(prof.get("master_title_name") or ""),
        "Month": int(prof.get("master_title_month") or 0),
        "Day": int(prof.get("master_title_day") or 0),
    }


def project_tutorial_info(account_id: int) -> dict:
    return {"TutorialClearId": account_repo.list_tutorials(account_id)}


def project_char_info(account_id: int) -> dict:
    acct = account_repo.get_account_by_id(account_id) or {}
    chars = [c for c in roster_repo.list_chars(account_id) if not gamedata.is_temp_char(int(c.get("Id") or 0))]
    return {
        "CharInfo": chars,
        "FieldCharControlDeckType": (
            2 if acct.get("field_char_control_deck_type") is None
            else int(acct["field_char_control_deck_type"])
        ),
    }


def project_costume_info(account_id: int) -> dict:
    from domain import singleplayer_qol as qol_dom

    qol_dom.sync_costume_prestige_designs(account_id)
    return {"CostumeInfo": roster_repo.list_costumes(account_id)}


def project_item_info(account_id: int) -> dict:
    import live_ops
    from domain import economy as economy_dom

    economy_dom.sync_prestige_skin_lobby_items(account_id)
    items = economy_repo.list_items(account_id)
    # FreeJewelry(3), Gold(4), Jewelry(2), Catalyst(12), Mileage(20), CafeteriaCoin(40)
    # live solely in UserDBInfo; emitting them in ItemInfo causes double-counting at login.
    profile_owned_types = {2, 3, 4, 12, 20, 40}
    co = live_ops.get_content_open_config()
    lock_set = {int(x) for x in (co.get("force_lock_tickets") or []) if int(x) > 0}
    open_set = {int(x) for x in (co.get("force_open_tickets") or []) if int(x) > 0}
    if co.get("unlock_all_features"):
        open_set.update(gamedata.content_open_preset_tickets("all_permanent"))
    if not lock_set and not open_set:
        return {"ItemInfo": [it for it in items if int(it.get("Type") or 0) not in profile_owned_types]}

    effective_lock = lock_set - open_set
    filtered: list[dict] = []
    present_tickets: set[int] = set()
    for it in items:
        t = int(it.get("Type") or 0)
        if t in profile_owned_types:
            continue
        iid = int(it.get("Id") or 0)
        if t == 19:
            if iid in effective_lock:
                continue
            present_tickets.add(iid)
        filtered.append(it)

    timed_exp = now_ms() + 365 * 86400 * 1000
    for tid in sorted(open_set):
        if tid not in present_tickets:
            exp = timed_exp if gamedata.content_open_ticket_is_timed(tid) else starter.SENTINEL
            filtered.append({"Id": tid, "Type": 19, "Count": 1, "ExpiryTime": exp})
    return {"ItemInfo": filtered}


def project_equip_info(account_id: int) -> dict:
    out: list[dict] = []
    for eq in economy_repo.list_equips(account_id):
        eq_copy = dict(eq)
        base = dict(eq_copy.get("BaseInfo") or {})
        eid = int(base.get("Id") or 0)
        base = gamedata.ensure_equip_base(base, eid)
        erow = gamedata.equip_row(eid) or {}
        base["Rank"] = gamedata.normalize_equip_ranks(
            base.get("Rank") or [0, 0, 0],
            int(erow.get("RankGroupId") or 0),
            sub_opt_count=len(base.get("SubOption") or []),
        )
        eq_copy["BaseInfo"] = base
        out.append(eq_copy)
    return {"EquipInfo": out}


def project_deck_info(account_id: int) -> dict:
    chars = roster_repo.list_chars(account_id)
    invens = {int(c["InvenIndex"]) for c in chars}
    rows = [r for r in roster_repo.list_deck(account_id, "battle") if int(r.get("CharInvenIndex") or 0) in invens]
    rebuilt = False
    if not rows and not starter.EMPTY_DECK:
        rows = starter.starter_deck()
        rebuilt = True
        if rows:
            roster_repo.replace_deck(account_id, "battle", rows)
    print(f"[DeckInfo] slots={len(rows)} rebuilt={rebuilt} invens={[r.get('CharInvenIndex') for r in rows]}")
    return {
        "DeckInfo": rows,
        "TalentSlotInfo": roster_dom.get_talent_slot(account_id),
    }


def project_field_deck_info(account_id: int) -> dict:
    chars = roster_repo.list_chars(account_id)
    invens = {int(c["InvenIndex"]) for c in chars}
    char_by_inven = {int(c["InvenIndex"]): c for c in chars}
    costumes = roster_repo.list_costumes(account_id)
    by_inven = {int(c["InvenIndex"]): c for c in costumes}
    by_use_char = {}
    for c in costumes:
        by_use_char.setdefault(int(c.get("UseChar") or 0), c)

    rows = [r for r in roster_repo.list_deck(account_id, "field") if int(r.get("CharInvenIndex") or 0) in invens]
    if not rows:
        rows = [
            {"CharInvenIndex": int(r["CharInvenIndex"]), "Sequence": int(r.get("Sequence") or i)}
            for i, r in enumerate(roster_repo.list_deck(account_id, "battle"), 1)
            if int(r.get("CharInvenIndex") or 0) in invens
        ]

    out: list[dict] = []
    for i, row in enumerate(rows, 1):
        cinv = int(row.get("CharInvenIndex") or 0)
        ch = char_by_inven.get(cinv) or {}
        entry = {"Sequence": int(row.get("Sequence") or i), "CharInvenIndex": cinv}
        cos = by_inven.get(int(ch.get("UseCostume") or 0)) or by_use_char.get(cinv)
        if cos and cos.get("InvenIndex"):
            entry["CostumeInvenIndex"] = int(cos["InvenIndex"])
        out.append(entry)
    print(f"[FieldDeckInfo] slots={len(out)} invens={[e['CharInvenIndex'] for e in out]}")
    return {"FieldDeckInfo": out}


def project_deck_costume_setting_info(account_id: int) -> dict:
    return {"CostumeSettingInfo": roster_repo.list_deck_costume_settings(account_id)}


def project_preset_info(account_id: int) -> dict:
    prof = account_repo.get_profile(account_id)
    slots = max(1, int(prof.get("preset_slot") or 5))
    defaults = roster_dom.default_preset_slots(account_id, slots)
    saved = {int(p["Slot"]): p for p in roster_repo.list_presets(account_id)}
    if not saved:
        return {"PresetInfo": defaults}
    out: list[dict] = []
    seen: set[int] = set()
    for base in defaults:
        sl = int(base["Slot"])
        seen.add(sl)
        out.append(saved.get(sl, base))
    for sl in sorted(saved):
        if sl not in seen:
            out.append(saved[sl])
    return {"PresetInfo": out}


def project_guild_raid_preset_info(account_id: int) -> dict:
    prof = account_repo.get_profile(account_id)
    slots = max(1, int(prof.get("guild_raid_preset_slot") or 5))
    return {"PresetInfo": roster_dom.default_preset_slots(account_id, slots)}


def project_pack_info(account_id: int) -> dict:
    rows = world_repo.list_packs(account_id)
    by_pid = {int(p["pack_id"]): p for p in rows}
    for need in world_dom.REQUIRED_PACKS:
        if need not in by_pid:
            by_pid[need] = world_repo.upsert_pack(account_id, need, {"is_buy": True, "clear_quest_count": 0})
        elif not by_pid[need].get("is_buy"):
            p_upd = dict(by_pid[need])
            p_upd["is_buy"] = True
            by_pid[need] = world_repo.upsert_pack(account_id, need, p_upd)
    unlock_all = world_dom.unlock_all_enabled()
    out: list[dict] = []
    for pid in sorted(by_pid):
        p = by_pid[pid]
        row = {
            "Id": pid,
            "ClearQuestCount": world_dom.UNLOCK_COUNT if unlock_all else int(p.get("clear_quest_count") or 0),
        }
        if unlock_all or p.get("is_buy") or pid in world_dom.REQUIRED_PACKS or int(p.get("clear_quest_count") or 0) > 0:
            row["IsBuy"] = True
        if p.get("is_complete"):
            row["IsPackComplete"] = True
        if p.get("quest_level"):
            row["QuestLevel"] = int(p["quest_level"])
        if p.get("quest_opt"):
            row["QuestOpt"] = int(p["quest_opt"])
        if p.get("sub_quest_count"):
            row["SubQuestCount"] = int(p["sub_quest_count"])
        if p.get("active_time"):
            row["ActiveTime"] = int(p["active_time"])
        row.update(p.get("extra_pack") or {})
        out.append(row)
    return {"PackInfo": out}


def project_quest_max_clear_info(account_id: int) -> dict:
    rows = []
    for p in project_pack_info(account_id).get("PackInfo") or []:
        cnt = int(p.get("ClearQuestCount") or 0)
        if cnt:
            rows.append({"PackId": int(p["Id"]), "MaxClearId": cnt})
    return {"MaxClearInfo": rows}


def project_pack_preview_info(account_id: int, pack_id: int) -> dict:
    pid = int(pack_id or 0) or 1
    quests = starter.pack_quests(pid)
    already = bool(economy_repo.granted(account_id, "pack_entry", pid))
    return {"QuestInfo": quests, "IsPackEventReward": already}


def project_pack_in_game_info(
    account_id: int,
    entry_pack: int,
    reward_bundle: dict | None = None,
    temp_chars: list[dict] | None = None,
) -> dict:
    ps = world_repo.get_pack(account_id, entry_pack) or {}
    base = starter.pack_in_game_base(entry_pack)
    active = world_repo.list_active_quests(account_id, entry_pack)
    cleared = world_repo.list_cleared_quest_ids(account_id, entry_pack)
    rewards_got = world_repo.list_field_objects(account_id, entry_pack, "reward")
    researches = world_repo.list_field_objects(account_id, entry_pack, "research")
    maps = world_repo.list_map_active(account_id, entry_pack)

    obj = dict(base)
    obj.update(ps.get("extra_ingame") or {})
    obj["PackId"] = int(entry_pack)
    obj["Position"] = str(ps.get("position_json") or "") or starter.blank_position(0)
    if active:
        obj["QuestInfo"] = active
    elif cleared:
        obj["QuestInfo"] = []
    obj["ClearQuestIds"] = cleared
    if rewards_got:
        obj["FieldRewardObtainIds"] = rewards_got
    if researches:
        obj["ResearchObjectId"] = researches
    obj["MapActiveInfo"] = maps

    obj = packdata.sanitize(obj, entry_pack, "PackInGameInfo")
    if temp_chars:
        obj["CharInfo"] = list(temp_chars)
    if reward_bundle:
        obj["RewardInfoBundle"] = reward_bundle

    hg_state = world_dom.get_hunting_ground_state(account_id, entry_pack)
    if hg_state:
        obj["HuntingGroundInfo"] = hg_state
        print(f"[PackInGameInfo] 狩猎场: pack={entry_pack} current={obj['HuntingGroundInfo']['CurrentId']} "
              f"highest={obj['HuntingGroundInfo']['HighestId']} monsters={len(hg_state.get('MonsterInfo') or [])}")

    print(
        f"[PackInGameInfo] state pack={obj.get('PackId')} mapId={world_dom._map_id(obj.get('Position') or '')} "
        f"pos={world_dom._pos_brief(obj.get('Position') or '')} "
        f"clear={len(obj.get('ClearQuestIds') or [])} "
        f"activeQuest={[q.get('Id') for q in obj.get('QuestInfo') or []]}"
    )
    return obj


def project_mail_info(account_id: int, select_count: int = 100) -> dict:
    mails = mail_mission_repo.list_active_mails(account_id, now_ms())
    page = [] if select_count == 0 else mails[:max(select_count, 100)]
    max_idx = max([int(m.get("InvenIndex") or 0) for m in mails] or [0])
    return {"MailInfo": page, "TotalCount": len(mails), "MaxInvenIndex": max_idx}


def project_mail_history_info(account_id: int, start_inven: int = 0, select_count: int = 20) -> dict:
    hist = mail_mission_repo.list_history_mails(account_id)
    filtered = [m for m in hist if int(m.get("InvenIndex") or 0) < start_inven] if start_inven > 0 else hist
    return {"MailInfo": filtered[:select_count], "TotalCount": len(hist)}


def project_mission_info(account_id: int) -> dict:
    now = int(time.time() * 1000)
    nxt_weekly = _next_reset(now, 1)
    while (nxt_weekly // 86400000 + 4) % 7 != 0:
        nxt_weekly += 86400000
    missions = [
        m for m in mail_mission_repo.list_missions(account_id)
        if int(m.get("GroupType") or 0) != 2
    ]
    return {
        "MissionInfo": missions,
        "DailyMissionResetTime": _next_reset(now, 1),
        "WeeklyMissionResetTime": nxt_weekly,
    }


def project_recipe_info(account_id: int, seq: int = 0) -> dict:
    return {
        "Seq": int(seq or 0),
        "RecipeId": economy_repo.list_recipe_ids(account_id),
    }


def project_shop_info(account_id: int) -> dict:
    from domain import economy as economy_dom
    shops_out: list[dict] = []
    for s in gamedata.list_shops():
        sid = int(s["Id"])
        prods = [
            {"Id": int(p["Id"]), "BuyCount": 0}
            for p in gamedata.shop_products(sid)
        ]
        shops_out.append({
            "ShopId": sid,
            "ShopRemainTime": 86400,
            "ProductInfo": prods,
        })
    return {
        "ShopInfo": shops_out,
        "ShopRandSeed": 1,
        "FavoriteInfo": economy_dom.list_shop_favorites(account_id),
        "NeedFavoriteMigration": False,
    }
