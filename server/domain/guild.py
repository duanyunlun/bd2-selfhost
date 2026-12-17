# -*- coding: utf-8 -*-
"""公会与公会讨伐（Guild & GuildRaid）领域服务。"""
from __future__ import annotations

import base64
import json
import time

import gamedata
import protocol
from domain import clock, economy
from domain import roster as roster_dom
from domain import social_multiplayer as mp_dom
from store import repo
from store.repos import account_repo, economy_repo, multiplayer_repo, roster_repo
from store.uow import UnitOfWork


def _now_ms() -> int:
    return clock.now_ms()


def _today_str() -> str:
    return clock.daily_key()


def _guild_db_info(g: dict) -> dict:
    members = multiplayer_repo.list_guild_members(int(g["id"]))
    return {
        "GuildBaseInfo": {
            "Id": int(g["id"]),
            "Name": str(g.get("name") or ""),
            "Icon": int(g.get("icon") or 1),
            "IconColor": str(g.get("icon_color") or "#FFFFFF"),
            "Grade": int(g.get("level") or 1),
        },
        "JoinType": int(g.get("join_type") or 0),
        "Message": str(g.get("message") or ""),
        "UpdateDate": int(g.get("updated_at") or _now_ms()),
        "Date": int(g.get("created_at") or _now_ms()),
        "MemberCount": len(members),
        "DeleteRemainingTime": int(g.get("delete_time") or 0),
        "NoticeUpdateDate": int(g.get("updated_at") or _now_ms()),
    }


def _user_base_db_info(account_id: int, dt: int = 0) -> dict:
    acct = account_repo.get_account_by_id(account_id) or {}
    prof = account_repo.get_profile(account_id)
    return {
        "OwnerIndex": int(acct.get("owner_index") or 0),
        "PortraitCostumeId": int(prof.get("portrait_costume_id") or 64701),
        "PortraitCostumeDesignId": int(prof.get("portrait_costume_design_id") or 0),
        "UserId": str(acct.get("user_id") or f"Player_{acct.get('owner_index') or 0}"),
        "TitleId": int(prof.get("title_id") or 0),
        "Date": int(dt or _now_ms()),
    }


def _guild_member_db_info(guild_id: int, m: dict) -> dict:
    aid = int(m["account_id"])
    acct = account_repo.get_account_by_id(aid) or {}
    prof = account_repo.get_profile(aid)
    sup_costumes = []
    for gs in multiplayer_repo.list_guild_supporters(guild_id, aid):
        c = roster_repo.get_costume(aid, int(gs["costume_inven_index"]))
        if c:
            sup_costumes.append({"Id": int(c.get("Id") or 0), "Level": int(c.get("Level") or 0), "DesignId": int(c.get("DesignId") or 0)})
    return {
        "Id": int(guild_id),
        "OwnerIndex": int(acct.get("owner_index") or 0),
        "UserId": str(acct.get("user_id") or ""),
        "TitleId": int(prof.get("title_id") or 0),
        "PortraitCostumeId": int(prof.get("portrait_costume_id") or 64701),
        "PortraitCostumeDesignId": int(prof.get("portrait_costume_design_id") or 0),
        "Role": int(m.get("role") or 1),
        "Point": int(m.get("raid_score") or 0),
        "SupporterInfo": sup_costumes,
        "LastLoginDate": int(acct.get("last_login") or _now_ms()),
        "UpdateDate": int(m.get("action_time") or _now_ms()),
        "Date": int(m.get("joined_at") or _now_ms()),
    }


def _raid_play_info(guild_id: int | None, account_id: int) -> dict:
    if not guild_id:
        return {"BossScore": 0, "TotalScore": 0, "TopPercent": 100.0, "IsPlayRaidToday": False, "BattleMode": 0, "Rank": 0}
    rs = multiplayer_repo.get_guild_raid_state(guild_id, season=1)
    logs = multiplayer_repo.list_guild_raid_logs(guild_id, season=1, account_id=account_id, limit=10)
    today_play = any(time.strftime("%Y-%m-%d", time.localtime(int(l["created_at"]) / 1000.0)) == _today_str() for l in logs)
    best_score = max([int(l["score"]) for l in logs] or [0])
    return {
        "BossScore": best_score,
        "TotalScore": int(rs.get("total_score") or 0),
        "TopPercent": 1.0 if int(rs.get("total_score") or 0) > 0 else 100.0,
        "IsPlayRaidToday": today_play,
        "BattleMode": 0,
        "Rank": 1 if int(rs.get("total_score") or 0) > 0 else 0,
    }


def _action_info_for_user(account_id: int) -> list[dict]:
    g, m = multiplayer_repo.get_member_guild(account_id)
    if g is None or m is None:
        return []
    return [{
        "Type": 1,
        "Time": int(m.get("joined_at") or _now_ms()),
        "GuildId": int(g["id"]),
        "GuildName": str(g.get("name") or ""),
        "IsNotify": False,
        "Role": int(m.get("role") or 1),
    }]


# ------------------------------------------------------------------ Guild (21+2)
def guild_init_info(account_id: int) -> dict:
    g, m = multiplayer_repo.get_member_guild(account_id)
    join_recv = []
    if g is not None and m is not None and int(m.get("role") or 1) >= 2:
        join_recv = [_user_base_db_info(int(r["account_id"]), int(r["created_at"])) for r in multiplayer_repo.list_guild_join_requests_by_guild(int(g["id"]))]
    return {
        "JoinRecvInfo": join_recv,
        "ActionInfo": _action_info_for_user(account_id),
        "IsReward": False,
        "RaidPlayInfo": _raid_play_info(int(g["id"]) if g else None, account_id),
    }


def guild_create(account_id: int, name: str, icon: int, icon_color: str, message: str, join_type: int) -> dict:
    clean_name = str(name or "").strip() or f"Guild_{account_id}"
    cur_g, _ = multiplayer_repo.get_member_guild(account_id)
    if cur_g is not None:
        raise ValueError("已经加入了一个公会，请先退出后再创建")
    if multiplayer_repo.get_guild_by_name(clean_name) is not None:
        raise ValueError(f"公会名已存在: {clean_name}")
    g = multiplayer_repo.create_guild(clean_name, icon, icon_color, message, join_type, account_id)
    return {"GuildInfo": _guild_db_info(g), "TopPercent": 100.0}


def guild_info(account_id: int, guild_id: int = 0) -> dict:
    if guild_id:
        g = multiplayer_repo.get_guild(int(guild_id))
        _, my_m = multiplayer_repo.get_member_guild(account_id)
        is_member = (g is not None and my_m is not None and int(my_m["guild_id"]) == int(g["id"]))
        m = my_m if is_member else None
    else:
        g, m = multiplayer_repo.get_member_guild(account_id)
    if g is None:
        return {
            "GuildInfo": protocol.fill_defaults("GuildDBInfo"),
            "MemberInfo": [],
            "JoinRecvInfo": [],
            "ActionInfo": [],
            "IsAttendance": False,
            "RaidPlayInfo": _raid_play_info(None, account_id),
            "BanTime": 0,
        }
    gid = int(g["id"])
    members = [_guild_member_db_info(gid, row) for row in multiplayer_repo.list_guild_members(gid)]
    join_recv = []
    if m is not None and int(m.get("role") or 1) >= 2:
        join_recv = [_user_base_db_info(int(r["account_id"]), int(r["created_at"])) for r in multiplayer_repo.list_guild_join_requests_by_guild(gid)]
    is_att = bool(m and str(m.get("attendance_date") or "") == _today_str())
    return {
        "GuildInfo": _guild_db_info(g),
        "MemberInfo": members,
        "JoinRecvInfo": join_recv,
        "ActionInfo": _action_info_for_user(account_id),
        "IsAttendance": is_att,
        "RaidPlayInfo": _raid_play_info(gid, account_id),
        "BanTime": 0,
    }


def guild_info_edit(account_id: int, icon: int, icon_color: str, message: str, join_type: int) -> None:
    g, m = multiplayer_repo.get_member_guild(account_id)
    if g is None or m is None or int(m.get("role") or 1) < 2:
        raise ValueError("只有会长或副会长可以修改公会信息")
    multiplayer_repo.update_guild_fields(
        int(g["id"]),
        icon=int(icon or g.get("icon") or 1),
        icon_color=str(icon_color or g.get("icon_color") or "#FFFFFF"),
        message=str(message or ""),
        join_type=int(join_type or 0),
    )


def guild_name_change(account_id: int, name: str) -> None:
    g, m = multiplayer_repo.get_member_guild(account_id)
    if g is None or m is None or int(m.get("role") or 1) < 3:
        raise ValueError("只有会长可以修改公会名称")
    clean = str(name or "").strip()
    if not clean:
        raise ValueError("公会名称不能为空")
    other = multiplayer_repo.get_guild_by_name(clean)
    if other and int(other["id"]) != int(g["id"]):
        raise ValueError("公会名称已被占用")
    multiplayer_repo.update_guild_fields(int(g["id"]), name=clean)


def guild_recommend(join_type: int = 0) -> dict:
    guilds = multiplayer_repo.list_guilds(30)
    if join_type:
        filtered = [g for g in guilds if int(g.get("join_type") or 0) == int(join_type)]
        if filtered:
            guilds = filtered
    return {"GuildInfo": [_guild_db_info(g) for g in guilds]}


def guild_search(name: str) -> dict:
    return {"GuildInfo": [_guild_db_info(g) for g in multiplayer_repo.list_guilds(30, keyword=str(name or "").strip())]}


def guild_join(account_id: int, guild_id: int) -> dict:
    cur_g, _ = multiplayer_repo.get_member_guild(account_id)
    if cur_g is not None:
        raise ValueError("已在其它公会中")
    g = multiplayer_repo.get_guild(int(guild_id or 0))
    if g is None:
        raise ValueError("目标公会不存在")
    gid = int(g["id"])
    # JoinType: 0=自由加入, 1=需审批
    if int(g.get("join_type") or 0) == 1:
        multiplayer_repo.add_guild_join_request(gid, account_id)
        return {
            "GuildInfo": _guild_db_info(g),
            "MemberInfo": [],
            "BanTime": 0,
            "ResultType": 1,
            "TopPercent": 100.0,
        }
    multiplayer_repo.add_guild_member(gid, account_id, role=1)
    members = [_guild_member_db_info(gid, row) for row in multiplayer_repo.list_guild_members(gid)]
    return {
        "GuildInfo": _guild_db_info(g),
        "MemberInfo": members,
        "BanTime": 0,
        "ResultType": 0,
        "TopPercent": 100.0,
    }


def guild_join_send_info(account_id: int) -> dict:
    reqs = multiplayer_repo.list_guild_join_requests_by_user(account_id)
    guilds = []
    for r in reqs:
        g = multiplayer_repo.get_guild(int(r["guild_id"]))
        if g:
            guilds.append(_guild_db_info(g))
    return {"JoinSendInfo": guilds, "ActionInfo": _action_info_for_user(account_id)}


def guild_join_send_cancel(account_id: int, guild_id: int) -> None:
    multiplayer_repo.remove_guild_join_request(int(guild_id or 0), account_id)


def guild_accept(account_id: int, target_owner_index: int) -> None:
    with UnitOfWork(account_id):
        g, m = multiplayer_repo.get_member_guild(account_id)
        if g is None or m is None or int(m.get("role") or 1) < 2:
            raise ValueError("无审批权限")
        gid = int(g["id"])
        target = account_repo.get_account(int(target_owner_index or 0))
        if target is None:
            raise ValueError("申请者不存在")
        tid = int(target["id"])
        req_aids = {
            int(r["account_id"])
            for r in multiplayer_repo.list_guild_join_requests_by_guild(gid)
        }
        if tid not in req_aids:
            raise ValueError("该玩家未向本公会提交入盟申请")
        tg, _tm = multiplayer_repo.get_member_guild(tid)
        if tg is not None:
            raise ValueError("该玩家已加入其他公会")
        multiplayer_repo.remove_guild_join_request(gid, tid)
        multiplayer_repo.add_guild_member(gid, tid, role=1)


def guild_join_refuse(account_id: int, target_owner_index: int) -> None:
    g, m = multiplayer_repo.get_member_guild(account_id)
    if g is None or m is None or int(m.get("role") or 1) < 2:
        return
    target = account_repo.get_account(int(target_owner_index or 0))
    if target is not None:
        multiplayer_repo.remove_guild_join_request(int(g["id"]), int(target["id"]))


def guild_leave(account_id: int) -> None:
    with UnitOfWork(account_id):
        g, m = multiplayer_repo.get_member_guild(account_id)
        if g is None or m is None:
            return
        gid = int(g["id"])
        members = multiplayer_repo.list_guild_members(gid)
        multiplayer_repo.remove_guild_member(gid, account_id)
        remaining = [row for row in members if int(row["account_id"]) != int(account_id)]
        if not remaining:
            multiplayer_repo.delete_guild(gid)
        elif int(g["leader_account_id"]) == int(account_id):
            new_leader = int(remaining[0]["account_id"])
            multiplayer_repo.update_guild_fields(gid, leader_account_id=new_leader)
            multiplayer_repo.update_guild_member(gid, new_leader, role=3)


def guild_member_ban(account_id: int, target_owner_index: int) -> None:
    with UnitOfWork(account_id):
        g, m = multiplayer_repo.get_member_guild(account_id)
        actor_role = int((m or {}).get("role") or 1)
        if g is None or m is None or actor_role < 2:
            raise ValueError("无权限踢出成员")
        gid = int(g["id"])
        target = account_repo.get_account(int(target_owner_index or 0))
        if target is None:
            raise ValueError("成员不存在")
        tid = int(target["id"])
        if tid == int(account_id):
            raise ValueError("不能踢出自己")
        members = {int(row["account_id"]): row for row in multiplayer_repo.list_guild_members(gid)}
        t_row = members.get(tid)
        if t_row is None:
            raise ValueError("目标不是本公会成员")
        t_role = int(t_row.get("role") or 1)
        if t_role >= actor_role:
            raise ValueError("无权踢出同级或上级成员")
        multiplayer_repo.remove_guild_member(gid, tid)


def guild_member_role_edit(account_id: int, target_owner_index: int, role: int) -> dict:
    with UnitOfWork(account_id):
        g, m = multiplayer_repo.get_member_guild(account_id)
        if g is None or m is None or int(m.get("role") or 1) < 3:
            raise ValueError("只有会长可调整成员职位")
        gid = int(g["id"])
        target = account_repo.get_account(int(target_owner_index or 0))
        if target is None:
            raise ValueError("成员不存在")
        tid = int(target["id"])
        members = {int(row["account_id"]): row for row in multiplayer_repo.list_guild_members(gid)}
        if tid not in members:
            raise ValueError("目标不是本公会成员")
        new_role = int(role or 1)
        if tid == int(account_id) and new_role < 3:
            raise ValueError("会长不能直接降级自己，请先将职位转让给其他成员")
        if new_role >= 3 and tid != int(account_id):
            multiplayer_repo.update_guild_fields(gid, leader_account_id=tid)
            multiplayer_repo.update_guild_member(gid, account_id, role=2)
            multiplayer_repo.update_guild_member(gid, tid, role=3)
        elif tid != int(account_id):
            multiplayer_repo.update_guild_member(gid, tid, role=max(1, min(2, new_role)))
        return {"MemberInfo": [_guild_member_db_info(gid, row) for row in multiplayer_repo.list_guild_members(gid)]}


def guild_delete_cancel(account_id: int) -> None:
    g, m = multiplayer_repo.get_member_guild(account_id)
    if g is not None and m is not None and int(m.get("role") or 1) >= 3:
        multiplayer_repo.update_guild_fields(int(g["id"]), delete_time=0)


def guild_update_action_info(account_id: int, types: list[int] | None = None) -> None:
    g, m = multiplayer_repo.get_member_guild(account_id)
    if g is not None and m is not None:
        multiplayer_repo.update_guild_member(int(g["id"]), account_id, attendance_date=_today_str(), action_time=_now_ms())


def _guild_supporter_proto_info(row: dict) -> dict:
    aid = int(row["account_id"])
    acct = account_repo.get_account_by_id(aid) or {}
    bundle = mp_dom.build_supporter_battle_char(aid, int(row["char_inven_index"]), int(row["costume_inven_index"]))
    b64 = base64.b64encode(protocol.encode("GuildSupporterBattleCharInfo", bundle)).decode("ascii")
    return {
        "OwnerIndex": int(acct.get("owner_index") or 0),
        "SlotIndex": int(row["slot_index"]),
        "UserId": str(acct.get("user_id") or ""),
        "BattleUseCount": int(row.get("battle_use_count") or 0),
        "SupporterCharInfoProto": b64,
    }


def guild_supporter_add(account_id: int, slot_index: int, char_inven: int, costume_inven: int) -> None:
    g, _ = multiplayer_repo.get_member_guild(account_id)
    if g is None:
        raise ValueError("尚未加入公会")
    ch = roster_repo.get_char(account_id, int(char_inven or 0))
    if ch is None:
        chars = roster_repo.list_chars(account_id)
        if not chars:
            raise ValueError("无可用角色")
        ch = chars[0]
        char_inven = int(ch["InvenIndex"])
    if not costume_inven:
        costume_inven = int(ch.get("UseCostume") or 0)
    multiplayer_repo.upsert_guild_supporter(int(g["id"]), account_id, max(1, int(slot_index or 1)), int(char_inven), int(costume_inven), power=2000)


def guild_supporter_delete(account_id: int, slot_index: int) -> None:
    g, _ = multiplayer_repo.get_member_guild(account_id)
    if g is not None:
        multiplayer_repo.delete_guild_supporter(int(g["id"]), account_id, max(1, int(slot_index or 1)))


def guild_supporter_info(account_id: int, member_owner_index: int, slot_index: int) -> dict:
    target = account_repo.get_account(int(member_owner_index or 0)) or account_repo.get_account_by_id(account_id) or {}
    tid = int(target.get("id") or account_id)
    g, _ = multiplayer_repo.get_member_guild(tid)
    if g is not None:
        rows = [r for r in multiplayer_repo.list_guild_supporters(int(g["id"]), tid) if int(r["slot_index"]) == int(slot_index or 1)]
        if rows:
            return {"SupporterInfo": _guild_supporter_proto_info(rows[0])}
    ch = (roster_repo.list_chars(tid) or [{}])[0]
    fake = {
        "account_id": tid,
        "slot_index": int(slot_index or 1),
        "char_inven_index": int(ch.get("InvenIndex") or 0),
        "costume_inven_index": int(ch.get("UseCostume") or 0),
        "battle_use_count": 0,
    }
    return {"SupporterInfo": _guild_supporter_proto_info(fake)}


def guild_supporter_info_list(account_id: int) -> dict:
    g, _ = multiplayer_repo.get_member_guild(account_id)
    if g is None:
        return {"SupporterInfo": []}
    rows = multiplayer_repo.list_guild_supporters(int(g["id"]))
    return {"SupporterInfo": [_guild_supporter_proto_info(r) for r in rows]}


def guild_notice_info(account_id: int) -> dict:
    g, _ = multiplayer_repo.get_member_guild(account_id)
    if g is None:
        return {"Notice": "", "Date": 0}
    return {"Notice": str(g.get("notice") or ""), "Date": int(g.get("updated_at") or 0)}


def guild_notice_update(account_id: int, notice: str) -> dict:
    g, m = multiplayer_repo.get_member_guild(account_id)
    if g is None or m is None or int(m.get("role") or 1) < 2:
        raise ValueError("只有会长或副会长可以修改公会公告")
    multiplayer_repo.update_guild_fields(int(g["id"]), notice=str(notice or ""))
    return {"Date": _now_ms()}


# ------------------------------------------------------------------ GuildRaid (15)
def _ensure_solo_or_member_guild(account_id: int) -> dict:
    g, _ = multiplayer_repo.get_member_guild(account_id)
    if g is not None:
        return g
    acct = account_repo.get_account_by_id(account_id) or {}
    return multiplayer_repo.create_guild(f"Solo_{acct.get('owner_index') or account_id}", 1, "#FFFFFF", "", 0, account_id)


def guild_raid_main_info(account_id: int) -> dict:
    g, _ = multiplayer_repo.get_member_guild(account_id)
    if g is None:
        return {
            "Season": 1,
            "UserScore": 0,
            "LastScoreRewardId": 0,
            "GuildTotalScore": 0,
            "GuildTopPercent": 100.0,
            "ObtainableSeasonReward": False,
            "TodaySupporterUseCount": 0,
            "TotalSupporterRentalCount": 0,
            "TopGuildScore": 0,
            "ScheduleHistoryInfo": [],
            "FlagGradeVersionInfo": [],
            "GuildRank": 0,
            "CostumeBanId": [],
            "BurstBanId": [],
        }
    gid = int(g["id"])
    rs = multiplayer_repo.get_guild_raid_state(gid, season=1)
    logs = multiplayer_repo.list_guild_raid_logs(gid, season=1, account_id=account_id, limit=20)
    user_score = sum(int(l["score"]) for l in logs if not int(l.get("is_practice") or 0))
    return {
        "Season": 1,
        "UserScore": user_score,
        "LastScoreRewardId": 0,
        "GuildTotalScore": int(rs.get("total_score") or 0),
        "GuildTopPercent": 1.0,
        "ObtainableSeasonReward": int(rs.get("total_score") or 0) > 0,
        "TodaySupporterUseCount": 0,
        "TotalSupporterRentalCount": 0,
        "TopGuildScore": int(rs.get("total_score") or 0),
        "ScheduleHistoryInfo": [],
        "FlagGradeVersionInfo": [],
        "GuildRank": 1,
        "CostumeBanId": [],
        "BurstBanId": [],
    }


def guild_raid_boss_battle_info(account_id: int) -> dict:
    g, _ = multiplayer_repo.get_member_guild(account_id)
    if g is None:
        return {
            "GuildTotalScore": 0,
            "GuildTopPercent": 100.0,
            "HighestLevel": 1,
            "HighestScore": 0,
            "TopMemberOwnerIndex": 0,
            "TopMemberUserId": "",
            "TopMemberScore": 0,
        }
    gid = int(g["id"])
    rs = multiplayer_repo.get_guild_raid_state(gid, season=1)
    members = sorted(multiplayer_repo.list_guild_members(gid), key=lambda m: -int(m.get("raid_score") or 0))
    top_m = members[0] if members else None
    top_acct = account_repo.get_account_by_id(int(top_m["account_id"])) if top_m else None
    return {
        "GuildTotalScore": int(rs.get("total_score") or 0),
        "GuildTopPercent": 1.0,
        "HighestLevel": int(rs.get("boss_level") or 1),
        "HighestScore": int(rs.get("total_score") or 0),
        "TopMemberOwnerIndex": int((top_acct or {}).get("owner_index") or 0),
        "TopMemberUserId": str((top_acct or {}).get("user_id") or ""),
        "TopMemberScore": int((top_m or {}).get("raid_score") or 0),
    }


def guild_raid_boss_enter(account_id: int, boss_level: int, *, practice: bool = False, supporter_deck: list[dict] | None = None) -> dict:
    g = _ensure_solo_or_member_guild(account_id)
    gid = int(g["id"])
    lvl = max(1, int(boss_level or 1))
    rs = multiplayer_repo.get_guild_raid_state(gid, season=1)
    add_score = 10000 * lvl
    if not practice:
        multiplayer_repo.add_guild_raid_play_log(gid, 1, account_id, lvl, add_score, is_practice=0)
        new_total = int(rs.get("total_score") or 0) + add_score
        multiplayer_repo.update_guild_raid_state(gid, 1, boss_level=max(int(rs["boss_level"]), lvl), total_score=new_total)
        _, m = multiplayer_repo.get_member_guild(account_id)
        if m:
            multiplayer_repo.update_guild_member(gid, account_id, raid_score=int(m.get("raid_score") or 0) + add_score)
    else:
        multiplayer_repo.add_guild_raid_play_log(gid, 1, account_id, lvl, add_score, is_practice=1)

    sup_chars: list[dict] = []
    for sd in (supporter_deck or []):
        target = account_repo.get_account(int(sd.get("OwnerIndex") or 0))
        if target is None:
            continue
        tid = int(target["id"])
        srows = [r for r in multiplayer_repo.list_guild_supporters(gid, tid) if int(r["slot_index"]) == int(sd.get("SlotIndex") or 1)]
        if srows:
            sup_chars.append(mp_dom.build_supporter_battle_char(tid, int(srows[0]["char_inven_index"]), int(srows[0]["costume_inven_index"])))
    now = _now_ms()
    from domain import singleplayer_qol
    return {
        "EventScheduleInfo": {"Id": 1, "EventType": 1, "EventId": 1, "EventSubId": 1, "StartDate": now - 86400 * 1000, "EndDate": now + 30 * 86400 * 1000, "IsActive": True},
        "BuffStatInfo": singleplayer_qol.pictorial_buff_stats(account_id),
        "SupporterCharInfo": sup_chars,
        "EngineType": 0,
    }


def guild_raid_boss_quick_battle(account_id: int) -> dict:
    with UnitOfWork(account_id):
        bundle = economy.grant_rewards(account_id, [{"Type": 4, "Id": 0, "Count": 5000}, {"Type": 3, "Id": 0, "Count": 100}], source="guild_raid_quick")
    return {"RewardInfoBundle": bundle}


def guild_raid_member_play_history(account_id: int, target_owner_index: int) -> dict:
    target = account_repo.get_account(int(target_owner_index or 0)) or account_repo.get_account_by_id(account_id) or {}
    tid = int(target.get("id") or account_id)
    g, _ = multiplayer_repo.get_member_guild(tid)
    if g is None:
        return {"Info": []}
    logs = multiplayer_repo.list_guild_raid_logs(int(g["id"]), season=1, account_id=tid, limit=14)
    return {"Info": [{"RaidDay": idx, "Level": int(l["boss_level"])} for idx, l in enumerate(logs, 1)]}


def guild_raid_member_ranking(account_id: int) -> dict:
    g, _ = multiplayer_repo.get_member_guild(account_id)
    if g is None:
        acct = account_repo.get_account_by_id(account_id) or {}
        prof = account_repo.get_profile(account_id)
        empty_my = {
            "Rank": 0,
            "OwnerIndex": int(acct.get("owner_index") or 0),
            "UserId": str(acct.get("user_id") or ""),
            "Score": 0,
            "PortraitCostumeId": int(prof.get("portrait_costume_id") or 64701),
            "PortraitCostumeDesignId": int(prof.get("portrait_costume_design_id") or 0),
            "TitleId": int(prof.get("title_id") or 0),
            "OverKillDamage": 0,
        }
        return {"RankInfo": [], "UserRankInfo": empty_my}

    members = sorted(multiplayer_repo.list_guild_members(int(g["id"])), key=lambda m: -int(m.get("raid_score") or 0))
    rows = []
    my_row = None
    for idx, m in enumerate(members, 1):
        aid = int(m["account_id"])
        acct = account_repo.get_account_by_id(aid) or {}
        prof = account_repo.get_profile(aid)
        row = {
            "Rank": idx,
            "OwnerIndex": int(acct.get("owner_index") or 0),
            "UserId": str(acct.get("user_id") or ""),
            "Score": int(m.get("raid_score") or 0),
            "PortraitCostumeId": int(prof.get("portrait_costume_id") or 64701),
            "PortraitCostumeDesignId": int(prof.get("portrait_costume_design_id") or 0),
            "TitleId": int(prof.get("title_id") or 0),
            "OverKillDamage": 0,
        }
        rows.append(row)
        if aid == int(account_id):
            my_row = row
    return {"RankInfo": rows, "UserRankInfo": my_row or (rows[0] if rows else protocol.fill_defaults("GuildRaidMemberRankDBInfo"))}


def guild_raid_season_ranking(account_id: int) -> dict:
    guilds = multiplayer_repo.list_guilds(50)
    scored = []
    for g in guilds:
        gid = int(g["id"])
        rs = multiplayer_repo.get_guild_raid_state(gid, season=1)
        members = multiplayer_repo.list_guild_members(gid)
        scored.append((int(rs.get("total_score") or 0), g, len(members)))
    scored.sort(key=lambda x: -x[0])

    my_g, _ = multiplayer_repo.get_member_guild(account_id)
    my_gid = int(my_g["id"]) if my_g else 0
    rows = []
    my_row = None
    for idx, (sc, g, mcnt) in enumerate(scored, 1):
        row = {
            "Rank": idx,
            "Score": sc,
            "GuildIndex": int(g["id"]),
            "GuildName": str(g.get("name") or ""),
            "Message": str(g.get("message") or ""),
            "Icon": int(g.get("icon") or 1),
            "IconColor": str(g.get("icon_color") or "#FFFFFF"),
            "FlagGrade": int(g.get("level") or 1),
            "MemberCount": mcnt,
            "OverKillDamage": 0,
        }
        rows.append(row)
        if int(g["id"]) == my_gid:
            my_row = row
    if my_row is None:
        my_row = protocol.fill_defaults("GuildRaidSeasonRankDBInfo")
    return {"RankInfo": rows, "UserRankInfo": my_row}


def guild_raid_season_reward(account_id: int) -> dict:
    my_g, _ = multiplayer_repo.get_member_guild(account_id)
    if my_g is None:
        return {"RewardInfoBundle": economy.empty_bundle(), "IsReceivedReward": False}
    with UnitOfWork(account_id):
        claimed = account_repo.get_flag(account_id, "guild_raid_season_reward:1")
        if claimed:
            return {"RewardInfoBundle": economy.empty_bundle(), "IsReceivedReward": True}
        account_repo.set_flag(account_id, "guild_raid_season_reward:1", "1")
        bundle = economy.grant_rewards(account_id, [{"Type": 3, "Id": 0, "Count": 500}], source="guild_raid_season_reward")
    return {"RewardInfoBundle": bundle, "IsReceivedReward": True}


SEC_RAID_PRESETS = "guild:raid_presets"


def list_raid_presets(account_id: int) -> list[dict]:
    prof = account_repo.get_profile(account_id)
    slots_cnt = max(1, int(prof.get("guild_raid_preset_slot") or 5))
    defaults = roster_dom.default_preset_slots(account_id, slots_cnt)
    saved_doc = repo.get_section(account_id, SEC_RAID_PRESETS) or {}
    saved_list = saved_doc.get("presets") if isinstance(saved_doc, dict) else []
    saved = {int(p["Slot"]): dict(p) for p in (saved_list or []) if isinstance(p, dict) and int(p.get("Slot") or 0) > 0}
    if not saved:
        return defaults
    out: list[dict] = []
    seen: set[int] = set()
    for base in defaults:
        sl = int(base["Slot"])
        seen.add(sl)
        out.append(saved.get(sl, base))
    for sl in sorted(saved):
        if sl not in seen:
            out.append(saved[sl])
    return out


def save_raid_preset(account_id: int, info: dict) -> None:
    if not isinstance(info, dict):
        return
    slot = int(info.get("Slot") or 1)
    with UnitOfWork(account_id):
        cur = {int(p["Slot"]): dict(p) for p in list_raid_presets(account_id)}
        entry = dict(info)
        entry["Slot"] = slot
        cur[slot] = entry
        repo.save_section(account_id, SEC_RAID_PRESETS, {"presets": [cur[k] for k in sorted(cur)]})


def delete_raid_presets(account_id: int, slots_list: list[int]) -> None:
    del_set = {int(x) for x in (slots_list or []) if int(x)}
    if not del_set:
        return
    with UnitOfWork(account_id):
        saved_doc = repo.get_section(account_id, SEC_RAID_PRESETS) or {}
        saved = [dict(p) for p in (saved_doc.get("presets") or []) if isinstance(p, dict) and int(p.get("Slot") or 0) not in del_set]
        repo.save_section(account_id, SEC_RAID_PRESETS, {"presets": saved})


def change_raid_preset_info(account_id: int, req_data: dict) -> None:
    slot = int(req_data.get("Slot") or 0)
    if slot <= 0:
        return
    with UnitOfWork(account_id):
        cur = {int(p["Slot"]): dict(p) for p in list_raid_presets(account_id)}
        entry = cur.get(slot) or {"PresetName": f"讨伐 {slot}", "Slot": slot, "DeckInfo": []}
        if req_data.get("PresetName") is not None:
            entry["PresetName"] = str(req_data["PresetName"])
        if req_data.get("PresetResourceId") is not None:
            entry["PresetResourceId"] = int(req_data["PresetResourceId"])
        if req_data.get("PresetResourceColor") is not None:
            entry["PresetResourceColor"] = int(req_data["PresetResourceColor"])
        cur[slot] = entry
        repo.save_section(account_id, SEC_RAID_PRESETS, {"presets": [cur[k] for k in sorted(cur)]})


def guild_raid_preset_use(account_id: int, slot: int) -> dict:
    target_slot = int(slot or 1)
    presets = {int(p["Slot"]): p for p in list_raid_presets(account_id)}
    preset = presets.get(target_slot) or {}
    deck = [dict(d) for d in (preset.get("DeckInfo") or [])]
    if not deck:
        deck = roster_repo.list_deck(account_id, "battle")
    chars = roster_repo.list_chars(account_id)
    eq_map: dict[int, list[dict]] = {}
    for e in economy_repo.list_equips(account_id):
        uc = int(e.get("UseChar") or 0)
        if uc:
            eq_map.setdefault(uc, []).append(e)
    char_eq = [{"CharInvenIndex": cid, "EquipInfo": eqs} for cid, eqs in eq_map.items()]
    return {"DeckInfo": deck, "CharInfo": chars, "CharEquipInfo": char_eq}
