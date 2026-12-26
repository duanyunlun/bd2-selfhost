# -*- coding: utf-8 -*-
"""统一任务进度追踪器（日常/周常/活动/通行证任务 + 实时 Notify 推送 + 登录/快照同步）。"""
from __future__ import annotations

import context
import gamedata
import live_ops
from store import repo
from store.repos import account_repo, economy_repo, mail_mission_repo, roster_repo, world_repo
from store.uow import UnitOfWork
from templates import templates

from . import clock

_EXCLUDED_EVENT_MISSION_GROUPS = frozenset({41001})  # 亲密度任务由 social_life 动态计算


_SENTINEL_U64 = 1 << 63


def _signed_ms(v) -> int:
    iv = int(v or 0)
    return iv - (1 << 64) if iv > _SENTINEL_U64 else iv


def _active_event_ids(account_id: int) -> set[int]:
    """收集当前活跃的 EventMissionGroupTable.Id（活动排期 + 常驻模板活动 + 通行证经验任务组）。"""
    now = clock.now_ms()
    eids: set[int] = set()
    for ev in (live_ops.list_event_schedules() or []):
        if ev.get("IsActive") and int(ev.get("EventType") or 0) == 4:
            eid = int(ev.get("EventId") or 0)
            if eid > 0:
                eids.add(eid)

    tpl_events = (templates.obj("EventScheduleInfo") or {}).get("EventScheduleInfo") or []
    for ev in tpl_events:
        if not isinstance(ev, dict) or int(ev.get("Id") or 0) > 0:
            continue
        if int(ev.get("EventType") or 0) != 4 or not bool(ev.get("IsActive", True)):
            continue
        end = _signed_ms(ev.get("EndDate"))
        if end and end < now:
            continue
        eid = int(ev.get("EventId") or 0)
        if eid > 0:
            eids.add(eid)

    pass_ids: set[int] = set()
    sec_pass = repo.get_section(account_id, "PassInfo") or {}
    for row in (sec_pass.get("PassInfo") or []):
        if isinstance(row, dict) and int(row.get("Id") or 0) > 0:
            pass_ids.add(int(row["Id"]))
    for pid in (live_ops.get_pass_config().get("active_ids") or []):
        if int(pid or 0) > 0:
            pass_ids.add(int(pid))
    cur_step = max(1, int(account_repo.get_profile(account_id).get("newbie_pass_step") or 1))
    for np_row in gamedata.newbie_pass_rows():
        np_pid = int(np_row.get("Id") or 0)
        if np_pid > 0 and int(np_row.get("NewbiePassStep") or 0) <= cur_step:
            pass_ids.add(np_pid)
    tpl_pass = templates.obj("PassInfo") or {}
    for row in (tpl_pass.get("PassInfo") or []):
        if isinstance(row, dict) and int(row.get("Id") or 0) > 0:
            pass_ids.add(int(row["Id"]))

    for pid in pass_ids:
        prow = gamedata.pass_row(pid)
        if prow:
            eg = int(prow.get("ExpEventMissionGroupId") or 0)
            if eg > 0:
                eids.add(eg)

    return eids


def active_event_mission_group_map(account_id: int) -> dict[int, list[int]]:
    """返回 {mission_group_id: [event_mission_group_id, ...]}。"""
    mp: dict[int, list[int]] = {}
    for eid in sorted(_active_event_ids(account_id)):
        emg = gamedata.event_mission_group_row(eid)
        if not emg:
            continue
        for mg in (emg.get("MissionGroupId") or []):
            gid = int(mg or 0)
            if gid > 0 and gid not in _EXCLUDED_EVENT_MISSION_GROUPS:
                mp.setdefault(gid, []).append(eid)
    return mp


def resolve_event_id_for_group(account_id: int, group_id: int) -> int:
    gid = int(group_id or 0)
    if gid <= 0:
        return 0
    ev_map = active_event_mission_group_map(account_id)
    if gid in ev_map and ev_map[gid]:
        return int(ev_map[gid][0])
    revs = gamedata.event_mission_groups_by_mission_group(gid)
    if revs:
        return int(revs[0].get("Id") or 0)
    return 0


def reset_periodic_event_missions(account_id: int, *, daily: bool = False, weekly: bool = False) -> int:
    """重置周期性活动/通行证任务（EventMissionType: 1=每日重置, 2=每周重置）。"""
    if not daily and not weekly:
        return 0
    reset_groups: list[int] = []
    for eid in _active_event_ids(account_id):
        emg = gamedata.event_mission_group_row(eid)
        if not emg:
            continue
        emt = int(emg.get("EventMissionType") or 0)
        if (daily and emt == 1) or (weekly and emt == 2):
            for mg in (emg.get("MissionGroupId") or []):
                gid = int(mg or 0)
                if gid > 0 and gid not in _EXCLUDED_EVENT_MISSION_GROUPS:
                    reset_groups.append(gid)
    if not reset_groups:
        return 0
    return mail_mission_repo.reset_mission_groups(account_id, reset_groups)


def _match_condition(row: dict, sub_type: int | None, param: int | None, match_gte_sub: bool) -> bool:
    req_sub_raw = row.get("ConditionSubType")
    req_sub = int(req_sub_raw or 0)
    if req_sub > 0:
        if sub_type is None:
            return False
        if match_gte_sub or int(row.get("IsConditionSubTypeMoreCheck") or 0) > 0:
            if int(sub_type) < req_sub:
                return False
        else:
            if int(sub_type) != req_sub:
                return False

    req_params = [int(x) for x in (row.get("ConditionSubTypeParams") or []) if int(x or 0) > 0]
    if req_params:
        if param is None or int(param) not in req_params:
            return False
    return True


def record_event(
    account_id: int,
    cond_type: int,
    delta: int = 1,
    *,
    sub_type: int | None = None,
    param: int | None = None,
    set_value: int | None = None,
    match_gte_sub: bool = False,
    only_group_id: int = 0,
    only_event_id: int = 0,
) -> int:
    """推进匹配 cond_type 的所有活跃任务并写入实时 Notify 队列，返回更新条数。"""
    rows = gamedata.missions_by_condition(int(cond_type))
    if not rows:
        return 0

    active_ev_map = active_event_mission_group_map(account_id)
    existing = {
        (int(m["GroupId"]), int(m["Id"])): m
        for m in mail_mission_repo.list_missions(account_id)
    }

    updated = 0
    with UnitOfWork(account_id):
        for row in rows:
            gt = int(row.get("GroupType") or 0)
            gid = int(row.get("GroupId") or 0)
            mid = int(row.get("Id") or 0)
            if gid <= 0 or mid <= 0:
                continue
            if only_group_id > 0 and gid != int(only_group_id):
                continue

            if gt == 2:
                if gid in _EXCLUDED_EVENT_MISSION_GROUPS or gid not in active_ev_map:
                    continue
                ev_ids = active_ev_map[gid]
                if only_event_id > 0:
                    if int(only_event_id) not in ev_ids:
                        continue
                    ev_ids = [int(only_event_id)]
            elif gt in (0, 1):
                if only_event_id > 0:
                    continue
                ev_ids = []
            else:
                continue

            if not _match_condition(row, sub_type, param, match_gte_sub):
                continue

            cur_rec = existing.get((gid, mid))
            if cur_rec and bool(cur_rec.get("IsComplete")):
                continue
            cur_val = int((cur_rec or {}).get("Value") or 0)
            cond_val = max(1, int(row.get("ConditionValue") or 1))
            if set_value is not None:
                new_val = max(cur_val, min(int(set_value), cond_val))
            else:
                step = max(1, int(delta or 1))
                new_val = min(cur_val + step, cond_val)
            if new_val <= cur_val:
                continue

            primary_ev = int(ev_ids[0]) if ev_ids else 0
            mail_mission_repo.upsert_mission(
                account_id, gid, mid, new_val, group_type=gt, event_id=primary_ev
            )
            if cur_rec is not None:
                cur_rec["Value"] = new_val
            else:
                existing[(gid, mid)] = {
                    "GroupId": gid, "Id": mid, "GroupType": gt, "Value": new_val, "IsComplete": False,
                }
            if gt == 2:
                for eid in ev_ids:
                    context.push_event_mission_notify(eid, gid, mid, new_val)
            else:
                context.push_mission_notify(gid, mid, new_val)
            updated += 1
    return updated


def safe_record(
    account_id: int,
    cond_type: int,
    delta: int = 1,
    *,
    sub_type: int | None = None,
    param: int | None = None,
    set_value: int | None = None,
    match_gte_sub: bool = False,
    only_group_id: int = 0,
    only_event_id: int = 0,
) -> int:
    try:
        return record_event(
            account_id,
            cond_type,
            delta,
            sub_type=sub_type,
            param=param,
            set_value=set_value,
            match_gte_sub=match_gte_sub,
            only_group_id=only_group_id,
            only_event_id=only_event_id,
        )
    except Exception as e:
        print(f"[mission_tracker] ct={cond_type} error: {e}")
        return 0


def sync_costume_grade_missions(account_id: int) -> None:
    costumes = roster_repo.list_costumes(account_id)
    grade_counts: dict[int, int] = {}
    for c in costumes:
        cid = int(c.get("Id") or 0)
        if cid <= 0:
            continue
        crow = gamedata.costume_row(cid) or {}
        uid = int(crow.get("UseUniqueCharId") or 0)
        base_ch = gamedata.base_char_for_unique(uid) if uid > 0 else None
        g = int((base_ch or {}).get("Grade") or 0)
        if g > 0:
            grade_counts[g] = grade_counts.get(g, 0) + 1
    for g, cnt in grade_counts.items():
        ge_cnt = sum(v for k, v in grade_counts.items() if k >= g)
        if ge_cnt > 0:
            record_event(account_id, 28, sub_type=g, set_value=ge_cnt)


def safe_sync_costume_grade(account_id: int) -> None:
    try:
        sync_costume_grade_missions(account_id)
    except Exception as e:
        print(f"[mission_tracker] sync_costume_grade error: {e}")


def sync_char_growth_missions(account_id: int) -> None:
    """按当前非临时角色等级与养成星级（Growthgrade）同步 CT=207 与 CT=208 任务。"""
    active_ev_map = active_event_mission_group_map(account_id)
    chars = [
        ch for ch in roster_repo.list_chars(account_id)
        if not gamedata.is_temp_char(int(ch.get("Id") or 0))
    ]
    char_stats: list[tuple[int, int, int]] = []
    for ch in chars:
        cid = int(ch.get("Id") or 0)
        if cid <= 0:
            continue
        char_stats.append((
            gamedata.unique_char_id(cid),
            max(1, int(ch.get("Level") or 1)),
            gamedata.char_growth_grade(cid),
        ))

    # CT=207: 角色达成等级数量（支持 ConditionSubTypeParams=[UniqueCharId]）
    for row in gamedata.missions_by_condition(207):
        gid = int(row.get("GroupId") or 0)
        if int(row.get("GroupType") or 0) == 2 and gid not in active_ev_map:
            continue
        req_lv = int(row.get("ConditionSubType") or 0)
        if req_lv <= 0:
            continue
        req_params = [int(x) for x in (row.get("ConditionSubTypeParams") or []) if int(x or 0) > 0]
        if req_params:
            cnt = sum(1 for uid, lv, _ in char_stats if uid in req_params and lv >= req_lv)
            if cnt > 0:
                record_event(account_id, 207, sub_type=req_lv, param=req_params[0], set_value=cnt, only_group_id=gid)
        else:
            cnt = sum(1 for _, lv, _ in char_stats if lv >= req_lv)
            if cnt > 0:
                record_event(account_id, 207, sub_type=req_lv, set_value=cnt, only_group_id=gid)

    # CT=208: 角色达成养成星级数量（CharTable.Growthgrade，支持 ConditionSubTypeParams=[UniqueCharId]）
    for row in gamedata.missions_by_condition(208):
        gid = int(row.get("GroupId") or 0)
        if int(row.get("GroupType") or 0) == 2 and gid not in active_ev_map:
            continue
        req_g = int(row.get("ConditionSubType") or 0)
        if req_g <= 0:
            continue
        req_params = [int(x) for x in (row.get("ConditionSubTypeParams") or []) if int(x or 0) > 0]
        if req_params:
            cnt = sum(1 for uid, _, gg in char_stats if uid in req_params and gg >= req_g)
            if cnt > 0:
                record_event(account_id, 208, sub_type=req_g, param=req_params[0], set_value=cnt, only_group_id=gid)
        else:
            cnt = sum(1 for _, _, gg in char_stats if gg >= req_g)
            if cnt > 0:
                record_event(account_id, 208, sub_type=req_g, set_value=cnt, only_group_id=gid)


def safe_sync_char_growth(account_id: int) -> None:
    try:
        sync_char_growth_missions(account_id)
    except Exception as e:
        print(f"[mission_tracker] sync_char_growth error: {e}")


def sync_snapshot_missions(account_id: int) -> None:
    """按当前账号存档快照同步累计/持有/等级类任务。"""
    active_ev_map = active_event_mission_group_map(account_id)
    equips = economy_repo.list_equips(account_id)
    prof = account_repo.get_profile(account_id)
    costumes = roster_repo.list_costumes(account_id)

    # CT=0: 登录/连接一次（确保同日升级后新增常驻活动 80011..80071 也能立即达成，不降低多日累计）
    record_event(account_id, 0, set_value=1)

    # CT=28: 持有服装星级数量
    sync_costume_grade_missions(account_id)

    # CT=103 / CT=104: 特定服装持有 / 强化等级
    for c in costumes:
        cid = int(c.get("Id") or 0)
        if cid > 0:
            record_event(account_id, 103, sub_type=cid, set_value=1)
            lv = int(c.get("Level") or 0)
            if lv > 0:
                record_event(account_id, 104, sub_type=cid, set_value=lv)

    # CT=207 / CT=208: 角色达成等级 / 养成星级数量
    sync_char_growth_missions(account_id)

    # CT=213: 装备强化至指定等级
    for row in gamedata.missions_by_condition(213):
        gid = int(row.get("GroupId") or 0)
        if int(row.get("GroupType") or 0) == 2 and gid not in active_ev_map:
            continue
        req_lv = int(row.get("ConditionSubType") or 0)
        if req_lv > 0:
            cnt = sum(1 for eq in equips if int((eq.get("BaseInfo") or {}).get("Level") or 0) >= req_lv)
            if cnt > 0:
                record_event(account_id, 213, sub_type=req_lv, set_value=cnt, only_group_id=gid)

    # CT=222: 完成珍藏集条目数
    from . import singleplayer_qol
    pic_entries, _ = singleplayer_qol._pictorial_collect(account_id)
    pic_cnt = len(pic_entries)
    if pic_cnt > 0:
        record_event(account_id, 222, set_value=pic_cnt)

    # CT=221: 达成成就等级
    lv_rw = int(prof.get("level_reward") or 0)
    if lv_rw > 0:
        record_event(account_id, 221, sub_type=lv_rw, match_gte_sub=True, set_value=1)

    # CT=223: 通行证奖励等级
    sec_pass = repo.get_section(account_id, "PassInfo") or {}
    pr_rows = [r for r in (sec_pass.get("PassRewardInfo") or []) if isinstance(r, dict)]
    if pr_rows:
        max_plv = max(int(r.get("Id") or 0) for r in pr_rows)
        if max_plv > 0:
            record_event(account_id, 223, sub_type=max_plv, match_gte_sub=True, set_value=1)

    # CT=38: 已通关任务 ID
    for pid, qid in world_repo.list_all_cleared_quests(account_id):
        record_event(account_id, 38, sub_type=int(pid), param=int(qid), set_value=1)

    # CT=201 / CT=25: 主线通关卡带
    for p in world_repo.list_packs(account_id):
        pid = int(p.get("pack_id") or 0)
        if pid <= 0:
            continue
        if int(p.get("clear_quest_count") or 0) > 0:
            record_event(account_id, 201, sub_type=pid, set_value=1)

    # CT=40: 格鲁菲餐厅缘分客人（仅对已进入过餐厅或有约会记录的存档自动补齐）
    if repo.get_section(account_id, "life:cafeteria") is not None or repo.get_section(account_id, "life:dating") is not None:
        record_event(account_id, 40, set_value=1)

    # CT=24: 冒险航线（SkyWay）各组已通关难度同步
    sw_sec = repo.get_section(account_id, "qol:skyway") or {}
    if isinstance(sw_sec, dict):
        for p_mp in sw_sec.values():
            if not isinstance(p_mp, dict):
                continue
            for gid_str, cur in p_mp.items():
                if not isinstance(cur, dict):
                    continue
                gid = int(cur.get("GroupId") or (int(gid_str) if str(gid_str).isdigit() else 0))
                if gid <= 0:
                    continue
                max_lv = singleplayer_qol._sanitize_skyway_max_clear_level(gid, cur.get("MaxClearLevel"))
                if max_lv >= 0:
                    sub = 3 if gid >= 3 else gid
                    for d in range(max_lv + 1):
                        record_event(account_id, 24, sub_type=sub, param=d, set_value=1)


def on_login(account_id: int) -> None:
    """登录时触发每日/周期重置、登录任务计数与快照类任务同步。"""
    from . import events_daily, pass_service

    events_daily.ensure_daily_reset(account_id)
    today = clock.daily_int()
    with UnitOfWork(account_id):
        st = dict(repo.get_section(account_id, events_daily.SEC_DAILY) or {})
        if int(st.get("last_login_mission_day") or 0) != today:
            record_event(account_id, 0, delta=1)
            st["last_login_mission_day"] = today
            repo.save_section(account_id, events_daily.SEC_DAILY, st)
        record_event(account_id, 231, set_value=1)
    try:
        pass_service._sync_newbie_pass_step(account_id)
    except Exception as e:
        print(f"[mission_tracker] sync_newbie_pass_step error: {e}")
    try:
        sync_snapshot_missions(account_id)
    except Exception as e:
        print(f"[mission_tracker] sync_snapshot_missions error: {e}")
