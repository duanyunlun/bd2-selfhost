# -*- coding: utf-8 -*-
"""料理、炼金、天赋技能与道具仓库/扩容领域服务。"""
from __future__ import annotations

import gamedata
from store.repos import account_repo, economy_repo, roster_repo
from store.uow import UnitOfWork

from .currencies import (
    REWARD_TYPE_CATALYST,
    REWARD_TYPE_COOKING_RECIPE,
    REWARD_TYPE_FOOD,
    REWARD_TYPE_FREE_JEWELRY,
    _now_ms,
    consume_currency,
)
from .equipment import _find_char
from .rewards import _pictorial_entry_for_item, grant_rewards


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
        from domain import mission_tracker
        mission_tracker.safe_record(account_id, 6, cnt, sub_type=7)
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
        is_new_recipe = rid not in economy_repo.list_recipe_ids(account_id)
        if is_new_recipe:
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
        out = {
            "InvenIndex": int(added["InvenIndex"]),
            "Id": res_id,
            "Type": REWARD_TYPE_FOOD,
            "Count": res_cnt,
            "TimeValue": _now_ms(),
        }
        if is_new_recipe:
            pic = _pictorial_entry_for_item(REWARD_TYPE_COOKING_RECIPE, rid)
            if pic:
                out["PictorialbookInfo"] = pic
        from domain import mission_tracker
        mission_tracker.safe_record(account_id, 6, 1, sub_type=7)
        return out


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
        from domain import mission_tracker
        mission_tracker.safe_record(account_id, 6, cnt, sub_type=8)
    return ([produced], add_exp)


def alchemy_batch(
    account_id: int,
    char_inven: int,
    alchemy_id: int,
    count: int = 1,
    use_items: list[dict] | None = None,
) -> tuple[list[dict], int]:
    """多阶炼金合成（AlchemyBatch）：递归补齐可由下阶材料升阶合成的中间材料并原子扣费。"""
    _ = use_items
    root_row = gamedata.alchemy_row(alchemy_id)
    if not root_row:
        return ([], 0)
    cnt = max(1, int(count or 1))
    with UnitOfWork(account_id):
        ch = _find_char(account_id, char_inven)
        talent_group = gamedata.cooking_talent_group_for_char(int(ch["Id"])) if ch else 805
        avail: dict[tuple[int, int], int] = {}
        for it in economy_repo.list_items(account_id):
            c = int(it.get("Count") or 0)
            if c > 0:
                key = (int(it.get("Type") or 0), int(it.get("Id") or 0))
                avail[key] = avail.get(key, 0) + c

        consume_map: dict[tuple[int, int], int] = {}
        total_cat = 0
        total_exp = 0

        def _plan_step(step_row: dict, step_crafts: int, depth: int = 0) -> None:
            nonlocal total_cat, total_exp
            if depth > 10 or step_crafts <= 0:
                return
            step_lv = max(1, int(step_row.get("TalentLevel") or 1))
            cat_per, exp_per = gamedata.talent_skill_catalyst(talent_group, step_lv)
            total_cat += cat_per * step_crafts
            total_exp += exp_per * step_crafts
            m_types = step_row.get("MaterialItemType") or []
            m_ids = step_row.get("MaterialItemId") or []
            m_cnts = step_row.get("MaterialItemCount") or []
            for mt, mi, mc in zip(m_types, m_ids, m_cnts):
                mt_i, mi_i = int(mt or 0), int(mi or 0)
                need = int(mc or 0) * step_crafts
                if mt_i <= 0 or need <= 0:
                    continue
                parent = gamedata.alchemy_upgrade_by_result(mt_i, mi_i)
                if parent is not None:
                    have = avail.get((mt_i, mi_i), 0)
                    take = min(have, need)
                    if take > 0:
                        avail[(mt_i, mi_i)] = have - take
                        consume_map[(mt_i, mi_i)] = consume_map.get((mt_i, mi_i), 0) + take
                    rem = need - take
                    if rem > 0:
                        out_per = max(1, int(parent.get("ResultItemCount") or 1))
                        parent_crafts = (rem + out_per - 1) // out_per
                        _plan_step(parent, parent_crafts, depth + 1)
                else:
                    consume_map[(mt_i, mi_i)] = consume_map.get((mt_i, mi_i), 0) + need
                    avail[(mt_i, mi_i)] = avail.get((mt_i, mi_i), 0) - need

        _plan_step(root_row, cnt, 0)

        if total_cat > 0:
            consume_currency(account_id, REWARD_TYPE_CATALYST, total_cat)
        for (mt_i, mi_i), qty in consume_map.items():
            if qty > 0:
                consume_currency(account_id, mt_i, qty, mi_i)

        res_type = int(root_row.get("ResultItemType") or 8)
        res_id = int(root_row.get("ResultItemId") or 0)
        res_cnt = max(1, int(root_row.get("ResultItemCount") or 1)) * cnt
        added = economy_repo.add_item(
            account_id, res_type, res_id, res_cnt,
            next_inven_fn=lambda: account_repo.next_inven_index(account_id),
        )
        if ch and total_exp > 0:
            ch["TalentExp"] = int(ch.get("TalentExp") or 0) + total_exp
            roster_repo.upsert_char(account_id, ch)
        produced = {
            "InvenIndex": int(added["InvenIndex"]),
            "Id": res_id,
            "Type": res_type,
            "Count": res_cnt,
            "TimeValue": _now_ms(),
        }
        from domain import mission_tracker
        mission_tracker.safe_record(account_id, 6, cnt, sub_type=8)
    return ([produced], total_exp)


_TIMED_FIELD_TALENT_TYPES = frozenset({2, 6, 12, 13, 17})


def talent_skill_use(account_id: int, char_inven: int, object_ids: list[int] | None = None,
                     pack_id: int = 0, food_index: int = 0) -> dict:
    """使用地图天赋技能：扣减特效药、增加天赋经验、计算持续时间/冷却并可拾取目标交互物。"""
    from store import repo
    with UnitOfWork(account_id):
        ch = _find_char(account_id, char_inven) if char_inven > 0 else None
        if not ch and food_index > 0:
            economy_repo.consume_item_by_inven(account_id, int(food_index), 1)
        tgroup = gamedata.cooking_talent_group_for_char(int(ch["Id"])) if ch else 101
        tlv = max(1, int(ch.get("TalentLevel") or 1)) if ch else 1
        cat_cost, add_exp = gamedata.talent_skill_catalyst(tgroup, tlv) if ch else (0, 0)
        if cat_cost > 0:
            consume_currency(account_id, REWARD_TYPE_CATALYST, cat_cost)
        if ch and add_exp > 0:
            ch["TalentExp"] = int(ch.get("TalentExp") or 0) + add_exp
            roster_repo.upsert_char(account_id, ch)

        end_time_ms = 0
        cool_time = 0
        skill_row = gamedata.talent_skill_row(tgroup, tlv)
        if skill_row:
            ctype = int(skill_row.get("ClassType") or 0)
            vlist = skill_row.get("ValueList") or []
            if ctype in _TIMED_FIELD_TALENT_TYPES and len(vlist) >= 2 and float(vlist[1] or 0.0) > 0:
                dur_sec = max(1, int(round(float(vlist[1]))))
                end_time_ms = _now_ms() + dur_sec * 1000
                cool_time = dur_sec

        sec = dict(repo.get_section(account_id, "talent:skills") or {})
        rec = dict(sec.get(str(tgroup)) or {})
        use_count = int(rec.get("UseCount") or 0) + 1
        rec.update({
            "GroupId": tgroup,
            "EndTime": end_time_ms,
            "CoolTime": cool_time,
            "UseCount": use_count,
        })
        sec[str(tgroup)] = rec
        repo.save_section(account_id, "talent:skills", sec)
        from domain import mission_tracker
        mission_tracker.safe_record(account_id, 6, 1)

        items: list[dict] = []
        if object_ids and pack_id > 0:
            for oid in object_ids:
                entries = gamedata.field_object_rewards(pack_id, int(oid))
                if entries:
                    b = grant_rewards(account_id, entries, source=f"talent_skill pack{pack_id}/{oid}")
                    items.extend(b.get("ItemInfo") or [])
        return {
            "TalentSkillInfo": {
                "GroupId": tgroup,
                "EndTime": end_time_ms,
                "CoolTime": cool_time,
                "UseCount": use_count,
            },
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
        from domain import mission_tracker
        mission_tracker.safe_record(account_id, 29, 1, sub_type=tid, param=cur_lv + 1)
        mission_tracker.safe_record(account_id, 220, 1)
    return []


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
            key = f"{t}:{i}"
            existing = sec.get(key)
            if existing is not None:
                existing["Count"] = int(existing.get("Count") or 0) + int(it.get("Count") or 0)
            else:
                row = dict(it)
                row["InvenIndex"] = inven
                sec[key] = row
        repo.save_section(account_id, "storage:items", sec)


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

