# -*- coding: utf-8 -*-
"""角色：CharInfo（角色列表）。数据源 = state/player.json 的 CharInfo section。"""
from __future__ import annotations

from routes import Request, Response, route
import rewards
from state.player import player

from ._util import serve_section


@route("CharInfo")
def char_info(req: Request) -> Response:
    fixed = rewards.sanitize_char_levels()
    if fixed:
        player.mark_dirty("CharInfo")
        print(f"[CharInfo] 已自动钳制 {fixed} 个超限角色等级")
    return serve_section(req, "CharInfo")
