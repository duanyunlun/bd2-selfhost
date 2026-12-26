# -*- coding: utf-8 -*-
"""卡带、主线任务、地图激活与场景探索拾取领域服务。"""
from __future__ import annotations

import json

import gamedata
import packdata
import starter
from config import config
from store import repo
from store.repos import account_repo, economy_repo, world_repo
from store.uow import UnitOfWork

from . import economy, roster

REQUIRED_PACKS = (1, 21)
UNLOCK_COUNT = 9999

SEC_QUEST_LEVELS = "world:quest_levels"
SEC_ACTIVE_LEVEL_QUEST = "world:active_level_quest"
SEC_QUEST_RETRY = "world:quest_retry"
SEC_TODAY_QUEST = "world:today_quest"
SEC_FIELD_MONSTERS = "world:field_monsters"
TODAY_QUEST_PACK_POST_COUNT = 3
TODAY_QUEST_LIMIT_COUNT = 3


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


def _grant_quest_give_items(account_id: int, pack_id: int, quest_id: int) -> list[dict]:
    """发放任务附带的 GiveQuestItemId（Type=13 任务道具，幂等上限 1，并附带图鉴信息）。"""
    q_items = starter.quest_give_item_ids(pack_id, quest_id)
    if not q_items:
        return []
    out: list[dict] = []
    for item_id in q_items:
        if economy_repo.item_count(account_id, 13, item_id) > 0:
            continue
        res = economy_repo.add_item(
            account_id, 13, item_id, 1,
            next_inven_fn=lambda: account_repo.next_inven_index(account_id),
        )
        entry = {
            "InvenIndex": int(res["InvenIndex"]),
            "Id": int(item_id),
            "Type": 13,
            "Count": 1,
        }
        pic = economy._pictorial_entry_for_item(13, item_id)
        if pic:
            entry["PictorialbookInfo"] = pic
        out.append(entry)
    return out


def _ensure_pack(account_id: int, pack_id: int, *, grant_first_give_items: bool = True) -> dict:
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
            if grant_first_give_items:
                _grant_quest_give_items(account_id, pack_id, int(first["Id"]))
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


def pack_db_info_dto(
    p: dict,
    *,
    is_retry: bool | None = None,
    unlock_all: bool | None = None,
) -> dict:
    """将 pack_state 行转换为协议 PackDBInfo DTO。"""
    if unlock_all is None:
        unlock_all = unlock_all_enabled()
    pid = int(p.get("pack_id") or p.get("Id") or 0)
    row: dict = {
        "Id": pid,
        "ClearQuestCount": UNLOCK_COUNT if unlock_all else int(p.get("clear_quest_count") or 0),
    }
    if unlock_all or p.get("is_buy") or pid in REQUIRED_PACKS or int(p.get("clear_quest_count") or 0) > 0:
        row["IsBuy"] = True
    if p.get("is_complete"):
        row["IsPackComplete"] = True
    if p.get("quest_level"):
        row["QuestLevel"] = int(p["quest_level"])
    if p.get("quest_opt"):
        row["QuestOpt"] = int(p["quest_opt"])
    if p.get("sub_quest_count"):
        row["SubQuestCount"] = int(p["sub_quest_count"])
    if p.get("active_time"):
        row["ActiveTime"] = int(p["active_time"])
    if is_retry is not None:
        row["IsRetry"] = bool(is_retry)
    row.update(p.get("extra_pack") or {})
    return row


def list_quest_level_infos(account_id: int) -> list[dict]:
    raw = repo.get_section(account_id, SEC_QUEST_LEVELS) or {}
    if not isinstance(raw, dict):
        return []
    out: list[dict] = []
    for pid_k in sorted(raw, key=lambda x: int(x) if str(x).isdigit() else 0):
        levels = raw.get(pid_k)
        if not isinstance(levels, dict):
            continue
        for lv_k in sorted(levels, key=lambda x: int(x) if str(x).isdigit() else 0):
            entry = levels.get(lv_k)
            if not isinstance(entry, dict):
                continue
            pid = int(entry.get("PackId") or pid_k or 0)
            lv = int(entry.get("QuestLevel") or lv_k or 0)
            if pid <= 0 or lv <= 0:
                continue
            out.append({
                "PackId": pid,
                "QuestLevel": lv,
                "ClearQuest": int(entry.get("ClearQuest") or 0),
                "QuestOpt": int(entry.get("QuestOpt") or 0),
                "IsLevelComplete": bool(entry.get("IsLevelComplete", False)),
            })
    return out


def list_quest_retry_infos(account_id: int) -> list[dict]:
    raw = repo.get_section(account_id, SEC_QUEST_RETRY) or {}
    if not isinstance(raw, dict):
        return []
    out: list[dict] = []
    for pid_k in sorted(raw, key=lambda x: int(x) if str(x).isdigit() else 0):
        entry = raw.get(pid_k)
        if not isinstance(entry, dict):
            continue
        pid = int(entry.get("PackId") or pid_k or 0)
        qid = int(entry.get("QuestId") or 0)
        if pid <= 0 or qid <= 0:
            continue
        out.append({
            "PackId": pid,
            "QuestLevel": int(entry.get("QuestLevel") or 0),
            "QuestId": qid,
            "Value": int(entry.get("Value") or 0),
            "ObjectId": [int(x) for x in (entry.get("ObjectId") or [])],
            "IsBattleSkip": bool(entry.get("IsBattleSkip", False)),
        })
    return out


def get_active_retry_quest(account_id: int, pack_id: int) -> dict | None:
    raw = repo.get_section(account_id, SEC_QUEST_RETRY) or {}
    entry = raw.get(str(int(pack_id or 0))) if isinstance(raw, dict) else None
    if not isinstance(entry, dict) or int(entry.get("QuestId") or 0) <= 0:
        return None
    return {
        "PackId": int(entry.get("PackId") or pack_id),
        "QuestLevel": int(entry.get("QuestLevel") or 0),
        "QuestId": int(entry["QuestId"]),
        "Value": int(entry.get("Value") or 0),
        "ObjectId": [int(x) for x in (entry.get("ObjectId") or [])],
        "IsBattleSkip": bool(entry.get("IsBattleSkip", False)),
    }


def get_active_level_quest(account_id: int, pack_id: int) -> dict | None:
    raw = repo.get_section(account_id, SEC_ACTIVE_LEVEL_QUEST) or {}
    entry = raw.get(str(int(pack_id or 0))) if isinstance(raw, dict) else None
    if not isinstance(entry, dict) or int(entry.get("Id") or 0) <= 0:
        return None
    q: dict = {
        "Id": int(entry["Id"]),
        "PackId": int(entry.get("PackId") or pack_id),
        "Value": int(entry.get("Value") or 0),
        "QuestLevel": int(entry.get("QuestLevel") or 0),
        "QuestOpt": int(entry.get("QuestOpt") or 0),
    }
    oids = [int(x) for x in (entry.get("ObjectId") or [])]
    if oids:
        q["ObjectId"] = oids
    return q


def active_story_quest_level(account_id: int, pack_id: int) -> int:
    """返回指定卡带当前进行中的剧情难度（0=普通, 1=困难, 2=超困难）。"""
    retry_q = get_active_retry_quest(account_id, pack_id)
    if retry_q and int(retry_q.get("QuestLevel") or 0) in (1, 2):
        return int(retry_q["QuestLevel"])
    active_lv = get_active_level_quest(account_id, pack_id)
    if active_lv and int(active_lv.get("QuestLevel") or 0) in (1, 2):
        return int(active_lv["QuestLevel"])
    return 0


def _extract_ticket_ids_from_bundle(bundle: dict | None) -> list[int]:
    if not bundle:
        return []
    return [
        int(it.get("Id") or 0)
        for it in (bundle.get("ItemInfo") or [])
        if int(it.get("Type") or 0) == 19 and int(it.get("Id") or 0) > 0
    ]


def unlock_packs_for_tickets(account_id: int, ticket_ids) -> list[dict]:
    """按持有的 Type=19 票券解锁对应 ContentOpenTable (GroupId=1) 可见卡带。"""
    target_pids = gamedata.content_open_packs_for_tickets(ticket_ids)
    if not target_pids:
        return []
    unlocked_rows: list[dict] = []
    for pid in target_pids:
        existing = world_repo.get_pack(account_id, pid)
        if existing is None:
            row = world_repo.upsert_pack(account_id, pid, {
                "is_buy": True,
                "clear_quest_count": 0,
                "position_json": starter.blank_position(0),
                "position_saved": False,
            })
            unlocked_rows.append(row)
        elif not existing.get("is_buy"):
            upd = dict(existing)
            upd["is_buy"] = True
            row = world_repo.upsert_pack(account_id, pid, upd)
            unlocked_rows.append(row)
    if unlocked_rows:
        print(f"[PackUnlock] account={account_id} tickets -> unlock {[int(r.get('pack_id') or 0) for r in unlocked_rows]}")
    return unlocked_rows


def _unlock_next_pack_state(account_id: int, pack_id: int) -> dict | None:
    """当 pack_id 通关后，按 PackTable.NextPackId 解锁下一张卡带并返回其 pack_state 行。"""
    next_pid = gamedata.next_pack_id(pack_id)
    if next_pid <= 0:
        return None
    next_row = world_repo.get_pack(account_id, next_pid)
    if next_row is None:
        next_row = world_repo.upsert_pack(account_id, next_pid, {
            "is_buy": True,
            "clear_quest_count": 0,
            "position_json": starter.blank_position(0),
            "position_saved": False,
        })
        print(f"[PackUnlock] account={account_id} cleared pack={pack_id} -> unlock next_pack={next_pid}")
    elif not next_row.get("is_buy"):
        upd = dict(next_row)
        upd["is_buy"] = True
        next_row = world_repo.upsert_pack(account_id, next_pid, upd)
    return next_row


def sync_unlocked_next_packs(account_id: int) -> list[int]:
    """登录自检：修复旧档已通关但未标 is_complete / clobbered clear_quest_count 的卡带并补发/解锁 NextPackId。"""
    unlocked: list[int] = []
    with UnitOfWork(account_id):
        packs = world_repo.list_packs(account_id)
        for p in packs:
            pid = int(p.get("pack_id") or 0)
            if pid <= 0:
                continue
            term_qid = starter.terminal_main_quest_id(pid)
            cleared = world_repo.list_cleared_quest_ids(account_id, pid)
            cur = dict(p)
            dirty = False
            if term_qid > 0 and term_qid in cleared:
                if not cur.get("is_complete"):
                    cur["is_complete"] = True
                    dirty = True
                if int(cur.get("clear_quest_count") or 0) < term_qid:
                    cur["clear_quest_count"] = term_qid
                    dirty = True
            if dirty:
                cur = world_repo.upsert_pack(account_id, pid, cur)
            if cur.get("is_complete") and int(cur.get("quest_level") or 0) >= 1 and not get_active_level_quest(account_id, pid):
                active_main = next(
                    (q for q in world_repo.list_active_quests(account_id, pid) if starter.quest_type(pid, int(q["Id"])) == 0),
                    None,
                )
                if active_main is not None:
                    mqid = int(active_main["Id"])
                    qlv = int(cur.get("quest_level") or 0)
                    qopt = int(cur.get("quest_opt") or 0)
                    alv_sec = dict(repo.get_section(account_id, SEC_ACTIVE_LEVEL_QUEST) or {})
                    migrated_q = {
                        "Id": mqid,
                        "PackId": pid,
                        "Value": int(active_main.get("Value") or 0),
                        "QuestLevel": qlv,
                        "QuestOpt": qopt,
                    }
                    if active_main.get("ObjectId"):
                        migrated_q["ObjectId"] = list(active_main["ObjectId"])
                    alv_sec[str(pid)] = migrated_q
                    repo.save_section(account_id, SEC_ACTIVE_LEVEL_QUEST, alv_sec)

                    ql_sec = dict(repo.get_section(account_id, SEC_QUEST_LEVELS) or {})
                    pack_levels = dict(ql_sec.get(str(pid)) or {})
                    if str(qlv) not in pack_levels:
                        pack_levels[str(qlv)] = {
                            "PackId": pid,
                            "QuestLevel": qlv,
                            "ClearQuest": max(0, mqid - 1),
                            "QuestOpt": qopt,
                            "IsLevelComplete": False,
                        }
                        ql_sec[str(pid)] = pack_levels
                        repo.save_section(account_id, SEC_QUEST_LEVELS, ql_sec)

                    # 恢复被旧版 QuestAccept 改写为 is_cleared=0 的普通任务通关态
                    world_repo.mark_quest_cleared_and_advance(account_id, pid, mqid, None, clear_other_active=False)
            if cur.get("is_complete") and term_qid > 0:
                missing_tickets = [
                    e for e in starter.quest_rewards(pid, term_qid, quest_level=0)
                    if int(e.get("Type") or 0) == 19
                    and economy_repo.item_count(account_id, 19, int(e.get("Id") or 0)) <= 0
                ]
                if missing_tickets:
                    economy.grant_rewards(account_id, missing_tickets, source=f"backfill_pack_ticket pack={pid}")
                next_pid = gamedata.next_pack_id(pid)
                if next_pid > 0:
                    existed = world_repo.get_pack(account_id, next_pid)
                    if existed is None or not existed.get("is_buy"):
                        _unlock_next_pack_state(account_id, pid)
                        unlocked.append(next_pid)
            if cur.get("is_complete"):
                missing_buy_tickets = [
                    e for e in gamedata.pack_buy_rewards(pid)
                    if int(e.get("Type") or 0) == 19
                    and economy_repo.item_count(account_id, 19, int(e.get("Id") or 0)) <= 0
                ]
                if missing_buy_tickets:
                    economy.grant_rewards(account_id, missing_buy_tickets, source=f"backfill_pack_buy_ticket pack={pid}")
        owned_tids = [
            int(it.get("Id") or 0)
            for it in economy_repo.list_items(account_id)
            if int(it.get("Type") or 0) == 19 and int(it.get("Count") or 0) > 0 and int(it.get("Id") or 0) > 0
        ]
        if owned_tids:
            for row in unlock_packs_for_tickets(account_id, owned_tids):
                rpid = int(row.get("pack_id") or 0)
                if rpid > 0 and rpid not in unlocked:
                    unlocked.append(rpid)
        backfill_reputation_from_today_quests(account_id)
    return unlocked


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
                    tids = _extract_ticket_ids_from_bundle(bundle)
                    if tids:
                        unlock_packs_for_tickets(account_id, tids)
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
                tids = _extract_ticket_ids_from_bundle(buy_res)
                if tids:
                    unlock_packs_for_tickets(account_id, tids)
                bundle = _merge_bundles(bundle, buy_res)
                print(f"[PackInGameInfo] 补发卡带购买奖励: pack={entry_pack} -> {buy_res.get('ItemInfo')}")
        retry_q = get_active_retry_quest(account_id, entry_pack)
        active_lv = get_active_level_quest(account_id, entry_pack)
        active_quests = world_repo.list_active_quests(account_id, entry_pack)
        active_main = next(
            (q for q in active_quests if starter.quest_type(entry_pack, int(q["Id"])) == 0),
            active_quests[0] if active_quests else None,
        )
        if retry_q:
            active_qid = int(retry_q["QuestId"])
        elif active_lv:
            active_qid = int(active_lv["Id"])
        else:
            active_qid = int(active_main["Id"]) if active_main else 0
        active_temps, _, _ = roster.sync_temp_story_chars(account_id, entry_pack, active_qid)
        from . import mission_tracker
        mission_tracker.safe_record(account_id, 204, sub_type=entry_pack, set_value=1)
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
        if starter.is_today_quest(qid):
            tq_row = starter.today_quest_row(qid) or {}
            tq_pid = int(tq_row.get("PackId") or 0) or pid
            ctype = int(tq_row.get("ConditionType") or 0)
            st = _ensure_today_quest_state(account_id)
            qlist = [dict(q) for q in (st.get("QuestInfo") or [])]
            found = False
            for idx, cur in enumerate(qlist):
                if int(cur.get("Id") or 0) == qid:
                    if ctype in starter.OBJECT_ID_CONDITION_TYPES:
                        ids = [int(x) for x in (cur.get("ObjectId") or [])]
                        for v in vals:
                            if v not in ids:
                                ids.append(v)
                        cur["ObjectId"] = ids
                    elif vals:
                        cur["Value"] = vals[0]
                    cur["PackId"] = tq_pid
                    qlist[idx] = cur
                    found = True
                    break
            if not found:
                new_q: dict = {"Id": qid, "PackId": tq_pid, "Value": 0}
                if ctype in starter.OBJECT_ID_CONDITION_TYPES:
                    new_q["ObjectId"] = list(dict.fromkeys(vals))
                elif vals:
                    new_q["Value"] = vals[0]
                qlist.append(new_q)
            st["QuestInfo"] = qlist
            repo.save_section(account_id, SEC_TODAY_QUEST, st)
            for v in vals:
                entries = gamedata.field_quest_object_rewards(tq_pid, v)
                if entries and economy_repo.grant_once(account_id, f"quest_obj:{tq_pid}", v):
                    res = economy.grant_rewards(account_id, entries, source=f"quest_obj pack{tq_pid}/{v}")
                    bundle = _merge_bundles(bundle, res)
            return bundle or economy.empty_bundle()
        _ensure_pack(account_id, pid)
        ctype = starter.quest_condition_type(pid, qid)
        retry_q = get_active_retry_quest(account_id, pid)
        active_lv = get_active_level_quest(account_id, pid)
        if retry_q and int(retry_q["QuestId"]) == qid:
            sec = dict(repo.get_section(account_id, SEC_QUEST_RETRY) or {})
            cur = dict(retry_q)
            if ctype in starter.OBJECT_ID_CONDITION_TYPES:
                ids = list(cur.get("ObjectId") or [])
                for v in vals:
                    if v not in ids:
                        ids.append(v)
                cur["ObjectId"] = ids
            elif vals:
                cur["Value"] = vals[0]
            sec[str(pid)] = cur
            repo.save_section(account_id, SEC_QUEST_RETRY, sec)
        elif active_lv and int(active_lv["Id"]) == qid:
            sec = dict(repo.get_section(account_id, SEC_ACTIVE_LEVEL_QUEST) or {})
            cur = dict(active_lv)
            if ctype in starter.OBJECT_ID_CONDITION_TYPES:
                ids = list(cur.get("ObjectId") or [])
                for v in vals:
                    if v not in ids:
                        ids.append(v)
                cur["ObjectId"] = ids
            elif vals:
                cur["Value"] = vals[0]
            sec[str(pid)] = cur
            repo.save_section(account_id, SEC_ACTIVE_LEVEL_QUEST, sec)
        else:
            existing = next((q for q in world_repo.list_active_quests(account_id, pid) if int(q["Id"]) == qid), {})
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


def _promote_char_rewards(account_id: int, bundle: dict | None) -> None:
    if not bundle:
        return
    new_chars = [int(c["InvenIndex"]) for c in (bundle.get("CharInfo") or []) if int(c.get("InvenIndex") or 0)]
    if new_chars:
        roster.promote_story_chars_to_deck(account_id, new_chars)


def clear_quest(
    account_id: int,
    pack_id: int,
    quest_id: int,
    quest_opt: int = 0,
) -> tuple[dict | None, dict, dict | None, list[dict], list[int], dict | None, list[dict], dict | None, list[dict], list[dict]]:
    pid = int(pack_id or 0) or current_pack(account_id)
    qid = int(quest_id or 0)
    qopt_req = int(quest_opt or 0)
    is_main = starter.quest_type(pid, qid) == 0 if qid else True
    is_terminal = bool(qid and is_main and starter.is_terminal_main_quest(pid, qid))
    nxt_raw = starter.next_quest(pid, qid) if qid else None
    nxt_out: dict | None = nxt_raw
    bundle = economy.empty_bundle()
    ending_bundle: dict | None = None
    added_temps: list[dict] = []
    deleted_temp_invens: list[int] = []
    quest_level_info: dict | None = None
    pack_infos: list[dict] = []
    retry_info: dict | None = None
    give_items: list[dict] = []
    reputation_infos: list[dict] = []

    with UnitOfWork(account_id):
        if qid and starter.is_today_quest(qid):
            tq_row = starter.today_quest_row(qid) or {}
            tq_pid = int(tq_row.get("PackId") or 0) or pid
            st = _ensure_today_quest_state(account_id)
            week_key = str(st.get("week_key") or "")
            qlist = [dict(q) for q in (st.get("QuestInfo") or []) if int(q.get("Id") or 0) != qid]
            cleared_ids = [int(x) for x in (st.get("ClearQuestIds") or [])]
            if qid not in cleared_ids:
                cleared_ids.append(qid)
            nxt_tq = starter.today_quest_next(qid)
            if nxt_tq is not None:
                nxt_tq["PackId"] = tq_pid
                if not any(int(q.get("Id") or 0) == int(nxt_tq["Id"]) for q in qlist):
                    qlist.append(dict(nxt_tq))
                give_items = _grant_quest_give_items(account_id, tq_pid, int(nxt_tq["Id"]))
            st["QuestInfo"] = qlist
            st["ClearQuestIds"] = cleared_ids
            repo.save_section(account_id, SEC_TODAY_QUEST, st)

            if economy_repo.grant_once(account_id, f"today_quest:{week_key}", qid):
                entries = starter.today_quest_rewards(qid)
                if entries:
                    bundle = economy.grant_rewards(account_id, entries, source=f"today_quest {week_key}/{qid}")
                    _promote_char_rewards(account_id, bundle)

            if nxt_tq is None:
                rep_id = int(tq_row.get("ReputationCompleteId") or 0)
                if rep_id > 0:
                    rep_dto = _set_reputation_good(account_id, tq_pid, rep_id, backfilled_week=week_key)
                    reputation_infos.append(rep_dto)
                from . import mission_tracker
                mission_tracker.safe_record(account_id, 1, 1)
            print(f"[TodayQuestClear] pack={tq_pid} {qid} -> next={nxt_tq.get('Id') if nxt_tq else None} "
                  f"rewards={ {k: len(v) for k, v in bundle.items()} }")
            return nxt_tq, bundle, None, [], [], None, [], None, give_items, reputation_infos

        ps = _ensure_pack(account_id, pid)
        retry_q = get_active_retry_quest(account_id, pid) if is_main else None
        active_lv = get_active_level_quest(account_id, pid) if is_main else None

        # Branch 1: 重播模式 (IsRetry=True) — 只要处于重播中，任何主线结算都绝不可落入普通分支
        if retry_q and qid:
            rlv = int(retry_q.get("QuestLevel") or 0)
            skip = bool(retry_q.get("IsBattleSkip", False))
            cur_retry_qid = int(retry_q["QuestId"])
            if cur_retry_qid != qid and not is_terminal:
                # 重复重发已结算任务的包：幂等返回当前重播进度，不倒退也不污染普通主线
                retry_info = dict(retry_q)
                nxt_out = {"Id": cur_retry_qid, "PackId": pid, "Value": int(retry_q.get("Value") or 0), "QuestLevel": rlv}
                _, added_temps, deleted_temp_invens = roster.sync_temp_story_chars(account_id, pid, cur_retry_qid)
                return nxt_out, bundle, ending_bundle, added_temps, deleted_temp_invens, quest_level_info, pack_infos, retry_info, give_items, reputation_infos
            retry_sec = dict(repo.get_section(account_id, SEC_QUEST_RETRY) or {})
            if nxt_raw and not is_terminal:
                nqid = int(nxt_raw["Id"])
                updated_retry = {
                    "PackId": pid,
                    "QuestLevel": rlv,
                    "QuestId": nqid,
                    "Value": 0,
                    "ObjectId": [],
                    "IsBattleSkip": skip,
                }
                retry_sec[str(pid)] = updated_retry
                repo.save_section(account_id, SEC_QUEST_RETRY, retry_sec)
                retry_info = dict(updated_retry)
                nxt_out = {"Id": nqid, "PackId": pid, "Value": 0, "QuestLevel": rlv}
            else:
                retry_sec.pop(str(pid), None)
                repo.save_section(account_id, SEC_QUEST_RETRY, retry_sec)
                retry_info = {
                    "PackId": pid,
                    "QuestLevel": rlv,
                    "QuestId": 0,
                    "Value": 0,
                    "ObjectId": [],
                    "IsBattleSkip": skip,
                }
                nxt_out = None
                ps_now = world_repo.get_pack(account_id, pid) or ps
                pack_infos.append(pack_db_info_dto(ps_now, is_retry=False))
            _, added_temps, deleted_temp_invens = roster.sync_temp_story_chars(
                account_id, pid, int(nxt_out["Id"]) if nxt_out else 0
            )
            return nxt_out, bundle, ending_bundle, added_temps, deleted_temp_invens, quest_level_info, pack_infos, retry_info, give_items, reputation_infos

        # Branch 2: 困难 / 超困难模式 (QuestLevel >= 1)
        is_hard_run = bool(
            is_main
            and qid
            and active_lv
            and int(active_lv.get("QuestLevel") or 0) >= 1
            and (int(active_lv["Id"]) == qid or ps.get("is_complete"))
        )
        if is_hard_run and active_lv is not None:
            lv = int(active_lv["QuestLevel"])
            qopt = qopt_req or int(active_lv.get("QuestOpt") or 0)
            cur_alv_qid = int(active_lv["Id"])
            if qid < cur_alv_qid and not is_terminal:
                # 重复重发更早困难任务的包：幂等返回当前困难进度，不倒退 active_level_quest
                ql_sec = dict(repo.get_section(account_id, SEC_QUEST_LEVELS) or {})
                prev_ql = dict((ql_sec.get(str(pid)) or {}).get(str(lv)) or {})
                quest_level_info = dict(prev_ql) if prev_ql else {
                    "PackId": pid, "QuestLevel": lv, "ClearQuest": max(0, cur_alv_qid - 1),
                    "QuestOpt": qopt, "IsLevelComplete": False,
                }
                nxt_out = dict(active_lv)
                _, added_temps, deleted_temp_invens = roster.sync_temp_story_chars(account_id, pid, cur_alv_qid)
                return nxt_out, bundle, ending_bundle, added_temps, deleted_temp_invens, quest_level_info, pack_infos, retry_info, give_items, reputation_infos
            alv_sec = dict(repo.get_section(account_id, SEC_ACTIVE_LEVEL_QUEST) or {})
            if nxt_raw and not is_terminal:
                nqid = int(nxt_raw["Id"])
                nxt_out = {"Id": nqid, "PackId": pid, "Value": 0, "QuestLevel": lv, "QuestOpt": qopt}
                alv_sec[str(pid)] = dict(nxt_out)
            else:
                nxt_out = None
                alv_sec.pop(str(pid), None)
            repo.save_section(account_id, SEC_ACTIVE_LEVEL_QUEST, alv_sec)

            ql_sec = dict(repo.get_section(account_id, SEC_QUEST_LEVELS) or {})
            pack_levels = dict(ql_sec.get(str(pid)) or {})
            prev_ql = dict(pack_levels.get(str(lv)) or {})
            ql_entry = {
                "PackId": pid,
                "QuestLevel": lv,
                "ClearQuest": max(int(prev_ql.get("ClearQuest") or 0), qid),
                "QuestOpt": qopt,
                "IsLevelComplete": bool(prev_ql.get("IsLevelComplete", False)) or is_terminal,
            }
            pack_levels[str(lv)] = ql_entry
            ql_sec[str(pid)] = pack_levels
            repo.save_section(account_id, SEC_QUEST_LEVELS, ql_sec)
            quest_level_info = dict(ql_entry)

            ps_fresh = world_repo.get_pack(account_id, pid) or ps
            ps_upd = dict(ps_fresh)
            ps_upd["quest_level"] = max(int(ps_fresh.get("quest_level") or 0), lv)
            ps_upd["quest_opt"] = qopt
            ps_fresh = world_repo.upsert_pack(account_id, pid, ps_upd)

            if economy_repo.grant_once(account_id, f"quest:{pid}:L{lv}", qid):
                entries = starter.quest_rewards(pid, qid, quest_level=lv)
                if entries:
                    bundle = economy.grant_rewards(account_id, entries, source=f"quest pack{pid}/L{lv}/{qid}")
                    _promote_char_rewards(account_id, bundle)

            if is_terminal:
                if economy_repo.grant_once(account_id, f"pack_clear:L{lv}", pid):
                    end_entries = gamedata.pack_main_quest_rewards(pid, quest_level=lv)
                    if end_entries:
                        ending_bundle = economy.grant_rewards(account_id, end_entries, source=f"pack_clear pack={pid}/L{lv}")
                        _promote_char_rewards(account_id, ending_bundle)
                pack_infos.append(pack_db_info_dto(ps_fresh, is_retry=False))

            _, added_temps, deleted_temp_invens = roster.sync_temp_story_chars(
                account_id, pid, int(nxt_out["Id"]) if nxt_out else 0
            )
            print(f"[QuestClear] pack={pid} L{lv} {qid} -> next={nxt_out.get('Id') if nxt_out else None} "
                  f"rewards={ {k: len(v) for k, v in bundle.items()} }"
                  f"{' +ending' if ending_bundle else ''} 已落库")
            return nxt_out, bundle, ending_bundle, added_temps, deleted_temp_invens, quest_level_info, pack_infos, retry_info, give_items, reputation_infos

        # Branch 3: 普通模式 (QuestLevel == 0) 或 支线任务
        if qid:
            world_repo.mark_quest_cleared_and_advance(
                account_id, pid, qid, nxt_raw, clear_other_active=is_main
            )
            if is_main:
                world_repo.update_pack_clear_count(account_id, pid, qid)
            else:
                ps_sub = world_repo.get_pack(account_id, pid) or ps
                ps_sub_upd = dict(ps_sub)
                ps_sub_upd["sub_quest_count"] = count_cleared_sub_quests(account_id, pid)
                world_repo.upsert_pack(account_id, pid, ps_sub_upd)

        if qid and economy_repo.grant_once(account_id, f"quest:{pid}", qid):
            entries = starter.quest_rewards(pid, qid, quest_level=0)
            bundle = economy.grant_rewards(account_id, entries, source=f"quest pack{pid}/{qid}") if entries else economy.empty_bundle()
            _promote_char_rewards(account_id, bundle)
        else:
            bundle = economy.empty_bundle()
            if qid:
                print(f"[QuestClear] pack={pid} quest={qid} 已发过奖励，跳过")

        if nxt_raw and int(nxt_raw.get("Id") or 0) > 0:
            give_items = _grant_quest_give_items(account_id, pid, int(nxt_raw["Id"]))

        if is_terminal:
            if economy_repo.grant_once(account_id, "pack_clear", pid):
                end_entries = gamedata.pack_main_quest_rewards(pid, quest_level=0)
                if end_entries:
                    ending_bundle = economy.grant_rewards(account_id, end_entries, source=f"pack_clear pack={pid}")
                    _promote_char_rewards(account_id, ending_bundle)
            ps_fresh = world_repo.get_pack(account_id, pid) or ps
            ps_upd = dict(ps_fresh)
            ps_upd["clear_quest_count"] = max(int(ps_fresh.get("clear_quest_count") or 0), qid)
            ps_upd["is_complete"] = True
            ps_upd["is_buy"] = True
            ps_fresh = world_repo.upsert_pack(account_id, pid, ps_upd)
            pack_infos.append(pack_db_info_dto(ps_fresh, is_retry=False))
            next_row = _unlock_next_pack_state(account_id, pid)
            if next_row is not None:
                pack_infos.append(pack_db_info_dto(next_row, is_retry=False))

        granted_tids = _extract_ticket_ids_from_bundle(bundle) + _extract_ticket_ids_from_bundle(ending_bundle)
        if granted_tids:
            seen_pids = {int(p.get("Id") or 0) for p in pack_infos}
            for row in unlock_packs_for_tickets(account_id, granted_tids):
                rpid = int(row.get("pack_id") or 0)
                if rpid > 0 and rpid not in seen_pids:
                    pack_infos.append(pack_db_info_dto(row, is_retry=False))
                    seen_pids.add(rpid)

        if is_main:
            _, added_temps, deleted_temp_invens = roster.sync_temp_story_chars(
                account_id, pid, int(nxt_raw["Id"]) if nxt_raw else 0
            )
        from . import mission_tracker
        if qid > 0:
            mission_tracker.safe_record(account_id, 38, sub_type=pid, param=qid, set_value=1)
            if not is_main:
                mission_tracker.safe_record(account_id, 1, 1)
        if is_terminal:
            mission_tracker.safe_record(account_id, 201, sub_type=pid, set_value=1)
    print(f"[QuestClear] pack={pid} {qid} -> next={nxt_out.get('Id') if nxt_out else None} "
          f"rewards={ {k: len(v) for k, v in bundle.items()} }"
          f"{' +ending' if ending_bundle else ''} 已落库")
    return nxt_out, bundle, ending_bundle, added_temps, deleted_temp_invens, quest_level_info, pack_infos, retry_info, give_items, reputation_infos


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
            from . import mission_tracker
            mission_tracker.safe_record(account_id, 3, 1)
            mission_tracker.safe_record(account_id, 219, 1, sub_type=pid)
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
        if granted_objs > 0:
            from . import mission_tracker
            mission_tracker.safe_record(account_id, 3, granted_objs)
            mission_tracker.safe_record(account_id, 219, granted_objs, sub_type=pid)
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
        from . import mission_tracker
        mission_tracker.safe_record(account_id, 5, 1)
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
def accept_quest(
    account_id: int,
    pack_id: int,
    quest_id: int,
    quest_level: int = 0,
    quest_opt: int = 0,
    is_retry: bool = False,
    is_battle_skip: bool = False,
) -> tuple[dict, list[dict], list[dict], dict | None, list[dict]]:
    from store.repos import roster_repo
    pid = int(pack_id or 0) or current_pack(account_id)
    qid = int(quest_id or 0)
    qlevel = int(quest_level or 0)
    qopt = int(quest_opt or 0)
    is_main = starter.quest_type(pid, qid) == 0 if qid else True
    added_temps: list[dict] = []
    retry_info: dict | None = None
    give_items: list[dict] = []

    with UnitOfWork(account_id):
        if qid and starter.is_today_quest(qid):
            tq_row = starter.today_quest_row(qid) or {}
            tq_pid = int(tq_row.get("PackId") or 0) or pid
            st = _ensure_today_quest_state(account_id)
            qlist = [dict(q) for q in (st.get("QuestInfo") or [])]
            cleared_ids = [int(x) for x in (st.get("ClearQuestIds") or [])]
            chain_set = set(starter.today_quest_chain_ids(qid))
            for existing in qlist:
                if int(existing.get("Id") or 0) in chain_set:
                    deck_rows = roster_repo.list_deck(account_id, "battle")
                    return existing, [], deck_rows, None, []
            done_chains = sum(
                1 for cid in cleared_ids
                if int((starter.today_quest_row(cid) or {}).get("NextQuestId") or 0) == 0
            )
            if done_chains + len(qlist) >= TODAY_QUEST_LIMIT_COUNT:
                deck_rows = roster_repo.list_deck(account_id, "battle")
                return {}, [], deck_rows, None, []
            quest_db = {"Id": qid, "PackId": tq_pid, "Value": 0}
            qlist.append(dict(quest_db))
            st["QuestInfo"] = qlist
            repo.save_section(account_id, SEC_TODAY_QUEST, st)
            give_items = _grant_quest_give_items(account_id, tq_pid, qid)
            deck_rows = roster_repo.list_deck(account_id, "battle")
            print(f"[TodayQuestAccept] pack={tq_pid} qid={qid} active={len(qlist)} done={done_chains}")
            return quest_db, [], deck_rows, None, give_items

        ps = _ensure_pack(account_id, pid, grant_first_give_items=(is_retry or qlevel >= 1 or not qid))
        if is_retry and is_main:
            target_qid = qid or int((starter.first_quest(pid) or {}).get("Id") or 1)
            retry_info = {
                "PackId": pid,
                "QuestLevel": qlevel,
                "QuestId": target_qid,
                "Value": 0,
                "ObjectId": [],
                "IsBattleSkip": bool(is_battle_skip),
            }
            retry_sec = dict(repo.get_section(account_id, SEC_QUEST_RETRY) or {})
            retry_sec[str(pid)] = dict(retry_info)
            repo.save_section(account_id, SEC_QUEST_RETRY, retry_sec)

            skip_sec = dict(repo.get_section(account_id, "world:retry_skip") or {})
            skip_sec[str(pid)] = bool(is_battle_skip)
            repo.save_section(account_id, "world:retry_skip", skip_sec)

            _, added_temps, _ = roster.sync_temp_story_chars(account_id, pid, target_qid)
            deck_rows = roster_repo.list_deck(account_id, "battle")
            return {}, added_temps, deck_rows, retry_info, give_items

        if is_main and qlevel >= 1:
            retry_sec = dict(repo.get_section(account_id, SEC_QUEST_RETRY) or {})
            if str(pid) in retry_sec:
                retry_sec.pop(str(pid), None)
                repo.save_section(account_id, SEC_QUEST_RETRY, retry_sec)

            target_qid = qid or int((starter.first_quest(pid) or {}).get("Id") or 1)
            quest_db = {
                "Id": target_qid,
                "PackId": pid,
                "Value": 0,
                "QuestLevel": qlevel,
                "QuestOpt": qopt,
            }
            alv_sec = dict(repo.get_section(account_id, SEC_ACTIVE_LEVEL_QUEST) or {})
            alv_sec[str(pid)] = dict(quest_db)
            repo.save_section(account_id, SEC_ACTIVE_LEVEL_QUEST, alv_sec)

            ql_sec = dict(repo.get_section(account_id, SEC_QUEST_LEVELS) or {})
            pack_levels = dict(ql_sec.get(str(pid)) or {})
            prev_ql = dict(pack_levels.get(str(qlevel)) or {})
            pack_levels[str(qlevel)] = {
                "PackId": pid,
                "QuestLevel": qlevel,
                "ClearQuest": int(prev_ql.get("ClearQuest") or max(0, target_qid - 1)),
                "QuestOpt": qopt,
                "IsLevelComplete": bool(prev_ql.get("IsLevelComplete", False)),
            }
            ql_sec[str(pid)] = pack_levels
            repo.save_section(account_id, SEC_QUEST_LEVELS, ql_sec)

            ps_fresh = world_repo.get_pack(account_id, pid) or ps
            ps_upd = dict(ps_fresh)
            ps_upd["quest_level"] = qlevel
            ps_upd["quest_opt"] = qopt
            world_repo.upsert_pack(account_id, pid, ps_upd)

            _, added_temps, _ = roster.sync_temp_story_chars(account_id, pid, target_qid)
            deck_rows = roster_repo.list_deck(account_id, "battle")
            return quest_db, added_temps, deck_rows, None, give_items

        if is_main:
            retry_sec = dict(repo.get_section(account_id, SEC_QUEST_RETRY) or {})
            if str(pid) in retry_sec:
                retry_sec.pop(str(pid), None)
                repo.save_section(account_id, SEC_QUEST_RETRY, retry_sec)
            alv_sec = dict(repo.get_section(account_id, SEC_ACTIVE_LEVEL_QUEST) or {})
            if str(pid) in alv_sec:
                alv_sec.pop(str(pid), None)
                repo.save_section(account_id, SEC_ACTIVE_LEVEL_QUEST, alv_sec)

        if qid:
            world_repo.upsert_active_quest(account_id, pid, qid, value=0)
            give_items = _grant_quest_give_items(account_id, pid, qid)
            if is_main:
                _, added_temps, _ = roster.sync_temp_story_chars(account_id, pid, qid)
        quest_db = next(
            (dict(q) for q in world_repo.list_active_quests(account_id, pid) if int(q["Id"]) == qid),
            {"Id": qid, "PackId": pid, "Value": 0},
        )
        if qlevel:
            quest_db["QuestLevel"] = qlevel
        if qopt:
            quest_db["QuestOpt"] = qopt
        deck_rows = roster_repo.list_deck(account_id, "battle")
    return quest_db, added_temps, deck_rows, None, give_items


def give_up_quest(account_id: int, pack_id: int, quest_id: int) -> tuple[int, list[dict], list[int], dict | None]:
    from store.repos import roster_repo
    pid = int(pack_id or 0) or current_pack(account_id)
    qid = int(quest_id or 0)
    is_main = starter.quest_type(pid, qid) == 0 if qid else True
    deleted_invens: list[int] = []
    retry_info: dict | None = None

    with UnitOfWork(account_id):
        if qid and starter.is_today_quest(qid):
            st = _ensure_today_quest_state(account_id)
            chain_ids = starter.today_quest_chain_ids(qid)
            chain_set = set(chain_ids)
            terminal_id = chain_ids[-1] if chain_ids else 0
            qlist = [dict(q) for q in (st.get("QuestInfo") or []) if int(q.get("Id") or 0) not in chain_set]
            cleared_ids = [int(x) for x in (st.get("ClearQuestIds") or [])]
            if terminal_id and terminal_id not in cleared_ids:
                cleared_ids = [cid for cid in cleared_ids if cid not in chain_set]
            st["QuestInfo"] = qlist
            st["ClearQuestIds"] = cleared_ids
            repo.save_section(account_id, SEC_TODAY_QUEST, st)
            deck_rows = roster_repo.list_deck(account_id, "battle")
            return qid, deck_rows, [], None

        retry_q = get_active_retry_quest(account_id, pid) if is_main else None
        active_lv = get_active_level_quest(account_id, pid) if is_main else None

        if retry_q and (not qid or int(retry_q["QuestId"]) == qid):
            rlv = int(retry_q.get("QuestLevel") or 0)
            retry_sec = dict(repo.get_section(account_id, SEC_QUEST_RETRY) or {})
            retry_sec.pop(str(pid), None)
            repo.save_section(account_id, SEC_QUEST_RETRY, retry_sec)
            retry_info = {
                "PackId": pid,
                "QuestLevel": rlv,
                "QuestId": 0,
                "Value": 0,
                "ObjectId": [],
                "IsBattleSkip": bool(retry_q.get("IsBattleSkip", False)),
            }
            _, _, deleted_invens = roster.sync_temp_story_chars(account_id, pid, 0)
            deck_rows = roster_repo.list_deck(account_id, "battle")
            return qid or int(retry_q["QuestId"]), deck_rows, deleted_invens, retry_info

        if active_lv and int(active_lv.get("QuestLevel") or 0) >= 1 and (not qid or int(active_lv["Id"]) == qid):
            alv_sec = dict(repo.get_section(account_id, SEC_ACTIVE_LEVEL_QUEST) or {})
            alv_sec.pop(str(pid), None)
            repo.save_section(account_id, SEC_ACTIVE_LEVEL_QUEST, alv_sec)
            ps = world_repo.get_pack(account_id, pid)
            if ps is not None:
                ps_upd = dict(ps)
                ps_upd["quest_level"] = max(0, int(active_lv["QuestLevel"]) - 1)
                world_repo.upsert_pack(account_id, pid, ps_upd)
            _, _, deleted_invens = roster.sync_temp_story_chars(account_id, pid, 0)
            deck_rows = roster_repo.list_deck(account_id, "battle")
            return qid or int(active_lv["Id"]), deck_rows, deleted_invens, None

        if qid:
            world_repo.delete_active_quest(account_id, pid, qid)
        if qid and is_main:
            active = world_repo.list_active_quests(account_id, pid)
            active_main = next((q for q in active if starter.quest_type(pid, int(q["Id"])) == 0), None)
            _, _, deleted_invens = roster.sync_temp_story_chars(
                account_id, pid, int(active_main["Id"]) if active_main else 0
            )
        deck_rows = roster_repo.list_deck(account_id, "battle")
    return qid, deck_rows, deleted_invens, None


def count_cleared_sub_quests(account_id: int, pack_id: int) -> int:
    pid = int(pack_id or 0) or current_pack(account_id)
    return sum(
        1 for qid in world_repo.list_cleared_quest_ids(account_id, pid)
        if starter.quest_type(pid, int(qid)) == 1
    )


def list_sub_quest_clears(account_id: int, pack_id: int) -> list[dict]:
    pid = int(pack_id or 0) or current_pack(account_id)
    return [{"PackId": pid, "SubQuestClearCount": count_cleared_sub_quests(account_id, pid)}]


def save_retry_battle_skip(account_id: int, pack_id: int, is_skip: bool) -> bool:
    pid = int(pack_id or 0) or current_pack(account_id)
    with UnitOfWork(account_id):
        d = dict(repo.get_section(account_id, "world:retry_skip") or {})
        d[str(pid)] = bool(is_skip)
        repo.save_section(account_id, "world:retry_skip", d)
        retry_sec = dict(repo.get_section(account_id, SEC_QUEST_RETRY) or {})
        if isinstance(retry_sec.get(str(pid)), dict):
            cur = dict(retry_sec[str(pid)])
            cur["IsBattleSkip"] = bool(is_skip)
            retry_sec[str(pid)] = cur
            repo.save_section(account_id, SEC_QUEST_RETRY, retry_sec)
    return bool(is_skip)


def _field_monster_row(pack_id: int, monster_id: int) -> dict | None:
    mid = int(monster_id or 0)
    if mid <= 0:
        return None
    for r in packdata.table_rows(int(pack_id or 0), "FieldMonsterTable"):
        if int(r.get("Id") or 0) == mid:
            return r
    return None


def _field_monster_deck_id_from_row(pack_id: int, row: dict) -> int:
    bd = row.get("BattleDeckId")
    if isinstance(bd, list):
        bd = bd[0] if bd else 0
    bd_int = int(bd or 0)
    if bd_int <= 0 and int(row.get("PhaseBattleGroupId") or 0) > 0:
        bd_int = gamedata.field_monster_deck_id(int(pack_id or 0), int(row.get("Id") or 0))
    return bd_int


def _regen_row(pack_id: int, regen_id: int) -> dict | None:
    rid = int(regen_id or 0)
    if rid <= 0:
        return None
    for r in packdata.table_rows(int(pack_id or 0), "FieldMonsterRegenTable"):
        if int(r.get("Id") or 0) == rid:
            return r
    return None


def _hg_monster_id_set(pack_id: int) -> set[int]:
    ids: set[int] = set()
    for r in packdata.table_rows(int(pack_id or 0), "HuntingGroundTable"):
        for m in (r.get("MonsterId") or []):
            if int(m or 0) > 0:
                ids.add(int(m))
        boss = int(r.get("BossId") or 0)
        if boss > 0:
            ids.add(boss)
    return ids


def _compute_regen_respawn_ms(pack_id: int, regen_id: int, now_ms: int) -> int:
    from . import clock
    r = _regen_row(pack_id, regen_id)
    if not r:
        return clock.next_daily_ms(now_ms)
    reset_type = int(r.get("ResetType") or 0)
    if reset_type == 1:
        return clock.next_daily_ms(now_ms)
    if reset_type == 2:
        return clock.next_weekly_ms(now_ms)
    regen_sec = int(r.get("RegenSec") or 0)
    if regen_sec > 0:
        return now_ms + regen_sec * 1000
    return clock.next_daily_ms(now_ms)


def list_pack_field_monsters(
    account_id: int,
    pack_id: int,
    *,
    group_ids: list[int] | None = None,
    for_pack_in_game: bool = False,
    cleared_ids: set[int] | None = None,
) -> list[dict]:
    from . import clock
    pid = int(pack_id or 0) or current_pack(account_id)
    now_ms = clock.now_ms()
    saved_pack = (repo.get_section(account_id, SEC_FIELD_MONSTERS) or {}).get(str(pid)) or {}
    regen_map = {
        int(r.get("Id") or 0): r
        for r in packdata.table_rows(pid, "FieldMonsterRegenTable")
        if int(r.get("Id") or 0) > 0
    }
    hg_ids = _hg_monster_id_set(pid)
    gfilter = {int(g) for g in (group_ids or []) if int(g or 0) > 0} if group_ids else set()

    ps: dict = {}
    clear_cnt = 0
    pack_done = False
    unlock_all = False
    cleared_set: set[int] = set()
    if for_pack_in_game and not gfilter:
        ps = world_repo.get_pack(account_id, pid) or {}
        clear_cnt = int(ps.get("clear_quest_count") or 0)
        pack_done = bool(ps.get("is_complete"))
        unlock_all = unlock_all_enabled()
        cleared_set = cleared_ids if cleared_ids is not None else set(world_repo.list_cleared_quest_ids(account_id, pid))

    out: list[dict] = []
    for r in packdata.table_rows(pid, "FieldMonsterTable"):
        mid = int(r.get("Id") or 0)
        if mid <= 0:
            continue
        regen_id = int(r.get("RegenId") or 0)
        if gfilter:
            if regen_id not in gfilter:
                continue
        elif for_pack_in_game:
            if mid in hg_ids or regen_id <= 0:
                continue
            req_qid = int((regen_map.get(regen_id) or {}).get("QuestId") or 0)
            if not (req_qid == 0 or req_qid in cleared_set or pack_done or unlock_all or (clear_cnt >= req_qid > 0)):
                continue
        bd_int = _field_monster_deck_id_from_row(pid, r)
        sm = saved_pack.get(str(mid)) or {}
        respawn_ms = int(sm.get("RespawnTime") or 0)
        if respawn_ms <= now_ms:
            respawn_ms = 0
        life_sec = int((regen_map.get(regen_id) or {}).get("LifeSeconds") or 0)
        life_end_ms = 0
        if life_sec > 0 and respawn_ms == 0:
            saved_life = int(sm.get("LifeEndTime") or 0)
            life_end_ms = saved_life if saved_life > now_ms else (now_ms + life_sec * 1000)
        out.append({
            "MonsterId": mid,
            "BattleDeck": bd_int,
            "RespawnTime": respawn_ms,
            "LifeEndTime": life_end_ms,
            "GroupId": regen_id,
            "ActiveFlag": True,
        })
    return out


def _hg_monsters(pack_id: int, row: dict, defeated_ids: set[int] | None = None) -> list[dict]:
    pid = int(pack_id or 0)
    defeated = defeated_ids or set()
    reg_ids = [int(m) for m in (row.get("MonsterId") or []) if int(m)]
    monsters = [
        {
            "MonsterId": m,
            "BattleDeck": gamedata.field_monster_deck_id(pid, m),
            "ActiveFlag": (m not in defeated),
        }
        for m in reg_ids
    ]
    boss = int(row.get("BossId") or 0)
    if boss > 0 and reg_ids and all(m in defeated for m in reg_ids):
        monsters.append({
            "MonsterId": boss,
            "BattleDeck": gamedata.field_monster_deck_id(pid, boss),
            "ActiveFlag": True,
        })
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
    reg_set = {int(m) for m in (cur_row.get("MonsterId") or []) if int(m)}
    defeated = {int(x) for x in (saved.get("DefeatedIds") or []) if int(x) in reg_set} if saved_cur == cur_id else set()
    return {
        "CurrentId": cur_id,
        "HighestId": highest_id,
        "PackId": pid,
        "MonsterInfo": _hg_monsters(pid, cur_row, defeated),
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
    reg_ids = [int(m) for m in (target_row.get("MonsterId") or []) if int(m)]
    reg_set = set(reg_ids)
    with UnitOfWork(account_id):
        sec = dict(repo.get_section(account_id, "world:hunting_ground") or {})
        prev = sec.get(str(pid)) or {}
        prev_cur_id = int(prev.get("CurrentId") or 0)
        prev_defeated = {int(x) for x in (prev.get("DefeatedIds") or []) if int(x) in reg_set}
        if cur_id != prev_cur_id or (reg_ids and len(prev_defeated) >= len(reg_ids)):
            defeated: set[int] = set()
        else:
            defeated = prev_defeated
        sec[str(pid)] = {
            "CurrentId": cur_id,
            "HighestId": max(cur_id, int(prev.get("HighestId") or 0), int(rows[-1].get("Id") or 0)),
            "IsAuto": bool(is_auto),
            "DefeatedIds": sorted(defeated),
        }
        repo.save_section(account_id, "world:hunting_ground", sec)
        if is_auto:
            from . import mission_tracker
            mission_tracker.safe_record(account_id, 224, 1)
    return _hg_monsters(pid, target_row, defeated)


def on_monster_defeated(account_id: int, pack_id: int, monster_id: int, battle_mode: int = 0) -> list[dict]:
    from . import clock
    pid = int(pack_id or 0) or current_pack(account_id)
    mid = int(monster_id or 0)
    if mid <= 0:
        return []

    # Branch 1: HuntingGround monster (5 mobs -> Boss -> respawn fresh wave)
    hg_rows = sorted(packdata.table_rows(pid, "HuntingGroundTable"), key=lambda d: int(d.get("Id") or 0))
    if hg_rows:
        sec_hg = dict(repo.get_section(account_id, "world:hunting_ground") or {})
        entry_hg = dict(sec_hg.get(str(pid)) or {})
        cur_hg_id = int(entry_hg.get("CurrentId") or 0)
        ordered_rows = sorted(hg_rows, key=lambda r: (0 if int(r.get("Id") or 0) == cur_hg_id else 1, int(r.get("Id") or 0)))
        matched_row = None
        for r in ordered_rows:
            reg_ids_tmp = [int(m) for m in (r.get("MonsterId") or []) if int(m)]
            boss_tmp = int(r.get("BossId") or 0)
            if mid in reg_ids_tmp or (boss_tmp > 0 and mid == boss_tmp):
                matched_row = r
                break
        if matched_row is not None:
            reg_ids = [int(m) for m in (matched_row.get("MonsterId") or []) if int(m)]
            boss_id = int(matched_row.get("BossId") or 0)
            hg_id = int(matched_row.get("Id") or 1)
            highest = max(hg_id, int(entry_hg.get("HighestId") or 0), int(hg_rows[-1].get("Id") or 0))
            defeated = {int(x) for x in (entry_hg.get("DefeatedIds") or []) if int(x) in reg_ids} if cur_hg_id == hg_id else set()
            if boss_id > 0 and mid == boss_id:
                entry_hg["CurrentId"] = hg_id
                entry_hg["HighestId"] = highest
                entry_hg["DefeatedIds"] = []
                sec_hg[str(pid)] = entry_hg
                repo.save_section(account_id, "world:hunting_ground", sec_hg)
                return [
                    {
                        "MonsterId": boss_id,
                        "BattleDeck": gamedata.field_monster_deck_id(pid, boss_id),
                        "ActiveFlag": False,
                    }
                ] + _hg_monsters(pid, matched_row, set())
            defeated.add(mid)
            entry_hg["CurrentId"] = hg_id
            entry_hg["HighestId"] = highest
            entry_hg["DefeatedIds"] = sorted(defeated)
            sec_hg[str(pid)] = entry_hg
            repo.save_section(account_id, "world:hunting_ground", sec_hg)
            out = [
                {
                    "MonsterId": mid,
                    "BattleDeck": gamedata.field_monster_deck_id(pid, mid),
                    "ActiveFlag": False,
                }
            ]
            if boss_id > 0 and reg_ids and all(m in defeated for m in reg_ids):
                out.append({
                    "MonsterId": boss_id,
                    "BattleDeck": gamedata.field_monster_deck_id(pid, boss_id),
                    "ActiveFlag": True,
                })
            return out

    # Branch 2: SkyWay monster
    if pid == 3004 or int(battle_mode or 0) in (9, 10, 11, 12, 13, 14, 15):
        from . import singleplayer_qol
        sw_out = singleplayer_qol.on_skyway_monster_defeated(account_id, pid, mid)
        if sw_out:
            return sw_out

    # Branch 3: Field Regen Monster (RegenId > 0)
    row = _field_monster_row(pid, mid)
    if row is not None and int(row.get("RegenId") or 0) > 0:
        regen_id = int(row["RegenId"])
        bd_int = _field_monster_deck_id_from_row(pid, row)
        now_ms = clock.now_ms()
        respawn_ms = _compute_regen_respawn_ms(pid, regen_id, now_ms)
        sec_fm = dict(repo.get_section(account_id, SEC_FIELD_MONSTERS) or {})
        pack_fm = dict(sec_fm.get(str(pid)) or {})
        pack_fm[str(mid)] = {"RespawnTime": respawn_ms, "LifeEndTime": 0}
        sec_fm[str(pid)] = pack_fm
        repo.save_section(account_id, SEC_FIELD_MONSTERS, sec_fm)
        return [{
            "MonsterId": mid,
            "BattleDeck": bd_int,
            "RespawnTime": respawn_ms,
            "LifeEndTime": 0,
            "GroupId": regen_id,
            "ActiveFlag": True,
        }]
    return []


def clear_field_monster_cooldown(account_id: int, pack_id: int, monster_id: int) -> dict:
    from . import clock
    pid = int(pack_id or 0) or current_pack(account_id)
    mid = int(monster_id or 0)
    row = _field_monster_row(pid, mid)
    regen_id = int((row or {}).get("RegenId") or 0)
    bd_int = _field_monster_deck_id_from_row(pid, row) if row else 0
    regen = _regen_row(pid, regen_id) if regen_id > 0 else None
    life_sec = int((regen or {}).get("LifeSeconds") or 0)
    now_ms = clock.now_ms()
    life_end_ms = (now_ms + life_sec * 1000) if life_sec > 0 else 0
    with UnitOfWork(account_id):
        sec_fm = dict(repo.get_section(account_id, SEC_FIELD_MONSTERS) or {})
        pack_fm = dict(sec_fm.get(str(pid)) or {})
        pack_fm[str(mid)] = {"RespawnTime": 0, "LifeEndTime": life_end_ms}
        sec_fm[str(pid)] = pack_fm
        repo.save_section(account_id, SEC_FIELD_MONSTERS, sec_fm)
    return {
        "MonsterId": mid,
        "BattleDeck": bd_int,
        "RespawnTime": 0,
        "LifeEndTime": life_end_ms,
        "GroupId": regen_id,
        "ActiveFlag": True,
    }


def field_monster_event(account_id: int, pack_id: int, monster_id: int, is_dash: bool) -> dict:
    from . import clock
    pid = int(pack_id or 0) or current_pack(account_id)
    mid = int(monster_id or 0)
    if mid <= 0:
        return {"ItemInfo": [], "EquipInfo": []}

    row = _field_monster_row(pid, mid)
    now_ms = clock.now_ms()
    entries: list[dict] = []
    if row is not None:
        rt = int(row.get("RewardType") or 0)
        ri = int(row.get("RewardId") or 0)
        rc = int(row.get("RewardCount") or 0)
        if rt > 0 and rc > 0:
            entries = [{"Type": rt, "Id": ri, "Count": rc}]
        elif is_dash:
            deck_id = _field_monster_deck_id_from_row(pid, row)
            if deck_id > 0:
                entries, _ = gamedata.battle_deck_rewards(pid, deck_id)
    elif is_dash:
        deck_id = gamedata.field_monster_deck_id(pid, mid)
        if deck_id > 0:
            entries, _ = gamedata.battle_deck_rewards(pid, deck_id)

    bundle = economy.empty_bundle()
    m_info: dict | None = None
    with UnitOfWork(account_id):
        saved_pack = (repo.get_section(account_id, SEC_FIELD_MONSTERS) or {}).get(str(pid)) or {}
        saved_respawn = int((saved_pack.get(str(mid)) or {}).get("RespawnTime") or 0)
        if entries and saved_respawn <= now_ms:
            bundle = economy.grant_rewards(account_id, entries, source=f"field_monster_event pack{pid}/m{mid}")
            from . import mission_tracker
            mission_tracker.safe_record(account_id, 5, 1)
        updated = on_monster_defeated(account_id, pid, mid)
        if updated:
            m_info = updated[0]
        elif row is not None:
            m_info = {
                "MonsterId": mid,
                "BattleDeck": _field_monster_deck_id_from_row(pid, row),
                "RespawnTime": saved_respawn if saved_respawn > now_ms else 0,
                "LifeEndTime": 0,
                "GroupId": int(row.get("RegenId") or 0),
                "ActiveFlag": False,
            }

    out: dict = {
        "ItemInfo": list(bundle.get("ItemInfo") or []),
        "EquipInfo": list(bundle.get("EquipInfo") or []),
    }
    if m_info is not None:
        out["MonsterInfo"] = m_info
    return out


def overwhelm(account_id: int, monsters: list[dict], quest_updates: list[dict]) -> dict:
    from store.repos import roster_repo
    pid = current_pack(account_id)
    all_entries: list[dict] = []
    out_monsters: list[dict] = []
    updated_qids: list[int] = []
    with UnitOfWork(account_id):
        story_lv = active_story_quest_level(account_id, pid)
        for m in (monsters or []):
            mid = int(m.get("MonsterId") or m.get("Id") or 0)
            bm = int(m.get("BattleMode") or 0)
            deck_id = int(m.get("BattleDeck") or 0) or (gamedata.field_monster_deck_id(pid, mid) if mid else 0)
            if bm in (0, 1) and story_lv in (1, 2) and 0 < deck_id < 100000:
                scaled = deck_id + 100000 * story_lv
                if gamedata.battle_deck_row(pid, scaled) is not None:
                    deck_id = scaled
            if deck_id > 0:
                entries, _ = gamedata.battle_deck_rewards(pid, deck_id)
                all_entries.extend(entries)
            if mid:
                upd = on_monster_defeated(account_id, pid, mid, battle_mode=bm)
                if upd:
                    out_monsters.extend(upd)
                else:
                    out_monsters.append({"MonsterId": mid, "BattleDeck": deck_id, "ActiveFlag": False})
        if monsters:
            from . import mission_battle, mission_tracker
            mission_tracker.safe_record(account_id, 2, len(monsters))
            mission_battle._record_battle_unique_chars(account_id, None, delta=len(monsters))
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
        from . import mission_tracker
        mission_tracker.safe_record(account_id, 4, 1)


SEC_REPUTATION = "world:reputation"
_DEFAULT_REPUTATION_DOWN_HOURS = 720


def _reputation_down_time_sec(pack_id: int, group_id: int) -> int:
    pid = int(pack_id or 0)
    gid = int(group_id or 0)
    if pid > 0 and gid > 0:
        for r in packdata.table_rows(pid, "ReputationGroupTable"):
            if int(r.get("Id") or 0) == gid:
                hours = int(r.get("DownTime") or 0)
                if hours > 0:
                    return hours * 3600
    return _DEFAULT_REPUTATION_DOWN_HOURS * 3600


def _parse_reputation_key(key: str, val: dict) -> tuple[int, int]:
    s = str(key)
    if ":" in s:
        p_str, g_str = s.split(":", 1)
        if p_str.isdigit() and g_str.isdigit():
            return int(p_str), int(g_str)
    if s.isdigit():
        return int(s), 1
    return int(val.get("PackId") or 0), int(val.get("GroupId") or 1)


def _compute_reputation_dto(pack_id: int, group_id: int, entry: dict, now_ms: int) -> dict:
    gid = int(group_id or 1)
    state = int(entry.get("State") if entry.get("State") is not None else 1)
    if state == 2:
        started_ms = int(entry.get("StartedMs") or 0)
        if started_ms > 0:
            elapsed = max(0, (int(now_ms) - started_ms) // 1000)
        else:
            elapsed = max(0, int(entry.get("ElapsedSeconds") or 0))
        if elapsed >= _reputation_down_time_sec(pack_id, gid):
            return {"GroupId": gid, "State": 1, "ElapsedSeconds": 0}
        return {"GroupId": gid, "State": 2, "ElapsedSeconds": elapsed}
    return {"GroupId": gid, "State": state, "ElapsedSeconds": 0}


def _set_reputation_good(
    account_id: int,
    pack_id: int,
    group_id: int,
    *,
    backfilled_week: str = "",
) -> dict:
    from . import clock
    pid = int(pack_id or 0)
    gid = int(group_id or 1)
    now_ms = clock.now_ms()
    rep_sec = dict(repo.get_section(account_id, SEC_REPUTATION) or {})
    rep_sec[f"{pid}:{gid}"] = {
        "PackId": pid,
        "GroupId": gid,
        "State": 2,
        "StartedMs": now_ms,
        "BackfilledWeek": str(backfilled_week or ""),
    }
    if gid == 1 and str(pid) in rep_sec:
        rep_sec.pop(str(pid), None)
    repo.save_section(account_id, SEC_REPUTATION, rep_sec)
    return {"GroupId": gid, "State": 2, "ElapsedSeconds": 0}


def backfill_reputation_from_today_quests(account_id: int) -> int:
    """登录/读取时自检：为已完成本周探索终点任务但仍停留在旧版 State=1 的存档补发 Good 声望。"""
    tq_sec = repo.get_section(account_id, SEC_TODAY_QUEST)
    if not isinstance(tq_sec, dict):
        return 0
    week_key = str(tq_sec.get("week_key") or "")
    cleared_ids = [int(x) for x in (tq_sec.get("ClearQuestIds") or []) if int(x or 0) > 0]
    if not week_key or not cleared_ids:
        return 0
    targets: list[tuple[int, int]] = []
    seen_targets: set[tuple[int, int]] = set()
    for cid in cleared_ids:
        tq_row = starter.today_quest_row(cid) or {}
        if int(tq_row.get("NextQuestId") or 0) != 0:
            continue
        rep_id = int(tq_row.get("ReputationCompleteId") or 0)
        tq_pid = int(tq_row.get("PackId") or 0)
        if rep_id > 0 and tq_pid > 0 and (tq_pid, rep_id) not in seen_targets:
            seen_targets.add((tq_pid, rep_id))
            targets.append((tq_pid, rep_id))
    if not targets:
        return 0
    rep_sec = repo.get_section(account_id, SEC_REPUTATION) or {}
    updated = 0
    with UnitOfWork(account_id):
        for tq_pid, rep_id in targets:
            new_key = f"{tq_pid}:{rep_id}"
            cur = rep_sec.get(new_key)
            if cur is None and rep_id == 1:
                cur = rep_sec.get(str(tq_pid))
            needs_backfill = (
                cur is None
                or (
                    int(cur.get("State") if cur.get("State") is not None else 1) == 1
                    and int(cur.get("StartedMs") or 0) == 0
                    and str(cur.get("BackfilledWeek") or "") != week_key
                )
            )
            if needs_backfill:
                _set_reputation_good(account_id, tq_pid, rep_id, backfilled_week=week_key)
                rep_sec = repo.get_section(account_id, SEC_REPUTATION) or {}
                updated += 1
    return updated


def _read_reputation_map(account_id: int) -> dict[tuple[int, int], dict]:
    raw = repo.get_section(account_id, SEC_REPUTATION) or {}
    if not isinstance(raw, dict):
        return {}
    out: dict[tuple[int, int], dict] = {}
    # 先加载旧键，再让新键 "pid:gid" 覆盖
    legacy: list[tuple[str, dict]] = []
    modern: list[tuple[str, dict]] = []
    for k, v in raw.items():
        if not isinstance(v, dict):
            continue
        if ":" in str(k):
            modern.append((str(k), v))
        else:
            legacy.append((str(k), v))
    for k, v in legacy:
        pid, gid = _parse_reputation_key(k, v)
        if pid > 0 and gid > 0:
            out[(pid, gid)] = v
    for k, v in modern:
        pid, gid = _parse_reputation_key(k, v)
        if pid > 0 and gid > 0:
            out[(pid, gid)] = v
    return out


def list_reputation(account_id: int, pack_id: int | None = None) -> list[dict]:
    from . import clock
    backfill_reputation_from_today_quests(account_id)
    pid = int(pack_id or 0) or current_pack(account_id)
    now_ms = clock.now_ms()
    rep_map = _read_reputation_map(account_id)
    groups = sorted(gid for (p, gid) in rep_map if p == pid)
    return [_compute_reputation_dto(pid, gid, rep_map[(pid, gid)], now_ms) for gid in groups]


def pack_reputation_state(account_id: int, pack_id: int, group_id: int = 1) -> int:
    from . import clock
    backfill_reputation_from_today_quests(account_id)
    pid = int(pack_id or 0) or current_pack(account_id)
    gid = int(group_id or 1)
    rep_map = _read_reputation_map(account_id)
    entry = rep_map.get((pid, gid))
    if not entry:
        return 1
    return int(_compute_reputation_dto(pid, gid, entry, clock.now_ms()).get("State") or 1)


def list_pack_reputation_states(account_id: int) -> list[dict]:
    from . import clock
    backfill_reputation_from_today_quests(account_id)
    now_ms = clock.now_ms()
    rep_map = _read_reputation_map(account_id)
    pids = sorted({p for (p, _) in rep_map if p > 0} | {current_pack(account_id)})
    out: list[dict] = []
    for pid in pids:
        if pid <= 0:
            continue
        entry = rep_map.get((pid, 1))
        state = int(_compute_reputation_dto(pid, 1, entry, now_ms).get("State") or 1) if entry else 1
        out.append({"PackId": pid, "ReputationState": state})
    return out


def inn_open(account_id: int, pack_id: int | None = None) -> int:
    from store.repos import roster_repo
    from . import roster as roster_dom
    pid = int(pack_id or 0) or current_pack(account_id)
    with UnitOfWork(account_id):
        ctx = roster_dom._hp_calc_context(account_id)
        for ch in roster_repo.list_chars(account_id):
            max_hp = roster_dom.calc_char_max_hp(account_id, ch, ctx=ctx)
            if int(ch.get("Hp") or 0) < max_hp:
                roster_repo.update_char_fields(account_id, int(ch["InvenIndex"]), hp=max_hp)
        sec = dict(repo.get_section(account_id, SEC_REPUTATION) or {})
        new_key = f"{pid}:1"
        if new_key not in sec and str(pid) not in sec:
            sec[new_key] = {"PackId": pid, "GroupId": 1, "State": 1, "StartedMs": 0, "BackfilledWeek": ""}
            repo.save_section(account_id, SEC_REPUTATION, sec)
        from . import mission_tracker
        mission_tracker.safe_record(account_id, 210, 1)
        return pack_reputation_state(account_id, pid, 1)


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
    monsters = list_pack_field_monsters(account_id, pid, for_pack_in_game=True)
    hg = get_hunting_ground_state(account_id, pid)
    if hg and hg.get("MonsterInfo"):
        seen = {int(m.get("MonsterId") or 0) for m in monsters}
        for hm in hg["MonsterInfo"]:
            hmid = int(hm.get("MonsterId") or 0)
            if hmid and hmid not in seen:
                monsters.append(hm)
                seen.add(hmid)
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


def _generate_weekly_today_quest_ids(account_id: int, week_key: str) -> list[int]:
    import random
    rng = random.Random(f"tq:{int(account_id)}:{week_key}")
    starters_by_pack = starter.today_quest_starters_by_pack()
    out: list[int] = []
    for pid in sorted(starters_by_pack):
        ids = list(starters_by_pack[pid])
        k = min(TODAY_QUEST_PACK_POST_COUNT, len(ids))
        by_diff: dict[int, list[int]] = {}
        for qid in ids:
            row = starter.today_quest_row(qid) or {}
            diff = int(row.get("DisplayDifficulty") or 0)
            by_diff.setdefault(diff, []).append(qid)
        picked: list[int] = []
        if len(by_diff) >= k:
            for diff in sorted(by_diff)[:k]:
                picked.append(rng.choice(by_diff[diff]))
        else:
            picked = rng.sample(ids, k)
        picked.sort()
        out.extend(picked)
    return out


def _ensure_today_quest_state(account_id: int, now_ms: int | None = None) -> dict:
    from . import clock
    week_key = clock.weekly_key(now_ms)
    saved = repo.get_section(account_id, SEC_TODAY_QUEST)
    if (
        isinstance(saved, dict)
        and saved.get("week_key") == week_key
        and isinstance(saved.get("TodayQuestId"), list)
        and saved.get("TodayQuestId")
    ):
        return {
            "week_key": week_key,
            "TodayQuestId": [int(x) for x in saved["TodayQuestId"] if int(x or 0) > 0],
            "QuestInfo": [dict(q) for q in (saved.get("QuestInfo") or []) if isinstance(q, dict)],
            "ClearQuestIds": [int(x) for x in (saved.get("ClearQuestIds") or []) if int(x or 0) > 0],
        }
    st = {
        "week_key": week_key,
        "TodayQuestId": _generate_weekly_today_quest_ids(account_id, week_key),
        "QuestInfo": [],
        "ClearQuestIds": [],
    }
    with UnitOfWork(account_id):
        repo.save_section(account_id, SEC_TODAY_QUEST, st)
    return st


def reset_weekly_today_quests(account_id: int) -> None:
    _ensure_today_quest_state(account_id)


def active_today_quests_for_pack(account_id: int, pack_id: int) -> tuple[list[dict], list[int]]:
    pid = int(pack_id or 0)
    st = _ensure_today_quest_state(account_id)
    active: list[dict] = []
    for q in (st.get("QuestInfo") or []):
        qid = int(q.get("Id") or 0)
        tq_row = starter.today_quest_row(qid) or {}
        if int(tq_row.get("PackId") or q.get("PackId") or 0) == pid:
            item = dict(q)
            item["PackId"] = pid
            active.append(item)
    cleared: list[int] = []
    for cid in (st.get("ClearQuestIds") or []):
        tq_row = starter.today_quest_row(int(cid)) or {}
        if int(tq_row.get("PackId") or 0) == pid:
            cleared.append(int(cid))
    return active, cleared


def today_quest_info(account_id: int) -> dict:
    from . import clock
    now_ms = clock.now_ms()
    st = _ensure_today_quest_state(account_id, now_ms)
    return {
        "QuestInfo": list(st.get("QuestInfo") or []),
        "ClearQuestIds": [int(x) for x in (st.get("ClearQuestIds") or [])],
        "TodayEndTime": max(0, (clock.next_weekly_ms(now_ms) - now_ms) // 1000),
        "TodayQuestId": [int(x) for x in (st.get("TodayQuestId") or [])],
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
            from . import mission_tracker
            mission_tracker.safe_record(account_id, 218, 1)
            entries = gamedata.field_research_rewards(pid, oid)
            if entries:
                bundle = economy.grant_rewards(account_id, entries, source=f"field_research pack{pid}/{oid}")
                return list(bundle.get("ItemInfo") or [])
    return []
