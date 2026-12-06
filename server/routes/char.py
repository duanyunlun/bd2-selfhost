# -*- coding: utf-8 -*-
"""角色：CharInfo（角色列表）。数据源 = state/player.json 的 CharInfo section。"""
from __future__ import annotations

from routes import Request, Response, route

from ._util import serve_section


@route("CharInfo")
def char_info(req: Request) -> Response:
    return serve_section(req, "CharInfo")
