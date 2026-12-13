# -*- coding: utf-8 -*-
"""卡带、主线任务、地图激活与场景探索拾取领域服务。"""
from __future__ import annotations

import json

import gamedata
import packdata
import starter
from config import config
from store.repos import account_repo, economy_repo, world_repo
from store.uow import UnitOfWork

from . import economy, roster

REQUIRED_PACKS = (1, 21)
UNLOCK_COUNT = 9999


def unlock_all_enabled() -> bool:
    try:
        from config import state_mode
        if state_mode() == "fresh":
            return False
    except Exception:
        pass
    try:
        import live_ops
        ov = live_ops.get_overrides().get("unlock_all")
        if ov is not None:
            return bool(ov)
    except Exception:
        pass
    return bool(config.get("progress.unlock_all", True))


def current_pack(account_id: int | None = None) -> int:
    if not account_id:
        account_id = account_repo.current_account_id()
    acct = account_repo.get_account_by_id(int(account_id)) if account_id else None
    if acct and int(acct.get("last_play_pack") or 0):
        return int(acct["last_play_pack"])
    return 21


def _parse_pos(position: str) -> dict | None:
    try:
        d = json.loads(position)
        return d if isinstance(d, dict) else None
    except Exception:
        return None


def _map_id(position: str) -> int:
    d = _parse_pos(position)
    return int(d.get("MapId") or 0) if d else 0


def _pos_brief(position: str) -> str:
    d = _parse_pos(position)
    if not d:
        return "(invalid)"
    p = d.get("PlayerPosition")
    if isinstance(p, dict):
        return f"({p.get('x', 0)},{p.get('y', 0)},{p.get('z', 0)})"
    return "(none)"


def _is_synthetic_zero_position(position: str) -> bool:
    d = _parse_pos(position)
    if not d:
        return True
    if int(d.get("MapId") or 0) <= 0:
        return False
    p = d.get("PlayerPosition")
    if not isinstance(p, dict):
        return True
    is_origin = float(p.get("x") or 0) == 0.0 and float(p.get("y") or 0) == 0.0 and float(p.get("z") or 0) == 0.0
    return is_origin and d.get("ColleaguePositions") is None


def _ensure_pack(account_id: int, pack_id: int) -> dict:
    row = world_repo.get_pack(account_id, pack_id)
    if row is None:
        row = world_repo.upsert_pack(account_id, pack_id, {
            "is_buy": pack_id in REQUIRED_PACKS,
            "clear_quest_count": 0,
            "position_json": starter.blank_position(0),
            "position_saved": False,
        })
    elif not row.get("is_buy") and pack_id in REQUIRED_PACKS:
        row = dict(row)
        row["is_buy"] = True
        row = world_repo.upsert_pack(account_id, pack_id, row)
    active = world_repo.list_active_quests(account_id, pack_id)
    cleared = world_repo.list_cleared_quest_ids(account_id, pack_id)
    if not active and not cleared:
        first = starter.first_quest(pack_id)
        if first:
            world_repo.upsert_active_quest(account_id, pack_id, int(first["Id"]), int(first.get("Value") or 0))
    return row


def _merge_bundles(a: dict | None, b: dict | None) -> dict | None:
    """合并两份 RewardDBInfoBundle，不修改原字典。"""
    if not a and not b:
        return None
    out: dict = {}
    for src in (a, b):
        if not src:
            continue
        for k, v in src.items():
            if isinstance(v, list):
                out.setdefault(k, []).extend(v)
            elif k not in out:
                out[k] = v
    return out or None


def buy_pack(account_id: int, pack_id: int) -> tuple[dict, dict]:
    pid = int(pack_id or 0)
    bundle = economy.empty_bundle()
    with UnitOfWork(account_id):
        row = world_repo.get_pack(account_id, pid) if pid else None
        if pid:
            if row is None:
                row = world_repo.upsert_pack(account_id, pid, {"is_buy": True, "clear_quest_count": 0})
                print(f"[PackBuy] account={account_id} 解锁卡带 pack={pid}")
            elif not row.get("is_buy"):
                row["is_buy"] = True
                row = world_repo.upsert_pack(account_id, pid, row)
            if economy_repo.grant_once(account_id, "pack_buy", pid):
                entries = gamedata.pack_buy_rewards(pid)
                if entries:
                    bundle = economy.grant_rewards(account_id, entries, source=f"pack_buy pack={pid}")
    pack_dto = {
        "Id": pid,
        "ClearQuestCount": UNLOCK_COUNT if unlock_all_enabled() else int((row or {}).get("clear_quest_count") or 0),
        "IsBuy": True,
    }
    return pack_dto, bundle


def unlock_all_packs(account_id: int) -> int:
    existing = {int(p["pack_id"]): dict(p) for p in world_repo.list_packs(account_id)}
    target_ids: set[int] = set(existing)
    for pid, row in (gamedata._pack_table() or {}).items():
        if 0 < int(pid) < 10000 and not (row or {}).get("PackHide"):
            target_ids.add(int(pid))
    with UnitOfWork(account_id):
        for pid in sorted(target_ids):
            p = existing.get(pid) or {}
            p["clear_quest_count"] = UNLOCK_COUNT
            p["is_buy"] = True
            world_repo.upsert_pack(account_id, pid, p)
    return len(target_ids)


def enter_pack(account_id: int, pack_id: int | None) -> tuple[int, dict | None, list[dict]]:
    """进入卡带：初始化状态、更新 current_pack、同步临时同伴，并发放首次进入 150 钻奖励。"""
    entry_pack = int(pack_id or 0) or current_pack(account_id)
    with UnitOfWork(account_id):
        ps = _ensure_pack(account_id, entry_pack)
        pos = str(ps.get("position_json") or "")
        if not ps.get("position_saved") and _is_synthetic_zero_position(pos):
            world_repo.update_pack_position(account_id, entry_pack, starter.blank_position(0), False)
        account_repo.set_last_play_pack(account_id, entry_pack)

        bundle: dict | None = None
        if economy_repo.grant_once(account_id, "pack_entry", entry_pack):
            res = economy.grant_rewards(
                account_id, [{"Type": 3, "Id": 0, "Count": 150}],
                source=f"pack_entry pack={entry_pack}",
            )
            bundle = {
                "ItemInfo": res.get("ItemInfo") or [],
                "ViewItemInfo": [{"Type": 3, "Id": 0, "Count": 150}],
            }
            print(f"[PackInGameInfo] 首次进入奖励: pack={entry_pack} -> {res.get('ItemInfo')}")
        if economy_repo.grant_once(account_id, "pack_buy", entry_pack):
            buy_entries = gamedata.pack_buy_rewards(entry_pack)
            if buy_entries:
                buy_res = economy.grant_rewards(
                    account_id, buy_entries,
                    source=f"pack_buy(enter) pack={entry_pack}",
                )
                bundle = _merge_bundles(bundle, buy_res)
                print(f"[PackInGameInfo] 补发卡带购买奖励: pack={entry_pack} -> {buy_res.get('ItemInfo')}")
        active_quests = world_repo.list_active_quests(account_id, entry_pack)
        active_main = next(
            (q for q in active_quests if starter.quest_type(entry_pack, int(q["Id"])) == 0),
            active_quests[0] if active_quests else None,
        )
        active_qid = int(active_main["Id"]) if active_main else 0
        active_temps, _, _ = roster.sync_temp_story_chars(account_id, entry_pack, active_qid)
    return entry_pack, bundle, active_temps


def save_position(account_id: int, pack_id: int, position: str) -> None:
    pid = int(pack_id or 0) or current_pack(account_id)
    new_map = _map_id(position)
    if position and new_map > 0:
        with UnitOfWork(account_id):
            ps = _ensure_pack(account_id, pid)
            old_map = _map_id(str(ps.get("position_json") or ""))
            world_repo.update_pack_position(account_id, pid, position, True)
            print(f"[SaveUserPosition] pack={pid} map {old_map} -> {new_map} pos={_pos_brief(position)}")
    elif position:
        print(f"[SaveUserPosition] 忽略无效位置 pack={pid} map={new_map} pos={_pos_brief(position)}")


def update_quest(account_id: int, pack_id: int, quest_id: int, quest_values: list[int]) -> dict:
    pid = int(pack_id or 0) or current_pack(account_id)
    qid = int(quest_id or 0)
    vals = [int(v) for v in (quest_values or [])]
    if not qid:
        return economy.empty_bundle()
    bundle: dict | None = None
    with UnitOfWork(account_id):
        _ensure_pack(account_id, pid)
        existing = next((q for q in world_repo.list_active_quests(account_id, pid) if int(q["Id"]) == qid), {})
        ctype = starter.quest_condition_type(pid, qid)
        if ctype in starter.OBJECT_ID_CONDITION_TYPES:
            ids = list(existing.get("ObjectId") or [])
            for v in vals:
                if v not in ids:
                    ids.append(v)
            world_repo.upsert_active_quest(account_id, pid, qid, value=existing.get("Value", 0), object_ids=ids)
        elif vals:
            world_repo.upsert_active_quest(account_id, pid, qid, value=vals[0], object_ids=existing.get("ObjectId"))
        else:
            world_repo.upsert_active_quest(account_id, pid, qid)
        for v in vals:
            entries = gamedata.field_quest_object_rewards(pid, v)
            if entries and economy_repo.grant_once(account_id, f"quest_obj:{pid}", v):
                res = economy.grant_rewards(account_id, entries, source=f"quest_obj pack{pid}/{v}")
                bundle = _merge_bundles(bundle, res)
    return bundle or economy.empty_bundle()


def clear_quest(account_id: int, pack_id: int, quest_id: int) -> tuple[dict | None, dict, dict | None, list[dict], list[int]]:
    pid = int(pack_id or 0) or current_pack(account_id)
    qid = int(quest_id or 0)
    is_main = starter.quest_type(pid, qid) == 0 if qid else True
    nxt = starter.next_quest(pid, qid) if qid else None
    ending_bundle: dict | None = None
    added_temps: list[dict] = []
    deleted_temp_invens: list[int] = []
    with UnitOfWork(account_id):
        ps = _ensure_pack(account_id, pid)
        if qid:
            world_repo.mark_quest_cleared_and_advance(
                account_id, pid, qid, nxt, clear_other_active=is_main
            )
            world_repo.update_pack_clear_count(account_id, pid, qid)
        if qid and economy_repo.grant_once(account_id, f"quest:{pid}", qid):
            entries = starter.quest_rewards(pid, qid)
            bundle = economy.grant_rewards(account_id, entries, source=f"quest pack{pid}/{qid}") if entries else economy.empty_bundle()
            new_chars = [int(c["InvenIndex"]) for c in (bundle.get("CharInfo") or []) if int(c.get("InvenIndex") or 0)]
            if new_chars:
                roster.promote_story_chars_to_deck(account_id, new_chars)
        else:
            bundle = economy.empty_bundle()
            if qid:
                print(f"[QuestClear] pack={pid} quest={qid} 已发过奖励，跳过")
        if qid and starter.is_terminal_main_quest(pid, qid) and economy_repo.grant_once(account_id, "pack_clear", pid):
            end_entries = gamedata.pack_main_quest_rewards(pid)
            if end_entries:
                ending_bundle = economy.grant_rewards(account_id, end_entries, source=f"pack_clear pack={pid}")
                new_end_chars = [int(c["InvenIndex"]) for c in (ending_bundle.get("CharInfo") or []) if int(c.get("InvenIndex") or 0)]
                if new_end_chars:
                    roster.promote_story_chars_to_deck(account_id, new_end_chars)
            ps_upd = dict(ps)
            ps_upd["is_complete"] = True
            world_repo.upsert_pack(account_id, pid, ps_upd)
        if is_main:
            _, added_temps, deleted_temp_invens = roster.sync_temp_story_chars(
                account_id, pid, int(nxt["Id"]) if nxt else 0
            )
    print(f"[QuestClear] pack={pid} {qid} -> next={nxt.get('Id') if nxt else None} "
          f"rewards={ {k: len(v) for k, v in bundle.items()} }"
          f"{' +ending' if ending_bundle else ''} 已落库")
    return nxt, bundle, ending_bundle, added_temps, deleted_temp_invens


def update_active_map(account_id: int, pack_id: int, map_id: int, active_info: list[str]) -> None:
    pid = int(pack_id or 0) or current_pack(account_id)
    mid = int(map_id or 0)
    if not mid:
        return
    with UnitOfWork(account_id):
        _ensure_pack(account_id, pid)
        action = world_repo.upsert_map_active(account_id, pid, mid, active_info)
        maps = world_repo.list_map_active(account_id, pid)
        print(f"[ActiveMap] pack={pid} map={mid} cells={len(active_info)} ({action}) "
              f"total_maps={[m['MapId'] for m in maps]}")


def record_field_object_reward(account_id: int, pack_id: int, obj_id: int, group_id: int = 0) -> dict:
    pid = int(pack_id or 0) or current_pack(account_id)
    oid = int(obj_id or 0)
    gid = int(group_id or 0)
    bundle = economy.empty_bundle()
    is_new = False
    with UnitOfWork(account_id):
        _ensure_pack(account_id, pid)
        is_new = world_repo.add_field_object(account_id, pid, "reward", oid) if oid else True
        if is_new:
            entries = gamedata.field_object_rewards(pid, oid, gid)
            if entries:
                bundle = economy.grant_rewards(account_id, entries, source=f"field_obj pack{pid}/{oid}")
    print(f"[FieldObjectReward] pack={pid} obj={oid} group={gid} new={is_new} "
          f"rewards={len(bundle.get('ItemInfo') or [])}")
    return bundle


def record_field_object_reward_list(account_id: int, pack_id: int, objects: list[dict]) -> dict:
    """批量场景拾取：按 (PackId, FieldObjectInfo[]) 幂等落库并合并发放 RewardInfoBundle。"""
    pid = int(pack_id or 0) or current_pack(account_id)
    merged: dict | None = None
    granted_objs = 0
    with UnitOfWork(account_id):
        _ensure_pack(account_id, pid)
        for o in (objects or []):
            oid = int(o.get("Id") or 0)
            gid = int(o.get("GroupId") or 0)
            is_new = world_repo.add_field_object(account_id, pid, "reward", oid) if oid else True
            if is_new:
                entries = gamedata.field_object_rewards(pid, oid, gid)
                if entries:
                    res = economy.grant_rewards(account_id, entries, source=f"field_obj_list pack{pid}/{oid}")
                    merged = _merge_bundles(merged, res)
                    granted_objs += 1
    print(f"[FieldObjectRewardList] pack={pid} count={len(objects or [])} granted={granted_objs}")
    return merged or economy.empty_bundle()


def field_monster_reward(account_id: int, pack_id: int, monster_id: int = 0) -> list[dict]:
    """冲刺击杀/场怪直接掉落：按 FieldMonsterTable -> BattleDeckTable 发奖。"""
    pid = int(pack_id or 0) or current_pack(account_id)
    mid = int(monster_id or 0)
    if mid <= 0:
        return []
    deck_id = gamedata.field_monster_deck_id(pid, mid)
    if deck_id <= 0:
        return []
    entries, _ = gamedata.battle_deck_rewards(pid, deck_id)
    if not entries:
        return []
    with UnitOfWork(account_id):
        bundle = economy.grant_rewards(account_id, entries, source=f"field_monster pack{pid}/m{mid}")
    return list(bundle.get("ItemInfo") or [])


def clear_npc_quiz(account_id: int, event_uid: int, group_id: int, quiz_id: int) -> tuple[dict, dict]:
    from store import repo
    euid = int(event_uid or 0)
    gid = int(group_id or 0)
    qid = int(quiz_id or 0)
    bundle = economy.empty_bundle()
    with UnitOfWork(account_id):
        if gid and qid and economy_repo.grant_once(account_id, f"npc_quiz:{gid}", qid):
            entries = gamedata.npc_quiz_rewards(gid, qid)
            if entries:
                bundle = economy.grant_rewards(account_id, entries, source=f"npc_quiz {gid}/{qid}")
        if gid and qid:
            st = dict(repo.get_section(account_id, "qol:npc_quiz") or {})
            items = list(st.get("cleared") or [])
            if not any(int(x.get("EventUid") or 0) == euid and int(x.get("GroupId") or 0) == gid and int(x.get("Id") or 0) == qid for x in items if isinstance(x, dict)):
                items.append({"EventUid": euid, "GroupId": gid, "Id": qid})
                st["cleared"] = items
                repo.save_section(account_id, "qol:npc_quiz", st)
    return bundle, {"EventUid": euid, "GroupId": gid, "Id": qid}


# ------------------------------------------------------------------ Phase 3：任务接取/放弃、狩猎场、碾压、路标、旅馆声望
def accept_quest(account_id: int, pack_id: int, quest_id: int,
                 quest_level: int = 0, quest_opt: int = 0) -> tuple[dict, list[dict], list[dict]]:
    from store.repos import roster_repo
    pid = int(pack_id or 0) or current_pack(account_id)
    qid = int(quest_id or 0)
    with UnitOfWork(account_id):
        ps = _ensure_pack(account_id, pid)
        if quest_level or quest_opt:
            ps_upd = dict(ps)
            if quest_level:
                ps_upd["quest_level"] = int(quest_level)
            if quest_opt:
                ps_upd["quest_opt"] = int(quest_opt)
            world_repo.upsert_pack(account_id, pid, ps_upd)
        added_temps: list[dict] = []
        if qid:
            world_repo.upsert_active_quest(account_id, pid, qid, value=0)
            if starter.quest_type(pid, qid) == 0:
                _, added_temps, _ = roster.sync_temp_story_chars(account_id, pid, qid)
        quest_db = next(
            (q for q in world_repo.list_active_quests(account_id, pid) if int(q["Id"]) == qid),
            {"Id": qid, "PackId": pid, "Value": 0},
        )
        deck_rows = roster_repo.list_deck(account_id, "battle")
    return quest_db, added_temps, deck_rows


def give_up_quest(account_id: int, pack_id: int, quest_id: int) -> tuple[int, list[dict], list[int]]:
    from store.repos import roster_repo
    pid = int(pack_id or 0) or current_pack(account_id)
    qid = int(quest_id or 0)
    with UnitOfWork(account_id):
        if qid:
            world_repo.delete_active_quest(account_id, pid, qid)
        deleted_invens: list[int] = []
        if qid and starter.quest_type(pid, qid) == 0:
            active = world_repo.list_active_quests(account_id, pid)
            active_main = next((q for q in active if starter.quest_type(pid, int(q["Id"])) == 0), None)
            _, _, deleted_invens = roster.sync_temp_story_chars(
                account_id, pid, int(active_main["Id"]) if active_main else 0
            )
        deck_rows = roster_repo.list_deck(account_id, "battle")
    return qid, deck_rows, deleted_invens


def list_sub_quest_clears(account_id: int, pack_id: int) -> list[dict]:
    pid = int(pack_id or 0) or current_pack(account_id)
    out: list[dict] = []
    for qid in world_repo.list_cleared_quest_ids(account_id, pid):
        if starter.quest_type(pid, int(qid)) != 0:
            out.append({"PackId": pid, "QuestId": int(qid)})
    return out


def save_retry_battle_skip(account_id: int, pack_id: int, is_skip: bool) -> bool:
    from store import repo
    pid = int(pack_id or 0) or current_pack(account_id)
    with UnitOfWork(account_id):
        d = dict(repo.get_section(account_id, "world:retry_skip") or {})
        d[str(pid)] = bool(is_skip)
        repo.save_section(account_id, "world:retry_skip", d)
    return bool(is_skip)


def _hg_monsters(row: dict) -> list[dict]:
    monsters = [{"MonsterId": int(m), "ActiveFlag": False} for m in (row.get("MonsterId") or []) if int(m)]
    boss = int(row.get("BossId") or 0)
    if boss:
        monsters.append({"MonsterId": boss, "ActiveFlag": False})
    return monsters


def get_hunting_ground_state(account_id: int, pack_id: int) -> dict | None:
    from store import repo
    pid = int(pack_id or 0)
    rows = packdata.table_rows(pid, "HuntingGroundTable")
    if not rows:
        return None
    rows = sorted(rows, key=lambda d: int(d.get("Id") or 0))
    saved = (repo.get_section(account_id, "world:hunting_ground") or {}).get(str(pid)) or {}
    saved_cur = int(saved.get("CurrentId") or 0)
    cur_row = next((r for r in rows if int(r.get("Id") or 0) == saved_cur), rows[0])
    cur_id = int(cur_row.get("Id") or 0)
    highest_id = max(int(saved.get("HighestId") or 0), int(rows[-1].get("Id") or 0))
    return {
        "CurrentId": cur_id,
        "HighestId": highest_id,
        "PackId": pid,
        "MonsterInfo": _hg_monsters(cur_row),
        "IsAuto": bool(saved.get("IsAuto", False)),
    }


def enter_hunting_ground(account_id: int, pack_id: int, hg_id: int, is_auto: bool) -> list[dict]:
    from store import repo
    pid = int(pack_id or 0) or current_pack(account_id)
    rows = sorted(packdata.table_rows(pid, "HuntingGroundTable"), key=lambda d: int(d.get("Id") or 0))
    if not rows:
        return []
    target_row = next((r for r in rows if int(r.get("Id") or 0) == int(hg_id or 0)), rows[0])
    cur_id = int(target_row.get("Id") or 0)
    with UnitOfWork(account_id):
        sec = dict(repo.get_section(account_id, "world:hunting_ground") or {})
        prev = sec.get(str(pid)) or {}
        sec[str(pid)] = {
            "CurrentId": cur_id,
            "HighestId": max(cur_id, int(prev.get("HighestId") or 0), int(rows[-1].get("Id") or 0)),
            "IsAuto": bool(is_auto),
        }
        repo.save_section(account_id, "world:hunting_ground", sec)
    return _hg_monsters(target_row)


def overwhelm(account_id: int, monsters: list[dict], quest_updates: list[dict]) -> dict:
    from store.repos import roster_repo
    pid = current_pack(account_id)
    all_entries: list[dict] = []
    out_monsters: list[dict] = []
    updated_qids: list[int] = []
    with UnitOfWork(account_id):
        for m in (monsters or []):
            mid = int(m.get("MonsterId") or m.get("Id") or 0)
            deck_id = int(m.get("BattleDeck") or 0) or (gamedata.field_monster_deck_id(pid, mid) if mid else 0)
            if deck_id > 0:
                entries, _ = gamedata.battle_deck_rewards(pid, deck_id)
                all_entries.extend(entries)
            if mid:
                out_monsters.append({"MonsterId": mid, "BattleDeck": deck_id, "ActiveFlag": True})
        for qu in (quest_updates or []):
            qid = int(qu.get("QuestId") or qu.get("Id") or 0)
            q_pid = int(qu.get("PackId") or 0) or pid
            vals = [int(v) for v in (qu.get("QuestValue") or [])]
            if qid:
                update_quest(account_id, q_pid, qid, vals)
                if qid not in updated_qids:
                    updated_qids.append(qid)
        bundle = economy.grant_rewards(account_id, all_entries, source=f"overwhelm pack{pid}") if all_entries else economy.empty_bundle()
        chars = roster_repo.list_chars(account_id)
    return {
        "MonsterInfo": out_monsters,
        "UpdateQuestId": updated_qids,
        "RewardBundle": bundle,
        "CharInfo": [c for c in chars if not gamedata.is_temp_char(int(c.get("Id") or 0))],
    }


def waypoint_save(account_id: int, pack_id: int, waypoint_id: int) -> None:
    from store import repo
    pid = int(pack_id or 0) or current_pack(account_id)
    wid = int(waypoint_id or 0)
    if wid <= 0:
        return
    with UnitOfWork(account_id):
        sec = dict(repo.get_section(account_id, "crud:waypoint") or {})
        arr = [int(x) for x in (sec.get(str(pid)) or []) if int(x)]
        if wid not in arr:
            arr.append(wid)
            sec[str(pid)] = sorted(arr)
            repo.save_section(account_id, "crud:waypoint", sec)


def waypoint_ids(account_id: int, pack_id: int) -> list[int]:
    from store import repo
    pid = int(pack_id or 0) or current_pack(account_id)
    if unlock_all_enabled():
        return sorted(packdata.valid_ids(pid, "FieldWaypointTable", "Id"))
    saved = repo.get_section(account_id, "crud:waypoint") or {}
    return sorted({int(x) for x in (saved.get(str(pid)) or []) if int(x)})


def waypoint_use(account_id: int, pack_id: int, start_wid: int, end_wid: int) -> None:
    pid = int(pack_id or 0) or current_pack(account_id)
    with UnitOfWork(account_id):
        if start_wid:
            waypoint_save(account_id, pid, start_wid)
        if end_wid:
            waypoint_save(account_id, pid, end_wid)


def list_reputation(account_id: int) -> list[dict]:
    from store import repo
    sec = repo.get_section(account_id, "world:reputation") or {}
    if isinstance(sec, dict) and sec:
        return [sec[k] for k in sorted(sec, key=lambda x: int(x) if str(x).isdigit() else 0)]
    return []


def pack_reputation_state(account_id: int, pack_id: int) -> int:
    from store import repo
    pid = int(pack_id or 0) or current_pack(account_id)
    sec = repo.get_section(account_id, "world:reputation") or {}
    row = sec.get(str(pid)) or {}
    return int(row.get("State") or 1)


def inn_open(account_id: int, pack_id: int | None = None) -> int:
    from store import repo
    from store.repos import roster_repo
    pid = int(pack_id or 0) or current_pack(account_id)
    with UnitOfWork(account_id):
        for ch in roster_repo.list_chars(account_id):
            crow = gamedata.char_row(int(ch.get("Id") or 0)) or {}
            max_hp = max(100, int(round(float(crow.get("HealthValue") or 100))))
            if int(ch.get("Hp") or 0) < max_hp:
                roster_repo.update_char_fields(account_id, int(ch["InvenIndex"]), hp=max_hp)
        sec = dict(repo.get_section(account_id, "world:reputation") or {})
        if str(pid) not in sec:
            sec[str(pid)] = {"GroupId": pid, "State": 1, "ElapsedSeconds": 0}
            repo.save_section(account_id, "world:reputation", sec)
        return int(sec[str(pid)].get("State") or 1)


def field_object_info(account_id: int, pack_id: int) -> dict:
    pid = int(pack_id or 0) or current_pack(account_id)
    obtained = [
        {"GroupId": 0, "Id": int(oid)}
        for oid in world_repo.list_field_objects(account_id, pid, "reward")
    ]
    return {
        "FieldRewardObtainInfo": obtained,
        "FieldActionObjectInfo": [],
    }


def pack_detail_info(account_id: int, pack_id: int) -> dict:
    pid = int(pack_id or 0) or current_pack(account_id)
    rows = packdata.table_rows(pid, "FieldMonsterTable")
    monsters = []
    for r in rows:
        bd = r.get("BattleDeckId")
        if isinstance(bd, list):
            bd = bd[0] if bd else 0
        monsters.append({
            "MonsterId": int(r.get("Id") or 0),
            "BattleDeck": int(bd or 0),
            "ActiveFlag": False,
        })
    obtained = [
        {"GroupId": 0, "Id": int(oid)}
        for oid in world_repo.list_field_objects(account_id, pid, "reward")
    ]
    researches = world_repo.list_field_objects(account_id, pid, "research")
    return {
        "MonsterInfo": monsters,
        "FieldRewardObtainInfo": obtained,
        "ResearchObjectInfo": researches,
    }


def today_quest_info(account_id: int) -> dict:
    import time
    from store import repo
    from .clock import next_daily_ms as next_daily
    saved = repo.get_section(account_id, "world:today_quest") or {}
    now_ms = int(time.time() * 1000)
    return {
        "QuestInfo": list(saved.get("QuestInfo") or []),
        "ClearQuestIds": [int(x) for x in (saved.get("ClearQuestIds") or [])],
        "TodayEndTime": max(0, (next_daily(now_ms) - now_ms) // 1000),
        "TodayQuestId": [int(x) for x in (saved.get("TodayQuestId") or [])],
    }


def record_field_object_research(account_id: int, pack_id: int, obj_id: int) -> list[dict]:
    pid = int(pack_id or 0) or current_pack(account_id)
    oid = int(obj_id or 0)
    if not oid:
        return []
    with UnitOfWork(account_id):
        _ensure_pack(account_id, pid)
        is_new = world_repo.add_field_object(account_id, pid, "research", oid)
        if is_new:
            entries = gamedata.field_research_rewards(pid, oid)
            if entries:
                bundle = economy.grant_rewards(account_id, entries, source=f"field_research pack{pid}/{oid}")
                return list(bundle.get("ItemInfo") or [])
    return []
