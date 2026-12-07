# -*- coding: utf-8 -*-
"""新手引导：TutorialInfo / TutorialClear。

客户端启动时读取 `TutorialInfoResponse.TutorialClearId`（`ὩὣὦὮὡὬὦὮὦὭὢ.cs:7272`），
完成引导步骤后会上报 `TutorialClearRequest(ClearTutorialId)`（返回空响应）。
必须同时写入 `TutorialInfo` section 与 `progress.tutorial_clear` 并落库，
否则重启后艾琳引导（如 Home 引导 10057/10065）会反复弹出。
"""
from __future__ import annotations

from protocol import parse_request
from routes import Request, Response, route
from state.player import player

from ._util import key_of, reply


def _merged_cleared() -> list[int]:
    sec = player.section("TutorialInfo") or {}
    ids = [int(x) for x in (sec.get("TutorialClearId") or []) if int(x)]
    prog_ids = [int(x) for x in ((player.data.get("progress") or {}).get("tutorial_clear") or []) if int(x)]
    seen: set[int] = set()
    out: list[int] = []
    for tid in ids + prog_ids:
        if tid not in seen:
            seen.add(tid)
            out.append(tid)
    out.sort()
    return out


@route("TutorialInfo")
def tutorial_info(req: Request) -> Response:
    return reply(req, "TutorialInfo", {"TutorialClearId": _merged_cleared()})


@route("TutorialClear")
def tutorial_clear(req: Request) -> Response:
    """记录已完成的新手引导 Id 并立即落库。"""
    try:
        r = parse_request("TutorialClear", req.body, key_of(req))
    except Exception:
        r = {}
    tid = int(r.get("ClearTutorialId") or 0)
    if tid:
        merged = _merged_cleared()
        if tid not in merged:
            merged.append(tid)
            merged.sort()
        sec = player.data["sections"].setdefault("TutorialInfo", {})
        sec["TutorialClearId"] = list(merged)
        prog = player.data.setdefault("progress", {})
        prog["tutorial_clear"] = list(merged)
        player.mark_dirty("TutorialInfo")
        print(f"[TutorialClear] 已记录引导 id={tid}，累计 {len(merged)} 条")
    return reply(req, "TutorialClear", {})
