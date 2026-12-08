# -*- coding: utf-8 -*-
"""通行证：PassInfo（升级经验与已领奖励）。

状态覆盖入口：`state/player.json` 的 `progress.pass_exp`（PassId -> Exp）。
"""
from __future__ import annotations

import gamedata
import live_ops
from domain import economy as economy_dom
from domain import mission_battle as mb_dom
from protocol import parse_request
from routes import Request, Response, route
from state.player import player
from store import repo as legacy_repo
from store.uow import UnitOfWork

from ._util import account_id_of, key_of, reply, reply_raw


@route("PassInfo")
def pass_info(req: Request) -> Response:
    ep = "PassInfo"
    aid = account_id_of(req)
    obj = legacy_repo.get_section(aid, ep) or {"PassInfo": [], "PassRewardInfo": []}
    rows = list(obj.get("PassInfo") or [])
    by_id = {int(r.get("Id") or 0): r for r in rows if int(r.get("Id") or 0)}
    for pid in (live_ops.get_pass_config().get("active_ids") or []):
        if int(pid) not in by_id:
            entry = {"Id": int(pid), "Exp": 0, "ActivePremium1": False}
            rows.append(entry)
            by_id[int(pid)] = entry
    overrides = (player.data.get("progress") or {}).get("pass_exp") or {}
    for row in rows:
        pid = str(row.get("Id"))
        if pid in overrides:
            new = int(overrides[pid])
            if row.get("Exp") != new:
                row["Exp"] = new
    obj["PassInfo"] = rows
    obj.setdefault("PassRewardInfo", [])
    return reply(req, ep, obj)


@route("PassBuy")
def pass_buy(req: Request) -> Response:
    try:
        r = parse_request("PassBuy", req.body, key_of(req))
    except Exception:
        r = {}
    aid = account_id_of(req)
    pid = int(r.get("PassId") or 0)
    btype = int(r.get("PassBuyType") or 0)
    free_prem = bool(live_ops.get_pass_config().get("free_premium", True))
    with UnitOfWork(aid):
        obj = legacy_repo.get_section(aid, "PassInfo") or {"PassInfo": [], "PassRewardInfo": []}
        rows = list(obj.get("PassInfo") or [])
        row = next((x for x in rows if int(x.get("Id") or 0) == pid), None)
        if row is None:
            row = {"Id": pid, "Exp": 0, "ActivePremium1": False}
            rows.append(row)
        prow = gamedata.pass_row(pid) or {}
        if not free_prem:
            for bt in gamedata.pass_buy_rows(int(prow.get("PassLevelGroupId") or pid)):
                if int(bt.get("Type") or 0) == btype or int(bt.get("Id") or 0) == btype:
                    economy_dom.consume_currency(aid, int(bt.get("BuyItemType") or 3), int(bt.get("BuyItemCount") or 0))
                    break
        row["ActivePremium1"] = True
        if btype == 2:
            row["Exp"] = int(row.get("Exp") or 0) + 1000
        obj["PassInfo"] = rows
        legacy_repo.save_section(aid, "PassInfo", obj)
    return reply(req, "PassBuy", {"Exp": int(row.get("Exp") or 0)})


@route("PassReward")
def pass_reward(req: Request) -> Response:
    try:
        r = parse_request("PassReward", req.body, key_of(req))
    except Exception:
        r = {}
    bundle, step = mb_dom.claim_pass_reward(
        account_id_of(req),
        bool(r.get("IsAll")),
        int(r.get("PassId") or 0),
        int(r.get("Id") or 0),
        int(r.get("RewardType") or 0),
    )
    return reply(req, "PassReward", {"RewardInfoBundle": bundle, "NewbiePassStep": step})
