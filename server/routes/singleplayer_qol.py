# -*- coding: utf-8 -*-
"""Category 1 单机体验增强与核心补充路由（82 个端点，薄路由适配层）。"""
from __future__ import annotations

import base64

from domain import economy as economy_dom
from domain import singleplayer_qol as qol_dom
from protocol import parse_request
from routes import Request, Response, route

from ._util import account_id_of, key_of, reply


def _req(ep: str, req: Request) -> dict:
    try:
        return parse_request(ep, req.body, key_of(req))
    except Exception:
        return {}


# ------------------------------------------------------------------ 1. 装备快捷与预设 (10)
@route("EquipFromMakingToBreak")
def equip_from_making_to_break(req: Request) -> Response:
    r = _req("EquipFromMakingToBreak", req)
    try:
        res = qol_dom.equip_from_making_to_break(
            account_id_of(req),
            int(r.get("CastingCharInvenIndex") or 0),
            int(r.get("MakingId") or 1),
            upgrade_count=int(r.get("UpgradeCount") or 1),
            upgrade_gold_limit=int(r.get("UpgradeGoldLimit") or 0),
            upgrade_target_level=int(r.get("UpgradeTargetLevel") or 0),
        )
    except ValueError as e:
        print(f"[EquipFromMakingToBreak] 失败: {e}")
        return reply(req, "EquipFromMakingToBreak", {
            "EquipInfo": {},
            "RewardInfoBundle": economy_dom.empty_bundle(),
            "ResultType": 4,
        }, error_type=1)
    res.setdefault("EquipInfo", {})
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "EquipFromMakingToBreak", res)


@route("EquipFromMakingToUpgrade")
def equip_from_making_to_upgrade(req: Request) -> Response:
    r = _req("EquipFromMakingToUpgrade", req)
    try:
        res = qol_dom.equip_from_making_to_upgrade(
            account_id_of(req),
            int(r.get("CastingCharInvenIndex") or 0),
            int(r.get("MakingId") or 1),
            upgrade_count=int(r.get("UpgradeCount") or 1),
            upgrade_gold_limit=int(r.get("UpgradeGoldLimit") or 0),
            upgrade_target_level=int(r.get("UpgradeTargetLevel") or 0),
        )
    except ValueError as e:
        print(f"[EquipFromMakingToUpgrade] 失败: {e}")
        return reply(req, "EquipFromMakingToUpgrade", {"EquipInfo": {}, "ResultType": 4}, error_type=1)
    res.setdefault("EquipInfo", {})
    return reply(req, "EquipFromMakingToUpgrade", res)


@route("EquipFromUpgradeToBreak")
def equip_from_upgrade_to_break(req: Request) -> Response:
    r = _req("EquipFromUpgradeToBreak", req)
    try:
        res = qol_dom.equip_from_upgrade_to_break(
            account_id_of(req),
            int(r.get("EquipInvenIndex") or 0),
            upgrade_count=int(r.get("UpgradeCount") or 1),
            upgrade_gold_limit=int(r.get("UpgradeGoldLimit") or 0),
            upgrade_target_level=int(r.get("UpgradeTargetLevel") or 0),
        )
    except ValueError as e:
        print(f"[EquipFromUpgradeToBreak] 失败: {e}")
        return reply(req, "EquipFromUpgradeToBreak", {
            "EquipInfo": {},
            "RewardInfoBundle": economy_dom.empty_bundle(),
            "ResultType": 4,
        }, error_type=1)
    res.setdefault("EquipInfo", {})
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "EquipFromUpgradeToBreak", res)


@route("EquipMakingToBreakAuto")
def equip_making_to_break_auto(req: Request) -> Response:
    r = _req("EquipMakingToBreakAuto", req)
    try:
        res = qol_dom.equip_making_to_break_auto(
            account_id_of(req),
            int(r.get("CastingCharInvenIndex") or 0),
            int(r.get("MakingId") or 1),
            making_count=int(r.get("MakingCount") or 1),
            upgrade_target_level=int(r.get("UpgradeTargetLevel") or 0),
        )
    except ValueError as e:
        print(f"[EquipMakingToBreakAuto] 失败: {e}")
        return reply(req, "EquipMakingToBreakAuto", {
            "EquipInfo": [],
            "RewardInfoBundle": economy_dom.empty_bundle(),
            "ResultType": 4,
        }, error_type=1)
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "EquipMakingToBreakAuto", res)


@route("EquipUpgradeToBreakAuto")
def equip_upgrade_to_break_auto(req: Request) -> Response:
    r = _req("EquipUpgradeToBreakAuto", req)
    res = qol_dom.equip_upgrade_to_break_auto(
        account_id_of(req),
        [int(x) for x in (r.get("EquipInvenIndex") or [])],
        upgrade_target_level=int(r.get("UpgradeTargetLevel") or 0),
    )
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "EquipUpgradeToBreakAuto", res)


@route("EquipMainOptChange")
def equip_main_opt_change(req: Request) -> Response:
    r = _req("EquipMainOptChange", req)
    res = qol_dom.equip_main_opt_change(
        account_id_of(req),
        int(r.get("InvenIndex") or 0),
        int(r.get("GroupId") or 0),
        int(r.get("Id") or 0),
    )
    res.setdefault("CharInfo", {})
    return reply(req, "EquipMainOptChange", res)


@route("EquipRankUpgradeBuy")
def equip_rank_upgrade_buy(req: Request) -> Response:
    r = _req("EquipRankUpgradeBuy", req)
    res = qol_dom.equip_rank_upgrade_buy(
        account_id_of(req),
        int(r.get("EquipInvenIndex") or 0),
        list(r.get("UseItemInfo") or []),
        product_group_id=int(r.get("ProductGroupId") or 0),
        product_id=int(r.get("ProductId") or 0),
    )
    res.setdefault("CharInfo", {})
    return reply(req, "EquipRankUpgradeBuy", res)


@route("EquipPresetInfo")
def equip_preset_info(req: Request) -> Response:
    return reply(req, "EquipPresetInfo", qol_dom.equip_preset_info(account_id_of(req)))


@route("EquipPresetSave")
def equip_preset_save(req: Request) -> Response:
    r = _req("EquipPresetSave", req)
    qol_dom.equip_preset_save(account_id_of(req), r)
    return reply(req, "EquipPresetSave", {})


@route("EquipPresetNameChange")
def equip_preset_name_change(req: Request) -> Response:
    r = _req("EquipPresetNameChange", req)
    qol_dom.equip_preset_name_change(account_id_of(req), r)
    return reply(req, "EquipPresetNameChange", {})


# ------------------------------------------------------------------ 2. 战斗辅助 / 后台挂机 / 战报 (20)
@route("BackgroundBattleRun")
def background_battle_run(req: Request) -> Response:
    r = _req("BackgroundBattleRun", req)
    qol_dom.bg_battle_run(
        account_id_of(req),
        int(r.get("BattleMode") or 0),
        int(r.get("BattleCount") or 1),
        int(r.get("BoostCount") or 1),
    )
    return reply(req, "BackgroundBattleRun", {})


@route("BackgroundBattleStatus")
def background_battle_status(req: Request) -> Response:
    r = _req("BackgroundBattleStatus", req)
    res = qol_dom.bg_battle_status(account_id_of(req), int(r.get("BattleMode") or 0))
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "BackgroundBattleStatus", res)


@route("BackgroundBattleCancel")
def background_battle_cancel(req: Request) -> Response:
    r = _req("BackgroundBattleCancel", req)
    return reply(req, "BackgroundBattleCancel", qol_dom.bg_battle_cancel(account_id_of(req), int(r.get("BattleMode") or 0)))


@route("BattleExit")
def battle_exit(req: Request) -> Response:
    r = _req("BattleExit", req)
    qol_dom.battle_exit(account_id_of(req), bool(r.get("IsResumeCancel", False)))
    return reply(req, "BattleExit", {})


@route("BattleGiveUp")
def battle_give_up(req: Request) -> Response:
    res = qol_dom.battle_give_up(account_id_of(req))
    res.setdefault("UserInfo", {})
    res.setdefault("MonsterHuntUserInfo", {})
    return reply(req, "BattleGiveUp", res)


@route("BattlePhaseChange")
def battle_phase_change(req: Request) -> Response:
    return reply(req, "BattlePhaseChange", qol_dom.battle_phase_change(account_id_of(req)))


@route("BattleRecordCodeCreate")
def battle_record_code_create(req: Request) -> Response:
    r = _req("BattleRecordCodeCreate", req)
    return reply(req, "BattleRecordCodeCreate", qol_dom.battle_record_code_create(
        account_id_of(req), int(r.get("BattleMode") or 0), int(r.get("ContentId") or 0),
    ))


@route("BattleRecordCodeHistoryDelete")
def battle_record_code_history_delete(req: Request) -> Response:
    r = _req("BattleRecordCodeHistoryDelete", req)
    qol_dom.battle_record_code_delete(account_id_of(req), str(r.get("Code") or ""))
    return reply(req, "BattleRecordCodeHistoryDelete", {})


@route("BattleRecordCodeInfo")
def battle_record_code_info(req: Request) -> Response:
    r = _req("BattleRecordCodeInfo", req)
    res = qol_dom.battle_record_code_info(
        account_id_of(req), int(r.get("BattleMode") or 0), int(r.get("ContentId") or 0), str(r.get("Code") or ""),
    )
    res.setdefault("RecordHistory", {"TeamDeckInfo": [], "HistoryInfo": {}})
    return reply(req, "BattleRecordCodeInfo", res)


@route("BattleResume")
def battle_resume(req: Request) -> Response:
    res = qol_dom.battle_resume(account_id_of(req))
    res.setdefault("ModeInfo", {"BattleMode": 0, "BattleIndex": 1, "RoundCount": 1})
    return reply(req, "BattleResume", res)


@route("BattleRetry")
def battle_retry(req: Request) -> Response:
    r = _req("BattleRetry", req)
    res = qol_dom.battle_retry(account_id_of(req), int(r.get("BattleIndex") or 1))
    res.setdefault("MonsterHuntUserInfo", {})
    return reply(req, "BattleRetry", res)


@route("BattleRetryPreviousTurn")
def battle_retry_previous_turn(req: Request) -> Response:
    r = _req("BattleRetryPreviousTurn", req)
    res = qol_dom.battle_retry_previous_turn(account_id_of(req), int(r.get("BattleIndex") or 1))
    res.setdefault("MonsterHuntUserInfo", {})
    return reply(req, "BattleRetryPreviousTurn", res)


@route("BattleStatisticsInfo")
def battle_statistics_info(req: Request) -> Response:
    r = _req("BattleStatisticsInfo", req)
    res = qol_dom.battle_statistics_info(account_id_of(req), int(r.get("BattleMode") or 0))
    res.setdefault("BattleStatisticsInfo", {"AttackDamageInfo": [], "ReceivedDamageInfo": [], "Level": 1})
    return reply(req, "BattleStatisticsInfo", res)


@route("BattleVerifyState")
def battle_verify_state(req: Request) -> Response:
    _ = _req("BattleVerifyState", req)
    return reply(req, "BattleVerifyState", qol_dom.battle_verify_state())


@route("EvilCastleRogueLikeAllUserScoreInfo")
def rl_all_user_score_info(req: Request) -> Response:
    return reply(req, "EvilCastleRogueLikeAllUserScoreInfo", qol_dom.rl_all_user_score_info(account_id_of(req)))


@route("FieldMonsterDamage")
def field_monster_damage(req: Request) -> Response:
    _ = _req("FieldMonsterDamage", req)
    return reply(req, "FieldMonsterDamage", qol_dom.field_monster_damage(account_id_of(req)))


@route("FieldMonsterRegen")
def field_monster_regen(req: Request) -> Response:
    r = _req("FieldMonsterRegen", req)
    res = qol_dom.field_monster_regen(int(r.get("MonsterId") or 1))
    res.setdefault("MonsterInfo", {})
    return reply(req, "FieldMonsterRegen", res)


@route("HuntDispatchInfo")
def hunt_dispatch_info(req: Request) -> Response:
    return reply(req, "HuntDispatchInfo", qol_dom.hunt_dispatch_info(account_id_of(req)))


@route("HuntDispatchRewardPreview")
def hunt_dispatch_reward_preview(req: Request) -> Response:
    r = _req("HuntDispatchRewardPreview", req)
    res = qol_dom.hunt_dispatch_reward_preview(
        account_id_of(req), int(r.get("HuntDispatchGroupId") or 1), int(r.get("HuntDispatchId") or 1),
    )
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "HuntDispatchRewardPreview", res)


@route("TotalWarDeckPresetSlotAdd")
def total_war_deck_preset_slot_add(req: Request) -> Response:
    r = _req("TotalWarDeckPresetSlotAdd", req)
    economy_dom.expand_user_slot(account_id_of(req), "TotalWarPresetSlot", int(r.get("AddCount") or 1), default_base=5)
    return reply(req, "TotalWarDeckPresetSlotAdd", {})


# ------------------------------------------------------------------ 3. 核心补充杂项 (30)
@route("AllCharRefresh")
def all_char_refresh(req: Request) -> Response:
    return reply(req, "AllCharRefresh", qol_dom.all_char_refresh(account_id_of(req)))


@route("CharExpiry")
def char_expiry(req: Request) -> Response:
    r = _req("CharExpiry", req)
    return reply(req, "CharExpiry", qol_dom.char_expiry(account_id_of(req), int(r.get("CharInvenIndex") or 0)))


@route("CharImmortal")
def char_immortal(req: Request) -> Response:
    r = _req("CharImmortal", req)
    return reply(req, "CharImmortal", qol_dom.char_immortal(account_id_of(req), list(r.get("InvenIndex") or [])))


@route("CostumeAllRounderUpgrade")
def costume_all_rounder_upgrade(req: Request) -> Response:
    r = _req("CostumeAllRounderUpgrade", req)
    qol_dom.costume_all_rounder_upgrade(
        account_id_of(req), int(r.get("CostumeInvenIndex") or 0), list(r.get("UseItemInfo") or []),
    )
    return reply(req, "CostumeAllRounderUpgrade", {})


@route("CostumeBurst")
def costume_burst(req: Request) -> Response:
    r = _req("CostumeBurst", req)
    return reply(req, "CostumeBurst", qol_dom.costume_burst(
        account_id_of(req), int(r.get("CostumeId") or 0), list(r.get("UseItemInfo") or []),
    ))


@route("EventReward")
def event_reward(req: Request) -> Response:
    r = _req("EventReward", req)
    qol_dom.event_reward(
        account_id_of(req), int(r.get("EventScheduleId") or 0), int(r.get("RewardGroupId") or 0), int(r.get("RewardId") or 0),
    )
    return reply(req, "EventReward", {})


@route("EventRewardHistory")
def event_reward_history(req: Request) -> Response:
    return reply(req, "EventRewardHistory", qol_dom.event_reward_history(account_id_of(req)))


@route("FieldEventSpawnInfo")
def field_event_spawn_info(req: Request) -> Response:
    r = _req("FieldEventSpawnInfo", req)
    res = qol_dom.field_event_spawn_info(account_id_of(req), int(r.get("EventScheduleId") or 0))
    res.setdefault("CurrentProgress", {})
    return reply(req, "FieldEventSpawnInfo", res)


@route("FieldEventSpawnReward")
def field_event_spawn_reward(req: Request) -> Response:
    r = _req("FieldEventSpawnReward", req)
    res = qol_dom.field_event_spawn_reward(
        account_id_of(req), int(r.get("EventScheduleId") or 0), int(r.get("MonsterId") or 1),
    )
    res.setdefault("RewardBundle", economy_dom.empty_bundle())
    return reply(req, "FieldEventSpawnReward", res)


@route("FieldEventSpawnStart")
def field_event_spawn_start(req: Request) -> Response:
    r = _req("FieldEventSpawnStart", req)
    res = qol_dom.field_event_spawn_start(
        account_id_of(req), int(r.get("EventScheduleId") or 0), int(r.get("GroupId") or 1), int(r.get("Id") or 1),
    )
    res.setdefault("Progress", {})
    return reply(req, "FieldEventSpawnStart", res)


@route("FieldObjectPositionUpdate")
def field_object_position_update(req: Request) -> Response:
    r = _req("FieldObjectPositionUpdate", req)
    pid = int(r.get("PackId") or 1)
    qol_dom.field_object_position_update(
        account_id_of(req), pid, int(r.get("GroupId") or 0), int(r.get("ObjectId") or 0), r.get("Position"),
    )
    return reply(req, "FieldObjectPositionUpdate", {})


@route("FieldObjectPreview")
def field_object_preview(req: Request) -> Response:
    r = _req("FieldObjectPreview", req)
    pid = int(r.get("PackId") or 1)
    return reply(req, "FieldObjectPreview", qol_dom.field_object_preview(account_id_of(req), pid))


@route("GachaBuyPreview")
def gacha_buy_preview(req: Request) -> Response:
    r = _req("GachaBuyPreview", req)
    res = qol_dom.gacha_buy_preview(
        account_id_of(req), int(r.get("Id") or 1), int(r.get("ProductGroupId") or 0), int(r.get("ProductId") or 0),
    )
    res.setdefault("PreviewItemInfo", economy_dom.empty_bundle())
    return reply(req, "GachaBuyPreview", res)


@route("GachaBuyPreviewLock")
def gacha_buy_preview_lock(req: Request) -> Response:
    r = _req("GachaBuyPreviewLock", req)
    qol_dom.gacha_buy_preview_lock(account_id_of(req), int(r.get("EventIndex") or 0))
    return reply(req, "GachaBuyPreviewLock", {})


@route("JpUser")
def jp_user(req: Request) -> Response:
    r = _req("JpUser", req)
    qol_dom.jp_user_set(account_id_of(req), int(r.get("Year") or 2000), int(r.get("Month") or 1), int(r.get("Day") or 1))
    return reply(req, "JpUser", {})


@route("JpUserInfo")
def jp_user_info(req: Request) -> Response:
    return reply(req, "JpUserInfo", qol_dom.jp_user_info(account_id_of(req)))


@route("LikeUser")
def like_user(req: Request) -> Response:
    r = _req("LikeUser", req)
    qol_dom.like_user(account_id_of(req), int(r.get("TargetOwnerIndex") or 0))
    return reply(req, "LikeUser", {})


@route("MiniEventHubInfo")
def mini_event_hub_info(req: Request) -> Response:
    _ = req
    return reply(req, "MiniEventHubInfo", {"MiniEventHubInfo": []})


@route("MyRoomLike")
def my_room_like(req: Request) -> Response:
    r = _req("MyRoomLike", req)
    return reply(req, "MyRoomLike", qol_dom.myroom_like(account_id_of(req), int(r.get("TargetOwnerIndex") or 0)))


@route("MyRoomShareOptionUpdate")
def my_room_share_option_update(req: Request) -> Response:
    r = _req("MyRoomShareOptionUpdate", req)
    qol_dom.myroom_share_option_update(account_id_of(req), int(r.get("AllowScopeType") or 0))
    return reply(req, "MyRoomShareOptionUpdate", {})


@route("PackJamEvent")
def pack_jam_event(req: Request) -> Response:
    r = _req("PackJamEvent", req)
    pid = int(r.get("PackId") or 1)
    res = qol_dom.pack_jam_event(account_id_of(req), pid)
    res.setdefault("PackEventReward", {})
    return reply(req, "PackJamEvent", res)


@route("PackRewardObjectCount")
def pack_reward_object_count(req: Request) -> Response:
    r = _req("PackRewardObjectCount", req)
    raw_pids = r.get("PackId")
    pids = [int(x) for x in raw_pids] if isinstance(raw_pids, list) else ([int(raw_pids)] if raw_pids else [1])
    ctypes = [int(x) for x in (r.get("CountType") or [])]
    return reply(req, "PackRewardObjectCount", qol_dom.pack_reward_object_count(account_id_of(req), pids, ctypes))


@route("PackSummaryInfoList")
def pack_summary_info_list(req: Request) -> Response:
    return reply(req, "PackSummaryInfoList", qol_dom.pack_summary_info_list(account_id_of(req)))


@route("PictorialBookInfo")
def pictorial_book_info(req: Request) -> Response:
    r = _req("PictorialBookInfo", req)
    return reply(req, "PictorialBookInfo", qol_dom.pictorial_book_info(account_id_of(req), int(r.get("Id") or 0)))


@route("QuestImmortalReset")
def quest_immortal_reset(req: Request) -> Response:
    _ = req
    return reply(req, "QuestImmortalReset", {})


@route("StatueHit")
def statue_hit(req: Request) -> Response:
    r = _req("StatueHit", req)
    qol_dom.statue_hit(account_id_of(req), list(r.get("HitInfo") or []))
    return reply(req, "StatueHit", {})


@route("StatueHitInfo")
def statue_hit_info(req: Request) -> Response:
    return reply(req, "StatueHitInfo", qol_dom.statue_hit_info(account_id_of(req)))


@route("StatueObjectReward")
def statue_object_reward(req: Request) -> Response:
    r = _req("StatueObjectReward", req)
    res = qol_dom.statue_object_reward(account_id_of(req), int(r.get("Id") or 1))
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "StatueObjectReward", res)


@route("UserContentsInfoOption")
def user_contents_info_option(req: Request) -> Response:
    return reply(req, "UserContentsInfoOption", qol_dom.user_contents_info_option(account_id_of(req)))


@route("UserRelayInfoUpdate")
def user_relay_info_update(req: Request) -> Response:
    _ = req
    return reply(req, "UserRelayInfoUpdate", {})


# ------------------------------------------------------------------ 4. 其他单机功能 (22)
@route("DispatchInfo")
def dispatch_info(req: Request) -> Response:
    return reply(req, "DispatchInfo", qol_dom.dispatch_info(account_id_of(req)))


@route("EatFoodAuto")
def eat_food_auto(req: Request) -> Response:
    r = _req("EatFoodAuto", req)
    try:
        res = qol_dom.eat_food_auto(account_id_of(req), list(r.get("EatFoodInfo") or []))
    except ValueError as e:
        print(f"[EatFoodAuto] 失败: {e}")
        return reply(req, "EatFoodAuto", {"RecoveryCharInfo": []}, error_type=1)
    return reply(req, "EatFoodAuto", res)


@route("InteractionTrigger")
def interaction_trigger(req: Request) -> Response:
    r = _req("InteractionTrigger", req)
    qol_dom.interaction_trigger(account_id_of(req), int(r.get("TriggerId") or 0))
    return reply(req, "InteractionTrigger", {})


@route("InvenAddSlot")
def inven_add_slot(req: Request) -> Response:
    r = _req("InvenAddSlot", req)
    economy_dom.expand_user_slot(account_id_of(req), "InvenSlot", int(r.get("AddSlot") or 10), default_base=100)
    return reply(req, "InvenAddSlot", {})


@route("MyLikeInfo")
def my_like_info(req: Request) -> Response:
    return reply(req, "MyLikeInfo", qol_dom.my_like_info(account_id_of(req)))


@route("NpcQuizInfo")
def npc_quiz_info(req: Request) -> Response:
    r = _req("NpcQuizInfo", req)
    return reply(req, "NpcQuizInfo", qol_dom.npc_quiz_info(account_id_of(req), int(r.get("EventUid") or 0)))


@route("PrestigeSkinSet")
def prestige_skin_set(req: Request) -> Response:
    r = _req("PrestigeSkinSet", req)
    return reply(req, "PrestigeSkinSet", qol_dom.prestige_skin_set(account_id_of(req), r.get("PrestigeSkinInfo") or {}))


@route("RootSortIdInfo")
def root_sort_id_info(req: Request) -> Response:
    return reply(req, "RootSortIdInfo", qol_dom.root_sort_id_info(account_id_of(req)))


@route("SkyWayScheduleInfo")
def skyway_schedule_info(req: Request) -> Response:
    return reply(req, "SkyWayScheduleInfo", qol_dom.skyway_schedule_info(account_id_of(req)))


@route("SkyWayInfo")
def skyway_info(req: Request) -> Response:
    r = _req("SkyWayInfo", req)
    pid = int(r.get("PackId") or 1)
    return reply(req, "SkyWayInfo", qol_dom.skyway_info(account_id_of(req), pid))


@route("SkyWayEnter")
def skyway_enter(req: Request) -> Response:
    r = _req("SkyWayEnter", req)
    pid = int(r.get("PackId") or 1)
    return reply(req, "SkyWayEnter", qol_dom.skyway_enter(
        account_id_of(req), pid, int(r.get("GroupId") or 1), int(r.get("Id") or 10), bool(r.get("IsAuto", False)),
    ))


@route("SpineInteractionAchievementInfo")
def spine_interaction_achievement_info(req: Request) -> Response:
    return reply(req, "SpineInteractionAchievementInfo", qol_dom.spine_achievement_info(account_id_of(req)))


@route("SpineInteractionAchievementSave")
def spine_interaction_achievement_save(req: Request) -> Response:
    r = _req("SpineInteractionAchievementSave", req)
    qol_dom.spine_achievement_save(account_id_of(req), r.get("SpineInteractionAchievementInfo") or [])
    return reply(req, "SpineInteractionAchievementSave", {})


@route("SpineInteractionRecordInfo")
def spine_interaction_record_info(req: Request) -> Response:
    return reply(req, "SpineInteractionRecordInfo", qol_dom.spine_record_info(account_id_of(req)))


@route("SpineInteractionRecordSave")
def spine_interaction_record_save(req: Request) -> Response:
    r = _req("SpineInteractionRecordSave", req)
    return reply(req, "SpineInteractionRecordSave", qol_dom.spine_record_save(
        account_id_of(req), int(r.get("Id") or 1), str(r.get("RecordData") or ""),
    ))


@route("SpineInteractionRecordDetailInfo")
def spine_interaction_record_detail_info(req: Request) -> Response:
    r = _req("SpineInteractionRecordDetailInfo", req)
    res = qol_dom.spine_record_detail(account_id_of(req), int(r.get("InvenIndex") or 0))
    b64 = res.get("RecordDataB64") or ""
    raw_bytes = base64.b64decode(b64) if b64 else b""
    return reply(req, "SpineInteractionRecordDetailInfo", {"RecordData": raw_bytes})


@route("SpineInteractionRecordDataUpdate")
def spine_interaction_record_data_update(req: Request) -> Response:
    r = _req("SpineInteractionRecordDataUpdate", req)
    return reply(req, "SpineInteractionRecordDataUpdate", qol_dom.spine_record_data_update(
        account_id_of(req), int(r.get("InvenIndex") or 0), str(r.get("RecordData") or ""),
    ))


@route("SpineInteractionRecordNameUpdate")
def spine_interaction_record_name_update(req: Request) -> Response:
    r = _req("SpineInteractionRecordNameUpdate", req)
    qol_dom.spine_record_name_update(account_id_of(req), int(r.get("InvenIndex") or 0), str(r.get("Name") or ""))
    return reply(req, "SpineInteractionRecordNameUpdate", {})


@route("SpineInteractionRecordDelete")
def spine_interaction_record_delete(req: Request) -> Response:
    r = _req("SpineInteractionRecordDelete", req)
    qol_dom.spine_record_delete(account_id_of(req), int(r.get("InvenIndex") or 0))
    return reply(req, "SpineInteractionRecordDelete", {})


@route("SpineInteractionRewardInfo")
def spine_interaction_reward_info(req: Request) -> Response:
    return reply(req, "SpineInteractionRewardInfo", qol_dom.spine_reward_info(account_id_of(req)))


@route("SpineInteractionReward")
def spine_interaction_reward(req: Request) -> Response:
    r = _req("SpineInteractionReward", req)
    res = qol_dom.spine_reward_claim(account_id_of(req), r.get("SpineRewardInfo") or {})
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "SpineInteractionReward", res)


@route("TimePause")
def time_pause(req: Request) -> Response:
    r = _req("TimePause", req)
    return reply(req, "TimePause", qol_dom.time_pause(account_id_of(req), int(r.get("ActionType") or 0)))


@route("TrapDamage")
def trap_damage(req: Request) -> Response:
    _ = _req("TrapDamage", req)
    return reply(req, "TrapDamage", qol_dom.trap_damage(account_id_of(req)))


@route("UseRandomBox")
def use_random_box(req: Request) -> Response:
    r = _req("UseRandomBox", req)
    try:
        res = qol_dom.use_random_box(
            account_id_of(req),
            int(r.get("InvenIndex") or 0),
            int(r.get("UseCount") or 1),
            int(r.get("SelectRewardIndex") or 0),
        )
    except ValueError as e:
        print(f"[UseRandomBox] 失败: {e}")
        return reply(req, "UseRandomBox", {"RewardInfoBundle": economy_dom.empty_bundle()}, error_type=1)
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "UseRandomBox", res)
