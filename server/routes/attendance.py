# -*- coding: utf-8 -*-
"""签到：Attendance / AttendanceInfo（常驻、限时、订阅、登录通行证）。"""
from __future__ import annotations

from routes import Request, Response, route

from ._util import serve_section


@route("Attendance")
def attendance(req: Request) -> Response:
    return serve_section(req, "Attendance")


@route("AttendanceInfo")
def attendance_info(req: Request) -> Response:
    return serve_section(req, "AttendanceInfo")
