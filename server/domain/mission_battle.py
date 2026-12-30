# -*- coding: utf-8 -*-
"""日常/周常任务与战斗结算领域服务。"""
from __future__ import annotations

import copy

import gamedata
from config import config
from store.repos import account_repo, economy_repo, mail_mission_repo, roster_repo
from store.uow import UnitOfWork
from templates import templates

from . import clock, economy, roster, world_quest

ACTIVE_BATTLE_SLOT = 1
BATTLE_RESULT_BLUE_WIN = 1


def _resolve_story_battle_deck(pack_id: int, deck_id: int, quest_level: int, battle_mode: int = 0) -> int:
    did = int(deck_id or 0)
    qlv = int(quest_level or 0)
    bm = int(battle_mode or 0)
    if bm in (0, 1) and qlv in (1, 2) and 0 < did < 100000:
        scaled = did + 100000 * qlv
        if gamedata.battle_deck_row(pack_id, scaled) is not None:
            return scaled
    return did


def update_missions(account_id: int, updates: list[dict]) -> int:
    import context
    from . import mission_tracker

    changed = 0
    existing = {
        (int(m["GroupId"]), int(m["Id"])): m
        for m in mail_mission_repo.list_missions(account_id)
    }
    with UnitOfWork(account_id):
        for u in (updates or []):
            gid = int(u.get("GroupId") or 0)
            mid = int(u.get("Id") or 0)
            val = int(u.get("Value") or 0)
            eid = int(u.get("EventId") or 0)
            if not gid and not mid:
                continue
            row = gamedata.mission_row(gid, mid)
            gt = int((row or {}).get("GroupType") or 0)
            if gt == 2 and eid <= 0:
                eid = mission_tracker.resolve_event_id_for_group(account_id, gid)
            cur = existing.get((gid, mid))
            if cur and bool(cur.get("IsComplete")):
                continue
            new_val = max(int((cur or {}).get("Value") or 0), val)
            mail_mission_repo.upsert_mission(account_id, gid, mid, new_val, group_type=gt, event_id=eid)
            existing[(gid, mid)] = {
                "GroupId": gid, "Id": mid, "GroupType": gt, "EventId": eid,
                "Value": new_val, "IsComplete": False,
            }
            if gt == 2:
                context.push_event_mission_notify(eid, gid, mid, new_val)
            else:
                context.push_mission_notify(gid, mid, new_val)
            changed += 1
    if changed:
        print(f"[MissionUpdate] account={account_id} 更新 {changed} 条任务进度")
    return changed


def battle_enter(account_id: int, req_data: dict) -> dict:
    tpl = templates.obj("BattleEnter")
    obj = copy.deepcopy(tpl) if isinstance(tpl, dict) else {}
    pack_id = world_quest.current_pack(account_id)
    deck_id = int(req_data.get("BattleDeck") or 0)
    monster_id = int(req_data.get("MonsterId") or 0)
    bmode = int(req_data.get("BattleMode") or 0)
    story_lv = world_quest.active_story_quest_level(account_id, pack_id) if bmode in (0, 1) else 0
    phase_group_id = gamedata.field_monster_phase_group_id(pack_id, monster_id) if monster_id else 0
    phase_index = 0
    phase_id = 0
    if phase_group_id > 0:
        phases = gamedata.phase_battle_rows(pack_id, phase_group_id)
        if phases:
            if not deck_id:
                deck_id = int(phases[0].get("BattleDeckTableId") or 0)
            phase_id = int(phases[0].get("Id") or 1)
            base_deck = (deck_id % 100000) if deck_id >= 100000 else deck_id
            for idx, pr in enumerate(phases):
                p_did = int(pr.get("BattleDeckTableId") or 0)
                if p_did == deck_id or p_did == base_deck:
                    phase_index = idx
                    phase_id = int(pr.get("Id") or 1)
                    break
    if not deck_id and monster_id:
        deck_id = gamedata.field_monster_deck_id(pack_id, monster_id)
    if phase_group_id <= 0 and deck_id > 0:
        base_deck = (deck_id % 100000) if deck_id >= 100000 else deck_id
        pg, pid = gamedata.phase_group_for_deck(pack_id, deck_id)
        if pg <= 0 and base_deck != deck_id:
            pg, pid = gamedata.phase_group_for_deck(pack_id, base_deck)
        if pg > 0:
            phase_group_id = pg
            phases = gamedata.phase_battle_rows(pack_id, phase_group_id)
            phase_id = pid
            for idx, pr in enumerate(phases):
                if int(pr.get("Id") or 0) == pid:
                    phase_index = idx
                    break
    deck_id = _resolve_story_battle_deck(pack_id, deck_id, story_lv, bmode)
    if deck_id:
        obj["BattleDeck"] = deck_id
    obj["EngineType"] = 0
    obj.setdefault("EventScheduleInfo", {})
    from . import singleplayer_qol
    obj["BuffStatInfo"] = singleplayer_qol.pictorial_buff_stats(account_id)
    saved_deck = int(deck_id or obj.get("BattleDeck") or 1)
    with UnitOfWork(account_id):
        mail_mission_repo.save_battle(account_id, ACTIVE_BATTLE_SLOT, 1, {
            "BattleDeck": saved_deck,
            "InitialBattleDeck": saved_deck,
            "MonsterId": monster_id,
            "GroupId": int(req_data.get("GroupId") or 0),
            "BattleMode": bmode,
            "QuestLevel": story_lv,
            "PackId": pack_id,
            "PhaseGroupId": phase_group_id,
            "PhaseIndex": phase_index,
            "PhaseId": phase_id,
            "TurnCount": 0,
        })
    return obj


def battle_start(account_id: int, req_data: dict | None = None) -> dict:
    seed = int(config.get("battle.random_seed", 123456789))
    if isinstance(req_data, dict) and (req_data.get("BlueCharInfo") or req_data.get("BattleIndex")):
        saved = mail_mission_repo.get_battle(account_id) or {}
        payload = dict(saved.get("payload") or {})
        if req_data.get("BattleIndex"):
            p_pack = int(payload.get("PackId") or 0) or world_quest.current_pack(account_id)
            payload["BattleDeck"] = _resolve_story_battle_deck(
                p_pack,
                int(req_data["BattleIndex"]),
                int(payload.get("QuestLevel") or 0),
                int(payload.get("BattleMode") or 0),
            )
        blue_chars = req_data.get("BlueCharInfo")
        if isinstance(blue_chars, list) and blue_chars and not payload.get("InitialBlueCharInfo"):
            payload["InitialBlueCharInfo"] = copy.deepcopy(blue_chars)
        with UnitOfWork(account_id):
            mail_mission_repo.save_battle(account_id, ACTIVE_BATTLE_SLOT, int(saved.get("status") or 1), payload)
    return {"BattleRandomSeed": seed}


def battle_phase_change(account_id: int) -> dict:
    """多阶段战斗切换（如 Pack 22 塔纳 1阶段 -> 2阶段）。"""
    saved = mail_mission_repo.get_battle(account_id) or {}
    payload = dict(saved.get("payload") or {})
    pack_id = int(payload.get("PackId") or 0) or world_quest.current_pack(account_id)
    cur_deck = int(payload.get("BattleDeck") or 0)
    story_lv = int(payload.get("QuestLevel") or 0)
    bmode = int(payload.get("BattleMode") or 0)
    phase_group_id = int(payload.get("PhaseGroupId") or 0)
    cur_idx = int(payload.get("PhaseIndex") or 0)
    turn_count = int(payload.get("TurnCount") or 0)

    if phase_group_id <= 0 and cur_deck > 0:
        base_cur = (cur_deck % 100000) if cur_deck >= 100000 else cur_deck
        phase_group_id, _ = gamedata.phase_group_for_deck(pack_id, cur_deck)
        if phase_group_id <= 0 and base_cur != cur_deck:
            phase_group_id, _ = gamedata.phase_group_for_deck(pack_id, base_cur)
        if phase_group_id > 0:
            phases_tmp = gamedata.phase_battle_rows(pack_id, phase_group_id)
            for idx, pr in enumerate(phases_tmp):
                p_did = int(pr.get("BattleDeckTableId") or 0)
                if p_did == cur_deck or p_did == base_cur:
                    cur_idx = idx
                    break

    phases = gamedata.phase_battle_rows(pack_id, phase_group_id) if phase_group_id > 0 else []
    if phases:
        next_idx = min(cur_idx + 1, len(phases) - 1)
        next_phase = phases[next_idx]
        next_phase_id = int(next_phase.get("Id") or (next_idx + 1))
        next_deck = int(next_phase.get("BattleDeckTableId") or cur_deck or 1)
    else:
        next_idx = cur_idx
        next_phase_id = int(payload.get("PhaseId") or 1)
        next_deck = cur_deck
    next_deck = _resolve_story_battle_deck(pack_id, next_deck, story_lv, bmode)

    payload.update({
        "PackId": pack_id,
        "BattleDeck": next_deck,
        "PhaseGroupId": phase_group_id,
        "PhaseIndex": next_idx,
        "PhaseId": next_phase_id,
        "TurnCount": turn_count,
    })
    with UnitOfWork(account_id):
        mail_mission_repo.save_battle(account_id, ACTIVE_BATTLE_SLOT, 1, payload)

    print(f"[BattlePhaseChange] account={account_id} pack={pack_id} group={phase_group_id} "
          f"phaseId={next_phase_id} deck={next_deck}")
    return {
        "CurrentPhaseGroupId": phase_group_id,
        "CurrentPhaseId": next_phase_id,
        "BattleResult": "",
        "BlueTeamSkillBubbleCount": 0,
        "TurnCount": turn_count,
        "IsBattleVerifyOn": False,
        "BattleIndex": next_deck,
    }


def battle_retry(account_id: int, req_data: dict | None = None) -> dict:
    """战斗重开：阶段战回退到 1 阶段初始编队，返回 BattleIndex 与初始队伍状态。"""
    saved = mail_mission_repo.get_battle(account_id) or {}
    payload = dict(saved.get("payload") or {})
    pack_id = int(payload.get("PackId") or 0) or world_quest.current_pack(account_id)
    req_deck = int((req_data or {}).get("BattleIndex") or 0)
    phase_group_id = int(payload.get("PhaseGroupId") or 0)
    init_deck = int(payload.get("InitialBattleDeck") or payload.get("BattleDeck") or req_deck or 0)
    phases = gamedata.phase_battle_rows(pack_id, phase_group_id) if phase_group_id > 0 else []
    if phases:
        target_deck = int(phases[0].get("BattleDeckTableId") or init_deck)
        payload["PhaseIndex"] = 0
        payload["PhaseId"] = int(phases[0].get("Id") or 1)
    else:
        target_deck = init_deck
    target_deck = _resolve_story_battle_deck(
        pack_id,
        target_deck,
        int(payload.get("QuestLevel") or 0),
        int(payload.get("BattleMode") or 0),
    )
    payload["BattleDeck"] = target_deck
    payload["TurnCount"] = 0
    with UnitOfWork(account_id):
        mail_mission_repo.save_battle(account_id, ACTIVE_BATTLE_SLOT, 1, payload)
    from . import endgame
    mh = endgame.mh_user_info(account_id).get("MonsterHuntUserInfo") or {}
    blue_chars = list(payload.get("InitialBlueCharInfo") or [])
    return {
        "BattleIndex": target_deck,
        "BlueCharInfo": blue_chars,
        "MonsterHuntUserInfo": mh,
    }


def battle_retry_previous_turn(account_id: int, req_data: dict | None = None) -> dict:
    from . import endgame
    saved = mail_mission_repo.get_battle(account_id) or {}
    payload = dict(saved.get("payload") or {})
    cur_deck = int(payload.get("BattleDeck") or (req_data or {}).get("BattleIndex") or 0)
    turn_count = int(payload.get("TurnCount") or 0)
    mh = endgame.mh_user_info(account_id).get("MonsterHuntUserInfo") or {}
    return {
        "BattleIndex": cur_deck,
        "TurnCount": turn_count,
        "BattleResult": "",
        "BlueTeamSkillBubbleCount": 0,
        "RedTeamSkillBubbleCount": 0,
        "MonsterHuntUserInfo": mh,
    }


def battle_give_up(account_id: int) -> dict:
    import projectors
    from store import repo
    from . import endgame
    saved = mail_mission_repo.get_battle(account_id) or {}
    payload = dict(saved.get("payload") or {})
    with UnitOfWork(account_id):
        mail_mission_repo.save_battle(account_id, ACTIVE_BATTLE_SLOT, 2, payload)
        repo.save_section(account_id, "battle:active", {})
    mh = endgame.mh_user_info(account_id).get("MonsterHuntUserInfo") or {}
    return {
        "UserInfo": projectors._user_db_info(account_id),
        "MonsterHuntUserInfo": mh,
    }


def _record_battle_unique_chars(
    account_id: int,
    char_entries: list[dict] | None,
    *,
    delta: int = 1,
) -> None:
    """推进 CT=19（携带指定角色参与战斗），优先取请求/开战快照角色，缺省回退至当前战斗编队。"""
    from . import mission_tracker

    seen_uids: set[int] = set()
    entries = list(char_entries) if isinstance(char_entries, list) and char_entries else []
    if entries:
        for bc in entries:
            if not isinstance(bc, dict):
                continue
            cid = int(bc.get("Id") or 0)
            if cid <= 0:
                inven = int(bc.get("UniqueIndex") or bc.get("InvenIndex") or bc.get("CharInvenIndex") or 0)
                if inven > 0:
                    ch = roster_repo.get_char(account_id, inven)
                    cid = int((ch or {}).get("Id") or 0)
            uid = gamedata.unique_char_id(cid) if cid > 0 else 0
            if uid > 0:
                seen_uids.add(uid)
    if not seen_uids:
        for slot in roster_repo.list_deck(account_id, "battle"):
            inven = int(slot.get("CharInvenIndex") or 0)
            if inven <= 0:
                continue
            ch = roster_repo.get_char(account_id, inven)
            cid = int((ch or {}).get("Id") or 0)
            uid = gamedata.unique_char_id(cid) if cid > 0 else 0
            if uid > 0:
                seen_uids.add(uid)
    step = max(1, int(delta or 1))
    for uid in sorted(seen_uids):
        mission_tracker.safe_record(account_id, 19, step, sub_type=uid)


def battle_end(account_id: int, req_data: dict) -> dict:
    saved = mail_mission_repo.get_battle(account_id)
    saved_payload = (saved or {}).get("payload") or {}
    pack_id = int(req_data.get("PackId") or 0) or int(saved_payload.get("PackId") or 0) or world_quest.current_pack(account_id)
    deck_id = int(saved_payload.get("BattleDeck") or 0)
    monster_id = int(saved_payload.get("MonsterId") or 0)
    if not deck_id and monster_id:
        deck_id = gamedata.field_monster_deck_id(pack_id, monster_id)
    result = int(req_data.get("BattleResult") or BATTLE_RESULT_BLUE_WIN)
    chars = req_data.get("CharInfo")

    reward_bundle = economy.empty_bundle()
    exp_gain = 0
    updated_monsters: list[dict] = []
    bmode = int(saved_payload.get("BattleMode") or 0)
    with UnitOfWork(account_id):
        if isinstance(chars, list) and chars:
            roster.update_chars_hp(account_id, chars)
        if result == BATTLE_RESULT_BLUE_WIN and deck_id > 0:
            entries, exp_gain = gamedata.battle_deck_rewards(pack_id, deck_id)
            if entries:
                reward_bundle = economy.grant_rewards(account_id, entries, source=f"battle pack{pack_id}/deck{deck_id}")
            if exp_gain > 0:
                prof = account_repo.get_profile(account_id)
                prof["exp"] = int(prof.get("exp") or 0) + exp_gain
                account_repo.upsert_profile(account_id, prof)
        if result == BATTLE_RESULT_BLUE_WIN and monster_id > 0:
            updated_monsters = world_quest.on_monster_defeated(
                account_id, pack_id, monster_id, battle_mode=bmode,
            )
        if result == BATTLE_RESULT_BLUE_WIN and bmode == 5:
            prof_ap = account_repo.get_profile(account_id)
            extra_ap = dict(prof_ap.get("extra_user") or {})
            if int(extra_ap.get("FreeHuntingAp") or 0) > 0:
                extra_ap["FreeHuntingAp"] = int(extra_ap["FreeHuntingAp"]) - 1
                prof_ap["extra_user"] = extra_ap
                account_repo.upsert_profile(account_id, prof_ap)
            elif int(extra_ap.get("BonusHuntingAp") or 0) > 0:
                extra_ap["BonusHuntingAp"] = int(extra_ap["BonusHuntingAp"]) - 1
                prof_ap["extra_user"] = extra_ap
                account_repo.upsert_profile(account_id, prof_ap)
        mail_mission_repo.save_battle(account_id, ACTIVE_BATTLE_SLOT, 2, {
            "BattleResult": result,
            "PackId": pack_id,
            "BattleDeck": deck_id,
        })

    from . import mission_tracker
    if result == BATTLE_RESULT_BLUE_WIN:
        mission_tracker.safe_record(account_id, 2, 3)
        mission_tracker.safe_record(account_id, 10, 1, sub_type=pack_id)
        if pack_id == 3002 or int(saved_payload.get("MonsterId") or 0) > 0:
            mission_tracker.safe_record(account_id, 7, 1)
        if pack_id == 3002:
            mission_tracker.safe_record(account_id, 227, 1, sub_type=1)
        if bmode > 0:
            mission_tracker.safe_record(account_id, 18, 1, sub_type=bmode)
    _record_battle_unique_chars(
        account_id,
        saved_payload.get("InitialBlueCharInfo") or (chars if isinstance(chars, list) else None),
        delta=1,
    )

    out = {
        "BattleResult": result,
        "UserLevelExp": exp_gain,
        "RewardBundle": reward_bundle,
        "BonusRewardBundle": economy.empty_bundle(),
        "MonsterHuntRewardBundle": economy.empty_bundle(),
        "MonsterHuntDailyRewardBundle": economy.empty_bundle(),
    }
    if updated_monsters:
        out["MonsterInfo"] = updated_monsters
    if isinstance(chars, list) and chars:
        out["CharInfo"] = chars
    print(f"[BattleEnd] pack={pack_id} deck={deck_id} result={result} exp=+{exp_gain} "
          f"rewards={len(reward_bundle.get('ItemInfo') or [])}")
    return out


def quick_battle(account_id: int, req_data: dict) -> dict:
    deck_id = int(req_data.get("BattleIndex") or 0)
    cnt = max(1, int(req_data.get("BattleCount") or 1))
    pack_id = world_quest.current_pack(account_id)
    if deck_id <= 0:
        return {"RewardBundle": economy.empty_bundle()}
    entries, exp_one = gamedata.battle_deck_rewards(pack_id, deck_id)
    scaled = [
        {"Type": int(e["Type"]), "Id": int(e["Id"]), "Count": int(e["Count"]) * cnt}
        for e in entries if int(e.get("Count") or 0) > 0
    ]
    exp_gain = exp_one * cnt
    with UnitOfWork(account_id):
        bundle = economy.grant_rewards(account_id, scaled, source=f"quick_battle pack{pack_id}/deck{deck_id} x{cnt}") if scaled else economy.empty_bundle()
        if exp_gain > 0:
            prof = account_repo.get_profile(account_id)
            prof["exp"] = int(prof.get("exp") or 0) + exp_gain
            account_repo.upsert_profile(account_id, prof)
        from . import mission_tracker
        mission_tracker.safe_record(account_id, 2, cnt * 3)
        mission_tracker.safe_record(account_id, 7, cnt)
        mission_tracker.safe_record(account_id, 23, cnt)
        mission_tracker.safe_record(account_id, 10, cnt, sub_type=pack_id)
        _record_battle_unique_chars(account_id, None, delta=cnt)
    return {"RewardBundle": bundle}


# ------------------------------------------------------------------ Batch 3: 任务/成就/通行证/等级/派遣领奖
def _merge_entries(entries: list[dict]) -> list[dict]:
    merged: dict[tuple[int, int], int] = {}
    for e in entries:
        t = int(e.get("Type") or 0)
        i = int(e.get("Id") or 0)
        c = int(e.get("Count") or 0)
        if t in (economy.REWARD_TYPE_CHAR, economy.REWARD_TYPE_EQUIP, economy.REWARD_TYPE_COSTUME) and c <= 0:
            c = 1
        if t > 0 and c > 0:
            merged[(t, i)] = merged.get((t, i), 0) + c
    return [{"Type": t, "Id": i, "Count": c} for (t, i), c in merged.items()]


def _mission_period_tag(group_type: int) -> str:
    gt = int(group_type or 0)
    if gt == 0:
        return clock.daily_key()
    if gt == 1:
        return clock.weekly_key()
    return "PERM"


def _mission_row_group_type(gid: int, mid: int, fallback: int = 0) -> int:
    row = gamedata.mission_row(gid, mid)
    if row is not None:
        return int(row.get("GroupType") or 0)
    return int(fallback or 0)


def _is_mission_ready(m: dict) -> bool:
    gid = int(m.get("GroupId") or 0)
    mid = int(m.get("Id") or 0)
    if bool(m.get("IsComplete")):
        return True
    row = gamedata.mission_row(gid, mid)
    need = int((row or {}).get("ConditionValue") or 1)
    return int(m.get("Value") or 0) >= need


def claim_mission(account_id: int, is_all: bool, group_type: int, group_id: int, mission_id: int,
                  event_id: int = 0) -> dict:
    """领取每日/周常/活动/通行证任务奖励（MissionTable），按周期幂等、发 PassExp 并推进元任务。"""
    from . import mission_tracker, pass_service

    targets: list[tuple[int, int, int, int]] = []
    req_eid = int(event_id or 0)
    with UnitOfWork(account_id):
        db_missions = mail_mission_repo.list_missions(account_id)
        by_key = {(int(m["GroupId"]), int(m["Id"])): m for m in db_missions}
        ev_filter_groups: set[int] | None = None
        if is_all and int(group_type) == 2 and req_eid > 0 and int(group_id) <= 0:
            emg = gamedata.event_mission_group_row(req_eid) or {}
            ev_filter_groups = {int(g) for g in (emg.get("MissionGroupId") or []) if int(g or 0) > 0}
        if is_all:
            for m in db_missions:
                gid_m, mid_m = int(m["GroupId"]), int(m["Id"])
                gt_m = _mission_row_group_type(gid_m, mid_m, int(m.get("GroupType") or group_type))
                if not m.get("IsComplete") and _is_mission_ready(m):
                    if group_type < 0 or gt_m == int(group_type):
                        if ev_filter_groups is not None and gid_m not in ev_filter_groups:
                            continue
                        if group_id <= 0 or gid_m == int(group_id):
                            eid_m = req_eid or int(m.get("EventId") or 0)
                            if gt_m == 2 and eid_m <= 0:
                                eid_m = mission_tracker.resolve_event_id_for_group(account_id, gid_m)
                            targets.append((gid_m, mid_m, gt_m, eid_m))
            fr_gid = int(gamedata.friendship_default().get("EventMissionGroupId") or 41001)
            if group_id == fr_gid or (group_id <= 0 and group_type in (0, 2) and ev_filter_groups is None):
                from . import social_life as sl_dom
                seen = {(g, mid) for g, mid, _, _ in targets}
                for em in sl_dom.friendship_event_missions(account_id):
                    gid_e = int(em.get("GroupId") or 0)
                    mid_e = int(em.get("Id") or 0)
                    if em.get("IsComplete") or (gid_e, mid_e) in seen:
                        continue
                    row_e = gamedata.mission_row(gid_e, mid_e)
                    if row_e and int(em.get("Value") or 0) >= int(row_e.get("ConditionValue") or 0):
                        targets.append((gid_e, mid_e, 2, int(em.get("EventId") or 0)))
                        seen.add((gid_e, mid_e))
        elif group_id > 0 and mission_id > 0:
            gt_m = _mission_row_group_type(int(group_id), int(mission_id), int(group_type or 0))
            rec = by_key.get((int(group_id), int(mission_id)))
            if rec is not None and not _is_mission_ready(rec):
                raise ValueError(f"Mission ({group_id},{mission_id}) not completed yet")
            eid_m = req_eid or int((rec or {}).get("EventId") or 0)
            if gt_m == 2 and eid_m <= 0:
                eid_m = mission_tracker.resolve_event_id_for_group(account_id, int(group_id))
            targets.append((int(group_id), int(mission_id), gt_m, eid_m))

        entries: list[dict] = []
        for gid, mid, gt, resolved_eid in targets:
            pkey = _mission_period_tag(gt)
            # 活动/通行证任务按 EventMissionType 周期重置（1=每日, 2=每周），领奖幂等键须带同一周期
            emt = int((gamedata.event_mission_group_row(resolved_eid) or {}).get("EventMissionType") or 0) if gt == 2 else 0
            if emt in (1, 2):
                pkey = clock.daily_key() if emt == 1 else clock.weekly_key()
            once_kind = f"mission:{gid}:{pkey}" if (gt in (0, 1) or emt in (1, 2)) else f"mission:{gid}"
            mail_mission_repo.mark_mission_complete(account_id, gid, mid, gt, event_id=resolved_eid)
            row = gamedata.mission_row(gid, mid)
            if not row:
                continue
            newly_claimed = economy_repo.grant_once(account_id, once_kind, mid)
            if not newly_claimed:
                continue

            rt = int(row.get("RewardType") or 0)
            ri = int(row.get("RewardId") or 0)
            rc = int(row.get("RewardCount") or 0)
            if rt in (economy.REWARD_TYPE_CHAR, economy.REWARD_TYPE_EQUIP, economy.REWARD_TYPE_COSTUME) and rc <= 0:
                rc = 1
            if rt > 0 and rc > 0:
                entries.append({"Type": rt, "Id": ri, "Count": rc})

            # 发放通行证经验（PassTable.ExpEventMissionGroupId == resolved_eid or gid）
            pass_exp = int(row.get("PassExp") or 0)
            if pass_exp > 0:
                match_exp_gids = {x for x in (resolved_eid if gt == 2 else gid, gid) if x > 0}
                seen_pids: set[int] = set()
                for eg in match_exp_gids:
                    for prow in gamedata.pass_rows_by_exp_group(eg):
                        pid = int(prow.get("Id") or 0)
                        if pid > 0 and pid not in seen_pids:
                            seen_pids.add(pid)
                            pass_service.add_pass_exp(account_id, pid, pass_exp)

            # 推进元任务（完成每日/活动任务数）
            ct = int(row.get("ConditionType") or 0)
            if ct not in (30, 31, 1001, 1002):
                if gt == 0:
                    mission_tracker.safe_record(account_id, 30, 1, only_group_id=gid)
                    mission_tracker.safe_record(account_id, 31, 1, sub_type=gid)
                elif gt == 2:
                    mission_tracker.safe_record(account_id, 1002, 1, only_group_id=gid)
                    if resolved_eid > 0:
                        emg = gamedata.event_mission_group_row(resolved_eid) or {}
                        mg_list = [int(x) for x in (emg.get("MissionGroupId") or []) if int(x or 0) > 0]
                        if gid in mg_list:
                            day_idx = mg_list.index(gid) + 1
                            mission_tracker.safe_record(
                                account_id, 1001, 1, sub_type=day_idx, only_event_id=resolved_eid
                            )

        if entries:
            return economy.grant_rewards(account_id, _merge_entries(entries), source=f"mission x{len(entries)}")
    return economy.empty_bundle()


def claim_mission_section_reward(account_id: int, group_type: int, is_all: bool, section_id: int) -> dict:
    """领取任务活跃度阶段奖励（按 GroupType 与周期内已完成任务活跃度过滤，周期幂等）。"""
    gt = int(group_type or 0)
    if is_all:
        rows = [
            r for r in gamedata.list_mission_section_rewards()
            if int(r.get("GroupType") or 0) == gt
        ]
    else:
        one = gamedata.mission_section_reward_row(section_id)
        rows = [one] if (one and int(one.get("GroupType") or 0) == gt) else []
    if not rows:
        return economy.empty_bundle()

    pkey = _mission_period_tag(gt)
    entries: list[dict] = []
    with UnitOfWork(account_id):
        missions = mail_mission_repo.list_missions(account_id)
        activity = sum(
            1 for m in missions
            if _mission_row_group_type(int(m["GroupId"]), int(m["Id"]), int(m.get("GroupType") or 0)) == gt
            and _is_mission_ready(m)
        )
        for r in rows:
            sid = int(r.get("Id") or 0)
            need_val = int(r.get("SectionValue") or 0)
            if activity < need_val:
                continue
            rt = int(r.get("RewardType") or 0)
            ri = int(r.get("RewardId") or 0)
            rc = int(r.get("RewardCount") or 0)
            if rt in (economy.REWARD_TYPE_CHAR, economy.REWARD_TYPE_EQUIP, economy.REWARD_TYPE_COSTUME) and rc <= 0:
                rc = 1
            if sid > 0 and rt > 0 and rc > 0 and economy_repo.grant_once(account_id, f"mission_section:{gt}:{pkey}", sid):
                entries.append({"Type": rt, "Id": ri, "Count": rc})
        if entries:
            return economy.grant_rewards(account_id, _merge_entries(entries), source=f"mission_section gt={gt} {pkey} x{len(entries)}")
    return economy.empty_bundle()


def update_achievement(account_id: int, group_id: int, add_value: int) -> None:
    """累加成就进度到当前账号的 AchievementInfo 分节。"""
    from store import repo as legacy_repo
    gid = int(group_id or 0)
    delta = int(add_value or 0)
    if gid <= 0 or delta <= 0:
        return
    with UnitOfWork(account_id):
        sec = legacy_repo.get_section(account_id, "AchievementInfo") or {"AchievementInfo": []}
        rows = list(sec.get("AchievementInfo") or [])
        target = next((r for r in rows if int(r.get("GroupId") or 0) == gid), None)
        if target is None:
            rows.append({"GroupId": gid, "Value": delta, "MaxClearId": 0, "ContentsGroup": 0})
        else:
            target["Value"] = int(target.get("Value") or 0) + delta
        sec["AchievementInfo"] = rows
        legacy_repo.save_section(account_id, "AchievementInfo", sec)


def claim_achievements(account_id: int, clear_infos: list[dict]) -> tuple[int, dict]:
    """领取成就经验与奖励（AchievementTable），并写回 AchievementInfo.MaxClearId。"""
    from store import repo as legacy_repo
    add_exp = 0
    entries: list[dict] = []
    with UnitOfWork(account_id):
        sec = legacy_repo.get_section(account_id, "AchievementInfo") or {"AchievementInfo": []}
        rows = list(sec.get("AchievementInfo") or [])
        by_gid = {int(r.get("GroupId") or 0): r for r in rows}
        for ci in (clear_infos or []):
            gid = int(ci.get("GroupId") or 0)
            if gid <= 0:
                continue
            for aid_num in (ci.get("Id") or []):
                aid_i = int(aid_num or 0)
                if aid_i <= 0:
                    continue
                row = gamedata.achievement_row(gid, aid_i)
                if row and economy_repo.grant_once(account_id, f"ach:{gid}", aid_i):
                    add_exp += max(0, int(row.get("Exp") or 0))
                    entries.extend(gamedata.normalize_reward_entries(
                        row.get("RewardItemType"), row.get("RewardItemId"), row.get("RewardItemCount")
                    ))
                    rec = by_gid.get(gid)
                    if rec is None:
                        rec = {"GroupId": gid, "Value": 0, "MaxClearId": aid_i, "ContentsGroup": 0}
                        rows.append(rec)
                        by_gid[gid] = rec
                    else:
                        rec["MaxClearId"] = max(int(rec.get("MaxClearId") or 0), aid_i)
        if add_exp > 0:
            prof = account_repo.get_profile(account_id)
            prof["exp"] = int(prof.get("exp") or 0) + add_exp
            account_repo.upsert_profile(account_id, prof)
        sec["AchievementInfo"] = rows
        legacy_repo.save_section(account_id, "AchievementInfo", sec)
        bundle = economy.grant_rewards(
            account_id, _merge_entries(entries), source=f"ach x{len(entries)}"
        ) if entries else economy.empty_bundle()
    return (add_exp, bundle)


def claim_pass_reward(account_id: int, is_all: bool, pass_id: int, level_id: int, reward_type: int) -> tuple[dict, int]:
    from . import pass_service
    return pass_service.claim_pass_reward(account_id, is_all, pass_id, level_id, reward_type)


def claim_user_level_rewards(account_id: int, level_ids: list[int]) -> dict:
    """领取成就/账号等级奖励（AchievementLevelTable）。"""
    entries: list[dict] = []
    max_claimed = 0
    with UnitOfWork(account_id):
        for lid in (level_ids or []):
            lid_i = int(lid or 0)
            if lid_i <= 0:
                continue
            row = gamedata.achievement_level_row(lid_i)
            if not row or not economy_repo.grant_once(account_id, "user_level", lid_i):
                continue
            max_claimed = max(max_claimed, lid_i)
            entries.extend(gamedata.normalize_reward_entries(
                row.get("RewardType"), row.get("RewardId"), row.get("RewardCount")
            ))
        if max_claimed > 0:
            prof = account_repo.get_profile(account_id)
            prof["level_reward"] = max(int(prof.get("level_reward") or 1), max_claimed)
            account_repo.upsert_profile(account_id, prof)
            from . import mission_tracker
            mission_tracker.safe_record(account_id, 221, sub_type=max_claimed, match_gte_sub=True, set_value=1)
        return economy.grant_rewards(account_id, _merge_entries(entries), source=f"user_level {level_ids}") if entries else economy.empty_bundle()


def hunt_dispatch(account_id: int, dispatches: list[dict]) -> dict:
    """狩猎场派遣（HuntDispatch / HuntDispatchEnd / HuntDispatchMulti）：按狩猎场BattleDeck倍率发奖。"""
    entries: list[dict] = []
    total_cnt = 0
    with UnitOfWork(account_id):
        for d in (dispatches or []):
            gid = int(d.get("HuntDispatchGroupId") or 0)
            did = int(d.get("HuntDispatchId") or 0)
            cnt = max(1, int(d.get("Count") or 1))
            hd = gamedata.hunt_dispatch_row(gid, did)
            if not hd:
                continue
            total_cnt += cnt
            pid = int(hd.get("PackId") or 1)
            hg = gamedata.hunting_ground_for_dispatch(pid, int(hd.get("Difficulty") or 0))
            if hg is None and (int(hd.get("GroupId") or 0) == 2 or pid == 3004 or int(hd.get("TypeGroupId") or 0) > 0):
                hg = gamedata.skyway_field_row(
                    int(hd.get("TypeGroupId") or 0),
                    field_id=int(hd.get("TypeId") or 0),
                    difficulty=int(hd.get("Difficulty") or 0),
                )
            added_any = False
            if hg:
                m_cnt = max(0, int(hd.get("BattleCountMonster") or 0)) * cnt
                b_cnt = max(0, int(hd.get("BattleCountBoss") or 0)) * cnt
                m_ids = list(hg.get("MonsterId") or [])
                if m_ids and m_cnt > 0:
                    deck_id = gamedata.field_monster_deck_id(pid, int(m_ids[0]))
                    de, _ = gamedata.battle_deck_rewards(pid, deck_id)
                    for e in de:
                        entries.append({"Type": int(e["Type"]), "Id": int(e["Id"]), "Count": int(e["Count"]) * m_cnt})
                        added_any = True
                boss_id = int(hg.get("BossId") or 0)
                if boss_id and b_cnt > 0:
                    deck_id = gamedata.field_monster_deck_id(pid, boss_id)
                    de, _ = gamedata.battle_deck_rewards(pid, deck_id)
                    for e in de:
                        entries.append({"Type": int(e["Type"]), "Id": int(e["Id"]), "Count": int(e["Count"]) * b_cnt})
                        added_any = True
            if not added_any:
                for vt, vi in zip(hd.get("VisualItemType") or [], hd.get("VisualItemId") or []):
                    if int(vt or 0) > 0:
                        entries.append({"Type": int(vt), "Id": int(vi or 0), "Count": cnt})
        if total_cnt > 0:
            from . import mission_tracker
            mission_tracker.safe_record(account_id, 2, total_cnt * 3)
            mission_tracker.safe_record(account_id, 7, total_cnt)
            mission_tracker.safe_record(account_id, 23, total_cnt)
        return economy.grant_rewards(account_id, _merge_entries(entries), source="hunt_dispatch") if entries else economy.empty_bundle()


def claim_dispatch_rewards(account_id: int, dispatch_ids: list[int]) -> list[dict]:
    """猫猫派遣领奖（DispatchTable -> RewardGroupTable）。"""
    from store import repo
    entries: list[dict] = []
    claimed_set = {int(did or 0) for did in (dispatch_ids or []) if int(did or 0) > 0}
    with UnitOfWork(account_id):
        raw_sec = repo.get_section(account_id, "DispatchInfo")
        if isinstance(raw_sec, dict) and raw_sec.get("DispatchInfo"):
            kept = [r for r in raw_sec["DispatchInfo"] if isinstance(r, dict) and int(r.get("Id") or 0) not in claimed_set]
            repo.save_section(account_id, "DispatchInfo", {"DispatchInfo": kept})
        for did in (dispatch_ids or []):
            row = gamedata.dispatch_row(int(did or 0))
            rg_id = int((row or {}).get("RewardGroupId") or 0)
            if rg_id > 0:
                entries.extend(gamedata.roll_reward_group(rg_id))
        if entries:
            b = economy.grant_rewards(account_id, _merge_entries(entries), source=f"dispatch {dispatch_ids}")
            return list(b.get("ItemInfo") or [])
    return []
