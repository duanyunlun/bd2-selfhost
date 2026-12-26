# -*- coding: utf-8 -*-
"""角色、服装、队伍、预设与野外操控模式领域服务。"""
from __future__ import annotations

import copy
import time

import gamedata
import starter
from store.repos import account_repo, economy_repo, roster_repo
from store.uow import UnitOfWork

from . import economy


def sanitize_char_levels(account_id: int) -> int:
    """将存档内超过 CharLevelTable 上限的等级钳制回合法上限，防止客户端崩溃。"""
    fixed = 0
    chars = roster_repo.list_chars(account_id)
    with UnitOfWork(account_id):
        for c in chars:
            cid = int(c.get("Id") or 0)
            mx = gamedata.max_level_for_char(cid)
            lv = int(c.get("Level") or 1)
            clamped = min(max(lv, 1), mx)
            if clamped != lv:
                roster_repo.update_char_fields(account_id, int(c["InvenIndex"]), level=clamped)
                fixed += 1
    return fixed


def _equip_opt_stat_value(opt: dict | None, eq_level: int, ranks: list[int], *, is_sub: bool = False) -> tuple[int, float]:
    """返回 (stat_id, stat_value)，严格对齐客户端 EquipmentOptionTable 计算公式。"""
    if not isinstance(opt, dict):
        return (0, 0.0)
    oid = int(opt.get("Id") or 0)
    gid = int(opt.get("GroupId") or 0)
    if oid not in (1, 2) or gid <= 0:
        return (0, 0.0)
    row = gamedata.equip_option_row(gid, oid)
    if not row:
        return (0, 0.0)
    default_val = float(row.get("DefaultValue") or 0.0)
    if is_sub:
        return (oid, default_val)
    growth_val = float(row.get("GrowthValue") or 0.0)
    lv_vals = row.get("LevelValue") or []
    lv_bonus = 0.0
    if lv_vals:
        idx = max(0, min(int(eq_level or 0), len(lv_vals) - 1))
        lv_bonus = float(lv_vals[idx] or 0.0)
    rk_bonus = 0.0
    for slot in range(3):
        rk_vals = row.get(f"RankValue{slot + 1}") or []
        rk = int(ranks[slot]) if slot < len(ranks) else 0
        if rk > 0 and rk_vals:
            ridx = max(0, min(rk - 1, len(rk_vals) - 1))
            rk_bonus += float(rk_vals[ridx] or 0.0)
    return (oid, growth_val * (lv_bonus + rk_bonus) + default_val)


def _hp_calc_context(account_id: int) -> dict:
    """预加载批量计算角色 MaxHP 所需的装备、服装潜能、图鉴 Buff 与觉醒数据，避免 N+1。"""
    from store import repo
    from . import singleplayer_qol

    equips_by_char: dict[int, list[dict]] = {}
    for eq in economy_repo.list_equips(account_id):
        uc = int(eq.get("UseChar") or 0)
        if uc > 0:
            equips_by_char.setdefault(uc, []).append(eq)

    costumes_by_uid: dict[int, list[dict]] = {}
    for co in roster_repo.list_costumes(account_id):
        coid = int(co.get("Id") or 0)
        crow = gamedata.costume_row(coid) or {}
        uid = int(crow.get("UseUniqueCharId") or 0)
        if uid > 0:
            costumes_by_uid.setdefault(uid, []).append(co)

    pic_flat = 0.0
    pic_pct = 0.0
    for bs in singleplayer_qol.pictorial_buff_stats(account_id):
        st = int(bs.get("StatType") or 0)
        sv = float(bs.get("StatValue") or 0.0)
        if st == 1:
            pic_flat += sv
        elif st == 2:
            pic_pct += sv

    awake_map = repo.get_section(account_id, "roster:awake") or {}
    return {
        "equips_by_char": equips_by_char,
        "costumes_by_uid": costumes_by_uid,
        "pic_flat": pic_flat,
        "pic_pct": pic_pct,
        "awake_map": awake_map if isinstance(awake_map, dict) else {},
    }


def calc_char_max_hp(account_id: int, ch: dict, *, ctx: dict | None = None) -> int:
    """按客户端 StatCalc 公式计算角色真实 MaxHP（等级 + 装备 + 图鉴 + 潜能 + 觉醒/刻印）。"""
    cid = int(ch.get("Id") or 0)
    lv = max(1, int(ch.get("Level") or 1))
    crow = gamedata.char_row(cid) or {}
    raw_base_hp = float(crow.get("HealthValue") or 100.0)
    lg_id = int(crow.get("CharGrowthId") or 0)
    lv_row = gamedata.char_level_row(lg_id, lv) if lg_id > 0 else None
    hp_growth = float((lv_row or {}).get("Health") or 0.0)
    base_hp = round(raw_base_hp * (1.0 + hp_growth))

    if ctx is None:
        ctx = _hp_calc_context(account_id)

    flat_add = 0.0
    pct_add = 0.0
    inven = int(ch.get("InvenIndex") or 0)

    # 1) 装备（PrivateOption / MainOption / SubOption）
    for eq in ctx["equips_by_char"].get(inven, []):
        binfo = eq.get("BaseInfo") or {}
        eq_lv = int(binfo.get("Level") or 0)
        ranks = list(binfo.get("Rank") or [])
        for opt in ([binfo.get("PrivateOption")] + list(binfo.get("MainOption") or [])):
            oid, val = _equip_opt_stat_value(opt, eq_lv, ranks, is_sub=False)
            if oid == 1:
                flat_add += val
            elif oid == 2:
                pct_add += val
        for opt in (binfo.get("SubOption") or []):
            oid, val = _equip_opt_stat_value(opt, eq_lv, ranks, is_sub=True)
            if oid == 1:
                flat_add += val
            elif oid == 2:
                pct_add += val

    # 2) 图鉴 Buff 与服装潜能（仅非临时角色 Type==0）
    uid = int(crow.get("UniqueCharId") or 0)
    if int(crow.get("Type") or 0) == 0:
        flat_add += float(ctx["pic_flat"])
        pct_add += float(ctx["pic_pct"])
        for co in ctx["costumes_by_uid"].get(uid, []):
            pids = co.get("PotentialId") or []
            if not pids:
                continue
            co_row = gamedata.costume_row(int(co.get("Id") or 0)) or {}
            ng_id = int(co_row.get("CostumeNodeGroupId") or co.get("Id") or 0)
            for nid in pids:
                nrow = gamedata.costume_node_row(ng_id, int(nid or 0))
                if not nrow:
                    continue
                st = int(nrow.get("StatType") or 0)
                sv = float(nrow.get("StatValue") or 0.0)
                if st == 1:
                    flat_add += sv
                elif st == 2:
                    pct_add += sv

    # 3) 觉醒与刻印
    awake_entry = ctx["awake_map"].get(str(uid)) if uid > 0 else None
    if isinstance(awake_entry, dict):
        awake_row = gamedata.char_awake_row(uid) or {}
        if awake_entry.get("IsAwake"):
            for gid in (awake_row.get("GrowthId") or []):
                grow = gamedata.char_awake_growth_row(int(gid or 0))
                if grow:
                    st = int(grow.get("StatType") or 0)
                    sv = float(grow.get("StatValue") or 0.0)
                    if st == 1:
                        flat_add += sv
                    elif st == 2:
                        pct_add += sv
        for slot in (1, 2, 3):
            slv = int(awake_entry.get(f"ImprintSlot{slot}Level") or 0)
            if slv <= 0:
                continue
            imp_id = int(awake_row.get(f"ImprintSlot{slot}") or 0)
            imp_row = gamedata.char_imprint_row(imp_id) if imp_id > 0 else None
            gids = (imp_row or {}).get("GrowthId") or []
            if 0 < slv <= len(gids):
                grow = gamedata.char_awake_growth_row(int(gids[slv - 1] or 0))
                if grow:
                    st = int(grow.get("StatType") or 0)
                    sv = float(grow.get("StatValue") or 0.0)
                    if st == 1:
                        flat_add += sv
                    elif st == 2:
                        pct_add += sv

    total = round((base_hp + flat_add) * (1.0 + pct_add))
    return max(int(total), int(round(base_hp)), 100)


def revive_chars(account_id: int, char_indices: list[int] | None = None, pack_id: int = 0) -> list[dict]:
    targets = {int(x) for x in (char_indices or []) if int(x)}
    chars = roster_repo.list_chars(account_id)
    ctx = _hp_calc_context(account_id)
    revived: list[dict] = []
    changed = 0
    with UnitOfWork(account_id):
        for ch in chars:
            inven = int(ch.get("InvenIndex") or 0)
            if targets and inven not in targets:
                continue
            max_hp = calc_char_max_hp(account_id, ch, ctx=ctx)
            full_hp = max(max_hp, int(ch.get("Hp") or 0), 100)
            if int(ch.get("Hp") or 0) != full_hp:
                roster_repo.update_char_fields(account_id, inven, hp=full_hp)
                ch["Hp"] = full_hp
                changed += 1
            revived.append(ch)
    if changed:
        print(f"[CharAllRevival] account={account_id} pack={pack_id} 恢复 {changed}/{len(revived)} 个角色满血")
    return revived


def update_chars_hp(account_id: int, char_hp_rows: list[dict]) -> int:
    changed = 0
    with UnitOfWork(account_id):
        by_inven = {int(c["InvenIndex"]): c for c in roster_repo.list_chars(account_id)}
        for ch in (char_hp_rows or []):
            inven = int(ch.get("InvenIndex") or 0)
            if inven in by_inven and "Hp" in ch:
                roster_repo.update_char_fields(account_id, inven, hp=max(0, int(ch.get("Hp") or 0)))
                changed += 1
    return changed


def use_costume(account_id: int, uses: list[dict]) -> int:
    changed = 0
    with UnitOfWork(account_id):
        chars = {int(c["InvenIndex"]): c for c in roster_repo.list_chars(account_id)}
        costumes = {int(c["InvenIndex"]): c for c in roster_repo.list_costumes(account_id)}
        for u in (uses or []):
            char_idx = int(u.get("CharIndex") or 0)
            cos_idx = int(u.get("CostumeIndex") or 0)
            if char_idx in chars and cos_idx in costumes:
                old_cos_idx = int(chars[char_idx].get("UseCostume") or 0)
                if old_cos_idx and old_cos_idx != cos_idx and old_cos_idx in costumes:
                    roster_repo.update_costume_fields(account_id, old_cos_idx, use_char=0)
                    costumes[old_cos_idx]["UseChar"] = 0
                for other_idx, other_cos in costumes.items():
                    if other_idx != cos_idx and int(other_cos.get("UseChar") or 0) == char_idx:
                        roster_repo.update_costume_fields(account_id, other_idx, use_char=0)
                        other_cos["UseChar"] = 0
                roster_repo.update_char_fields(account_id, char_idx, use_costume=cos_idx)
                roster_repo.update_costume_fields(account_id, cos_idx, use_char=char_idx)
                chars[char_idx]["UseCostume"] = cos_idx
                costumes[cos_idx]["UseChar"] = char_idx
                changed += 1
    if changed:
        print(f"[CostumeUse] account={account_id} 更新 {changed} 条穿戴服装状态")
    return changed


def clear_costume(account_id: int, char_idx: int, cos_idx: int) -> bool:
    changed = False
    with UnitOfWork(account_id):
        ch = roster_repo.get_char(account_id, char_idx) if char_idx else None
        if ch is not None and (cos_idx == 0 or int(ch.get("UseCostume") or 0) == cos_idx):
            roster_repo.update_char_fields(account_id, char_idx, use_costume=0)
            changed = True
        co = roster_repo.get_costume(account_id, cos_idx) if cos_idx else None
        if co is not None and (char_idx == 0 or int(co.get("UseChar") or 0) == char_idx):
            roster_repo.update_costume_fields(account_id, cos_idx, use_char=0)
            changed = True
    return changed


def save_deck_costume_setting(account_id: int, info: dict) -> None:
    if isinstance(info, dict) and info.get("CharInvenIndex"):
        with UnitOfWork(account_id):
            roster_repo.upsert_deck_costume_setting(account_id, info)


def _valid_deck_rows(account_id: int, rows: list[dict]) -> list[dict]:
    invens = {int(c["InvenIndex"]) for c in roster_repo.list_chars(account_id)}
    return [r for r in (rows or []) if int(r.get("CharInvenIndex") or 0) in invens]


def save_deck(account_id: int, rows: list[dict]) -> list[dict]:
    with UnitOfWork(account_id):
        if rows:
            kept = _valid_deck_rows(account_id, rows)
            roster_repo.replace_deck(account_id, "battle", kept)
            print(f"[DeckSave] account={account_id} 收到 {len(rows)} 槽 -> 保留 {len(kept)} 槽")
        return roster_repo.list_deck(account_id, "battle")


def promote_story_chars_to_deck(account_id: int, char_invens: list[int]) -> list[dict]:
    """将 QuestClear 解锁的新永久角色置入战斗队伍第 1 位。

    纯表驱动（按 CharTable.Grade）：
    - 队伍不足 5 人时直接插到首位；
    - 满 5 人时，若队内存在星级低于新角色的成员（如初始 3★ < 新解锁 5★），从队尾替出最低星级槽位；
    - 若队内 5 人星级均不低于新角色，保留玩家已有编队不动；
    - 临时同伴（CharTable.Type == 1）不自动占战斗队列。
    """
    targets = [int(x) for x in (char_invens or []) if int(x)]
    if not targets:
        return roster_repo.list_deck(account_id, "battle")
    with UnitOfWork(account_id):
        chars = {int(c["InvenIndex"]): int(c.get("Id") or 0) for c in roster_repo.list_chars(account_id)}
        rows = [
            dict(r) for r in roster_repo.list_deck(account_id, "battle")
            if int(r.get("CharInvenIndex") or 0) in chars
        ]
        changed = False
        for inven in targets:
            cid = chars.get(inven)
            if not cid or gamedata.is_temp_char(cid):
                continue
            if any(int(r.get("CharInvenIndex") or 0) == inven for r in rows):
                continue
            if len(rows) >= 5:
                new_grade = gamedata.char_grade(cid)
                grades = [gamedata.char_grade(chars.get(int(r.get("CharInvenIndex") or 0), 0)) for r in rows]
                min_grade = min(grades)
                if min_grade >= new_grade:
                    continue
                drop_idx = next(i for i in range(len(rows) - 1, -1, -1) if grades[i] == min_grade)
                rows.pop(drop_idx)
            rows.insert(0, {"CharInvenIndex": inven, "Position": -1, "Sequence": 0})
            changed = True
        if changed:
            for i, r in enumerate(rows, 1):
                r["Sequence"] = i
            roster_repo.replace_deck(account_id, "battle", rows)
            joined = [chars[int(r["CharInvenIndex"])] for r in rows]
            print(f"[DeckAutoJoin] account={account_id} 剧情角色入队 -> chars={joined}")
        return roster_repo.list_deck(account_id, "battle") if changed else rows


def sync_temp_story_chars(account_id: int, pack_id: int, quest_id: int) -> tuple[list[dict], list[dict], list[int]]:
    """按 QuestTable<pack>.CharGroupId -> CharGroupTable 同步当前任务的剧情临时同伴（CharTable.Type==1）。

    返回: (当前有效临时同伴列表, 本次新增的临时同伴列表, 本次退队删除的 InvenIndex 列表)
    """
    group_id = starter.quest_char_group_id(pack_id, quest_id) if quest_id else 0
    desired_specs = [
        r for r in gamedata.char_group_rows(group_id)
        if not int(r.get("IsBan") or 0) and gamedata.is_temp_char(int(r.get("CharId") or 0))
    ]
    desired_levels: dict[int, int] = {}
    desired_order: list[int] = []
    for spec in desired_specs:
        cid = int(spec.get("CharId") or 0)
        if cid and cid not in desired_levels:
            desired_levels[cid] = max(1, int(spec.get("Level") or 1))
            desired_order.append(cid)

    added_chars: list[dict] = []
    deleted_invens: list[int] = []

    with UnitOfWork(account_id):
        all_chars = roster_repo.list_chars(account_id)
        existing_temp_by_cid: dict[int, dict] = {}
        for c in all_chars:
            cid = int(c.get("Id") or 0)
            if not gamedata.is_temp_char(cid):
                continue
            inven = int(c["InvenIndex"])
            if cid not in desired_levels or cid in existing_temp_by_cid:
                roster_repo.delete_char(account_id, inven)
                deleted_invens.append(inven)
            else:
                existing_temp_by_cid[cid] = c

        if deleted_invens:
            del_set = set(deleted_invens)
            perm_chars = [c for c in roster_repo.list_chars(account_id) if not gamedata.is_temp_char(int(c.get("Id") or 0))]
            for kind in ("battle", "field"):
                drows = roster_repo.list_deck(account_id, kind)
                kept = [dict(r) for r in drows if int(r.get("CharInvenIndex") or 0) not in del_set]
                if kind == "battle" and not kept and perm_chars:
                    kept = [
                        {"CharInvenIndex": int(c["InvenIndex"]), "Position": -1, "Sequence": idx}
                        for idx, c in enumerate(perm_chars[:5], 1)
                    ]
                if len(kept) != len(drows) or (kind == "battle" and not drows and kept):
                    for idx, r in enumerate(kept, 1):
                        r["Sequence"] = idx
                    roster_repo.replace_deck(account_id, kind, kept)

        for cid in desired_order:
            if cid in existing_temp_by_cid:
                continue
            crow = gamedata.char_row(cid) or {}
            lv = desired_levels[cid]
            base_hp = float(crow.get("HealthValue") or 100.0)
            hp = max(100, int(round(base_hp * (1.0 + 0.1 * max(0, lv - 1)))))
            default_cos = int(crow.get("DefaultCostumeId") or 0)
            inven = account_repo.next_inven_index(account_id)
            ch = roster_repo.upsert_char(account_id, {
                "InvenIndex": inven,
                "Id": cid,
                "Hp": hp,
                "Level": lv,
                "UseCostume": 0,
                "CostumeId": default_cos,
                "TalentLevel": 1,
                "SolidarityReward": 1,
                "ConnectPotentialCostume": default_cos,
                "ExpiryTime": starter.SENTINEL,
            })
            existing_temp_by_cid[cid] = ch
            added_chars.append(ch)

        active_temps = [existing_temp_by_cid[cid] for cid in desired_order if cid in existing_temp_by_cid]
        if added_chars or deleted_invens:
            print(
                f"[TempChar] account={account_id} pack={pack_id} quest={quest_id} group={group_id} "
                f"+{[c['Id'] for c in added_chars]} -{deleted_invens} -> active={[c['Id'] for c in active_temps]}"
            )
    return active_temps, added_chars, deleted_invens


# ------------------------------------------------------------------ 角色养成（升级/升星/觉醒/潜能/吃食物）
def _apply_exp(account_id: int, ch: dict, gain_exp: int) -> dict:
    cid = int(ch.get("Id") or 0)
    crow = gamedata.char_row(cid) or {}
    grow = gamedata.char_growth_row(int(crow.get("CharGrowthId") or 101)) or {}
    lv_group = int(grow.get("CharLevelGroupId") or crow.get("CharGrowthId") or 101)
    max_lv = gamedata.max_level_for_char(cid)
    lv = max(1, int(ch.get("Level") or 1))
    exp = max(0, int(ch.get("Exp") or 0)) + max(0, int(gain_exp or 0))
    while lv < max_lv:
        need = gamedata.char_level_need_exp(lv_group, lv)
        if need <= 0 or exp < need:
            break
        exp -= need
        lv += 1
    if lv >= max_lv:
        exp = 0
    ch["Level"] = lv
    ch["Exp"] = exp
    return roster_repo.upsert_char(account_id, ch)


def char_level_up(account_id: int, char_inven: int, holy_waters: list[dict]) -> dict | None:
    with UnitOfWork(account_id):
        ch = roster_repo.get_char(account_id, char_inven)
        if not ch:
            return None
        gain_exp = 0
        for hw in (holy_waters or []):
            itype = int(hw.get("Type") or 8)
            iid = int(hw.get("Id") or 0)
            cnt = int(hw.get("Count") or 0)
            if cnt > 0:
                economy_repo.consume_item(account_id, itype, iid, cnt)
                gain_exp += gamedata.resource_exp_value(iid) * cnt
        res = _apply_exp(account_id, ch, gain_exp)
        from . import mission_tracker
        mission_tracker.safe_record(account_id, 13, 1)
        if res:
            mission_tracker.safe_sync_char_growth(account_id)
        return res


def _sync_char_min_hp(ch: dict, char_id: int) -> None:
    crow = gamedata.char_row(int(char_id or 0)) or {}
    hv = int(round(float(crow.get("HealthValue") or 0)))
    if hv > 0 and int(ch.get("Hp") or 0) < hv:
        ch["Hp"] = hv


def char_class_up(account_id: int, char_inven: int, items: list[dict] | None = None) -> dict | None:
    with UnitOfWork(account_id):
        ch = roster_repo.get_char(account_id, char_inven)
        if not ch:
            return None
        crow = gamedata.char_row(int(ch.get("Id") or 0)) or {}
        nxt_id = int(crow.get("NextCharId") or 0)
        if not nxt_id:
            return ch
        if items:
            for it in items:
                ct, ci, cc = int(it.get("Type") or 0), int(it.get("Id") or 0), int(it.get("Count") or 0)
                if ct > 0 and cc > 0:
                    economy.consume_currency(account_id, ct, cc, ci)
        else:
            grow = gamedata.char_growth_row(int(crow.get("CharGrowthId") or 0)) or {}
            for ct, ci, cc in zip(
                grow.get("ClassupItemType") or [],
                grow.get("ClassupItemId") or [],
                grow.get("ClassupItemCount") or [],
            ):
                if int(ct or 0) > 0 and int(cc or 0) > 0:
                    economy.consume_currency(account_id, int(ct), int(cc), int(ci or 0))
        ch["Id"] = nxt_id
        _sync_char_min_hp(ch, nxt_id)
        saved = roster_repo.upsert_char(account_id, ch)
        from . import mission_tracker
        mission_tracker.safe_sync_char_growth(account_id)
        return saved


def char_growth(account_id: int, char_inven: int, items: list[dict]) -> tuple[dict | None, dict]:
    """综合养成：支持史莱姆升级、单步升星，以及一键跨星级连续拉满。"""
    with UnitOfWork(account_id):
        ch = roster_repo.get_char(account_id, char_inven)
        if not ch:
            return (None, economy.empty_bundle())
        submitted_pool: dict[tuple[int, int], int] = {}
        exp_pool = 0
        for it in (items or []):
            itype = int(it.get("Type") or 8)
            iid = int(it.get("Id") or 0)
            cnt = int(it.get("Count") or 0)
            if cnt <= 0:
                continue
            economy.consume_currency(account_id, itype, cnt, iid)
            key = (itype, iid)
            submitted_pool[key] = submitted_pool.get(key, 0) + cnt
            if itype == 8:
                exp_pool += gamedata.resource_exp_value(iid) * cnt

        cid = int(ch.get("Id") or 0)
        lv = max(1, int(ch.get("Level") or 1))
        exp = max(0, int(ch.get("Exp") or 0))

        for _ in range(10):
            progressed = False
            crow = gamedata.char_row(cid) or {}
            grow = gamedata.char_growth_row(int(crow.get("CharGrowthId") or 101)) or {}
            lv_group = int(grow.get("CharLevelGroupId") or crow.get("CharGrowthId") or 101)
            max_lv = gamedata.max_level_for_char(cid)

            while lv < max_lv and exp_pool > 0:
                need = gamedata.char_level_need_exp(lv_group, lv)
                if need <= 0:
                    break
                remain = max(0, need - exp)
                if exp_pool >= remain:
                    exp_pool -= remain
                    exp = 0
                    lv += 1
                    progressed = True
                else:
                    exp += exp_pool
                    exp_pool = 0
                    progressed = True
                    break

            nxt_id = int(crow.get("NextCharId") or 0)
            if lv >= max_lv and nxt_id > 0:
                reqs = [
                    (int(ct or 0), int(ci or 0), int(cc or 0))
                    for ct, ci, cc in zip(
                        grow.get("ClassupItemType") or [],
                        grow.get("ClassupItemId") or [],
                        grow.get("ClassupItemCount") or [],
                    )
                    if int(ct or 0) > 0 and int(cc or 0) > 0
                ]
                if reqs and all(submitted_pool.get((ct, ci), 0) >= cc for ct, ci, cc in reqs):
                    for ct, ci, cc in reqs:
                        submitted_pool[(ct, ci)] -= cc
                    cid = nxt_id
                    ch["Id"] = cid
                    _sync_char_min_hp(ch, cid)
                    exp = 0
                    progressed = True

            if not progressed:
                break

        final_max_lv = gamedata.max_level_for_char(cid)
        if lv >= final_max_lv:
            exp = 0
        ch["Level"] = lv
        ch["Exp"] = exp
        ch = roster_repo.upsert_char(account_id, ch)
        from . import mission_tracker
        if any(int(it.get("Type") or 8) == 8 and int(it.get("Count") or 0) > 0 for it in (items or [])):
            mission_tracker.safe_record(account_id, 13, 1)
        mission_tracker.safe_sync_char_growth(account_id)
        return (ch, economy.empty_bundle())


def char_awake_active(account_id: int, char_inven: int, items: list[dict] | None = None) -> dict | None:
    from store import repo
    with UnitOfWork(account_id):
        ch = roster_repo.get_char(account_id, char_inven)
        if not ch:
            return None
        for it in (items or []):
            ct, ci, cc = int(it.get("Type") or 0), int(it.get("Id") or 0), int(it.get("Count") or 0)
            if ct > 0 and cc > 0:
                economy.consume_currency(account_id, ct, cc, ci)
        ch["IsAwake"] = True
        saved = roster_repo.upsert_char(account_id, ch)
        uid = gamedata.unique_char_id(int(ch.get("Id") or 0)) or int(ch.get("Id") or 0)
        acct = account_repo.get_account_by_id(account_id) or {}
        sec = dict(repo.get_section(account_id, "roster:awake") or {})
        entry = dict(sec.get(str(uid)) or {
            "UniqueCharId": uid,
            "ImprintSlot1Level": 0,
            "ImprintSlot2Level": 0,
            "ImprintSlot3Level": 0,
            "OwnerIndex": int(acct.get("owner_index") or 0),
        })
        entry["IsAwake"] = True
        sec[str(uid)] = entry
        repo.save_section(account_id, "roster:awake", sec)
        from . import mission_tracker
        mission_tracker.safe_record(account_id, 43, 1)
        return saved


def costume_node_activation(account_id: int, costume_inven: int, node_ids: list[int],
                            items: list[dict] | None = None) -> dict | None:
    with UnitOfWork(account_id):
        cos = roster_repo.get_costume(account_id, costume_inven)
        if not cos:
            return None
        crow = gamedata.costume_row(int(cos.get("Id") or 0)) or {}
        ngid = int(crow.get("CostumeNodeGroupId") or cos.get("Id") or 0)
        owned_nodes = [int(x) for x in (cos.get("PotentialId") or [])]
        new_nodes = [int(nid) for nid in (node_ids or []) if int(nid) not in owned_nodes]
        if items and new_nodes:
            for it in items:
                ct, ci, cc = int(it.get("Type") or 0), int(it.get("Id") or 0), int(it.get("Count") or 0)
                if ct > 0 and cc > 0:
                    economy.consume_currency(account_id, ct, cc, ci)
        for nid_i in new_nodes:
            if not items:
                nrow = gamedata.costume_node_row(ngid, nid_i)
                if nrow:
                    for at, ai, ac in zip(
                        nrow.get("ActiveItemType") or [],
                        nrow.get("ActiveItemId") or [],
                        nrow.get("ActiveItemCount") or [],
                    ):
                        if int(at or 0) > 0 and int(ac or 0) > 0:
                            economy.consume_currency(account_id, int(at), int(ac), int(ai or 0))
            owned_nodes.append(nid_i)
        cos["PotentialId"] = owned_nodes
        saved_cos = roster_repo.upsert_costume(account_id, cos)
        if new_nodes:
            from . import mission_tracker
            mission_tracker.safe_record(account_id, 26, len(new_nodes))
            mission_tracker.safe_record(account_id, 314, len(new_nodes))
        return saved_cos


def eat_food(account_id: int, char_inven: int, items: list[dict]) -> list[dict]:
    """使用食物回复角色生命值。"""
    with UnitOfWork(account_id):
        ch = roster_repo.get_char(account_id, char_inven)
        if not ch:
            chars = roster_repo.list_chars(account_id)
            ch = chars[0] if chars else None
        if not ch:
            return []
        heal = 0
        for it in (items or []):
            iid = int(it.get("Id") or 0)
            cnt = max(0, int(it.get("Count") or 0))
            if cnt > 0:
                economy_repo.consume_item(account_id, int(it.get("Type") or 5), iid, cnt)
                frow = gamedata.food_row(iid) or {}
                heal += max(1, int(frow.get("RecoveryPoint") or 50)) * cnt
        if heal > 0:
            cur_hp = int(ch.get("Hp") or 0)
            max_hp = calc_char_max_hp(account_id, ch)
            ch["Hp"] = min(max(cur_hp, max_hp), max(100, cur_hp + heal))
            ch = roster_repo.upsert_char(account_id, ch)
        return [ch]


# ------------------------------------------------------------------ Phase 3：酒馆招募、复活、天赋栏、刻印与服装强化
def _default_special_scout_ids() -> list[int]:
    """从 MercenaryScoutTable 挑选首批酒馆候选 ID（按表顺序前 5 个）。"""
    rows = gamedata.mercenary_scout_rows()
    return [int(r["Id"]) for r in rows[:5] if int(r.get("Id") or 0)]


def get_scout_info(account_id: int) -> dict:
    from store import repo
    from .clock import next_daily_ms as next_daily
    sec = dict(repo.get_section(account_id, "roster:scout") or {})
    appear = [int(x) for x in (sec.get("appear_ids") or []) if int(x)]
    complete = [int(x) for x in (sec.get("complete_ids") or []) if int(x)]
    if not appear and not complete:
        appear = _default_special_scout_ids()
        with UnitOfWork(account_id):
            sec["appear_ids"] = appear
            sec.setdefault("complete_ids", [])
            sec.setdefault("use_reset_count", 0)
            repo.save_section(account_id, "roster:scout", sec)
    now_ms = int(time.time() * 1000)
    return {
        "AppearCharId": appear,
        "UseResetCount": int(sec.get("use_reset_count") or 0),
        "NextAutoResetTime": next_daily(now_ms),
        "ScoutCompleteCharId": complete,
    }


def _consume_scout_items(account_id: int, row: dict | None, items: list[dict]) -> None:
    if items:
        for it in items:
            ct, ci, cc = int(it.get("Type") or 0), int(it.get("Id") or 0), int(it.get("Count") or 0)
            if ct > 0 and cc > 0:
                economy.consume_currency(account_id, ct, cc, ci)
        return
    if row:
        for ct, ci, cc in zip(
            row.get("PresentItemType") or [],
            row.get("PresentItemId") or [],
            row.get("PresentItemCount") or [],
        ):
            if int(ct or 0) > 0 and int(cc or 0) > 0:
                economy.consume_currency(account_id, int(ct), int(cc), int(ci or 0))


def mercenary_scout(account_id: int, npc_id: int, items: list[dict] | None = None) -> tuple[dict, int]:
    from store import repo
    nid = int(npc_id or 0)
    row = gamedata.mercenary_scout_by_id(nid)
    costume_id = int((row or {}).get("CostumeId") or 0)
    with UnitOfWork(account_id):
        _consume_scout_items(account_id, row, list(items or []))
        if costume_id > 0:
            bundle = economy.grant_rewards(
                account_id,
                [{"Type": economy.REWARD_TYPE_COSTUME, "Id": costume_id, "Count": 1}],
                source=f"mercenary_scout npc={nid} cos={costume_id}",
            )
        elif nid > 0:
            bundle = economy.grant_rewards(
                account_id,
                [{"Type": economy.REWARD_TYPE_CHAR, "Id": nid, "Count": 1}],
                source=f"mercenary_scout char={nid}",
            )
        else:
            bundle = economy.empty_bundle()
        sec = dict(repo.get_section(account_id, "roster:scout") or {})
        complete = [int(x) for x in (sec.get("complete_ids") or []) if int(x)]
        if nid > 0 and nid not in complete:
            complete.append(nid)
        appear = [int(x) for x in (sec.get("appear_ids") or []) if int(x) and int(x) != nid]
        sec["complete_ids"] = complete
        sec["appear_ids"] = appear
        repo.save_section(account_id, "roster:scout", sec)
        from . import mission_tracker
        mission_tracker.safe_record(account_id, 209, 1)
        chars = bundle.get("CharInfo") or []
        first_inven = int(chars[0].get("InvenIndex") or 0) if chars else 0
    return bundle, first_inven


def special_scout_buy(account_id: int, scout_id: int, items: list[dict] | None = None) -> tuple[dict, int]:
    return mercenary_scout(account_id, scout_id, items)


def special_scout_reset(account_id: int) -> dict:
    import random
    from store import repo
    from .clock import next_daily_ms as next_daily
    rows = gamedata.mercenary_scout_rows()
    with UnitOfWork(account_id):
        sec = dict(repo.get_section(account_id, "roster:scout") or {})
        complete = {int(x) for x in (sec.get("complete_ids") or []) if int(x)}
        pool = [int(r["Id"]) for r in rows if int(r.get("Id") or 0) not in complete]
        if not pool:
            pool = [int(r["Id"]) for r in rows if int(r.get("Id") or 0)]
        picked = sorted(random.sample(pool, min(5, len(pool)))) if pool else []
        sec["appear_ids"] = picked
        sec["use_reset_count"] = int(sec.get("use_reset_count") or 0) + 1
        repo.save_section(account_id, "roster:scout", sec)
    return {
        "AppearCharId": picked,
        "NextAutoResetTime": next_daily(int(time.time() * 1000)),
    }


def char_healing(account_id: int, caster_inven: int, char_invens: list[int],
                 food_index: int = 0) -> tuple[list[dict], int]:
    targets = [int(x) for x in (char_invens or []) if int(x)]
    healed: list[dict] = []
    add_exp = 0
    with UnitOfWork(account_id):
        if food_index:
            economy_repo.consume_item_by_inven(account_id, int(food_index), 1)
        ctx = _hp_calc_context(account_id)
        for cinv in targets:
            ch = roster_repo.get_char(account_id, cinv)
            if not ch:
                continue
            max_hp = calc_char_max_hp(account_id, ch, ctx=ctx)
            ch["Hp"] = max(max_hp, int(ch.get("Hp") or 0))
            healed.append(roster_repo.upsert_char(account_id, ch))
        if caster_inven:
            caster = roster_repo.get_char(account_id, int(caster_inven))
            if caster:
                add_exp = 10
                caster["TalentExp"] = int(caster.get("TalentExp") or 0) + add_exp
                roster_repo.upsert_char(account_id, caster)
    return healed, add_exp


def set_char_auto_revive(account_id: int, can_revive: bool, casting_inven: int) -> tuple[bool, int]:
    with UnitOfWork(account_id):
        prof = account_repo.get_profile(account_id)
        extra = dict(prof.get("extra_user") or {})
        extra["CanCharAutoRevive"] = bool(can_revive)
        extra["AutoReviveCastingCharInvenIndex"] = int(casting_inven or 0)
        prof["extra_user"] = extra
        account_repo.upsert_profile(account_id, prof)
    return bool(can_revive), int(casting_inven or 0)


def deck_char_auto_revive(account_id: int, casting_inven: int) -> dict:
    with UnitOfWork(account_id):
        deck = roster_repo.list_deck(account_id, "battle")
        fdeck = roster_repo.list_deck(account_id, "field")
        revived_invens: list[int] = []
        revived_chars: list[dict] = []
        ctx = _hp_calc_context(account_id)
        for row in deck:
            cinv = int(row.get("CharInvenIndex") or 0)
            ch = roster_repo.get_char(account_id, cinv) if cinv else None
            if not ch:
                continue
            max_hp = calc_char_max_hp(account_id, ch, ctx=ctx)
            if int(ch.get("Hp") or 0) <= 0:
                ch["Hp"] = max_hp
                ch = roster_repo.upsert_char(account_id, ch)
                revived_invens.append(cinv)
                revived_chars.append(ch)
        add_exp = 10 if revived_invens else 0
        if casting_inven and add_exp:
            caster = roster_repo.get_char(account_id, int(casting_inven))
            if caster:
                caster["TalentExp"] = int(caster.get("TalentExp") or 0) + add_exp
                roster_repo.upsert_char(account_id, caster)
        prof = account_repo.get_profile(account_id)
        return {
            "DeckInfo": deck,
            "FieldDeckInfo": fdeck,
            "RevivedCharInvenIndex": revived_invens,
            "AutoReviveCharType": 1,
            "ReviveCharInfo": revived_chars,
            "AddTalentExp": add_exp,
            "Catalyst": int(prof.get("catalyst") or 0),
            "CastingCharInvenIndex": int(casting_inven or 0),
        }


def save_talent_slot(account_id: int, char_ids: list[int]) -> list[int]:
    from store import repo
    ids = [int(x) for x in (char_ids or [])]
    with UnitOfWork(account_id):
        repo.save_section(account_id, "roster:talent_slot", {"CharId": ids})
    return ids


def get_talent_slot(account_id: int) -> list[int]:
    from store import repo
    sec = repo.get_section(account_id, "roster:talent_slot") or {}
    return [int(x) for x in (sec.get("CharId") or [])]


def get_char_awake_info(account_id: int) -> list[dict]:
    from store import repo
    acct = account_repo.get_account_by_id(account_id) or {}
    owner = int(acct.get("owner_index") or 0)
    sec = dict(repo.get_section(account_id, "roster:awake") or {})
    by_uid: dict[int, dict] = {}
    for k, v in sec.items():
        uid = int(v.get("UniqueCharId") or k or 0)
        if uid > 0:
            by_uid[uid] = dict(v)
    for ch in roster_repo.list_chars(account_id):
        if ch.get("IsAwake"):
            uid = gamedata.unique_char_id(int(ch.get("Id") or 0)) or int(ch.get("Id") or 0)
            if uid > 0 and uid not in by_uid:
                by_uid[uid] = {
                    "UniqueCharId": uid,
                    "ImprintSlot1Level": 0,
                    "ImprintSlot2Level": 0,
                    "ImprintSlot3Level": 0,
                    "IsAwake": True,
                    "OwnerIndex": owner,
                }
    return [by_uid[u] for u in sorted(by_uid)]


def char_imprint_level_up(account_id: int, char_inven: int, level_up_info: list[dict],
                          items: list[dict] | None = None) -> dict | None:
    from store import repo
    with UnitOfWork(account_id):
        ch = roster_repo.get_char(account_id, int(char_inven))
        if not ch:
            return None
        for it in (items or []):
            ct, ci, cc = int(it.get("Type") or 0), int(it.get("Id") or 0), int(it.get("Count") or 0)
            if ct > 0 and cc > 0:
                economy.consume_currency(account_id, ct, cc, ci)
        uid = gamedata.unique_char_id(int(ch.get("Id") or 0)) or int(ch.get("Id") or 0)
        acct = account_repo.get_account_by_id(account_id) or {}
        sec = dict(repo.get_section(account_id, "roster:awake") or {})
        entry = dict(sec.get(str(uid)) or {
            "UniqueCharId": uid,
            "ImprintSlot1Level": 0,
            "ImprintSlot2Level": 0,
            "ImprintSlot3Level": 0,
            "IsAwake": bool(ch.get("IsAwake", False)),
            "OwnerIndex": int(acct.get("owner_index") or 0),
        })
        for info in (level_up_info or []):
            slot = int(info.get("Slot") or 0)
            target = int(info.get("TargetLevel") or 0)
            if slot in (1, 2, 3):
                fk = f"ImprintSlot{slot}Level"
                cur = int(entry.get(fk) or 0)
                entry[fk] = max(cur, target) if target > 0 else (cur + 1)
        sec[str(uid)] = entry
        repo.save_section(account_id, "roster:awake", sec)
        from . import mission_tracker
        mission_tracker.safe_record(account_id, 42, max(1, len(level_up_info or [])))
        return entry


def costume_upgrade(account_id: int, costume_inven: int, items: list[dict] | None = None) -> dict | None:
    with UnitOfWork(account_id):
        cos = roster_repo.get_costume(account_id, int(costume_inven))
        if not cos:
            return None
        for it in (items or []):
            ct, ci, cc = int(it.get("Type") or 0), int(it.get("Id") or 0), int(it.get("Count") or 0)
            if ct > 0 and cc > 0:
                economy.consume_currency(account_id, ct, cc, ci)
        crow = gamedata.costume_row(int(cos.get("Id") or 0)) or {}
        max_lv = int(crow.get("MaxLevel") or 5)
        cur_lv = int(cos.get("Level") or 0)
        if cur_lv < max_lv:
            cos["Level"] = cur_lv + 1
            cos = roster_repo.upsert_costume(account_id, cos)
            from . import mission_tracker
            mission_tracker.safe_record(account_id, 104, sub_type=int(cos.get("Id") or 0), set_value=cur_lv + 1)
        return cos


def costume_potential_connect(account_id: int, connect_list: list[dict]) -> list[dict]:
    updated: list[dict] = []
    with UnitOfWork(account_id):
        for item in (connect_list or []):
            cinv = int(item.get("InvenIndex") or 0)
            cid = int(item.get("CostumeId") or 0)
            ch = roster_repo.get_char(account_id, cinv) if cinv else None
            if not ch:
                continue
            ch["ConnectPotentialCostume"] = cid
            updated.append(roster_repo.upsert_char(account_id, ch))
    return updated


def costume_skill_potential_lock(account_id: int, costume_inven: int, node_id: int, is_lock: int) -> dict | None:
    nid = int(node_id or 0)
    with UnitOfWork(account_id):
        cos = roster_repo.get_costume(account_id, int(costume_inven))
        if not cos:
            return None
        locks = [int(x) for x in (cos.get("PotentialLockId") or []) if int(x)]
        if int(is_lock or 0) > 0:
            if nid > 0 and nid not in locks:
                locks.append(nid)
        else:
            locks = [x for x in locks if x != nid]
        cos["PotentialLockId"] = sorted(locks)
        return roster_repo.upsert_costume(account_id, cos)


def save_field_deck(account_id: int, rows: list[dict]) -> None:
    with UnitOfWork(account_id):
        if rows:
            kept = _valid_deck_rows(account_id, rows)
            roster_repo.replace_deck(account_id, "field", kept)


def set_control_deck_type(account_id: int, deck_type: int) -> None:
    with UnitOfWork(account_id):
        account_repo.set_control_deck_type(account_id, int(deck_type or 0))


def default_preset_slots(account_id: int, slots: int) -> list[dict]:
    deck = roster_repo.list_deck(account_id, "battle")
    chars = {int(c["InvenIndex"]): c for c in roster_repo.list_chars(account_id)}
    costumes = roster_repo.list_costumes(account_id)
    by_use_char = {int(c.get("UseChar") or 0): int(c["InvenIndex"]) for c in costumes if int(c.get("UseChar") or 0)}
    out: list[dict] = []
    for i in range(slots):
        p = {"Slot": i, "PresetName": f"Preset {i + 1}" if i else "Default"}
        if i == 0:
            entries = []
            for d in deck:
                cinv = int(d.get("CharInvenIndex") or 0)
                entry = {"DeckBaseInfo": {
                    "CharInvenIndex": cinv,
                    "Position": int(d.get("Position") or 0),
                    "Sequence": int(d.get("Sequence") or 0),
                }}
                cos = int((chars.get(cinv) or {}).get("UseCostume") or 0) or by_use_char.get(cinv, 0)
                if cos:
                    entry["CostumeInvenIndex"] = cos
                entries.append(entry)
            p["DeckInfo"] = entries
        out.append(p)
    return out


def save_preset(account_id: int, info: dict) -> None:
    if isinstance(info, dict):
        with UnitOfWork(account_id):
            roster_repo.upsert_preset(account_id, info)
            print(f"[PresetSave] account={account_id} slot={info.get('Slot')} name={info.get('PresetName')}")


def change_preset_info(account_id: int, req_data: dict) -> None:
    slot = int(req_data.get("Slot") or 0)
    with UnitOfWork(account_id):
        cur = roster_repo.get_preset(account_id, slot)
        if cur is None:
            prof = account_repo.get_profile(account_id)
            defaults = default_preset_slots(account_id, max(1, int(prof.get("preset_slot") or 5)))
            cur = next((copy.deepcopy(d) for d in defaults if int(d.get("Slot") or 0) == slot), {"Slot": slot})
        if "PresetName" in req_data:
            cur["PresetName"] = str(req_data.get("PresetName") or "")
        if "PresetResourceId" in req_data:
            cur["PresetResourceId"] = int(req_data.get("PresetResourceId") or 0)
        if "PresetResourceColor" in req_data:
            cur["PresetResourceColor"] = int(req_data.get("PresetResourceColor") or 0)
        roster_repo.upsert_preset(account_id, cur)


def delete_presets(account_id: int, slots: list[int]) -> None:
    if not slots:
        return
    with UnitOfWork(account_id):
        for sl in slots:
            s = int(sl)
            roster_repo.upsert_preset(account_id, {
                "Slot": s,
                "PresetName": f"Preset {s + 1}" if s else "Default",
                "DeckInfo": [],
            })


def use_preset(account_id: int, slot: int) -> list[dict]:
    with UnitOfWork(account_id):
        preset = roster_repo.get_preset(account_id, slot)
        if preset is None:
            prof = account_repo.get_profile(account_id)
            defaults = default_preset_slots(account_id, max(1, int(prof.get("preset_slot") or 5)))
            preset = next((d for d in defaults if int(d.get("Slot") or 0) == slot), {})
        invens = {int(c["InvenIndex"]) for c in roster_repo.list_chars(account_id)}
        deck_rows: list[dict] = []
        for item in (preset.get("DeckInfo") or []):
            base = item.get("DeckBaseInfo") or {}
            cinv = int(base.get("CharInvenIndex") or 0)
            if cinv in invens:
                deck_rows.append({
                    "CharInvenIndex": cinv,
                    "Position": int(base.get("Position") or 0),
                    "Sequence": int(base.get("Sequence") or 0),
                })
        if deck_rows:
            roster_repo.replace_deck(account_id, "battle", deck_rows)
            return deck_rows
        return roster_repo.list_deck(account_id, "battle")
