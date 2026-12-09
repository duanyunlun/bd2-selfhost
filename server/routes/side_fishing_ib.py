# -*- coding: utf-8 -*-
"""Category 2 独立玩法路由 A：钓鱼 (23) + 特殊地下城 (12)。"""
from __future__ import annotations

from domain import economy as economy_dom
from domain import side_fishing_ib as fib_dom
from protocol import parse_request
from routes import Request, Response, route

from ._util import account_id_of, key_of, reply


def _req(ep: str, req: Request) -> dict:
    try:
        return parse_request(ep, req.body, key_of(req))
    except Exception:
        return {}


# ------------------------------------------------------------------ 钓鱼系统 (23)
@route("FishingInfo")
def fishing_info(req: Request) -> Response:
    res = fib_dom.fishing_info(account_id_of(req))
    res.setdefault("FishInfo", {})
    return reply(req, "FishingInfo", res)


@route("FishingUserInfo")
def fishing_user_info(req: Request) -> Response:
    r = _req("FishingUserInfo", req)
    return reply(req, "FishingUserInfo", fib_dom.fishing_user_info(account_id_of(req), int(r.get("TargetOwnerIndex") or 0)))


@route("FishingVoyageStart")
def fishing_voyage_start(req: Request) -> Response:
    r = _req("FishingVoyageStart", req)
    return reply(req, "FishingVoyageStart", fib_dom.fishing_voyage_start(account_id_of(req), int(r.get("MapId") or 1)))


@route("FishingVoyageEnd")
def fishing_voyage_end(req: Request) -> Response:
    return reply(req, "FishingVoyageEnd", {})


@route("FishingMapBuy")
def fishing_map_buy(req: Request) -> Response:
    r = _req("FishingMapBuy", req)
    fib_dom.fishing_map_buy(account_id_of(req), int(r.get("MapId") or 1))
    return reply(req, "FishingMapBuy", {})


@route("FishingBoatSkinBuy")
def fishing_boat_skin_buy(req: Request) -> Response:
    r = _req("FishingBoatSkinBuy", req)
    fib_dom.fishing_boat_skin_buy(account_id_of(req), int(r.get("SkinId") or 1))
    return reply(req, "FishingBoatSkinBuy", {})


@route("FishingBoatSkinSet")
def fishing_boat_skin_set(req: Request) -> Response:
    r = _req("FishingBoatSkinSet", req)
    fib_dom.fishing_boat_skin_set(account_id_of(req), int(r.get("SkinId") or 1))
    return reply(req, "FishingBoatSkinSet", {})


@route("FishingRodSet")
def fishing_rod_set(req: Request) -> Response:
    r = _req("FishingRodSet", req)
    return reply(req, "FishingRodSet", fib_dom.fishing_rod_set(account_id_of(req), int(r.get("RodInvenIndex") or 1)))


@route("FishingCasting")
def fishing_casting(req: Request) -> Response:
    _ = _req("FishingCasting", req)
    return reply(req, "FishingCasting", {})


@route("FishingBaitUse")
def fishing_bait_use(req: Request) -> Response:
    r = _req("FishingBaitUse", req)
    fib_dom.fishing_bait_use(account_id_of(req), r.get("UseItemInfo"))
    return reply(req, "FishingBaitUse", {})


@route("FishingBiteStart")
def fishing_bite_start(req: Request) -> Response:
    res = fib_dom.fishing_bite_start(account_id_of(req))
    res.setdefault("FishInfo", {"Id": 1, "Size": 50})
    return reply(req, "FishingBiteStart", res)


@route("FishingBiteStartCheat")
def fishing_bite_start_cheat(req: Request) -> Response:
    r = _req("FishingBiteStartCheat", req)
    res = fib_dom.fishing_bite_start_cheat(account_id_of(req), int(r.get("FishId") or 0))
    res.setdefault("FishInfo", {"Id": 1, "Size": 100})
    return reply(req, "FishingBiteStartCheat", res)


@route("FishingBiteFishStaminaUpdate")
def fishing_bite_stamina_update(req: Request) -> Response:
    r = _req("FishingBiteFishStaminaUpdate", req)
    return reply(req, "FishingBiteFishStaminaUpdate", fib_dom.fishing_bite_stamina_update(account_id_of(req), int(r.get("Stamina") or 0)))


@route("FishingBiteEnd")
def fishing_bite_end(req: Request) -> Response:
    res = fib_dom.fishing_bite_settle(account_id_of(req), auto=False)
    res.setdefault("CollectionFishInfo", {})
    res.setdefault("RewardInfo", economy_dom.empty_bundle())
    return reply(req, "FishingBiteEnd", res)


@route("FishingFishAuto")
def fishing_fish_auto(req: Request) -> Response:
    res = fib_dom.fishing_bite_settle(account_id_of(req), auto=True)
    res.setdefault("CollectionFishInfo", {})
    res.setdefault("RewardInfo", economy_dom.empty_bundle())
    return reply(req, "FishingFishAuto", res)


@route("FishingCollectionInfo")
def fishing_collection_info(req: Request) -> Response:
    return reply(req, "FishingCollectionInfo", fib_dom.fishing_collection_info(account_id_of(req)))


@route("FishingFishLock")
def fishing_fish_lock(req: Request) -> Response:
    r = _req("FishingFishLock", req)
    fib_dom.fishing_fish_lock(account_id_of(req), list(r.get("FishLockInfo") or []))
    return reply(req, "FishingFishLock", {})


@route("FishingFishInvenSlotAdd")
def fishing_fish_inven_slot_add(req: Request) -> Response:
    r = _req("FishingFishInvenSlotAdd", req)
    return reply(req, "FishingFishInvenSlotAdd", fib_dom.fishing_inven_slot_add(account_id_of(req), int(r.get("AddSlot") or 10)))


@route("FishingTrapInfo")
def fishing_trap_info(req: Request) -> Response:
    return reply(req, "FishingTrapInfo", fib_dom.fishing_trap_info(account_id_of(req)))


@route("FishingTrapCumulativeReward")
def fishing_trap_cumulative_reward(req: Request) -> Response:
    _ = _req("FishingTrapCumulativeReward", req)
    res = fib_dom.fishing_trap_claim(account_id_of(req), upgrade_boat=False)
    res.setdefault("RewardInfo", economy_dom.empty_bundle())
    return reply(req, "FishingTrapCumulativeReward", res)


@route("FishingBoatUpgrade")
def fishing_boat_upgrade(req: Request) -> Response:
    _ = _req("FishingBoatUpgrade", req)
    res = fib_dom.fishing_trap_claim(account_id_of(req), upgrade_boat=True)
    res.setdefault("RewardInfo", economy_dom.empty_bundle())
    return reply(req, "FishingBoatUpgrade", res)


@route("FishingShopBuyInfo")
def fishing_shop_buy_info(req: Request) -> Response:
    return reply(req, "FishingShopBuyInfo", fib_dom.fishing_shop_buy_info(account_id_of(req)))


@route("FishingShopBuy")
def fishing_shop_buy(req: Request) -> Response:
    r = _req("FishingShopBuy", req)
    res = fib_dom.fishing_shop_buy(
        account_id_of(req), int(r.get("GroupId") or 1), int(r.get("Id") or 1), int(r.get("BuyCount") or 1),
    )
    res.setdefault("RewardInfo", economy_dom.empty_bundle())
    return reply(req, "FishingShopBuy", res)


@route("FishingShopSell")
def fishing_shop_sell(req: Request) -> Response:
    r = _req("FishingShopSell", req)
    res = fib_dom.fishing_shop_sell(account_id_of(req), list(r.get("SellItemInfo") or []))
    res.setdefault("RewardInfo", economy_dom.empty_bundle())
    return reply(req, "FishingShopSell", res)


# ------------------------------------------------------------------ 特殊地下城 IbDungeon (12)
@route("IbMainInfo")
def ib_main_info(req: Request) -> Response:
    return reply(req, "IbMainInfo", fib_dom.ib_main_info(account_id_of(req)))


@route("IbDungeonEnter")
def ib_dungeon_enter(req: Request) -> Response:
    r = _req("IbDungeonEnter", req)
    res = fib_dom.ib_dungeon_enter(account_id_of(req), int(r.get("DungeonId") or 1))
    res.setdefault("PlayInfo", {})
    return reply(req, "IbDungeonEnter", res)


@route("IbDungeonGiveUp")
def ib_dungeon_give_up(req: Request) -> Response:
    fib_dom.ib_dungeon_give_up(account_id_of(req))
    return reply(req, "IbDungeonGiveUp", {})


@route("IbStageStart")
def ib_stage_start(req: Request) -> Response:
    r = _req("IbStageStart", req)
    return reply(req, "IbStageStart", fib_dom.ib_stage_start(
        account_id_of(req), int(r.get("DungeonId") or 1), int(r.get("StageId") or 1),
    ))


@route("IbStageEnd")
def ib_stage_end(req: Request) -> Response:
    r = _req("IbStageEnd", req)
    res = fib_dom.ib_stage_end(account_id_of(req), int(r.get("BattleResult") or 1))
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "IbStageEnd", res)


@route("IbItemInfo")
def ib_item_info(req: Request) -> Response:
    return reply(req, "IbItemInfo", fib_dom.ib_item_info(account_id_of(req)))


@route("IbItemUpgrade")
def ib_item_upgrade(req: Request) -> Response:
    r = _req("IbItemUpgrade", req)
    res = fib_dom.ib_item_upgrade(account_id_of(req), int(r.get("InvenIndex") or 0), int(r.get("UpgradeCount") or 1))
    res.setdefault("ItemInfo", {})
    return reply(req, "IbItemUpgrade", res)


@route("IbItemSell")
def ib_item_sell(req: Request) -> Response:
    r = _req("IbItemSell", req)
    return reply(req, "IbItemSell", fib_dom.ib_item_sell(account_id_of(req), int(r.get("InvenIndex") or 0)))


@route("IbShopInfo")
def ib_shop_info(req: Request) -> Response:
    return reply(req, "IbShopInfo", fib_dom.ib_shop_info(account_id_of(req)))


@route("IbShopBuy")
def ib_shop_buy(req: Request) -> Response:
    r = _req("IbShopBuy", req)
    res = fib_dom.ib_shop_buy(account_id_of(req), int(r.get("Slot") or 1))
    res.setdefault("ItemInfo", {})
    return reply(req, "IbShopBuy", res)


@route("IbShopItemReserve")
def ib_shop_item_reserve(req: Request) -> Response:
    r = _req("IbShopItemReserve", req)
    fib_dom.ib_shop_reserve(account_id_of(req), int(r.get("Slot") or 1), bool(r.get("IsReserved", False)))
    return reply(req, "IbShopItemReserve", {})


@route("IbShopRefresh")
def ib_shop_refresh(req: Request) -> Response:
    return reply(req, "IbShopRefresh", fib_dom.ib_shop_refresh(account_id_of(req)))
