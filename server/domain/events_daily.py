# -*- coding: utf-8 -*-
"""Batch 1：每日刷新/体力恢复引擎、签到、活动代币兑换、活动剧情/战斗与每日剧情。"""
from __future__ import annotations

import copy
import random
import time

import gamedata
import live_ops
from store import repo
from store.repos import account_repo, mail_mission_repo
from store.uow import UnitOfWork
from templates import templates

from . import clock, economy

SEC_DAILY = "daily:state"
SEC_ATTENDANCE = "attendance:state"
SEC_EXCHANGE = "event:exchange"
SEC_EV_STORY = "event:story"
SEC_EV_BATTLE = "event:battle"
SEC_DAILY_STORY = "daily:story"

DAILY_AP_FLOORS: list[tuple[int, str, int]] = [
    (15, "PvpTicket", 40),
    (21, "FreeHuntingAp", 60),
    (30, "EventApFree", 5),
    (32, "FreeTorchLightAp", 60),
    (35, "RogueLikeAp", 10),
    (41, "DatingApFree", 999),
    (52, "ColosseumApFree", 100),
    (71, "FriendshipApFree", 3),
]


def _now_ms() -> int:
    return clock.now_ms()


def _day_key(ms: int | None = None) -> int:
    return clock.daily_int(ms)


def _day_start_ms(ms: int | None = None) -> int:
    return clock.next_daily_ms(ms) - clock.DAY_MS


def _load_dict(account_id: int, sec: str) -> dict:
    raw = repo.get_section(account_id, sec)
    return copy.deepcopy(raw) if isinstance(raw, dict) else {}


# ------------------------------------------------------------------ 每日刷新 / 体力恢复
def ensure_daily_reset(account_id: int) -> dict:
    """按统一 KST 05:00 (= UTC 20:00) 日/周切时钟执行体能补满与跨周期状态重置。"""
    now = _now_ms()
    today = _day_key(now)
    this_week = clock.weekly_key(now)
    with UnitOfWork(account_id):
        st = _load_dict(account_id, SEC_DAILY)
        last_day = int(st.get("last_reset_day") or 0)
        last_week = str(st.get("last_reset_week") or "")
        if last_day == today and last_week == this_week and st.get("last_charge_ms"):
            return st

        prof = account_repo.get_profile(account_id)
        extra = dict(prof.get("extra_user") or {})
        for _rtype, field, floor_val in DAILY_AP_FLOORS:
            cur = int(extra.get(field) or 0)
            if cur < floor_val:
                extra[field] = floor_val
        prof["extra_user"] = extra
        account_repo.upsert_profile(account_id, prof)

        if last_day != today:
            mail_mission_repo.reset_periodic_missions(account_id, (0,))
            from . import gacha as gacha_dom
            from . import mission_tracker
            mission_tracker.reset_periodic_event_missions(account_id, daily=True, weekly=False)
            gacha_dom.reset_daily_gacha_pick_counts(account_id)
            # 重置其余子系统的每日领奖/购买计数（仅在存在记录且跨日时修改）
            for sec_name, flag_key, reset_val in (
                ("endgame:evil_castle", "daily_reward_claimed", False),
                ("endgame:total_war", "daily_reward_claimed", False),
                ("life:cafeteria", "daily_npc_currency", 0),
                ("life:dating", "daily_purchase_count", 0),
            ):
                sub = repo.get_section(account_id, sec_name)
                if isinstance(sub, dict) and sub:
                    updated = dict(sub)
                    if sec_name == "life:cafeteria":
                        updated["daily_npc_currency"] = 0
                        updated["daily_regular_costumes"] = updated.get("daily_regular_costumes") or []
                        updated["rewarded_daily_regular"] = []
                    else:
                        updated[flag_key] = reset_val
                    repo.save_section(account_id, sec_name, updated)

        if last_week != this_week:
            mail_mission_repo.reset_periodic_missions(account_id, (1,))
            from . import mission_tracker, world_quest
            mission_tracker.reset_periodic_event_missions(account_id, daily=False, weekly=True)
            world_quest.reset_weekly_today_quests(account_id)

        st = {
            "last_reset_day": today,
            "last_reset_week": this_week,
            "last_charge_ms": now,
        }
        repo.save_section(account_id, SEC_DAILY, st)
        return st


def charge_cost_info(account_id: int, element_types: list[int] | None = None) -> dict:
    st = ensure_daily_reset(account_id)
    now = int(st.get("last_charge_ms") or _now_ms())
    prof = account_repo.get_profile(account_id)
    extra = dict(prof.get("extra_user") or {})
    field_map = {rt: field for rt, field, _ in DAILY_AP_FLOORS}
    field_map[55] = "FishingMultiAp"

    req_types = [int(t) for t in (element_types or []) if int(t) > 0]
    if not req_types:
        req_types = [rt for rt, _, _ in DAILY_AP_FLOORS] + [55]

    out: list[dict] = []
    for rt in req_types:
        field = field_map.get(rt)
        if field:
            if field == "DatingApFree":
                cnt = max(999, int(extra.get(field) or 0))
            elif field == "FriendshipApFree" and field not in extra:
                cnt = 3
            else:
                cnt = int(extra.get(field) or 0)
        else:
            cnt = 0
        out.append({
            "LastChargeTime": now,
            "CostItemInfo": {"Type": rt, "Count": cnt},
        })
    return {"CostTimeInfo": out, "EventScheduleInfo": []}


# ------------------------------------------------------------------ 签到（常驻/限时/登录通行证）
def _attendance_group(st: dict, row: dict) -> int:
    """当前签到奖励组（登录加成每满一轮会切到 NextId）。"""
    sid = int(row.get("EventScheduleId") or 0)
    return int((st.get("always_group") or {}).get(str(sid)) or row.get("AttendanceGroupId") or 0)


def _always_rows() -> list[dict]:
    rows = list((templates.obj("Attendance") or {}).get("AttendanceAlwaysInfo") or [])
    return copy.deepcopy(rows) or [{"EventScheduleId": 1, "AttendanceGroupId": 1, "AttendanceCount": 0}]


def _attendance_claimed(st: dict, gid: int, count: int) -> tuple[set[int], set[int]]:
    """返回 (已标记领取的天数, 已发放奖励的天数)。旧存档没有记录时，只把实际签到发过的天数算作已发放。"""
    paid = (st.get("always_paid") or {}).get(str(gid))
    if paid is None:
        n = len(st.get("days_claimed") or [])
        paid = range(max(1, count - n + 1), count + 1)
    marked = (st.get("always_marked") or {}).get(str(gid)) or []
    return {int(x) for x in marked}, {int(x) for x in paid}


def attendance_history(account_id: int) -> list[dict]:
    """客户端用 EventRewardHistory 判断签到哪些天已领取；每个常驻签到都必须有一条，否则活动页会出错。"""
    # 客户端登录时先取历史、后签到，且活动页不会自己补领；先完成当日签到，历史才包含今天
    claim_attendance(account_id)
    st = _load_dict(account_id, SEC_ATTENDANCE)
    out: list[dict] = []
    for row in _always_rows():
        sid, gid = int(row.get("EventScheduleId") or 0), _attendance_group(st, row)
        count = int((st.get("always_progress") or {}).get(str(gid), row.get("AttendanceCount") or 0))
        marked, paid = _attendance_claimed(st, gid, count)
        out.append({"EventScheduleId": sid, "EventGroupId": gid, "RewardId": sorted(marked | paid)})
    return out


def mark_attendance_reward(account_id: int, schedule_id: int, group_id: int, reward_id: int) -> bool:
    """处理签到页的 EventReward。返回 False 表示不是常驻签到活动。"""
    sid, rid = int(schedule_id or 0), int(reward_id or 0)
    row = next((r for r in _always_rows() if int(r.get("EventScheduleId") or 0) == sid), None)
    if row is None:
        return False
    with UnitOfWork(account_id):
        st = _load_dict(account_id, SEC_ATTENDANCE)
        gid = _attendance_group(st, row)
        count = int((st.get("always_progress") or {}).get(str(gid), row.get("AttendanceCount") or 0))
        hit = next((r for r in gamedata.attendance_always_rewards(gid) if int(r.get("Id") or 0) == rid), None)
        if int(group_id or 0) != gid or hit is None or int(hit.get("AttendanceCount") or rid) > count:
            return True
        marked, paid = _attendance_claimed(st, gid, count)
        if rid not in paid and int(hit.get("RewardType") or 0) > 0:
            economy.grant_rewards(account_id, [{
                "Type": int(hit["RewardType"]), "Id": int(hit.get("RewardId") or 0),
                "Count": max(1, int(hit.get("RewardCount") or 1)),
            }], source=f"attendance page {sid}/{gid}/{rid}")
        st.setdefault("always_marked", {})[str(gid)] = sorted(marked | {rid})
        st.setdefault("always_paid", {})[str(gid)] = sorted(paid | {rid})
        repo.save_section(account_id, SEC_ATTENDANCE, st)
    return True


def _attendance_dto(st: dict) -> dict:
    tpl = copy.deepcopy(templates.obj("Attendance") or {})
    always_prog: dict = st.get("always_progress") or {}
    limit_prog: dict = st.get("limit_progress") or {}

    always_list = list(tpl.get("AttendanceAlwaysInfo") or [])
    if not always_list:
        always_list = [{"EventScheduleId": 1, "AttendanceGroupId": 1, "AttendanceCount": 0}]
    for row in always_list:
        gid = _attendance_group(st, row) or 1
        row["AttendanceGroupId"] = gid
        if str(gid) in always_prog:
            row["AttendanceCount"] = int(always_prog[str(gid)])

    limit_list = list(tpl.get("AttendanceLimitInfo") or [])
    by_sched = {int(x.get("LimitEventScheduleId") or 0): x for x in limit_list}
    for ev in (live_ops.get_all().get("events", {}).get("schedules") or []):
        if ev.get("IsActive") and int(ev.get("EventType") or 0) == 1:
            sid = int(ev.get("Id") or 0)
            eid = int(ev.get("EventId") or 1)
            if sid and sid not in by_sched:
                grp = {
                    "LimitEventScheduleId": sid,
                    "AttendanceLimitInfo": [{"GroupId": eid, "Id": int(limit_prog.get(str(sid)) or 0)}],
                }
                limit_list.append(grp)
                by_sched[sid] = grp

    return {
        "AttendanceAlwaysInfo": always_list,
        "AttendanceLimitInfo": limit_list,
        "SubscribeAttendanceInfo": list(tpl.get("SubscribeAttendanceInfo") or []),
        "AttendancePackageInfo": list(tpl.get("AttendancePackageInfo") or []),
        "AttendanceEventRewardObtainInfo": list(st.get("event_obtain") or tpl.get("AttendanceEventRewardObtainInfo") or []),
        "LoginPassPackageInfo": _login_pass_dto(st, tpl),
        "AttendanceInfo": dict(tpl.get("AttendanceInfo") or {}),
        "MembershipRewardInfo": list(tpl.get("MembershipRewardInfo") or []),
    }


def attendance_info(account_id: int) -> dict:
    st = _load_dict(account_id, SEC_ATTENDANCE)
    ts_list = [int(x) for x in (st.get("timestamps") or []) if int(x) > 0]
    if not ts_list:
        tpl = templates.obj("AttendanceInfo") or {}
        ts_list = [int(x) for x in (tpl.get("AttendanceTime") or []) if int(x) > 0]
    return {"AttendanceTime": ts_list}


# ------------------------------------------------------------------ 登录通行证（LoginPass）与钻石月卡每日奖励
# 月卡每日免费钻石数不在客户端数据表中，由此处配置：{票券: (名称, 每日数量)}
MONTHLY_CARD_DAILY: dict[int, tuple[str, int]] = {
    36: ("钻石月卡礼包1", 60),
    37: ("钻石月卡礼包2", 125),
}


def _login_pass_dto(st: dict, tpl: dict) -> list[dict]:
    prog = st.get("login_pass") or {}
    out = []
    for row in (tpl.get("LoginPassPackageInfo") or []):
        r = dict(row)
        r["Id"] = int(prog.get(str(int(r.get("GroupId") or 0)), r.get("Id") or 0))
        out.append(r)
    return out


def _backfill_always_group(account_id: int, st: dict, gid: int, count: int) -> bool:
    """补发指定常驻签到组内已到天数却未发放过的奖励（邮箱发放，幂等）。"""
    from . import mail_shop
    paid = _attendance_claimed(st, gid, count)[1]
    changed = False
    for r in gamedata.attendance_always_rewards(gid):
        day = int(r.get("Id") or 0)
        if day in paid or int(r.get("AttendanceCount") or day) > count or int(r.get("RewardType") or 0) <= 0:
            continue
        rt, rid, rc = int(r["RewardType"]), int(r.get("RewardId") or 0), max(1, int(r.get("RewardCount") or 1))
        items = gamedata.open_random_box(rid, rc) if rt == 9 else [{"Type": rt, "Id": rid, "Count": rc}]
        if items:
            mail_shop.enqueue_mail(account_id, items, title=f"登录活动第{day}天奖励", message="登录活动奖励已送达。", sender="商店")
        paid.add(day)
        changed = True
    st.setdefault("always_paid", {})[str(gid)] = sorted(paid)
    return changed


def _pay_login_extras(account_id: int, st: dict, today: int, new_day: bool) -> bool:
    """登录通行证按登录天数逐日发奖（基础 + 已购买的付费档），月卡每日发钻石；均走邮箱且幂等。返回 st 是否改动。"""
    from store.repos import economy_repo
    from . import mail_shop
    now = _now_ms()
    tickets = {
        int(it.get("Id") or 0): int(it.get("ExpiryTime") or 0)
        for it in economy_repo.list_items(account_id)
        if int(it.get("Type") or 0) == economy.REWARD_TYPE_CONTENT_TICKET and int(it.get("Count") or 0) > 0
    }
    changed = False
    # 签到活动中已到天数却从未发奖的（旧模板直接从第 2 天算起），补发到邮箱
    for row in _always_rows():
        gid = _attendance_group(st, row)
        count = int((st.get("always_progress") or {}).get(str(gid)) or 0)
        if _backfill_always_group(account_id, st, gid, count):
            changed = True
    prog = dict(st.get("login_pass") or {})
    for row in ((templates.obj("Attendance") or {}).get("LoginPassPackageInfo") or []):
        gid = int(row.get("GroupId") or 0)
        rows = gamedata.login_pass_rows(gid)
        if not rows:
            continue
        cur = prog.get(str(gid))
        if cur is None:
            nxt = min(len(rows), max(1, len(st.get("days_claimed") or [])))
        else:
            nxt = min(len(rows), int(cur) + (1 if new_day else 0))
        if cur is None or int(cur) != nxt:
            prog[str(gid)] = nxt
            changed = True
        for r in rows[:nxt]:
            day = int(r.get("Id") or 0)
            for kind, label in (("Free", "免费"), ("Premium", "付费")):
                if kind == "Premium" and int(r.get("ContentTicketId") or 0) not in tickets:
                    continue
                box = int(r.get(f"{kind}RewardId") or 0)
                items = gamedata.open_random_box(box, max(1, int(r.get(f"{kind}RewardCount") or 1))) if box else []
                if items and economy_repo.grant_once(account_id, f"loginpass:{gid}:{kind}", day):
                    mail_shop.enqueue_mail(account_id, items, title=f"登录通行证第{day}天{label}奖励",
                                           message="登录通行证奖励已送达。", sender="商店")
    st["login_pass"] = prog
    for tid, (name, count) in MONTHLY_CARD_DAILY.items():
        if count > 0 and tickets.get(tid, 0) > now and economy_repo.grant_once(account_id, f"monthly:{tid}", today):
            mail_shop.enqueue_mail(account_id, [{"Type": economy.REWARD_TYPE_FREE_JEWELRY, "Id": 0, "Count": count}],
                                   title=name, message=f"{name}登录奖励已送达。", sender="商店")
    return changed


def claim_attendance(account_id: int) -> dict:
    """签到领奖：同一自然日内幂等，首次签到推进常驻与限时签到并发放对应奖励。"""
    now = _now_ms()
    today = _day_key(now)
    with UnitOfWork(account_id):
        st = _load_dict(account_id, SEC_ATTENDANCE)
        claimed_days = set(int(d) for d in (st.get("days_claimed") or []))
        always_prog = dict(st.get("always_progress") or {})
        limit_prog = dict(st.get("limit_progress") or {})
        timestamps = list(st.get("timestamps") or [])
        event_obtain = list(st.get("event_obtain") or [])

        new_day = today not in claimed_days
        if new_day:
            claimed_days.add(today)
            timestamps.append(_day_start_ms(now))
            dto_snap = _attendance_dto(st)
            reward_entries: list[dict] = []

            for a in dto_snap.get("AttendanceAlwaysInfo") or []:
                gid = int(a.get("AttendanceGroupId") or 0)
                if gid <= 0:
                    continue
                cur_cnt = int(always_prog.get(str(gid), a.get("AttendanceCount") or 0))
                rows = gamedata.attendance_always_rewards(gid)
                paid_map = st.setdefault("always_paid", {})
                if str(gid) not in paid_map:
                    paid_map[str(gid)] = sorted(_attendance_claimed(st, gid, cur_cnt)[1])
                if rows and cur_cnt >= len(rows):
                    # 轮转前先补发旧组中已到达但从未发放的历史天数（如旧模板从第 2 天起算）
                    _backfill_always_group(account_id, st, gid, cur_cnt)
                    nxt = gamedata.attendance_always_next_group(gid)
                    if nxt <= 0:
                        continue  # 限定天数的签到已领满，不再重复发奖
                    st.setdefault("always_group", {})[str(int(a.get("EventScheduleId") or 0))] = nxt
                    gid, cur_cnt = nxt, 0
                    rows = gamedata.attendance_always_rewards(gid)
                    paid_map[str(gid)] = []
                    st.setdefault("always_marked", {})[str(gid)] = []
                next_cnt = cur_cnt + 1
                always_prog[str(gid)] = next_cnt
                hit = next((r for r in rows if int(r.get("AttendanceCount") or r.get("Id") or 0) == next_cnt), None)
                if hit is not None:
                    paid_map[str(gid)] = sorted({int(x) for x in paid_map[str(gid)]} | {int(hit.get("Id") or next_cnt)})
                if hit and int(hit.get("RewardType") or 0) > 0:
                    reward_entries.append({
                        "Type": int(hit["RewardType"]),
                        "Id": int(hit.get("RewardId") or 0),
                        "Count": max(1, int(hit.get("RewardCount") or 1)),
                    })

            for lim in dto_snap.get("AttendanceLimitInfo") or []:
                sid = int(lim.get("LimitEventScheduleId") or 0)
                sub_list = lim.get("AttendanceLimitInfo") or []
                gid = int((sub_list[0] if sub_list else {}).get("GroupId") or sid)
                cur_day = int(limit_prog.get(str(sid)) or 0) + 1
                limit_prog[str(sid)] = cur_day
                rows = gamedata.attendance_rewards(gid)
                hit = next((r for r in rows if int(r.get("Id") or 0) == cur_day), None)
                if hit and int(hit.get("RewardType") or 0) > 0:
                    reward_entries.append({
                        "Type": int(hit["RewardType"]),
                        "Id": int(hit.get("RewardId") or 0),
                        "Count": max(1, int(hit.get("RewardCount") or 1)),
                    })
                else:
                    lim_rows = gamedata.attendance_limit_rewards(gid)
                    hit_lim = next((r for r in lim_rows if int(r.get("Id") or 0) == cur_day), None)
                    rbox_id = int((hit_lim or {}).get("RandomBoxId") or 0)
                    if rbox_id > 0:
                        reward_entries.append({"Type": 9, "Id": rbox_id, "Count": 1})
                if sid:
                    event_obtain.append({"EventScheduleId": sid, "GroupId": gid, "Id": cur_day})

            if reward_entries:
                economy.grant_rewards(account_id, reward_entries, source=f"attendance day={today}")

            st["days_claimed"] = sorted(claimed_days)
            st["always_progress"] = always_prog
            st["limit_progress"] = limit_prog
            st["timestamps"] = timestamps[-90:]
            st["event_obtain"] = event_obtain[-60:]
            repo.save_section(account_id, SEC_ATTENDANCE, st)

        if _pay_login_extras(account_id, st, today, new_day):
            repo.save_section(account_id, SEC_ATTENDANCE, st)
        return _attendance_dto(st)


# ------------------------------------------------------------------ 活动代币兑换所（EventExchange）
def _default_exchange_state(account_id: int) -> dict:
    st = _load_dict(account_id, SEC_EXCHANGE)
    if st.get("exchanges"):
        return st
    exchanges: dict[str, dict] = {}
    rewards: dict[str, dict] = {}
    tpl = templates.obj("EventExchangeInfo") or {}
    for row in (tpl.get("EventExchangeInfo") or []):
        uid = int(row.get("EventUid") or 0)
        gid = int(row.get("GroupId") or 0)
        if uid and gid:
            exchanges[str(uid)] = {
                "EventUid": uid,
                "GroupId": gid,
                "Page": int(row.get("Page") or 1),
                "KeyCount": int(row.get("KeyCount") or 0),
                "FreeRemainCount": int(row.get("FreeRemainCount") or 0),
                "FreeResetTime": int(row.get("FreeResetTime") or _now_ms() + 86400000),
            }
    for rrow in (tpl.get("EventExchangeRewardInfo") or []):
        uid = int(rrow.get("EventUid") or 0)
        gid = int(rrow.get("GroupId") or 0)
        rid = int(rrow.get("Id") or 0)
        if uid and rid:
            rewards[f"{uid}:{gid}:{rid}"] = {
                "EventUid": uid,
                "GroupId": gid,
                "Id": rid,
                "Count": int(rrow.get("Count") or 0),
            }

    # 合并 live_ops 里正在开启的 EventType=7（代币兑换）活动
    for ev in (live_ops.get_all().get("events", {}).get("schedules") or []):
        if ev.get("IsActive") and int(ev.get("EventType") or 0) == 7:
            uid = int(ev.get("Id") or 0)
            gid = int(ev.get("EventId") or 0)
            if uid and gid and str(uid) not in exchanges:
                grp = gamedata.event_exchange_group(gid) or {}
                exchanges[str(uid)] = {
                    "EventUid": uid,
                    "GroupId": gid,
                    "Page": int(grp.get("StartPageId") or 1),
                    "KeyCount": 0,
                    "FreeRemainCount": int(grp.get("FreeCount") or 0),
                    "FreeResetTime": _now_ms() + 86400000,
                }
    return {"exchanges": exchanges, "rewards": rewards}


def event_mission_info(account_id: int) -> dict:
    from . import mission_tracker
    from . import social_life as sl_dom
    fr_missions = sl_dom.friendship_event_missions(account_id)
    fr_gids = {int(m.get("GroupId") or 0) for m in fr_missions}
    ev_map = mission_tracker.active_event_mission_group_map(account_id)
    base_list: list[dict] = []
    for m in mail_mission_repo.list_missions(account_id):
        if int(m.get("GroupType") or 0) != 2:
            continue
        gid = int(m.get("GroupId") or 0)
        mid = int(m.get("Id") or 0)
        if gid in fr_gids:
            continue
        eid = int(m.get("EventId") or 0)
        if eid <= 0:
            if gid in ev_map and ev_map[gid]:
                eid = int(ev_map[gid][0])
            else:
                revs = gamedata.event_mission_groups_by_mission_group(gid)
                eid = int(revs[0].get("Id") or 0) if revs else 0
        base_list.append({
            "EventId": eid,
            "GroupId": gid,
            "Id": mid,
            "Value": int(m.get("Value") or 0),
            "IsComplete": bool(m.get("IsComplete")),
        })
    return {"MissionInfo": base_list + fr_missions}


def event_exchange_info(account_id: int) -> dict:
    st = _default_exchange_state(account_id)
    ex_map = dict(st.get("exchanges") or {})
    # 始终把 live_ops 新上架的 EventType=7 并入返回
    for ev in (live_ops.get_all().get("events", {}).get("schedules") or []):
        if ev.get("IsActive") and int(ev.get("EventType") or 0) == 7:
            uid = int(ev.get("Id") or 0)
            gid = int(ev.get("EventId") or 0)
            if uid and gid and str(uid) not in ex_map:
                grp = gamedata.event_exchange_group(gid) or {}
                ex_map[str(uid)] = {
                    "EventUid": uid,
                    "GroupId": gid,
                    "Page": int(grp.get("StartPageId") or 1),
                    "KeyCount": 0,
                    "FreeRemainCount": int(grp.get("FreeCount") or 0),
                    "FreeResetTime": _now_ms() + 86400000,
                }
    ex_list = [ex_map[k] for k in sorted(ex_map, key=lambda s: int(s) if s.isdigit() else 0)]
    rw_list = [st["rewards"][k] for k in sorted(st.get("rewards") or {})]
    return {"EventExchangeInfo": ex_list, "EventExchangeRewardInfo": rw_list}


def event_exchange_reward(account_id: int, event_uid: int, exchange_count: int = 1,
                          use_items: list[dict] | None = None) -> dict:
    uid = int(event_uid or 0)
    cnt = max(1, int(exchange_count or 1))
    shop_free = bool(live_ops.get_overrides().get("shop_free", False))
    with UnitOfWork(account_id):
        st = _default_exchange_state(account_id)
        ex_map = st.setdefault("exchanges", {})
        rw_map = st.setdefault("rewards", {})
        ex = ex_map.get(str(uid))
        if ex is None:
            sched = next((e for e in (live_ops.get_all().get("events", {}).get("schedules") or [])
                          if int(e.get("Id") or 0) == uid), None)
            gid = int((sched or {}).get("EventId") or 1)
            grp = gamedata.event_exchange_group(gid) or {}
            ex = {
                "EventUid": uid,
                "GroupId": gid,
                "Page": int(grp.get("StartPageId") or 1),
                "KeyCount": 0,
                "FreeRemainCount": int(grp.get("FreeCount") or 0),
                "FreeResetTime": _now_ms() + 86400000,
            }
            ex_map[str(uid)] = ex

        gid = int(ex.get("GroupId") or 1)
        page = int(ex.get("Page") or 1)
        grp = gamedata.event_exchange_group(gid) or {}

        # 先检查兑换池可用奖励，防止池空仍然扣币！
        pool = gamedata.event_exchange_page_rows(gid, page)
        available: list[dict] = []
        for r in pool:
            rid = int(r.get("Id") or 0)
            max_cnt = max(1, int(r.get("SetCount") or 1))
            got = int((rw_map.get(f"{uid}:{gid}:{rid}") or {}).get("Count") or 0)
            if got < max_cnt:
                available.append(r)
        if not available:
            raise ValueError(f"Event exchange pool is empty: uid={uid} group={gid} page={page}")

        if not shop_free:
            free_rem = int(ex.get("FreeRemainCount") or 0)
            if free_rem >= cnt:
                ex["FreeRemainCount"] = free_rem - cnt
            else:
                if use_items:
                    for ui in use_items:
                        ut = int(ui.get("Type") or 0)
                        ui_id = int(ui.get("Id") or 0)
                        uc = int(ui.get("Count") or 0)
                        if ut > 0 and uc > 0:
                            economy.consume_currency(account_id, ut, uc, ui_id)
                else:
                    cost_type = int(grp.get("ItemType") or 0)
                    cost_id = int(grp.get("ItemId") or 0)
                    cost_cnt = max(0, int(grp.get("ItemCount") or 0)) * cnt
                    if cost_type > 0 and cost_cnt > 0:
                        economy.consume_currency(account_id, cost_type, cost_cnt, cost_id)

        reward_entries: list[dict] = []
        changed_ids: set[int] = set()
        for _ in range(cnt):
            if not available:
                break
            weights = [max(1, int(r.get("Ratio") or 1)) for r in available]
            picked = random.choices(available, weights=weights, k=1)[0]
            rid = int(picked["Id"])
            key = f"{uid}:{gid}:{rid}"
            cur_rw = rw_map.setdefault(key, {"EventUid": uid, "GroupId": gid, "Id": rid, "Count": 0})
            cur_rw["Count"] = int(cur_rw.get("Count") or 0) + 1
            changed_ids.add(rid)
            if int(picked.get("KeyType") or 0) > 0:
                ex["KeyCount"] = int(ex.get("KeyCount") or 0) + 1
            rt = int(picked.get("RewardItemType") or 0)
            if rt > 0:
                reward_entries.append({
                    "Type": rt,
                    "Id": int(picked.get("RewardItemId") or 0),
                    "Count": max(1, int(picked.get("RewardItemCount") or 1)),
                })
            max_cnt = max(1, int(picked.get("SetCount") or 1))
            if cur_rw["Count"] >= max_cnt:
                available = [r for r in available if int(r["Id"]) != rid]

        bundle = economy.grant_rewards(account_id, reward_entries, source=f"event_exchange uid={uid} page={page}") if reward_entries else economy.empty_bundle()
        repo.save_section(account_id, SEC_EXCHANGE, st)
        changed_list = [dict(rw_map[f"{uid}:{gid}:{rid}"]) for rid in sorted(changed_ids)]
        return {
            "RewardInfoBundle": bundle,
            "ChangeExchangeRewardInfo": changed_list,
            "EventExchangeInfo": dict(ex),
        }


def event_exchange_next_page(account_id: int, event_uid: int, group_id: int = 0) -> None:
    uid = int(event_uid or 0)
    with UnitOfWork(account_id):
        st = _default_exchange_state(account_id)
        ex_map = st.setdefault("exchanges", {})
        ex = ex_map.get(str(uid))
        gid = int(group_id or (ex or {}).get("GroupId") or 1)
        grp = gamedata.event_exchange_group(gid) or {}
        start_p = int(grp.get("StartPageId") or 1)
        end_p = int(grp.get("EndPageId") or 999)
        if ex is None:
            ex = {"EventUid": uid, "GroupId": gid, "Page": start_p, "KeyCount": 0, "FreeRemainCount": 0, "FreeResetTime": _now_ms() + 86400000}
            ex_map[str(uid)] = ex
        cur_p = int(ex.get("Page") or start_p)
        if cur_p < end_p:
            ex["Page"] = cur_p + 1
        elif int(grp.get("IsRepeatableReward") or 0) > 0:
            ex["Page"] = start_p
            st["rewards"] = {k: v for k, v in (st.get("rewards") or {}).items() if not k.startswith(f"{uid}:{gid}:")}
        ex["KeyCount"] = 0
        repo.save_section(account_id, SEC_EXCHANGE, st)


# ------------------------------------------------------------------ 活动剧情 / 活动战斗 / 每日剧情
def pack_event_story_info(account_id: int, event_uids: list[int] | int) -> list[dict]:
    doc = _load_dict(account_id, SEC_EV_STORY)
    uids = [int(u) for u in event_uids] if isinstance(event_uids, list) else [int(event_uids or 0)]
    out: list[dict] = []
    for uid in uids:
        if not uid:
            continue
        rows = doc.get(str(uid))
        if isinstance(rows, list):
            out.extend(rows)
    return out


def pack_event_story_clear(account_id: int, event_uid: int, group_id: int, story_id: int) -> dict:
    uid, gid, sid = int(event_uid or 0), int(group_id or 0), int(story_id or 0)
    with UnitOfWork(account_id):
        doc = _load_dict(account_id, SEC_EV_STORY)
        cleared = list(doc.get(str(uid)) or [])
        already = any(int(x.get("GroupId") or 0) == gid and int(x.get("Id") or 0) == sid for x in cleared)
        entry = {"EventUid": uid, "GroupId": gid, "Id": sid}
        if not already:
            cleared.append(entry)
            doc[str(uid)] = cleared
            repo.save_section(account_id, SEC_EV_STORY, doc)
            row = gamedata.pack_event_story_row(gid, sid) or {}
            rw = gamedata.normalize_reward_entries(
                row.get("RewardType"), row.get("RewardId"), row.get("RewardCount")
            )
            bundle = economy.grant_rewards(account_id, rw, source=f"pack_event_story {gid}/{sid}") if rw else economy.empty_bundle()
        else:
            bundle = economy.empty_bundle()
        return {"RewardInfoBundle": bundle, "ClearInfo": entry}


def pack_event_story_replay_clear(account_id: int, group_id: int, story_id: int) -> dict:
    gid, sid = int(group_id or 0), int(story_id or 0)
    with UnitOfWork(account_id):
        doc = _load_dict(account_id, SEC_EV_STORY)
        replays = list(doc.get("replays") or [])
        key = f"{gid}:{sid}"
        if key not in replays:
            replays.append(key)
            doc["replays"] = replays
            repo.save_section(account_id, SEC_EV_STORY, doc)
            row = gamedata.pack_event_story_row(gid, sid) or {}
            rw = gamedata.normalize_reward_entries(
                row.get("RewardType"), row.get("RewardId"), row.get("RewardCount")
            )
            bundle = economy.grant_rewards(account_id, rw, source=f"pack_event_story_replay {gid}/{sid}") if rw else economy.empty_bundle()
        else:
            bundle = economy.empty_bundle()
        return {"RewardInfoBundle": bundle}


def pack_event_battle_info(account_id: int, event_uids: list[int] | int) -> list[dict]:
    doc = _load_dict(account_id, SEC_EV_BATTLE)
    uids = [int(u) for u in event_uids] if isinstance(event_uids, list) else [int(event_uids or 0)]
    out: list[dict] = []
    for uid in uids:
        if not uid:
            continue
        rows = doc.get(str(uid))
        if isinstance(rows, list):
            out.extend(rows)
    return out


def daily_story_info(account_id: int) -> list[int]:
    doc = _load_dict(account_id, SEC_DAILY_STORY)
    return [int(x) for x in (doc.get("cleared") or [])]


def daily_story_clear(account_id: int, story_id: int) -> dict:
    sid = int(story_id or 0)
    with UnitOfWork(account_id):
        doc = _load_dict(account_id, SEC_DAILY_STORY)
        cleared = [int(x) for x in (doc.get("cleared") or [])]
        if sid > 0 and sid not in cleared:
            cleared.append(sid)
            doc["cleared"] = sorted(cleared)
            repo.save_section(account_id, SEC_DAILY_STORY, doc)
            row = gamedata.daily_story_row(sid) or {}
            rt = row.get("RewardType")
            ri = row.get("RewardId")
            rc = row.get("RewardCount")
            rw = gamedata.normalize_reward_entries(
                rt if isinstance(rt, list) else ([rt] if rt else []),
                ri if isinstance(ri, list) else ([ri] if ri is not None else [0]),
                rc if isinstance(rc, list) else ([rc] if rc else [1]),
            )
            bundle = economy.grant_rewards(account_id, rw, source=f"daily_story {sid}") if rw else economy.empty_bundle()
        else:
            bundle = economy.empty_bundle()
        return {"RewardInfoBundle": bundle, "ClearInfo": sid}


def daily_challenge_info(account_id: int) -> dict:
    """汇总每日结算「挑战玩法」标签页所需的各玩法当前状态。"""
    from store.repos import multiplayer_repo

    from . import endgame, guild, pvp_arena, side_fishing_ib

    pvp_res = pvp_arena.pvp_battle_user_info(account_id)
    pvp_base = pvp_res.get("BaseInfo") or {}

    col_res = pvp_arena.colosseum_user_info(account_id)
    col_base = col_res.get("BaseInfo") or {}

    mh_res = endgame.mh_user_info(account_id)

    g, _ = multiplayer_repo.get_member_guild(account_id)
    gr_res = guild.guild_raid_main_info(account_id)

    rl_res = endgame.rl_info(account_id)

    ib_res = side_fishing_ib.ib_main_info(account_id)
    ib_play = ib_res.get("PlayInfo") or {}
    ib_season = int(ib_play.get("Season") or ib_res.get("RegularSeason") or 1)

    return {
        "Pvp": {
            "Vp": int(pvp_base.get("Vp") or 1000),
            "Rank": int(pvp_base.get("Rank") or 0),
        },
        "Colosseum": {
            "Vp": int(col_base.get("Vp") or 1000),
            "Rank": int(col_base.get("Rank") or 0),
            "TopPercent": float(col_base.get("TopPercent") or 0.0),
        },
        "MonsterHunt": {
            "Rank": int(mh_res.get("Rank") or 0),
            "Score": 0.0,
            "TopPercent": float(mh_res.get("RankTopPercent") or 0.0),
        },
        "GuildRaid": {
            "IsJoinedGuild": g is not None,
            "HighestClearLevel": 0,
            "ContributionScore": int(gr_res.get("UserScore") or 0),
        },
        "RogueLike": {
            "AllUserTotalScore": int(rl_res.get("HighestCrystalDamage") or 0),
        },
        "TacticsBingo": {
            "GroupId": 1,
            "ClearStage": [],
            "TotalStageCount": 25,
        },
        "Ib": {
            "DungeonId": int(ib_play.get("DungeonId") or 0),
            "StageId": int(ib_play.get("StageId") or 0),
            "ClearedDungeonId": [int(x) for x in (ib_res.get("ClearedDungeonId") or [])],
            "SeasonDungeonId": gamedata.ib_season_dungeons(ib_season),
        },
        "EvilCastle": {"Point": 0},
        "TotalWar": {"MaxScore": 0},
    }
