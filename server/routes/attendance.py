# -*- coding: utf-8 -*-
"""签到：Attendance / AttendanceInfo（常驻、限时、每日首次签到发奖与持久化）。"""
from __future__ import annotations

from domain import events_daily as ed_dom
from routes import Request, Response, route

from ._util import account_id_of, reply


@route("Attendance")
def attendance(req: Request) -> Response:
    return reply(req, "Attendance", ed_dom.claim_attendance(account_id_of(req)))


@route("AttendanceInfo")
def attendance_info(req: Request) -> Response:
    return reply(req, "AttendanceInfo", ed_dom.attendance_info(account_id_of(req)))
