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
) -> tuple[dict | None, dict, dict | None, list[dict], list[int], dict | None, list[dict], dict | None, list[dict]]:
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

    with UnitOfWork(account_id):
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
                return nxt_out, bundle, ending_bundle, added_temps, deleted_temp_invens, quest_level_info, pack_infos, retry_info, give_items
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
            return nxt_out, bundle, ending_bundle, added_temps, deleted_temp_invens, quest_level_info, pack_infos, retry_info, give_items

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
                return nxt_out, bundle, ending_bundle, added_temps, deleted_temp_invens, quest_level_info, pack_infos, retry_info, give_items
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
            return nxt_out, bundle, ending_bundle, added_temps, deleted_temp_invens, quest_level_info, pack_infos, retry_info, give_items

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
                ps_sub_upd["sub_quest_count"] = int(ps_sub.get("sub_quest_count") or 0) + 1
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
    return nxt_out, bundle, ending_bundle, added_temps, deleted_temp_invens, quest_level_info, pack_infos, retry_info, give_items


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


def list_sub_quest_clears(account_id: int, pack_id: int) -> list[dict]:
    pid = int(pack_id or 0) or current_pack(account_id)
    out: list[dict] = []
    for qid in world_repo.list_cleared_quest_ids(account_id, pid):
        if starter.quest_type(pid, int(qid)) != 0:
            out.append({"PackId": pid, "QuestId": int(qid)})
    return out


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
        if is_auto:
            from . import mission_tracker
            mission_tracker.safe_record(account_id, 224, 1)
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
        from . import mission_tracker
        mission_tracker.safe_record(account_id, 4, 1)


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
    from . import roster as roster_dom
    pid = int(pack_id or 0) or current_pack(account_id)
    with UnitOfWork(account_id):
        ctx = roster_dom._hp_calc_context(account_id)
        for ch in roster_repo.list_chars(account_id):
            max_hp = roster_dom.calc_char_max_hp(account_id, ch, ctx=ctx)
            if int(ch.get("Hp") or 0) < max_hp:
                roster_repo.update_char_fields(account_id, int(ch["InvenIndex"]), hp=max_hp)
        sec = dict(repo.get_section(account_id, "world:reputation") or {})
        if str(pid) not in sec:
            sec[str(pid)] = {"GroupId": pid, "State": 1, "ElapsedSeconds": 0}
            repo.save_section(account_id, "world:reputation", sec)
        from . import mission_tracker
        mission_tracker.safe_record(account_id, 210, 1)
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
        mid = int(r.get("Id") or 0)
        bd = r.get("BattleDeckId")
        if isinstance(bd, list):
            bd = bd[0] if bd else 0
        bd_int = int(bd or 0)
        if bd_int <= 0 and int(r.get("PhaseBattleGroupId") or 0) > 0:
            bd_int = gamedata.field_monster_deck_id(pid, mid)
        monsters.append({
            "MonsterId": mid,
            "BattleDeck": bd_int,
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
            from . import mission_tracker
            mission_tracker.safe_record(account_id, 218, 1)
            entries = gamedata.field_research_rewards(pid, oid)
            if entries:
                bundle = economy.grant_rewards(account_id, entries, source=f"field_research pack{pid}/{oid}")
                return list(bundle.get("ItemInfo") or [])
    return []
