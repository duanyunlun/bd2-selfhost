# -*- coding: utf-8 -*-
"""章节/卡带进度：单机模式**全部解锁**。

用户要求"单机能游玩所有内容"，所以 `PackInfo` 的 `ClearQuestCount` 直接拉满，
`QuestMaxClearInfo` 跟着投影。以后做任务系统时再把 `config.progress.unlock_all` 关掉。
"""
from __future__ import annotations

from config import config
from protocol import parse_request
import rewards
from routes import Request, Response, route
from state.player import player

from ._util import key_of, reply

REQUIRED_PACKS = (1, 21)
UNLOCK_COUNT = 9999


def _unlock_all() -> bool:
    # fresh 模式 = 全新账号，卡带必须从 0 开始，不能全解锁
    try:
        import dispatch
        if dispatch.mode() == "fresh":
            return False
    except Exception:
        pass
    return bool(config.get("progress.unlock_all", True))


def _packs_obj() -> dict:
    obj = player.section("PackInfo") or {}
    packs = obj.get("PackInfo") or []
    have = {p.get("Id") for p in packs}
    for need in REQUIRED_PACKS:
        if need not in have:
            packs.append({"Id": need, "ClearQuestCount": 0, "IsBuy": True})
    if _unlock_all():
        for p in packs:
            p["ClearQuestCount"] = UNLOCK_COUNT
            p["IsBuy"] = True
    obj["PackInfo"] = packs
    return obj


@route("PackInfo")
def pack_info(req: Request) -> Response:
    return reply(req, "PackInfo", _packs_obj())


@route("QuestMaxClearInfo")
def quest_max_clear_info(req: Request) -> Response:
    rows = []
    for p in _packs_obj().get("PackInfo") or []:
        cnt = int(p.get("ClearQuestCount") or 0)
        if cnt:
            rows.append({"PackId": int(p.get("Id") or 0), "MaxClearId": cnt})
    return reply(req, "QuestMaxClearInfo", {"MaxClearInfo": rows})


@route("PackBuy")
def pack_buy(req: Request) -> Response:
    """持久化卡带购买/解锁记录到 PackInfo。"""
    try:
        r = parse_request("PackBuy", req.body, key_of(req))
    except Exception:
        r = {}
    pack_id = int(r.get("PackId") or 0)
    packs = player.data["sections"].setdefault("PackInfo", {}).setdefault("PackInfo", [])
    pack_row = next((p for p in packs if int(p.get("Id") or 0) == pack_id), None)
    if pack_id and pack_row is None:
        pack_row = {"Id": pack_id, "ClearQuestCount": 0, "IsBuy": True}
        packs.append(pack_row)
        player.mark_dirty("PackInfo")
        print(f"[PackBuy] 解锁卡带 pack={pack_id}")
    elif pack_row is not None and not pack_row.get("IsBuy"):
        pack_row["IsBuy"] = True
        player.mark_dirty("PackInfo")
    if pack_row is None:
        pack_row = {"Id": pack_id, "ClearQuestCount": 0, "IsBuy": True}
    deck = (player.section("DeckInfo") or {}).get("DeckInfo") or []
    return reply(req, "PackBuy", {
        "PackInfo": pack_row,
        "RewardInfoBundle": rewards.empty_bundle(),
        "DeckInfo": deck,
    })
