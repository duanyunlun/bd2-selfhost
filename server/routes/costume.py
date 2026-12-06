# -*- coding: utf-8 -*-
"""角色服装：CostumeInfo。"""
from __future__ import annotations

from routes import Request, Response, route

from ._util import serve_section


@route("CostumeInfo")
def costume_info(req: Request) -> Response:
    return serve_section(req, "CostumeInfo")
