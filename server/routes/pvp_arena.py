# -*- coding: utf-8 -*-
"""镜中之战 (PvP, 21) 与黄金竞技场 (Colosseum, 16) 路由。"""
from __future__ import annotations

import time

from domain import pvp_arena as pvp_dom
from protocol import parse_request
from routes import Request, Response, route

from ._util import account_id_of, key_of, reply


def _req(ep: str, req: Request) -> dict:
    try:
        return parse_request(ep, req.body, key_of(req))
    except Exception:
        return {}


# ------------------------------------------------------------------ 镜中之战 (PvP, 21)
@route("PvpBattleUserInfo")
def pvp_battle_user_info(req: Request) -> Response:
    res = pvp_dom.pvp_battle_user_info(account_id_of(req))
    res.setdefault("BaseInfo", {})
    return reply(req, "PvpBattleUserInfo", res)


@route("PvpBattleDeckInfo")
def pvp_battle_deck_info(req: Request) -> Response:
    return reply(req, "PvpBattleDeckInfo", pvp_dom.pvp_battle_deck_info(account_id_of(req)))


@route("PvpBattleDeckSave")
def pvp_battle_deck_save(req: Request) -> Response:
    r = _req("PvpBattleDeckSave", req)
    pvp_dom.pvp_battle_deck_save(
        account_id_of(req),
        int(r.get("DeckType") or 0),
        list(r.get("DeckInfo") or []),
        int(r.get("BattlePower") or 0),
    )
    return reply(req, "PvpBattleDeckSave", {})


@route("PvpBattleMatching")
def pvp_battle_matching(req: Request) -> Response:
    res = pvp_dom.pvp_battle_matching(account_id_of(req))
    res.setdefault("EnemyGuildBaseInfo", {})
    res.setdefault("EventScheduleInfo", {})
    return reply(req, "PvpBattleMatching", res)


@route("PvpBattleStart")
def pvp_battle_start(req: Request) -> Response:
    _ = _req("PvpBattleStart", req)
    return reply(req, "PvpBattleStart", pvp_dom.pvp_battle_start(account_id_of(req)))


@route("PvpBattleEnd")
def pvp_battle_end(req: Request) -> Response:
    r = _req("PvpBattleEnd", req)
    res = pvp_dom.pvp_battle_end(account_id_of(req), int(r.get("BattleResult") or 1))
    res.setdefault("BattleStatisticsInfo", {})
    return reply(req, "PvpBattleEnd", res)


@route("PvpBattleHistory")
def pvp_battle_history(req: Request) -> Response:
    return reply(req, "PvpBattleHistory", pvp_dom.pvp_battle_history(account_id_of(req)))


@route("PvpBattleHistoryDeckInfo")
def pvp_battle_history_deck_info(req: Request) -> Response:
    r = _req("PvpBattleHistoryDeckInfo", req)
    return reply(req, "PvpBattleHistoryDeckInfo", pvp_dom.pvp_history_deck_info(account_id_of(req), int(r.get("BattleIndex") or 0)))


@route("PvpBattleReplayInfo")
def pvp_battle_replay_info(req: Request) -> Response:
    r = _req("PvpBattleReplayInfo", req)
    res = pvp_dom.pvp_replay_info(account_id_of(req), int(r.get("BattleInvenIndex") or 0))
    res.setdefault("BlueDeckFullInfo", {})
    res.setdefault("RedDeckFullInfo", {})
    return reply(req, "PvpBattleReplayInfo", res)


@route("PvpBattleRanking")
def pvp_battle_ranking(req: Request) -> Response:
    res = pvp_dom.pvp_battle_ranking(account_id_of(req))
    res.setdefault("MyRankingInfo", {})
    return reply(req, "PvpBattleRanking", res)


@route("PvpBattleRankUserDetail")
def pvp_battle_rank_user_detail(req: Request) -> Response:
    r = _req("PvpBattleRankUserDetail", req)
    res = pvp_dom.pvp_rank_user_detail(account_id_of(req), int(r.get("TargetOwnerIndex") or 0))
    res.setdefault("AttackDeckInfo", {})
    res.setdefault("DefenceDeckInfo", {})
    return reply(req, "PvpBattleRankUserDetail", res)


@route("PvpBattleOnceRewardInfo")
def pvp_battle_once_reward_info(req: Request) -> Response:
    import json
    from store.repos import multiplayer_repo
    u = multiplayer_repo.ensure_pvp_user(account_id_of(req))
    return reply(req, "PvpBattleOnceRewardInfo", {"OnceRewardInfo": json.loads(u.get("once_rewards_json") or "[]")})


@route("PvpBattleReward")
def pvp_battle_reward(req: Request) -> Response:
    return reply(req, "PvpBattleReward", {"ItemInfo": []})


@route("PvpSeasonReward")
def pvp_season_reward(req: Request) -> Response:
    res = pvp_dom.pvp_season_reward(account_id_of(req))
    res.setdefault("RewardInfoBundle", {})
    return reply(req, "PvpSeasonReward", res)


@route("PvpBattleReset")
def pvp_battle_reset(req: Request) -> Response:
    now = int(time.time() * 1000)
    return reply(req, "PvpBattleReset", {"DeckSeasonAttackResetDate": now, "DeckSeasonDefenseResetDate": now})


@route("PvpContentsItemRenew")
def pvp_contents_item_renew(req: Request) -> Response:
    return reply(req, "PvpContentsItemRenew", {"DeckItemInfo": []})


@route("PvpPresetInfo")
def pvp_preset_info(req: Request) -> Response:
    return reply(req, "PvpPresetInfo", pvp_dom.pvp_preset_info(account_id_of(req)))


@route("PvpPresetSave")
def pvp_preset_save(req: Request) -> Response:
    r = _req("PvpPresetSave", req)
    info = r.get("PresetInfo")
    if isinstance(info, dict):
        pvp_dom.pvp_preset_save(account_id_of(req), int(r.get("DeckType") or 0), info)
    return reply(req, "PvpPresetSave", {})


@route("PvpPresetDelete")
def pvp_preset_delete(req: Request) -> Response:
    r = _req("PvpPresetDelete", req)
    pvp_dom.pvp_preset_delete(account_id_of(req), int(r.get("DeckType") or 0), [int(x) for x in (r.get("Slot") or [])])
    return reply(req, "PvpPresetDelete", {})


@route("PvpPresetInfoChange")
def pvp_preset_info_change(req: Request) -> Response:
    r = _req("PvpPresetInfoChange", req)
    pvp_dom.pvp_preset_info_change(
        account_id_of(req),
        int(r.get("DeckType") or 0),
        int(r.get("Slot") or 1),
        str(r.get("PresetName") or ""),
        int(r.get("PresetResourceId") or 0),
        int(r.get("PresetResourceColor") or 0),
    )
    return reply(req, "PvpPresetInfoChange", {})


@route("PvpPresetSlotAdd")
def pvp_preset_slot_add(req: Request) -> Response:
    r = _req("PvpPresetSlotAdd", req)
    pvp_dom.pvp_preset_slot_add(account_id_of(req), int(r.get("DeckType") or 0), int(r.get("AddCount") or 1))
    return reply(req, "PvpPresetSlotAdd", {})


# ------------------------------------------------------------------ 黄金竞技场 (Colosseum, 16)
@route("ColosseumUserInfo")
def colosseum_user_info(req: Request) -> Response:
    res = pvp_dom.colosseum_user_info(account_id_of(req))
    res.setdefault("BaseInfo", {})
    return reply(req, "ColosseumUserInfo", res)


@route("ColosseumBlessInfo")
def colosseum_bless_info(req: Request) -> Response:
    return reply(req, "ColosseumBlessInfo", pvp_dom.colosseum_bless_info(account_id_of(req)))


@route("ColosseumBlessSave")
def colosseum_bless_save(req: Request) -> Response:
    r = _req("ColosseumBlessSave", req)
    pvp_dom.colosseum_bless_save(account_id_of(req), list(r.get("BlessInfo") or []))
    return reply(req, "ColosseumBlessSave", {})


@route("ColosseumPresetDelete")
def colosseum_preset_delete(req: Request) -> Response:
    r = _req("ColosseumPresetDelete", req)
    pvp_dom.colosseum_preset_delete(account_id_of(req), [int(x) for x in (r.get("Slot") or [])])
    return reply(req, "ColosseumPresetDelete", {})


@route("ColosseumPresetInfoChange")
def colosseum_preset_info_change(req: Request) -> Response:
    r = _req("ColosseumPresetInfoChange", req)
    pvp_dom.colosseum_preset_info_change(
        account_id_of(req),
        int(r.get("Slot") or 1),
        str(r.get("PresetName") or ""),
        int(r.get("PresetResourceId") or 0),
        int(r.get("PresetResourceColor") or 0),
    )
    return reply(req, "ColosseumPresetInfoChange", {})


@route("ColosseumBattleMatching")
def colosseum_battle_matching(req: Request) -> Response:
    r = _req("ColosseumBattleMatching", req)
    return reply(req, "ColosseumBattleMatching", pvp_dom.colosseum_battle_matching(account_id_of(req), bool(r.get("IsReload"))))


@route("ColosseumBattleStart")
def colosseum_battle_start(req: Request) -> Response:
    r = _req("ColosseumBattleStart", req)
    return reply(req, "ColosseumBattleStart", pvp_dom.colosseum_battle_start(account_id_of(req), int(r.get("EnemyOwnerIndex") or 0)))


@route("ColosseumBattleEnd")
def colosseum_battle_end(req: Request) -> Response:
    r = _req("ColosseumBattleEnd", req)
    res = pvp_dom.colosseum_battle_end(account_id_of(req), int(r.get("BattleResult") or 1))
    res.setdefault("BattleStatisticsInfo", {})
    res.setdefault("RewardInfoBundle", {})
    return reply(req, "ColosseumBattleEnd", res)


@route("ColosseumBattleHistory")
def colosseum_battle_history(req: Request) -> Response:
    return reply(req, "ColosseumBattleHistory", pvp_dom.colosseum_battle_history(account_id_of(req)))


@route("ColosseumBattleReplayInfo")
def colosseum_battle_replay_info(req: Request) -> Response:
    r = _req("ColosseumBattleReplayInfo", req)
    res = pvp_dom.colosseum_replay_info(account_id_of(req), int(r.get("BattleInvenIndex") or 0))
    res.setdefault("BlueDeckFullInfo", {})
    res.setdefault("RedDeckFullInfo", {})
    return reply(req, "ColosseumBattleReplayInfo", res)


@route("ColosseumRanking")
def colosseum_ranking(req: Request) -> Response:
    res = pvp_dom.colosseum_ranking(account_id_of(req))
    res.setdefault("MyRankingInfo", {})
    return reply(req, "ColosseumRanking", res)


@route("ColosseumRankDetail")
def colosseum_rank_detail(req: Request) -> Response:
    r = _req("ColosseumRankDetail", req)
    res = pvp_dom.colosseum_rank_detail(account_id_of(req), int(r.get("TargetOwnerIndex") or 0))
    res.setdefault("DeckInfo", {})
    return reply(req, "ColosseumRankDetail", res)


@route("ColosseumPromotionRewardInfo")
def colosseum_promotion_reward_info(req: Request) -> Response:
    return reply(req, "ColosseumPromotionRewardInfo", {"PromotionRewardId": []})


@route("ColosseumSeasonReward")
def colosseum_season_reward(req: Request) -> Response:
    return reply(req, "ColosseumSeasonReward", pvp_dom.colosseum_season_reward(account_id_of(req)))


@route("ColosseumApBuy")
def colosseum_ap_buy(req: Request) -> Response:
    return reply(req, "ColosseumApBuy", pvp_dom.colosseum_ap_buy(account_id_of(req)))


@route("ColosseumBattleCountReset")
def colosseum_battle_count_reset(req: Request) -> Response:
    return reply(req, "ColosseumBattleCountReset", {"ResetTime": int(time.time() * 1000)})
