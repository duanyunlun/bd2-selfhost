# -*- coding: utf-8 -*-
"""装备：EquipInfo。"""
from __future__ import annotations

from routes import Request, Response, route

from ._util import serve_section


@route("EquipInfo")
def equip_info(req: Request) -> Response:
    return serve_section(req, "EquipInfo")
