# -*- coding: utf-8 -*-
"""通行证（Pass）领域服务：状态查询、购买激活（PassBuyType/价格校验）、等级/高级领奖。"""
from __future__ import annotations

import gamedata
import live_ops
from store import repo as legacy_repo
from store.repos import account_repo, economy_repo
from store.uow import UnitOfWork

from . import economy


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


def _premium_is_cash_only(pass_id: int) -> bool:
    prow = gamedata.pass_row(pass_id)
    if not prow:
        return False
    premium = [b for b in gamedata.pass_buy_rows(int(prow.get("PassLevelGroupId") or pass_id)) if int(b.get("Type") or 0) >= 1]
    return bool(premium) and all(int(b.get("CashProductId") or 0) > 0 for b in premium)


def _raw_pass_info(account_id: int) -> dict:
    """读取存档 PassInfo 并补齐可见通行证条目，不叠加免扣费的临时高级激活态。"""
    obj = dict(legacy_repo.get_section(account_id, "PassInfo") or {"PassInfo": [], "PassRewardInfo": []})
    rows = [dict(r) for r in (obj.get("PassInfo") or []) if isinstance(r, dict)]
    by_id = {int(r.get("Id") or 0): r for r in rows if int(r.get("Id") or 0)}
    for pid in (live_ops.get_pass_config().get("active_ids") or []):
        pid_i = int(pid or 0)
        if pid_i > 0 and pid_i not in by_id:
            entry = {"Id": pid_i, "Exp": 0, "ActivePremium1": False}
            rows.append(entry)
            by_id[pid_i] = entry
    cur_step = max(1, int(account_repo.get_profile(account_id).get("newbie_pass_step") or 1))
    for np_row in gamedata.newbie_pass_rows():
        pid_i = int(np_row.get("Id") or 0)
        if pid_i > 0 and int(np_row.get("NewbiePassStep") or 0) <= cur_step and pid_i not in by_id:
            entry = {"Id": pid_i, "Exp": 0, "ActivePremium1": False}
            rows.append(entry)
            by_id[pid_i] = entry
    obj["PassInfo"] = rows
    obj["PassRewardInfo"] = [dict(r) for r in (obj.get("PassRewardInfo") or []) if isinstance(r, dict)]
    return obj


def get_pass_info(account_id: int) -> dict:
    """只读投影通行证当前状态（叠加 live_ops.active_ids 与指南通行证，不写库也不读全局 player.data）。"""
    obj = _raw_pass_info(account_id)
    # 高级版只卖现金商品的通行证在自建服无法走 Neowiz 支付；「免扣费」开启时仅在投影中视为已激活，不落库
    if live_ops.get_pass_config().get("free_premium", False):
        for entry in obj["PassInfo"]:
            pid_i = int(entry.get("Id") or 0)
            if pid_i > 0 and not entry.get("ActivePremium1") and _premium_is_cash_only(pid_i):
                entry["ActivePremium1"] = True
    return obj


def _sync_newbie_pass_step(account_id: int, sec: dict | None = None) -> int:
    newbie_rows = gamedata.newbie_pass_rows()
    prof = account_repo.get_profile(account_id)
    orig_step = max(1, int(prof.get("newbie_pass_step") or 1))
    cur_step = orig_step
    if not newbie_rows:
        return cur_step
    by_step = {int(r.get("NewbiePassStep") or 0): r for r in newbie_rows}
    pass_sec = sec if isinstance(sec, dict) else get_pass_info(account_id)
    claimed_basic = {
        (int(r.get("PassId") or 0), int(r.get("Id") or 0))
        for r in (pass_sec.get("PassRewardInfo") or [])
        if isinstance(r, dict) and r.get("Basic")
    }
    while cur_step in by_step and (cur_step + 1) in by_step:
        row = by_step[cur_step]
        pid = int(row.get("Id") or 0)
        lgroup = int(row.get("PassLevelGroupId") or pid)
        lv_ids = [int(lv.get("Id") or 0) for lv in gamedata.pass_levels(lgroup) if int(lv.get("Id") or 0) > 0]
        if lv_ids and all((pid, lid) in claimed_basic for lid in lv_ids):
            cur_step += 1
        else:
            break
    if cur_step != orig_step:
        prof["newbie_pass_step"] = cur_step
        account_repo.upsert_profile(account_id, prof)
    return cur_step


def _unlocked_level(lgroup: int, exp: int) -> int:
    levels = gamedata.pass_levels(lgroup)
    if not levels:
        return 1
    ordered = sorted(levels, key=lambda r: int(r.get("Id") or 0))
    need_total = 0
    unlocked = int(ordered[0].get("Id") or 1)
    for idx, lv in enumerate(ordered):
        lid = int(lv.get("Id") or 0)
        if idx == 0:
            unlocked = max(unlocked, lid)
        elif exp >= need_total:
            unlocked = max(unlocked, lid)
        else:
            break
        need_total += max(0, int(lv.get("NextNeedExp") or 0))
    return unlocked


def _exp_for_unlock_levels(lgroup: int, cur_exp: int, unlock_levels: int) -> int:
    levels = sorted(gamedata.pass_levels(lgroup), key=lambda r: int(r.get("Id") or 0))
    if not levels:
        return cur_exp + max(1, unlock_levels) * 125
    cur_lv = _unlocked_level(lgroup, cur_exp)
    target_lv = cur_lv + max(1, unlock_levels)
    need_total = 0
    for lv in levels:
        lid = int(lv.get("Id") or 0)
        if lid >= target_lv:
            break
        need_total += max(0, int(lv.get("NextNeedExp") or 0))
    return max(cur_exp, need_total)


def buy_pass(account_id: int, pass_id: int, buy_type: int) -> int:
    """购买通行证等级（PassBuyType=0）或激活高级通行证（PassBuyType>=1）。"""
    pid = int(pass_id or 0)
    btype = int(buy_type or 0)
    prow = gamedata.pass_row(pid)
    if not prow:
        raise ValueError(f"Unknown PassId={pid}")
    lgroup = int(prow.get("PassLevelGroupId") or pid)
    free_prem = bool(live_ops.get_pass_config().get("free_premium", False))

    with UnitOfWork(account_id):
        obj = dict(legacy_repo.get_section(account_id, "PassInfo") or {"PassInfo": [], "PassRewardInfo": []})
        rows = [dict(r) for r in (obj.get("PassInfo") or []) if isinstance(r, dict)]
        row = next((x for x in rows if int(x.get("Id") or 0) == pid), None)
        if row is None:
            row = {"Id": pid, "Exp": 0, "ActivePremium1": False}
            rows.append(row)

        if btype >= 1 and bool(row.get("ActivePremium1")):
            raise ValueError(f"PassId={pid} premium already active")

        buy_cfg = None
        for bt in gamedata.pass_buy_rows(lgroup):
            if int(bt.get("Type") or 0) == btype:
                buy_cfg = bt
                break
        if buy_cfg is None:
            for bt in gamedata.pass_buy_rows(lgroup):
                if int(bt.get("Id") or 0) == btype:
                    buy_cfg = bt
                    break

        if not free_prem:
            if buy_cfg is None:
                raise ValueError(f"Missing PassBuyTable config pass={pid} buy_type={btype}")
            cost_type = int(buy_cfg.get("BuyItemType") or 3)
            cost_cnt = int(buy_cfg.get("BuyItemCount") or 0)
            if cost_cnt > 0:
                economy.consume_currency(account_id, cost_type, cost_cnt)

        unlock_cnt = int((buy_cfg or {}).get("UnlockLevel") or 0)
        if btype == 0:
            row["Exp"] = _exp_for_unlock_levels(lgroup, int(row.get("Exp") or 0), max(1, unlock_cnt))
        else:
            row["ActivePremium1"] = True
            if unlock_cnt > 0:
                row["Exp"] = _exp_for_unlock_levels(lgroup, int(row.get("Exp") or 0), unlock_cnt)
            elif btype == 2:
                row["Exp"] = int(row.get("Exp") or 0) + 1000

        obj["PassInfo"] = rows
        obj.setdefault("PassRewardInfo", [])
        legacy_repo.save_section(account_id, "PassInfo", obj)
        return int(row.get("Exp") or 0)


def add_pass_exp(account_id: int, pass_id: int, delta_exp: int) -> int:
    """为指定通行证增加经验（完成通行证/新手任务时调用）。"""
    pid = int(pass_id or 0)
    delta = max(0, int(delta_exp or 0))
    if pid <= 0 or delta <= 0:
        return 0
    with UnitOfWork(account_id):
        sec = _raw_pass_info(account_id)
        rows = [dict(r) for r in (sec.get("PassInfo") or []) if isinstance(r, dict)]
        row = next((x for x in rows if int(x.get("Id") or 0) == pid), None)
        if row is None:
            row = {"Id": pid, "Exp": 0, "ActivePremium1": False}
            rows.append(row)
        new_exp = int(row.get("Exp") or 0) + delta
        row["Exp"] = new_exp
        sec["PassInfo"] = rows
        sec.setdefault("PassRewardInfo", [])
        legacy_repo.save_section(account_id, "PassInfo", sec)
        return new_exp


def claim_pass_reward(account_id: int, is_all: bool, pass_id: int, level_id: int, reward_type: int) -> tuple[dict, int]:
    """领取通行证等级奖励：校验通行证存在、等级已解锁、高级权限及幂等。"""
    pid = int(pass_id or 0)
    prow = gamedata.pass_row(pid)
    if not prow:
        raise ValueError(f"Unknown PassId={pid}")
    lgroup = int(prow.get("PassLevelGroupId") or pid)
    levels = gamedata.pass_levels(lgroup) if is_all else (
        [gamedata.pass_level_row(lgroup, int(level_id or 0))] if gamedata.pass_level_row(lgroup, int(level_id or 0)) else []
    )
    if not is_all and not levels:
        raise ValueError(f"Unknown PassLevel pass={pid} level={level_id}")

    rt_kind = int(reward_type or 0)
    with UnitOfWork(account_id):
        sec = _raw_pass_info(account_id)
        pstate = next((x for x in (sec.get("PassInfo") or []) if int(x.get("Id") or 0) == pid), None)
        exp = int((pstate or {}).get("Exp") or 0)
        has_premium = bool((pstate or {}).get("ActivePremium1")) or (
            bool(live_ops.get_pass_config().get("free_premium", False)) and _premium_is_cash_only(pid)
        )
        max_lv = _unlocked_level(lgroup, exp)

        if not is_all and rt_kind != 0 and not has_premium:
            raise ValueError(f"PassId={pid} premium not active")
        if not is_all and int(level_id or 0) > max_lv:
            raise ValueError(f"PassId={pid} level={level_id} not reached (unlocked={max_lv})")

        rw_rows = [dict(r) for r in (sec.get("PassRewardInfo") or []) if isinstance(r, dict)]
        by_key = {(int(r.get("PassId") or 0), int(r.get("Id") or 0)): r for r in rw_rows}
        entries: list[dict] = []
        changed_rw = False
        max_claimed_lv = 0
        for lv in levels:
            lid = int(lv.get("Id") or 0)
            if lid <= 0 or lid > max_lv:
                continue
            kinds_to_claim = [0, 1] if (is_all and has_premium) else ([0] if is_all else [rt_kind])
            for k in kinds_to_claim:
                if k != 0 and not has_premium:
                    continue
                if k == 0:
                    rt, ri, rc = int(lv.get("BasicRewardType") or 0), int(lv.get("BasicRewardId") or 0), int(lv.get("BasicRewardCount") or 0)
                else:
                    rt, ri, rc = int(lv.get("Pass1RewardType") or 0), int(lv.get("Pass1RewardId") or 0), int(lv.get("Pass1RewardCount") or 0)
                if rt in (economy.REWARD_TYPE_CHAR, economy.REWARD_TYPE_EQUIP, economy.REWARD_TYPE_COSTUME) and rc <= 0:
                    rc = 1
                if rt > 0 and rc > 0 and economy_repo.grant_once(account_id, f"pass:{pid}:{k}", lid):
                    entries.append({"Type": rt, "Id": ri, "Count": rc})
                    rec = by_key.get((pid, lid))
                    if rec is None:
                        rec = {"PassId": pid, "Id": lid, "Basic": False, "Premium1": False}
                        rw_rows.append(rec)
                        by_key[(pid, lid)] = rec
                    if k == 0:
                        rec["Basic"] = True
                    else:
                        rec["Premium1"] = True
                    changed_rw = True
                    max_claimed_lv = max(max_claimed_lv, lid)

        if changed_rw:
            sec["PassRewardInfo"] = rw_rows
            legacy_repo.save_section(account_id, "PassInfo", sec)
            try:
                from . import mission_tracker
                mission_tracker.safe_record(account_id, 223, sub_type=max_claimed_lv, match_gte_sub=True, set_value=1)
            except ImportError:
                pass
        bundle = economy.grant_rewards(account_id, _merge_entries(entries), source=f"pass {pid} x{len(entries)}") if entries else economy.empty_bundle()
        step = _sync_newbie_pass_step(account_id, sec)
        return (bundle, step)
