# -*- coding: utf-8 -*-
"""Batch 1：活动代币兑换 / 活动剧情与战斗 / 每日剧情 / 每日挑战 / 赛季奖励（薄路由层）。"""
from __future__ import annotations

import copy

from domain import economy as economy_dom
from domain import events_daily as ed_dom
from domain import social_life as sl_dom
from protocol import fill_defaults, parse_request
from routes import Request, Response, route
from templates import templates

from ._util import account_id_of, key_of, reply


def _req(ep: str, req: Request) -> dict:
    try:
        return parse_request(ep, req.body, key_of(req))
    except Exception:
        return {}


@route("EventExchangeInfo")
def event_exchange_info(req: Request) -> Response:
    return reply(req, "EventExchangeInfo", ed_dom.event_exchange_info(account_id_of(req)))


@route("EventExchangeReward")
def event_exchange_reward(req: Request) -> Response:
    r = _req("EventExchangeReward", req)
    try:
        res = ed_dom.event_exchange_reward(
            account_id_of(req),
            int(r.get("EventUid") or 0),
            int(r.get("ExchangeCount") or 1),
            list(r.get("UseItemInfo") or []),
        )
    except ValueError as e:
        print(f"[EventExchangeReward] 失败: {e}")
        return reply(req, "EventExchangeReward", {
            "RewardInfoBundle": economy_dom.empty_bundle(),
            "ChangeExchangeRewardInfo": [],
            "EventExchangeInfo": {},
        }, error_type=1)
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "EventExchangeReward", res)


@route("EventExchangeNextPageOpen")
def event_exchange_next_page_open(req: Request) -> Response:
    r = _req("EventExchangeNextPageOpen", req)
    ed_dom.event_exchange_next_page(account_id_of(req), int(r.get("EventUid") or 0), int(r.get("GroupId") or 0))
    return reply(req, "EventExchangeNextPageOpen", {})


@route("PackEventStoryInfo")
def pack_event_story_info(req: Request) -> Response:
    r = _req("PackEventStoryInfo", req)
    uids = r.get("EventUid")
    if not isinstance(uids, list):
        uids = [int(uids)] if uids else []
    return reply(req, "PackEventStoryInfo", {
        "Info": ed_dom.pack_event_story_info(account_id_of(req), uids),
    })


@route("PackEventStoryClear")
def pack_event_story_clear(req: Request) -> Response:
    r = _req("PackEventStoryClear", req)
    res = ed_dom.pack_event_story_clear(
        account_id_of(req),
        int(r.get("EventUid") or 0),
        int(r.get("GroupId") or 0),
        int(r.get("Id") or 0),
    )
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "PackEventStoryClear", res)


@route("PackEventStoryReplayClear")
def pack_event_story_replay_clear(req: Request) -> Response:
    r = _req("PackEventStoryReplayClear", req)
    res = ed_dom.pack_event_story_replay_clear(account_id_of(req), int(r.get("GroupId") or 0), int(r.get("Id") or 0))
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "PackEventStoryReplayClear", res)


@route("PackEventBattleInfo")
def pack_event_battle_info(req: Request) -> Response:
    r = _req("PackEventBattleInfo", req)
    uids = r.get("EventUid")
    if not isinstance(uids, list):
        uids = [int(uids)] if uids else []
    return reply(req, "PackEventBattleInfo", {
        "Info": ed_dom.pack_event_battle_info(account_id_of(req), uids),
    })


@route("DailyStoryInfo")
def daily_story_info(req: Request) -> Response:
    return reply(req, "DailyStoryInfo", {"Info": ed_dom.daily_story_info(account_id_of(req))})


@route("DailyStoryClear")
def daily_story_clear(req: Request) -> Response:
    r = _req("DailyStoryClear", req)
    res = ed_dom.daily_story_clear(account_id_of(req), int(r.get("Id") or 0))
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "DailyStoryClear", res)


@route("DailyChallengeInfo")
def daily_challenge_info(req: Request) -> Response:
    obj = fill_defaults("DailyChallengeInfoResponse")
    return reply(req, "DailyChallengeInfo", obj)


@route("EventMissionInfo")
def event_mission_info(req: Request) -> Response:
    tpl = copy.deepcopy(templates.obj("EventMissionInfo") or {})
    fr_missions = sl_dom.friendship_event_missions(account_id_of(req))
    fr_gids = {int(m.get("GroupId") or 0) for m in fr_missions}
    base_list = [
        m for m in (tpl.get("MissionInfo") or [])
        if int(m.get("GroupId") or 0) not in fr_gids
    ]
    return reply(req, "EventMissionInfo", {"MissionInfo": base_list + fr_missions})


@route("SeasonRewardInfo")
def season_reward_info(req: Request) -> Response:
    return reply(req, "SeasonRewardInfo", {"RewardInfo": []})
