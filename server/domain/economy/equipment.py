# -*- coding: utf-8 -*-
"""装备穿戴、制造、强化、精炼、洗练、分解与装备仓库管理。"""
from __future__ import annotations

import random

import gamedata
from store.repos import account_repo, economy_repo, roster_repo
from store.uow import UnitOfWork

from .currencies import (
    REWARD_TYPE_CATALYST,
    REWARD_TYPE_EQUIP,
    REWARD_TYPE_GOLD,
    REWARD_TYPE_RESOURCE,
    consume_currency,
    empty_bundle,
)
from .rewards import _persist_pictorial_unlock, _pictorial_entry_for_equip, grant_rewards


def _find_char(account_id: int, char_idx: int) -> dict | None:
    return roster_repo.get_char(account_id, char_idx) if char_idx else None


def _unequip_same_slot(account_id: int, target_equip_inven: int, char_inven: int) -> None:
    """穿戴装备前自动卸下该角色同一部位(SlotType)的旧装备，避免双穿。"""
    target_eq = economy_repo.get_equip(account_id, int(target_equip_inven))
    if not target_eq:
        return
    tid = int((target_eq.get("BaseInfo") or {}).get("Id") or 0)
    target_row = gamedata.equip_row(tid)
    if not target_row:
        return
    target_slot = int(target_row.get("SlotType") or 0)  # 武器部位为 0，导出表省略该字段
    for eq in economy_repo.list_equips(account_id):
        inven = int(eq.get("InvenIndex") or 0)
        if inven == int(target_equip_inven) or int(eq.get("UseChar") or 0) != int(char_inven):
            continue
        eid = int((eq.get("BaseInfo") or {}).get("Id") or 0)
        row = gamedata.equip_row(eid)
        if row and int(row.get("SlotType") or 0) == target_slot:
            economy_repo.update_equip_use_char(account_id, inven, 0)


def equip_use(account_id: int, equip_inven: int, char_inven: int) -> dict | None:
    with UnitOfWork(account_id):
        if equip_inven and char_inven:
            _unequip_same_slot(account_id, int(equip_inven), int(char_inven))
            economy_repo.update_equip_use_char(account_id, equip_inven, char_inven)
            from domain import mission_tracker
            mission_tracker.safe_record(account_id, 214, 1)
            mission_tracker.safe_record(account_id, 215, 1)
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
        if affected:
            from domain import mission_tracker
            mission_tracker.safe_record(account_id, 214, 1)
            mission_tracker.safe_record(account_id, 215, 1)
    return affected


def equip_lock(account_id: int, equip_inven: int, lock_flag: int) -> None:
    if equip_inven:
        with UnitOfWork(account_id):
            economy_repo.update_equip_lock(account_id, equip_inven, lock_flag)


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
        from domain import mission_tracker
        mission_tracker.safe_record(account_id, 6, cnt, sub_type=9)
        mission_tracker.safe_record(account_id, 44, 1)
        for eq_out in (bundle.get("EquipInfo") or []):
            eq_id = int((eq_out.get("BaseInfo") or {}).get("Id") or 0)
            eq_g = int((gamedata.equip_row(eq_id) or {}).get("Grade") or 1)
            mission_tracker.safe_record(account_id, 20, 1, sub_type=eq_g, match_gte_sub=True)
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
        before_lv = cur_lv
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
                step_consumed: dict[tuple[int, int], int] = {}
                with UnitOfWork(account_id):
                    for ut, ui, uc in zip(u_types, u_ids, u_cnts):
                        if int(ut or 0) > 0 and int(uc or 0) > 0:
                            consume_currency(account_id, int(ut), int(uc), int(ui or 0))
                            key = (int(ut), int(ui or 0))
                            step_consumed[key] = step_consumed.get(key, 0) + int(uc)
                for key, val in step_consumed.items():
                    consumed[key] = consumed.get(key, 0) + val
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
        if tries > 0:
            from domain import mission_tracker
            mission_tracker.safe_record(account_id, 14, tries)
            mission_tracker.safe_record(account_id, 45, 1)
            if cur_lv > before_lv:
                mission_tracker.safe_record(account_id, 213, 1, sub_type=cur_lv, match_gte_sub=True)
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
                step_consumed: dict[tuple[int, int], int] = {}
                with UnitOfWork(account_id):
                    for st, si, sc in zip(
                        grade_row.get("RankSmeltItemType") or [],
                        grade_row.get("RankSmeltItemId") or [],
                        grade_row.get("RankSmeltItemCount") or [],
                    ):
                        if int(st or 0) > 0 and int(sc or 0) > 0:
                            consume_currency(account_id, int(st), int(sc), int(si or 0))
                            key = (int(st), int(si or 0))
                            step_consumed[key] = step_consumed.get(key, 0) + int(sc)
                for key, val in step_consumed.items():
                    consumed[key] = consumed.get(key, 0) + val
            except ValueError:
                result_type = 4
                for st, si, sc in zip(
                    grade_row.get("RankSmeltItemType") or [],
                    grade_row.get("RankSmeltItemId") or [],
                    grade_row.get("RankSmeltItemCount") or [],
                ):
                    if int(st or 0) > 0 and int(sc or 0) > 0:
                        lack_items.append({"Type": int(st), "Id": int(si or 0), "Count": int(sc)})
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
        if tries > 0:
            from domain import mission_tracker
            mission_tracker.safe_record(account_id, 21, tries)
            mission_tracker.safe_record(account_id, 217, tries)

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
    broken = 0
    with UnitOfWork(account_id):
        for inven in (equip_invens or []):
            eq = economy_repo.get_equip(account_id, int(inven))
            if not eq or int(eq.get("LockFlag") or 0) != 0:
                continue
            base = eq.get("BaseInfo") or {}
            eq_id = int(base.get("Id") or 0)
            pic_eq = _pictorial_entry_for_equip(eq_id)
            if pic_eq:
                _persist_pictorial_unlock(account_id, "equip", [int(pic_eq["GroupId"])])
            erow = gamedata.equip_row(eq_id) or {}
            gr = gamedata.equip_growth_row(int(erow.get("GrowthGroupId") or 10), int(base.get("Level") or 0)) or {}
            if economy_repo.delete_equip(account_id, int(inven)):
                broken += 1
                for bt, bi, bc in zip(
                    gr.get("BreakResultItemType") or [],
                    gr.get("BreakResultItemId") or [],
                    gr.get("BreakResultItemCount") or [],
                ):
                    if int(bt or 0) > 0 and int(bc or 0) > 0:
                        entries.append({"Type": int(bt), "Id": int(bi or 0), "Count": int(bc)})
        if broken > 0:
            from domain import mission_tracker
            mission_tracker.safe_record(account_id, 216, broken)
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

