# -*- coding: utf-8 -*-
"""活动/赛季日程：EventScheduleInfo / ScheduleInfo。

* `IsActive` 不是"当前时间在窗口内"——官方样本里有未开始的活动也标 true，
  它更像是"本次版本启用"的标志。所以这里只做一件事：**已结束**的活动置 false。
* `ScheduleInfo.CurrentSeason` 是真时间驱动的：过期就把 NextSeason 顶上来。
* 没算出变化时直接回官方原始字节（保持字节级保真）。
"""
from __future__ import annotations

import copy

import gamedata
import live_ops
from protocol import now_ms
from routes import Request, Response, route
from templates import templates

from ._util import reply, reply_raw

SENTINEL = 1 << 63
PERM_START_MS = -32400000
PERM_END_MS = 253370732400000


def _signed(v: int) -> int:
    v = int(v or 0)
    return v - (1 << 64) if v > SENTINEL else v


def _permanent_event_schedules(now: int) -> list[dict]:
    """提取模板中常驻（Id == 0）活动排期（如亲密度增益 EventMission 41001）。"""
    out: list[dict] = []
    seen: set[tuple[int, int, int]] = set()
    tpl_events = (templates.obj("EventScheduleInfo") or {}).get("EventScheduleInfo") or []
    for ev in tpl_events:
        if not isinstance(ev, dict) or int(ev.get("Id") or 0) > 0:
            continue
        eid = int(ev.get("EventId") or 0)
        if eid <= 0:
            continue
        et = int(ev.get("EventType") or 0)
        esub = int(ev.get("EventSubId") or 0)
        key = (et, eid, esub)
        if key in seen:
            continue
        seen.add(key)
        end = _signed(ev.get("EndDate"))
        active = bool(ev.get("IsActive", True))
        if active and end and end < now:
            active = False
        out.append({
            "Id": 0,
            "EventType": et,
            "EventId": eid,
            "EventSubId": esub,
            "StartDate": _signed(ev.get("StartDate")),
            "EndDate": end,
            "IsActive": active,
        })
    fr_gid = int(gamedata.friendship_default().get("EventMissionGroupId") or 41001)
    if (4, fr_gid, 0) not in seen:
        out.append({
            "Id": 0,
            "EventType": 4,
            "EventId": fr_gid,
            "EventSubId": 0,
            "StartDate": PERM_START_MS,
            "EndDate": PERM_END_MS,
            "IsActive": True,
        })
    return out


@route("EventScheduleInfo")
def event_schedule_info(req: Request) -> Response:
    ep = "EventScheduleInfo"
    ops_events = live_ops.list_event_schedules()
    if ops_events is not None:
        now = now_ms()
        out = []
        seen: set[tuple[int, int, int]] = set()
        for ev in ops_events:
            row = dict(ev)
            end = _signed(row.get("EndDate"))
            if row.get("IsActive") and end and end < now:
                row["IsActive"] = False
            out.append(row)
            seen.add((int(row.get("EventType") or 0), int(row.get("EventId") or 0), int(row.get("EventSubId") or 0)))
        for perm in _permanent_event_schedules(now):
            key = (perm["EventType"], perm["EventId"], perm["EventSubId"])
            if key not in seen:
                out.append(perm)
                seen.add(key)
        return reply(req, ep, {"EventScheduleInfo": out})
    raw = templates.raw_bytes(ep)
    obj = copy.deepcopy(templates.obj(ep) or {"EventScheduleInfo": []})
    now = now_ms()
    changed = False
    for ev in obj.get("EventScheduleInfo") or []:
        end = _signed(ev.get("EndDate"))
        if ev.get("IsActive") and end and end < now:
            ev["IsActive"] = False
            changed = True
    if raw is not None and not changed:
        return reply_raw(req, ep, raw)
    return reply(req, ep, obj)


def _roll(cur: dict, now: int) -> bool:
    start, end = _signed(cur.get("StartTime")), _signed(cur.get("EndTime"))
    if not start or not end or now <= end:
        return False
    span = max(end - start, 86400000)
    cur["Season"] = int(cur.get("Season") or 0) + 1
    cur["StartTime"] = end + 1
    cur["EndTime"] = end + span
    return True


@route("ScheduleInfo")
def schedule_info(req: Request) -> Response:
    ep = "ScheduleInfo"
    raw = templates.raw_bytes(ep)
    obj = copy.deepcopy(templates.obj(ep) or {"ScheduleInfo": []})
    now = now_ms()
    changed = False
    for item in obj.get("ScheduleInfo") or []:
        cur = item.get("CurrentSeason")
        if isinstance(cur, dict) and _roll(cur, now):
            changed = True
        nxt = item.get("NextSeason")
        if isinstance(nxt, dict) and _signed(nxt.get("EndTime")) < now:
            span = max(_signed(nxt.get("EndTime")) - _signed(nxt.get("StartTime")), 86400000)
            nxt["Season"] = int(nxt.get("Season") or 0) + max(
                1, (now - _signed(nxt.get("EndTime"))) // span + 1)
            nxt["StartTime"] = _signed(nxt.get("EndTime")) + 1
            nxt["EndTime"] = _signed(nxt.get("StartTime")) + span
            changed = True
    if raw is not None and not changed:
        return reply_raw(req, ep, raw)
    return reply(req, ep, obj)


@route("EventHubInfo")
def event_hub_info(req: Request) -> Response:
    return reply(req, "EventHubInfo", {
        "EventHubInfo": live_ops.active_event_hubs(now_ms()),
    })
