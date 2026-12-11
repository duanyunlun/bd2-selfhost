# -*- coding: utf-8 -*-
"""日常/周常任务与战斗结算领域服务。"""
from __future__ import annotations

import copy

import gamedata
from config import config
from store.repos import account_repo, economy_repo, mail_mission_repo
from store.uow import UnitOfWork
from templates import templates

from . import economy, roster, world_quest

ACTIVE_BATTLE_SLOT = 1
BATTLE_RESULT_BLUE_WIN = 1


def update_missions(account_id: int, updates: list[dict]) -> int:
    changed = 0
    with UnitOfWork(account_id):
        for u in (updates or []):
            gid = int(u.get("GroupId") or 0)
            mid = int(u.get("Id") or 0)
            val = int(u.get("Value") or 0)
            if not gid and not mid:
                continue
            mail_mission_repo.upsert_mission(account_id, gid, mid, val)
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
    if not deck_id and monster_id:
        deck_id = gamedata.field_monster_deck_id(pack_id, monster_id)
    if deck_id:
        obj["BattleDeck"] = deck_id
    obj.setdefault("EngineType", 1)
    obj.setdefault("EventScheduleInfo", {})
    saved_deck = int(deck_id or obj.get("BattleDeck") or 1)
    with UnitOfWork(account_id):
        mail_mission_repo.save_battle(account_id, ACTIVE_BATTLE_SLOT, 1, {
            "BattleDeck": saved_deck,
            "MonsterId": monster_id,
            "GroupId": int(req_data.get("GroupId") or 0),
            "BattleMode": int(req_data.get("BattleMode") or 0),
            "PackId": pack_id,
        })
    return obj


def battle_start(account_id: int) -> dict:
    seed = int(config.get("battle.random_seed", 123456789))
    return {"BattleRandomSeed": seed}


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
        mail_mission_repo.save_battle(account_id, ACTIVE_BATTLE_SLOT, 2, {
            "BattleResult": result,
            "PackId": pack_id,
            "BattleDeck": deck_id,
        })

    out = {
        "BattleResult": result,
        "UserLevelExp": exp_gain,
        "RewardBundle": reward_bundle,
        "BonusRewardBundle": economy.empty_bundle(),
        "MonsterHuntRewardBundle": economy.empty_bundle(),
        "MonsterHuntDailyRewardBundle": economy.empty_bundle(),
    }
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


def claim_mission(account_id: int, is_all: bool, group_type: int, group_id: int, mission_id: int) -> dict:
    """领取每日/周常/活动任务奖励（MissionTable），按 (group_id, mission_id) 幂等。"""
    targets: list[tuple[int, int, int]] = []
    with UnitOfWork(account_id):
        if is_all:
            for m in mail_mission_repo.list_missions(account_id):
                if not m.get("IsComplete") and (group_type <= 0 or int(m.get("GroupType") or 0) == int(group_type)):
                    if group_id <= 0 or int(m.get("GroupId") or 0) == int(group_id):
                        targets.append((int(m["GroupId"]), int(m["Id"]), int(m.get("GroupType") or group_type)))
            fr_gid = int(gamedata.friendship_default().get("EventMissionGroupId") or 41001)
            if group_id == fr_gid or (group_id <= 0 and group_type in (0, 2)):
                from . import social_life as sl_dom
                seen = {(g, mid) for g, mid, _ in targets}
                for em in sl_dom.friendship_event_missions(account_id):
                    gid_e = int(em.get("GroupId") or 0)
                    mid_e = int(em.get("Id") or 0)
                    if em.get("IsComplete") or (gid_e, mid_e) in seen:
                        continue
                    row_e = gamedata.mission_row(gid_e, mid_e)
                    if row_e and int(em.get("Value") or 0) >= int(row_e.get("ConditionValue") or 0):
                        targets.append((gid_e, mid_e, 2))
                        seen.add((gid_e, mid_e))
        elif group_id > 0 and mission_id > 0:
            targets.append((int(group_id), int(mission_id), int(group_type or 0)))

        entries: list[dict] = []
        for gid, mid, gt in targets:
            mail_mission_repo.mark_mission_complete(account_id, gid, mid, gt)
            row = gamedata.mission_row(gid, mid)
            if not row:
                continue
            rt = int(row.get("RewardType") or 0)
            ri = int(row.get("RewardId") or 0)
            rc = int(row.get("RewardCount") or 0)
            if rt in (economy.REWARD_TYPE_CHAR, economy.REWARD_TYPE_EQUIP, economy.REWARD_TYPE_COSTUME) and rc <= 0:
                rc = 1
            if rt > 0 and rc > 0 and economy_repo.grant_once(account_id, f"mission:{gid}", mid):
                entries.append({"Type": rt, "Id": ri, "Count": rc})
        if entries:
            return economy.grant_rewards(account_id, _merge_entries(entries), source=f"mission x{len(entries)}")
    return economy.empty_bundle()


def claim_mission_section_reward(account_id: int, group_type: int, is_all: bool, section_id: int) -> dict:
    """领取任务活跃度阶段奖励（MissionSectionRewardTable）。"""
    rows = gamedata.list_mission_section_rewards() if is_all else (
        [gamedata.mission_section_reward_row(section_id)] if gamedata.mission_section_reward_row(section_id) else []
    )
    entries: list[dict] = []
    with UnitOfWork(account_id):
        for r in rows:
            sid = int(r.get("Id") or 0)
            rt = int(r.get("RewardType") or 0)
            ri = int(r.get("RewardId") or 0)
            rc = int(r.get("RewardCount") or 0)
            if rt in (economy.REWARD_TYPE_CHAR, economy.REWARD_TYPE_EQUIP, economy.REWARD_TYPE_COSTUME) and rc <= 0:
                rc = 1
            if sid > 0 and rt > 0 and rc > 0 and economy_repo.grant_once(account_id, "mission_section", sid):
                entries.append({"Type": rt, "Id": ri, "Count": rc})
        if entries:
            return economy.grant_rewards(account_id, _merge_entries(entries), source=f"mission_section x{len(entries)}")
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
    """领取通行证等级奖励（PassTable -> PassLevelTable），并持久化 PassRewardInfo。"""
    from store import repo as legacy_repo
    prow = gamedata.pass_row(pass_id) or {}
    lgroup = int(prow.get("PassLevelGroupId") or pass_id)
    levels = gamedata.pass_levels(lgroup) if is_all else (
        [gamedata.pass_level_row(lgroup, level_id)] if gamedata.pass_level_row(lgroup, level_id) else []
    )
    entries: list[dict] = []
    rt_kind = int(reward_type or 0)
    with UnitOfWork(account_id):
        sec = dict(legacy_repo.get_section(account_id, "PassInfo") or {"PassInfo": [], "PassRewardInfo": []})
        rw_rows = [dict(r) for r in (sec.get("PassRewardInfo") or []) if isinstance(r, dict)]
        by_key = {(int(r.get("PassId") or 0), int(r.get("Id") or 0)): r for r in rw_rows}
        changed_rw = False
        for lv in levels:
            lid = int(lv.get("Id") or 0)
            if lid <= 0:
                continue
            if rt_kind == 0:
                rt, ri, rc = int(lv.get("BasicRewardType") or 0), int(lv.get("BasicRewardId") or 0), int(lv.get("BasicRewardCount") or 0)
            else:
                rt, ri, rc = int(lv.get("Pass1RewardType") or 0), int(lv.get("Pass1RewardId") or 0), int(lv.get("Pass1RewardCount") or 0)
            if rt in (economy.REWARD_TYPE_CHAR, economy.REWARD_TYPE_EQUIP, economy.REWARD_TYPE_COSTUME) and rc <= 0:
                rc = 1
            if rt > 0 and rc > 0 and economy_repo.grant_once(account_id, f"pass:{pass_id}:{rt_kind}", lid):
                entries.append({"Type": rt, "Id": ri, "Count": rc})
                rec = by_key.get((pass_id, lid))
                if rec is None:
                    rec = {"PassId": pass_id, "Id": lid, "Basic": False, "Premium1": False}
                    rw_rows.append(rec)
                    by_key[(pass_id, lid)] = rec
                if rt_kind == 0:
                    rec["Basic"] = True
                else:
                    rec["Premium1"] = True
                changed_rw = True
        if changed_rw:
            sec["PassRewardInfo"] = rw_rows
            legacy_repo.save_section(account_id, "PassInfo", sec)
        bundle = economy.grant_rewards(account_id, _merge_entries(entries), source=f"pass {pass_id} x{len(entries)}") if entries else economy.empty_bundle()
        step = int(account_repo.get_profile(account_id).get("newbie_pass_step") or 1)
        return (bundle, step)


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
        return economy.grant_rewards(account_id, _merge_entries(entries), source=f"user_level {level_ids}") if entries else economy.empty_bundle()


def hunt_dispatch(account_id: int, dispatches: list[dict]) -> dict:
    """狩猎场派遣（HuntDispatch / HuntDispatchEnd / HuntDispatchMulti）：按狩猎场BattleDeck倍率发奖。"""
    entries: list[dict] = []
    with UnitOfWork(account_id):
        for d in (dispatches or []):
            gid = int(d.get("HuntDispatchGroupId") or 0)
            did = int(d.get("HuntDispatchId") or 0)
            cnt = max(1, int(d.get("Count") or 1))
            hd = gamedata.hunt_dispatch_row(gid, did)
            if not hd:
                continue
            pid = int(hd.get("PackId") or 1)
            hg = gamedata.hunting_ground_for_dispatch(pid, int(hd.get("Difficulty") or 0))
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
