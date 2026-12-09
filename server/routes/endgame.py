# -*- coding: utf-8 -*-
"""Batch 2：恶魔城 / 救赎之塔肉鸽 / 魔兽追踪者 / 末日之书（薄路由层）。"""
from __future__ import annotations

from domain import economy as economy_dom
from domain import endgame as eg_dom
from protocol import parse_request
from routes import Request, Response, route
from store import repo
from store.uow import UnitOfWork

from ._util import account_id_of, key_of, reply


def _req(ep: str, req: Request) -> dict:
    try:
        return parse_request(ep, req.body, key_of(req))
    except Exception:
        return {}


# ------------------------------------------------------------------ EvilCastle（4塔）
@route("EvilCastleInfo")
def evil_castle_info(req: Request) -> Response:
    r = _req("EvilCastleInfo", req)
    res = eg_dom.evil_castle_info(account_id_of(req), int(r.get("PackId") or 3003))
    res.setdefault("EvilCastleTotalInfo", {"Rank": 0, "Point": 0, "IsRewarded": False})
    return reply(req, "EvilCastleInfo", res)


@route("EvilCastleTowerInfo")
def evil_castle_tower_info(req: Request) -> Response:
    return reply(req, "EvilCastleTowerInfo", eg_dom.evil_castle_tower_info(account_id_of(req)))


@route("EvilCastleEnter")
def evil_castle_enter(req: Request) -> Response:
    r = _req("EvilCastleEnter", req)
    res = eg_dom.evil_castle_enter(
        account_id_of(req),
        int(r.get("PackId") or 3003),
        int(r.get("StageIndex") or 1),
        bool(r.get("IsRetry", False)),
    )
    return reply(req, "EvilCastleEnter", res)


@route("EvilCastleGiveUp")
def evil_castle_give_up(req: Request) -> Response:
    eg_dom.evil_castle_give_up(account_id_of(req))
    return reply(req, "EvilCastleGiveUp", {})


@route("EvilCastleStageClearReward")
def evil_castle_stage_clear_reward(req: Request) -> Response:
    r = _req("EvilCastleStageClearReward", req)
    res = eg_dom.evil_castle_stage_clear_reward(
        account_id_of(req),
        int(r.get("PackId") or 3003),
        int(r.get("StageIndex") or 1),
    )
    return reply(req, "EvilCastleStageClearReward", res)


@route("EvilCastleDailyRewardState")
def evil_castle_daily_reward_state(req: Request) -> Response:
    return reply(req, "EvilCastleDailyRewardState", eg_dom.evil_castle_daily_reward_state(account_id_of(req)))


@route("EvilCastleDailyReward")
def evil_castle_daily_reward(req: Request) -> Response:
    res = eg_dom.evil_castle_daily_reward(account_id_of(req))
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "EvilCastleDailyReward", res)


@route("EvilCastleRewardInfo")
def evil_castle_reward_info(req: Request) -> Response:
    r = _req("EvilCastleRewardInfo", req)
    res = eg_dom.evil_castle_reward_info(account_id_of(req), int(r.get("PackId") or 3003))
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "EvilCastleRewardInfo", res)


@route("EvilCastlePing")
def evil_castle_ping(req: Request) -> Response:
    r = _req("EvilCastlePing", req)
    return reply(req, "EvilCastlePing", eg_dom.evil_castle_ping(account_id_of(req), int(r.get("StageIndex") or 1)))


# ------------------------------------------------------------------ EvilCastleRogueLike（救赎之塔）
@route("EvilCastleRogueLikeInfo")
def rl_info(req: Request) -> Response:
    res = eg_dom.rl_info(account_id_of(req))
    for k, dv in (
        ("StateInfo", {"Floor": 0, "Room": 0, "State": 0}),
        ("ChoiceInfo", {"Type": 0, "Id": []}),
        ("EventInfo", {"GroupId": 0, "Id": 0}),
        ("ShopInfo", {"ItemInfo": [], "ReRollPrice": 100}),
    ):
        res.setdefault(k, dv)
    return reply(req, "EvilCastleRogueLikeInfo", res)


@route("EvilCastleRogueLikeEnter")
def rl_enter(req: Request) -> Response:
    r = _req("EvilCastleRogueLikeEnter", req)
    res = eg_dom.rl_enter(account_id_of(req), int(r.get("Level") or 1))
    res.setdefault("ChoiceInfo", {"Type": 0, "Id": []})
    res.setdefault("StateInfo", {"Floor": 1, "Room": 0, "State": 1})
    return reply(req, "EvilCastleRogueLikeEnter", res)


@route("EvilCastleRogueLikeRoomEnter")
def rl_room_enter(req: Request) -> Response:
    r = _req("EvilCastleRogueLikeRoomEnter", req)
    res = eg_dom.rl_room_enter(account_id_of(req), int(r.get("RoomNumber") or 1))
    for k, dv in (
        ("ChoiceInfo", {"Type": 0, "Id": []}),
        ("ClearRoomInfo", {"Number": 1, "GroupId": 11, "Id": 1, "IsClear": 1}),
        ("EventInfo", {"GroupId": 0, "Id": 0}),
        ("ShopInfo", {"ItemInfo": [], "ReRollPrice": 100}),
        ("StateInfo", {"Floor": 1, "Room": 1, "State": 2}),
    ):
        res.setdefault(k, dv)
    return reply(req, "EvilCastleRogueLikeRoomEnter", res)


@route("EvilCastleRogueLikeMoveFloor")
def rl_move_floor(req: Request) -> Response:
    r = _req("EvilCastleRogueLikeMoveFloor", req)
    return reply(req, "EvilCastleRogueLikeMoveFloor", eg_dom.rl_move_floor(
        account_id_of(req), int(r.get("Floor") or 0), int(r.get("Number") or 0),
    ))


@route("EvilCastleRogueLikeBattleSkip")
def rl_battle_skip(req: Request) -> Response:
    res = eg_dom.rl_shop_exit(account_id_of(req))
    res["ChoiceInfo"] = {"Type": 1, "Id": []}
    return reply(req, "EvilCastleRogueLikeBattleSkip", res)


@route("EvilCastleRogueLikeSelectReward")
def rl_select_reward(req: Request) -> Response:
    r = _req("EvilCastleRogueLikeSelectReward", req)
    res = eg_dom.rl_select_reward(
        account_id_of(req),
        int(r.get("Type") or 1),
        int(r.get("Number") or 1),
        int(r.get("Id") or 0),
    )
    res.setdefault("ChoiceInfo", {"Type": 0, "Id": []})
    res.setdefault("ClearRoomInfo", {"Number": 1, "GroupId": 11, "Id": 1, "IsClear": 1})
    res.setdefault("StateInfo", {"Floor": 1, "Room": 1, "State": 1})
    return reply(req, "EvilCastleRogueLikeSelectReward", res)


@route("EvilCastleRogueLikeRewardReRoll")
def rl_reward_reroll(req: Request) -> Response:
    res = eg_dom.rl_reward_reroll(account_id_of(req))
    res.setdefault("ChoiceInfo", {"Type": 1, "Id": []})
    return reply(req, "EvilCastleRogueLikeRewardReRoll", res)


@route("EvilCastleRogueLikeEventChoice")
def rl_event_choice(req: Request) -> Response:
    r = _req("EvilCastleRogueLikeEventChoice", req)
    res = eg_dom.rl_event_action(account_id_of(req), int(r.get("Id") or 1))
    res.setdefault("ClearRoomInfo", {"Number": 1, "GroupId": 11, "Id": 1, "IsClear": 1})
    res.setdefault("StateInfo", {"Floor": 1, "Room": 1, "State": 1})
    return reply(req, "EvilCastleRogueLikeEventChoice", res)


@route("EvilCastleRogueLikeEventSelect")
def rl_event_select(req: Request) -> Response:
    r = _req("EvilCastleRogueLikeEventSelect", req)
    res = eg_dom.rl_event_action(account_id_of(req), int(r.get("ChoiceId") or 1))
    res.setdefault("ClearRoomInfo", {"Number": 1, "GroupId": 11, "Id": 1, "IsClear": 1})
    res.setdefault("StateInfo", {"Floor": 1, "Room": 1, "State": 1})
    return reply(req, "EvilCastleRogueLikeEventSelect", res)


@route("EvilCastleRogueLikeShopBuy")
def rl_shop_buy(req: Request) -> Response:
    r = _req("EvilCastleRogueLikeShopBuy", req)
    return reply(req, "EvilCastleRogueLikeShopBuy", eg_dom.rl_shop_buy(
        account_id_of(req), int(r.get("Type") or 1), int(r.get("Id") or 0),
    ))


@route("EvilCastleRogueLikeShopReRoll")
def rl_shop_reroll(req: Request) -> Response:
    res = eg_dom.rl_shop_reroll(account_id_of(req))
    res.setdefault("ShopInfo", {"ItemInfo": [], "ReRollPrice": 100})
    return reply(req, "EvilCastleRogueLikeShopReRoll", res)


@route("EvilCastleRogueLikeShopExit")
def rl_shop_exit(req: Request) -> Response:
    res = eg_dom.rl_shop_exit(account_id_of(req))
    res.setdefault("ClearRoomInfo", {"Number": 1, "GroupId": 11, "Id": 1, "IsClear": 1})
    res.setdefault("StateInfo", {"Floor": 1, "Room": 1, "State": 1})
    return reply(req, "EvilCastleRogueLikeShopExit", res)


@route("EvilCastleRogueLikeRelicMix")
def rl_relic_mix(req: Request) -> Response:
    r = _req("EvilCastleRogueLikeRelicMix", req)
    return reply(req, "EvilCastleRogueLikeRelicMix", eg_dom.rl_relic_mix(
        account_id_of(req), list(r.get("InvenIndex") or []),
    ))


@route("EvilCastleRogueLikeGrowth")
def rl_growth(req: Request) -> Response:
    r = _req("EvilCastleRogueLikeGrowth", req)
    return reply(req, "EvilCastleRogueLikeGrowth", eg_dom.rl_growth(
        account_id_of(req), r.get("GrowthInfo"),
    ))


@route("EvilCastleRogueLikeQuickBattle")
def rl_quick_battle(req: Request) -> Response:
    r = _req("EvilCastleRogueLikeQuickBattle", req)
    res = eg_dom.rl_quick_battle(account_id_of(req), int(r.get("Level") or 1), int(r.get("ClearCount") or 1))
    res.setdefault("ScoreInfo", {})
    return reply(req, "EvilCastleRogueLikeQuickBattle", res)


@route("EvilCastleRogueLikeGiveUpInfo")
def rl_give_up_info(req: Request) -> Response:
    st = eg_dom.rl_info(account_id_of(req))
    fl = max(1, int((st.get("StateInfo") or {}).get("Floor") or 1))
    return reply(req, "EvilCastleRogueLikeGiveUpInfo", {"Obsidian": fl * 50})


@route("EvilCastleRogueLikeGiveUp")
def rl_give_up(req: Request) -> Response:
    res = eg_dom.rl_give_up(account_id_of(req))
    res.setdefault("ScoreInfo", {})
    return reply(req, "EvilCastleRogueLikeGiveUp", res)


@route("EvilCastleRogueLikeSeasonReward")
def rl_season_reward(req: Request) -> Response:
    res = eg_dom.rl_season_reward(account_id_of(req))
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "EvilCastleRogueLikeSeasonReward", res)


@route("EvilCastleRogueLikeDeckSave")
def rl_deck_save(req: Request) -> Response:
    r = _req("EvilCastleRogueLikeDeckSave", req)
    aid = account_id_of(req)
    deck = list(r.get("DeckInfo") or [])
    with UnitOfWork(aid):
        st = eg_dom._load_rl(aid)
        st["deck"] = deck
        repo.save_section(aid, eg_dom.SEC_ROGUELIKE, st)
    return reply(req, "EvilCastleRogueLikeDeckSave", {"DeckInfo": deck})


@route("EvilCastleRogueLikeBattleCharChange")
def rl_battle_char_change(req: Request) -> Response:
    return reply(req, "EvilCastleRogueLikeBattleCharChange", {})


@route("EvilCastleRogueLikeCharRevival")
def rl_char_revival(req: Request) -> Response:
    return reply(req, "EvilCastleRogueLikeCharRevival", {"CharInfo": eg_dom.rl_info(account_id_of(req)).get("CharInfo") or []})


@route("EvilCastleRogueLikeCostumeUpgrade")
def rl_costume_upgrade(req: Request) -> Response:
    return reply(req, "EvilCastleRogueLikeCostumeUpgrade", {"CostumeInfo": {}, "UsedGold": 0})


@route("EvilCastleRogueLikeCostumeBurstUpgrade")
def rl_costume_burst_upgrade(req: Request) -> Response:
    return reply(req, "EvilCastleRogueLikeCostumeBurstUpgrade", {"CostumeInfo": {}, "UsedGold": 0})


@route("EvilCastleRogueLikeBattleEndPreview")
def rl_battle_end_preview(req: Request) -> Response:
    r = _req("EvilCastleRogueLikeBattleEndPreview", req)
    return reply(req, "EvilCastleRogueLikeBattleEndPreview", {
        "BattleResult": int(r.get("BattleResult") or 1),
        "RewardItemPreview": [],
        "RogueLikeGoldPreview": 200,
        "CrystalDamage": int(r.get("TotalDamage") or 0),
    })


@route("EvilCastleRogueLikeEditEvent")
def rl_edit_event(req: Request) -> Response:
    r = _req("EvilCastleRogueLikeEditEvent", req)
    aid = account_id_of(req)
    with UnitOfWork(aid):
        st = eg_dom._load_rl(aid)
        st["group_id"] = int(r.get("GroupId") or 1)
        st["event_id"] = int(r.get("Id") or 0)
        repo.save_section(aid, eg_dom.SEC_ROGUELIKE, st)
    return reply(req, "EvilCastleRogueLikeEditEvent", {})


# ------------------------------------------------------------------ MonsterHunt（魔兽追踪者）
@route("MonsterHuntScheduleInfo")
def mh_schedule_info(req: Request) -> Response:
    return reply(req, "MonsterHuntScheduleInfo", eg_dom.mh_schedule_info(account_id_of(req)))


@route("MonsterHuntUserInfo")
def mh_user_info(req: Request) -> Response:
    return reply(req, "MonsterHuntUserInfo", eg_dom.mh_user_info(account_id_of(req)))


@route("MonsterHuntQuickBattle")
def mh_quick_battle(req: Request) -> Response:
    res = eg_dom.mh_quick_battle(account_id_of(req))
    res.setdefault("MonsterHuntRewardBundle", economy_dom.empty_bundle())
    res.setdefault("MonsterHuntDailyRewardBundle", economy_dom.empty_bundle())
    return reply(req, "MonsterHuntQuickBattle", res)


@route("MonsterHuntSeasonReward")
def mh_season_reward(req: Request) -> Response:
    res = eg_dom.mh_season_reward(account_id_of(req))
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "MonsterHuntSeasonReward", res)


@route("MonsterHuntChangeTeam")
def mh_change_team(req: Request) -> Response:
    r = _req("MonsterHuntChangeTeam", req)
    aid = account_id_of(req)
    with UnitOfWork(aid):
        cur = dict(repo.get_section(aid, "crud:monster_hunt_deck") or {})
        dinfo = r.get("MonsterHuntDeckInfo")
        if isinstance(dinfo, dict):
            decks = [dict(x) for x in (cur.get("DeckInfo") or []) if isinstance(x, dict)]
            t_id = int(dinfo.get("Team") or 0)
            decks = [x for x in decks if int(x.get("Team") or 0) != t_id]
            decks.append(dinfo)
            cur["DeckInfo"] = decks
            repo.save_section(aid, "crud:monster_hunt_deck", cur)
        elif isinstance(dinfo, list):
            cur["DeckInfo"] = dinfo
            repo.save_section(aid, "crud:monster_hunt_deck", cur)
    return reply(req, "MonsterHuntChangeTeam", {})


@route("MonsterHuntPresetDelete")
def mh_preset_delete(req: Request) -> Response:
    r = _req("MonsterHuntPresetDelete", req)
    eg_dom._preset_delete(account_id_of(req), "crud:monster_hunt_preset", r.get("Slot") or [])
    return reply(req, "MonsterHuntPresetDelete", {})


@route("MonsterHuntPresetInfoChange")
def mh_preset_info_change(req: Request) -> Response:
    r = _req("MonsterHuntPresetInfoChange", req)
    eg_dom._preset_info_change(
        account_id_of(req),
        "crud:monster_hunt_preset",
        int(r.get("Slot") or 1),
        str(r.get("PresetName") or ""),
        int(r.get("PresetResourceId") or 0),
        int(r.get("PresetResourceColor") or 0),
    )
    return reply(req, "MonsterHuntPresetInfoChange", {})


@route("MonsterHuntPresetUse")
def mh_preset_use(req: Request) -> Response:
    r = _req("MonsterHuntPresetUse", req)
    return reply(req, "MonsterHuntPresetUse", eg_dom.mh_preset_use(account_id_of(req), int(r.get("Slot") or 1)))


# ------------------------------------------------------------------ TotalWar（末日之书）
@route("TotalWarInfo")
def tw_info(req: Request) -> Response:
    return reply(req, "TotalWarInfo", eg_dom.tw_info(account_id_of(req)))


@route("TotalWarBattleStart")
def tw_battle_start(req: Request) -> Response:
    return reply(req, "TotalWarBattleStart", eg_dom.tw_battle_start(account_id_of(req), _req("TotalWarBattleStart", req)))


@route("TotalWarBattleEnd")
def tw_battle_end(req: Request) -> Response:
    r = _req("TotalWarBattleEnd", req)
    return reply(req, "TotalWarBattleEnd", eg_dom.tw_battle_end(account_id_of(req), list(r.get("ScoreInfo") or [])))


@route("TotalWarRewardState")
def tw_reward_state(req: Request) -> Response:
    return reply(req, "TotalWarRewardState", eg_dom.tw_reward_state(account_id_of(req)))


@route("TotalWarReward")
def tw_reward(req: Request) -> Response:
    res = eg_dom.tw_reward(account_id_of(req))
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "TotalWarReward", res)


@route("TotalWarContentsItemRenew")
def tw_contents_item_renew(req: Request) -> Response:
    return reply(req, "TotalWarContentsItemRenew", eg_dom.tw_contents_item_renew(account_id_of(req)))


@route("TotalWarEquipSave")
def tw_equip_save(req: Request) -> Response:
    r = _req("TotalWarEquipSave", req)
    eg_dom.tw_equip_save(account_id_of(req), list(r.get("TotalWarItemInfo") or []))
    return reply(req, "TotalWarEquipSave", {})


@route("TotalWarPresetSlotAdd")
def tw_preset_slot_add(req: Request) -> Response:
    r = _req("TotalWarPresetSlotAdd", req)
    economy_dom.expand_user_slot(account_id_of(req), "TotalWarPresetSlot", int(r.get("AddCount") or 1), default_base=5)
    return reply(req, "TotalWarPresetSlotAdd", {})


@route("TotalWarPresetDelete")
def tw_preset_delete(req: Request) -> Response:
    r = _req("TotalWarPresetDelete", req)
    eg_dom._preset_delete(account_id_of(req), "crud:total_war_preset", r.get("Slot") or [])
    return reply(req, "TotalWarPresetDelete", {})


@route("TotalWarPresetInfoChange")
def tw_preset_info_change(req: Request) -> Response:
    r = _req("TotalWarPresetInfoChange", req)
    eg_dom._preset_info_change(
        account_id_of(req),
        "crud:total_war_preset",
        int(r.get("Slot") or 1),
        str(r.get("PresetName") or ""),
        int(r.get("PresetResourceId") or 0),
        int(r.get("PresetResourceColor") or 0),
    )
    return reply(req, "TotalWarPresetInfoChange", {})
