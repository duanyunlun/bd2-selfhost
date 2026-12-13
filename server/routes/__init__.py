# -*- coding: utf-8 -*-
"""路由注册表与请求/响应对象。"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Request:
    method: str
    path: str
    endpoint: str                     # 去掉前导 / 与 Request 后缀
    headers: dict
    body: bytes
    session_token: str | None = None
    user: dict | None = None
    ctx: object | None = None

    def header(self, name: str, default: str = "") -> str:
        for k, v in self.headers.items():
            if k.lower() == name.lower():
                return v
        return default


@dataclass
class Response:
    body: bytes
    headers: dict = field(default_factory=dict)
    status: int = 200


ROUTES: dict[str, object] = {}
ROUTE_META: dict[str, dict] = {}

# 虽以 *Info 结尾但首次访问可能执行懒建档/发奖写入的端点，必须纳入写事务保护
_WRITING_INFO_ENDPOINTS = {
    "PackInGameInfo",
    "ColosseumUserInfo",
    "GuildInitInfo",
    "PvpBattleUserInfo",
    "RoomChatReportAndBlockInfo",
    "FishingUserInfo",
    "LifeInfo",
    "AttendanceInfo",
    "Attendance",
    "CharInfo",
    "ItemInfo",
    "CostumeInfo",
    "DeckInfo",
    "PackInfo",
    "UserContentsInfo",
    "BattleEnter",
    "LoginUser",
    "JoinUser",
    "Batch",
    "BatchRequest",
}

_READONLY_EXACT = {
    "MaintenanceInfo",
    "ServerInfo",
    "ServerNowTime",
    "NoticeInfo",
    "NoticeDetailInfo",
    "StateCheckInfoJson",
    "BalanceVersionCheck",
    "UpdateAgeGate",
    "ScheduleInfo",
    "EventScheduleInfo",
    "EventHubInfo",
    "CashShopInfo",
    "ShopInfo",
    "ShopOpen",
    "GachaInfo",
    "GachaLog",
    "MissionInfo",
    "AchievementInfo",
    "MailInfo",
    "MailHistoryInfo",
    "PresetInfo",
    "GuildRaidPresetInfo",
    "QuestMaxClearInfo",
    "PackPreviewInfo",
    "TutorialInfo",
    "FieldDeckInfo",
    "EquipInfo",
    "RecipeInfo",
    "PassInfo",
    "PersonalInfo",
    "BattleStart",
    "PopularEquipInfo",
    "PopularCostumeInfo",
    "RecommendDeckInfo",
    "MiniGameRelayServerInfo",
    "FishingMultiRoomInfo",
    "FriendInfoList",
    "FriendReceiveList",
    "FriendSendList",
    "FriendRecommend",
    "FriendSearch",
    "TotalRanking",
    "CharVoteRanking",
    "CharVoteSeasonRanking",
    "EvilCastleRankingInfo",
    "EvilCastleStageRankingInfo",
    "EvilCastleRogueLikeRankInfo",
    "MonsterHuntRankInfo",
    "SkyWayScheduleInfo",
    "MonsterInfo",
    "HuntDispatchRewardPreview",
}


def route(*names: str, readonly: bool | None = None):
    def deco(fn):
        for n in names:
            ROUTES[n] = fn
            ROUTE_META[n] = {"readonly": readonly}
        return fn
    return deco


def is_readonly_endpoint(endpoint: str) -> bool:
    meta = ROUTE_META.get(endpoint)
    if meta is not None and meta.get("readonly") is not None:
        return bool(meta["readonly"])
    if endpoint in _WRITING_INFO_ENDPOINTS:
        return False
    if endpoint in _READONLY_EXACT:
        return True
    return False


def load_routes() -> dict:
    from . import (auth, batch, char, costume, item, equip, deck, gacha, mail, mission,
                   attendance, user, preset, schedule, achievement, pack, shop,
                   passinfo, tutorial, partner, battle, fielddeck, packgame, packcontent,
                   mastertitle, craft, events_daily, endgame, social_life, social_multiplayer, guild, pvp_arena, singleplayer_qol, side_fishing_ib, side_life, side_minigames, crud_declarative)  # noqa: F401
    crud_declarative.register_declarative_routes()
    return ROUTES
