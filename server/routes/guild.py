# -*- coding: utf-8 -*-
"""公会与公会讨伐路由：23 个 Guild* + 15 个 GuildRaid*。"""
from __future__ import annotations

from domain import economy as economy_dom
from domain import guild as guild_dom
from domain import roster as roster_dom
from protocol import parse_request
from routes import Request, Response, route

from ._util import account_id_of, key_of, parse_req_optional, reply


def _req(ep: str, req: Request) -> dict:
    return parse_req_optional(ep, req)


# ------------------------------------------------------------------ 公会 (23)
@route("GuildInitInfo")
def guild_init_info(req: Request) -> Response:
    res = guild_dom.guild_init_info(account_id_of(req))
    res.setdefault("RaidPlayInfo", {})
    return reply(req, "GuildInitInfo", res)


@route("GuildCreate")
def guild_create(req: Request) -> Response:
    r = _req("GuildCreate", req)
    try:
        res = guild_dom.guild_create(
            account_id_of(req),
            str(r.get("Name") or ""),
            int(r.get("Icon") or 1),
            str(r.get("IconColor") or "#FFFFFF"),
            str(r.get("Message") or ""),
            int(r.get("JoinType") or 0),
        )
    except ValueError:
        return reply(req, "GuildCreate", {"GuildInfo": {}, "TopPercent": 100.0}, error_type=1)
    res.setdefault("GuildInfo", {})
    return reply(req, "GuildCreate", res)


@route("GuildInfo")
def guild_info(req: Request) -> Response:
    r = _req("GuildInfo", req)
    aid = account_id_of(req)
    from domain import mission_tracker
    mission_tracker.safe_record(aid, 41, 1)
    res = guild_dom.guild_info(aid, int(r.get("Id") or 0))
    res.setdefault("RaidPlayInfo", {})
    return reply(req, "GuildInfo", res)


@route("GuildInfoEdit")
def guild_info_edit(req: Request) -> Response:
    r = _req("GuildInfoEdit", req)
    try:
        guild_dom.guild_info_edit(account_id_of(req), int(r.get("Icon") or 0), str(r.get("IconColor") or ""), str(r.get("Message") or ""), int(r.get("JoinType") or 0))
    except ValueError:
        return reply(req, "GuildInfoEdit", {}, error_type=1)
    return reply(req, "GuildInfoEdit", {})


@route("GuildNameChange")
def guild_name_change(req: Request) -> Response:
    r = _req("GuildNameChange", req)
    try:
        guild_dom.guild_name_change(account_id_of(req), str(r.get("Name") or ""))
    except ValueError:
        return reply(req, "GuildNameChange", {}, error_type=1)
    return reply(req, "GuildNameChange", {})


@route("GuildRecommend")
def guild_recommend(req: Request) -> Response:
    r = _req("GuildRecommend", req)
    return reply(req, "GuildRecommend", guild_dom.guild_recommend(int(r.get("JoinType") or 0)))


@route("GuildSearch")
def guild_search(req: Request) -> Response:
    r = _req("GuildSearch", req)
    return reply(req, "GuildSearch", guild_dom.guild_search(str(r.get("Name") or "")))


@route("GuildJoin")
def guild_join(req: Request) -> Response:
    r = _req("GuildJoin", req)
    try:
        res = guild_dom.guild_join(account_id_of(req), int(r.get("Id") or 0))
    except ValueError:
        return reply(req, "GuildJoin", {"GuildInfo": {}, "MemberInfo": [], "BanTime": 0, "ResultType": 1, "TopPercent": 100.0}, error_type=1)
    res.setdefault("GuildInfo", {})
    return reply(req, "GuildJoin", res)


@route("GuildJoinSendInfo")
def guild_join_send_info(req: Request) -> Response:
    return reply(req, "GuildJoinSendInfo", guild_dom.guild_join_send_info(account_id_of(req)))


@route("GuildJoinSendCancel")
def guild_join_send_cancel(req: Request) -> Response:
    r = _req("GuildJoinSendCancel", req)
    guild_dom.guild_join_send_cancel(account_id_of(req), int(r.get("Id") or 0))
    return reply(req, "GuildJoinSendCancel", {})


@route("GuildAccept")
def guild_accept(req: Request) -> Response:
    r = _req("GuildAccept", req)
    try:
        guild_dom.guild_accept(account_id_of(req), int(r.get("OwnerIndex") or 0))
    except ValueError:
        return reply(req, "GuildAccept", {}, error_type=1)
    return reply(req, "GuildAccept", {})


@route("GuildJoinRefuse")
def guild_join_refuse(req: Request) -> Response:
    r = _req("GuildJoinRefuse", req)
    guild_dom.guild_join_refuse(account_id_of(req), int(r.get("OwnerIndex") or 0))
    return reply(req, "GuildJoinRefuse", {})


@route("GuildLeave")
def guild_leave(req: Request) -> Response:
    guild_dom.guild_leave(account_id_of(req))
    return reply(req, "GuildLeave", {})


@route("GuildMemberBan")
def guild_member_ban(req: Request) -> Response:
    r = _req("GuildMemberBan", req)
    try:
        guild_dom.guild_member_ban(account_id_of(req), int(r.get("OwnerIndex") or 0))
    except ValueError:
        return reply(req, "GuildMemberBan", {}, error_type=1)
    return reply(req, "GuildMemberBan", {})


@route("GuildMemberRoleEdit")
def guild_member_role_edit(req: Request) -> Response:
    r = _req("GuildMemberRoleEdit", req)
    try:
        res = guild_dom.guild_member_role_edit(account_id_of(req), int(r.get("OwnerIndex") or 0), int(r.get("Role") or 1))
    except ValueError:
        return reply(req, "GuildMemberRoleEdit", {"MemberInfo": []}, error_type=1)
    return reply(req, "GuildMemberRoleEdit", res)


@route("GuildDeleteCancel")
def guild_delete_cancel(req: Request) -> Response:
    guild_dom.guild_delete_cancel(account_id_of(req))
    return reply(req, "GuildDeleteCancel", {})


@route("GuildUpdateActionInfo")
def guild_update_action_info(req: Request) -> Response:
    r = _req("GuildUpdateActionInfo", req)
    guild_dom.guild_update_action_info(account_id_of(req), list(r.get("Type") or []))
    return reply(req, "GuildUpdateActionInfo", {})


@route("GuildSupporterAdd")
def guild_supporter_add(req: Request) -> Response:
    r = _req("GuildSupporterAdd", req)
    try:
        guild_dom.guild_supporter_add(account_id_of(req), int(r.get("SlotIndex") or 1), int(r.get("CharInvenIndex") or 0), int(r.get("CostumeInvenIndex") or 0))
    except ValueError:
        return reply(req, "GuildSupporterAdd", {}, error_type=1)
    return reply(req, "GuildSupporterAdd", {})


@route("GuildSupporterDelete")
def guild_supporter_delete(req: Request) -> Response:
    r = _req("GuildSupporterDelete", req)
    guild_dom.guild_supporter_delete(account_id_of(req), int(r.get("SlotIndex") or 1))
    return reply(req, "GuildSupporterDelete", {})


@route("GuildSupporterInfo")
def guild_supporter_info(req: Request) -> Response:
    r = _req("GuildSupporterInfo", req)
    res = guild_dom.guild_supporter_info(account_id_of(req), int(r.get("MemberOwnerIndex") or 0), int(r.get("SlotIndex") or 1))
    res.setdefault("SupporterInfo", {})
    return reply(req, "GuildSupporterInfo", res)


@route("GuildSupporterInfoList")
def guild_supporter_info_list(req: Request) -> Response:
    return reply(req, "GuildSupporterInfoList", guild_dom.guild_supporter_info_list(account_id_of(req)))


@route("GuildNoticeInfo")
def guild_notice_info(req: Request) -> Response:
    return reply(req, "GuildNoticeInfo", guild_dom.guild_notice_info(account_id_of(req)))


@route("GuildNoticeUpdate")
def guild_notice_update(req: Request) -> Response:
    r = _req("GuildNoticeUpdate", req)
    try:
        res = guild_dom.guild_notice_update(account_id_of(req), str(r.get("Notice") or ""))
    except ValueError:
        return reply(req, "GuildNoticeUpdate", {"Date": 0}, error_type=1)
    return reply(req, "GuildNoticeUpdate", res)


# ------------------------------------------------------------------ 公会讨伐 (15)
@route("GuildRaidMainInfo")
def guild_raid_main_info(req: Request) -> Response:
    return reply(req, "GuildRaidMainInfo", guild_dom.guild_raid_main_info(account_id_of(req)))


@route("GuildRaidBossBattleInfo")
def guild_raid_boss_battle_info(req: Request) -> Response:
    return reply(req, "GuildRaidBossBattleInfo", guild_dom.guild_raid_boss_battle_info(account_id_of(req)))


@route("GuildRaidBossBattleEnter")
def guild_raid_boss_battle_enter(req: Request) -> Response:
    r = _req("GuildRaidBossBattleEnter", req)
    return reply(req, "GuildRaidBossBattleEnter", guild_dom.guild_raid_boss_enter(account_id_of(req), int(r.get("BossLevel") or 1), practice=False))


@route("GuildRaidBossPracticeBattleEnter")
def guild_raid_boss_practice_enter(req: Request) -> Response:
    r = _req("GuildRaidBossPracticeBattleEnter", req)
    return reply(
        req,
        "GuildRaidBossPracticeBattleEnter",
        guild_dom.guild_raid_boss_enter(
            account_id_of(req),
            int(r.get("BossLevel") or 1),
            practice=True,
            supporter_deck=list(r.get("SupporterDeckInfo") or []),
        ),
    )


@route("GuildRaidBossQuickBattle")
def guild_raid_boss_quick_battle(req: Request) -> Response:
    res = guild_dom.guild_raid_boss_quick_battle(account_id_of(req))
    res.setdefault("RewardInfoBundle", {})
    return reply(req, "GuildRaidBossQuickBattle", res)


@route("GuildRaidBossBattleHistory")
def guild_raid_boss_battle_history(req: Request) -> Response:
    info = guild_dom.guild_raid_boss_battle_info(account_id_of(req))
    return reply(req, "GuildRaidBossBattleHistory", {"TodayHighestLevel": info["HighestLevel"], "TodayHighestScore": info["HighestScore"]})


@route("GuildRaidMemberPlayHistoryInfo")
def guild_raid_member_play_history(req: Request) -> Response:
    r = _req("GuildRaidMemberPlayHistoryInfo", req)
    return reply(req, "GuildRaidMemberPlayHistoryInfo", guild_dom.guild_raid_member_play_history(account_id_of(req), int(r.get("TargetOwnerIndex") or 0)))


@route("GuildRaidMemberRanking")
def guild_raid_member_ranking(req: Request) -> Response:
    res = guild_dom.guild_raid_member_ranking(account_id_of(req))
    res.setdefault("UserRankInfo", {})
    return reply(req, "GuildRaidMemberRanking", res)


@route("GuildRaidSeasonRanking")
def guild_raid_season_ranking(req: Request) -> Response:
    res = guild_dom.guild_raid_season_ranking(account_id_of(req))
    res.setdefault("UserRankInfo", {})
    return reply(req, "GuildRaidSeasonRanking", res)


@route("GuildRaidSeasonReward")
def guild_raid_season_reward(req: Request) -> Response:
    res = guild_dom.guild_raid_season_reward(account_id_of(req))
    res.setdefault("RewardInfoBundle", {})
    return reply(req, "GuildRaidSeasonReward", res)


@route("GuildRaidPresetSave")
def guild_raid_preset_save(req: Request) -> Response:
    r = _req("GuildRaidPresetSave", req)
    info = r.get("PresetInfo")
    if isinstance(info, dict):
        guild_dom.save_raid_preset(account_id_of(req), info)
    return reply(req, "GuildRaidPresetSave", {})


@route("GuildRaidPresetDelete")
def guild_raid_preset_delete(req: Request) -> Response:
    r = _req("GuildRaidPresetDelete", req)
    guild_dom.delete_raid_presets(account_id_of(req), [int(x) for x in (r.get("Slot") or [])])
    return reply(req, "GuildRaidPresetDelete", {})


@route("GuildRaidPresetInfoChange")
def guild_raid_preset_info_change(req: Request) -> Response:
    r = _req("GuildRaidPresetInfoChange", req)
    guild_dom.change_raid_preset_info(account_id_of(req), r)
    return reply(req, "GuildRaidPresetInfoChange", {})


@route("GuildRaidPresetSlotAdd")
def guild_raid_preset_slot_add(req: Request) -> Response:
    r = _req("GuildRaidPresetSlotAdd", req)
    economy_dom.expand_user_slot(account_id_of(req), "GuildRaidPresetSlot", int(r.get("AddCount") or 1), default_base=5)
    return reply(req, "GuildRaidPresetSlotAdd", {})


@route("GuildRaidPresetUse")
def guild_raid_preset_use(req: Request) -> Response:
    r = _req("GuildRaidPresetUse", req)
    return reply(req, "GuildRaidPresetUse", guild_dom.guild_raid_preset_use(account_id_of(req), int(r.get("Slot") or 1)))
