# -*- coding: utf-8 -*-
"""背包道具：ItemInfo。"""
from __future__ import annotations

from routes import Request, Response, route

from ._util import serve_section


@route("ItemInfo")
def item_info(req: Request) -> Response:
    return serve_section(req, "ItemInfo")
