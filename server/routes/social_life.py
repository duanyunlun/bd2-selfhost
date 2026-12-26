# -*- coding: utf-8 -*-
"""Batch 3：格鲁菲餐厅 / 约会 / 好感度 / 我的小屋 / 形象与名片商店（薄路由层）。"""
from __future__ import annotations

from domain import economy as economy_dom
from domain import social_life as sl_dom
from protocol import parse_request
from routes import Request, Response, route

from ._util import account_id_of, key_of, parse_req_optional, reply


def _req(ep: str, req: Request) -> dict:
    return parse_req_optional(ep, req)


# ------------------------------------------------------------------ 格鲁菲餐厅（Cafeteria）
@route("CafeteriaInfo")
def cafeteria_info(req: Request) -> Response:
    return reply(req, "CafeteriaInfo", sl_dom.cafeteria_info(account_id_of(req)))


@route("CafeteriaLevelUp")
def cafeteria_level_up(req: Request) -> Response:
    res = sl_dom.cafeteria_level_up(account_id_of(req))
    res.setdefault("CumulativeRewardInfo", economy_dom.empty_bundle())
    return reply(req, "CafeteriaLevelUp", res)


@route("CafeteriaManageItemAdd")
def cafeteria_manage_item_add(req: Request) -> Response:
    aid = account_id_of(req)
    try:
        res = sl_dom.cafeteria_manage_item_add(aid)
    except ValueError as e:
        print(f"[CafeteriaManageItemAdd] 失败: {e}")
        st, _ = sl_dom._caf_state(aid)
        return reply(req, "CafeteriaManageItemAdd", {
            "NextManageId": int(st.get("ongoing_manage_id") or 0),
            "AddedFacilityInfo": {"FacilityId": 0},
            "AddedPartTimeManagerInfo": {"PartTimeManagerId": 0},
        }, error_type=1)
    res.setdefault("AddedFacilityInfo", {"FacilityId": 0})
    res.setdefault("AddedPartTimeManagerInfo", {"PartTimeManagerId": 0})
    return reply(req, "CafeteriaManageItemAdd", res)


@route("CafeteriaCumulativeReward")
def cafeteria_cumulative_reward(req: Request) -> Response:
    res = sl_dom.cafeteria_cumulative_reward(account_id_of(req))
    res.setdefault("CumulativeRewardInfo", economy_dom.empty_bundle())
    return reply(req, "CafeteriaCumulativeReward", res)


@route("CafeteriaEventNpcInteractionReward")
def cafeteria_event_npc_reward(req: Request) -> Response:
    r = _req("CafeteriaEventNpcInteractionReward", req)
    res = sl_dom.cafeteria_event_npc_reward(account_id_of(req), int(r.get("EventGroupId") or 1), int(r.get("EventId") or 1))
    res.setdefault("RewardInfo", economy_dom.empty_bundle())
    return reply(req, "CafeteriaEventNpcInteractionReward", res)


@route("CafeteriaRareNpcInteractionReward")
def cafeteria_rare_npc_reward(req: Request) -> Response:
    r = _req("CafeteriaRareNpcInteractionReward", req)
    res = sl_dom.cafeteria_rare_npc_reward(account_id_of(req), int(r.get("NpcId") or 0))
    res.setdefault("RewardInfo", economy_dom.empty_bundle())
    return reply(req, "CafeteriaRareNpcInteractionReward", res)


@route("CafeteriaIntroductionStoryReward")
def cafeteria_intro_reward(req: Request) -> Response:
    res = sl_dom.cafeteria_intro_reward(account_id_of(req))
    res.setdefault("RewardInfo", economy_dom.empty_bundle())
    return reply(req, "CafeteriaIntroductionStoryReward", res)


@route("CafeteriaRegularCostumeInteractionReward")
def cafeteria_regular_reward(req: Request) -> Response:
    r = _req("CafeteriaRegularCostumeInteractionReward", req)
    res = sl_dom.cafeteria_regular_interaction_reward(account_id_of(req), [int(r.get("CostumeId") or 0)])
    res.setdefault("RewardInfo", economy_dom.empty_bundle())
    return reply(req, "CafeteriaRegularCostumeInteractionReward", {
        "RewardInfo": res["RewardInfo"],
        "RegularCostumeInfo": res["RegularCostumeInfo"],
    })


@route("CafeteriaRegularCostumeInteractionAllReward")
def cafeteria_regular_all_reward(req: Request) -> Response:
    aid = account_id_of(req)
    st, _ = sl_dom._caf_state(aid)
    res = sl_dom.cafeteria_regular_interaction_reward(aid, list(st.get("daily_regular_costumes") or []))
    res.setdefault("RewardInfo", economy_dom.empty_bundle())
    return reply(req, "CafeteriaRegularCostumeInteractionAllReward", {
        "RewardedCostumeId": res["RewardedCostumeId"],
        "RewardInfo": res["RewardInfo"],
        "RegularCostumeInfo": res.get("RegularCostumeInfos") or [],
    })


@route("CafeteriaRegularCostumeNoteInfo")
def cafeteria_regular_note_info(req: Request) -> Response:
    return reply(req, "CafeteriaRegularCostumeNoteInfo", sl_dom.cafeteria_regular_note_info(account_id_of(req)))


@route("CafeteriaRegularCostumeNoteReward")
def cafeteria_regular_note_reward(req: Request) -> Response:
    r = _req("CafeteriaRegularCostumeNoteReward", req)
    res = sl_dom.cafeteria_regular_note_reward(account_id_of(req), int(r.get("CostumeId") or 0))
    return reply(req, "CafeteriaRegularCostumeNoteReward", {"RewardInfo": res.get("RewardInfo") or economy_dom.empty_bundle()})


@route("CafeteriaRegularCostumeNoteAllReward")
def cafeteria_regular_note_all_reward(req: Request) -> Response:
    res = sl_dom.cafeteria_regular_note_reward(account_id_of(req), None)
    res.setdefault("RewardInfo", economy_dom.empty_bundle())
    return reply(req, "CafeteriaRegularCostumeNoteAllReward", res)


@route("CafeteriaDailyConnectionCostumeRefresh")
def cafeteria_daily_connection_refresh(req: Request) -> Response:
    res = sl_dom.cafeteria_spawn_reset(account_id_of(req), connection_only=True)
    return reply(req, "CafeteriaDailyConnectionCostumeRefresh", {
        "DailyConnectionCostumeId": res["DailyConnectionCostumeId"],
        "CanGetPhoneNumber": res["CanGetPhoneNumber"],
    })


@route("CafeteriaSpawnReset")
def cafeteria_spawn_reset(req: Request) -> Response:
    return reply(req, "CafeteriaSpawnReset", sl_dom.cafeteria_spawn_reset(account_id_of(req), connection_only=False))


@route("CafeteriaRewardReceiptTimeUpdateUsingCheat")
def cafeteria_cheat_rewind(req: Request) -> Response:
    r = _req("CafeteriaRewardReceiptTimeUpdateUsingCheat", req)
    res = sl_dom.cafeteria_cheat_rewind_time(account_id_of(req), int(r.get("MinuteToMinus") or 60))
    return reply(req, "CafeteriaRewardReceiptTimeUpdateUsingCheat", res)


@route("CafeteriaSpawnResetCheat")
def cafeteria_cheat_spawn_reset(req: Request) -> Response:
    return reply(req, "CafeteriaSpawnResetCheat", sl_dom.cafeteria_cheat_spawn_reset(account_id_of(req)))


# ------------------------------------------------------------------ 约会（Dating）
@route("DatingInfo")
def dating_info(req: Request) -> Response:
    return reply(req, "DatingInfo", sl_dom.dating_info(account_id_of(req)))


@route("DatingApBuy")
def dating_ap_buy(req: Request) -> Response:
    r = _req("DatingApBuy", req)
    try:
        res = sl_dom.dating_ap_buy(account_id_of(req), int(r.get("BuyCount") or 1), r.get("UseItemInfo"))
    except ValueError as e:
        print(f"[DatingApBuy] 失败: {e}")
        return reply(req, "DatingApBuy", {"RewardInfoBundle": economy_dom.empty_bundle(), "DailyPurchaseCount": 0}, error_type=1)
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "DatingApBuy", res)


@route("DatingEpisodeClear")
def dating_episode_clear(req: Request) -> Response:
    r = _req("DatingEpisodeClear", req)
    res = sl_dom.dating_episode_clear(account_id_of(req), int(r.get("GroupId") or 1), int(r.get("Id") or 1))
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    res.setdefault("EpisodeInfo", {})
    return reply(req, "DatingEpisodeClear", res)


@route("DatingMessageUpdate")
def dating_message_update(req: Request) -> Response:
    r = _req("DatingMessageUpdate", req)
    res = sl_dom.dating_message_update(
        account_id_of(req), int(r.get("GroupId") or 1), int(r.get("Id") or 1), int(r.get("SelectTextId") or 0),
    )
    res.setdefault("EpisodeInfo", {})
    return reply(req, "DatingMessageUpdate", res)


@route("DatingMessageReward")
def dating_message_reward(req: Request) -> Response:
    r = _req("DatingMessageReward", req)
    res = sl_dom.dating_message_reward(account_id_of(req), int(r.get("GroupId") or 1), int(r.get("Id") or 1))
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "DatingMessageReward", res)


# ------------------------------------------------------------------ 好感度（Friendship）
@route("FriendshipInfo")
def friendship_info(req: Request) -> Response:
    return reply(req, "FriendshipInfo", sl_dom.friendship_info(account_id_of(req)))


@route("FriendshipGift")
def friendship_gift(req: Request) -> Response:
    r = _req("FriendshipGift", req)
    try:
        res = sl_dom.friendship_gift(account_id_of(req), int(r.get("CostumeId") or 0), list(r.get("ItemInfo") or []))
    except ValueError as e:
        print(f"[FriendshipGift] 失败: {e}")
        return reply(req, "FriendshipGift", {
            "RewardInfoBundle": economy_dom.empty_bundle(),
            "FriendshipInfo": {},
            "GainedExp": 0,
        }, error_type=1)
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    res.setdefault("FriendshipInfo", {})
    return reply(req, "FriendshipGift", res)


@route("FriendshipCounseling")
def friendship_counseling(req: Request) -> Response:
    r = _req("FriendshipCounseling", req)
    res = sl_dom.friendship_counseling(
        account_id_of(req),
        int(r.get("CostumeId") or 0),
        int(r.get("SessionId") or 1),
        int(r.get("SelectIndex") or 0),
        bool(r.get("IsQuick", False)),
    )
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    res.setdefault("FriendshipInfo", {})
    return reply(req, "FriendshipCounseling", res)


@route("FriendshipSpecialEpisodeInfo")
def friendship_special_episode_info(req: Request) -> Response:
    return reply(req, "FriendshipSpecialEpisodeInfo", sl_dom.friendship_special_episode_info(account_id_of(req)))


@route("FriendshipSpecialEpisodeClear")
def friendship_special_episode_clear(req: Request) -> Response:
    r = _req("FriendshipSpecialEpisodeClear", req)
    res = sl_dom.friendship_special_episode_clear(account_id_of(req), int(r.get("GroupId") or 0), int(r.get("Id") or 0))
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    res.setdefault("ClearInfo", {})
    return reply(req, "FriendshipSpecialEpisodeClear", res)


# ------------------------------------------------------------------ 我的小屋（MyRoom + 商店）
@route("MyRoomUserInfo")
def myroom_user_info(req: Request) -> Response:
    r = _req("MyRoomUserInfo", req)
    target_owner = int(r.get("TargetOwnerIndex") or 0)
    self_aid = account_id_of(req)
    target_aid = self_aid
    if target_owner > 0:
        from store.repos import account_repo
        target_acct = account_repo.get_account(target_owner)
        if target_acct is not None:
            target_aid = int(target_acct["id"])
    if target_aid == self_aid:
        from domain import mission_tracker
        mission_tracker.safe_record(self_aid, 34, 1)
    res = sl_dom.myroom_user_info(target_aid)
    res.setdefault("RoomInfo", {})
    return reply(req, "MyRoomUserInfo", res)


@route("MyRoomSave")
def myroom_save(req: Request) -> Response:
    r = _req("MyRoomSave", req)
    sl_dom.myroom_save(account_id_of(req), list(r.get("RoomInfo") or []))
    return reply(req, "MyRoomSave", {})


@route("MyRoomExpand")
def myroom_expand(req: Request) -> Response:
    r = _req("MyRoomExpand", req)
    try:
        res = sl_dom.myroom_expand(account_id_of(req), int(r.get("Id") or 0), r.get("UseItemInfo"))
    except ValueError as e:
        print(f"[MyRoomExpand] 失败: {e}")
        return reply(req, "MyRoomExpand", {"RewardInfoBundle": economy_dom.empty_bundle(), "MyRoom": {}}, error_type=1)
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    res.setdefault("MyRoom", {})
    return reply(req, "MyRoomExpand", res)


@route("MyRoomMove")
def myroom_move(req: Request) -> Response:
    r = _req("MyRoomMove", req)
    sl_dom.myroom_move(account_id_of(req), int(r.get("Id") or 0), int(r.get("TargetId") or 0))
    return reply(req, "MyRoomMove", {})


@route("MyRoomNameChange")
def myroom_name_change(req: Request) -> Response:
    r = _req("MyRoomNameChange", req)
    sl_dom.myroom_name_change(account_id_of(req), int(r.get("Id") or 0), str(r.get("Name") or ""))
    return reply(req, "MyRoomNameChange", {})


@route("MyRoomPrimaryChange")
def myroom_primary_change(req: Request) -> Response:
    r = _req("MyRoomPrimaryChange", req)
    sl_dom.myroom_primary_change(account_id_of(req), int(r.get("ChangeId") or 1))
    return reply(req, "MyRoomPrimaryChange", {})


@route("MyRoomHide")
def myroom_hide(req: Request) -> Response:
    r = _req("MyRoomHide", req)
    sl_dom.myroom_hide(account_id_of(req), int(r.get("Id") or 0), bool(r.get("IsHidden")))
    return reply(req, "MyRoomHide", {})


@route("MyRoomPresetInfo")
def myroom_preset_info(req: Request) -> Response:
    return reply(req, "MyRoomPresetInfo", sl_dom.myroom_preset_info(account_id_of(req)))


@route("MyRoomPresetSave")
def myroom_preset_save(req: Request) -> Response:
    r = _req("MyRoomPresetSave", req)
    sl_dom.myroom_preset_save(account_id_of(req), r.get("PresetInfo") or {}, is_user=False)
    return reply(req, "MyRoomPresetSave", {})


@route("MyRoomPresetDelete")
def myroom_preset_delete(req: Request) -> Response:
    r = _req("MyRoomPresetDelete", req)
    sl_dom.myroom_preset_delete(account_id_of(req), int(r.get("PresetType") or 1), int(r.get("Slot") or 0))
    return reply(req, "MyRoomPresetDelete", {})


@route("MyRoomPresetNameChange")
def myroom_preset_name_change(req: Request) -> Response:
    r = _req("MyRoomPresetNameChange", req)
    sl_dom.myroom_preset_name_change(
        account_id_of(req), int(r.get("PresetType") or 1), int(r.get("Slot") or 1), str(r.get("Name") or ""),
    )
    return reply(req, "MyRoomPresetNameChange", {})


@route("MyRoomShopInfo")
def myroom_shop_info(req: Request) -> Response:
    return reply(req, "MyRoomShopInfo", sl_dom.myroom_shop_info(account_id_of(req)))


@route("MyRoomShopBuy")
def myroom_shop_buy(req: Request) -> Response:
    r = _req("MyRoomShopBuy", req)
    try:
        res = sl_dom.myroom_shop_buy(account_id_of(req), [{
            "Id": int(r.get("Id") or 0),
            "ItemCount": int(r.get("ItemCount") or 1),
            "UseItemInfo": r.get("UseItemInfo"),
        }])
    except ValueError as e:
        print(f"[MyRoomShopBuy] 失败: {e}")
        return reply(req, "MyRoomShopBuy", {"RewardInfoBundle": economy_dom.empty_bundle()}, error_type=1)
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "MyRoomShopBuy", res)


@route("MyRoomShopMultiBuy")
def myroom_shop_multi_buy(req: Request) -> Response:
    r = _req("MyRoomShopMultiBuy", req)
    try:
        res = sl_dom.myroom_shop_buy(account_id_of(req), list(r.get("ItemInfo") or []))
    except ValueError as e:
        print(f"[MyRoomShopMultiBuy] 失败: {e}")
        return reply(req, "MyRoomShopMultiBuy", {"RewardInfoBundle": economy_dom.empty_bundle()}, error_type=1)
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "MyRoomShopMultiBuy", res)


# ------------------------------------------------------------------ 形象商店与名片商店（AvatarShop / IdCard）
@route("AvatarShopBuy")
def avatar_shop_buy(req: Request) -> Response:
    r = _req("AvatarShopBuy", req)
    try:
        res = sl_dom.avatar_shop_buy(account_id_of(req), list(r.get("AvatarShopBuyInfo") or []))
    except ValueError as e:
        print(f"[AvatarShopBuy] 失败: {e}")
        return reply(req, "AvatarShopBuy", {"RewardInfoBundle": economy_dom.empty_bundle()}, error_type=1)
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "AvatarShopBuy", res)


@route("AvatarMotionShopBuy")
def avatar_motion_shop_buy(req: Request) -> Response:
    r = _req("AvatarMotionShopBuy", req)
    try:
        res = sl_dom.avatar_motion_shop_buy(account_id_of(req), int(r.get("ShopId") or 0))
    except ValueError as e:
        print(f"[AvatarMotionShopBuy] 失败: {e}")
        return reply(req, "AvatarMotionShopBuy", {"RewardInfoBundle": economy_dom.empty_bundle()}, error_type=1)
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "AvatarMotionShopBuy", res)


@route("IdCardSave")
def idcard_save(req: Request) -> Response:
    r = _req("IdCardSave", req)
    sl_dom.idcard_save(account_id_of(req), r.get("IdCardInfo") or {})
    return reply(req, "IdCardSave", {})


@route("IdCardPresetDelete")
def idcard_preset_delete(req: Request) -> Response:
    r = _req("IdCardPresetDelete", req)
    sl_dom.idcard_preset_delete(account_id_of(req), int(r.get("Id") or 0))
    return reply(req, "IdCardPresetDelete", {})


@route("IdCardRecovery")
def idcard_recovery(req: Request) -> Response:
    res = sl_dom.idcard_recovery(account_id_of(req))
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    res.setdefault("IdCardInfo", {})
    return reply(req, "IdCardRecovery", res)


@route("IdCardShopInfo")
def idcard_shop_info(req: Request) -> Response:
    return reply(req, "IdCardShopInfo", sl_dom.idcard_shop_info(account_id_of(req)))


@route("IdCardShopBuy")
def idcard_shop_buy(req: Request) -> Response:
    r = _req("IdCardShopBuy", req)
    try:
        res = sl_dom.idcard_shop_buy(account_id_of(req), list(r.get("ItemInfo") or []))
    except ValueError as e:
        print(f"[IdCardShopBuy] 失败: {e}")
        return reply(req, "IdCardShopBuy", {"RewardInfoBundle": economy_dom.empty_bundle()}, error_type=1)
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "IdCardShopBuy", res)
