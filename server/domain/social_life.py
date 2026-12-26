# -*- coding: utf-8 -*-
"""Batch 3：格鲁菲餐厅（Cafeteria）、约会（Dating）、好感度（Friendship）、伙伴羁绊、我的小屋（MyRoom）、形象与名片商店。"""
from __future__ import annotations

import copy
import random
import time

import gamedata
import live_ops
from store import repo
from store.repos import account_repo, economy_repo, mail_mission_repo, roster_repo
from store.uow import UnitOfWork

from . import economy

SEC_CAFETERIA = "life:cafeteria"
SEC_DATING = "life:dating"
SEC_FRIENDSHIP = "life:friendship"
SEC_PARTNER = "life:partner"
SEC_MYROOM = "life:myroom"
SEC_MYROOM_PRESETS = "life:myroom_presets"
SEC_MYROOM_SHOP = "life:myroom_shop"
SEC_IDCARD = "life:idcard"
SEC_IDCARD_SHOP = "life:idcard_shop"


def _now_ms() -> int:
    return int(time.time() * 1000)


def _load_dict(account_id: int, sec: str) -> dict:
    raw = repo.get_section(account_id, sec)
    return copy.deepcopy(raw) if isinstance(raw, dict) else {}


def _rw_entries(rt, ri, rc) -> list[dict]:
    ts = rt if isinstance(rt, list) else ([rt] if rt else [])
    is_ = ri if isinstance(ri, list) else ([ri] if ri is not None else [0])
    cs = rc if isinstance(rc, list) else ([rc] if rc else [1])
    return gamedata.normalize_reward_entries(ts, is_, cs)


def _consume_choice_or_default(account_id: int, use_item: dict | None, ptypes, pids, pcnts, qty: int = 1) -> None:
    if live_ops.get_overrides().get("shop_free", False):
        return
    if isinstance(use_item, dict) and int(use_item.get("Type") or 0) > 0:
        ut = int(use_item["Type"])
        ui = int(use_item.get("Id") or 0)
        uc = max(1, int(use_item.get("Count") or 1))
        # 从报价列表匹配精确价格，防客户端漏传 Count
        if isinstance(ptypes, list):
            for t, i, c in zip(ptypes, pids or [0] * len(ptypes), pcnts or []):
                if int(t or 0) == ut and int(i or 0) == ui and int(c or 0) > 0:
                    uc = int(c) * qty
                    break
        economy.consume_currency(account_id, ut, uc, ui)
        return
    if not isinstance(ptypes, list):
        pt = int(ptypes or 0)
        pi = int(pids or 0) if not isinstance(pids, list) else int((pids or [0])[0] or 0)
        pc = int(pcnts or 0) * qty
        if pt > 0 and pc > 0:
            economy.consume_currency(account_id, pt, pc, pi)
        return
    # 若存在多个可选报价且未指定 UseItemInfo，按玩家余额优先匹配能付得起的一项
    opts = [(int(t or 0), int(i or 0), int(c or 0) * qty)
            for t, i, c in zip(ptypes, pids or [0] * len(ptypes), pcnts or [0] * len(ptypes))
            if int(t or 0) > 0 and int(c or 0) > 0]
    if not opts:
        return
    for idx, (pt, pi, pc) in enumerate(opts):
        try:
            economy.consume_currency(account_id, pt, pc, pi)
            return
        except ValueError:
            if idx == len(opts) - 1:
                raise


def _today_key() -> str:
    return str((_now_ms() + 8 * 3600 * 1000) // 86400000)


# ------------------------------------------------------------------ 格鲁菲餐厅（Cafeteria）
def _caf_base_defaults() -> tuple[list[int], list[int]]:
    rows = gamedata.cafeteria_manage_rows(0)
    facs = [int(r["FacilityId"]) for r in rows if int(r.get("FacilityId") or 0) > 0]
    pts = [int(r["ParttimeId"]) for r in rows if int(r.get("ParttimeId") or 0) > 0]
    return (facs or [1, 2]), (pts or [1, 1001])


def _caf_state(account_id: int) -> tuple[dict, bool]:
    st = _load_dict(account_id, SEC_CAFETERIA)
    now = _now_ms()
    init_fac, init_pt = _caf_base_defaults()
    dirty = False

    if "level" not in st:
        st["level"] = 1
    if "reward_receipt_time" not in st:
        st["reward_receipt_time"] = now
    if "spawn_time" not in st:
        st["spawn_time"] = now
    if "ongoing_manage_id" not in st:
        st["ongoing_manage_id"] = 0
    if not st.get("facilities"):
        st["facilities"] = list(init_fac)
        dirty = True
    if not st.get("part_timers"):
        st["part_timers"] = list(init_pt)
        dirty = True
    st.setdefault("daily_regular_costumes", [])
    st.setdefault("rewarded_daily_regular", [])
    st.setdefault("daily_connection_costume_id", 0)
    st.setdefault("can_get_phone", False)
    st.setdefault("daily_npc_currency", 0)
    st.setdefault("regular_notes", {})
    st.setdefault("intro_rewarded", False)
    st.setdefault("spawn_day", "")

    # 兼容迁移：旧服务端默认 ongoing_manage_id=1，但未买过 Lv.1 首个管理项 (FacilityId=3)
    if (
        int(st.get("level") or 1) == 1
        and int(st.get("ongoing_manage_id") or 0) == 1
        and 3 not in (st.get("facilities") or [])
    ):
        st["ongoing_manage_id"] = 0
        dirty = True

    return st, dirty


def _caf_dto(st: dict) -> dict:
    return {
        "Level": int(st.get("level") or 1),
        "RewardReceiptTime": int(st.get("reward_receipt_time") or _now_ms()),
        "SpawnTime": int(st.get("spawn_time") or _now_ms()),
        "OngoingManageId": int(st.get("ongoing_manage_id") or 0),
        "DailyRegularCostumeId": [int(x) for x in (st.get("daily_regular_costumes") or [])],
        "RewardedDailyRegularCostumeId": [int(x) for x in (st.get("rewarded_daily_regular") or [])],
        "DailyConnectionCostumeId": int(st.get("daily_connection_costume_id") or 0),
        "CanGetPhoneNumber": bool(st.get("can_get_phone", False)),
        "DailyNpcRewardCurrencyCount": int(st.get("daily_npc_currency") or 0),
    }


def _calc_cafeteria_cumulative_entries(level: int, last_receipt_ms: int, now_ms: int) -> list[dict]:
    dflt = gamedata.cafeteria_default()
    max_sec = max(60, int(dflt.get("MaxRewardTime") or 1440) * 60)
    elapsed_sec = max(0, min(max_sec, (int(now_ms) - int(last_receipt_ms or now_ms)) // 1000))
    lv_row = gamedata.cafeteria_level_row(int(level or 1)) or {}
    sv1 = list(lv_row.get("SkillValue1") or [])
    sv2 = list(lv_row.get("SkillValue2") or [])
    sv3 = list(lv_row.get("SkillValue3") or [])
    sv4 = list(lv_row.get("SkillValue4") or [])
    entries: list[dict] = []
    for val1, val2, val3, val4 in zip(sv1, sv2, sv3, sv4):
        per_tick = int(val1 or 0)
        rtype = int(val2 or 0)
        period = int(val3 or 0)
        rid = int(val4 or 0)
        if per_tick <= 0 or rtype <= 0 or period <= 0:
            continue
        ticks = elapsed_sec // period
        if ticks > 0:
            entries.append({"Type": rtype, "Id": rid, "Count": per_tick * ticks})
    return entries


def _pick_daily_visitors(
    account_id: int,
    st: dict,
    *,
    force_regular: bool = False,
    force_connection: bool = False,
) -> bool:
    changed = False
    owned_list = [int(c.get("Id") or 0) for c in roster_repo.list_costumes(account_id) if int(c.get("Id") or 0) > 0]
    owned_set = set(owned_list)
    dating_eps = (_load_dict(account_id, SEC_DATING).get("episodes") or {})

    # 1. 缘分客人：必须属于 DatingCostumeTable；同一天已获取号码牌后保留当天客人(CanGetPhoneNumber=False)，
    #    仅在首次(cur_conn<=0)、刷新(force_connection=True)或失效(非缘分/未拥有)时切换下一位未解锁角色
    all_dating_owned = {
        int(r.get("CostumeId") or 0)
        for r in gamedata.dating_costume_rows()
        if int(r.get("CostumeId") or 0) in owned_set
    }
    conn_candidates: list[int] = []
    for r in gamedata.dating_costume_rows():
        cid = int(r.get("CostumeId") or 0)
        egid = int(r.get("EpisodeGroupId") or 0)
        if cid > 0 and cid in owned_set:
            ep = dating_eps.get(str(egid)) or {}
            if int(ep.get("LastClearId") or 0) < 1:
                conn_candidates.append(cid)

    cur_conn = int(st.get("daily_connection_costume_id") or 0)
    if not force_connection and cur_conn > 0 and cur_conn in all_dating_owned:
        should_can = cur_conn in conn_candidates
        if bool(st.get("can_get_phone", False)) != should_can:
            st["can_get_phone"] = should_can
            changed = True
    elif force_connection or cur_conn <= 0 or cur_conn not in all_dating_owned:
        if conn_candidates:
            if force_connection and cur_conn in conn_candidates and len(conn_candidates) > 1:
                idx = (conn_candidates.index(cur_conn) + 1) % len(conn_candidates)
                nxt_conn = conn_candidates[idx]
            else:
                nxt_conn = conn_candidates[0]
            if st.get("daily_connection_costume_id") != nxt_conn or not st.get("can_get_phone"):
                st["daily_connection_costume_id"] = nxt_conn
                st["can_get_phone"] = True
                changed = True
        else:
            if cur_conn != 0 or st.get("can_get_phone"):
                st["daily_connection_costume_id"] = 0
                st["can_get_phone"] = False
                changed = True

    # 2. 常客：必须在 CafeteriaCostumeTable 中，且不与当日缘分客人重复
    conn_id = int(st.get("daily_connection_costume_id") or 0)
    caf_ids = gamedata.cafeteria_costume_ids()
    caf_set = set(caf_ids)
    reg_pool = [cid for cid in caf_ids if cid in owned_set and cid != conn_id]
    lv_row = gamedata.cafeteria_level_row(int(st.get("level") or 1)) or {}
    max_reg = max(1, int(lv_row.get("CafeteriaCostumeMax") or 5))

    cur_reg = [
        int(x) for x in (st.get("daily_regular_costumes") or [])
        if int(x) in caf_set and int(x) in owned_set and int(x) != conn_id
    ]
    if force_regular or len(cur_reg) != len(st.get("daily_regular_costumes") or []) or (not cur_reg and reg_pool):
        if force_regular and reg_pool:
            picked = random.sample(reg_pool, min(len(reg_pool), max_reg))
        elif cur_reg:
            picked = cur_reg[:max_reg]
        else:
            picked = reg_pool[:max_reg]
        if st.get("daily_regular_costumes") != picked:
            st["daily_regular_costumes"] = picked
            changed = True
        if force_regular and st.get("rewarded_daily_regular"):
            st["rewarded_daily_regular"] = []
            changed = True

    return changed


def cafeteria_info(account_id: int) -> dict:
    st, dirty = _caf_state(account_id)
    today = _today_key()
    day_changed = st.get("spawn_day") != today
    if day_changed:
        st["spawn_day"] = today
        st["daily_npc_currency"] = 0
        _pick_daily_visitors(account_id, st, force_regular=True, force_connection=True)
        dirty = True
    elif _pick_daily_visitors(account_id, st, force_regular=False, force_connection=False):
        dirty = True

    if dirty:
        with UnitOfWork(account_id):
            repo.save_section(account_id, SEC_CAFETERIA, st)

    return {
        "CafeteriaInfo": _caf_dto(st),
        "FacilityInfo": [{"FacilityId": int(x)} for x in (st.get("facilities") or [])],
        "PartTimeManagerInfo": [{"PartTimeManagerId": int(x)} for x in (st.get("part_timers") or [])],
    }


def cafeteria_level_up(account_id: int) -> dict:
    now = _now_ms()
    with UnitOfWork(account_id):
        st, _ = _caf_state(account_id)
        cur_lv = int(st.get("level") or 1)
        last_receipt = int(st.get("reward_receipt_time") or now)
        entries = _calc_cafeteria_cumulative_entries(cur_lv, last_receipt, now)
        bundle = economy.grant_rewards(account_id, entries, source=f"cafeteria_lvup {cur_lv}") if entries else economy.empty_bundle()
        st["reward_receipt_time"] = now
        max_lv = gamedata.cafeteria_max_level()
        nxt = min(max_lv, cur_lv + 1) if gamedata.cafeteria_level_row(cur_lv + 1) else cur_lv
        st["level"] = nxt
        st["ongoing_manage_id"] = 0
        repo.save_section(account_id, SEC_CAFETERIA, st)
        return {"NewCafeteriaInfo": _caf_dto(st), "CumulativeRewardInfo": bundle}


def cafeteria_manage_item_add(account_id: int) -> dict:
    with UnitOfWork(account_id):
        st, _ = _caf_state(account_id)
        lv = int(st.get("level") or 1)
        target_mid = int(st.get("ongoing_manage_id") or 0) + 1
        row = gamedata.cafeteria_manage_row(lv, target_mid)
        if not row:
            raise ValueError(f"CafeteriaManageTable row not found: level={lv} id={target_mid}")
        if not live_ops.get_overrides().get("shop_free", False):
            ct = int(row.get("CostType") or 0)
            ci = int(row.get("CostId") or 0)
            cc = int(row.get("CostValue") or 0)
            if ct > 0 and cc > 0:
                economy.consume_currency(account_id, ct, cc, ci)

        fid = int(row.get("FacilityId") or 0)
        pid = int(row.get("ParttimeId") or 0)
        if fid and fid not in st["facilities"]:
            st["facilities"].append(fid)
        if pid and pid not in st["part_timers"]:
            st["part_timers"].append(pid)
        st["ongoing_manage_id"] = target_mid
        repo.save_section(account_id, SEC_CAFETERIA, st)
        return {
            "NextManageId": target_mid,
            "AddedFacilityInfo": {"FacilityId": fid},
            "AddedPartTimeManagerInfo": {"PartTimeManagerId": pid},
        }


def cafeteria_cumulative_reward(account_id: int) -> dict:
    now = _now_ms()
    with UnitOfWork(account_id):
        st, _ = _caf_state(account_id)
        last = int(st.get("reward_receipt_time") or now)
        lv = int(st.get("level") or 1)
        entries = _calc_cafeteria_cumulative_entries(lv, last, now)
        if entries:
            bundle = economy.grant_rewards(account_id, entries, source="cafeteria_cumulative")
            st["reward_receipt_time"] = now
            repo.save_section(account_id, SEC_CAFETERIA, st)
            receipt = now
            from . import mission_tracker
            mission_tracker.safe_record(account_id, 33, 1)
        else:
            bundle = economy.empty_bundle()
            receipt = last
        return {
            "CumulativeRewardInfo": bundle,
            "RewardReceiptTime": receipt,
            "DailyNpcRewardCurrencyCount": int(st.get("daily_npc_currency") or 0),
        }


def cafeteria_event_npc_reward(account_id: int, group_id: int, event_id: int) -> dict:
    row = gamedata.cafeteria_event_row(group_id, event_id) or {}
    rt = int(row.get("RewardType") or 44)
    ri = int(row.get("RewardId") or 0)
    rc = max(1, int(row.get("RewardCount") or 5))
    daily_limit = max(1, int(gamedata.cafeteria_default().get("DailyShopCurrencyLimit") or 20))
    with UnitOfWork(account_id):
        st, _ = _caf_state(account_id)
        cur_daily = int(st.get("daily_npc_currency") or 0)
        remain = max(0, daily_limit - cur_daily)
        if remain <= 0:
            return {"RewardInfo": economy.empty_bundle(), "DailyNpcRewardCurrencyCount": cur_daily}
        grant_cnt = min(rc, remain)
        st["daily_npc_currency"] = cur_daily + grant_cnt
        repo.save_section(account_id, SEC_CAFETERIA, st)
        bundle = economy.grant_rewards(account_id, [{"Type": rt, "Id": ri, "Count": grant_cnt}], source=f"cafeteria_npc {group_id}/{event_id}")
        return {"RewardInfo": bundle, "DailyNpcRewardCurrencyCount": st["daily_npc_currency"]}


def cafeteria_rare_npc_reward(account_id: int, npc_id: int) -> dict:
    nid = int(npc_id or 0)
    row = gamedata.cafeteria_npc_row(nid) or {}
    rt = int(row.get("RewardType") or 0)
    ri = int(row.get("RewardId") or 0)
    rc = int(row.get("RewardCount") or 0)
    if rt > 0 and rc > 0:
        entries = [{"Type": rt, "Id": ri, "Count": rc}]
        add_daily = rc if rt == 44 else 0
    else:
        entries = [{"Type": 44, "Id": 0, "Count": 10}]
        add_daily = 10
    with UnitOfWork(account_id):
        st, _ = _caf_state(account_id)
        if add_daily > 0:
            st["daily_npc_currency"] = int(st.get("daily_npc_currency") or 0) + add_daily
            repo.save_section(account_id, SEC_CAFETERIA, st)
        return {"RewardInfo": economy.grant_rewards(account_id, entries, source=f"cafeteria_rare npc={nid}")}


def cafeteria_intro_reward(account_id: int) -> dict:
    with UnitOfWork(account_id):
        st, _ = _caf_state(account_id)
        if st.get("intro_rewarded"):
            return {"RewardInfo": economy.empty_bundle()}
        st["intro_rewarded"] = True
        repo.save_section(account_id, SEC_CAFETERIA, st)
        dflt = gamedata.cafeteria_default()
        rt = int(dflt.get("VisualNovelEndRewardType") or 0)
        ri = int(dflt.get("VisualNovelEndRewardId") or 0)
        rc = int(dflt.get("VisualNovelEndRewardCount") or 0)
        entries = [{"Type": rt, "Id": ri, "Count": rc}] if (rt > 0 and rc > 0) else [{"Type": 40, "Id": 0, "Count": 200}]
        return {"RewardInfo": economy.grant_rewards(account_id, entries, source="cafeteria_intro")}


def cafeteria_regular_interaction_reward(account_id: int, costume_ids: list[int]) -> dict:
    cids = [int(x) for x in (costume_ids or []) if int(x) > 0]
    with UnitOfWork(account_id):
        st, _ = _caf_state(account_id)
        notes = st.setdefault("regular_notes", {})
        rewarded_daily = set(int(x) for x in (st.get("rewarded_daily_regular") or []))
        entries: list[dict] = []
        done_cids: list[int] = []
        updated_notes: list[dict] = []
        last_note = None
        for cid in cids:
            if cid in rewarded_daily:
                existing_note = dict(notes.get(str(cid)) or {"CostumeId": cid, "ServeCount": 1, "IsReceivedReward": False})
                last_note = existing_note
                continue
            row = gamedata.cafeteria_costume_row(cid) or {}
            rt = int(row.get("RewardType") or 8)
            ri = int(row.get("RewardId") or 111)
            rc = max(1, int(row.get("RewardValue") or 10))
            entries.append({"Type": rt, "Id": ri, "Count": rc})
            note = dict(notes.get(str(cid)) or {"CostumeId": cid, "ServeCount": 0, "IsReceivedReward": False})
            note["ServeCount"] = int(note.get("ServeCount") or 0) + 1
            notes[str(cid)] = note
            last_note = note
            updated_notes.append(note)
            rewarded_daily.add(cid)
            done_cids.append(cid)
        st["rewarded_daily_regular"] = sorted(rewarded_daily)
        repo.save_section(account_id, SEC_CAFETERIA, st)
        bundle = economy.grant_rewards(account_id, entries, source=f"cafeteria_regular {done_cids}") if entries else economy.empty_bundle()
        return {
            "RewardInfo": bundle,
            "RewardedCostumeId": done_cids,
            "RegularCostumeInfos": updated_notes,
            "RegularCostumeInfo": last_note or {"CostumeId": (cids[0] if cids else 0), "ServeCount": 0, "IsReceivedReward": False},
        }


def cafeteria_regular_note_info(account_id: int) -> dict:
    st, dirty = _caf_state(account_id)
    if dirty:
        with UnitOfWork(account_id):
            repo.save_section(account_id, SEC_CAFETERIA, st)
    notes = st.get("regular_notes") or {}
    return {
        "RegularCostumeInfo": [notes[k] for k in sorted(notes, key=lambda s: int(s) if s.isdigit() else 0)],
        "DelayedVisibilityCostumeId": [],
    }


def cafeteria_regular_note_reward(account_id: int, costume_id: int | None = None) -> dict:
    with UnitOfWork(account_id):
        st, _ = _caf_state(account_id)
        notes = st.setdefault("regular_notes", {})
        dflt = gamedata.cafeteria_default()
        n_rt = int(dflt.get("NoteRewardType") or 3)
        n_ri = int(dflt.get("NoteRewardId") or 0)
        n_rc = max(1, int(dflt.get("NoteRewardValue") or 100))
        cond_val = max(1, int(dflt.get("CafeteriaNoteConditionValue") or 3))

        targets = [int(costume_id)] if costume_id else [int(k) for k in notes]
        entries: list[dict] = []
        done: list[int] = []
        for cid in targets:
            note = st.get("regular_notes", {}).get(str(cid))
            if not note:
                continue
            note = dict(note)
            if not note.get("IsReceivedReward") and int(note.get("ServeCount") or 0) >= cond_val:
                note["IsReceivedReward"] = True
                notes[str(cid)] = note
                entries.append({"Type": n_rt, "Id": n_ri, "Count": n_rc})
                done.append(cid)
        repo.save_section(account_id, SEC_CAFETERIA, st)
        bundle = economy.grant_rewards(account_id, entries, source=f"cafeteria_note {done}") if entries else economy.empty_bundle()
        return {"RewardInfo": bundle, "RewardReceivedCostumeId": done}


def cafeteria_spawn_reset(account_id: int, *, connection_only: bool = False) -> dict:
    with UnitOfWork(account_id):
        st, _ = _caf_state(account_id)
        st["spawn_time"] = _now_ms()
        st["spawn_day"] = _today_key()
        if not connection_only:
            st["rewarded_daily_regular"] = []
            st["daily_npc_currency"] = 0
        _pick_daily_visitors(
            account_id,
            st,
            force_regular=not connection_only,
            force_connection=True,
        )
        repo.save_section(account_id, SEC_CAFETERIA, st)
        if connection_only:
            from . import mission_tracker
            mission_tracker.safe_record(account_id, 40, 1)
        return {
            "DailyConnectionCostumeId": int(st.get("daily_connection_costume_id") or 0),
            "CanGetPhoneNumber": bool(st.get("can_get_phone", False)),
            "DailyRegularCostumeId": list(st.get("daily_regular_costumes") or []),
            "RewardedDailyRegularCostumeId": list(st.get("rewarded_daily_regular") or []),
            "DailyNpcRewardCurrencyCount": int(st.get("daily_npc_currency") or 0),
        }


def cafeteria_cheat_rewind_time(account_id: int, minutes: int = 60) -> dict:
    """调试作弊：将格鲁菲餐厅上次领奖时间倒扣指定分钟数以提前累积挂机收益。"""
    mins = max(1, min(10080, int(minutes or 60)))
    with UnitOfWork(account_id):
        st, _ = _caf_state(account_id)
        cur = int(st.get("reward_receipt_time") or _now_ms())
        new_ts = max(0, cur - mins * 60_000)
        st["reward_receipt_time"] = new_ts
        repo.save_section(account_id, SEC_CAFETERIA, st)
        return {"NewRewardReceiptTime": new_ts}


def cafeteria_cheat_spawn_reset(account_id: int) -> dict:
    """调试作弊：强制刷新当日餐厅缘分与常客来访状态并清零当日已领记录。"""
    return cafeteria_spawn_reset(account_id, connection_only=False)


# ------------------------------------------------------------------ 约会（Dating）
def _dating_state(account_id: int) -> dict:
    st = _load_dict(account_id, SEC_DATING)
    st.setdefault("episodes", {})
    st.setdefault("choices", {})
    st.setdefault("rewards", [])
    st.setdefault("daily_purchase_count", 0)
    return st


def dating_info(account_id: int) -> dict:
    from . import mission_tracker
    mission_tracker.safe_record(account_id, 40, 1)
    st = _dating_state(account_id)
    eps = st.get("episodes") or {}
    ch = st.get("choices") or {}
    return {
        "EpisodeInfo": [eps[k] for k in sorted(eps, key=lambda s: int(s) if s.isdigit() else 0)],
        "MessageChoiceInfo": [ch[k] for k in sorted(ch)],
        "RewardInfo": list(st.get("rewards") or []),
        "DailyPurchaseCount": int(st.get("daily_purchase_count") or 0),
    }


def dating_ap_buy(account_id: int, buy_count: int, use_item: dict | None = None) -> dict:
    cnt = max(1, int(buy_count or 1))
    dflt = gamedata.dating_default()
    with UnitOfWork(account_id):
        _consume_choice_or_default(
            account_id, use_item,
            dflt.get("PurchasePriceType") or [3],
            dflt.get("PurchasePriceId") or [0],
            dflt.get("PurchasePriceCount") or [100],
            cnt,
        )
        bundle = economy.grant_rewards(account_id, [{"Type": 42, "Id": 0, "Count": cnt}], source=f"dating_ap_buy x{cnt}")
        st = _dating_state(account_id)
        st["daily_purchase_count"] = int(st.get("daily_purchase_count") or 0) + cnt
        repo.save_section(account_id, SEC_DATING, st)
        return {"RewardInfoBundle": bundle, "DailyPurchaseCount": st["daily_purchase_count"]}


def dating_episode_clear(account_id: int, group_id: int, ep_id: int) -> dict:
    gid, eid = int(group_id or 1), int(ep_id or 1)
    with UnitOfWork(account_id):
        st = _dating_state(account_id)
        eps = st.setdefault("episodes", {})
        ep = dict(eps.get(str(gid)) or {
            "GroupId": gid,
            "DatingPoint": 0,
            "LastClearId": 0,
            "LastMessageGroupId": 0,
            "LastMessageId": 0,
            "LastMessageUpdateTime": 0,
        })
        row = gamedata.dating_episode_row(gid, eid) or {}
        prof = account_repo.get_profile(account_id)
        extra = dict(prof.get("extra_user") or {})
        if int(extra.get("DatingApFree") or 0) < 999:
            extra["DatingApFree"] = 999
            prof["extra_user"] = extra
            account_repo.upsert_profile(account_id, prof)
        if eid > int(ep.get("LastClearId") or 0):
            ep["LastClearId"] = eid
            ep["DatingPoint"] = int(ep.get("DatingPoint") or 0) + max(1, int(row.get("RewardDatingPoint") or 1))
            rw = _rw_entries(row.get("RewardType"), row.get("RewardId"), row.get("RewardCount"))
            bundle = economy.grant_rewards(account_id, rw, source=f"dating_ep {gid}/{eid}") if rw else economy.empty_bundle()
        else:
            bundle = economy.empty_bundle()
        eps[str(gid)] = ep
        repo.save_section(account_id, SEC_DATING, st)
        from . import mission_tracker
        mission_tracker.safe_record(account_id, 40, 1)

        if eid == 1:
            dc_row = gamedata.dating_costume_by_episode_group(gid)
            if dc_row:
                caf_st, _ = _caf_state(account_id)
                if int(caf_st.get("daily_connection_costume_id") or 0) == int(dc_row.get("CostumeId") or 0) and caf_st.get("can_get_phone"):
                    caf_st["can_get_phone"] = False
                    repo.save_section(account_id, SEC_CAFETERIA, caf_st)

        return {"RewardInfoBundle": bundle, "EpisodeInfo": ep}


def dating_message_update(account_id: int, group_id: int, msg_id: int, select_text_id: int) -> dict:
    msg_gid, mid, tid = int(group_id or 1), int(msg_id or 1), int(select_text_id or 0)
    ep_gid = gamedata.dating_episode_group_for_message_group(msg_gid) or msg_gid
    now = _now_ms()
    with UnitOfWork(account_id):
        st = _dating_state(account_id)
        eps = st.setdefault("episodes", {})
        ep = dict(eps.get(str(ep_gid)) or {
            "GroupId": ep_gid, "DatingPoint": 0, "LastClearId": 0,
            "LastMessageGroupId": msg_gid, "LastMessageId": 0, "LastMessageUpdateTime": now,
        })
        ep["LastMessageGroupId"] = msg_gid
        ep["LastMessageId"] = mid
        ep["LastMessageUpdateTime"] = now
        eps[str(ep_gid)] = ep
        choice = {"GroupId": msg_gid, "Id": mid, "SelectTextId": tid}
        st.setdefault("choices", {})[f"{msg_gid}:{mid}"] = choice
        repo.save_section(account_id, SEC_DATING, st)
        from . import mission_tracker
        mission_tracker.safe_record(account_id, 40, 1)
        return {"EpisodeInfo": ep, "MessageChoiceInfo": choice}


def dating_message_reward(account_id: int, group_id: int, msg_id: int) -> dict:
    gid, mid = int(group_id or 1), int(msg_id or 1)
    with UnitOfWork(account_id):
        st = _dating_state(account_id)
        rws = list(st.get("rewards") or [])
        already = any(int(x.get("GroupId") or 0) == gid and int(x.get("Id") or 0) == mid for x in rws)
        if not already:
            rws.append({"GroupId": gid, "Id": mid})
            st["rewards"] = rws
            repo.save_section(account_id, SEC_DATING, st)
            row = gamedata.dating_message_row(gid, mid) or {}
            rw = _rw_entries(row.get("RewardType"), row.get("RewardId"), row.get("RewardCount"))
            if not rw:
                rw = [{"Type": 3, "Id": 0, "Count": 30}]
            bundle = economy.grant_rewards(account_id, rw, source=f"dating_msg {gid}/{mid}")
        else:
            bundle = economy.empty_bundle()
        return {"RewardInfoBundle": bundle}


# ------------------------------------------------------------------ 好感度（Friendship） & 伙伴（CharPartner）
def _fr_state(account_id: int) -> dict:
    st = _load_dict(account_id, SEC_FRIENDSHIP)
    st.setdefault("friendships", {})
    st.setdefault("counseling", {})
    st.setdefault("special_episodes", [])
    return st


def friendship_info(account_id: int) -> dict:
    st = _fr_state(account_id)
    fs = st.get("friendships") or {}
    cs = st.get("counseling") or {}
    return {
        "FriendshipInfo": [fs[k] for k in sorted(fs, key=lambda s: int(s) if s.isdigit() else 0)],
        "CounselingInfo": [
            {"FriendshipCostumeId": int(k), "CounselingSessionId": [int(x) for x in v]}
            for k, v in sorted(cs.items(), key=lambda kv: int(kv[0]) if kv[0].isdigit() else 0)
        ],
    }


def _apply_friendship_exp(account_id: int, st: dict, costume_id: int, add_exp: int) -> tuple[dict, list[dict]]:
    cid = int(costume_id or 0)
    max_lv = int(gamedata.friendship_default().get("FriendshipMaxLevel3") or 20)
    fs = st.setdefault("friendships", {})
    row = dict(fs.get(str(cid)) or {"FriendshipCostumeId": cid, "Level": 1, "Exp": 0, "LastCounselingDate": 0})
    row["Exp"] = int(row.get("Exp") or 0) + max(0, int(add_exp))
    lv = max(1, min(max_lv, int(row.get("Level") or 1)))
    rw_entries: list[dict] = []
    while lv < max_lv:
        lrow = gamedata.friendship_level_row(cid, lv) or {}
        need = int(lrow.get("RequiredExpNextLevel") or 0)
        if need <= 0 or row["Exp"] < need:
            break
        row["Exp"] -= need
        lv += 1
        rw_entries.extend(_rw_entries(lrow.get("RewardType"), lrow.get("RewardId"), lrow.get("RewardCount")))
    if lv >= max_lv:
        row["Exp"] = 0
    row["Level"] = lv
    fs[str(cid)] = row
    return row, rw_entries


def _consume_friendship_ap(account_id: int) -> None:
    prof = account_repo.get_profile(account_id)
    extra = dict(prof.get("extra_user") or {})
    free_val = int(extra.get("FriendshipApFree") or 0)
    stack_val = int(extra.get("FriendshipApStack") or 0)
    if free_val > 0:
        extra["FriendshipApFree"] = free_val - 1
    elif stack_val > 0:
        extra["FriendshipApStack"] = stack_val - 1
    prof["extra_user"] = extra
    account_repo.upsert_profile(account_id, prof)


def friendship_gift(account_id: int, costume_id: int, item_infos: list[dict]) -> dict:
    cid = int(costume_id or 0)
    gained = 0
    with UnitOfWork(account_id):
        for it in (item_infos or []):
            it_type = int(it.get("Type") or 8)
            it_id = int(it.get("Id") or 0)
            inven = int(it.get("InvenIndex") or 0)
            cnt = max(1, int(it.get("Count") or 1))
            if inven:
                owned = economy_repo.get_item_by_inven(account_id, inven)
                if owned:
                    it_type = int(owned.get("Type") or it_type)
                    it_id = int(owned.get("Id") or it_id)
                economy_repo.consume_item_by_inven(account_id, inven, cnt)
            elif it_id > 0:
                economy_repo.consume_item(account_id, it_type, it_id, cnt)
            grow = gamedata.friendship_gift_row(it_type, it_id) or {}
            favs = [int(x) for x in (grow.get("FavorFriendshipCostumeId") or [])]
            is_favor = (int(grow.get("GiftType") or 0) == 1) or (cid in favs)
            unit_exp = int(grow.get("FavorExp") or 40) if is_favor else int(grow.get("ExpValue") or 20)
            gained += unit_exp * cnt

        st = _fr_state(account_id)
        finfo, rw = _apply_friendship_exp(account_id, st, cid, gained)
        repo.save_section(account_id, SEC_FRIENDSHIP, st)
        bundle = economy.grant_rewards(account_id, rw, source=f"friendship_gift {cid}") if rw else economy.empty_bundle()
        return {"RewardInfoBundle": bundle, "FriendshipInfo": finfo, "GainedExp": gained}


def friendship_counseling(account_id: int, costume_id: int, session_id: int,
                          select_index: int = 0, is_quick: bool = False) -> dict:
    _ = int(select_index or 0)
    cid = int(costume_id or 0)
    sid = int(session_id or 1)
    dflt = gamedata.friendship_default()
    max_lv = int(dflt.get("FriendshipMaxLevel3") or 20)
    gained = max(50, int(dflt.get("CorrectExp") or 100))
    with UnitOfWork(account_id):
        st = _fr_state(account_id)
        cur_row = (st.get("friendships") or {}).get(str(cid)) or {}
        cur_lv = int(cur_row.get("Level") or 1)
        if cur_lv < max_lv:
            _consume_friendship_ap(account_id)
        finfo, lv_rw = _apply_friendship_exp(account_id, st, cid, gained)
        finfo["LastCounselingDate"] = _now_ms()
        st.setdefault("friendships", {})[str(cid)] = finfo
        if not bool(is_quick) and sid > 0:
            cs = st.setdefault("counseling", {})
            sess_list = [int(x) for x in (cs.get(str(cid)) or [])]
            if sid not in sess_list:
                sess_list.append(sid)
            cs[str(cid)] = sorted(sess_list)
        repo.save_section(account_id, SEC_FRIENDSHIP, st)
        base_rw = _rw_entries(dflt.get("CounselingCompleteRewardType"), dflt.get("CounselingCompleteRewardId"), dflt.get("CounselingCompleteRewardCount"))
        all_rw = base_rw + lv_rw
        bundle = economy.grant_rewards(account_id, all_rw, source=f"friendship_counseling {cid}/{sid}") if all_rw else economy.empty_bundle()
        return {"RewardInfoBundle": bundle, "FriendshipInfo": finfo, "IsCorrect": True, "GainedExp": gained}


def friendship_event_missions(account_id: int) -> list[dict]:
    """按当前已拥有亲密度服装与好感等级，实时计算 EventMission Group 41001 进度。"""
    gid = int(gamedata.friendship_default().get("EventMissionGroupId") or 41001)
    rows = gamedata.missions_by_group(gid)
    if not rows:
        return []
    owned_cids = {int(c.get("Id") or 0) for c in roster_repo.list_costumes(account_id)}
    fs = _fr_state(account_id).get("friendships") or {}
    level_by_cid: dict[int, int] = {}
    for cid in gamedata.friendship_costume_ids():
        if cid in owned_cids:
            entry = fs.get(str(cid)) or {}
            level_by_cid[cid] = max(1, int(entry.get("Level") or 1))
        else:
            level_by_cid[cid] = 0
    completed_ids = {
        int(m.get("Id") or 0)
        for m in mail_mission_repo.list_missions(account_id)
        if int(m.get("GroupId") or 0) == gid and m.get("IsComplete")
    }
    out: list[dict] = []
    for r in rows:
        mid = int(r.get("Id") or 0)
        if mid <= 0:
            continue
        ctype = int(r.get("ConditionType") or 0)
        sub = int(r.get("ConditionSubType") or 0)
        if ctype == 350:
            val = sum(1 for lv in level_by_cid.values() if lv >= sub)
        elif ctype == 351:
            val = level_by_cid.get(sub, 0)
        else:
            val = 0
        out.append({
            "EventId": gid,
            "GroupId": gid,
            "Id": mid,
            "Value": int(val),
            "IsComplete": mid in completed_ids,
        })
    return out


def backfill_friendship_episode_event_rewards(account_id: int) -> int:
    """幂等补发旧档已通关亲密度个人剧情漏发的 EventReward（如季节活动兑换道具）。"""
    eps = list(_fr_state(account_id).get("special_episodes") or [])
    if not eps:
        return 0
    entries: list[dict] = []
    repaired = 0
    with UnitOfWork(account_id):
        for ep in eps:
            gid = int(ep.get("GroupId") or 0)
            eid = int(ep.get("Id") or 0)
            if gid <= 0 or eid <= 0:
                continue
            row = gamedata.friendship_special_episode_row(gid, eid) or {}
            ev_rw = _rw_entries(row.get("EventRewardType"), row.get("EventRewardId"), row.get("EventRewardCount"))
            if ev_rw and economy_repo.grant_once(account_id, f"friendship_ep_event:{gid}", eid):
                entries.extend(ev_rw)
                repaired += 1
        if entries:
            economy.grant_rewards(account_id, entries, source="friendship_ep_event_backfill")
    return repaired


def friendship_special_episode_info(account_id: int) -> dict:
    backfill_friendship_episode_event_rewards(account_id)
    st = _fr_state(account_id)
    return {"Info": list(st.get("special_episodes") or [])}


def friendship_special_episode_clear(account_id: int, group_id: int, ep_id: int) -> dict:
    gid, eid = int(group_id or 0), int(ep_id or 0)
    entry = {"GroupId": gid, "Id": eid}
    with UnitOfWork(account_id):
        st = _fr_state(account_id)
        eps = list(st.get("special_episodes") or [])
        already = any(int(x.get("GroupId") or 0) == gid and int(x.get("Id") or 0) == eid for x in eps)
        if not already:
            eps.append(entry)
            st["special_episodes"] = eps
            repo.save_section(account_id, SEC_FRIENDSHIP, st)
            row = gamedata.friendship_special_episode_row(gid, eid) or {}
            rw = list(_rw_entries(row.get("RewardType"), row.get("RewardId"), row.get("RewardCount")))
            ev_rw = _rw_entries(row.get("EventRewardType"), row.get("EventRewardId"), row.get("EventRewardCount"))
            if ev_rw and economy_repo.grant_once(account_id, f"friendship_ep_event:{gid}", eid):
                rw.extend(ev_rw)
            bundle = economy.grant_rewards(account_id, rw, source=f"friendship_ep {gid}/{eid}") if rw else economy.empty_bundle()
        else:
            bundle = economy.empty_bundle()
        return {"RewardInfoBundle": bundle, "ClearInfo": entry}


def char_partner_list(account_id: int) -> list[dict]:
    doc = _load_dict(account_id, SEC_PARTNER)
    rows = doc.get("partners")
    return list(rows) if isinstance(rows, list) else []


def char_partner_reward(account_id: int, char_inven: int, reward_step: int,
                        partner_inven: int = 0) -> dict:
    step = max(1, int(reward_step or 1))
    with UnitOfWork(account_id):
        doc = _load_dict(account_id, SEC_PARTNER)
        rows = list(doc.get("partners") or [])
        ch = roster_repo.get_char(account_id, int(char_inven or 0))
        pch = roster_repo.get_char(account_id, int(partner_inven or 0)) if partner_inven else None
        main_uid = gamedata.unique_char_id(int((ch or {}).get("Id") or 0)) or int(char_inven or 1)
        sub_uid = gamedata.unique_char_id(int((pch or {}).get("Id") or 0)) or int(partner_inven or 1)
        if not economy_repo.grant_once(account_id, f"char_partner:{main_uid}", step):
            raise ValueError(f"Companion reward already claimed: main={main_uid} step={step}")
        found = next((x for x in rows if int(x.get("MainUniqueId") or 0) == main_uid), None)
        if found is None:
            found = {"MainUniqueId": main_uid, "SubUniqueId": sub_uid, "Point": 1, "Reward": step}
            rows.append(found)
        else:
            found["Reward"] = max(int(found.get("Reward") or 0), step)
        doc["partners"] = rows
        repo.save_section(account_id, SEC_PARTNER, doc)
        trows = gamedata.likability_partner_rows()
        entries: list[dict] = []
        if trows:
            r = trows[0]
            rw = _rw_entries(r.get("RewardType"), r.get("RewardId"), r.get("RewardCount"))
            if rw:
                entries.append(rw[0])
        if not entries:
            entries = [{"Type": 4, "Id": 0, "Count": 2000}]
        bundle = economy.grant_rewards(account_id, entries, source=f"char_partner step={reward_step}")
    return {
        "ItemInfo": list(bundle.get("ItemInfo") or []),
        "RewardCharInfo": list(bundle.get("CharInfo") or []),
        "EquipInfo": list(bundle.get("EquipInfo") or []),
        "CostumeInfo": list(bundle.get("CostumeInfo") or []),
    }


# ------------------------------------------------------------------ 我的小屋（MyRoom + 商店）
def _default_skin_ids() -> tuple[int, int]:
    d = gamedata.myroom_default()
    floor_id = int(d.get("PresetHiddenFloorItemId") or 101)
    wall_id = int(d.get("PresetHiddenWallItemId") or 501)
    return floor_id, wall_id


def _is_floor_skin(item_id: int) -> bool:
    row = gamedata.myroom_item_row(item_id)
    if not row:
        return False
    return (
        int(row.get("ObjectType") or 0) == 0
        and int(row.get("RoomItemType") or 0) == 0
        and int(row.get("Location") or 0) == 0
    )


def _is_wall_skin(item_id: int) -> bool:
    row = gamedata.myroom_item_row(item_id)
    if not row:
        return False
    return (
        int(row.get("ObjectType") or 0) == 0
        and int(row.get("RoomItemType") or 0) == 0
        and int(row.get("Location") or 0) == 1
    )


def _myroom_item_maps(account_id: int) -> tuple[dict[int, int], int, int, int, int]:
    floor_id, wall_id = _default_skin_ids()
    inv_to_id: dict[int, int] = {}
    floor_inven = 0
    wall_inven = 0
    floor_cnt = 0
    wall_cnt = 0
    for it in economy_repo.list_items(account_id):
        if int(it.get("Type") or 0) != 27:
            continue
        inv = int(it.get("InvenIndex") or 0)
        iid = int(it.get("Id") or 0)
        cnt = int(it.get("Count") or 0)
        if inv > 0:
            inv_to_id[inv] = iid
        if iid == floor_id:
            if not floor_inven and inv > 0:
                floor_inven = inv
            floor_cnt += cnt
        elif iid == wall_id:
            if not wall_inven and inv > 0:
                wall_inven = inv
            wall_cnt += cnt
    return inv_to_id, floor_inven, wall_inven, floor_cnt, wall_cnt


def _ensure_default_skin_items(account_id: int, room_count: int) -> tuple[dict[int, int], int, int]:
    floor_id, wall_id = _default_skin_ids()
    inv_to_id, floor_inven, wall_inven, floor_cnt, wall_cnt = _myroom_item_maps(account_id)
    target_floor = max(int(room_count), 3)
    target_wall = max(int(room_count) * 2, 6)
    entries: list[dict] = []
    if floor_cnt < target_floor:
        entries.append({"Type": 27, "Id": floor_id, "Count": target_floor - floor_cnt})
    if wall_cnt < target_wall:
        entries.append({"Type": 27, "Id": wall_id, "Count": target_wall - wall_cnt})
    if entries:
        with UnitOfWork(account_id):
            economy.grant_rewards(account_id, entries, source="myroom_default_skins")
        inv_to_id, floor_inven, wall_inven, _, _ = _myroom_item_maps(account_id)
    return inv_to_id, floor_inven, wall_inven


def _make_skin_pos(inven_index: int, pos_type: int) -> dict:
    return {
        "InvenIndex": int(inven_index),
        "ObjectType": 0,
        "PositionType": int(pos_type),
        "X": 0,
        "Y": 0,
        "Rotate": 0,
        "Interact": 0,
        "ItemAnimation": 0,
        "IsWallHidden": False,
    }


def _ensure_room_board_skins(
    room: dict,
    inven_to_item_id: dict[int, int],
    floor_inven: int,
    wall_inven: int,
) -> tuple[dict, bool]:
    out = dict(room)
    pos_list = [copy.deepcopy(p) for p in (out.get("MyRoomPositionInfo") or []) if isinstance(p, dict)]
    has_floor = False
    has_wall_l = False
    has_wall_r = False
    for p in pos_list:
        if int(p.get("ObjectType") or 0) != 0:
            continue
        iid = int(inven_to_item_id.get(int(p.get("InvenIndex") or 0)) or 0)
        pt = int(p.get("PositionType") or 0)
        if pt == 1 and _is_floor_skin(iid):
            has_floor = True
        elif pt == 2 and _is_wall_skin(iid):
            has_wall_l = True
        elif pt == 3 and _is_wall_skin(iid):
            has_wall_r = True
    missing: list[dict] = []
    if not has_floor and floor_inven > 0:
        missing.append(_make_skin_pos(floor_inven, 1))
    if not has_wall_l and wall_inven > 0:
        missing.append(_make_skin_pos(wall_inven, 2))
    if not has_wall_r and wall_inven > 0:
        missing.append(_make_skin_pos(wall_inven, 3))
    changed = bool(missing)
    if missing:
        pos_list = missing + pos_list
    out["MyRoomPositionInfo"] = pos_list
    return out, changed


def _compute_myroom_use_counts(rooms: list[dict]) -> tuple[dict[int, int], dict[int, int], dict[int, int]]:
    item_use: dict[int, int] = {}
    costume_use: dict[int, int] = {}
    trophy_use: dict[int, int] = {}
    for room in (rooms or []):
        if not isinstance(room, dict):
            continue
        for p in (room.get("MyRoomPositionInfo") or []):
            if not isinstance(p, dict):
                continue
            inv = int(p.get("InvenIndex") or 0)
            if inv <= 0:
                continue
            otype = int(p.get("ObjectType") or 0)
            if otype == 0:
                item_use[inv] = item_use.get(inv, 0) + 1
            elif otype == 1:
                costume_use[inv] = costume_use.get(inv, 0) + 1
            elif otype == 2:
                trophy_use[inv] = trophy_use.get(inv, 0) + 1
    return item_use, costume_use, trophy_use


def _mr_state(account_id: int) -> dict:
    raw = _load_dict(account_id, SEC_MYROOM)
    had_rooms = bool(raw.get("rooms"))
    st = dict(raw) if had_rooms else {
        "primary_room_id": 1,
        "allow_scope": 0,
        "like_count": 0,
        "like_date": 0,
        "rooms": [],
    }
    rooms = [copy.deepcopy(r) for r in (st.get("rooms") or []) if isinstance(r, dict)]
    by_id = {int(r.get("Id") or 0): r for r in rooms if int(r.get("Id") or 0) > 0}
    dirty = not had_rooms
    for rid in gamedata.myroom_default_room_ids():
        if rid not in by_id:
            by_id[rid] = {
                "Id": rid,
                "Name": f"MyRoom {rid}",
                "MyRoomPositionInfo": [],
                "IsHidden": False,
            }
            dirty = True
    inv_to_id, floor_inven, wall_inven = _ensure_default_skin_items(account_id, len(by_id))
    normalized: list[dict] = []
    for k in sorted(by_id):
        rm, chg = _ensure_room_board_skins(by_id[k], inv_to_id, floor_inven, wall_inven)
        if chg:
            dirty = True
        normalized.append(rm)
    st["rooms"] = normalized
    if dirty:
        with UnitOfWork(account_id):
            repo.save_section(account_id, SEC_MYROOM, st)
    return st


def myroom_user_info(account_id: int) -> dict:
    acct = account_repo.get_account_by_id(account_id) or {}
    prof = account_repo.get_profile(account_id)
    st = _mr_state(account_id)
    rooms = list(st.get("rooms") or [])
    item_use, costume_use, trophy_use = _compute_myroom_use_counts(rooms)
    items = []
    for x in economy_repo.list_items(account_id):
        if int(x.get("Type") or 0) not in (27, 28):
            continue
        it = dict(x)
        it["UseCount"] = int(item_use.get(int(it.get("InvenIndex") or 0), 0))
        items.append(it)
    costumes = []
    for c in roster_repo.list_costumes(account_id):
        co = dict(c)
        co["UseMyRoomCount"] = int(costume_use.get(int(co.get("InvenIndex") or 0), 0))
        costumes.append(co)
    trophies = []
    raw_trophies = repo.get_section(account_id, "myroom:trophies")
    if isinstance(raw_trophies, dict):
        for tr in raw_trophies.values():
            if not isinstance(tr, dict):
                continue
            t = dict(tr)
            t["UseCount"] = int(trophy_use.get(int(t.get("InvenIndex") or 0), 0))
            trophies.append(t)
    room_info = {
        "OwnerIndex": int(acct.get("owner_index") or 32000001),
        "UserId": str(acct.get("user_id") or "Player"),
        "PortraitCostumeId": int(prof.get("portrait_costume_id") or 64701),
        "PrimaryMyRoomId": int(st.get("primary_room_id") or 1),
        "ItemInfo": items,
        "CostumeInfo": costumes,
        "TrophyInfo": trophies,
        "MyRoom": rooms,
        "MyRoomLikeCount": int(st.get("like_count") or 0),
        "MyRoomLikeDate": int(st.get("like_date") or 0),
        "PortraitCostumeDesignId": int(prof.get("portrait_costume_design_id") or 0),
        "AllowScopeType": int(st.get("allow_scope") or 0),
    }
    return {"RoomInfo": room_info, "SyncUseCount": True}


def myroom_save(account_id: int, rooms: list[dict]) -> None:
    if not rooms:
        return
    with UnitOfWork(account_id):
        st = _mr_state(account_id)
        by_id = {int(r.get("Id") or 0): copy.deepcopy(r) for r in (st.get("rooms") or []) if int(r.get("Id") or 0) > 0}
        inv_to_id, floor_inven, wall_inven = _ensure_default_skin_items(account_id, max(len(by_id), len(rooms)))
        for r in rooms:
            if not isinstance(r, dict):
                continue
            rid = int(r.get("Id") or 0) or 1
            prev = dict(by_id.get(rid) or {})
            merged = dict(prev)
            merged.update(copy.deepcopy(r))
            merged["Id"] = rid
            if not str(merged.get("Name") or "").strip():
                merged["Name"] = str(prev.get("Name") or f"MyRoom {rid}")
            if "IsHidden" not in r and "IsHidden" in prev:
                merged["IsHidden"] = bool(prev["IsHidden"])
            else:
                merged["IsHidden"] = bool(merged.get("IsHidden", False))
            merged.setdefault("MyRoomPositionInfo", [])
            merged, _ = _ensure_room_board_skins(merged, inv_to_id, floor_inven, wall_inven)
            by_id[rid] = merged
        st["rooms"] = [by_id[k] for k in sorted(by_id)]
        repo.save_section(account_id, SEC_MYROOM, st)
        from . import mission_tracker
        mission_tracker.safe_record(account_id, 306, 1)


def myroom_expand(account_id: int, room_id: int, use_item: dict | None = None) -> dict:
    with UnitOfWork(account_id):
        st = _mr_state(account_id)
        rooms = list(st.get("rooms") or [])
        target_id = int(room_id or 0) or (max([int(r.get("Id") or 0) for r in rooms] or [1]) + 1)
        existing_room = next((r for r in rooms if int(r.get("Id") or 0) == target_id), None)
        if existing_room is not None:
            raise ValueError(f"MyRoom {target_id} already expanded")
        row = gamedata.myroom_expand_row(target_id) or {}
        _consume_choice_or_default(account_id, use_item, row.get("PriceType"), 0, row.get("PriceCount"), 1)
        floor_id, wall_id = _default_skin_ids()
        bundle = economy.grant_rewards(
            account_id,
            [
                {"Type": 27, "Id": floor_id, "Count": 1},
                {"Type": 27, "Id": wall_id, "Count": 2},
            ],
            source=f"myroom_expand room={target_id}",
        )
        inv_to_id, floor_inven, wall_inven, _, _ = _myroom_item_maps(account_id)
        new_room = {"Id": target_id, "Name": f"MyRoom {target_id}", "MyRoomPositionInfo": [], "IsHidden": False}
        new_room, _ = _ensure_room_board_skins(new_room, inv_to_id, floor_inven, wall_inven)
        rooms.append(new_room)
        st["rooms"] = sorted(rooms, key=lambda x: int(x.get("Id") or 0))
        repo.save_section(account_id, SEC_MYROOM, st)
        economy.expand_user_slot(account_id, "MyRoomSlot", 1, default_base=9)
        return {"RewardInfoBundle": bundle, "MyRoom": dict(new_room)}


def myroom_hide(account_id: int, room_id: int, is_hidden: bool) -> None:
    rid = int(room_id or 0)
    if rid <= 0:
        return
    with UnitOfWork(account_id):
        st = _mr_state(account_id)
        changed = False
        for r in (st.get("rooms") or []):
            if int(r.get("Id") or 0) == rid:
                r["IsHidden"] = bool(is_hidden)
                changed = True
        if changed:
            repo.save_section(account_id, SEC_MYROOM, st)


def myroom_name_change(account_id: int, room_id: int, name: str) -> None:
    with UnitOfWork(account_id):
        st = _mr_state(account_id)
        for r in (st.get("rooms") or []):
            if int(r.get("Id") or 0) == int(room_id or 0):
                r["Name"] = str(name or "")
        repo.save_section(account_id, SEC_MYROOM, st)


def myroom_move(account_id: int, src_id: int, dst_id: int) -> None:
    with UnitOfWork(account_id):
        st = _mr_state(account_id)
        rooms = list(st.get("rooms") or [])
        s_row = next((r for r in rooms if int(r.get("Id") or 0) == int(src_id or 0)), None)
        d_row = next((r for r in rooms if int(r.get("Id") or 0) == int(dst_id or 0)), None)
        if s_row is not None and d_row is not None:
            s_row["Id"], d_row["Id"] = int(dst_id), int(src_id)
            st["rooms"] = sorted(rooms, key=lambda x: int(x.get("Id") or 0))
            repo.save_section(account_id, SEC_MYROOM, st)


def myroom_primary_change(account_id: int, change_id: int) -> None:
    cid = max(1, int(change_id or 1))
    with UnitOfWork(account_id):
        st = _mr_state(account_id)
        st["primary_room_id"] = cid
        repo.save_section(account_id, SEC_MYROOM, st)
        prof = account_repo.get_profile(account_id)
        ec = dict(prof.get("extra_contents") or {})
        ri = dict(ec.get("RoomInfo") or {})
        ri["PrimaryMyRoomId"] = cid
        ec["RoomInfo"] = ri
        prof["extra_contents"] = ec
        account_repo.upsert_profile(account_id, prof)


def myroom_preset_info(account_id: int) -> dict:
    doc = _load_dict(account_id, SEC_MYROOM_PRESETS)
    my_map = doc.get("my") or {}
    usr_map = doc.get("user") or {}
    return {
        "MyPresetList": [my_map[k] for k in sorted(my_map, key=lambda s: int(s) if s.isdigit() else 0)],
        "UserPresetList": [usr_map[k] for k in sorted(usr_map, key=lambda s: int(s) if s.isdigit() else 0)],
    }


def myroom_preset_save(account_id: int, preset_info: dict, *, is_user: bool = False) -> None:
    if not isinstance(preset_info, dict):
        return
    sl = str(int(preset_info.get("Slot") or 1))
    bucket = "user" if is_user else "my"
    with UnitOfWork(account_id):
        doc = _load_dict(account_id, SEC_MYROOM_PRESETS)
        doc.setdefault(bucket, {})[sl] = copy.deepcopy(preset_info)
        repo.save_section(account_id, SEC_MYROOM_PRESETS, doc)


def myroom_preset_delete(account_id: int, preset_type: int, slot: int) -> None:
    bucket = "user" if int(preset_type or 1) == 2 else "my"
    with UnitOfWork(account_id):
        doc = _load_dict(account_id, SEC_MYROOM_PRESETS)
        m = doc.get(bucket) or {}
        if str(int(slot or 0)) in m:
            m.pop(str(int(slot)), None)
            repo.save_section(account_id, SEC_MYROOM_PRESETS, doc)


def myroom_preset_name_change(account_id: int, preset_type: int, slot: int, name: str) -> None:
    bucket = "user" if int(preset_type or 1) == 2 else "my"
    sl = str(int(slot or 1))
    with UnitOfWork(account_id):
        doc = _load_dict(account_id, SEC_MYROOM_PRESETS)
        p = (doc.get(bucket) or {}).get(sl)
        if isinstance(p, dict):
            p["Name"] = str(name or "")
            repo.save_section(account_id, SEC_MYROOM_PRESETS, doc)


def myroom_shop_info(account_id: int) -> dict:
    doc = _load_dict(account_id, SEC_MYROOM_SHOP)
    return {"ShopBuyInfo": [doc[k] for k in sorted(doc, key=lambda s: int(s) if s.isdigit() else 0)]}


def myroom_shop_buy(account_id: int, items: list[dict]) -> dict:
    with UnitOfWork(account_id):
        doc = _load_dict(account_id, SEC_MYROOM_SHOP)
        entries: list[dict] = []
        for it in (items or []):
            sid = int(it.get("Id") or 0)
            cnt = max(1, int(it.get("ItemCount") or 1))
            row = gamedata.myroom_shop_row(sid)
            if not row:
                continue
            _consume_choice_or_default(
                account_id, it.get("UseItemInfo"),
                row.get("PriceType"), row.get("PriceId"), row.get("PriceCount"), cnt,
            )
            et = int(row.get("ElementType") or 27)
            ei = int(row.get("ElementId") or sid)
            ec = max(1, int(row.get("ElementCount") or 1)) * cnt
            entries.append({"Type": et, "Id": ei, "Count": ec})
            cur = dict(doc.get(str(sid)) or {"Id": sid, "BuyCount": 0})
            cur["BuyCount"] = int(cur.get("BuyCount") or 0) + cnt
            doc[str(sid)] = cur
        bundle = economy.grant_rewards(account_id, entries, source="myroom_shop_buy") if entries else economy.empty_bundle()
        repo.save_section(account_id, SEC_MYROOM_SHOP, doc)
        from . import mission_tracker
        mission_tracker.safe_record(account_id, 310, 1)
        return {"RewardInfoBundle": bundle}


# ------------------------------------------------------------------ 形象商店与名片商店（AvatarShop / IdCard）
def avatar_shop_buy(account_id: int, buy_infos: list[dict]) -> dict:
    with UnitOfWork(account_id):
        entries: list[dict] = []
        for bi in (buy_infos or []):
            sid = int(bi.get("ShopId") or 0)
            row = gamedata.avatar_shop_row(sid)
            if not row:
                continue
            ptypes = [int(row.get("PriceType") or 0), int(row.get("PremiumPriceType") or 0)]
            pcnts = [int(row.get("PriceCount") or 0), int(row.get("PremiumPriceCount") or 0)]
            is_free_initial = bool(int(row.get("IsInitialSelect") or 0) == 1 and economy_repo.grant_once(account_id, "avatar_initial_select", 1))
            if not is_free_initial:
                _consume_choice_or_default(account_id, bi.get("UseItemInfo"), ptypes, [0, 0], pcnts, 1)
            et = int(row.get("ElementType") or 49)
            ei = int(row.get("ElementId") or sid)
            ec = max(1, int(row.get("ElementCount") or 1))
            entries.append({"Type": et, "Id": ei, "Count": ec})
        return {"RewardInfoBundle": economy.grant_rewards(account_id, entries, source="avatar_shop_buy") if entries else economy.empty_bundle()}


def avatar_motion_shop_buy(account_id: int, shop_id: int) -> dict:
    row = gamedata.avatar_motion_shop_row(int(shop_id or 0))
    if not row:
        return {"RewardInfoBundle": economy.empty_bundle()}
    with UnitOfWork(account_id):
        _consume_choice_or_default(account_id, None, row.get("PriceType"), 0, row.get("PriceCount"), 1)
        et = int(row.get("ElementType") or 50)
        ei = int(row.get("ElementId") or shop_id)
        ec = max(1, int(row.get("ElementCount") or 1))
        return {"RewardInfoBundle": economy.grant_rewards(account_id, [{"Type": et, "Id": ei, "Count": ec}], source="avatar_motion_buy")}


def idcard_save(account_id: int, idcard_info: dict) -> None:
    clean = copy.deepcopy(idcard_info) if isinstance(idcard_info, dict) else {}
    with UnitOfWork(account_id):
        repo.save_section(account_id, SEC_IDCARD, clean)
        prof = account_repo.get_profile(account_id)
        ec = dict(prof.get("extra_contents") or {})
        ec["IdCardInfo"] = clean
        prof["extra_contents"] = ec
        account_repo.upsert_profile(account_id, prof)


def idcard_preset_delete(account_id: int, preset_id: int) -> None:
    with UnitOfWork(account_id):
        cur = dict(repo.get_section(account_id, "crud:id_card_preset") or {})
        if str(int(preset_id or 0)) in cur:
            cur.pop(str(int(preset_id)), None)
            repo.save_section(account_id, "crud:id_card_preset", cur)


def idcard_recovery(account_id: int) -> dict:
    saved = _load_dict(account_id, SEC_IDCARD)
    return {"RewardInfoBundle": economy.empty_bundle(), "IdCardInfo": saved}


def idcard_shop_info(account_id: int) -> dict:
    doc = _load_dict(account_id, SEC_IDCARD_SHOP)
    return {"ShopBuyInfo": [doc[k] for k in sorted(doc, key=lambda s: int(s) if s.isdigit() else 0)]}


def idcard_shop_buy(account_id: int, items: list[dict]) -> dict:
    with UnitOfWork(account_id):
        doc = _load_dict(account_id, SEC_IDCARD_SHOP)
        entries: list[dict] = []
        for it in (items or []):
            iid = int(it.get("Id") or 0)
            cnt = max(1, int(it.get("ItemCount") or 1))
            row = gamedata.idcard_shop_row(iid)
            if not row:
                continue
            _consume_choice_or_default(
                account_id, it.get("UseItemInfo"),
                row.get("PriceType"), row.get("PriceId"), row.get("PriceCount"), cnt,
            )
            entries.append({"Type": 47, "Id": iid, "Count": cnt})
            cur = dict(doc.get(str(iid)) or {"Id": iid, "BuyCount": 0})
            cur["BuyCount"] = int(cur.get("BuyCount") or 0) + cnt
            doc[str(iid)] = cur
        bundle = economy.grant_rewards(account_id, entries, source="idcard_shop_buy") if entries else economy.empty_bundle()
        repo.save_section(account_id, SEC_IDCARD_SHOP, doc)
        return {"RewardInfoBundle": bundle}
