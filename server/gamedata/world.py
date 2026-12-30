# -*- coding: utf-8 -*-
"""卡带、任务、战斗编队、探索点、成就、通行证、派遣与活动/末期玩法配表查询。"""
from __future__ import annotations

import os

from ._core import (
    COMMON_TABLE_DIR,
    EXPORT_ROOT,
    NON_STACK_REWARD_TYPES,
    _cached_table,
    _first_tid,
    _load_group_id_map,
    _load_group_list_map,
    _load_id_map,
    _load_jsonl,
    _pick_text,
    local_text,
    normalize_reward_entries,
)
from .items import roll_reward_group
import gamedata._core as _core


def _pack_field_tables(pack_id: int) -> dict:
    pid = int(pack_id or 0)
    cached = _core._pack_field_cache.get(pid)
    if cached is not None:
        return cached
    with _core._lock:
        cached = _core._pack_field_cache.get(pid)
        if cached is not None:
            return cached
        pdir = os.path.join(EXPORT_ROOT, f"pack{pid}")
        data = {
            "reward_obj": _load_id_map(os.path.join(pdir, "FieldRewardObjectTable.jsonl")),
            "reward_group": _load_id_map(os.path.join(pdir, "FieldRewardObjectGroupTable.jsonl")),
            "research_obj": _load_id_map(os.path.join(pdir, "FieldResearchObjectTable.jsonl")),
            "quest_obj": _load_id_map(os.path.join(pdir, "FieldQuestObjectTable.jsonl")),
            "battle_deck": _load_id_map(os.path.join(pdir, "BattleDeckTable.jsonl")),
            "field_monster": _load_id_map(os.path.join(pdir, "FieldMonsterTable.jsonl")),
            "hunting_ground": _load_id_map(os.path.join(pdir, "HuntingGroundTable.jsonl")),
            "phase_battle": _load_jsonl(os.path.join(pdir, "PhaseBattleTable.jsonl")),
        }
        _core._pack_field_cache[pid] = data
        return data


def _pack_table() -> dict[int, dict]:
    if _core._pack_table_cache is not None:
        return _core._pack_table_cache
    with _core._lock:
        if _core._pack_table_cache is None:
            _core._pack_table_cache = _load_id_map(os.path.join(COMMON_TABLE_DIR, "PackTable.jsonl"))
        return _core._pack_table_cache


def pack_row(pack_id: int) -> dict | None:
    return _pack_table().get(int(pack_id or 0))


def pack_buy_rewards(pack_id: int) -> list[dict]:
    """查询 PackTable 的 BuyRewardType / BuyRewardId / BuyRewardCount（含 +0 服装/角色/装备）。"""
    row = pack_row(pack_id)
    if not row:
        return []
    return normalize_reward_entries(row.get("BuyRewardType"), row.get("BuyRewardId"), row.get("BuyRewardCount"))


def pack_main_quest_rewards(pack_id: int, quest_level: int = 0) -> list[dict]:
    """查询 PackTable 主线通关大奖励 MainQuestReward*（按难度选基础或 1/2 后缀列）。"""
    row = pack_row(pack_id)
    if not row:
        return []
    lv = int(quest_level or 0)
    suffix = "" if lv <= 0 else str(lv)
    return normalize_reward_entries(
        row.get(f"MainQuestRewardType{suffix}"),
        row.get(f"MainQuestRewardId{suffix}"),
        row.get(f"MainQuestRewardCount{suffix}"),
    )


def next_pack_id(pack_id: int) -> int:
    """查询 PackTable 的 NextPackId（无后续卡带返回 0）。"""
    row = pack_row(pack_id)
    return int(row.get("NextPackId") or 0) if row else 0


def content_open_packs_for_tickets(ticket_ids) -> list[int]:
    """按 ContentOpenTable (GroupId=1) 查询票券对应的可见可玩卡带 ID 列表。"""
    def _build() -> dict[int, list[int]]:
        packs = _pack_table()
        by_tid: dict[int, list[int]] = {}
        for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "ContentOpenTable.jsonl")):
            if int(r.get("GroupId") or 0) != 1:
                continue
            pid = int(r.get("Id") or 0)
            tid = int(r.get("TicketId") or 0)
            if pid <= 0 or pid >= 10000 or tid <= 0:
                continue
            pr = packs.get(pid) or {}
            if bool(pr.get("PackHide")) or int(pr.get("PackType") or 0) == 100:
                continue
            by_tid.setdefault(tid, []).append(pid)
        for tid in by_tid:
            by_tid[tid] = sorted(set(by_tid[tid]))
        return by_tid

    mp: dict[int, list[int]] = _cached_table("content_open_pack_by_ticket", _build)
    out: set[int] = set()
    for tid in (ticket_ids or ()):
        ti = int(tid or 0)
        if ti > 0:
            out.update(mp.get(ti, ()))
    return sorted(out)


def field_quest_object_rewards(pack_id: int, obj_id: int) -> list[dict]:
    """查询指定卡带 FieldQuestObjectTable 的交互物件奖励。"""
    row = _pack_field_tables(pack_id)["quest_obj"].get(int(obj_id or 0))
    if not row:
        return []
    rt = int(row.get("RewardType") or 0)
    rc = int(row.get("RewardCount") or 0)
    if rt in NON_STACK_REWARD_TYPES and rc <= 0:
        rc = 1
    if rt > 0 and rc > 0:
        return [{"Type": rt, "Id": int(row.get("RewardId") or 0), "Count": rc}]
    return []


def _common_battle_deck_table() -> dict[int, dict]:
    if _core._common_battle_deck_cache is not None:
        return _core._common_battle_deck_cache
    with _core._lock:
        if _core._common_battle_deck_cache is None:
            _core._common_battle_deck_cache = _load_id_map(os.path.join(COMMON_TABLE_DIR, "BattleDeckTable.jsonl"))
        return _core._common_battle_deck_cache


def battle_deck_row(pack_id: int, deck_id: int) -> dict | None:
    did = int(deck_id or 0)
    if not did:
        return None
    if int(pack_id or 0) > 0:
        row = _pack_field_tables(pack_id)["battle_deck"].get(did)
        if row:
            return row
    return _common_battle_deck_table().get(did)


def battle_deck_rewards(pack_id: int, deck_id: int) -> tuple[list[dict], int]:
    """查询 BattleDeckTable 的通关掉落 [{Type, Id, Count}] 与账号经验 Exp。"""
    row = battle_deck_row(pack_id, deck_id)
    if not row:
        return ([], 0)
    entries = normalize_reward_entries(row.get("RewardType"), row.get("RewardId"), row.get("RewardCount"))
    return (entries, max(0, int(row.get("Exp") or 0)))


def phase_battle_rows(pack_id: int, group_id: int) -> list[dict]:
    """查询指定卡带 PhaseBattleTable 中某 GroupId 的全部阶段（按 Id 升序）。"""
    gid = int(group_id or 0)
    if gid <= 0:
        return []
    rows = [
        dict(r)
        for r in (_pack_field_tables(pack_id).get("phase_battle") or [])
        if int(r.get("GroupId") or 0) == gid
    ]
    rows.sort(key=lambda r: int(r.get("Id") or 0))
    return rows


def field_monster_phase_group_id(pack_id: int, monster_id: int) -> int:
    row = _pack_field_tables(pack_id)["field_monster"].get(int(monster_id or 0))
    if not row:
        return 0
    return int(row.get("PhaseBattleGroupId") or 0)


def phase_group_for_deck(pack_id: int, deck_id: int) -> tuple[int, int]:
    """根据 BattleDeckTableId 反查 (PhaseBattleGroupId, PhaseId)。未命中返回 (0, 0)。"""
    did = int(deck_id or 0)
    if did <= 0:
        return (0, 0)
    for r in (_pack_field_tables(pack_id).get("phase_battle") or []):
        if int(r.get("BattleDeckTableId") or 0) == did:
            return (int(r.get("GroupId") or 0), int(r.get("Id") or 0))
    return (0, 0)


def field_monster_deck_id(pack_id: int, monster_id: int) -> int:
    row = _pack_field_tables(pack_id)["field_monster"].get(int(monster_id or 0))
    if not row:
        return 0
    decks = row.get("BattleDeckId")
    if isinstance(decks, list) and decks:
        did = int(decks[0] or 0)
        if did > 0:
            return did
    elif decks:
        did = int(decks or 0)
        if did > 0:
            return did
    pgid = int(row.get("PhaseBattleGroupId") or 0)
    if pgid > 0:
        phases = phase_battle_rows(pack_id, pgid)
        if phases:
            return int(phases[0].get("BattleDeckTableId") or 0)
    return 0


def _npc_quiz_table() -> dict[tuple[int, int], dict]:
    if _core._npc_quiz_cache is not None:
        return _core._npc_quiz_cache
    with _core._lock:
        if _core._npc_quiz_cache is None:
            out: dict[tuple[int, int], dict] = {}
            for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "NpcQuizTable.jsonl")):
                gid = int(r.get("GroupId") or 0)
                qid = int(r.get("Id") or 0)
                if gid and qid:
                    out[(gid, qid)] = r
            _core._npc_quiz_cache = out
        return _core._npc_quiz_cache


def npc_quiz_rewards(group_id: int, quiz_id: int) -> list[dict]:
    row = _npc_quiz_table().get((int(group_id or 0), int(quiz_id or 0)))
    if not row:
        return []
    return normalize_reward_entries(row.get("RewardType"), row.get("RewardId"), row.get("RewardCount"))


def field_object_rewards(pack_id: int, field_object_id: int, field_object_group_id: int = 0) -> list[dict]:
    """查询 FieldRewardObjectTable -> FieldRewardObjectGroupTable -> RewardGroupTable。"""
    tables = _pack_field_tables(pack_id)
    gid = int(field_object_group_id or 0)
    oid = int(field_object_id or 0)
    if gid <= 0 and oid > 0:
        obj = tables["reward_obj"].get(oid)
        if obj:
            gid = int(obj.get("FieldObjectGroupId") or 0)
    if gid > 0:
        grp = tables["reward_group"].get(gid)
        if grp:
            rg_id = int(grp.get("RewardGroupId") or 0)
            if rg_id > 0:
                return roll_reward_group(rg_id)
    if oid > 0:
        qobj = tables["quest_obj"].get(oid)
        if qobj:
            rt = int(qobj.get("RewardType") or 0)
            rc = int(qobj.get("RewardCount") or 0)
            if rt in NON_STACK_REWARD_TYPES and rc <= 0:
                rc = 1
            if rt > 0 and rc > 0:
                return [{"Type": rt, "Id": int(qobj.get("RewardId") or 0), "Count": rc}]
    return []


def field_research_collection_id(pack_id: int, object_id: int) -> int:
    """查询 FieldResearchObjectTable 调查点附带的 CollectionId（Type=17 收藏品，无则返回 0）。"""
    row = _pack_field_tables(pack_id)["research_obj"].get(int(object_id or 0))
    return int(row.get("CollectionId") or 0) if row else 0


def field_research_rewards(pack_id: int, object_id: int) -> list[dict]:
    """查询 FieldResearchObjectTable 的调查奖励（含附带的 CollectionId 收藏品）。"""
    row = _pack_field_tables(pack_id)["research_obj"].get(int(object_id or 0))
    if not row:
        return []
    out: list[dict] = []
    rt = int(row.get("RewardType") or 0)
    rc = int(row.get("RewardCount") or 0)
    if rt in NON_STACK_REWARD_TYPES and rc <= 0:
        rc = 1
    if rt > 0 and rc > 0:
        out.append({"Type": rt, "Id": int(row.get("RewardId") or 0), "Count": rc})
    cid = int(row.get("CollectionId") or 0)
    if cid > 0 and not any(int(e["Type"]) == 17 and int(e["Id"]) == cid for e in out):
        out.append({"Type": 17, "Id": cid, "Count": 1})
    return out


def mission_row(group_id: int, mission_id: int) -> dict | None:
    tbl: dict = _cached_table("mission", lambda: _load_group_id_map("MissionTable.jsonl"))
    return tbl.get((int(group_id or 0), int(mission_id or 0)))


def missions_by_group(group_id: int) -> list[dict]:
    def _build():
        by_grp: dict[int, list[dict]] = {}
        for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "MissionTable.jsonl")):
            gid = int(r.get("GroupId") or 0)
            if gid > 0:
                by_grp.setdefault(gid, []).append(r)
        return by_grp
    mp: dict = _cached_table("mission_by_group", _build)
    return [dict(r) for r in mp.get(int(group_id or 0), [])]


def all_missions() -> list[dict]:
    rows: list = _cached_table(
        "mission_all",
        lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "MissionTable.jsonl")),
    )
    return [dict(r) for r in rows]


def missions_by_condition(cond_type: int) -> list[dict]:
    def _build():
        by_ct: dict[int, list[dict]] = {}
        for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "MissionTable.jsonl")):
            ct = int(r.get("ConditionType") or 0)
            by_ct.setdefault(ct, []).append(r)
        return by_ct
    mp: dict = _cached_table("mission_by_cond", _build)
    return [dict(r) for r in mp.get(int(cond_type or 0), [])]


def all_event_mission_groups() -> list[dict]:
    rows: list = _cached_table(
        "event_mission_group_all",
        lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "EventMissionGroupTable.jsonl")),
    )
    return [dict(r) for r in rows]


def event_mission_group_row(event_id: int) -> dict | None:
    tbl: dict = _cached_table(
        "event_mission_group_by_id",
        lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "EventMissionGroupTable.jsonl")),
    )
    r = tbl.get(int(event_id or 0))
    return dict(r) if r else None


def event_mission_groups_by_mission_group(mission_group_id: int) -> list[dict]:
    def _build():
        rev: dict[int, list[dict]] = {}
        for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "EventMissionGroupTable.jsonl")):
            for mg in (r.get("MissionGroupId") or []):
                mg_i = int(mg or 0)
                if mg_i > 0:
                    rev.setdefault(mg_i, []).append(r)
        return rev
    mp: dict = _cached_table("event_mission_group_rev", _build)
    return [dict(r) for r in mp.get(int(mission_group_id or 0), [])]


def mission_section_reward_row(section_id: int) -> dict | None:
    tbl: dict = _cached_table("mission_section", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "MissionSectionRewardTable.jsonl")))
    return tbl.get(int(section_id or 0))


def list_mission_section_rewards() -> list[dict]:
    tbl: dict = _cached_table("mission_section", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "MissionSectionRewardTable.jsonl")))
    return [dict(tbl[k]) for k in sorted(tbl)]


def achievement_row(group_id: int, ach_id: int) -> dict | None:
    tbl: dict = _cached_table("achievement", lambda: _load_group_id_map("AchievementTable.jsonl"))
    return tbl.get((int(group_id or 0), int(ach_id or 0)))


def achievement_level_row(level_id: int) -> dict | None:
    tbl: dict = _cached_table("ach_level", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "AchievementLevelTable.jsonl")))
    return tbl.get(int(level_id or 0))


def focus_tutorial_ids() -> list[int]:
    def _build():
        rows = _load_id_map(os.path.join(COMMON_TABLE_DIR, "FocusTutorialTable.jsonl"))
        return sorted(i for i in rows if i > 0)
    return list(_cached_table("focus_tutorial_ids", _build))


def achievement_level_cap() -> tuple[int, int]:
    def _build():
        levels = _cached_table("ach_level", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "AchievementLevelTable.jsonl")))
        return max(levels, default=0) + 1, sum(int(r.get("NeedEXP") or 0) for r in levels.values())
    return _cached_table("ach_level_cap", _build)


def pass_row(pass_id: int) -> dict | None:
    tbl: dict = _cached_table("pass", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "PassTable.jsonl")))
    return tbl.get(int(pass_id or 0))


def newbie_pass_rows() -> list[dict]:
    """返回全部新手/指南通行证（NewbiePassStep > 0），按 Step 升序。"""
    def _build() -> list[dict]:
        rows = [
            dict(r)
            for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "PassTable.jsonl"))
            if int(r.get("NewbiePassStep") or 0) > 0
        ]
        rows.sort(key=lambda r: (int(r.get("NewbiePassStep") or 0), int(r.get("Id") or 0)))
        return rows
    return [dict(r) for r in _cached_table("newbie_pass_rows", _build)]


def pass_level_row(level_group_id: int, level_id: int) -> dict | None:
    tbl: dict = _cached_table("pass_level", lambda: _load_group_id_map("PassLevelTable.jsonl"))
    return tbl.get((int(level_group_id or 0), int(level_id or 0)))


def pass_levels(level_group_id: int) -> list[dict]:
    tbl: dict = _cached_table("pass_level_list", lambda: _load_group_list_map("PassLevelTable.jsonl"))
    return sorted([dict(r) for r in tbl.get(int(level_group_id or 0), [])], key=lambda d: int(d.get("Id") or 0))


def hunt_dispatch_row(group_id: int, dispatch_id: int) -> dict | None:
    tbl: dict = _cached_table("hunt_dispatch", lambda: _load_group_id_map("HuntDispatchTable.jsonl"))
    return tbl.get((int(group_id or 0), int(dispatch_id or 0)))


def hunting_ground_for_dispatch(pack_id: int, difficulty: int = 0) -> dict | None:
    rows = list(_pack_field_tables(pack_id)["hunting_ground"].values())
    if not rows:
        return None
    for r in rows:
        if int(r.get("Difficulty") or 0) == int(difficulty or 0):
            return r
    return rows[0]


def dispatch_row(dispatch_id: int) -> dict | None:
    tbl: dict = _cached_table("dispatch", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "DispatchTable.jsonl")))
    return tbl.get(int(dispatch_id or 0))


def dispatch_rows() -> list[dict]:
    rows: list = _cached_table("disp_tbl", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "DispatchTable.jsonl")))
    return [dict(r) for r in rows]


def hunt_dispatch_rows() -> list[dict]:
    rows: list = _cached_table("hdisp_tbl", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "HuntDispatchTable.jsonl")))
    return [dict(r) for r in rows]


def event_catalog() -> list[dict]:
    def _build():
        rows = _load_jsonl(os.path.join(COMMON_TABLE_DIR, "EventTable.jsonl"))
        out: list[dict] = []
        for r in rows:
            eid = int(r.get("Id") or 0)
            if not eid:
                continue
            title = local_text(int(r.get("BannerFontLocalTextId") or 0)) or str(r.get("BannerResouceName") or f"活动 {eid}")
            out.append({
                "Id": eid,
                "EventType": int(r.get("EventType") or 0),
                "EventId": int(r.get("EventId") or 0),
                "EventSubType": int(r.get("EventSubType") or 0),
                "Title": title,
                "BannerResouceName": str(r.get("BannerResouceName") or ""),
                "SortId": int(r.get("SortId") or 9999),
            })
        out.sort(key=lambda d: (d["SortId"], d["Id"]))
        return out
    return list(_cached_table("event_catalog", _build))


def pass_catalog() -> list[dict]:
    def _build():
        tbl: dict = _cached_table("pass", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "PassTable.jsonl")))
        out: list[dict] = []
        for pid in sorted(tbl):
            r = tbl[pid]
            title = local_text(int(r.get("PassNameTextId") or 0)) or str(r.get("PrefabName") or f"通行证 {pid}")
            out.append({
                "Id": int(pid),
                "Title": title,
                "PassType": int(r.get("PassType") or 0),
                "PassLevelGroupId": int(r.get("PassLevelGroupId") or 0),
                "ExpEventMissionGroupId": int(r.get("ExpEventMissionGroupId") or 0),
                "PrefabName": str(r.get("PrefabName") or ""),
                "SortId": int(r.get("SortId") or 9999),
            })
        out.sort(key=lambda d: (d["SortId"], d["Id"]))
        return out
    return list(_cached_table("pass_catalog", _build))


def pass_buy_rows(group_id: int) -> list[dict]:
    tbl: dict = _cached_table("pass_buy", lambda: _load_group_list_map("PassBuyTable.jsonl"))
    return [dict(r) for r in tbl.get(int(group_id or 0), [])]


def all_pass_rows() -> list[dict]:
    tbl: dict = _cached_table("pass", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "PassTable.jsonl")))
    return [dict(tbl[k]) for k in sorted(tbl)]


def pass_rows_by_exp_group(exp_group_id: int) -> list[dict]:
    def _build():
        by_eg: dict[int, list[dict]] = {}
        tbl: dict = _cached_table("pass", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "PassTable.jsonl")))
        for r in tbl.values():
            eg = int(r.get("ExpEventMissionGroupId") or 0)
            if eg > 0:
                by_eg.setdefault(eg, []).append(r)
        return by_eg
    mp: dict = _cached_table("pass_by_exp_group", _build)
    return [dict(r) for r in mp.get(int(exp_group_id or 0), [])]


EVENT_TYPE_META: list[dict] = [
    {"type": 0, "code": "EVENT_ALWAYS_ATTENDANCE", "label": "常驻签到", "group": "attendance", "table": "AttendanceAlwaysTable"},
    {"type": 1, "code": "EVENT_LIMIT_ATTENDANCE", "label": "限时签到", "group": "attendance", "table": "AttendanceLimitGroupTable"},
    {"type": 2, "code": "EVENT_WORLD_BUFF", "label": "世界增益", "group": "other", "table": "WorldBuffTable"},
    {"type": 3, "code": "EVENT_WORLD_BUFF_3", "label": "季度增益", "group": "other", "table": "WorldBuffTable"},
    {"type": 4, "code": "EVENT_MISSION", "label": "活动任务", "group": "mission", "table": "EventMissionGroupTable"},
    {"type": 5, "code": "EVENT_PASS", "label": "通行证", "group": "pass", "table": "PassTable"},
    {"type": 6, "code": "EVENT_DROP_ITEM", "label": "额外掉落", "group": "economy", "table": "EventDropTable"},
    {"type": 7, "code": "EVENT_EXCHANGE", "label": "代币兑换", "group": "economy", "table": "EventCoinExchangeGroupTable"},
    {"type": 8, "code": "EVENT_PACK", "label": "活动内容包", "group": "story_battle", "table": "PackTable"},
    {"type": 9, "code": "EVENT_BATTLE", "label": "活动战斗", "group": "story_battle", "table": "PackEventBattleGroupTable"},
    {"type": 10, "code": "EVENT_STORY", "label": "活动剧情", "group": "story_battle", "table": "PackEventStoryGroupTable"},
    {"type": 11, "code": "EVENT_MINI_GAME", "label": "活动小游戏", "group": "minigame", "table": "PackEventMiniGameTable"},
    {"type": 12, "code": "EVENT_MINI_GAME_BOARD", "label": "棋盘掷骰", "group": "minigame", "table": ""},
    {"type": 13, "code": "EVENT_MINI_GAME_BINGO", "label": "宾果小游戏", "group": "minigame", "table": ""},
    {"type": 14, "code": "EVENT_LOST_COIN", "label": "失落金币", "group": "economy", "table": "EventLostCoinTable"},
    {"type": 15, "code": "EVENT_SHOP", "label": "活动商店", "group": "economy", "table": "EventShopTable"},
    {"type": 16, "code": "EVENT_GACHA_STEP_UP", "label": "阶梯抽卡", "group": "other", "table": "GachaStepUpTable"},
    {"type": 17, "code": "EVENT_PUZZLE", "label": "拼图活动", "group": "minigame", "table": "MiniGamePuzzleEventTable"},
    {"type": 18, "code": "EVENT_CHARGE_COST", "label": "体能消耗", "group": "other", "table": ""},
    {"type": 19, "code": "EVENT_MINI_GAME_ROULETTE", "label": "轮盘小游戏", "group": "minigame", "table": ""},
    {"type": 20, "code": "EVENT_TACTICS_BINGO", "label": "策略宾果", "group": "minigame", "table": ""},
    {"type": 21, "code": "EVENT_SPAWN", "label": "野外刷新", "group": "story_battle", "table": "FieldSpawnEventTable"},
    {"type": 22, "code": "EVENT_FIREWORKS", "label": "烟花活动", "group": "other", "table": ""},
    {"type": 23, "code": "EVENT_CHAR_VOTE", "label": "角色人气投票", "group": "other", "table": "VotingEventTable"},
    {"type": 24, "code": "EVENT_FRIENDSHIP_SPECIAL_EPISODE", "label": "好感特别剧情", "group": "story_battle", "table": "PackTable"},
    {"type": 25, "code": "EVENT_USER_ACTIVE_CONTENTS", "label": "玩家激活内容", "group": "other", "table": ""},
]


_EVENT_META_BY_TYPE = {int(m["type"]): m for m in EVENT_TYPE_META}


def event_definitions_catalog() -> list[dict]:
    """聚合全部官方活动子表的 (EventType, EventId) 定义与中文名。"""
    def _build():
        specs = [
            (0, "AttendanceAlwaysTable.jsonl", "Id", "TitleLocalTextId", False),
            (4, "EventMissionGroupTable.jsonl", "Id", "EventNameTextId", True),
            (5, "PassTable.jsonl", "Id", "PassNameTextId", False),
            (6, "EventDropTable.jsonl", "Id", "EventNameLocalTextId", False),
            (7, "EventCoinExchangeGroupTable.jsonl", "Id", "EventNameLocalTextId", False),
            (8, "PackTable.jsonl", "Id", "PackNameTextId", True),
            (9, "PackEventBattleGroupTable.jsonl", "Id", "EventNameLocalTextId", False),
            (10, "PackEventStoryGroupTable.jsonl", "Id", "StoryNameLocalTextId", False),
            (11, "PackEventMiniGameTable.jsonl", "Id", "EventNameLocalTextId", False),
            (14, "EventLostCoinTable.jsonl", "Id", "GuideTitleLocalTextId", False),
            (15, "EventShopTable.jsonl", "Id", "EventTextId", False),
            (17, "MiniGamePuzzleEventTable.jsonl", "Id", "TokenTitleLocalTextId", False),
            (21, "FieldSpawnEventTable.jsonl", "GroupId", "EventNameTextId", False),
            (23, "VotingEventTable.jsonl", "Id", "VotingNameTextId", True),
        ]
        seen: set[tuple[int, int]] = set()
        out: list[dict] = []
        for etype, fn, id_key, text_key, prefer_name in specs:
            meta = _EVENT_META_BY_TYPE.get(etype, {})
            tlabel = str(meta.get("label") or f"Type{etype}")
            tgroup = str(meta.get("group") or "other")
            for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, fn)):
                eid = int(r.get(id_key) or 0)
                if eid <= 0 or (etype, eid) in seen:
                    continue
                seen.add((etype, eid))
                tid = _first_tid(r.get(text_key))
                title = _pick_text(tid, prefer_name=prefer_name)
                if not title:
                    fallback_name = str(r.get("PrefabName") or r.get("BundleLabel") or "")
                    title = f"{tlabel} #{eid}" + (f" ({fallback_name})" if fallback_name else "")
                extra_bits: list[str] = []
                if r.get("PackId") and isinstance(r.get("PackId"), int):
                    extra_bits.append(f"Pack={r['PackId']}")
                if r.get("AlwaysGroupId"):
                    extra_bits.append(f"AlwaysGroup={r['AlwaysGroupId']}")
                if r.get("PassType"):
                    extra_bits.append(f"PassType={r['PassType']}")
                out.append({
                    "EventType": etype,
                    "EventId": eid,
                    "TypeLabel": tlabel,
                    "Group": tgroup,
                    "Title": title,
                    "Extra": " | ".join(extra_bits),
                })
        out.sort(key=lambda d: (d["EventType"], d["EventId"]))
        return out
    return list(_cached_table("event_definitions_catalog", _build))


def event_hub_catalog() -> list[dict]:
    """加载 PackEventHubTable 与 PackEventListTable，返回 65 套大活动中心目录。"""
    def _build():
        lists_by_gid = _load_group_list_map("PackEventListTable.jsonl")
        out: list[dict] = []
        for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "PackEventHubTable.jsonl")):
            hid = int(r.get("Id") or 0)
            if hid <= 0:
                continue
            title = _pick_text(int(r.get("EventNameTextId") or 0), prefer_name=True) or str(r.get("Label") or f"Hub #{hid}")
            slots: list[dict] = []
            for s in sorted(lists_by_gid.get(hid, []), key=lambda x: int(x.get("SlotIndex") or x.get("Id") or 0)):
                sname = _pick_text(int(s.get("HubContentLocalTextId") or 0))
                slots.append({
                    "Slot": int(s.get("SlotIndex") or s.get("Id") or 0),
                    "HubContentType": int(s.get("HubContentType") or 0),
                    "HubContentId": int(s.get("HubContentId") or 0),
                    "ActionType": str(s.get("ActionType") or ""),
                    "Name": sname,
                })
            out.append({
                "HubId": hid,
                "Title": title,
                "PackId": int(r.get("PackId") or 0),
                "HubType": int(r.get("HubType") or 0),
                "Label": str(r.get("Label") or ""),
                "Slots": slots,
            })
        out.sort(key=lambda d: d["HubId"])
        return out
    return list(_cached_table("event_hub_catalog", _build))


def attendance_always_rows() -> list[dict]:
    tbl: dict = _cached_table("att_always", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "AttendanceAlwaysTable.jsonl")))
    return [dict(tbl[k]) for k in sorted(tbl)]


def attendance_always_next_group(group_id: int) -> int:
    """常驻签到满一轮后切换到的奖励组（NextId），没有则返回 0。"""
    tbl: dict = _cached_table("att_always_grp", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "AttendanceAlwaysGroupTable.jsonl")))
    return int((tbl.get(int(group_id or 0)) or {}).get("NextId") or 0)


def attendance_always_rewards(group_id: int) -> list[dict]:
    tbl: dict = _cached_table("att_always_rw", lambda: _load_group_list_map("AttendanceAlwaysRewardTable.jsonl"))
    return sorted([dict(r) for r in tbl.get(int(group_id or 0), [])], key=lambda d: int(d.get("Id") or 0))


def login_pass_rows(group_id: int) -> list[dict]:
    """登录通行证（LoginPassTable）逐日奖励。"""
    tbl: dict = _cached_table("login_pass", lambda: _load_group_list_map("LoginPassTable.jsonl"))
    return sorted([dict(r) for r in tbl.get(int(group_id or 0), [])], key=lambda d: int(d.get("Id") or 0))


def attendance_limit_rewards(group_id: int) -> list[dict]:
    tbl: dict = _cached_table("att_limit_rw", lambda: _load_group_list_map("AttendanceLimitRewardTable.jsonl"))
    return sorted([dict(r) for r in tbl.get(int(group_id or 0), [])], key=lambda d: int(d.get("Id") or 0))


def attendance_rewards(group_id: int) -> list[dict]:
    tbl: dict = _cached_table("att_rw", lambda: _load_group_list_map("AttendanceRewardTable.jsonl"))
    return sorted([dict(r) for r in tbl.get(int(group_id or 0), [])], key=lambda d: int(d.get("Id") or 0))


def event_exchange_group(group_id: int) -> dict | None:
    tbl: dict = _cached_table("ev_ex_grp", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "EventCoinExchangeGroupTable.jsonl")))
    r = tbl.get(int(group_id or 0))
    return dict(r) if r else None


def event_exchange_page_rows(group_id: int, page_id: int) -> list[dict]:
    tbl: dict = _cached_table("ev_ex_rows", lambda: _load_group_list_map("EventCoinExchangeTable.jsonl"))
    pid = int(page_id or 1)
    return sorted(
        [dict(r) for r in tbl.get(int(group_id or 0), []) if int(r.get("PageId") or 1) == pid],
        key=lambda d: int(d.get("Id") or 0),
    )


def pack_event_story_row(group_id: int, story_id: int) -> dict | None:
    tbl: dict = _cached_table("pk_ev_story", lambda: _load_group_id_map("PackEventStoryTable.jsonl"))
    r = tbl.get((int(group_id or 0), int(story_id or 0)))
    return dict(r) if r else None


def pack_event_battle_rows(group_id: int) -> list[dict]:
    tbl: dict = _cached_table("pk_ev_battle", lambda: _load_group_list_map("PackEventBattleTable.jsonl"))
    return sorted([dict(r) for r in tbl.get(int(group_id or 0), [])], key=lambda d: int(d.get("Id") or 0))


def daily_story_row(story_id: int) -> dict | None:
    tbl: dict = _cached_table("daily_story", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "DailyStoryTable.jsonl")))
    r = tbl.get(int(story_id or 0))
    return dict(r) if r else None


def evil_castle_row(stage_index: int) -> dict | None:
    tbl: dict = _cached_table("ec_tbl", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "EvilCastleTable.jsonl")))
    r = tbl.get(int(stage_index or 0))
    return dict(r) if r else None


def evil_castle_daily_reward_row(score: int = 0) -> dict | None:
    def _build():
        return sorted(_load_jsonl(os.path.join(COMMON_TABLE_DIR, "EvilCastleDailyRewardTable.jsonl")),
                      key=lambda d: int(d.get("Score") or 0))
    rows: list = _cached_table("ec_daily_rw", _build)
    if not rows:
        return None
    picked = rows[0]
    for r in rows:
        if int(r.get("Score") or 0) <= int(score or 0):
            picked = r
    return dict(picked)


def evil_castle_tower_rows(tower_type: int) -> list[dict]:
    tmap = {
        2: ("ec_greed", "EvilCastleGreedTowerTable.jsonl"),
        3: ("ec_rage", "EvilCastleRageTowerTable.jsonl"),
        4: ("ec_envy", "EvilCastleEnvyTowerTable.jsonl"),
    }
    key, fn = tmap.get(int(tower_type or 2), ("ec_greed", "EvilCastleGreedTowerTable.jsonl"))
    tbl: dict = _cached_table(key, lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, fn)))
    return [dict(tbl[k]) for k in sorted(tbl)]


def clear_evil_castle_rows() -> list[dict]:
    rows: list = _cached_table("ec_clear", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "ClearEvilCastleTable.jsonl")))
    return [dict(r) for r in rows]


def rl_default() -> dict:
    rows: list = _cached_table("rl_def", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "RLDefaultTable.jsonl")))
    return dict(rows[0]) if rows else {}


def rl_level_row(level: int) -> dict | None:
    tbl: dict = _cached_table("rl_lvl", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "RLLevelTable.jsonl")))
    r = tbl.get(int(level or 1))
    return dict(r) if r else None


def rl_floor_rows(group_id: int) -> list[dict]:
    tbl: dict = _cached_table("rl_flr", lambda: _load_group_list_map("RLFloorTable.jsonl"))
    return sorted([dict(r) for r in tbl.get(int(group_id or 1), [])], key=lambda d: int(d.get("Id") or 0))


def rl_room_rows(group_id: int) -> list[dict]:
    tbl: dict = _cached_table("rl_rm", lambda: _load_group_list_map("RLRoomTable.jsonl"))
    return sorted([dict(r) for r in tbl.get(int(group_id or 0), [])], key=lambda d: int(d.get("Id") or 0))


def rl_relic_row(relic_id: int) -> dict | None:
    tbl: dict = _cached_table("rl_relic", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "RLRelicTable.jsonl")))
    r = tbl.get(int(relic_id or 0))
    return dict(r) if r else None


def rl_relic_ids() -> list[int]:
    tbl: dict = _cached_table("rl_relic", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "RLRelicTable.jsonl")))
    return sorted(int(k) for k in tbl)


def rl_relic_mix_result(m1: int, m2: int) -> int | None:
    def _build():
        mp: dict[tuple[int, int], int] = {}
        for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "RLRelicMixTable.jsonl")):
            a = int(r.get("MixMaterialRelicId1") or 0)
            b = int(r.get("MixMaterialRelicId2") or 0)
            res = int(r.get("MixResultRelicId") or 0)
            if a and b and res:
                mp[(min(a, b), max(a, b))] = res
        return mp
    mp: dict = _cached_table("rl_mix", _build)
    return mp.get((min(int(m1), int(m2)), max(int(m1), int(m2))))


def rl_shop_row(shop_id: int) -> dict | None:
    tbl: dict = _cached_table("rl_shop", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "RLShopTable.jsonl")))
    r = tbl.get(int(shop_id or 0))
    return dict(r) if r else None


def rl_growth_row(growth_type: int, level: int) -> dict | None:
    def _build():
        mp: dict[tuple[int, int], dict] = {}
        for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "RLGrowthTable.jsonl")):
            gt = int(r.get("GrowthType") or 0)
            lv = int(r.get("Id") or 0)
            if gt and lv:
                mp[(gt, lv)] = r
        return mp
    mp: dict = _cached_table("rl_growth", _build)
    r = mp.get((int(growth_type or 0), int(level or 1)))
    return dict(r) if r else None


def rl_event_row(group_id: int, event_id: int) -> dict | None:
    tbl: dict = _cached_table("rl_event", lambda: _load_group_id_map("RLEventTable.jsonl"))
    r = tbl.get((int(group_id or 0), int(event_id or 0)))
    return dict(r) if r else None


def rl_event_first_in_group(group_id: int) -> dict | None:
    tbl: dict = _cached_table("rl_event_list", lambda: _load_group_list_map("RLEventTable.jsonl"))
    rows = tbl.get(int(group_id or 0)) or []
    return dict(rows[0]) if rows else None


def rl_reward_rows() -> list[dict]:
    rows: list = _cached_table("rl_rw", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "RLRewardTable.jsonl")))
    return [dict(r) for r in rows]


def monster_hunt_reward_row(group_id: int, level: int) -> dict | None:
    def _build():
        mp: dict[tuple[int, int], dict] = {}
        for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "MonsterHuntRewardTable.jsonl")):
            g = int(r.get("GroupId") or 0)
            lv = int(r.get("Level") or 0)
            if g and lv:
                mp[(g, lv)] = r
        return mp
    mp: dict = _cached_table("mh_rw", _build)
    r = mp.get((int(group_id or 0), int(level or 1)))
    return dict(r) if r else None


def monster_hunt_rank_row(group_id: int = 1, rank: int = 1) -> dict | None:
    tbl: dict = _cached_table("mh_rank", lambda: _load_group_id_map("MonsterHuntRankTable.jsonl"))
    r = tbl.get((int(group_id or 1), int(rank or 1))) or tbl.get((1, 1))
    return dict(r) if r else None


def total_war_default() -> dict:
    rows: list = _cached_table("tw_def", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "TotalWarDefaultTable.jsonl")))
    return dict(rows[0]) if rows else {}


def total_war_reward_row(score: int) -> dict | None:
    def _build():
        return sorted(_load_jsonl(os.path.join(COMMON_TABLE_DIR, "TotalWarRewardTable.jsonl")),
                      key=lambda d: float(d.get("Score") or 0))
    rows: list = _cached_table("tw_rw", _build)
    if not rows:
        return None
    picked = rows[0]
    for r in rows:
        if float(r.get("Score") or 0) <= float(score or 0):
            picked = r
    return dict(picked)


def skyway_field_rows(group_id: int = 0) -> list[dict]:
    rows: list = _cached_table("skyway_field", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "SkyWayFieldTable.jsonl")))
    gid = int(group_id or 0)
    return [dict(r) for r in rows if not gid or int(r.get("GroupId") or 0) == gid]


def skyway_group_ids() -> list[int]:
    rows: list = _cached_table("skyway_field", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "SkyWayFieldTable.jsonl")))
    return sorted({int(r.get("GroupId") or 0) for r in rows if int(r.get("GroupId") or 0) > 0})


def skyway_field_row(group_id: int, field_id: int = 0, difficulty: int | None = None) -> dict | None:
    rows = skyway_field_rows(group_id)
    if not rows:
        return None
    fid = int(field_id or 0)
    if fid > 0:
        hit = next((r for r in rows if int(r.get("Id") or 0) == fid), None)
        if hit is not None:
            return hit
    if difficulty is not None:
        diff = int(difficulty)
        hit = next((r for r in rows if int(r.get("Difficulty") or 0) == diff), None)
        if hit is not None:
            return hit
    return rows[0]


def statue_reward_row(statue_id: int) -> dict | None:
    tbl: dict = _cached_table("statue_rw", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "StatueRewardTable.jsonl")))
    r = tbl.get(int(statue_id or 0))
    return dict(r) if r else None


def pack_jam_event_rows() -> list[dict]:
    rows: list = _cached_table("pack_jam", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "PackJamEventTable.jsonl")))
    return [dict(r) for r in rows]


def field_event_default() -> dict:
    rows: list = _cached_table("fe_def", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "FieldEventDefaultTable.jsonl")))
    return dict(rows[0]) if rows else {}


def field_event_monster_rows(group_id: int = 0) -> list[dict]:
    rows: list = _cached_table("fe_mon", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "FieldEventMonsterTable.jsonl")))
    gid = int(group_id or 0)
    return [dict(r) for r in rows if not gid or int(r.get("GroupId") or 0) == gid]


def adventure_group_buff_map() -> dict[int, dict]:
    """加载并缓存 AdventuregroupBuffTable.jsonl（CollectionBuffId -> {StatType, StatValue}）。"""
    tbl: dict = _cached_table(
        "adv_group_buff",
        lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "AdventuregroupBuffTable.jsonl")),
    )
    return tbl

