# -*- coding: utf-8 -*-
"""Batch 2：恶魔城（EvilCastle 4塔）、救赎之塔肉鸽（EvilCastleRogueLike）、魔兽追踪者与末日之书。"""
from __future__ import annotations

import copy
import random
import time

import gamedata
from protocol import fill_defaults
from store import repo
from store.repos import account_repo, economy_repo, roster_repo
from store.uow import UnitOfWork
from templates import templates

from . import economy

SEC_EVIL_CASTLE = "endgame:evil_castle"
SEC_EVIL_CASTLE_TOWERS = "endgame:evil_castle_towers"
SEC_ROGUELIKE = "endgame:roguelike"
SEC_MONSTER_HUNT = "endgame:monster_hunt"
SEC_TOTAL_WAR = "endgame:total_war"


def _now_ms() -> int:
    return int(time.time() * 1000)


def _load_dict(account_id: int, sec: str) -> dict:
    raw = repo.get_section(account_id, sec)
    return copy.deepcopy(raw) if isinstance(raw, dict) else {}


# ------------------------------------------------------------------ 恶魔城（EvilCastle + 贪婪/愤怒/嫉妒塔）
def _ec_state(account_id: int) -> dict:
    st = _load_dict(account_id, SEC_EVIL_CASTLE)
    st.setdefault("stages", {})
    st.setdefault("active_stage", 0)
    st.setdefault("daily_reward_claimed", False)
    st.setdefault("season", 57)
    st.setdefault("regular_season", 57)
    return st


def evil_castle_ping(account_id: int, stage_index: int = 1) -> dict:
    """调试/探活探针：记录恶魔城当前关卡心跳时间戳并返回当前累积积分。"""
    sid = max(1, int(stage_index or 1))
    with UnitOfWork(account_id):
        st = _ec_state(account_id)
        stages = st.setdefault("stages", {})
        cur = dict(stages.get(str(sid)) or {})
        pt = int(cur.get("Point") or sum(int((v or {}).get("Point") or 0) for v in stages.values()) or (sid * 1000))
        st["last_ping"] = {"StageIndex": sid, "Point": pt, "At": _now_ms()}
        repo.save_section(account_id, SEC_EVIL_CASTLE, st)
    return {"Point": pt}


def evil_castle_info(account_id: int, pack_id: int = 3003) -> dict:
    _ = int(pack_id or 3003)
    st = _ec_state(account_id)
    stages: dict = st.get("stages") or {}
    rows = [dict(stages[k]) for k in sorted(stages, key=lambda s: int(s) if str(s).isdigit() else 0)]
    total_pt = sum(int(r.get("Point") or 0) for r in rows)
    return {
        "EvilCastleInfo": rows,
        "EvilCastleTotalInfo": {"Rank": 1 if total_pt > 0 else 0, "Point": total_pt, "IsRewarded": False},
        "Season": int(st.get("season") or 57),
        "RegularSeason": int(st.get("regular_season") or 57),
    }


def evil_castle_tower_info(account_id: int) -> dict:
    raw = _load_dict(account_id, SEC_EVIL_CASTLE_TOWERS)
    rows = raw.get("towers")
    if not isinstance(rows, list):
        rows = []
    return {"Info": rows}


def evil_castle_enter(account_id: int, pack_id: int, stage_index: int, is_retry: bool = False) -> dict:
    _ = (int(pack_id or 3003), bool(is_retry))
    idx = int(stage_index or 1)
    with UnitOfWork(account_id):
        st = _ec_state(account_id)
        st["active_stage"] = idx
        stages = st.setdefault("stages", {})
        cur = stages.setdefault(str(idx), {
            "Rank": 0,
            "StageIndex": idx,
            "Retry": 0,
            "Point": 0,
            "SeasonHighestPoint": 0,
            "IsRewarded": False,
            "StageClearTime": 0,
        })
        if is_retry:
            cur["Retry"] = int(cur.get("Retry") or 0) + 1
        repo.save_section(account_id, SEC_EVIL_CASTLE, st)
    return {
        "MonsterInfo": [],
        "CharInfo": roster_repo.list_chars(account_id),
        "DeckInfo": roster_repo.list_deck(account_id, "battle"),
    }


def evil_castle_give_up(account_id: int) -> None:
    with UnitOfWork(account_id):
        st = _ec_state(account_id)
        st["active_stage"] = 0
        repo.save_section(account_id, SEC_EVIL_CASTLE, st)


def evil_castle_stage_clear_reward(account_id: int, pack_id: int, stage_index: int) -> dict:
    _ = int(pack_id or 3003)
    idx = int(stage_index or 1)
    with UnitOfWork(account_id):
        st = _ec_state(account_id)
        stages = st.setdefault("stages", {})
        cur = stages.setdefault(str(idx), {
            "Rank": 0,
            "StageIndex": idx,
            "Retry": 0,
            "Point": 0,
            "SeasonHighestPoint": 0,
            "IsRewarded": False,
            "StageClearTime": 0,
        })
        already = bool(cur.get("IsRewarded"))
        pt = max(int(cur.get("Point") or 0), 10000)
        cur["Rank"] = max(int(cur.get("Rank") or 0), 1)
        cur["Point"] = pt
        cur["SeasonHighestPoint"] = max(int(cur.get("SeasonHighestPoint") or 0), pt)
        cur["IsRewarded"] = True
        cur["StageClearTime"] = int(cur.get("StageClearTime") or _now_ms())
        st["active_stage"] = 0
        repo.save_section(account_id, SEC_EVIL_CASTLE, st)
        from . import mission_tracker
        mission_tracker.safe_record(account_id, 228, 1, sub_type=idx)
        mission_tracker.safe_record(account_id, 229, 1, sub_type=idx)
        mission_tracker.safe_record(account_id, 232, 1, sub_type=idx)
        mission_tracker.safe_record(account_id, 233, 1, sub_type=idx)
        mission_tracker.safe_record(account_id, 47, 1, sub_type=idx)
        mission_tracker.safe_record(account_id, 48, 1, sub_type=idx)

        if not already:
            rw_entries = [{"Type": 18, "Id": 0, "Count": 300}]
            clr_rows = gamedata.clear_evil_castle_rows()
            hit = next((r for r in clr_rows if int(r.get("TowerMagicId") or 0) == idx * 10), None)
            if hit and int(hit.get("RewardRandomBoxId") or 0) > 0:
                rw_entries.append({"Type": 9, "Id": int(hit["RewardRandomBoxId"]), "Count": 1})
            bundle = economy.grant_rewards(account_id, rw_entries, source=f"evil_castle_clear stage={idx}")
        else:
            bundle = economy.empty_bundle()

    return {
        "ItemInfo": list(bundle.get("ItemInfo") or []),
        "CharInfo": list(bundle.get("CharInfo") or []),
        "EquipInfo": list(bundle.get("EquipInfo") or []),
        "CostumeInfo": list(bundle.get("CostumeInfo") or []),
    }


def evil_castle_daily_reward_state(account_id: int) -> dict:
    st = _ec_state(account_id)
    total_pt = sum(
        int((v or {}).get("Point") or 0)
        for v in (st.get("stages") or {}).values()
        if isinstance(v, dict)
    )
    return {"IsObtainableDailyReward": total_pt > 0 and not bool(st.get("daily_reward_claimed"))}


def evil_castle_daily_reward(account_id: int) -> dict:
    with UnitOfWork(account_id):
        st = _ec_state(account_id)
        if st.get("daily_reward_claimed"):
            return {"RewardInfoBundle": economy.empty_bundle()}
        total_pt = sum(int(v.get("Point") or 0) for v in (st.get("stages") or {}).values())
        row = gamedata.evil_castle_daily_reward_row(total_pt) or {}
        entries = []
        if int(row.get("RewardType") or 0) > 0:
            entries.append({
                "Type": int(row["RewardType"]),
                "Id": int(row.get("RewardId") or 0),
                "Count": max(1, int(row.get("RewardCount") or 1)),
            })
        else:
            entries.append({"Type": 18, "Id": 0, "Count": 200})
        st["daily_reward_claimed"] = True
        repo.save_section(account_id, SEC_EVIL_CASTLE, st)
        return {"RewardInfoBundle": economy.grant_rewards(account_id, entries, source="evil_castle_daily")}


def evil_castle_reward_info(account_id: int, pack_id: int = 3003) -> dict:
    _ = int(pack_id or 3003)
    st = _ec_state(account_id)
    total_pt = sum(int(v.get("Point") or 0) for v in (st.get("stages") or {}).values())
    return {
        "EndSeasonInfo": [],
        "EndSeasonTotalInfo": [{"Rank": 1 if total_pt > 0 else 0, "Point": total_pt, "IsRewarded": False}],
        "RewardInfoBundle": economy.empty_bundle(),
    }


# ------------------------------------------------------------------ 救赎之塔 肉鸽（EvilCastleRogueLike）
def _default_rl_state() -> dict:
    return {
        "active": False,
        "level": 1,
        "season": 10,
        "regular_season": 10,
        "obsidian": 0,
        "gold": 0,
        "reroll": 3,
        "battle_level": 1,
        "max_try_level": 1,
        "max_reward_level": 1,
        "highest_crystal_damage": 0,
        "season_reward": False,
        "state_info": {"Floor": 0, "Room": 0, "State": 0},
        "floors": [],
        "deck": [],
        "chars": [],
        "costumes": [],
        "relics": [],
        "choice": {"Type": 0, "Id": []},
        "event": {"GroupId": 0, "Id": 0},
        "shop": {"ItemInfo": [], "ReRollPrice": 100},
        "growth": [],
        "group_id": 1,
        "event_id": 0,
    }


def _load_rl(account_id: int) -> dict:
    raw = _load_dict(account_id, SEC_ROGUELIKE)
    base = _default_rl_state()
    base.update(raw)
    base["state_info"] = dict(base.get("state_info") or {"Floor": 0, "Room": 0, "State": 0})
    base["choice"] = dict(base.get("choice") or {"Type": 0, "Id": []})
    base["event"] = dict(base.get("event") or {"GroupId": 0, "Id": 0})
    base["shop"] = dict(base.get("shop") or {"ItemInfo": [], "ReRollPrice": 100})
    return base


def _build_rl_floors(level: int) -> list[dict]:
    lrow = gamedata.rl_level_row(level) or {}
    fgroup = int(lrow.get("FloorGroupId") or 1)
    fcount = max(1, int(lrow.get("FloorCount") or 5))
    fl_rows = gamedata.rl_floor_rows(fgroup)[:fcount]
    if not fl_rows:
        fl_rows = [{"Id": i + 1, "RoomGroupId": [11, 21, 31, 41, 51, 601]} for i in range(fcount)]

    floors: list[dict] = []
    for fidx, fr in enumerate(fl_rows, 1):
        fnum = int(fr.get("Id") or fidx)
        rg_ids = [int(x) for x in (fr.get("RoomGroupId") or [11]) if int(x) > 0]
        rooms: list[dict] = []
        for rnum in range(1, 4):
            rg = rg_ids[min(rnum - 1, len(rg_ids) - 1)]
            pool = gamedata.rl_room_rows(rg)
            picked = random.choice(pool) if pool else {"GroupId": rg, "Id": 1}
            rooms.append({
                "Number": rnum,
                "GroupId": int(picked.get("GroupId") or rg),
                "Id": int(picked.get("Id") or 1),
                "IsClear": 0,
            })
        floors.append({"Number": fnum, "RoomInfo": rooms})
    return floors


def _pick_rl_choices(choice_type: int = 1, count: int = 3) -> dict:
    # choice_type=1: 遗物三选一; choice_type=2: 服装三选一
    if choice_type == 2:
        cids = [int(c["CostumeId"]) for c in gamedata.playable_costumes()[:40]]
        picked = random.sample(cids, min(count, len(cids))) if cids else [101]
        return {"Type": 2, "Id": picked}
    rids = gamedata.rl_relic_ids()
    picked = random.sample(rids, min(count, len(rids))) if rids else [1]
    return {"Type": 1, "Id": picked}


def _build_rl_shop(shop_id: int = 1) -> dict:
    sr = gamedata.rl_shop_row(shop_id) or {}
    cnt = max(3, min(6, int(sr.get("SellRelicCount") or 5)))
    rids = gamedata.rl_relic_ids()
    picks = random.sample(rids, min(cnt, len(rids))) if rids else [1]
    items: list[dict] = []
    for rid in picks:
        rr = gamedata.rl_relic_row(rid) or {}
        items.append({
            "Type": 1,
            "Id": int(rid),
            "Price": int(rr.get("RelicPrice") or 100),
            "SoldOut": 0,
        })
    return {"ItemInfo": items, "ReRollPrice": int(sr.get("RerollPrice") or 100)}


def _current_room_obj(st: dict) -> dict:
    fn = int((st.get("state_info") or {}).get("Floor") or 1)
    rn = int((st.get("state_info") or {}).get("Room") or 1)
    for fl in (st.get("floors") or []):
        if int(fl.get("Number") or 0) == fn:
            for rm in (fl.get("RoomInfo") or []):
                if int(rm.get("Number") or 0) == rn:
                    return rm
    return {"Number": rn, "GroupId": 11, "Id": 1, "IsClear": 1}


def rl_info(account_id: int) -> dict:
    st = _load_rl(account_id)
    obs = int(st.get("obsidian") or 0)
    return {
        "StateInfo": dict(st["state_info"]),
        "Level": int(st["level"]),
        "FloorInfo": list(st["floors"]),
        "DeckInfo": list(st["deck"] or roster_repo.list_deck(account_id, "battle")),
        "CharInfo": list(st["chars"] or roster_repo.list_chars(account_id)),
        "CostumeInfo": list(st["costumes"] or roster_repo.list_costumes(account_id)),
        "RelicInfo": list(st["relics"]),
        "ChoiceInfo": dict(st["choice"]),
        "ReRoll": int(st["reroll"]),
        "GroupId": int(st["group_id"]),
        "Id": int(st["event_id"]),
        "GrowthInfo": list(st["growth"]),
        "EventInfo": dict(st["event"]),
        "ShopInfo": dict(st["shop"]),
        "BattleLevel": int(st["battle_level"]),
        "MaxTryLevel": int(st["max_try_level"]),
        "Obsidian": obs,
        "RogueLikeGold": int(st["gold"]),
        "Season": int(st["season"]),
        "RegularSeason": int(st["regular_season"]),
        "SeasonReward": bool(st["season_reward"]),
        "MaxRewardLevel": int(st["max_reward_level"]),
        "HighestCrystalDamage": int(st["highest_crystal_damage"]),
    }


def rl_enter(account_id: int, level: int) -> dict:
    lv = max(1, int(level or 1))
    lrow = gamedata.rl_level_row(lv) or {}
    with UnitOfWork(account_id):
        st = _load_rl(account_id)
        st["active"] = True
        st["level"] = lv
        st["battle_level"] = lv
        st["max_try_level"] = max(int(st.get("max_try_level") or 1), lv)
        st["gold"] = int(lrow.get("StartGold") or 500)
        st["reroll"] = 3
        st["floors"] = _build_rl_floors(lv)
        st["state_info"] = {"Floor": 1, "Room": 0, "State": 1}
        st["choice"] = _pick_rl_choices(1, 3)
        st["relics"] = []
        st["shop"] = _build_rl_shop(1)
        st["event"] = {"GroupId": 0, "Id": 0}
        st["chars"] = roster_repo.list_chars(account_id)
        st["costumes"] = roster_repo.list_costumes(account_id)
        st["deck"] = roster_repo.list_deck(account_id, "battle")
        repo.save_section(account_id, SEC_ROGUELIKE, st)
    return {
        "FloorInfo": list(st["floors"]),
        "ChoiceInfo": dict(st["choice"]),
        "StateInfo": dict(st["state_info"]),
        "RogueLikeGold": int(st["gold"]),
        "ReRoll": int(st["reroll"]),
    }


def rl_room_enter(account_id: int, room_number: int) -> dict:
    rn = max(1, int(room_number or 1))
    with UnitOfWork(account_id):
        st = _load_rl(account_id)
        if not st.get("floors"):
            st["floors"] = _build_rl_floors(int(st.get("level") or 1))
        si = st.setdefault("state_info", {"Floor": 1, "Room": 1, "State": 1})
        if int(si.get("Floor") or 0) <= 0:
            si["Floor"] = 1
        si["Room"] = rn
        si["State"] = 2

        rm = _current_room_obj(st)
        rm["IsClear"] = 1
        rm_rows = gamedata.rl_room_rows(int(rm.get("GroupId") or 11))
        rm_cfg = next((x for x in rm_rows if int(x.get("Id") or 0) == int(rm.get("Id") or 0)), {})
        rtype = int(rm_cfg.get("Type") or 1)
        if rtype == 5 or int(rm_cfg.get("ShopTableId") or 0) > 0:
            st["shop"] = _build_rl_shop(int(rm_cfg.get("ShopTableId") or 1))
        elif rtype == 4 or int(rm_cfg.get("EventChoiceId") or 0) > 0:
            egid = int(rm_cfg.get("EventChoiceId") or 23)
            ev = gamedata.rl_event_first_in_group(egid) or {"GroupId": egid, "Id": 1}
            st["event"] = {"GroupId": int(ev.get("GroupId") or egid), "Id": int(ev.get("Id") or 1)}
        else:
            st["choice"] = _pick_rl_choices(1, 3)

        st["gold"] = int(st.get("gold") or 0) + int(rm_cfg.get("BattleRewardPoint") or 200)
        repo.save_section(account_id, SEC_ROGUELIKE, st)
        return {
            "StateInfo": dict(si),
            "ChoiceInfo": dict(st["choice"]),
            "EventInfo": dict(st["event"]),
            "ShopInfo": dict(st["shop"]),
            "BattleLevel": int(st.get("battle_level") or 1),
            "RogueLikeGold": int(st.get("gold") or 0),
            "ClearFloor": int(si.get("Floor") or 1),
            "ClearRoomInfo": dict(rm),
        }


def rl_move_floor(account_id: int, floor: int = 0, number: int = 0) -> dict:
    with UnitOfWork(account_id):
        st = _load_rl(account_id)
        si = st.setdefault("state_info", {"Floor": 1, "Room": 0, "State": 1})
        next_fl = int(floor or 0) or (int(si.get("Floor") or 1) + 1)
        si["Floor"] = next_fl
        si["Room"] = int(number or 1)
        si["State"] = 1
        rm = _current_room_obj(st)
        repo.save_section(account_id, SEC_ROGUELIKE, st)
        return {
            "StateInfo": dict(si),
            "ClearFloor": next_fl,
            "ClearRoomInfo": dict(rm),
        }


def rl_select_reward(account_id: int, rtype: int, number: int, rid: int) -> dict:
    with UnitOfWork(account_id):
        st = _load_rl(account_id)
        si = st.setdefault("state_info", {"Floor": 1, "Room": 1, "State": 1})
        rm = _current_room_obj(st)
        target_id = int(rid or 0)
        if not target_id:
            ids = list((st.get("choice") or {}).get("Id") or [])
            idx = max(0, int(number or 1) - 1)
            target_id = int(ids[idx]) if idx < len(ids) else (int(ids[0]) if ids else 1)

        relics = list(st.get("relics") or [])
        new_relic: dict = {}
        if int(rtype or 1) == 1 and target_id > 0:
            new_relic = {"InvenIndex": account_repo.next_inven_index(account_id), "Id": target_id}
            relics.append(new_relic)
            st["relics"] = relics
        rm["IsClear"] = 1
        si["State"] = 1
        repo.save_section(account_id, SEC_ROGUELIKE, st)
        return {
            "StateInfo": dict(si),
            "ChoiceInfo": dict(st.get("choice") or {"Type": 0, "Id": []}),
            "CharInfo": list(st.get("chars") or []),
            "CostumeInfo": {},
            "RelicInfo": new_relic,
            "ClearFloor": int(si.get("Floor") or 1),
            "ClearRoomInfo": dict(rm),
            "RogueLikeGold": int(st.get("gold") or 0),
            "ReRoll": int(st.get("reroll") or 0),
            "DeckInfo": list(st.get("deck") or []),
        }


def rl_reward_reroll(account_id: int) -> dict:
    with UnitOfWork(account_id):
        st = _load_rl(account_id)
        st["reroll"] = max(0, int(st.get("reroll") or 1) - 1)
        st["choice"] = _pick_rl_choices(int((st.get("choice") or {}).get("Type") or 1), 3)
        repo.save_section(account_id, SEC_ROGUELIKE, st)
        return {"Count": int(st["reroll"]), "ChoiceInfo": dict(st["choice"])}


def rl_event_action(account_id: int, choice_id: int = 1) -> dict:
    _ = int(choice_id or 1)
    with UnitOfWork(account_id):
        st = _load_rl(account_id)
        si = st.setdefault("state_info", {"Floor": 1, "Room": 1, "State": 1})
        rm = _current_room_obj(st)
        rm["IsClear"] = 1
        si["State"] = 1
        st["gold"] = int(st.get("gold") or 0) + 150
        repo.save_section(account_id, SEC_ROGUELIKE, st)
        return {
            "StateInfo": dict(si),
            "EventResult": 1,
            "ClearFloor": int(si.get("Floor") or 1),
            "EventRewardInfo": {},
            "ClearRoomInfo": dict(rm),
            "ReRoll": int(st.get("reroll") or 0),
            "DeckInfo": list(st.get("deck") or []),
        }


def rl_shop_buy(account_id: int, rtype: int, rid: int) -> dict:
    _ = int(rtype or 1)
    target = int(rid or 0)
    with UnitOfWork(account_id):
        st = _load_rl(account_id)
        shop = st.setdefault("shop", _build_rl_shop(1))
        gold = int(st.get("gold") or 0)
        relics = list(st.get("relics") or [])
        bought_relic: dict = {}
        used = 0
        for it in (shop.get("ItemInfo") or []):
            if int(it.get("Id") or 0) == target and not int(it.get("SoldOut") or 0):
                price = int(it.get("Price") or 0)
                if gold >= price:
                    gold -= price
                    used = price
                    it["SoldOut"] = 1
                    bought_relic = {"InvenIndex": account_repo.next_inven_index(account_id), "Id": target}
                    relics.append(bought_relic)
                break
        st["gold"] = gold
        st["relics"] = relics
        repo.save_section(account_id, SEC_ROGUELIKE, st)
        return {
            "CharInfo": list(st.get("chars") or []),
            "CostumeInfo": {},
            "RelicInfo": bought_relic,
            "UsedGold": used,
            "ReRoll": int(st.get("reroll") or 0),
            "DeckInfo": list(st.get("deck") or []),
        }


def rl_shop_reroll(account_id: int) -> dict:
    with UnitOfWork(account_id):
        st = _load_rl(account_id)
        shop = st.setdefault("shop", _build_rl_shop(1))
        price = int(shop.get("ReRollPrice") or 100)
        gold = int(st.get("gold") or 0)
        used = min(gold, price) if gold >= price else 0
        if gold >= price:
            st["gold"] = gold - price
            st["shop"] = _build_rl_shop(1)
            repo.save_section(account_id, SEC_ROGUELIKE, st)
        return {"ShopInfo": dict(st["shop"]), "UsedGold": used}


def rl_shop_exit(account_id: int) -> dict:
    with UnitOfWork(account_id):
        st = _load_rl(account_id)
        si = st.setdefault("state_info", {"Floor": 1, "Room": 1, "State": 1})
        rm = _current_room_obj(st)
        rm["IsClear"] = 1
        si["State"] = 1
        repo.save_section(account_id, SEC_ROGUELIKE, st)
        return {
            "StateInfo": dict(si),
            "ClearFloor": int(si.get("Floor") or 1),
            "ClearRoomInfo": dict(rm),
        }


def rl_relic_mix(account_id: int, invens: list[int]) -> dict:
    inven_set = {int(x) for x in (invens or []) if int(x) > 0}
    with UnitOfWork(account_id):
        st = _load_rl(account_id)
        relics = list(st.get("relics") or [])
        picked = [r for r in relics if int(r.get("InvenIndex") or 0) in inven_set]
        if len(picked) >= 2:
            m1, m2 = int(picked[0]["Id"]), int(picked[1]["Id"])
            res_id = gamedata.rl_relic_mix_result(m1, m2)
            if not res_id:
                all_ids = gamedata.rl_relic_ids()
                res_id = random.choice(all_ids) if all_ids else m1
            new_relic = {"InvenIndex": account_repo.next_inven_index(account_id), "Id": int(res_id)}
            relics = [r for r in relics if int(r.get("InvenIndex") or 0) not in inven_set]
            relics.append(new_relic)
            st["relics"] = relics
            repo.save_section(account_id, SEC_ROGUELIKE, st)
            return {
                "AddRelicInfo": [new_relic],
                "RemoveRelicInfo": picked,
                "ReRoll": int(st.get("reroll") or 0),
                "DeckInfo": list(st.get("deck") or []),
            }
        return {"AddRelicInfo": [], "RemoveRelicInfo": [], "ReRoll": int(st.get("reroll") or 0), "DeckInfo": list(st.get("deck") or [])}


def rl_growth(account_id: int, growth_infos) -> dict:
    items = [growth_infos] if isinstance(growth_infos, dict) else list(growth_infos or [])
    with UnitOfWork(account_id):
        st = _load_rl(account_id)
        obs = int(st.get("obsidian") or 0)
        by_type = {int(g.get("Type") or 0): dict(g) for g in (st.get("growth") or []) if int(g.get("Type") or 0) > 0}
        max_lv = int(st.get("max_try_level") or 1)
        for req_g in items:
            if not isinstance(req_g, dict):
                continue
            gt = int(req_g.get("Type") or 0)
            target_lv = int(req_g.get("Level") or 0)
            if gt <= 0 or target_lv <= 0:
                continue
            cur_lv = int((by_type.get(gt) or {}).get("Level") or 0)
            if target_lv > cur_lv:
                row = gamedata.rl_growth_row(gt, target_lv) or {}
                cost = int(row.get("PriceCount") or 100)
                if obs >= cost:
                    obs -= cost
                    by_type[gt] = {"Type": gt, "Level": target_lv}
                    max_lv = max(max_lv, target_lv)
        st["growth"] = [by_type[k] for k in sorted(by_type)]
        st["obsidian"] = obs
        repo.save_section(account_id, SEC_ROGUELIKE, st)
        return {"Level": max_lv, "Obsidian": obs}


def _build_rl_score(account_id: int, st: dict, score_val: int, obs_gain: int) -> dict:
    _ = (account_id, obs_gain)
    obs = int(st.get("obsidian") or 0)
    return {
        "ScoreItemInfo": [],
        "TotalScore": int(score_val),
        "Obsidian": obs,
        "AllUserTotalScore": int(score_val),
        "MaxTryLevel": int(st.get("max_try_level") or 1),
        "MaxRewardLevel": int(st.get("max_reward_level") or 1),
        "CrystalDamage": int(st.get("highest_crystal_damage") or 0),
    }


def rl_quick_battle(account_id: int, level: int, clear_count: int = 1) -> dict:
    lv = max(1, int(level or 1))
    cnt = max(1, int(clear_count or 1))
    lrow = gamedata.rl_level_row(lv) or {}
    unit_score = int(lrow.get("QuickBattleScore") or 2000)
    obs_gain = 150 * cnt
    with UnitOfWork(account_id):
        economy.grant_rewards(account_id, [{"Type": 36, "Id": 0, "Count": obs_gain}], source=f"rl_quick lv={lv} x{cnt}")
        st = _load_rl(account_id)
        st["max_try_level"] = max(int(st.get("max_try_level") or 1), lv)
        st["max_reward_level"] = max(int(st.get("max_reward_level") or 1), lv)
        st["obsidian"] = int(st.get("obsidian") or 0) + obs_gain
        repo.save_section(account_id, SEC_ROGUELIKE, st)
        return {"ScoreInfo": _build_rl_score(account_id, st, unit_score * cnt, obs_gain)}


def rl_give_up(account_id: int) -> dict:
    with UnitOfWork(account_id):
        st = _load_rl(account_id)
        fl = max(1, int((st.get("state_info") or {}).get("Floor") or 1))
        obs_gain = fl * 50
        economy.grant_rewards(account_id, [{"Type": 36, "Id": 0, "Count": obs_gain}], source=f"rl_giveup floor={fl}")
        st["active"] = False
        st["state_info"] = {"Floor": 0, "Room": 0, "State": 0}
        st["floors"] = []
        st["obsidian"] = int(st.get("obsidian") or 0) + obs_gain
        repo.save_section(account_id, SEC_ROGUELIKE, st)
        return {"ScoreInfo": _build_rl_score(account_id, st, fl * 1000, obs_gain)}


def rl_season_reward(account_id: int) -> dict:
    with UnitOfWork(account_id):
        st = _load_rl(account_id)
        if st.get("season_reward"):
            return {"Rank": 1, "RewardInfoBundle": economy.empty_bundle()}
        st["season_reward"] = True
        repo.save_section(account_id, SEC_ROGUELIKE, st)
        rw_rows = gamedata.rl_reward_rows()
        entries: list[dict] = []
        if rw_rows:
            r = rw_rows[0]
            entries = gamedata.normalize_reward_entries(r.get("RewardType"), r.get("RewardId"), r.get("RewardCount"))
        if not entries:
            entries = [{"Type": 3, "Id": 0, "Count": 300}]
        return {"Rank": 1, "RewardInfoBundle": economy.grant_rewards(account_id, entries, source="rl_season_reward")}


# ------------------------------------------------------------------ 魔兽追踪者（MonsterHunt）
def _mh_state(account_id: int) -> dict:
    st = _load_dict(account_id, SEC_MONSTER_HUNT)
    if st.get("user"):
        return st
    tpl = copy.deepcopy(templates.obj("MonsterHuntUserInfo") or {}).get("MonsterHuntUserInfo") or {}
    st = {
        "user": {
            "Season": int(tpl.get("Season") or 85),
            "MonsterHuntId": int(tpl.get("MonsterHuntId") or 79),
            "Level": max(1, int(tpl.get("Level") or 1)),
            "StartHp": int(tpl.get("StartHp") or 1000000),
            "HighestFirstTurnDamage": int(tpl.get("HighestFirstTurnDamage") or 0),
            "HighestHp": int(tpl.get("HighestHp") or 0),
            "HighestHpDate": int(tpl.get("HighestHpDate") or 0),
            "CurrentLevelHighestDamage": int(tpl.get("CurrentLevelHighestDamage") or 0),
            "DailyHighestDamage": int(tpl.get("DailyHighestDamage") or 0),
            "SeasonReward": bool(tpl.get("SeasonReward", False)),
            "DailyRewardLevel": int(tpl.get("DailyRewardLevel") or 0),
            "DailyRewardDate": int(tpl.get("DailyRewardDate") or 0),
        }
    }
    return st


def mh_schedule_info(account_id: int) -> dict:
    _ = account_id
    tpl = copy.deepcopy(templates.obj("MonsterHuntScheduleInfo") or {})
    now = _now_ms()
    future = now + 30 * 86400 * 1000
    scheds = list(tpl.get("MonsterHuntScheduleInfo") or [])
    for s in scheds:
        si = s.get("SeasonInfo")
        if isinstance(si, dict):
            if int(si.get("EndTime") or 0) <= now:
                si["EndTime"] = future
            if int(si.get("StartTime") or 0) <= 0:
                si["StartTime"] = now
        if int(s.get("CalculateEndDate") or 0) <= now:
            s["CalculateEndDate"] = future + 86400 * 1000
    return {
        "MonsterHuntScheduleInfo": scheds,
        "StartRegularSeason": int(tpl.get("StartRegularSeason") or 1),
        "SeasonHistory": list(tpl.get("SeasonHistory") or []),
    }


def mh_user_info(account_id: int) -> dict:
    st = _mh_state(account_id)
    return {"MonsterHuntUserInfo": dict(st["user"]), "Rank": 1, "RankTopPercent": 1.0}


def mh_quick_battle(account_id: int) -> dict:
    with UnitOfWork(account_id):
        st = _mh_state(account_id)
        u = st["user"]
        lv = max(1, int(u.get("Level") or 1))
        mhid = int(u.get("MonsterHuntId") or 79)
        rr = gamedata.monster_hunt_reward_row(9999, lv) or gamedata.monster_hunt_reward_row(mhid, lv) or {}
        main_rw = gamedata.normalize_reward_entries(rr.get("RewardType"), rr.get("RewardId"), rr.get("RewardCount"))
        if not main_rw:
            main_rw = [{"Type": 8, "Id": 1000, "Count": 1}]
        daily_rw = gamedata.normalize_reward_entries(rr.get("DailyRewardType"), rr.get("DailyRewardId"), rr.get("DailyRewardCount"))
        u["DailyRewardLevel"] = lv
        u["DailyRewardDate"] = _now_ms()
        u["Level"] = min(20, lv + 1)
        repo.save_section(account_id, SEC_MONSTER_HUNT, st)
        b1 = economy.grant_rewards(account_id, main_rw, source=f"mh_quick lv={lv}")
        b2 = economy.grant_rewards(account_id, daily_rw, source=f"mh_daily lv={lv}") if daily_rw else economy.empty_bundle()
        from . import mission_tracker
        mission_tracker.safe_record(account_id, 46, 1)
        mission_tracker.safe_record(account_id, 230, 1)
        mission_tracker.safe_record(account_id, 240, 1)
        return {
            "MonsterHuntUserInfo": dict(u),
            "MonsterHuntRewardBundle": b1,
            "MonsterHuntDailyRewardBundle": b2,
            "Rank": 1,
            "RankTopPercent": 1.0,
        }


def mh_season_reward(account_id: int) -> dict:
    with UnitOfWork(account_id):
        st = _mh_state(account_id)
        u = st["user"]
        mhid = int(u.get("MonsterHuntId") or 79)
        if not u.get("SeasonReward"):
            u["SeasonReward"] = True
            repo.save_section(account_id, SEC_MONSTER_HUNT, st)
            rk = gamedata.monster_hunt_rank_row(1, 1) or {}
            rw = gamedata.normalize_reward_entries(rk.get("SeasonRewardType"), rk.get("SeasonRewardId"), rk.get("SeasonRewardCount"))
            if not rw:
                rw = [{"Type": 8, "Id": 1000, "Count": 5}]
            bundle = economy.grant_rewards(account_id, rw, source=f"mh_season mhid={mhid}")
        else:
            bundle = economy.empty_bundle()
        return {
            "Rank": 1,
            "Score": float(max(100000, int(u.get("DailyHighestDamage") or 100000))),
            "MonsterHuntId": mhid,
            "RewardInfoBundle": bundle,
            "RankTopPercent": 1.0,
        }


def mh_preset_use(account_id: int, slot: int) -> dict:
    presets = repo.get_section(account_id, "crud:monster_hunt_preset") or {}
    p = presets.get(str(int(slot or 1))) if isinstance(presets, dict) else None
    deck = list((p or {}).get("DeckInfo") or [])
    if deck:
        cur = dict(repo.get_section(account_id, "crud:monster_hunt_deck") or {})
        cur["DeckInfo"] = deck
        with UnitOfWork(account_id):
            repo.save_section(account_id, "crud:monster_hunt_deck", cur)
    else:
        cur = repo.get_section(account_id, "crud:monster_hunt_deck") or {}
        deck = list(cur.get("DeckInfo") or [])
    return {
        "MonsterHuntDeckInfo": deck,
        "CharInfo": roster_repo.list_chars(account_id),
        "CharEquipInfo": [],
    }


def _preset_delete(account_id: int, sec: str, slots_arg) -> None:
    targets = slots_arg if isinstance(slots_arg, list) else [slots_arg]
    with UnitOfWork(account_id):
        cur = dict(repo.get_section(account_id, sec) or {})
        changed = False
        for s in targets:
            k = str(int(s or 0))
            if k in cur:
                cur.pop(k, None)
                changed = True
        if changed:
            repo.save_section(account_id, sec, cur)


def _preset_info_change(account_id: int, sec: str, slot: int, name: str, rid: int, color: int) -> None:
    sl = str(int(slot or 1))
    with UnitOfWork(account_id):
        cur = dict(repo.get_section(account_id, sec) or {})
        row = dict(cur.get(sl) or {"Slot": int(sl)})
        if name:
            row["PresetName"] = str(name)
        if rid:
            row["PresetResourceId"] = int(rid)
        if color:
            row["PresetResourceColor"] = int(color)
        cur[sl] = row
        repo.save_section(account_id, sec, cur)


# ------------------------------------------------------------------ 末日之书（TotalWar）
def _tw_state(account_id: int) -> dict:
    st = _load_dict(account_id, SEC_TOTAL_WAR)
    st.setdefault("score_info", [])
    st.setdefault("top_score", 0)
    st.setdefault("daily_reward_claimed", False)
    return st


def tw_info(account_id: int) -> dict:
    st = _tw_state(account_id)
    return {
        "ScoreInfo": list(st["score_info"]),
        "TopPercent": 1.0,
        "TopRankerScore": int(st.get("top_score") or 0),
        "EngineType": 0,
    }


def tw_battle_start(account_id: int, req: dict) -> dict:
    from . import singleplayer_qol
    return {
        "BattleRandomSeed": random.randint(1, 999999),
        "BlueCharInfo": list(req.get("BlueCharInfo") or []),
        "RedCharInfo": list(req.get("RedCharInfo") or []),
        "BuffStatInfo": singleplayer_qol.pictorial_buff_stats(account_id),
        "EventScheduleInfo": {},
    }


def tw_battle_end(account_id: int, score_info: list[dict]) -> dict:
    with UnitOfWork(account_id):
        st = _tw_state(account_id)
        sc = list(score_info or [])
        total_dmg = sum(int(x.get("Value") or x.get("Damage") or 0) for x in sc if isinstance(x, dict))
        st["score_info"] = sc
        st["top_score"] = max(int(st.get("top_score") or 0), total_dmg)
        repo.save_section(account_id, SEC_TOTAL_WAR, st)
        from . import mission_tracker
        mission_tracker.safe_record(account_id, 280, 1)
        if int(st["top_score"]) > 0:
            mission_tracker.safe_record(account_id, 281, sub_type=int(st["top_score"]), match_gte_sub=True, set_value=1)
        return {"ScoreInfo": sc, "TopPercent": 1.0}


def tw_reward_state(account_id: int) -> dict:
    st = _tw_state(account_id)
    return {"IsObtainableDailyReward": int(st.get("top_score") or 0) > 0 and not bool(st.get("daily_reward_claimed"))}


def tw_reward(account_id: int) -> dict:
    with UnitOfWork(account_id):
        st = _tw_state(account_id)
        if st.get("daily_reward_claimed"):
            return {"RewardInfoBundle": economy.empty_bundle()}
        row = gamedata.total_war_reward_row(int(st.get("top_score") or 0)) or {}
        entries = []
        if int(row.get("RewardType") or 0) > 0:
            entries.append({
                "Type": int(row["RewardType"]),
                "Id": int(row.get("RewardId") or 0),
                "Count": max(1, int(row.get("RewardCount") or 1)),
            })
        else:
            entries.append({"Type": 8, "Id": 3, "Count": 5})
        st["daily_reward_claimed"] = True
        repo.save_section(account_id, SEC_TOTAL_WAR, st)
        return {"RewardInfoBundle": economy.grant_rewards(account_id, entries, source="total_war_daily")}


def tw_contents_item_renew(account_id: int) -> dict:
    cur = repo.get_section(account_id, "crud:total_war_deck") or {}
    return {"DeckItemInfo": list(cur.get("ContentsItemInfo") or [])}


def tw_equip_save(account_id: int, items: list[dict]) -> None:
    with UnitOfWork(account_id):
        cur = dict(repo.get_section(account_id, "crud:total_war_deck") or {})
        cur["ContentsItemInfo"] = list(items or [])
        repo.save_section(account_id, "crud:total_war_deck", cur)
