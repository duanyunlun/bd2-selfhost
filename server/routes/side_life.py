# -*- coding: utf-8 -*-
"""Category 2 独立玩法路由 B：生活系统与生活动作 (Life & LifeAction, 41 个端点)。"""
from __future__ import annotations

from domain import economy as economy_dom
from domain import side_life as life_dom
from protocol import parse_request
from routes import Request, Response, route

from ._util import account_id_of, key_of, reply


def _req(ep: str, req: Request) -> dict:
    try:
        return parse_request(ep, req.body, key_of(req))
    except Exception:
        return {}


# ------------------------------------------------------------------ 生活系统 (29)
@route("LifeInfo")
def life_info(req: Request) -> Response:
    return reply(req, "LifeInfo", life_dom.life_info(account_id_of(req)))


@route("LifeUserInfo")
def life_user_info(req: Request) -> Response:
    return reply(req, "LifeUserInfo", life_dom.life_user_info(account_id_of(req)))


@route("LifeWorldChoice")
def life_world_choice(req: Request) -> Response:
    r = _req("LifeWorldChoice", req)
    return reply(req, "LifeWorldChoice", life_dom.life_world_choice(account_id_of(req), int(r.get("WorldId") or 1)))


@route("LifeWorldChunkExpand")
def life_world_chunk_expand(req: Request) -> Response:
    r = _req("LifeWorldChunkExpand", req)
    res = life_dom.life_world_chunk_expand(account_id_of(req), int(r.get("ChunkId") or 0))
    res.setdefault("LifeUserInfo", {})
    return reply(req, "LifeWorldChunkExpand", res)


@route("LifeWorldObjectPlaceSave")
def life_world_object_place_save(req: Request) -> Response:
    r = _req("LifeWorldObjectPlaceSave", req)
    res = life_dom.life_object_place_save(account_id_of(req), r.get("ObjectPlaceInfo") or {})
    res.setdefault("ObjectPlaceInfo", {"ChunkId": 1, "Object": []})
    return reply(req, "LifeWorldObjectPlaceSave", res)


@route("LifeWorldObjectUnplaceSave")
def life_world_object_unplace_save(req: Request) -> Response:
    r = _req("LifeWorldObjectUnplaceSave", req)
    res = life_dom.life_object_unplace_save(account_id_of(req), r.get("ObjectUnplaceInfo") or {})
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "LifeWorldObjectUnplaceSave", res)


@route("LifeWorldObjectBuildCompleted")
def life_world_object_build_completed(req: Request) -> Response:
    r = _req("LifeWorldObjectBuildCompleted", req)
    return reply(req, "LifeWorldObjectBuildCompleted", life_dom.life_object_build_completed(
        account_id_of(req), r.get("ObjectPlaceInfo") or {},
    ))


@route("LifeWorldObjectPositionSave")
def life_world_object_position_save(req: Request) -> Response:
    r = _req("LifeWorldObjectPositionSave", req)
    life_dom.life_object_position_save(account_id_of(req), list(r.get("MoveInfo") or []))
    return reply(req, "LifeWorldObjectPositionSave", {})


@route("LifeWorldObjectPositionDeltaSave")
def life_world_object_position_delta_save(req: Request) -> Response:
    r = _req("LifeWorldObjectPositionDeltaSave", req)
    life_dom.life_object_position_delta_save(
        account_id_of(req), int(r.get("Dx") or 0), int(r.get("Dy") or 0), list(r.get("MoveInfo") or []),
    )
    return reply(req, "LifeWorldObjectPositionDeltaSave", {})


@route("LifeWorldObjectGathering")
def life_world_object_gathering(req: Request) -> Response:
    r = _req("LifeWorldObjectGathering", req)
    raw_places = r.get("ObjectPlaceInfo")
    places = raw_places if isinstance(raw_places, list) else ([raw_places] if isinstance(raw_places, dict) else [])
    res = life_dom.life_object_gathering(account_id_of(req), places)
    res.setdefault("LifeCharLevelInfo", {})
    res.setdefault("ObjectPlaceInfo", [])
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "LifeWorldObjectGathering", res)


@route("LifeSeeding")
def life_seeding(req: Request) -> Response:
    r = _req("LifeSeeding", req)
    return reply(req, "LifeSeeding", life_dom.life_seeding(account_id_of(req), list(r.get("SeedingInfo") or [])))


@route("LifeCitizenRecruit")
def life_citizen_recruit(req: Request) -> Response:
    r = _req("LifeCitizenRecruit", req)
    res = life_dom.life_citizen_save(account_id_of(req), r.get("CitizenInfo") or {}, r.get("ObjectPlaceInfo"), recruit=True)
    res.setdefault("CitizenInfo", {})
    return reply(req, "LifeCitizenRecruit", res)


@route("LifeCitizenAvatarSave")
def life_citizen_avatar_save(req: Request) -> Response:
    r = _req("LifeCitizenAvatarSave", req)
    res = life_dom.life_citizen_save(account_id_of(req), r.get("CitizenInfo") or {}, r.get("ObjectPlaceInfo"), recruit=False)
    res.setdefault("CitizenInfo", {})
    return reply(req, "LifeCitizenAvatarSave", res)


@route("LifeHelperGacha")
def life_helper_gacha(req: Request) -> Response:
    r = _req("LifeHelperGacha", req)
    return reply(req, "LifeHelperGacha", life_dom.life_helper_gacha(account_id_of(req), r.get("ObjectPlaceInfo")))


@route("LifeHelperGachaDelete")
def life_helper_gacha_delete(req: Request) -> Response:
    r = _req("LifeHelperGachaDelete", req)
    life_dom.life_helper_gacha_delete(account_id_of(req), r.get("ObjectPlaceInfo"))
    return reply(req, "LifeHelperGachaDelete", {})


@route("LifeHelperRecruit")
def life_helper_recruit(req: Request) -> Response:
    r = _req("LifeHelperRecruit", req)
    res = life_dom.life_helper_recruit(account_id_of(req), r.get("HelperInfo") or {})
    res.setdefault("RewardBundle", economy_dom.empty_bundle())
    return reply(req, "LifeHelperRecruit", res)


@route("LifeHelperAssign")
def life_helper_assign(req: Request) -> Response:
    r = _req("LifeHelperAssign", req)
    res = life_dom.life_helper_assign(account_id_of(req), r.get("HelperInfo") or {})
    res.setdefault("RewardBundle", economy_dom.empty_bundle())
    return reply(req, "LifeHelperAssign", res)


@route("LifeHelperFire")
def life_helper_fire(req: Request) -> Response:
    r = _req("LifeHelperFire", req)
    res = life_dom.life_helper_fire(account_id_of(req), r.get("HelperInfo") or {})
    res.setdefault("RewardBundle", economy_dom.empty_bundle())
    return reply(req, "LifeHelperFire", res)


@route("LifeHelperReName")
def life_helper_rename(req: Request) -> Response:
    r = _req("LifeHelperReName", req)
    life_dom.life_helper_rename(account_id_of(req), r.get("HelperInfo") or {})
    return reply(req, "LifeHelperReName", {})


@route("LifeHelperReconnect")
def life_helper_reconnect(req: Request) -> Response:
    _ = _req("LifeHelperReconnect", req)
    return reply(req, "LifeHelperReconnect", {})


@route("LifeHelperRewardInfo")
def life_helper_reward_info(req: Request) -> Response:
    res = life_dom.life_helper_reward_info(account_id_of(req))
    res.setdefault("RewardBundle", economy_dom.empty_bundle())
    return reply(req, "LifeHelperRewardInfo", res)


@route("LifeHelperReward")
def life_helper_reward(req: Request) -> Response:
    res = life_dom.life_helper_reward_claim(account_id_of(req))
    res.setdefault("RewardBundle", economy_dom.empty_bundle())
    return reply(req, "LifeHelperReward", res)


@route("LifeCooking")
def life_cooking(req: Request) -> Response:
    r = _req("LifeCooking", req)
    res = life_dom.life_cooking(account_id_of(req), int(r.get("Id") or 1), int(r.get("Count") or 1))
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "LifeCooking", res)


@route("LifeCrafting")
def life_crafting(req: Request) -> Response:
    r = _req("LifeCrafting", req)
    res = life_dom.life_crafting(account_id_of(req), int(r.get("Id") or 1), int(r.get("Count") or 1))
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "LifeCrafting", res)


@route("LifeEatFood")
def life_eat_food(req: Request) -> Response:
    r = _req("LifeEatFood", req)
    return reply(req, "LifeEatFood", life_dom.life_eat_food(account_id_of(req), list(r.get("UseItem") or [])))


@route("LifeToolUpgrade")
def life_tool_upgrade(req: Request) -> Response:
    r = _req("LifeToolUpgrade", req)
    return reply(req, "LifeToolUpgrade", life_dom.life_tool_upgrade(account_id_of(req), int(r.get("GroupId") or 1)))


@route("LifeShopBuyInfo")
def life_shop_buy_info(req: Request) -> Response:
    return reply(req, "LifeShopBuyInfo", life_dom.life_shop_buy_info(account_id_of(req)))


@route("LifeShopBuy")
def life_shop_buy(req: Request) -> Response:
    r = _req("LifeShopBuy", req)
    res = life_dom.life_shop_buy(
        account_id_of(req), int(r.get("GroupId") or 1), int(r.get("Id") or 1), int(r.get("BuyCount") or 1),
    )
    res.setdefault("RewardInfo", economy_dom.empty_bundle())
    return reply(req, "LifeShopBuy", res)


@route("LifeShopSell")
def life_shop_sell(req: Request) -> Response:
    r = _req("LifeShopSell", req)
    res = life_dom.life_shop_sell(account_id_of(req), list(r.get("SellItemInfo") or []))
    res.setdefault("RewardInfo", economy_dom.empty_bundle())
    return reply(req, "LifeShopSell", res)


@route("LifeCheatBuildComplete")
def life_cheat_build_complete(req: Request) -> Response:
    life_dom.life_cheat_build_complete(account_id_of(req))
    return reply(req, "LifeCheatBuildComplete", {})


@route("LifeCheatRegen")
def life_cheat_regen(req: Request) -> Response:
    life_dom.life_cheat_regen(account_id_of(req))
    return reply(req, "LifeCheatRegen", {})


# ------------------------------------------------------------------ 生活动作 (12)
@route("LifeActionInfo")
def life_action_info(req: Request) -> Response:
    res = life_dom.la_info(account_id_of(req))
    res.setdefault("CurrentStatus", {})
    res.setdefault("ManagementStatus", {})
    res.setdefault("Settlement", {})
    return reply(req, "LifeActionInfo", res)


@route("LifeActionBattleEnter")
def life_action_battle_enter(req: Request) -> Response:
    r = _req("LifeActionBattleEnter", req)
    res = life_dom.la_battle_enter(account_id_of(req), int(r.get("StageId") or 1), int(r.get("CharacterId") or 1))
    res.setdefault("BattleInfo", {})
    return reply(req, "LifeActionBattleEnter", res)


@route("LifeActionBattleEnd")
def life_action_battle_end(req: Request) -> Response:
    r = _req("LifeActionBattleEnd", req)
    res = life_dom.la_battle_settle(account_id_of(req), int(r.get("BattleId") or 0), aborted=False)
    res.setdefault("Settlement", {})
    return reply(req, "LifeActionBattleEnd", res)


@route("LifeActionAbortedReward")
def life_action_aborted_reward(req: Request) -> Response:
    r = _req("LifeActionAbortedReward", req)
    res = life_dom.la_battle_settle(account_id_of(req), int(r.get("BattleId") or 0), aborted=True)
    res.setdefault("Settlement", {})
    return reply(req, "LifeActionAbortedReward", res)


@route("LifeActionArtifactLock")
def life_action_artifact_lock(req: Request) -> Response:
    r = _req("LifeActionArtifactLock", req)
    res = life_dom.la_artifact_lock(account_id_of(req), int(r.get("ArtifactInstanceId") or 0), bool(r.get("IsLock", False)))
    res.setdefault("Artifact", {})
    return reply(req, "LifeActionArtifactLock", res)


@route("LifeActionArtifactUpgrade")
def life_action_artifact_upgrade(req: Request) -> Response:
    r = _req("LifeActionArtifactUpgrade", req)
    res = life_dom.la_artifact_upgrade(account_id_of(req), int(r.get("ArtifactInstanceId") or 0), int(r.get("Count") or 1))
    res.setdefault("Artifact", {})
    return reply(req, "LifeActionArtifactUpgrade", res)


@route("LifeActionArtifactEquip")
def life_action_artifact_equip(req: Request) -> Response:
    r = _req("LifeActionArtifactEquip", req)
    return reply(req, "LifeActionArtifactEquip", life_dom.la_artifact_equip(
        account_id_of(req), int(r.get("ArtifactInstanceId") or 0), int(r.get("CharacterId") or 1),
    ))


@route("LifeActionArtifactUnequip")
def life_action_artifact_unequip(req: Request) -> Response:
    r = _req("LifeActionArtifactUnequip", req)
    return reply(req, "LifeActionArtifactUnequip", life_dom.la_artifact_unequip(
        account_id_of(req), int(r.get("ArtifactInstanceId") or 0),
    ))


@route("LifeActionArtifactSwap")
def life_action_artifact_swap(req: Request) -> Response:
    r = _req("LifeActionArtifactSwap", req)
    return reply(req, "LifeActionArtifactSwap", life_dom.la_artifact_swap(
        account_id_of(req), list(r.get("ArtifactInstanceId") or []),
    ))


@route("LifeActionArtifactCombine")
def life_action_artifact_combine(req: Request) -> Response:
    r = _req("LifeActionArtifactCombine", req)
    return reply(req, "LifeActionArtifactCombine", life_dom.la_artifact_combine(
        account_id_of(req), list(r.get("ArtifactInstanceId") or []),
    ))


@route("LifeActionArtifactSplit")
def life_action_artifact_split(req: Request) -> Response:
    r = _req("LifeActionArtifactSplit", req)
    return reply(req, "LifeActionArtifactSplit", life_dom.la_artifact_split(
        account_id_of(req), list(r.get("ArtifactInstanceId") or []),
    ))


@route("LifeActionSkillUpgrade")
def life_action_skill_upgrade(req: Request) -> Response:
    r = _req("LifeActionSkillUpgrade", req)
    return reply(req, "LifeActionSkillUpgrade", life_dom.la_skill_upgrade(
        account_id_of(req), int(r.get("CharacterId") or 1), int(r.get("SkillGroupId") or 1),
    ))
