# -*- coding: utf-8 -*-
"""联机社交与排行路由：Friend*(10)、Supporter*(7)、MyRoomSearch*(3)、排行榜/投票/社区(18)、聊天/联机房间HTTP(8)。"""
from __future__ import annotations

import json

from domain import social_multiplayer as mp_dom
from protocol import parse_request
from routes import Request, Response, route
from store.repos import account_repo

from ._util import account_id_of, key_of, reply


def _req(ep: str, req: Request) -> dict:
    try:
        return parse_request(ep, req.body, key_of(req))
    except Exception:
        return {}


# ------------------------------------------------------------------ 好友 (10)
@route("FriendInfoList")
def friend_info_list(req: Request) -> Response:
    r = _req("FriendInfoList", req)
    return reply(req, "FriendInfoList", mp_dom.friend_info_list(account_id_of(req), bool(r.get("All", True))))


@route("FriendReceiveList")
def friend_receive_list(req: Request) -> Response:
    return reply(req, "FriendReceiveList", mp_dom.friend_receive_list(account_id_of(req)))


@route("FriendSendList")
def friend_send_list(req: Request) -> Response:
    return reply(req, "FriendSendList", mp_dom.friend_send_list(account_id_of(req)))


@route("FriendRecommend")
def friend_recommend(req: Request) -> Response:
    return reply(req, "FriendRecommend", mp_dom.friend_recommend(account_id_of(req)))


@route("FriendSearch")
def friend_search(req: Request) -> Response:
    r = _req("FriendSearch", req)
    res = mp_dom.friend_search(int(r.get("OwnerIndex") or 0))
    res.setdefault("FriendInfo", mp_dom.build_friend_db_info(0))
    return reply(req, "FriendSearch", res)


@route("FriendSend")
def friend_send(req: Request) -> Response:
    r = _req("FriendSend", req)
    try:
        mp_dom.friend_send(account_id_of(req), int(r.get("OwnerIndex") or 0))
    except ValueError:
        return reply(req, "FriendSend", {}, error_type=1)
    return reply(req, "FriendSend", {})


@route("FriendAccept")
def friend_accept(req: Request) -> Response:
    r = _req("FriendAccept", req)
    try:
        res = mp_dom.friend_accept(account_id_of(req), int(r.get("OwnerIndex") or 0))
    except ValueError:
        return reply(req, "FriendAccept", {"FriendInfo": mp_dom.build_friend_db_info(0)}, error_type=1)
    return reply(req, "FriendAccept", res)


@route("FriendRefuse")
def friend_refuse(req: Request) -> Response:
    r = _req("FriendRefuse", req)
    mp_dom.friend_refuse(account_id_of(req), int(r.get("OwnerIndex") or 0))
    return reply(req, "FriendRefuse", {})


@route("FriendRemove")
def friend_remove(req: Request) -> Response:
    r = _req("FriendRemove", req)
    mp_dom.friend_remove(account_id_of(req), int(r.get("OwnerIndex") or 0))
    return reply(req, "FriendRemove", {})


@route("FriendSendRemove")
def friend_send_remove(req: Request) -> Response:
    r = _req("FriendSendRemove", req)
    mp_dom.friend_send_remove(account_id_of(req), int(r.get("OwnerIndex") or 0))
    return reply(req, "FriendSendRemove", {})


# ------------------------------------------------------------------ 助战 (7)
@route("SupporterBattleInfo")
def supporter_battle_info(req: Request) -> Response:
    r = _req("SupporterBattleInfo", req)
    return reply(req, "SupporterBattleInfo", mp_dom.supporter_battle_info(account_id_of(req), int(r.get("BattleMode") or 0)))


@route("SupporterBorrow")
def supporter_borrow(req: Request) -> Response:
    r = _req("SupporterBorrow", req)
    try:
        res = mp_dom.supporter_borrow(account_id_of(req), int(r.get("SupporterOwnerIndex") or 0), int(r.get("SupporterSlotIndex") or 1))
    except ValueError:
        return reply(req, "SupporterBorrow", {
            "SupporterInfo": {},
            "CanRequestFriend": False,
            "SupporterCharInfo": mp_dom.build_supporter_battle_char(account_id_of(req), 0, 0),
        }, error_type=1)
    return reply(req, "SupporterBorrow", res)


@route("SupporterDetail")
def supporter_detail(req: Request) -> Response:
    r = _req("SupporterDetail", req)
    res = mp_dom.supporter_detail(int(r.get("TargetOwnerIndex") or 0), int(r.get("SlotIndex") or 1))
    res.setdefault("SupporterInfo", {})
    return reply(req, "SupporterDetail", res)


@route("SupporterRegister")
def supporter_register(req: Request) -> Response:
    r = _req("SupporterRegister", req)
    try:
        res = mp_dom.supporter_register(
            account_id_of(req),
            int(r.get("SlotIndex") or 1),
            int(r.get("CharInvenIndex") or 0),
            int(r.get("CostumeInvenIndex") or 0),
            int(r.get("Power") or 0),
        )
    except ValueError:
        return reply(req, "SupporterRegister", {"SupporterSlot": {}}, error_type=1)
    return reply(req, "SupporterRegister", res)


@route("SupporterRemove")
def supporter_remove(req: Request) -> Response:
    r = _req("SupporterRemove", req)
    mp_dom.supporter_remove(account_id_of(req), int(r.get("SlotIndex") or 1))
    return reply(req, "SupporterRemove", {})


@route("SupporterReward")
def supporter_reward(req: Request) -> Response:
    r = _req("SupporterReward", req)
    res = mp_dom.supporter_reward(account_id_of(req), list(r.get("Id") or []))
    res.setdefault("RewardBundle", {})
    return reply(req, "SupporterReward", res)


@route("SupporterInfo")
def supporter_info(req: Request) -> Response:
    return reply(req, "SupporterInfo", mp_dom.supporter_info(account_id_of(req)))


@route("SupporterStatus")
def supporter_status(req: Request) -> Response:
    return reply(req, "SupporterStatus", mp_dom.supporter_status(account_id_of(req)))


# ------------------------------------------------------------------ 我的小屋串门搜索 (3)
@route("MyRoomSearchFriend")
def myroom_search_friend(req: Request) -> Response:
    return reply(req, "MyRoomSearchFriend", mp_dom.myroom_search_friend(account_id_of(req)))


@route("MyRoomSearchGuild")
def myroom_search_guild(req: Request) -> Response:
    return reply(req, "MyRoomSearchGuild", mp_dom.myroom_search_guild(account_id_of(req)))


@route("MyRoomSearchRecommend")
def myroom_search_recommend(req: Request) -> Response:
    r = _req("MyRoomSearchRecommend", req)
    return reply(req, "MyRoomSearchRecommend", mp_dom.myroom_search_recommend(account_id_of(req), int(r.get("Type") or 0)))


# ------------------------------------------------------------------ 排行榜 / 投票 / 推荐 / 社区 (18)
@route("TotalRanking")
def total_ranking(req: Request) -> Response:
    return reply(req, "TotalRanking", mp_dom.total_ranking())


@route("EvilCastleRankingInfo")
def evil_castle_ranking_info(req: Request) -> Response:
    r = _req("EvilCastleRankingInfo", req)
    res = mp_dom.evil_castle_ranking_info(account_id_of(req), int(r.get("PackId") or 1), int(r.get("Season") or 1), int(r.get("StageIndex") or 1))
    res.setdefault("MyRankingInfo", {})
    return reply(req, "EvilCastleRankingInfo", res)


@route("EvilCastleStageRankingInfo")
def evil_castle_stage_ranking_info(req: Request) -> Response:
    r = _req("EvilCastleStageRankingInfo", req)
    return reply(req, "EvilCastleStageRankingInfo", mp_dom.evil_castle_stage_ranking_info(account_id_of(req), int(r.get("PackId") or 1), int(r.get("Season") or 1), int(r.get("StageIndex") or 1)))


@route("EvilCastleRogueLikeRankInfo")
def evil_castle_roguelike_rank_info(req: Request) -> Response:
    return reply(req, "EvilCastleRogueLikeRankInfo", mp_dom.evil_castle_roguelike_rank_info(account_id_of(req)))


@route("MonsterHuntRankInfo")
def monster_hunt_rank_info(req: Request) -> Response:
    return reply(req, "MonsterHuntRankInfo", mp_dom.monster_hunt_rank_info(account_id_of(req)))


@route("CharVoteInfo")
def char_vote_info(req: Request) -> Response:
    return reply(req, "CharVoteInfo", mp_dom.char_vote_info(account_id_of(req)))


@route("CharVoteSave")
def char_vote_save(req: Request) -> Response:
    r = _req("CharVoteSave", req)
    res = mp_dom.char_vote_save(account_id_of(req), int(r.get("CandidateId") or 1), int(r.get("VoteCount") or 1))
    res.setdefault("RewardInfoBundle", {})
    return reply(req, "CharVoteSave", res)


@route("CharVoteFavoriteAdd")
def char_vote_favorite_add(req: Request) -> Response:
    r = _req("CharVoteFavoriteAdd", req)
    mp_dom.char_vote_favorite(account_id_of(req), int(r.get("CandidateId") or 1), True)
    return reply(req, "CharVoteFavoriteAdd", {})


@route("CharVoteFavoriteDelete")
def char_vote_favorite_delete(req: Request) -> Response:
    r = _req("CharVoteFavoriteDelete", req)
    mp_dom.char_vote_favorite(account_id_of(req), int(r.get("CandidateId") or 1), False)
    return reply(req, "CharVoteFavoriteDelete", {})


@route("CharVoteRanking")
def char_vote_ranking(req: Request) -> Response:
    return reply(req, "CharVoteRanking", mp_dom.char_vote_ranking())


@route("CharVoteSeasonRanking")
def char_vote_season_ranking(req: Request) -> Response:
    return reply(req, "CharVoteSeasonRanking", mp_dom.char_vote_season_ranking())


@route("CharVoteTotalRanking")
def char_vote_total_ranking(req: Request) -> Response:
    res = mp_dom.char_vote_ranking()
    return reply(req, "CharVoteTotalRanking", {"EventId": res["EventId"], "RankingInfo": res["RankingInfo"]})


@route("PopularCostumeInfo")
def popular_costume_info(req: Request) -> Response:
    return reply(req, "PopularCostumeInfo", mp_dom.popular_costume_info(account_id_of(req)))


@route("PopularEquipInfo")
def popular_equip_info(req: Request) -> Response:
    r = _req("PopularEquipInfo", req)
    return reply(req, "PopularEquipInfo", mp_dom.popular_equip_info(int(r.get("UniqueCharId") or 0)))


@route("RecommendDeckInfo")
def recommend_deck_info(req: Request) -> Response:
    r = _req("RecommendDeckInfo", req)
    _ = int(r.get("PackId") or 0)
    return reply(req, "RecommendDeckInfo", mp_dom.recommend_deck_info())


@route("RecommendDeckUserOptionSave")
def recommend_deck_user_option_save(req: Request) -> Response:
    r = _req("RecommendDeckUserOptionSave", req)
    account_repo.set_flag(account_id_of(req), "recommend_deck_opt", json.dumps(r.get("OptionInfo") or {}))
    return reply(req, "RecommendDeckUserOptionSave", {})


@route("CommunityRewardInfo")
def community_reward_info(req: Request) -> Response:
    return reply(req, "CommunityRewardInfo", mp_dom.community_reward_info(account_id_of(req)))


@route("CommunityReward")
def community_reward(req: Request) -> Response:
    r = _req("CommunityReward", req)
    res = mp_dom.community_reward_claim(account_id_of(req), int(r.get("Type") or 1), int(r.get("SubType") or 1))
    res.setdefault("RewardInfoBundle", {})
    return reply(req, "CommunityReward", res)


# ------------------------------------------------------------------ 聊天设置 / 举报屏蔽 / 联机中继信息 (8)
@route("ChatSettingUpdate")
def chat_setting_update(req: Request) -> Response:
    r = _req("ChatSettingUpdate", req)
    mp_dom.chat_setting_update(
        account_id_of(req),
        int(r.get("AutoTranslateFlag") or 0),
        int(r.get("GlobalChatFlag") or 0),
        int(r.get("VisualFlag") or 0),
    )
    return reply(req, "ChatSettingUpdate", {})


@route("RoomChatBlockAdd")
def room_chat_block_add(req: Request) -> Response:
    r = _req("RoomChatBlockAdd", req)
    mp_dom.room_chat_block_add(account_id_of(req), int(r.get("TargetOwnerIndex") or 0))
    return reply(req, "RoomChatBlockAdd", {})


@route("RoomChatBlockRemove")
def room_chat_block_remove(req: Request) -> Response:
    r = _req("RoomChatBlockRemove", req)
    mp_dom.room_chat_block_remove(account_id_of(req), int(r.get("TargetOwnerIndex") or 0))
    return reply(req, "RoomChatBlockRemove", {})


@route("RoomChatReport")
def room_chat_report(req: Request) -> Response:
    r = _req("RoomChatReport", req)
    mp_dom.room_chat_report(
        account_id_of(req),
        int(r.get("TargetOwnerIndex") or 0),
        int(r.get("ReportId") or 0),
        str(r.get("Text") or ""),
        str(r.get("Reason") or ""),
        int(r.get("ChatTime") or 0),
    )
    return reply(req, "RoomChatReport", {})


@route("RoomChatReportAndBlockInfo")
def room_chat_report_and_block_info(req: Request) -> Response:
    res = mp_dom.room_chat_report_and_block_info(account_id_of(req))
    res.setdefault("PenaltyInfo", {"StartTime": 0, "EndTime": 0, "ReportId": 0})
    res.setdefault("ReportUserInfo", {"ReportCount": 0, "ReportCountResetTime": 0})
    return reply(req, "RoomChatReportAndBlockInfo", res)


@route("MiniGameRelayServerInfo")
def minigame_relay_server_info(req: Request) -> Response:
    return reply(req, "MiniGameRelayServerInfo", mp_dom.minigame_relay_server_info())


@route("MiniGameDefenseMatching")
def minigame_defense_matching(req: Request) -> Response:
    _ = _req("MiniGameDefenseMatching", req)
    return reply(req, "MiniGameDefenseMatching", {})


@route("ClientCustomLog")
def client_custom_log(req: Request) -> Response:
    from domain import cheats as cheats_dom
    r = _req("ClientCustomLog", req)
    cheats_dom.record_client_custom_log(account_id_of(req), str(r.get("LogData") or ""), source="client")
    return reply(req, "ClientCustomLog", {})


@route("FishingMultiRoomInfo")
def fishing_multi_room_info(req: Request) -> Response:
    return reply(req, "FishingMultiRoomInfo", mp_dom.fishing_multi_room_info())
