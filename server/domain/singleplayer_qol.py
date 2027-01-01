# -*- coding: utf-8 -*-
"""Category 1 单机体验增强与核心补充域逻辑（82 个端点）。"""
from __future__ import annotations

import copy
import random
import time
import uuid

import gamedata
import projectors
import starter
from store import repo
from store.repos import account_repo, economy_repo, roster_repo, world_repo
from store.uow import UnitOfWork
from templates import templates

from . import account as account_dom
from . import economy, endgame, roster, world_quest

SEC_EQUIP_PRESETS = "qol:equip_presets"
SEC_BG_BATTLE = "qol:bg_battle"
SEC_BATTLE_AUX = "qol:battle_aux"
SEC_BATTLE_CODES = "qol:battle_record_codes"
SEC_BATTLE_STATS = "qol:battle_stats"
SEC_HUNT_DISPATCH = "qol:hunt_dispatch"
SEC_COSTUME_BURST = "qol:costume_burst"
SEC_EVENT_RW_HIST = "qol:event_reward_history"
SEC_FIELD_EV_SPAWN = "qol:field_event_spawn"
SEC_FIELD_OBJ_POS = "qol:field_obj_pos"
SEC_GACHA_PREVIEW = "qol:gacha_preview"
SEC_JP_USER = "qol:jp_user"
SEC_MY_LIKES = "qol:my_likes"
SEC_MYROOM_SOCIAL = "qol:myroom_social"
SEC_STATUE_HITS = "qol:statue_hits"
SEC_INTERACTION_TRIG = "qol:interaction_triggers"
SEC_NPC_QUIZ = "qol:npc_quiz"
SEC_SKYWAY = "qol:skyway"
SEC_SPINE_RECORDS = "qol:spine_records"
SEC_SPINE_REWARDS = "qol:spine_rewards"
SEC_SPINE_ACHIEVEMENTS = "crud:spine_achievement"
SEC_TIME_PAUSE = "qol:time_pause"
SEC_PICTORIAL_UNLOCKED = "pictorial:unlocked"


def _now_ms() -> int:
    return int(time.time() * 1000)


def _load_dict(account_id: int, sec: str) -> dict:
    raw = repo.get_section(account_id, sec)
    return copy.deepcopy(raw) if isinstance(raw, dict) else {}


def _merge_bundles(bundles: list[dict]) -> dict:
    out = economy.empty_bundle()
    for key in ("ItemInfo", "CharInfo", "CostumeInfo", "EquipInfo",
                "ViewItemInfo", "RewardItemInfo", "MyRoomTrophyInfo"):
        merged: list[dict] = []
        for b in bundles:
            if isinstance(b, dict):
                merged.extend(list(b.get(key) or []))
        if merged:
            out[key] = merged
    return out


def _merge_item_counts(lists: list[list[dict]]) -> list[dict]:
    acc: dict[tuple[int, int], int] = {}
    for rows in lists:
        for it in (rows or []):
            t, i, c = int(it.get("Type") or 0), int(it.get("Id") or 0), int(it.get("Count") or 0)
            if t > 0 and c > 0:
                acc[(t, i)] = acc.get((t, i), 0) + c
    return [{"Type": t, "Id": i, "Count": c} for (t, i), c in sorted(acc.items())]


def _char_dict(account_id: int, inven_index: int) -> dict:
    if inven_index > 0:
        ch = roster_repo.get_char(account_id, inven_index)
        if isinstance(ch, dict):
            return ch
    chars = roster_repo.list_chars(account_id)
    return dict(chars[0]) if chars else {}


# ------------------------------------------------------------------ 1. 装备快捷与预设 (10)
def equip_from_making_to_upgrade(
    account_id: int,
    char_inven: int,
    making_id: int,
    upgrade_count: int = 1,
    upgrade_gold_limit: int = 0,
    upgrade_target_level: int = 0,
) -> dict:
    with UnitOfWork(account_id):
        created, talent_exp = economy.equip_making(account_id, int(char_inven or 0), int(making_id or 1), 1)
        eq = dict(created[0]) if created else {}
        if not eq:
            return {
                "AddTalentExp": int(talent_exp),
                "EquipInfo": {},
                "ResultType": 4,
                "TryCount": 0,
                "ConsumeItemInfo": [],
                "LackItemInfo": [],
                "UpgradeUsedGold": 0,
            }
        up = economy.equip_upgrade(
            account_id,
            int(eq["InvenIndex"]),
            target_level=int(upgrade_target_level or 0),
            max_tries=max(1, int(upgrade_count or 1)),
            gold_limit=int(upgrade_gold_limit or 0),
        )
        return {
            "AddTalentExp": int(talent_exp),
            "EquipInfo": dict(up.get("EquipInfo") or eq),
            "ResultType": int(up.get("ResultType") or 0),
            "TryCount": int(up.get("TryCount") or 0),
            "ConsumeItemInfo": list(up.get("ConsumeItemInfo") or []),
            "LackItemInfo": list(up.get("LackItemInfo") or []),
            "UpgradeUsedGold": int(up.get("UpgradeUsedGold") or 0),
        }


def equip_from_making_to_break(
    account_id: int,
    char_inven: int,
    making_id: int,
    upgrade_count: int = 1,
    upgrade_gold_limit: int = 0,
    upgrade_target_level: int = 0,
) -> dict:
    with UnitOfWork(account_id):
        up = equip_from_making_to_upgrade(
            account_id, char_inven, making_id,
            upgrade_count=upgrade_count,
            upgrade_gold_limit=upgrade_gold_limit,
            upgrade_target_level=upgrade_target_level,
        )
        eq = dict(up.get("EquipInfo") or {})
        inven = int(eq.get("InvenIndex") or 0)
        bundle = economy.equip_break(account_id, [inven]) if inven > 0 else economy.empty_bundle()
        up["RewardInfoBundle"] = bundle or economy.empty_bundle()
        return up


def equip_from_upgrade_to_break(
    account_id: int,
    equip_inven: int,
    upgrade_count: int = 1,
    upgrade_gold_limit: int = 0,
    upgrade_target_level: int = 0,
) -> dict:
    with UnitOfWork(account_id):
        up = economy.equip_upgrade(
            account_id,
            int(equip_inven),
            target_level=int(upgrade_target_level or 0),
            max_tries=max(1, int(upgrade_count or 1)),
            gold_limit=int(upgrade_gold_limit or 0),
        )
        eq = dict(up.get("EquipInfo") or {})
        bundle = economy.equip_break(account_id, [int(equip_inven)])
        return {
            "EquipInfo": eq,
            "ResultType": int(up.get("ResultType") or 0),
            "TryCount": int(up.get("TryCount") or 0),
            "ConsumeItemInfo": list(up.get("ConsumeItemInfo") or []),
            "LackItemInfo": list(up.get("LackItemInfo") or []),
            "UpgradeUsedGold": int(up.get("UpgradeUsedGold") or 0),
            "RewardInfoBundle": bundle or economy.empty_bundle(),
        }


def equip_making_to_break_auto(
    account_id: int,
    char_inven: int,
    making_id: int,
    making_count: int = 1,
    upgrade_target_level: int = 0,
) -> dict:
    cnt = max(1, min(20, int(making_count or 1)))
    equips: list[dict] = []
    consumed_lists: list[list[dict]] = []
    bundles: list[dict] = []
    total_exp = 0
    total_tries = 0
    total_gold = 0
    last_rt = 0
    with UnitOfWork(account_id):
        for _ in range(cnt):
            res = equip_from_making_to_break(
                account_id, char_inven, making_id,
                upgrade_count=max(1, int(upgrade_target_level or 1)),
                upgrade_target_level=int(upgrade_target_level or 0),
            )
            if res.get("EquipInfo"):
                equips.append(res["EquipInfo"])
            total_exp += int(res.get("AddTalentExp") or 0)
            total_tries += int(res.get("TryCount") or 0)
            total_gold += int(res.get("UpgradeUsedGold") or 0)
            last_rt = int(res.get("ResultType") or 0)
            consumed_lists.append(list(res.get("ConsumeItemInfo") or []))
            bundles.append(dict(res.get("RewardInfoBundle") or {}))
    return {
        "AddTalentExp": total_exp,
        "EquipInfo": equips,
        "ResultType": last_rt,
        "TryCount": total_tries,
        "ConsumeItemInfo": _merge_item_counts(consumed_lists),
        "LackItemInfo": [],
        "UpgradeUsedGold": total_gold,
        "RewardInfoBundle": _merge_bundles(bundles),
    }


def equip_upgrade_to_break_auto(
    account_id: int,
    equip_invens: list[int],
    upgrade_target_level: int = 0,
) -> dict:
    equips: list[dict] = []
    consumed_lists: list[list[dict]] = []
    bundles: list[dict] = []
    total_tries = 0
    total_gold = 0
    last_rt = 0
    with UnitOfWork(account_id):
        for eid in (equip_invens or []):
            inven = int(eid or 0)
            if inven <= 0:
                continue
            eq_exists = economy_repo.get_equip(account_id, inven)
            if not eq_exists:
                continue
            res = equip_from_upgrade_to_break(
                account_id, inven,
                upgrade_count=max(1, int(upgrade_target_level or 1)),
                upgrade_target_level=int(upgrade_target_level or 0),
            )
            if res.get("EquipInfo"):
                equips.append(res["EquipInfo"])
            total_tries += int(res.get("TryCount") or 0)
            total_gold += int(res.get("UpgradeUsedGold") or 0)
            last_rt = int(res.get("ResultType") or 0)
            consumed_lists.append(list(res.get("ConsumeItemInfo") or []))
            bundles.append(dict(res.get("RewardInfoBundle") or {}))
    return {
        "EquipInfo": equips,
        "ResultType": last_rt,
        "TryCount": total_tries,
        "ConsumeItemInfo": _merge_item_counts(consumed_lists),
        "LackItemInfo": [],
        "UpgradeUsedGold": total_gold,
        "RewardInfoBundle": _merge_bundles(bundles),
    }


def equip_main_opt_change(account_id: int, equip_inven: int, group_id: int = 0, opt_id: int = 0) -> dict:
    with UnitOfWork(account_id):
        eq = economy_repo.get_equip(account_id, int(equip_inven or 0))
        if not eq:
            return {"CharInfo": _char_dict(account_id, 0)}
        base = dict(eq.get("BaseInfo") or {})
        eid = int(base.get("Id") or 0)
        alt = gamedata.equip_option_alter_row(eid, group_id, opt_id) or {}
        new_gid = int(group_id or alt.get("AfterPrivateOptGroupId") or 0)
        new_id = int(opt_id or alt.get("AfterPrivateOptId") or 0)
        opts = [dict(x) for x in (base.get("MainOption") or []) if isinstance(x, dict)]
        if new_gid or new_id:
            if opts:
                opts[0] = {"GroupId": new_gid or int(opts[0].get("GroupId") or 0), "Id": new_id or int(opts[0].get("Id") or 0)}
            else:
                opts = [{"GroupId": new_gid, "Id": new_id}]
            base["MainOption"] = opts
            eq["BaseInfo"] = base
            economy_repo.upsert_equip(account_id, eq)
        owner = _char_dict(account_id, int(eq.get("UseChar") or 0))
        return {"CharInfo": owner}


def equip_rank_upgrade_buy(
    account_id: int,
    equip_inven: int,
    use_items: list[dict] | None = None,
    product_group_id: int = 0,
    product_id: int = 0,
) -> dict:
    with UnitOfWork(account_id):
        target_ranks = gamedata.equip_rank_change_for_cash_product(product_group_id, product_id)
        for it in (use_items or []):
            t, i, c = int(it.get("Type") or 0), int(it.get("Id") or 0), int(it.get("Count") or 0)
            if t == 69 and i > 0 and target_ranks is None:
                erc = gamedata.equip_rank_change_row(i)
                if erc and isinstance(erc.get("RankType"), list) and len(erc["RankType"]) >= 3:
                    target_ranks = [int(x) for x in erc["RankType"][:3]]
            if t > 0 and c > 0:
                economy.consume_currency(account_id, t, c, i)
        eq = economy_repo.get_equip(account_id, int(equip_inven or 0))
        if not eq:
            return {"Rank": [1, 1, 1], "CharInfo": _char_dict(account_id, 0)}
        base = dict(eq.get("BaseInfo") or {})
        erow = gamedata.equip_row(int(base.get("Id") or 0)) or {}
        sub_count = len(base.get("SubOption") or [])
        ranks = gamedata.normalize_equip_ranks(
            base.get("Rank") or [0, 0, 0],
            int(erow.get("RankGroupId") or 0),
            sub_opt_count=sub_count,
        )
        if target_ranks and len(target_ranks) >= 3:
            merged = [max(int(ranks[idx]), int(target_ranks[idx])) for idx in range(3)]
            ranks = gamedata.normalize_equip_ranks(
                merged,
                int(erow.get("RankGroupId") or 0),
                sub_opt_count=sub_count,
            )
        elif sub_count > 0:
            unlocked = range(min(sub_count, len(ranks)))
            min_idx = min(unlocked, key=lambda idx: ranks[idx])
            ranks[min_idx] = min(4, ranks[min_idx] + 1)
        base["Rank"] = ranks
        eq["BaseInfo"] = base
        economy_repo.upsert_equip(account_id, eq)
        owner = _char_dict(account_id, int(eq.get("UseChar") or 0))
        return {"Rank": ranks, "CharInfo": owner}


def equip_preset_info(account_id: int) -> dict:
    st = _load_dict(account_id, SEC_EQUIP_PRESETS)
    chars_out: list[dict] = []
    for c_key in sorted(st, key=lambda x: int(x) if str(x).isdigit() else 0):
        slots_mp = st.get(c_key) or {}
        if not isinstance(slots_mp, dict):
            continue
        plist = [dict(slots_mp[sk]) for sk in sorted(slots_mp, key=lambda x: int(x) if str(x).isdigit() else 0)]
        chars_out.append({"CharInvenIndex": int(c_key), "PresetInfo": plist})
    return {"CharInfo": chars_out}


def equip_preset_save(account_id: int, req: dict) -> None:
    ckey = str(int(req.get("CharInvenIndex") or 0))
    slot = int(req.get("Slot") or 1)
    skey = str(slot)
    with UnitOfWork(account_id):
        st = _load_dict(account_id, SEC_EQUIP_PRESETS)
        cmap = dict(st.get(ckey) or {})
        cmap[skey] = {
            "PresetName": str(req.get("PresetName") or f"预设{slot}"),
            "Slot": slot,
            "PresetResourceId": int(req.get("PresetResourceId") or 0),
            "PresetResourceColor": int(req.get("PresetResourceColor") or 0),
            "ItemInfo": list(req.get("EquipInfo") or []),
        }
        st[ckey] = cmap
        repo.save_section(account_id, SEC_EQUIP_PRESETS, st)


def equip_preset_name_change(account_id: int, req: dict) -> None:
    ckey = str(int(req.get("CharInvenIndex") or 0))
    slot = int(req.get("Slot") or 1)
    skey = str(slot)
    with UnitOfWork(account_id):
        st = _load_dict(account_id, SEC_EQUIP_PRESETS)
        cmap = dict(st.get(ckey) or {})
        cur = dict(cmap.get(skey) or {"Slot": slot, "ItemInfo": []})
        if req.get("PresetName"):
            cur["PresetName"] = str(req["PresetName"])
        if "PresetResourceId" in req and req["PresetResourceId"]:
            cur["PresetResourceId"] = int(req["PresetResourceId"])
        if "PresetResourceColor" in req and req["PresetResourceColor"]:
            cur["PresetResourceColor"] = int(req["PresetResourceColor"])
        cmap[skey] = cur
        st[ckey] = cmap
        repo.save_section(account_id, SEC_EQUIP_PRESETS, st)


# ------------------------------------------------------------------ 2. 战斗辅助 / 后台挂机 / 战报 (20)
def bg_battle_run(account_id: int, mode: int, battle_count: int, boost_count: int) -> None:
    mkey = str(int(mode or 0))
    cnt = max(1, int(battle_count or 1))
    with UnitOfWork(account_id):
        st = _load_dict(account_id, SEC_BG_BATTLE)
        st[mkey] = {
            "total": cnt,
            "completed": 0,
            "boost": max(1, int(boost_count or 1)),
            "active": True,
            "settled": False,
            "win": 0,
        }
        repo.save_section(account_id, SEC_BG_BATTLE, st)


def bg_battle_status(account_id: int, mode: int) -> dict:
    mkey = str(int(mode or 0))
    with UnitOfWork(account_id):
        st = _load_dict(account_id, SEC_BG_BATTLE)
        cur = dict(st.get(mkey) or {"total": 0, "completed": 0, "boost": 1, "active": False, "settled": True, "win": 0})
        bundle = economy.empty_bundle()
        total = int(cur.get("total") or 0)
        if cur.get("active") and not cur.get("settled") and total > 0:
            cur["completed"] = total
            cur["win"] = total
            cur["active"] = False
            cur["settled"] = True
            boost = max(1, int(cur.get("boost") or 1))
            entries = [{"Type": 4, "Id": 0, "Count": 500 * total * boost}]
            bundle = economy.grant_rewards(account_id, entries, source=f"bg_battle mode={mkey}")
            st[mkey] = cur
            repo.save_section(account_id, SEC_BG_BATTLE, st)
        return {
            "TotalBattleCount": total,
            "CompletedBattleCount": int(cur.get("completed") or 0),
            "StateType": 2 if cur.get("settled") else 1,
            "WinCount": int(cur.get("win") or 0),
            "LoseCount": 0,
            "StartVp": 0,
            "UpdatedVp": 0,
            "RewardInfoBundle": bundle or economy.empty_bundle(),
            "DecreaseItemInfo": [],
        }


def bg_battle_cancel(account_id: int, mode: int) -> dict:
    mkey = str(int(mode or 0))
    with UnitOfWork(account_id):
        st = _load_dict(account_id, SEC_BG_BATTLE)
        cur = dict(st.get(mkey) or {"total": 0, "completed": 0, "win": 0})
        cur["active"] = False
        cur["settled"] = True
        st[mkey] = cur
        repo.save_section(account_id, SEC_BG_BATTLE, st)
    return {
        "TotalBattleCount": int(cur.get("total") or 0),
        "CompletedBattleCount": int(cur.get("completed") or 0),
        "WinCount": int(cur.get("win") or 0),
        "LoseCount": 0,
        "StartVp": 0,
        "UpdatedVp": 0,
    }


def battle_exit(account_id: int, is_resume_cancel: bool = False) -> None:
    if is_resume_cancel:
        with UnitOfWork(account_id):
            repo.save_section(account_id, "battle:active", {})


def battle_give_up(account_id: int) -> dict:
    with UnitOfWork(account_id):
        repo.save_section(account_id, "battle:active", {})
    mh = endgame.mh_user_info(account_id).get("MonsterHuntUserInfo") or {}
    uinfo = projectors.project_login_user(account_id).get("UserInfo") or {}
    return {
        "UserInfo": uinfo,
        "MonsterHuntUserInfo": mh,
    }


def battle_phase_change(account_id: int) -> dict:
    with UnitOfWork(account_id):
        st = _load_dict(account_id, SEC_BATTLE_AUX)
        st["phase_id"] = int(st.get("phase_id") or 0) + 1
        repo.save_section(account_id, SEC_BATTLE_AUX, st)
    return {
        "CurrentPhaseGroupId": 1,
        "CurrentPhaseId": int(st["phase_id"]),
        "BattleResult": "",
        "BlueTeamSkillBubbleCount": 0,
        "TurnCount": 1,
        "IsBattleVerifyOn": False,
        "BattleIndex": 1,
    }


def battle_record_code_create(account_id: int, mode: int, content_id: int) -> dict:
    code = f"BD2-{int(mode or 0)}-{int(content_id or 0)}-{uuid.uuid4().hex[:6].upper()}"
    with UnitOfWork(account_id):
        st = _load_dict(account_id, SEC_BATTLE_CODES)
        codes = dict(st.get("codes") or {})
        codes[code] = {
            "BattleMode": int(mode or 0),
            "ContentId": int(content_id or 0),
            "Code": code,
            "HighestDamage": 100000,
            "RecordHistory": {"TeamDeckInfo": [], "HistoryInfo": {}},
        }
        st["codes"] = codes
        repo.save_section(account_id, SEC_BATTLE_CODES, st)
    return {"Code": code}


def battle_record_code_info(account_id: int, mode: int, content_id: int, code: str) -> dict:
    st = _load_dict(account_id, SEC_BATTLE_CODES)
    row = (st.get("codes") or {}).get(str(code or "")) or {}
    return {
        "BattleMode": int(row.get("BattleMode") or mode or 0),
        "ContentId": int(row.get("ContentId") or content_id or 0),
        "Code": str(code or row.get("Code") or ""),
        "RecordHistory": dict(row.get("RecordHistory") or {"TeamDeckInfo": [], "HistoryInfo": {}}),
        "HighestDamage": int(row.get("HighestDamage") or 0),
    }


def battle_record_code_delete(account_id: int, code: str) -> None:
    c = str(code or "")
    if not c:
        return
    with UnitOfWork(account_id):
        st = _load_dict(account_id, SEC_BATTLE_CODES)
        codes = dict(st.get("codes") or {})
        if c in codes:
            codes.pop(c, None)
            st["codes"] = codes
            repo.save_section(account_id, SEC_BATTLE_CODES, st)


def battle_resume(account_id: int) -> dict:
    active = _load_dict(account_id, "battle:active")
    bidx = int(active.get("BattleIndex") or 1)
    bdeck = int(active.get("BattleDeck") or 0)
    return {
        "ModeInfo": {"BattleMode": 1 if bdeck else 0, "BattleIndex": bidx, "RoundCount": 1},
        "ContinueCount": 0,
        "Level": 1,
        "MonsterId": 0,
        "QuestId": 0,
        "MonsterInfo": [],
        "Score": 0,
        "BattleResult": "",
        "BlueTeamSkillBubbleCount": 0,
        "RedTeamSkillBubbleCount": 0,
        "ContinueRedTeamSkillBubbleCount": 0,
        "MonsterHuntTeam": 0,
        "BossStartMonsterHp": 0,
        "BossCurrentMonsterHp": 0,
        "MonsterHuntSkillHistory": [],
        "MonsterHuntBeforeTeamInfo": [],
        "Season": 0,
        "StageMagicGroupId": 0,
        "StageMagicId": 0,
        "StageMagicLevel": 0,
        "SupporterCharInfo": [],
        "EngineType": 0,
        "ContinueBattleResult": "",
        "SupporterInfo": [],
        "CanRequestFriend": False,
        "IsQuestQuickBattle": False,
        "CanRetryPreviousTurn": True,
        "CumulativeSummonCount": 0,
        "RelicItemList": [],
        "DeckInIndexList": [],
        "DeckOutIndexList": [],
        "UseBattleCharDic": {},
        "ContinuePhaseGroupId": 0,
        "ContinuePhaseId": 0,
        "ArmorBreakCount": 0,
        "CanIncreaseArmorBreak": False,
    }


def battle_retry(account_id: int, battle_index: int = 1) -> dict:
    mh = endgame.mh_user_info(account_id).get("MonsterHuntUserInfo") or {}
    return {
        "MonsterHuntUserInfo": mh,
        "BlueCharInfo": [],
        "BattleIndex": int(battle_index or 1),
    }


def battle_retry_previous_turn(account_id: int, battle_index: int = 1) -> dict:
    mh = endgame.mh_user_info(account_id).get("MonsterHuntUserInfo") or {}
    return {
        "BattleResult": "",
        "BlueTeamSkillBubbleCount": 0,
        "RedTeamSkillBubbleCount": 0,
        "MonsterHuntTeam": 0,
        "MonsterHuntSkillHistory": [],
        "MonsterHuntBeforeTeamInfo": [],
        "TurnCount": 1,
        "MonsterHuntUserInfo": mh,
        "CumulativeSummonCount": 0,
        "RelicItemList": [],
        "DeckInIndexList": [],
        "DeckOutIndexList": [],
        "UseBattleCharDic": {},
        "BattleIndex": int(battle_index or 1),
        "ArmorBreakCount": 0,
        "CanIncreaseArmorBreak": False,
    }


def battle_statistics_info(account_id: int, mode: int = 0) -> dict:
    st = _load_dict(account_id, SEC_BATTLE_STATS)
    mstats = st.get(str(int(mode or 0))) or {}
    return {
        "BattleStatisticsInfo": {
            "AttackDamageInfo": list(mstats.get("AttackDamageInfo") or []),
            "ReceivedDamageInfo": list(mstats.get("ReceivedDamageInfo") or []),
            "Level": int(mstats.get("Level") or 1),
        }
    }


def battle_verify_state() -> dict:
    # 3 = BATTLE_VERIFY_STATE_SUCCESS, 1 = TT_BLUE (avoids BattleVerifyStateNone popup)
    return {"State": 3, "TeamType": 1, "RedCharInfo": [], "BlueCharInfo": []}


def rl_all_user_score_info(account_id: int) -> dict:
    rli = endgame.rl_info(account_id)
    base = max(10000, int(rli.get("MaxTryLevel") or 1) * 5000)
    return {"AllUserTotalScore": base}


def field_monster_damage(account_id: int) -> dict:
    return {"CharInfo": roster_repo.list_chars(account_id)}


def field_monster_regen(account_id: int, monster_id: int) -> dict:
    from . import world_quest
    return {
        "MonsterInfo": world_quest.clear_field_monster_cooldown(
            account_id, world_quest.current_pack(account_id), int(monster_id or 1),
        )
    }


def hunt_dispatch_info(account_id: int) -> dict:
    st = _load_dict(account_id, SEC_HUNT_DISPATCH)
    now = _now_ms()
    saved = st.get("items") or {}
    out: list[dict] = []
    for s in saved.values():
        if not isinstance(s, dict):
            continue
        if int(s.get("Count") or 0) <= 0:
            continue
        out.append({
            "HuntDispatchGroupId": int(s.get("HuntDispatchGroupId") or 1),
            "HuntDispatchId": int(s.get("HuntDispatchId") or 1),
            "Count": int(s.get("Count") or 0),
            "StartTime": int(s.get("StartTime") or now),
            "EndTime": int(s.get("EndTime") or now),
            "DecreaseFreeApCount": int(s.get("DecreaseFreeApCount") or 0),
            "DecreaseCashApCount": int(s.get("DecreaseCashApCount") or 0),
        })
    return {"HuntDispatchInfo": out, "HuntingGroundMinPackId": 1}


def hunt_dispatch_reward_preview(account_id: int, group_id: int, dispatch_id: int) -> dict:
    _ = account_id
    hd = gamedata.hunt_dispatch_row(int(group_id or 1), int(dispatch_id or 1)) or {}
    vtypes = hd.get("VisualItemType") or []
    vids = hd.get("VisualItemId") or []
    preview_items: list[dict] = []
    for idx, (t, i) in enumerate(zip(vtypes[:5], vids[:5])):
        if int(t or 0) > 0:
            preview_items.append({
                "InvenIndex": idx + 1,
                "Id": int(i or 0),
                "Type": int(t),
                "Count": 5,
            })
    if not preview_items:
        preview_items = [{"InvenIndex": 1, "Id": 0, "Type": 4, "Count": 1000}]
    bundle = economy.empty_bundle()
    bundle["ItemInfo"] = preview_items
    return {
        "CurrentPlayCount": 0,
        "RewardInfoBundle": bundle,
        "IsNotReturnFreeAp": False,
    }


# ------------------------------------------------------------------ 3. 核心补充杂项 (30)
def all_char_refresh(account_id: int) -> dict:
    roster.sanitize_char_levels(account_id)
    return {"BuffStatInfo": pictorial_buff_stats(account_id)}


def char_expiry(account_id: int, char_inven: int) -> dict:
    ci = int(char_inven or 0)
    if ci > 0:
        with UnitOfWork(account_id):
            ch = roster_repo.get_char(account_id, ci)
            if ch and str(ch.get("Type") or "") == "temp":
                roster_repo.delete_char(account_id, ci)
    return {"DeckInfo": roster_repo.list_deck(account_id, "battle")}


def char_immortal(account_id: int, invens: list[int]) -> dict:
    updated = roster.revive_chars(account_id, [int(x) for x in (invens or []) if int(x) > 0])
    return {"CharInfo": updated}


def costume_all_rounder_upgrade(account_id: int, costume_inven: int, use_items: list[dict] | None = None) -> None:
    with UnitOfWork(account_id):
        for it in (use_items or []):
            t, i, c = int(it.get("Type") or 0), int(it.get("Id") or 0), int(it.get("Count") or 0)
            if t > 0 and c > 0:
                economy.consume_currency(account_id, t, c, i)
        if costume_inven > 0:
            cos = roster_repo.get_costume(account_id, int(costume_inven))
            if cos:
                cid = int(cos.get("Id") or 0)
                max_lv = int((gamedata.costume_row(cid) or {}).get("MaxLevel") or 5)
                cur_lv = int(cos["Level"]) if cos.get("Level") is not None else 0
                if cur_lv < max_lv:
                    cos["Level"] = cur_lv + 1
                    roster_repo.upsert_costume(account_id, cos)


def costume_burst(account_id: int, costume_id: int, use_items: list[dict] | None = None) -> dict:
    cid = int(costume_id or 0)
    rows = gamedata.costume_burst_rows(cid) if cid > 0 else []
    max_lv = max((int(r.get("Id") or 0) for r in rows), default=3) or 3
    with UnitOfWork(account_id):
        st = _load_dict(account_id, SEC_COSTUME_BURST)
        owned = [c for c in roster_repo.list_costumes(account_id) if int(c.get("Id") or 0) == cid]
        cur_lv = max([int(st.get(str(cid)) or 0)] + [int(c.get("BurstLevel") or 0) for c in owned])
        cur_lv = max(0, min(max_lv, cur_lv))
        if cur_lv < max_lv:
            for it in (use_items or []):
                t, i, c = int(it.get("Type") or 0), int(it.get("Id") or 0), int(it.get("Count") or 0)
                if t > 0 and c > 0:
                    economy.consume_currency(account_id, t, c, i)
        new_lv = min(max_lv, cur_lv + 1)
        st[str(cid)] = new_lv
        repo.save_section(account_id, SEC_COSTUME_BURST, st)
        for cos in owned:
            cos["BurstLevel"] = new_lv
            roster_repo.upsert_costume(account_id, cos)
    return {"Level": new_lv}


def event_reward(account_id: int, schedule_id: int, group_id: int, reward_id: int) -> None:
    sid, gid, rid = int(schedule_id or 0), int(group_id or 0), int(reward_id or 0)
    from . import events_daily
    if events_daily.mark_attendance_reward(account_id, sid, gid, rid):
        return
    key = f"{sid}:{gid}"
    with UnitOfWork(account_id):
        st = _load_dict(account_id, SEC_EVENT_RW_HIST)
        rlist = [int(x) for x in (st.get(key) or [])]
        if rid and rid not in rlist:
            rlist.append(rid)
            st[key] = rlist
            repo.save_section(account_id, SEC_EVENT_RW_HIST, st)
            economy.grant_rewards(account_id, [{"Type": 3, "Id": 0, "Count": 100}], source=f"event_rw {key}/{rid}")


def event_reward_history(account_id: int) -> dict:
    from . import events_daily
    st = _load_dict(account_id, SEC_EVENT_RW_HIST)
    out: list[dict] = events_daily.attendance_history(account_id)
    seen = {int(x["EventScheduleId"]) for x in out}
    for k, rids in sorted(st.items()):
        parts = str(k).split(":")
        sid = int(parts[0]) if parts[0].isdigit() else 0
        gid = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
        if sid in seen:
            continue
        out.append({
            "EventScheduleId": sid,
            "EventGroupId": gid,
            "RewardId": [int(x) for x in (rids or [])],
        })
    return {"HistoryInfo": out}


def field_event_spawn_info(account_id: int, schedule_id: int) -> dict:
    st = _load_dict(account_id, SEC_FIELD_EV_SPAWN)
    cur = st.get(str(int(schedule_id or 0))) or {}
    prog = dict(cur.get("Progress") or {
        "StartTime": 0,
        "EventScheduleId": int(schedule_id or 0),
        "SpawnEventId": 0,
        "GroupId": 0,
        "CaughtInfo": [],
    })
    return {
        "CurrentProgress": prog,
        "DailyNormalCount": int(cur.get("DailyNormalCount") or 0),
        "DailySpecialCount": int(cur.get("DailySpecialCount") or 0),
    }


def field_event_spawn_start(account_id: int, schedule_id: int, group_id: int, ev_id: int) -> dict:
    sid, gid, eid = int(schedule_id or 0), int(group_id or 1), int(ev_id or 1)
    with UnitOfWork(account_id):
        st = _load_dict(account_id, SEC_FIELD_EV_SPAWN)
        cur = dict(st.get(str(sid)) or {})
        prog = {
            "StartTime": _now_ms(),
            "EventScheduleId": sid,
            "SpawnEventId": eid,
            "GroupId": gid,
            "CaughtInfo": [],
        }
        cur["Progress"] = prog
        cur["DailyNormalCount"] = int(cur.get("DailyNormalCount") or 0) + 1
        st[str(sid)] = cur
        repo.save_section(account_id, SEC_FIELD_EV_SPAWN, st)
        return {"Progress": prog}


def field_event_spawn_reward(account_id: int, schedule_id: int, monster_id: int) -> dict:
    sid = int(schedule_id or 0)
    mid = int(monster_id or 1)
    with UnitOfWork(account_id):
        st = _load_dict(account_id, SEC_FIELD_EV_SPAWN)
        cur = dict(st.get(str(sid)) or {})
        prog = dict(cur.get("Progress") or {"StartTime": _now_ms(), "EventScheduleId": sid, "SpawnEventId": 1, "GroupId": 1, "CaughtInfo": []})
        caught = list(prog.get("CaughtInfo") or [])
        caught.append({"MonsterId": mid, "Count": 1})
        prog["CaughtInfo"] = caught
        cur["Progress"] = prog
        st[str(sid)] = cur
        repo.save_section(account_id, SEC_FIELD_EV_SPAWN, st)
        bundle = economy.grant_rewards(account_id, [{"Type": 4, "Id": 0, "Count": 500}], source=f"fe_spawn {sid}/{mid}")
        return {"RewardBundle": bundle}


def field_object_position_update(account_id: int, pack_id: int, group_id: int, obj_id: int, pos: dict | None) -> None:
    key = f"{int(pack_id or 1)}:{int(group_id or 0)}:{int(obj_id or 0)}"
    with UnitOfWork(account_id):
        st = _load_dict(account_id, SEC_FIELD_OBJ_POS)
        st[key] = dict(pos or {})
        repo.save_section(account_id, SEC_FIELD_OBJ_POS, st)


def field_object_preview(account_id: int, pack_id: int) -> dict:
    pid = int(pack_id or 1)
    rewards = world_repo.list_field_objects(account_id, pid, "reward")
    researches = world_repo.list_field_objects(account_id, pid, "research")
    return {
        "FieldRewardObtainInfo": [{"Id": int(oid), "Position": {"MapId": 0, "X": 0.0, "Y": 0.0, "Z": 0.0}} for oid in rewards],
        "ResearchObjectId": [int(oid) for oid in researches],
    }


def gacha_buy_preview(account_id: int, gid: int, prod_gid: int, prod_id: int) -> dict:
    _ = (prod_gid, prod_id)
    cpools = gamedata.gacha_costume_pools()
    epools = gamedata.gacha_equip_pools()

    def _pick(pool: list[int], k: int, fallback: int) -> list[int]:
        if not pool:
            return [fallback] * k
        if len(pool) >= k:
            return random.sample(pool, k)
        return [random.choice(pool) for _ in range(k)]

    cos_ids = (
        _pick(list(cpools.get(5) or []), 1, 101)
        + _pick(list(cpools.get(4) or []), 2, 1501)
        + _pick(list(cpools.get(3) or []), 2, 901)
    )
    cos_list = [
        {"InvenIndex": idx, "Id": int(cid), "Level": 0, "UseChar": 0}
        for idx, cid in enumerate(cos_ids, 1)
    ]

    eq_ids = (
        _pick(list(epools.get(4) or []), 1, 943001)
        + _pick(list(epools.get(3) or []), 2, 933001)
        + _pick(list(epools.get(2) or epools.get(3) or []), 2, 923001)
    )
    eq_list = [
        {
            "InvenIndex": idx,
            "UseChar": 0,
            "KeepFlag": False,
            "LockFlag": False,
            "BaseInfo": gamedata.build_new_equip_base(int(eid)),
        }
        for idx, eid in enumerate(eq_ids, len(cos_list) + 1)
    ]

    view_items = (
        [{"Id": int(cid), "Type": economy.REWARD_TYPE_COSTUME, "Count": 1} for cid in cos_ids]
        + [{"Id": int(eid), "Type": economy.REWARD_TYPE_EQUIP, "Count": 1} for eid in eq_ids]
    )

    bundle = economy.empty_bundle()
    bundle["CostumeInfo"] = cos_list
    bundle["EquipInfo"] = eq_list
    bundle["ViewItemInfo"] = view_items
    with UnitOfWork(account_id):
        st = _load_dict(account_id, SEC_GACHA_PREVIEW)
        st["gacha_id"] = int(gid or 0)
        st["last_preview"] = bundle
        repo.save_section(account_id, SEC_GACHA_PREVIEW, st)
    return {"PreviewItemInfo": bundle}


def gacha_buy_preview_lock(account_id: int, event_index: int) -> None:
    with UnitOfWork(account_id):
        st = _load_dict(account_id, SEC_GACHA_PREVIEW)
        locks = [int(x) for x in (st.get("locks") or [])]
        ei = int(event_index or 0)
        if ei and ei not in locks:
            locks.append(ei)
        st["locks"] = locks
        repo.save_section(account_id, SEC_GACHA_PREVIEW, st)


def jp_user_set(account_id: int, year: int, month: int, day: int) -> None:
    dob = max(0, int(year or 2000)) * 10000 + max(1, int(month or 1)) * 100 + max(1, int(day or 1))
    with UnitOfWork(account_id):
        st = _load_dict(account_id, SEC_JP_USER)
        st["DateOfBirth"] = dob
        repo.save_section(account_id, SEC_JP_USER, st)


def jp_user_info(account_id: int) -> dict:
    st = _load_dict(account_id, SEC_JP_USER)
    return {
        "AccumulatedPaymentAmount": float(st.get("AccumulatedPaymentAmount") or 0.0),
        "DateOfBirth": int(st.get("DateOfBirth") or 20000101),
    }


def like_user(account_id: int, target_owner: int) -> None:
    with UnitOfWork(account_id):
        st = _load_dict(account_id, SEC_MY_LIKES)
        st["TargetOwnerIndex"] = int(target_owner or 0)
        repo.save_section(account_id, SEC_MY_LIKES, st)


def my_like_info(account_id: int) -> dict:
    st = _load_dict(account_id, SEC_MY_LIKES)
    return {"TargetOwnerIndex": int(st.get("TargetOwnerIndex") or 0)}


def myroom_like(account_id: int, target_owner: int) -> dict:
    from domain.social_life import SEC_MYROOM, _mr_state
    from store.repos import account_repo as _acct_repo
    target_aid = account_id
    if int(target_owner or 0) > 0:
        t = _acct_repo.get_account(int(target_owner))
        if t is not None:
            target_aid = int(t["id"])
    with UnitOfWork(target_aid):
        target_st = _load_dict(target_aid, SEC_MYROOM_SOCIAL)
        mr_st = _mr_state(target_aid)
        now = _now_ms()
        target_st["monthly"] = int(target_st.get("monthly") or 0) + 1
        target_st["total"] = int(target_st.get("total") or 0) + 1
        target_st["date"] = now
        repo.save_section(target_aid, SEC_MYROOM_SOCIAL, target_st)
        mr_st["like_count"] = int(target_st["total"])
        mr_st["like_date"] = now
        repo.save_section(target_aid, SEC_MYROOM, mr_st)
        return {
            "MonthlyCount": int(target_st["monthly"]),
            "TotalCount": int(target_st["total"]),
            "Date": int(target_st["date"]),
        }


def myroom_share_option_update(account_id: int, scope: int) -> None:
    with UnitOfWork(account_id):
        st = _load_dict(account_id, SEC_MYROOM_SOCIAL)
        st["AllowScopeType"] = int(scope or 0)
        repo.save_section(account_id, SEC_MYROOM_SOCIAL, st)
        mr = _load_dict(account_id, "life:myroom")
        if mr or scope:
            mr["allow_scope"] = int(scope or 0)
            repo.save_section(account_id, "life:myroom", mr)


def pack_jam_event(account_id: int, pack_id: int) -> dict:
    pid = int(pack_id or 1)
    rows = gamedata.pack_jam_event_rows()
    picked = random.choice(rows) if rows else {"RewardType": 4, "RewardCount": 1000}
    rtype = int(picked.get("RewardType") or 4)
    rcnt = max(1, int(picked.get("RewardCount") or 1000))
    with UnitOfWork(account_id):
        bundle = economy.grant_rewards(account_id, [{"Type": rtype, "Id": 0, "Count": rcnt}], source=f"pack_jam pack={pid}")
    items = list(bundle.get("ItemInfo") or [])
    first_item = dict(items[0]) if items else {"InvenIndex": 0, "Id": 0, "Type": rtype, "Count": rcnt}
    return {"PackEventReward": first_item}


def pack_reward_object_count(account_id: int, pack_ids: list[int], count_types: list[int]) -> dict:
    pids = [int(p) for p in (pack_ids or []) if int(p) > 0] or [1]
    ctypes = [int(c) for c in (count_types or [])] or [0]
    out: list[dict] = []
    for pid in pids:
        rw_cnt = len(world_repo.list_field_objects(account_id, pid, "reward"))
        rs_cnt = len(world_repo.list_field_objects(account_id, pid, "research"))
        for ct in ctypes:
            cnt = rs_cnt if ct == 3 else rw_cnt
            out.append({"Type": ct, "PackId": pid, "Count": cnt, "MaxCount": max(cnt, 20)})
    return {"CountInfo": out}


def pack_summary_info_list(account_id: int) -> dict:
    packs = world_repo.list_packs(account_id)
    out: list[dict] = []
    for p in packs:
        pid = int(p.get("pack_id") or 0)
        if pid <= 0:
            continue
        out.append({
            "PackId": pid,
            "OnceRewardCount": len(world_repo.list_field_objects(account_id, pid, "reward")),
            "RegenRewardCount": 0,
            "SymbolMonsterCount": 0,
            "ResearchObjectCount": len(world_repo.list_field_objects(account_id, pid, "research")),
        })
    return {"PackSummaryInfoList": out}


def _pictorial_collect(account_id: int) -> tuple[list[dict], list[int]]:
    """合并实际持有与持久化的图鉴解锁记录，按条目和服装档位累计 Buff。"""
    books = gamedata.pictorial_book_entries()
    unlocked = _load_dict(account_id, SEC_PICTORIAL_UNLOCKED)
    chars = roster_repo.list_chars(account_id)
    costumes = roster_repo.list_costumes(account_id)
    equips = economy_repo.list_equips(account_id)
    items = economy_repo.list_items(account_id)
    prestige = _load_dict(account_id, "prestige:skins")

    owned_unique_chars: set[int] = set()
    owned_talents: set[int] = set()
    for c in chars:
        cid = int(c.get("Id") or 0)
        uid = gamedata.unique_char_id(cid)
        if uid > 0:
            owned_unique_chars.add(uid)
        crow = gamedata.char_row(cid) or {}
        tid = int(crow.get("TalentId") or 0)
        if tid > 0:
            owned_talents.add(tid)

    costume_lv_by_id: dict[int, int] = {}
    for co in costumes:
        coid = int(co.get("Id") or 0)
        if coid > 0:
            lv = int(co.get("Level") or 0)
            if coid not in costume_lv_by_id or lv > costume_lv_by_id[coid]:
                costume_lv_by_id[coid] = lv

    owned_equips = {int((e.get("BaseInfo") or {}).get("Id") or 0) for e in equips}
    owned_recipes = {int(i.get("Id") or 0) for i in items if int(i.get("Type") or 0) == 7 and int(i.get("Count") or 0) > 0}
    owned_mats = {int(i.get("Id") or 0) for i in items if int(i.get("Type") or 0) == 8 and int(i.get("Count") or 0) > 0}
    owned_quest_items = {int(i.get("Id") or 0) for i in items if int(i.get("Type") or 0) == 13 and int(i.get("Count") or 0) > 0}
    owned_collections = {int(i.get("Id") or 0) for i in items if int(i.get("Type") or 0) == 17 and int(i.get("Count") or 0) > 0}
    owned_skins = {
        int(v.get("CostumeDesignId") or v.get("Id") or 0)
        for v in prestige.values()
        if isinstance(v, dict)
    }
    owned_id_cards = {int(i.get("Id") or 0) for i in items if int(i.get("Type") or 0) == 47 and int(i.get("Count") or 0) > 0}

    # 旧档只读兼容补齐：已通关任务/已调查物件附带的收集品与任务道具直接计入解锁池（绝不写库）
    for pid, qid in world_repo.list_all_cleared_quests(account_id):
        owned_collections.update(starter.quest_collection_ids(pid, qid))
    for pid, oid in world_repo.list_all_researched_objects(account_id):
        cid = gamedata.field_research_collection_id(pid, oid)
        if cid > 0:
            owned_collections.add(cid)
    for pid, qid in world_repo.list_all_quest_ids(account_id):
        owned_quest_items.update(starter.quest_give_item_ids(pid, qid))

    entries: list[dict] = []
    seen: set[tuple[int, int]] = set()
    buff_ids: list[int] = []

    def _add(main_id: int, entry_id: int, buff_id: int = 0) -> bool:
        k = (main_id, entry_id)
        if entry_id <= 0 or k in seen:
            return False
        seen.add(k)
        entries.append({"Id": main_id, "GroupId": entry_id})
        if buff_id > 0:
            buff_ids.append(buff_id)
        return True

    def _ints(v) -> list[int]:
        if isinstance(v, list):
            return [int(x) for x in v if int(x or 0) > 0]
        iv = int(v or 0)
        return [iv] if iv > 0 else []

    def _saved_ids(key: str) -> set[int]:
        return set(_ints(unlocked.get(key)))

    # 1: Character (CharacterPictorialBookTable.CharId 存储的是 UniqueCharId)
    saved_chars = _saved_ids("char")
    for r in books.get("char", []):
        eid = int(r.get("Id") or 0)
        req_uids = _ints(r.get("CharId"))
        if eid in saved_chars or (req_uids and all(uid in owned_unique_chars for uid in req_uids)):
            _add(1, eid, int(r.get("CollectionBuffId") or 0))

    # 2: Talent
    saved_talents = _saved_ids("talent")
    for r in books.get("talent", []):
        eid = int(r.get("Id") or 0)
        if eid in saved_talents or any(tid in owned_talents for tid in _ints(r.get("TalentId"))):
            _add(2, eid, int(r.get("CollectionBuffId") or 0))

    # 3: Equipment
    saved_equips = _saved_ids("equip")
    for r in books.get("equip", []):
        eid = int(r.get("Id") or 0)
        if eid in saved_equips or any(eqid in owned_equips for eqid in _ints(r.get("EquipmentId"))):
            _add(3, eid, int(r.get("CollectionBuffId") or 0))

    # 4: Cooking (CookingPictorialBookTable.CookingId 对应 Type=7 食谱)
    saved_foods = _saved_ids("cooking")
    for r in books.get("cooking", []):
        eid = int(r.get("Id") or 0)
        if eid in saved_foods or any(fid in owned_recipes for fid in _ints(r.get("CookingId"))):
            _add(4, eid, int(r.get("CollectionBuffId") or 0))

    # 5: Item (Category=1 为 Type=13 任务道具，Category=0 为 Type=17 收藏物)
    saved_items = _saved_ids("item")
    for r in books.get("item", []):
        eid = int(r.get("Id") or 0)
        cat = int(r.get("Category") or 0)
        pool = owned_quest_items if cat == 1 else owned_collections
        if eid in saved_items or any(iid in pool for iid in _ints(r.get("ItemId"))):
            _add(5, eid, int(r.get("CollectionBuffId") or 0))

    # 6: Alchemy
    saved_alchemy = _saved_ids("alchemy")
    for r in books.get("alchemy", []):
        eid = int(r.get("Id") or 0)
        if eid in saved_alchemy or any(aid in owned_mats for aid in _ints(r.get("ItemId"))):
            _add(6, eid, int(r.get("CollectionBuffId") or 0))

    # 7: Costume (按服装强化等级叠加对应档位增益)
    saved_costumes = unlocked.get("costume") or {}
    for r in books.get("costume", []):
        eid = int(r.get("Id") or 0)
        matched_lv = int(saved_costumes.get(str(eid), -1))
        for cid in _ints(r.get("CostumeID")):
            if cid in costume_lv_by_id:
                matched_lv = max(matched_lv, costume_lv_by_id[cid])
        if matched_lv >= 0 and _add(7, eid):
            enh_vals = r.get("EnhanceValue") or []
            cbids = r.get("CollectionBuffId") or []
            if isinstance(cbids, list):
                for idx, bid_raw in enumerate(cbids):
                    req_enh = int(enh_vals[idx]) if idx < len(enh_vals) else 0
                    bid = int(bid_raw or 0)
                    if bid > 0 and matched_lv >= req_enh:
                        buff_ids.append(bid)

    # 8: Special Skin
    saved_skins = _saved_ids("special_skin")
    for r in books.get("special_skin", []):
        eid = int(r.get("Id") or 0)
        if eid in saved_skins or any(sid in owned_skins for sid in _ints(r.get("PrestigeSkin"))):
            _add(8, eid, int(r.get("CollectionBuffId") or 0))

    # 9: IdCard (贴纸图鉴，IdCardpictorialBookTable Type=4 对应物品 Type=47)
    saved_id_cards = _saved_ids("id_card")
    for r in books.get("id_card", []):
        if int(r.get("Type") or 0) != 4:
            continue
        eid = int(r.get("Id") or 0)
        if eid in saved_id_cards or eid in owned_id_cards:
            _add(9, eid)

    return entries, buff_ids


def pictorial_buff_stats(account_id: int) -> list[dict]:
    """按已解锁图鉴与 BuffItem（如亲密度增益），汇总 AdventuregroupBuffTable 属性增益。"""
    _, buff_ids = _pictorial_collect(account_id)
    bmap = gamedata.adventure_group_buff_map()
    by_cat_stat: dict[tuple[int, int], float] = {}
    for bid in buff_ids:
        row = bmap.get(int(bid))
        if not row:
            continue
        cat = int(row.get("BuffCategory") or 0)
        st = int(row.get("StatType") or 0)
        sv = float(row.get("StatValue") or 0.0)
        if st > 0 and sv != 0.0:
            by_cat_stat[(cat, st)] = by_cat_stat.get((cat, st), 0.0) + sv

    for it in economy_repo.list_items(account_id):
        if int(it.get("Type") or 0) != 63:
            continue
        cnt = int(it.get("Count") or 0)
        if cnt <= 0:
            continue
        bi_row = gamedata.buff_item_row(int(it.get("Id") or 0))
        if not bi_row:
            continue
        adv_id = int(bi_row.get("AdventuregroupBuffId") or 0)
        row = bmap.get(adv_id) if adv_id > 0 else None
        if not row:
            continue
        cat = int(row.get("BuffCategory") or 1)
        st = int(row.get("StatType") or 0)
        sv = float(row.get("StatValue") or 0.0)
        if st > 0 and sv != 0.0:
            by_cat_stat[(cat, st)] = by_cat_stat.get((cat, st), 0.0) + sv * cnt

    out: list[dict] = []
    for (cat, st), val in sorted(by_cat_stat.items()):
        if cat == 1 and st == 9:
            val = min(val, 0.50)
        if val == 0.0:
            continue
        entry: dict = {"StatType": st, "StatValue": round(val, 6)}
        if cat != 0:
            entry["BuffCategory"] = cat
        out.append(entry)
    return out


def pictorial_book_info(account_id: int, req_id: int = 0) -> dict:
    filter_id = int(req_id or 0)
    entries, _ = _pictorial_collect(account_id)
    if filter_id > 0:
        entries = [e for e in entries if int(e.get("Id") or 0) == filter_id]
    return {"PictorialbookInfo": entries}


def statue_hit(account_id: int, hits: list[dict]) -> None:
    with UnitOfWork(account_id):
        st = _load_dict(account_id, SEC_STATUE_HITS)
        for h in (hits or []):
            if not isinstance(h, dict):
                continue
            sid = str(int(h.get("Id") or 1))
            cur = dict(st.get(sid) or {"Id": int(sid), "Count": 0, "PersonalCount": 0})
            cur["Count"] = int(cur.get("Count") or 0) + max(1, int(h.get("Count") or 1))
            cur["PersonalCount"] = int(cur.get("PersonalCount") or 0) + max(1, int(h.get("PersonalCount") or 1))
            st[sid] = cur
        repo.save_section(account_id, SEC_STATUE_HITS, st)


def statue_hit_info(account_id: int) -> dict:
    st = _load_dict(account_id, SEC_STATUE_HITS)
    return {"IdCount": [dict(v) for v in st.values() if isinstance(v, dict)]}


def statue_object_reward(account_id: int, statue_id: int) -> dict:
    sid = int(statue_id or 1)
    with UnitOfWork(account_id):
        if not economy_repo.grant_once(account_id, "statue_reward", sid):
            return {"RewardInfoBundle": economy.empty_bundle()}
        row = gamedata.statue_reward_row(sid) or {}
        rt = int(row.get("RewardType") or 4)
        rc = max(1, int(row.get("RewardCount") or 5000))
        bundle = economy.grant_rewards(account_id, [{"Type": rt, "Id": 0, "Count": rc}], source=f"statue {sid}")
        return {"RewardInfoBundle": bundle}


def user_contents_info_option(account_id: int) -> dict:
    prof = account_repo.get_profile(account_id)
    return {
        "IsAllPrivate": bool(prof.get("is_all_private")),
        "Options": [int(x) for x in (prof.get("privacy_options") or [])],
    }


# ------------------------------------------------------------------ 4. 其他单机功能 (22)
def dispatch_info(account_id: int) -> dict:
    st = _load_dict(account_id, "DispatchInfo")
    rows = [dict(r) for r in (st.get("DispatchInfo") or []) if isinstance(r, dict)]
    return {"DispatchInfo": rows}


def eat_food_auto(account_id: int, food_uses: list[dict]) -> dict:
    out: list[dict] = []
    with UnitOfWork(account_id):
        for entry in (food_uses or []):
            if not isinstance(entry, dict):
                continue
            cinv = int(entry.get("InvenIndex") or 0)
            items = list(entry.get("ItemInfo") or [])
            if cinv <= 0 or not items:
                continue
            res = roster.eat_food(account_id, cinv, items)
            if res:
                ch = res[0]
                out.append({"CharInvenIndex": int(ch.get("InvenIndex") or cinv), "Hp": int(ch.get("Hp") or 1000)})
    return {"RecoveryCharInfo": out}


def interaction_trigger(account_id: int, trigger_id: int) -> None:
    tid = int(trigger_id or 0)
    if tid <= 0:
        return
    with UnitOfWork(account_id):
        st = _load_dict(account_id, SEC_INTERACTION_TRIG)
        ids = [int(x) for x in (st.get("ids") or [])]
        if tid not in ids:
            ids.append(tid)
            st["ids"] = ids
            repo.save_section(account_id, SEC_INTERACTION_TRIG, st)


def npc_quiz_info(account_id: int, event_uid: int = 0) -> dict:
    st = _load_dict(account_id, SEC_NPC_QUIZ)
    euid = int(event_uid or 0)
    rows = [dict(x) for x in (st.get("cleared") or []) if isinstance(x, dict)]
    if euid > 0:
        rows = [x for x in rows if int(x.get("EventUid") or 0) == euid]
    return {"Info": rows}


def _active_prestige_designs_by_costume(skins: dict) -> dict[int, int]:
    active_by_cid: dict[int, int] = {}
    for k, v in (skins or {}).items():
        if not isinstance(v, dict) or not v.get("IsSet"):
            continue
        did = int(v.get("CostumeDesignId") or (k if str(k).isdigit() else 0) or 0)
        cid = int(v.get("CostumeId") or 0)
        if not cid and did:
            cid = int((gamedata.prestige_skin_row(did) or {}).get("CostumeId") or 0)
        if cid > 0 and did > 0:
            active_by_cid[cid] = did
    return active_by_cid


def sync_costume_prestige_designs(account_id: int) -> None:
    """将 prestige:skins 中当前穿戴状态同步回 player_costume.design_id（修复旧档不一致）。"""
    skins = _load_dict(account_id, "prestige:skins")
    active_by_cid = _active_prestige_designs_by_costume(skins)
    costumes = roster_repo.list_costumes(account_id)
    mismatches: list[tuple[int, int]] = []
    for c in costumes:
        cid = int(c.get("Id") or 0)
        want_did = active_by_cid.get(cid, 0)
        if int(c.get("DesignId") or 0) != want_did:
            mismatches.append((int(c["InvenIndex"]), want_did))
    if not mismatches:
        return
    with UnitOfWork(account_id):
        for inven, want_did in mismatches:
            roster_repo.update_costume_fields(account_id, inven, design_id=want_did)


def prestige_skin_set(account_id: int, skin_info: dict) -> dict:
    info = dict(skin_info or {})
    did = int(info.get("CostumeDesignId") or 0)
    cid = int(info.get("CostumeId") or 0)
    # Proto3 中 IsSet=false 在线上传输会被省略，缺省时按脱下 (False) 处理
    is_set = bool(info.get("IsSet", False))
    if not cid and did:
        row = gamedata.prestige_skin_row(did) or {}
        cid = int(row.get("CostumeId") or 0)
    with UnitOfWork(account_id):
        skins = _load_dict(account_id, "prestige:skins")
        for v in skins.values():
            if isinstance(v, dict) and int(v.get("CostumeId") or 0) == cid and is_set:
                v["IsSet"] = False
        if did:
            rec = dict(skins.get(str(did)) or {
                "CostumeId": cid,
                "CostumeDesignId": did,
                "TimeValue": _now_ms(),
            })
            rec["IsSet"] = is_set
            if cid:
                rec["CostumeId"] = cid
            skins[str(did)] = rec
            repo.save_section(account_id, "prestige:skins", skins)
        active_by_cid = _active_prestige_designs_by_costume(skins)
        active_did = (did if is_set else active_by_cid.get(cid, 0)) if cid else 0
        if cid:
            for c in roster_repo.list_costumes(account_id):
                if int(c.get("Id") or 0) == cid and int(c.get("DesignId") or 0) != active_did:
                    roster_repo.update_costume_fields(account_id, int(c["InvenIndex"]), design_id=active_did)
        prof = account_repo.get_profile(account_id)
        p_cid = int(prof.get("portrait_costume_id") or 0)
        p_did = int(prof.get("portrait_costume_design_id") or 0)
        if cid and p_cid == cid:
            p_did = active_did
            prof["portrait_costume_design_id"] = p_did
            account_repo.upsert_profile(account_id, prof)
    return {"PortraitCostumeId": p_cid, "PortraitCostumeDesignId": p_did}


def root_sort_id_info(account_id: int) -> dict:
    prof = account_repo.get_profile(account_id)
    sids = [int(x) for x in (prof.get("sort_ids") or [])]
    return {"RootSortInfo": [{"Type": idx, "Id": sid, "SortId": sid} for idx, sid in enumerate(sids, 1)]}


def skyway_schedule_info(account_id: int) -> dict:
    _ = account_id
    gids = gamedata.skyway_group_ids() or [1, 2]
    return {"ScheduleInfo": [{"GroupId": g, "Day": [0, 1, 2, 3, 4, 5, 6], "BonusRate": 100} for g in gids]}


def _sanitize_skyway_max_clear_level(group_id: int, raw_val) -> int:
    if raw_val is None:
        return -1
    try:
        v = int(raw_val)
    except (TypeError, ValueError):
        return -1
    if v < 0:
        return -1
    if v <= 2:
        return v
    if v >= 10:
        rows = gamedata.skyway_field_rows(group_id)
        hit = next((r for r in rows if int(r.get("Id") or 0) == v), None)
        if hit is not None:
            return max(0, min(2, int(hit.get("Difficulty") or 0)))
        return max(0, min(2, v % 10))
    return 2


def skyway_info(account_id: int, pack_id: int = 1) -> dict:
    pid = int(pack_id or 1)
    st = _load_dict(account_id, SEC_SKYWAY)
    saved = st.get(str(pid)) or {}
    gids = gamedata.skyway_group_ids() or [1]
    out: list[dict] = []
    for gid in gids:
        cur = saved.get(str(gid)) or {}
        rows = gamedata.skyway_field_rows(gid)
        first_id = int(rows[0].get("Id") or 10) if rows else 10
        out.append({
            "IsAuto": bool(cur.get("IsAuto", False)),
            "GroupId": int(gid),
            "CurrentId": int(cur.get("CurrentId") or first_id),
            "MaxClearLevel": _sanitize_skyway_max_clear_level(int(gid), cur.get("MaxClearLevel")),
        })
    return {"SkyWayInfo": out}


def skyway_enter(account_id: int, pack_id: int, group_id: int, field_id: int, is_auto: bool = False) -> dict:
    pid = int(pack_id or 1)
    gid = int(group_id or 1)
    fid = int(field_id or 10)
    with UnitOfWork(account_id):
        st = _load_dict(account_id, SEC_SKYWAY)
        p_mp = dict(st.get(str(pid)) or {})
        cur = dict(p_mp.get(str(gid)) or {})
        cur["IsAuto"] = bool(is_auto)
        cur["GroupId"] = gid
        cur["CurrentId"] = fid
        cur["MaxClearLevel"] = _sanitize_skyway_max_clear_level(gid, cur.get("MaxClearLevel"))
        cur["DefeatedIds"] = []
        p_mp[str(gid)] = cur
        st[str(pid)] = p_mp
        repo.save_section(account_id, SEC_SKYWAY, st)

    rows = gamedata.skyway_field_rows(gid)
    hit = next((r for r in rows if int(r.get("Id") or 0) == fid), rows[0] if rows else {})
    monsters: list[dict] = []
    for mid in (hit.get("MonsterId") or [2001]):
        if int(mid or 0) > 0:
            monsters.append({
                "MonsterId": int(mid),
                "BattleDeck": gamedata.field_monster_deck_id(pid, int(mid)),
                "RespawnTime": 0,
                "LifeEndTime": 0,
                "GroupId": gid,
                "ActiveFlag": True,
            })
    return {"MonsterInfo": monsters}


def on_skyway_monster_defeated(account_id: int, pack_id: int, monster_id: int) -> list[dict]:
    pid = int(pack_id or 1)
    mid = int(monster_id or 0)
    if mid <= 0:
        return []
    st = _load_dict(account_id, SEC_SKYWAY)
    p_mp = dict(st.get(str(pid)) or {})
    for gid_str, cur_raw in list(p_mp.items()):
        if not isinstance(cur_raw, dict):
            continue
        gid = int(cur_raw.get("GroupId") or (int(gid_str) if gid_str.isdigit() else 0))
        fid = int(cur_raw.get("CurrentId") or 0)
        rows = gamedata.skyway_field_rows(gid)
        hit = next((r for r in rows if int(r.get("Id") or 0) == fid), None)
        if not hit:
            continue
        reg_ids = [int(m) for m in (hit.get("MonsterId") or []) if int(m or 0) > 0]
        boss_id = int(hit.get("BossId") or 0)
        if mid not in reg_ids and mid != boss_id:
            continue
        cur = dict(cur_raw)
        defeated = {int(x) for x in (cur.get("DefeatedIds") or []) if int(x) in reg_ids}
        if boss_id > 0 and mid == boss_id:
            diff = max(0, min(2, int(hit.get("Difficulty") or 0)))
            prev = _sanitize_skyway_max_clear_level(gid, cur.get("MaxClearLevel"))
            cur["MaxClearLevel"] = max(prev, diff)
            cur["DefeatedIds"] = []
            p_mp[gid_str] = cur
            st[str(pid)] = p_mp
            repo.save_section(account_id, SEC_SKYWAY, st)
            from . import mission_tracker
            sub = 3 if gid >= 3 else gid
            for d in range(diff + 1):
                mission_tracker.safe_record(account_id, 24, sub_type=sub, param=d, set_value=1)
            out = [{
                "MonsterId": boss_id,
                "BattleDeck": gamedata.field_monster_deck_id(pid, boss_id),
                "GroupId": gid,
                "ActiveFlag": False,
            }]
            for rm in reg_ids:
                out.append({
                    "MonsterId": rm,
                    "BattleDeck": gamedata.field_monster_deck_id(pid, rm),
                    "GroupId": gid,
                    "ActiveFlag": True,
                })
            return out
        defeated.add(mid)
        cur["DefeatedIds"] = sorted(defeated)
        p_mp[gid_str] = cur
        st[str(pid)] = p_mp
        repo.save_section(account_id, SEC_SKYWAY, st)
        out = [{
            "MonsterId": mid,
            "BattleDeck": gamedata.field_monster_deck_id(pid, mid),
            "GroupId": gid,
            "ActiveFlag": False,
        }]
        if boss_id > 0 and reg_ids and all(rm in defeated for rm in reg_ids):
            out.append({
                "MonsterId": boss_id,
                "BattleDeck": gamedata.field_monster_deck_id(pid, boss_id),
                "GroupId": gid,
                "ActiveFlag": True,
            })
        return out
    return []


def spine_record_info(account_id: int) -> dict:
    st = _load_dict(account_id, SEC_SPINE_RECORDS)
    recs = st.get("records") or {}
    out = []
    for k in sorted(recs, key=lambda x: int(x) if str(x).isdigit() else 0):
        r = recs[k]
        out.append({
            "InvenIndex": int(r.get("InvenIndex") or 1),
            "Id": int(r.get("Id") or 1),
            "Name": str(r.get("Name") or "SpineRecord"),
            "RecordDataS3Url": "",
        })
    return {"RecordInfo": out}


def spine_record_save(account_id: int, spine_id: int, record_data_b64: str) -> dict:
    with UnitOfWork(account_id):
        st = _load_dict(account_id, SEC_SPINE_RECORDS)
        seq = int(st.get("next_id") or 0) + 1
        st["next_id"] = seq
        recs = dict(st.get("records") or {})
        name = f"Record_{seq}"
        recs[str(seq)] = {
            "InvenIndex": seq,
            "Id": int(spine_id or 1),
            "Name": name,
            "RecordDataB64": str(record_data_b64 or ""),
        }
        st["records"] = recs
        repo.save_section(account_id, SEC_SPINE_RECORDS, st)
        return {"InvenIndex": seq, "Name": name, "RecordDataS3Url": ""}


def spine_record_detail(account_id: int, inven_index: int) -> dict:
    st = _load_dict(account_id, SEC_SPINE_RECORDS)
    rec = (st.get("records") or {}).get(str(int(inven_index or 0))) or {}
    return {"RecordDataB64": str(rec.get("RecordDataB64") or "")}


def spine_record_data_update(account_id: int, inven_index: int, record_data_b64: str) -> dict:
    key = str(int(inven_index or 0))
    with UnitOfWork(account_id):
        st = _load_dict(account_id, SEC_SPINE_RECORDS)
        recs = dict(st.get("records") or {})
        rec = dict(recs.get(key) or {"InvenIndex": int(inven_index or 0), "Id": 1, "Name": f"Record_{key}"})
        rec["RecordDataB64"] = str(record_data_b64 or "")
        recs[key] = rec
        st["records"] = recs
        repo.save_section(account_id, SEC_SPINE_RECORDS, st)
    return {"RecordDataS3Url": ""}


def spine_record_name_update(account_id: int, inven_index: int, name: str) -> None:
    key = str(int(inven_index or 0))
    with UnitOfWork(account_id):
        st = _load_dict(account_id, SEC_SPINE_RECORDS)
        recs = dict(st.get("records") or {})
        if key in recs:
            rec = dict(recs[key])
            rec["Name"] = str(name or rec.get("Name") or "Record")
            recs[key] = rec
            st["records"] = recs
            repo.save_section(account_id, SEC_SPINE_RECORDS, st)


def spine_record_delete(account_id: int, inven_index: int) -> None:
    key = str(int(inven_index or 0))
    with UnitOfWork(account_id):
        st = _load_dict(account_id, SEC_SPINE_RECORDS)
        recs = dict(st.get("records") or {})
        if key in recs:
            recs.pop(key, None)
            st["records"] = recs
            repo.save_section(account_id, SEC_SPINE_RECORDS, st)


def spine_reward_info(account_id: int) -> dict:
    st = _load_dict(account_id, SEC_SPINE_REWARDS)
    return {"SpineRewardInfo": list(st.get("claimed") or [])}


def spine_reward_claim(account_id: int, info: dict) -> dict:
    ig = int(info.get("InteractionGroupId") or 1)
    gid = int(info.get("GroupId") or 1)
    pid = int(info.get("Id") or 1)
    with UnitOfWork(account_id):
        st = _load_dict(account_id, SEC_SPINE_REWARDS)
        claimed = [dict(x) for x in (st.get("claimed") or []) if isinstance(x, dict)]
        exists = any(
            int(x.get("InteractionGroupId") or 0) == ig
            and int(x.get("GroupId") or 0) == gid
            and int(x.get("Id") or 0) == pid
            for x in claimed
        )
        if not exists:
            claimed.append({"InteractionGroupId": ig, "GroupId": gid, "Id": pid})
            st["claimed"] = claimed
            repo.save_section(account_id, SEC_SPINE_REWARDS, st)
            row = gamedata.spine_interaction_point_row(ig, gid, pid) or {}
            rg_id = int(row.get("RewardGroupId") or 0)
            entries = gamedata.roll_reward_group(rg_id) if rg_id > 0 else []
            if not entries:
                entries = [{"Type": 3, "Id": 0, "Count": 50}]
            bundle = economy.grant_rewards(account_id, entries, source=f"spine_rw {ig}/{gid}/{pid}")
            return {"RewardInfoBundle": bundle}
        return {"RewardInfoBundle": economy.empty_bundle()}


def spine_achievement_info(account_id: int) -> dict:
    st = _load_dict(account_id, SEC_SPINE_ACHIEVEMENTS)
    items = [copy.deepcopy(x) for x in (st.get("SpineInteractionAchievementInfo") or []) if isinstance(x, dict)]
    return {"SpineInteractionAchievementInfo": items}


def spine_achievement_save(account_id: int, incoming: list[dict] | None) -> None:
    """增量合并 Spine 交互点位与动作解锁记录，防止客户端增量上报覆盖已有进度。"""
    rows = [x for x in (incoming or []) if isinstance(x, dict)]
    if not rows:
        return
    with UnitOfWork(account_id):
        st = _load_dict(account_id, SEC_SPINE_ACHIEVEMENTS)
        existing_list = [copy.deepcopy(x) for x in (st.get("SpineInteractionAchievementInfo") or []) if isinstance(x, dict)]
        by_key: dict[tuple[int, int], dict] = {}
        order: list[tuple[int, int]] = []
        extra_rows: list[dict] = []

        for entry in existing_list:
            ig = int(entry.get("InteractionGroupId") or 0)
            gid = int(entry.get("GroupId") or 0)
            if ig <= 0 and gid <= 0:
                extra_rows.append(entry)
                continue
            key = (ig, gid)
            by_key[key] = entry
            order.append(key)

        for entry in rows:
            ig = int(entry.get("InteractionGroupId") or 0)
            gid = int(entry.get("GroupId") or 0)
            if ig <= 0 and gid <= 0:
                extra_rows.append(copy.deepcopy(entry))
                continue
            key = (ig, gid)
            cur = by_key.get(key)
            if cur is None:
                cur = {"InteractionGroupId": ig, "GroupId": gid, "PointInfo": []}
                by_key[key] = cur
                order.append(key)
            pt_map: dict[int, dict] = {}
            pt_order: list[int] = []
            for pt in (cur.get("PointInfo") or []):
                if not isinstance(pt, dict):
                    continue
                pid = int(pt.get("PointId") or 0)
                if pid <= 0:
                    continue
                if pid not in pt_map:
                    pt_map[pid] = {"PointId": pid, "MotionId": [int(m) for m in (pt.get("MotionId") or [])]}
                    pt_order.append(pid)
            for pt in (entry.get("PointInfo") or []):
                if not isinstance(pt, dict):
                    continue
                pid = int(pt.get("PointId") or 0)
                if pid <= 0:
                    continue
                dst = pt_map.get(pid)
                if dst is None:
                    dst = {"PointId": pid, "MotionId": []}
                    pt_map[pid] = dst
                    pt_order.append(pid)
                seen_m = set(int(m) for m in dst["MotionId"])
                for m in (pt.get("MotionId") or []):
                    mi = int(m)
                    if mi not in seen_m:
                        seen_m.add(mi)
                        dst["MotionId"].append(mi)
            cur["PointInfo"] = [pt_map[p] for p in pt_order]

        st["SpineInteractionAchievementInfo"] = [by_key[k] for k in order] + extra_rows
        repo.save_section(account_id, SEC_SPINE_ACHIEVEMENTS, st)


def time_pause(account_id: int, action_type: int) -> dict:
    with UnitOfWork(account_id):
        st = _load_dict(account_id, SEC_TIME_PAUSE)
        st["last_action"] = int(action_type or 0)
        st["ts"] = _now_ms()
        repo.save_section(account_id, SEC_TIME_PAUSE, st)
    return {"AddSeconds": 0}


def trap_damage(account_id: int) -> dict:
    return {"CharInfo": roster_repo.list_chars(account_id)}


def use_random_box(account_id: int, inven_index: int, use_count: int = 1, select_idx: int = 0) -> dict:
    bundle = economy.use_resource_item(
        account_id,
        int(inven_index or 0),
        use_count=max(1, int(use_count or 1)),
        select_value=int(select_idx or 0),
    )
    return {"RewardInfoBundle": bundle}
