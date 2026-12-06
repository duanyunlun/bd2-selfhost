# -*- coding: utf-8 -*-
"""战斗牌组：DeckInfo / DeckSave。

规则（真机验证 + 用户期望）：
* **不要凭空补齐**。新号在城镇/旅馆阶段队伍就是 1 个人（拉德尔），
  只有进任务地区/战斗时客户端才会通过 `DeckSave` 上报多人队伍，服务端照收。
* 重建槽位数 = 状态里有效槽位数；状态为空时给 1 个（不补满 5）。
* 槽位 `CharInvenIndex` 必须是 `CharInfo` 里真实存在的角色，否则客户端会丢弃。
"""
from __future__ import annotations

from protocol import parse_request
from routes import Request, Response, route
from state.player import player

from ._util import key_of, reply

SECTION = "DeckInfo"


def _chars() -> list[dict]:
    return (player.section("CharInfo") or {}).get("CharInfo") or []


def _state_rows() -> list[dict]:
    """直接读状态，**不走模板兜底**（模板会带来别的账号的 5 人队伍）。"""
    sec = player.data["sections"].get(SECTION)
    if not isinstance(sec, dict):
        return []
    return sec.get("DeckInfo") or []


def _valid(rows: list[dict], invens: set[int]) -> list[dict]:
    return [r for r in (rows or []) if int(r.get("CharInvenIndex") or 0) in invens]


def _default_one(chars: list[dict]) -> list[dict]:
    """状态为空时的默认：引导阶段（EMPTY_DECK）保持空，否则给 1 个槽。"""
    import starter
    if starter.EMPTY_DECK:
        return []
    # 官方顺序的 5 人队伍（客户端拿到空 DeckInfo 自己补也是这个结果）
    return starter.starter_deck()


@route("DeckInfo")
def deck_info(req: Request) -> Response:
    chars = _chars()
    invens = {int(c.get("InvenIndex") or 0) for c in chars}
    rows = _valid(_state_rows(), invens)
    rebuilt = False
    if not rows:
        rows = _default_one(chars)
        rebuilt = True
        if rows:
            sec = player.data["sections"].setdefault(SECTION, {})
            sec["DeckInfo"] = rows
            player.mark_dirty(SECTION)

    obj = dict(player.data["sections"].get(SECTION) or {})
    obj["DeckInfo"] = rows
    print(f"[DeckInfo] slots={len(rows)} rebuilt={rebuilt} "
          f"invens={[r.get('CharInvenIndex') for r in rows]}")
    return reply(req, "DeckInfo", obj)


@route("DeckSave")
def deck_save(req: Request) -> Response:
    """客户端提交的队伍：照收（只保留合法角色），人数以客户端为准。"""
    try:
        r = parse_request("DeckSave", req.body, key_of(req))
    except Exception:
        r = {}
    rows = r.get("DeckInfo") or []
    invens = {int(c.get("InvenIndex") or 0) for c in _chars()}
    if rows:
        kept = _valid(rows, invens)
        sec = player.data["sections"].setdefault(SECTION, {})
        sec["DeckInfo"] = kept
        player.mark_dirty(SECTION)
        print(f"[DeckSave] 收到 {len(rows)} 槽 -> 保留 {len(kept)} 槽 "
              f"invens={[x.get('CharInvenIndex') for x in kept]}")
    return reply(req, "DeckSave", {"DeckInfo": _valid(_state_rows(), invens)})
