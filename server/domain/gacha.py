# -*- coding: utf-8 -*-
"""抽卡系统领域服务：查表卡池、保底计数、自选池、抽卡日志与点数兑换（全部按 account_id 持久化）。"""
from __future__ import annotations

import copy
import random
import time

import gamedata
import live_ops
from store import repo
from store.repos import account_repo
from store.uow import UnitOfWork

from . import economy

SEC_USER = "gacha:user"
SEC_FIXED = "gacha:fixed"
SEC_SELECTION = "gacha:selection"
SEC_LOG = "gacha:log"

DEFAULT_CHAR_ID = 6090
DEFAULT_EXCHANGE_COST = 200
MAX_LOG_ENTRIES = 200


def _now_ms() -> int:
    return int(time.time() * 1000)


def _load_dict(aid: int, sec: str) -> dict:
    d = repo.get_section(aid, sec)
    return copy.deepcopy(d) if isinstance(d, dict) else {}


def _load_list(aid: int, sec: str) -> list:
    d = repo.get_section(aid, sec)
    return copy.deepcopy(d) if isinstance(d, list) else []


def _default_user_entry(group_id: int) -> dict:
    return {
        "GroupId": int(group_id),
        "Point": 0,
        "TotalBuyCount": 0,
        "OneFreePickCount": 0,
        "OneCashPickCount": 0,
        "TenFreePickCount": 0,
        "TenCashPickCount": 0,
        "ExchangeItemCount": 0,
        "ExchangeMileageCount": 0,
    }


def _default_total_count(log_type: int) -> dict:
    return {
        "GachaLogType": int(log_type),
        "Char5PickUpCostume": 0,
        "Char5Costume": 0,
        "Char4Costume": 0,
        "Char3Costume": 0,
        "Char5PickUpEquip4": 0,
        "Char5Equip4": 0,
        "Char5Equip3": 0,
        "Char4Equip4": 0,
        "Char4Equip3": 0,
        "Char4Equip2": 0,
        "Char3Equip4": 0,
        "Char3Equip3": 0,
        "Char3Equip2": 0,
    }


def _resolve_banner_and_table(req_id: int, buy_type: int = 1) -> tuple[dict | None, dict | None, int]:
    """兼容请求传 GachaTable.Id 或直接传 GachaGroupTable.Id。"""
    rid = int(req_id or 0)
    gt = gamedata.gacha_table_row(rid) if rid else None
    gg = gamedata.gacha_group_by_gacha_id(rid) if rid else None
    if gg is None and rid:
        gg = gamedata.gacha_group_row(rid)
    if gt is None and gg is not None:
        tid_key = "TenTimeGachaId" if int(buy_type or 1) in (2, 4) else "OneTimeGachaId"
        fallback_tid = int(gg.get(tid_key) or gg.get("OneTimeGachaId") or gg.get("TenTimeGachaId") or 0)
        if fallback_tid:
            gt = gamedata.gacha_table_row(fallback_tid)
    group_id = int((gg or {}).get("Id") or rid or 1)
    return gg, gt, group_id


def get_gacha_info(account_id: int) -> dict:
    cfg = live_ops.get_gacha_config()
    if not cfg.get("enabled", True):
        return {
            "ScheduleInfo": [],
            "GachaUserInfo": [],
            "GachaFixedInfo": [],
            "GachaSelectionInfo": [],
        }

    schedules = live_ops.active_gacha_schedules(_now_ms())
    users = _load_dict(account_id, SEC_USER)
    fixed_map = _load_dict(account_id, SEC_FIXED)
    selections = _load_list(account_id, SEC_SELECTION)

    # 确保所有上架卡池都有对应的用户状态条目
    user_list: list[dict] = []
    seen_groups: set[int] = set()
    for sc in schedules:
        gid = int(sc["GroupId"])
        seen_groups.add(gid)
        user_list.append(users.get(str(gid), _default_user_entry(gid)))
    for k, u in sorted(users.items()):
        gid = int(u.get("GroupId") or k or 0)
        if gid and gid not in seen_groups:
            seen_groups.add(gid)
            user_list.append(u)

    fixed_list = [fixed_map[k] for k in sorted(fixed_map)]
    return {
        "ScheduleInfo": schedules,
        "GachaUserInfo": user_list,
        "ScheduleEndExchangePoint": 0,
        "GachaFixedInfo": fixed_list,
        "GachaSelectionInfo": selections,
        "GachaSelectionChangeCountInfo": [],
        "StepUpScheduleInfo": [],
        "StepUpUserInfo": [],
        "ResemaraPreviewItemInfo": [],
    }


def _consume_gacha_cost(account_id: int, gt: dict | None, count: int,
                        use_tickets: list[dict] | None) -> list[dict]:
    """非免费模式下优先扣除抽卡券，不足再扣除钻石。"""
    decreased: list[dict] = []
    if use_tickets:
        for t in use_tickets:
            tt = int(t.get("Type") or 8)
            ti = int(t.get("Id") or 1000)
            tc = int(t.get("Count") or 0)
            if tc > 0:
                economy.consume_currency(account_id, tt, tc, ti)
                decreased.append({"Type": tt, "Id": ti, "Count": tc})
        return decreased

    ticket_ids = [int(x) for x in ((gt or {}).get("GachaTicketId") or []) if int(x) > 0]
    from store.repos import economy_repo
    for tid in ticket_ids:
        have = economy_repo.item_count(account_id, 8, tid)
        if have >= count:
            economy.consume_currency(account_id, 8, count, tid)
            return [{"Type": 8, "Id": tid, "Count": count}]

    ptype = int((gt or {}).get("PriceType") or 3)
    pcost = int((gt or {}).get("PriceCount") or (200 * count))
    if pcost > 0:
        economy.consume_currency(account_id, ptype, pcost, int((gt or {}).get("PriceId") or 0))
        decreased.append({"Type": ptype, "Id": int((gt or {}).get("PriceId") or 0), "Count": pcost})
    return decreased


def _pick_costume_for_grade(
    grade: int,
    pools: dict[int, list[int]],
    pickup_id: int,
    selection_ids: list[int],
    totals_row: dict,
    *,
    is_pity: bool = False,
) -> tuple[int, bool]:
    """按星级与保底选出具体服装 ID；返回 (costume_id, is_pickup)。"""
    if grade == 5:
        if selection_ids:
            chosen = random.choice(selection_ids)
            totals_row["Char5Costume"] = int(totals_row.get("Char5Costume") or 0) + 1
            return int(chosen), False
        if pickup_id > 0 and (is_pity or random.random() < 0.5):
            totals_row["Char5PickUpCostume"] = int(totals_row.get("Char5PickUpCostume") or 0) + 1
            return pickup_id, True
        totals_row["Char5Costume"] = int(totals_row.get("Char5Costume") or 0) + 1
        cands = pools.get(5) or ([pickup_id] if pickup_id else [6090])
        return int(random.choice(cands)), False
    if grade == 4:
        totals_row["Char4Costume"] = int(totals_row.get("Char4Costume") or 0) + 1
        cands = pools.get(4) or [6090]
        return int(random.choice(cands)), False
    totals_row["Char3Costume"] = int(totals_row.get("Char3Costume") or 0) + 1
    cands = pools.get(3) or pools.get(4) or [6090]
    return int(random.choice(cands)), False


def _pick_equip_for_grade(
    grade: int,
    pools: dict[int, list[int]],
    pickup_id: int,
    selection_ids: list[int],
    totals_row: dict,
    *,
    is_pity: bool = False,
) -> tuple[int, bool]:
    if grade == 4:
        if selection_ids:
            chosen = random.choice(selection_ids)
            totals_row["Char5Equip4"] = int(totals_row.get("Char5Equip4") or 0) + 1
            return int(chosen), False
        if pickup_id > 0 and (is_pity or random.random() < 0.5):
            totals_row["Char5PickUpEquip4"] = int(totals_row.get("Char5PickUpEquip4") or 0) + 1
            return pickup_id, True
        totals_row["Char5Equip4"] = int(totals_row.get("Char5Equip4") or 0) + 1
        cands = pools.get(4) or ([pickup_id] if pickup_id else [])
        return int(random.choice(cands)), False
    if grade == 3:
        totals_row["Char4Equip3"] = int(totals_row.get("Char4Equip3") or 0) + 1
        cands = pools.get(3) or pools.get(4) or []
        return int(random.choice(cands)), False
    totals_row["Char3Equip2"] = int(totals_row.get("Char3Equip2") or 0) + 1
    cands = pools.get(2) or pools.get(3) or []
    return int(random.choice(cands)), False


def _bump_fixed(fixed_map: dict, fixed_id: int, ftype: int, reset: bool) -> dict:
    key = f"{fixed_id}:{ftype}"
    entry = fixed_map.get(key) or {"FixedId": fixed_id, "Type": ftype, "Count": 0, "ApplySortId": 0}
    entry["Count"] = 0 if reset else (int(entry.get("Count") or 0) + 1)
    fixed_map[key] = entry
    return entry


def buy_gacha(
    account_id: int,
    gacha_id: int,
    buy_type: int = 1,
    use_tickets: list[dict] | None = None,
    element_type: int = 0,
) -> dict:
    cfg = live_ops.get_gacha_config()
    if not cfg.get("enabled", True):
        raise ValueError("Gacha is disabled")

    gg, gt, group_id = _resolve_banner_and_table(gacha_id, buy_type)
    count = int((gt or {}).get("GachaCount") or (10 if int(buy_type or 1) in (2, 4) else 1))
    count = max(1, min(100, count))
    gtype = int((gg or {}).get("GachaType") or 1)
    pickup_id = int((gg or {}).get("PickUpItemId") or 0)
    fixed_id = int((gg or {}).get("FixedId") or 1)
    is_infinite = int((gg or {}).get("GachaSubType") or 0) == 3
    point_per = 0 if is_infinite else int((gg or {}).get("PointCount") or 1)
    rate_mult = max(0.01, float(cfg.get("rate_multiplier") or 1.0))

    fixed_cfg = gamedata.gacha_fixed_row(fixed_id) or {
        "G5CostumeFixedCount": 100,
        "G4CostumeFixedCount": 10,
        "G4EquipFixedCount": 100,
        "G3EquipFixedCount": 10,
    }
    mode = str(cfg.get("mode") or "table")
    log_type = 2 if gtype == 2 else 1

    with UnitOfWork(account_id):
        decreased: list[dict] = []
        if not cfg.get("free", True) and not is_infinite:
            decreased = _consume_gacha_cost(account_id, gt, count, use_tickets)

        users = _load_dict(account_id, SEC_USER)
        fixed_map = _load_dict(account_id, SEC_FIXED)
        selections = _load_list(account_id, SEC_SELECTION)
        log_doc = _load_dict(account_id, SEC_LOG)
        logs = list(log_doc.get("logs") or [])
        totals = dict(log_doc.get("totals") or {})
        totals_row = dict(totals.get(str(log_type)) or _default_total_count(log_type))

        sel_ids = [
            int(s.get("ItemId") or 0)
            for s in selections
            if int(s.get("GroupId") or 0) == group_id and int(s.get("ItemId") or 0) > 0
        ]

        reward_entries: list[dict] = []
        touched_fixed: dict[str, dict] = {}
        new_sorts: list[int] = []
        sel_sorts: list[int] = []

        if is_infinite:
            prev_doc = _load_dict(account_id, "qol:gacha_preview")
            last_prev = prev_doc.get("last_preview") or {}
            prev_cos: list[dict] = []
            for c_row in (last_prev.get("CostumeInfo") or []):
                cid = int(c_row.get("Id") or 0)
                c_meta = gamedata.costume_row(cid) if cid > 0 else None
                uid = int((c_meta or {}).get("UseUniqueCharId") or 0)
                if c_meta and uid > 0 and gamedata.base_char_for_unique(uid) is not None:
                    prev_cos.append({"Type": economy.REWARD_TYPE_COSTUME, "Id": cid, "Count": 1})
            prev_eq: list[dict] = []
            for e_row in (last_prev.get("EquipInfo") or []):
                eid = int(((e_row.get("BaseInfo") or {}).get("Id")) or 0)
                eq_meta = gamedata.equip_row(eid) if eid > 0 else None
                puid = int((eq_meta or {}).get("PrivateUniqueCharId") or 0)
                if eq_meta and puid > 0 and gamedata.base_char_for_unique(puid) is not None:
                    prev_eq.append({"Type": economy.REWARD_TYPE_EQUIP, "Id": eid, "Count": 1})
            if len(prev_cos) == 5 and len(prev_eq) == 5:
                reward_entries.extend(prev_cos)
                reward_entries.extend(prev_eq)
            else:
                cpools = gamedata.gacha_costume_pools()
                epools = gamedata.gacha_equip_pools()
                for g_k, k_n, fb_c in ((5, 1, 101), (4, 2, 1501), (3, 2, 901)):
                    pool = list(cpools.get(g_k) or [fb_c])
                    chosen = random.sample(pool, k_n) if len(pool) >= k_n else [random.choice(pool) for _ in range(k_n)]
                    for cid in chosen:
                        reward_entries.append({"Type": economy.REWARD_TYPE_COSTUME, "Id": int(cid), "Count": 1})
                for g_k, k_n, fb_e in ((4, 1, 943001), (3, 2, 933001), (2, 2, 923001)):
                    pool = list(epools.get(g_k) or [fb_e])
                    chosen = random.sample(pool, k_n) if len(pool) >= k_n else [random.choice(pool) for _ in range(k_n)]
                    for eid in chosen:
                        reward_entries.append({"Type": economy.REWARD_TYPE_EQUIP, "Id": int(eid), "Count": 1})
            prev_doc.pop("last_preview", None)
            repo.save_section(account_id, "qol:gacha_preview", prev_doc)
            prof = account_repo.get_profile(account_id)
            extra_user = dict(prof.get("extra_user") or {})
            if not extra_user.get("IsFirstGacha"):
                extra_user["IsFirstGacha"] = True
                prof["extra_user"] = extra_user
                account_repo.upsert_profile(account_id, prof)
            new_sorts = list(range(len(reward_entries)))
        elif mode == "fixed":
            fixed_cid = int(cfg.get("fixed_char_id") or DEFAULT_CHAR_ID)
            for idx in range(count):
                reward_entries.append({"Type": economy.REWARD_TYPE_CHAR, "Id": fixed_cid, "Count": 1})
                new_sorts.append(idx)
        elif gtype == 2:
            # 专武池
            eq_pools = gamedata.gacha_equip_pools()
            g4_limit = max(1, int(fixed_cfg.get("G4EquipFixedCount") or 100))
            g3_limit = max(1, int(fixed_cfg.get("G3EquipFixedCount") or 10))
            p_ur = min(0.90, 0.05 * rate_mult)
            p_sr = min(0.95 - p_ur, 0.15)
            for idx in range(count):
                e4 = _bump_fixed(fixed_map, fixed_id, 4, False)
                e3 = _bump_fixed(fixed_map, fixed_id, 3, False)
                is_pity = int(e4["Count"]) >= g4_limit
                if is_pity:
                    grade = 4
                elif int(e3["Count"]) >= g3_limit:
                    grade = 4 if random.random() < p_ur else 3
                else:
                    r = random.random()
                    if r < p_ur:
                        grade = 4
                    elif r < p_ur + p_sr:
                        grade = 3
                    else:
                        grade = 2
                if grade >= 4:
                    e4 = _bump_fixed(fixed_map, fixed_id, 4, True)
                    e3 = _bump_fixed(fixed_map, fixed_id, 3, True)
                elif grade == 3:
                    e3 = _bump_fixed(fixed_map, fixed_id, 3, True)
                touched_fixed[f"{fixed_id}:4"] = e4
                touched_fixed[f"{fixed_id}:3"] = e3
                eq_id, _is_up = _pick_equip_for_grade(
                    grade, eq_pools, pickup_id, sel_ids, totals_row, is_pity=is_pity,
                )
                if eq_id > 0:
                    reward_entries.append({"Type": economy.REWARD_TYPE_EQUIP, "Id": eq_id, "Count": 1})
                    if eq_id in sel_ids:
                        sel_sorts.append(idx)
                    new_sorts.append(idx)
        else:
            # 服装池
            cos_pools = gamedata.gacha_costume_pools()
            g5_limit = max(1, int(fixed_cfg.get("G5CostumeFixedCount") or 100))
            g4_limit = max(1, int(fixed_cfg.get("G4CostumeFixedCount") or 10))
            p5 = min(0.90, 0.03 * rate_mult)
            p4 = min(0.95 - p5, 0.14)
            for idx in range(count):
                c5 = _bump_fixed(fixed_map, fixed_id, 1, False)
                c4 = _bump_fixed(fixed_map, fixed_id, 2, False)
                is_pity = int(c5["Count"]) >= g5_limit
                if is_pity:
                    grade = 5
                elif int(c4["Count"]) >= g4_limit:
                    grade = 5 if random.random() < p5 else 4
                else:
                    r = random.random()
                    if r < p5:
                        grade = 5
                    elif r < p5 + p4:
                        grade = 4
                    else:
                        grade = 3
                if grade >= 5:
                    c5 = _bump_fixed(fixed_map, fixed_id, 1, True)
                    c4 = _bump_fixed(fixed_map, fixed_id, 2, True)
                elif grade == 4:
                    c4 = _bump_fixed(fixed_map, fixed_id, 2, True)
                touched_fixed[f"{fixed_id}:1"] = c5
                touched_fixed[f"{fixed_id}:2"] = c4
                cos_id, _is_up = _pick_costume_for_grade(
                    grade, cos_pools, pickup_id, sel_ids, totals_row, is_pity=is_pity,
                )
                reward_entries.append({"Type": economy.REWARD_TYPE_COSTUME, "Id": cos_id, "Count": 1})
                if cos_id in sel_ids:
                    sel_sorts.append(idx)
                new_sorts.append(idx)

        bundle = economy.grant_rewards(
            account_id, reward_entries,
            source=f"gacha group={group_id} id={gacha_id} x{count}",
        )

        # 更新 GachaUserInfo
        get_point = count * point_per
        u = dict(users.get(str(group_id)) or _default_user_entry(group_id))
        u["Point"] = int(u.get("Point") or 0) + get_point
        u["TotalBuyCount"] = int(u.get("TotalBuyCount") or 0) + count
        if count >= 10:
            u["TenFreePickCount"] = int(u.get("TenFreePickCount") or 0) + 1
        else:
            u["OneFreePickCount"] = int(u.get("OneFreePickCount") or 0) + 1
        users[str(group_id)] = u
        repo.save_section(account_id, SEC_USER, users)
        repo.save_section(account_id, SEC_FIXED, fixed_map)

        # 写入抽卡记录与统计
        fixed_list = [touched_fixed[k] for k in sorted(touched_fixed)]
        logs.insert(0, {
            "GachaGroupId": group_id,
            "GachaId": int((gt or {}).get("Id") or gacha_id or 0),
            "BuyType": int(buy_type or 1),
            "GachaCount": count,
            "GetPoint": get_point,
            "GachaType": gtype,
            "PickupItemId": pickup_id,
            "GachaFixedInfo": fixed_list,
            "RewardInfoBundle": bundle,
            "NewSort": new_sorts,
            "SelectionSort": sel_sorts,
            "DecreaseItemInfo": decreased,
            "LogTime": _now_ms(),
        })
        totals[str(log_type)] = totals_row
        repo.save_section(account_id, SEC_LOG, {
            "logs": logs[:MAX_LOG_ENTRIES],
            "totals": totals,
        })

        return {
            "RewardInfoBundle": bundle,
            "GetPoint": get_point,
            "GachaFixedInfo": fixed_list,
            "SelectionApplySortId": sel_sorts,
        }


def save_selection(account_id: int, selections: list[dict]) -> None:
    clean_incoming: list[dict] = []
    touched_groups: set[int] = set()
    for s in (selections or []):
        gid = int(s.get("GroupId") or 0)
        slot = int(s.get("Slot") or 0)
        iid = int(s.get("ItemId") or 0)
        if gid > 0:
            touched_groups.add(gid)
            if iid > 0:
                clean_incoming.append({"GroupId": gid, "Slot": slot, "ItemId": iid})
    with UnitOfWork(account_id):
        existing = _load_list(account_id, SEC_SELECTION)
        kept = [x for x in existing if int(x.get("GroupId") or 0) not in touched_groups]
        kept.extend(clean_incoming)
        kept.sort(key=lambda d: (int(d.get("GroupId") or 0), int(d.get("Slot") or 0)))
        repo.save_section(account_id, SEC_SELECTION, kept)


def point_exchange(account_id: int, group_id: int, select_item_id: int = 0) -> dict:
    gid = int(group_id or 0)
    gg = gamedata.gacha_group_row(gid) or {}
    cost = int(gg.get("PickUpExchangeCost") or DEFAULT_EXCHANGE_COST)
    target_id = int(select_item_id or 0) or int(gg.get("PickUpItemId") or 0)
    if target_id <= 0:
        raise ValueError(f"Gacha group {gid} has no exchangeable item")
    gtype = int(gg.get("GachaType") or 1)
    rtype = economy.REWARD_TYPE_EQUIP if (gtype == 2 or gamedata.equip_row(target_id)) else economy.REWARD_TYPE_COSTUME

    with UnitOfWork(account_id):
        users = _load_dict(account_id, SEC_USER)
        u = dict(users.get(str(gid)) or _default_user_entry(gid))
        have_pt = int(u.get("Point") or 0)
        if have_pt < cost:
            raise ValueError(f"Not enough gacha point: need={cost}, have={have_pt}")
        u["Point"] = have_pt - cost
        u["ExchangeItemCount"] = int(u.get("ExchangeItemCount") or 0) + 1
        users[str(gid)] = u
        repo.save_section(account_id, SEC_USER, users)
        return economy.grant_rewards(account_id, [{"Type": rtype, "Id": target_id, "Count": 1}],
                                     source=f"gacha_exchange group={gid} item={target_id}")


def point_manual_exchange(account_id: int, group_id: int, count: int) -> dict:
    gid = int(group_id or 0)
    cnt = max(0, int(count or 0))
    if cnt <= 0:
        return economy.empty_bundle()
    gg = gamedata.gacha_group_row(gid) or {}
    end_type = int(gg.get("EndGetItemType") or 22)

    with UnitOfWork(account_id):
        users = _load_dict(account_id, SEC_USER)
        u = dict(users.get(str(gid)) or _default_user_entry(gid))
        have_pt = int(u.get("Point") or 0)
        if have_pt < cnt:
            raise ValueError(f"Not enough gacha point: need={cnt}, have={have_pt}")
        u["Point"] = have_pt - cnt
        u["ExchangeMileageCount"] = int(u.get("ExchangeMileageCount") or 0) + cnt
        users[str(gid)] = u
        repo.save_section(account_id, SEC_USER, users)

        return economy.grant_rewards(account_id, [{"Type": end_type, "Id": 0, "Count": cnt}],
                                       source=f"gacha_powder group={gid} x{cnt}")


def get_gacha_log(account_id: int, last_log_time: int = 0) -> dict:
    doc = _load_dict(account_id, SEC_LOG)
    logs = list(doc.get("logs") or [])
    if int(last_log_time or 0) > 0:
        logs = [x for x in logs if int(x.get("LogTime") or 0) > int(last_log_time)]
    totals = doc.get("totals") or {}
    total_list = [totals[k] for k in sorted(totals)]
    return {"GachaLog": logs, "GachaTotalCountInfo": total_list}


# ------------------------------------------------------------------ Admin 后台辅助
def get_account_gacha_state(account_id: int) -> dict:
    users = _load_dict(account_id, SEC_USER)
    fixed = _load_dict(account_id, SEC_FIXED)
    log_doc = _load_dict(account_id, SEC_LOG)
    return {
        "users": [users[k] for k in sorted(users)],
        "fixed": [fixed[k] for k in sorted(fixed)],
        "totals": list((log_doc.get("totals") or {}).values()),
        "log_count": len(log_doc.get("logs") or []),
    }


def admin_modify_gacha_state(account_id: int, action: str, group_id: int = 0, points: int = 0) -> dict:
    act = str(action or "").strip().lower()
    with UnitOfWork(account_id):
        if act == "reset_pity":
            repo.save_section(account_id, SEC_FIXED, {})
        elif act == "set_points" and int(group_id or 0) > 0:
            gid = int(group_id)
            users = _load_dict(account_id, SEC_USER)
            u = dict(users.get(str(gid)) or _default_user_entry(gid))
            u["Point"] = max(0, int(points or 0))
            users[str(gid)] = u
            repo.save_section(account_id, SEC_USER, users)
        elif act == "clear_all":
            repo.save_section(account_id, SEC_USER, {})
            repo.save_section(account_id, SEC_FIXED, {})
            repo.save_section(account_id, SEC_SELECTION, [])
            repo.save_section(account_id, SEC_LOG, {"logs": [], "totals": {}})
        else:
            raise ValueError(f"未知操作: {action}")
    return get_account_gacha_state(account_id)
