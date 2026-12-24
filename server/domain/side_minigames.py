# -*- coding: utf-8 -*-
"""Category 2 独立玩法域 C：限时小游戏 / 拼图 / 烟花 / 战术宾果 / 广场奖励 (60 个端点)。"""
from __future__ import annotations

import copy
import random
import time

from store import repo
from store.repos import account_repo
from store.uow import UnitOfWork

from . import economy

SEC_MG = "side:minigames"
SEC_TACTICS_BINGO = "side:tactics_bingo"
SEC_SQUARE = "side:square"


def _now_ms() -> int:
    return int(time.time() * 1000)


def _today_day() -> int:
    return int(time.time() // 86400)


def _load_dict(account_id: int, sec: str) -> dict:
    raw = repo.get_section(account_id, sec)
    return copy.deepcopy(raw) if isinstance(raw, dict) else {}


def _mg_state(account_id: int) -> dict:
    st = _load_dict(account_id, SEC_MG)
    for k in ("fireworks", "bingo", "board", "roulette", "puzzle", "action",
              "defense", "field", "hopscotch", "packman", "rhythm", "run",
              "sichuan", "survival", "active"):
        st.setdefault(k, {})
    return st


# ------------------------------------------------------------------ FieldTrap / FireWorks / Square / TacticsBingo
def field_trap_info(account_id: int, pack_id: int, map_id: int) -> dict:
    _ = (account_id, int(pack_id or 1), int(map_id or 0))
    return {"FieldTrapDbInfo": []}


def fireworks_info(account_id: int) -> dict:
    st = _mg_state(account_id)
    return {"RewardedGroupId": [int(x) for x in (st["fireworks"].get("groups") or [])]}


def fireworks_reward(account_id: int, schedule_id: int, group_id: int) -> dict:
    _ = int(schedule_id or 0)
    gid = int(group_id or 1)
    with UnitOfWork(account_id):
        st = _mg_state(account_id)
        grps = [int(x) for x in (st["fireworks"].get("groups") or [])]
        if gid not in grps:
            grps.append(gid)
            st["fireworks"]["groups"] = grps
            repo.save_section(account_id, SEC_MG, st)
            bundle = economy.grant_rewards(account_id, [{"Type": 3, "Id": 0, "Count": 100}], source=f"fireworks g={gid}")
            return {"RewardBundle": bundle}
        return {"RewardBundle": economy.empty_bundle()}


def square_reward_info(account_id: int) -> dict:
    st = _load_dict(account_id, SEC_SQUARE)
    obtainable = int(st.get("day") or 0) != _today_day()
    return {"IsObtainableDailyReward": obtainable}


def square_reward_claim(account_id: int) -> dict:
    day = _today_day()
    with UnitOfWork(account_id):
        st = _load_dict(account_id, SEC_SQUARE)
        if int(st.get("day") or 0) == day:
            return {"Id": int(st.get("last_id") or 1), "RewardInfoBundle": economy.empty_bundle()}
        st["day"] = day
        st["last_id"] = int(st.get("last_id") or 0) + 1
        repo.save_section(account_id, SEC_SQUARE, st)
        bundle = economy.grant_rewards(account_id, [{"Type": 3, "Id": 0, "Count": 50}], source=f"square_rw day={day}")
        from . import mission_tracker
        mission_tracker.safe_record(account_id, 344, 1)
        mission_tracker.safe_record(account_id, 349, 1)
        return {"Id": int(st["last_id"]), "RewardInfoBundle": bundle}


def tactics_bingo_info(account_id: int, schedule_id: int) -> dict:
    st = _load_dict(account_id, SEC_TACTICS_BINGO)
    sid = int(schedule_id or 0)
    rec = st.get(str(sid)) or {}
    default_gid = 1
    try:
        import live_ops
        for ev in live_ops.list_event_schedules():
            if int(ev.get("Id") or 0) == sid and int(ev.get("EventId") or 0) > 0:
                default_gid = int(ev["EventId"])
                break
    except Exception:
        pass
    return {
        "EventScheduleId": sid,
        "GroupId": int(rec.get("GroupId") or default_gid),
        "ClearStage": [int(x) for x in (rec.get("ClearStage") or [])],
        "EventFlag": int(rec.get("EventFlag") or 0),
    }


def tactics_bingo_deck_save(account_id: int, decks: list[dict]) -> None:
    with UnitOfWork(account_id):
        st = _load_dict(account_id, SEC_TACTICS_BINGO)
        st["deck"] = list(decks or [])
        repo.save_section(account_id, SEC_TACTICS_BINGO, st)


# ------------------------------------------------------------------ Bingo / Board / Roulette / Puzzle
def _ensure_bingo(st: dict, sid: int) -> dict:
    mp = st["bingo"]
    cur = mp.get(str(sid))
    if not isinstance(cur, dict):
        board = list(range(1, 26))
        cur = {
            "EventScheduleId": sid,
            "ClearCount": 0,
            "BingoBoard": board,
            "OpenBingoBoardIndex": [],
        }
        mp[str(sid)] = cur
    return cur


def bingo_info(account_id: int, schedule_ids: list[int]) -> dict:
    st = _mg_state(account_id)
    sids = [int(x) for x in (schedule_ids or []) if int(x) > 0] or [1]
    return {"MiniGameBingoInfo": [copy.deepcopy(_ensure_bingo(st, sid)) for sid in sids]}


def bingo_play(account_id: int, schedule_id: int, play_count: int = 1) -> dict:
    sid = int(schedule_id or 1)
    cnt = max(1, int(play_count or 1))
    with UnitOfWork(account_id):
        st = _mg_state(account_id)
        cur = _ensure_bingo(st, sid)
        before = copy.deepcopy(cur)
        opened = [int(x) for x in (cur.get("OpenBingoBoardIndex") or [])]
        avail = [i for i in range(25) if i not in opened]
        if not avail:
            opened = []
            avail = list(range(25))
        picks = random.sample(avail, min(cnt, len(avail)))
        opened.extend(picks)
        cur["OpenBingoBoardIndex"] = opened
        open_lines: list[dict] = []
        if len(opened) >= 25:
            cur["ClearCount"] = int(cur.get("ClearCount") or 0) + 1
            cur["OpenBingoBoardIndex"] = []
            open_lines.append({"LineType": 1, "LineIndex": 0})
        st["bingo"][str(sid)] = cur
        repo.save_section(account_id, SEC_MG, st)
        sp_rw = economy.grant_rewards(account_id, [{"Type": 4, "Id": 0, "Count": 500 * len(picks)}], source=f"mg_bingo {sid}")
        ln_rw = economy.grant_rewards(account_id, [{"Type": 3, "Id": 0, "Count": 100}], source=f"mg_bingo_ln {sid}") if open_lines else economy.empty_bundle()
        return {
            "BeforeMiniGameBingoInfo": before,
            "MiniGameBingoInfo": copy.deepcopy(cur),
            "OpenBingoIndex": picks,
            "OpenLineInfo": open_lines,
            "SpaceReward": sp_rw,
            "LineReward": ln_rw,
            "CompleteReward": economy.empty_bundle(),
        }


def _ensure_board(st: dict, sid: int) -> dict:
    cur = st["board"].get(str(sid))
    if not isinstance(cur, dict):
        cur = {"EventScheduleId": sid, "ScaffoldGroupId": 1, "ScaffoldId": 0, "CompleteCount": 0}
        st["board"][str(sid)] = cur
    return cur


def board_info(account_id: int, schedule_ids: list[int]) -> dict:
    st = _mg_state(account_id)
    sids = [int(x) for x in (schedule_ids or []) if int(x) > 0] or [1]
    return {"MiniGameBoardInfo": [copy.deepcopy(_ensure_board(st, sid)) for sid in sids]}


def board_play(account_id: int, schedule_id: int) -> dict:
    sid = int(schedule_id or 1)
    dice = random.randint(1, 6)
    with UnitOfWork(account_id):
        st = _mg_state(account_id)
        cur = _ensure_board(st, sid)
        pos = int(cur.get("ScaffoldId") or 0) + dice
        lap = False
        if pos >= 20:
            pos = pos % 20
            cur["CompleteCount"] = int(cur.get("CompleteCount") or 0) + 1
            lap = True
        cur["ScaffoldId"] = pos
        st["board"][str(sid)] = cur
        repo.save_section(account_id, SEC_MG, st)
        sc_rw = economy.grant_rewards(account_id, [{"Type": 4, "Id": 0, "Count": 500}], source=f"mg_board {sid}")
        cp_rw = economy.grant_rewards(account_id, [{"Type": 3, "Id": 0, "Count": 150}], source=f"mg_board_lap {sid}") if lap else economy.empty_bundle()
        return {
            "MiniGameBoardInfo": copy.deepcopy(cur),
            "MiniGameControllerInfo": [{"Id": 1, "Value": dice}],
            "CompleteReward": cp_rw,
            "ScaffoldReward": sc_rw,
        }


def _ensure_roulette(st: dict, sid: int) -> dict:
    cur = st["roulette"].get(str(sid))
    if not isinstance(cur, dict):
        cur = {"EventScheduleId": sid, "FreeApCount": 1, "ResetTime": _now_ms() + 86400_000, "IsRewardSpecialItem": False, "TryCount": 0}
        st["roulette"][str(sid)] = cur
    return cur


def roulette_info(account_id: int, schedule_ids: list[int]) -> dict:
    st = _mg_state(account_id)
    sids = [int(x) for x in (schedule_ids or []) if int(x) > 0] or [1]
    return {"RouletteInfo": [copy.deepcopy(_ensure_roulette(st, sid)) for sid in sids]}


def roulette_draw(account_id: int, schedule_id: int, draw_count: int = 1) -> dict:
    sid = int(schedule_id or 1)
    cnt = max(1, int(draw_count or 1))
    with UnitOfWork(account_id):
        st = _mg_state(account_id)
        cur = _ensure_roulette(st, sid)
        cur["TryCount"] = int(cur.get("TryCount") or 0) + cnt
        cur["FreeApCount"] = max(0, int(cur.get("FreeApCount") or 0) - 1)
        st["roulette"][str(sid)] = cur
        repo.save_section(account_id, SEC_MG, st)
        rw = economy.grant_rewards(account_id, [{"Type": 4, "Id": 0, "Count": 1000 * cnt}], source=f"mg_roulette {sid}")
        return {
            "RouletteInfo": copy.deepcopy(cur),
            "RouletteReward": rw,
            "RouletteAccumulatedReward": economy.empty_bundle(),
            "RouletteRewardInfo": [{"GroupId": 1, "Id": i + 1} for i in range(cnt)],
        }


def _ensure_puzzle(st: dict, sid: int) -> dict:
    cur = st["puzzle"].get(str(sid))
    if not isinstance(cur, dict):
        cur = {"EventScheduleId": sid, "ClearCount": 0, "Puzzle": list(range(1, 17)), "PuzzleOpen": []}
        st["puzzle"][str(sid)] = cur
    return cur


def puzzle_info(account_id: int, schedule_ids: list[int]) -> dict:
    st = _mg_state(account_id)
    sids = [int(x) for x in (schedule_ids or []) if int(x) > 0] or [1]
    return {"MiniPuzzleInfo": [copy.deepcopy(_ensure_puzzle(st, sid)) for sid in sids]}


def puzzle_open(account_id: int, schedule_id: int, reward_id: int = 0, open_all: bool = False) -> dict:
    sid = int(schedule_id or 1)
    with UnitOfWork(account_id):
        st = _mg_state(account_id)
        cur = _ensure_puzzle(st, sid)
        before = copy.deepcopy(cur)
        opened = [int(x) for x in (cur.get("PuzzleOpen") or [])]
        if open_all:
            for i in cur["Puzzle"]:
                if i not in opened:
                    opened.append(i)
        else:
            rid = int(reward_id or 0)
            if rid <= 0:
                rid = next((i for i in cur["Puzzle"] if i not in opened), 1)
            if rid not in opened:
                opened.append(rid)
        cur["PuzzleOpen"] = opened
        word_rw = economy.empty_bundle()
        words: list[dict] = []
        if len(opened) >= len(cur["Puzzle"]):
            words.append({"PuzzleRewardId": 1, "PuzzleIndexId": 1})
            word_rw = economy.grant_rewards(account_id, [{"Type": 3, "Id": 0, "Count": 100}], source=f"mg_puzzle_word {sid}")
        open_rw = economy.grant_rewards(account_id, [{"Type": 4, "Id": 0, "Count": 300}], source=f"mg_puzzle {sid}")
        st["puzzle"][str(sid)] = cur
        repo.save_section(account_id, SEC_MG, st)
        return {
            "BeforePuzzleInfo": before,
            "MiniPuzzleInfo": copy.deepcopy(cur),
            "MiniPuzzleWordReward": words,
            "OpenReward": open_rw,
            "WordCompleteReward": word_rw,
        }


def puzzle_renew(account_id: int, schedule_id: int) -> dict:
    sid = int(schedule_id or 1)
    with UnitOfWork(account_id):
        st = _mg_state(account_id)
        cur = _ensure_puzzle(st, sid)
        before = copy.deepcopy(cur)
        cur["ClearCount"] = int(cur.get("ClearCount") or 0) + 1
        cur["PuzzleOpen"] = []
        st["puzzle"][str(sid)] = cur
        repo.save_section(account_id, SEC_MG, st)
        return {"BeforePuzzleInfo": before, "MiniPuzzleInfo": copy.deepcopy(cur)}


# ------------------------------------------------------------------ 音游 / 幸存者 / 跳房子 / 吃豆人 / 竞速 / 田野 / 四川麻将 / 动作 / 塔防
def action_info(account_id: int) -> dict:
    st = _mg_state(account_id)
    ac = st["action"]
    best = [{"MonsterId": int(k), "Record": int(v)} for k, v in (ac.get("best") or {}).items()]
    return {"EventScheduleId": 1, "MyBestRecord": best, "ClearMissionId": [int(x) for x in (ac.get("missions") or [])]}


def action_end(account_id: int, monster_id: int, score: int) -> dict:
    mid = int(monster_id or 1)
    sc = int(score or 1000)
    with UnitOfWork(account_id):
        st = _mg_state(account_id)
        best = st["action"].setdefault("best", {})
        best[str(mid)] = max(int(best.get(str(mid)) or 0), sc)
        repo.save_section(account_id, SEC_MG, st)
        rw = economy.grant_rewards(account_id, [{"Type": 4, "Id": 0, "Count": 500}], source=f"mg_action m={mid}")
        return {"MyBestRecord": int(best[str(mid)]), "NewClearMissionId": [], "RewardInfoBundle": rw}


def _acct_identity(account_id: int) -> tuple[int, str]:
    acct = account_repo.get_account_by_id(account_id) or {}
    return int(acct.get("owner_index") or 0), str(acct.get("user_id") or f"User_{account_id}")


def action_user_record_info(account_id: int) -> dict:
    st = _mg_state(account_id)
    owner_idx, uid = _acct_identity(account_id)
    out = []
    for k, v in (st["action"].get("best") or {}).items():
        out.append({
            "ActionMonster": int(k),
            "Score": float(v),
            "TopPercent": 1.0,
            "UserInfo": [{"OwnerIndex": owner_idx, "UserId": uid}],
        })
    return {"RecordInfo": out}


def defense_info(account_id: int) -> dict:
    st = _mg_state(account_id)
    return {"EventScheduleId": 1, "RewardInfo": [int(x) for x in (st["defense"].get("rewards") or [])]}


def defense_end(account_id: int, spawn_max_lv: int) -> dict:
    lv = max(1, int(spawn_max_lv or 1))
    with UnitOfWork(account_id):
        st = _mg_state(account_id)
        rws = [int(x) for x in (st["defense"].get("rewards") or [])]
        if lv not in rws:
            rws.append(lv)
        st["defense"]["rewards"] = rws
        repo.save_section(account_id, SEC_MG, st)
        bundle = economy.grant_rewards(account_id, [{"Type": 4, "Id": 0, "Count": 500}], source=f"mg_defense lv={lv}")
        return {"RewardInfoBundle": bundle, "RewardInfo": rws}


def _generic_mg_info(st: dict, bucket: str, sids: list[int], owner_idx: int = 0, uid: str = "") -> list[dict]:
    out = []
    for sid in sids:
        cur = st[bucket].get(str(sid)) or {}
        out.append({
            "EventScheduleId": sid,
            "LastRewardPoint": int(cur.get("LastRewardPoint") or 0),
            "BestRecordValue": int(cur.get("BestRecordValue") or 0),
            "IsPossibleQuickReward": bool(cur.get("BestRecordValue") or 0),
            "WorldBestRecordOwnerIndex": owner_idx,
            "WorldBestRecordUserId": uid,
            "WorldBestRecordValue": int(cur.get("BestRecordValue") or 0),
            "WorldBestRecordPlayInfo": "",
        })
    return out


def field_info(account_id: int, sids: list[int]) -> dict:
    st = _mg_state(account_id)
    owner_idx, uid = _acct_identity(account_id)
    return {"Info": _generic_mg_info(st, "field", sids or [1], owner_idx, uid)}


def field_start(account_id: int, sid: int) -> dict:
    with UnitOfWork(account_id):
        st = _mg_state(account_id)
        st["active"]["field_sid"] = int(sid or 1)
        st["active"]["field_score"] = 0
        repo.save_section(account_id, SEC_MG, st)
    return {"FieldObjectId": [1, 2, 3, 4, 5]}


def field_score(account_id: int, sid: int, obj_ids: list[int]) -> dict:
    with UnitOfWork(account_id):
        st = _mg_state(account_id)
        cur = int(st["active"].get("field_score") or 0) + 100 * max(1, len(obj_ids or []))
        st["active"]["field_score"] = cur
        if sid:
            st["active"]["field_sid"] = int(sid)
        repo.save_section(account_id, SEC_MG, st)
    return {"CurrentScore": cur, "CurrentHp": 100}


def field_end(account_id: int) -> dict:
    with UnitOfWork(account_id):
        st = _mg_state(account_id)
        sid = int(st["active"].get("field_sid") or 1)
        sc = max(100, int(st["active"].get("field_score") or 100))
        rec = dict(st["field"].get(str(sid)) or {})
        rec["BestRecordValue"] = max(int(rec.get("BestRecordValue") or 0), sc)
        rec["LastRewardPoint"] = sc
        st["field"][str(sid)] = rec
        repo.save_section(account_id, SEC_MG, st)
        rw = economy.grant_rewards(account_id, [{"Type": 4, "Id": 0, "Count": 400}], source=f"mg_field {sid}")
        return {
            "EventScheduleId": sid,
            "Score": sc,
            "HighestScore": int(rec["BestRecordValue"]),
            "LastRewardPoint": sc,
            "RewardInfoBundle": rw,
            "IsPossibleQuickReward": True,
        }


def field_quick_reward(account_id: int, sid: int) -> dict:
    _ = int(sid or 1)
    rw = economy.grant_rewards(account_id, [{"Type": 4, "Id": 0, "Count": 400}], source="mg_field_quick")
    return {"RewardInfoBundle": rw}


def hopscotch_info(account_id: int, sid: int) -> dict:
    st = _mg_state(account_id)
    rec = st["hopscotch"].get(str(int(sid or 1))) or {}
    return {
        "GalleryId": [int(x) for x in (rec.get("GalleryId") or [])],
        "StageInfo": list((rec.get("stages") or {}).values()),
        "RewardId": [int(x) for x in (rec.get("RewardId") or [])],
    }


def hopscotch_start(account_id: int, sid: int, stage_id: int) -> None:
    with UnitOfWork(account_id):
        st = _mg_state(account_id)
        st["active"]["hop_sid"] = int(sid or 1)
        st["active"]["hop_stage"] = int(stage_id or 1)
        repo.save_section(account_id, SEC_MG, st)


def hopscotch_end(account_id: int, area: int, clear_time: int) -> dict:
    with UnitOfWork(account_id):
        st = _mg_state(account_id)
        sid = str(int(st["active"].get("hop_sid") or 1))
        stg = int(st["active"].get("hop_stage") or 1)
        rec = dict(st["hopscotch"].get(sid) or {"GalleryId": [], "stages": {}, "RewardId": [], "best": {}})
        st_info = {"StageId": stg, "IsClear": True}
        rec["stages"][str(stg)] = st_info
        if stg not in rec["GalleryId"]:
            rec["GalleryId"].append(stg)
        if stg not in rec["RewardId"]:
            rec["RewardId"].append(stg)
        rec["best"] = {"StageId": stg, "CapturedArea": max(1, int(area or 80)), "ClearTime": max(1, int(clear_time or 30)), "TopPercent": 1.0}
        st["hopscotch"][sid] = rec
        repo.save_section(account_id, SEC_MG, st)
        rw = economy.grant_rewards(account_id, [{"Type": 3, "Id": 0, "Count": 50}], source=f"mg_hop {sid}/{stg}")
        return {
            "AcquiredGalleryId": [stg],
            "StageInfo": st_info,
            "RewardId": [stg],
            "RewardBundleInfo": rw,
        }


def hopscotch_user_record(account_id: int, sid: int, stage_id: int) -> dict:
    st = _mg_state(account_id)
    rec = st["hopscotch"].get(str(int(sid or 1))) or {}
    b = dict(rec.get("best") or {"StageId": int(stage_id or 1), "CapturedArea": 0, "ClearTime": 0, "TopPercent": 1.0})
    return {"RecordInfo": b}


def packman_info(account_id: int, sid: int) -> dict:
    st = _mg_state(account_id)
    return {"BestRecord": int((st["packman"].get(str(int(sid or 1))) or {}).get("best") or 0)}


def packman_start(account_id: int, sid: int, mode: int) -> None:
    with UnitOfWork(account_id):
        st = _mg_state(account_id)
        st["active"]["pm_sid"] = int(sid or 1)
        st["active"]["pm_mode"] = int(mode or 1)
        repo.save_section(account_id, SEC_MG, st)


def packman_end(account_id: int, score: int) -> dict:
    sc = max(100, int(score or 100))
    with UnitOfWork(account_id):
        st = _mg_state(account_id)
        sid = str(int(st["active"].get("pm_sid") or 1))
        prev = int((st["packman"].get(sid) or {}).get("best") or 0)
        is_new = sc > prev
        st["packman"][sid] = {"best": max(prev, sc)}
        repo.save_section(account_id, SEC_MG, st)
        rw = economy.grant_rewards(account_id, [{"Type": 4, "Id": 0, "Count": 400}], source=f"mg_packman {sid}")
        return {"IsNewRecord": is_new, "RewardInfoBundle": rw}


def rhythm_info(account_id: int, sid: int) -> dict:
    st = _mg_state(account_id)
    rec = st["rhythm"].get(str(int(sid or 1))) or {}
    return {"PlayInfo": list((rec.get("plays") or {}).values()), "RewardInfoBundle": economy.empty_bundle()}


def rhythm_play_start(account_id: int, sid: int, song_id: int, mode_type: int) -> None:
    with UnitOfWork(account_id):
        st = _mg_state(account_id)
        st["active"]["ry_sid"] = int(sid or 1)
        st["active"]["ry_id"] = int(song_id or 1)
        st["active"]["ry_mode"] = int(mode_type or 1)
        repo.save_section(account_id, SEC_MG, st)


def rhythm_play_end(account_id: int, score: int, grade_type: int, combo_type: int) -> dict:
    with UnitOfWork(account_id):
        st = _mg_state(account_id)
        sid = str(int(st["active"].get("ry_sid") or 1))
        song_id = int(st["active"].get("ry_id") or 1)
        mode = int(st["active"].get("ry_mode") or 1)
        rec = dict(st["rhythm"].get(sid) or {"plays": {}})
        pk = f"{song_id}:{mode}"
        prev = dict(rec["plays"].get(pk) or {})
        play_obj = {
            "Id": song_id,
            "ModeType": mode,
            "BestRecordValue": max(int(prev.get("BestRecordValue") or 0), int(score or 1000)),
            "BestGradeType": max(int(prev.get("BestGradeType") or 0), int(grade_type or 1)),
            "BestComboType": max(int(prev.get("BestComboType") or 0), int(combo_type or 1)),
        }
        rec["plays"][pk] = play_obj
        st["rhythm"][sid] = rec
        repo.save_section(account_id, SEC_MG, st)
        return {"PlayInfo": play_obj}


def rhythm_user_record(account_id: int, sid: int, song_id: int) -> dict:
    st = _mg_state(account_id)
    rec = st["rhythm"].get(str(int(sid or 1))) or {}
    pt = sum(int(p.get("BestRecordValue") or 0) for p in (rec.get("plays") or {}).values())
    return {"RecordInfo": {"Point": pt, "RhythmGameId": int(song_id or 1), "TopPercent": 1.0}}


def run_info(account_id: int, sids: list[int]) -> dict:
    st = _mg_state(account_id)
    return {"Info": _generic_mg_info(st, "run", sids or [1])}


def run_start(account_id: int, sid: int) -> None:
    with UnitOfWork(account_id):
        st = _mg_state(account_id)
        st["active"]["run_sid"] = int(sid or 1)
        repo.save_section(account_id, SEC_MG, st)


def run_end(account_id: int, record_val: int) -> dict:
    val = max(100, int(record_val or 100))
    with UnitOfWork(account_id):
        st = _mg_state(account_id)
        sid = str(int(st["active"].get("run_sid") or 1))
        rec = dict(st["run"].get(sid) or {})
        rec["BestRecordValue"] = max(int(rec.get("BestRecordValue") or 0), val)
        rec["LastRewardPoint"] = val
        st["run"][sid] = rec
        repo.save_section(account_id, SEC_MG, st)
        rw = economy.grant_rewards(account_id, [{"Type": 4, "Id": 0, "Count": 400}], source=f"mg_run {sid}")
        return {"BestRecordValue": int(rec["BestRecordValue"]), "LastRewardPoint": val, "RewardInfoBundle": rw, "IsPossibleQuickReward": True}


def run_quick_reward(account_id: int, sid: int) -> dict:
    _ = int(sid or 1)
    return {"RewardInfoBundle": economy.grant_rewards(account_id, [{"Type": 4, "Id": 0, "Count": 400}], source="mg_run_quick")}


def sichuan_info(account_id: int, sids: list[int]) -> dict:
    st = _mg_state(account_id)
    owner_idx, uid = _acct_identity(account_id)
    out = []
    for sid in (sids or [1]):
        rec = st["sichuan"].get(str(sid)) or {}
        out.append({
            "EventScheduleId": int(sid),
            "Info": [],
            "WorldBestRecordOwnerIndex": owner_idx,
            "WorldBestRecordUserId": uid,
            "WorldBestRecordValue": float(rec.get("best") or 0.0),
            "BestRecordValue": float(rec.get("best") or 0.0),
            "RewardInfo": [],
            "ActiveInfo": [],
            "IsBlock": False,
        })
    return {"Info": out}


def sichuan_start(account_id: int, sid: int) -> None:
    with UnitOfWork(account_id):
        st = _mg_state(account_id)
        st["active"]["sc_sid"] = int(sid or 1)
        repo.save_section(account_id, SEC_MG, st)


def sichuan_end(account_id: int, score: int) -> dict:
    sc = max(100, int(score or 100))
    owner_idx, uid = _acct_identity(account_id)
    with UnitOfWork(account_id):
        st = _mg_state(account_id)
        sid = str(int(st["active"].get("sc_sid") or 1))
        rec = dict(st["sichuan"].get(sid) or {})
        rec["best"] = max(float(rec.get("best") or 0.0), float(sc))
        st["sichuan"][sid] = rec
        repo.save_section(account_id, SEC_MG, st)
        rw = economy.grant_rewards(account_id, [{"Type": 4, "Id": 0, "Count": 400}], source=f"mg_sichuan {sid}")
        return {
            "RewardInfoBundle": rw,
            "WorldBestRecordOwnerIndex": owner_idx,
            "WorldBestRecordUserId": uid,
            "WorldBestRecordValue": float(rec["best"]),
            "IsBlock": False,
        }


def sichuan_user_record(account_id: int, sid: int) -> dict:
    st = _mg_state(account_id)
    rec = st["sichuan"].get(str(int(sid or 1))) or {}
    return {"RecordInfo": {"Score": float(rec.get("best") or 0.0), "TopPercent": 1.0}}


def _surv_state(st: dict) -> dict:
    sv = st["survival"]
    sv.setdefault("upgrades", {})
    sv.setdefault("stages", [])
    sv.setdefault("collections", [])
    sv.setdefault("top_score", 0)
    sv.setdefault("skills", [])
    sv.setdefault("run_coin", 0)
    sv.setdefault("run_exp", 0)
    sv.setdefault("reroll", 3)
    return sv


def survival_info(account_id: int) -> dict:
    st = _mg_state(account_id)
    sv = _surv_state(st)
    owner_idx, uid = _acct_identity(account_id)
    upgs = [{"UpgradeId": int(k), "Level": int(v)} for k, v in sorted((sv["upgrades"] or {}).items())]
    return {
        "EventScheduleId": 1,
        "ActiveCharId": [1, 2],
        "ActiveMapGroupId": [1],
        "UserRankScore": int(sv.get("top_score") or 0),
        "TopRankOwnerIndex": owner_idx,
        "TopRankUserId": uid,
        "TopRankScore": int(sv.get("top_score") or 0),
        "StageClearInfo": list(sv.get("stages") or []),
        "CollectionInfo": [{"CollectionId": int(x)} for x in (sv.get("collections") or [])],
        "UpgradeInfo": upgs,
    }


def survival_start(account_id: int, map_group: int, map_id: int) -> dict:
    with UnitOfWork(account_id):
        st = _mg_state(account_id)
        sv = _surv_state(st)
        sv["skills"] = [{"SkillId": 1, "Level": 1, "Dps": 100}]
        sv["run_coin"] = 0
        sv["run_exp"] = 0
        sv["reroll"] = 3
        sv["cur_map_group"] = int(map_group or 1)
        sv["cur_map_id"] = int(map_id or 1)
        repo.save_section(account_id, SEC_MG, st)
    return {"SkillInfo": list(sv["skills"]), "RandomSeed": random.randint(1, 999999)}


def survival_play(account_id: int, inc_coin: int, inc_exp: int) -> dict:
    with UnitOfWork(account_id):
        st = _mg_state(account_id)
        sv = _surv_state(st)
        sv["run_coin"] = int(sv.get("run_coin") or 0) + max(0, int(inc_coin or 0))
        sv["run_exp"] = int(sv.get("run_exp") or 0) + max(0, int(inc_exp or 0))
        repo.save_section(account_id, SEC_MG, st)
    return {"ServerIncreaseCoin": int(sv["run_coin"]), "ServerIncreaseExp": int(sv["run_exp"])}


def survival_skill_select_list(account_id: int) -> dict:
    st = _mg_state(account_id)
    sv = _surv_state(st)
    return {"RemainRerollCount": int(sv.get("reroll") or 3), "SkillId": [1, 2, 3]}


def survival_skill_up(account_id: int, skill_id: int) -> dict:
    sid = max(1, int(skill_id or 1))
    with UnitOfWork(account_id):
        st = _mg_state(account_id)
        sv = _surv_state(st)
        skills = [dict(x) for x in (sv.get("skills") or [])]
        hit = next((x for x in skills if int(x.get("SkillId") or 0) == sid), None)
        if hit:
            hit["Level"] = int(hit.get("Level") or 1) + 1
            hit["Dps"] = int(hit.get("Dps") or 100) + 50
        else:
            skills.append({"SkillId": sid, "Level": 1, "Dps": 100})
        sv["skills"] = skills
        repo.save_section(account_id, SEC_MG, st)
    return {"SkillInfo": skills, "IncreaseCoin": 0, "RecoveryHp": 20}


def survival_end(account_id: int, kills: int, coins: int, total_exp: int) -> dict:
    with UnitOfWork(account_id):
        st = _mg_state(account_id)
        sv = _surv_state(st)
        sc = max(int(kills or 0) * 10, int(sv.get("top_score") or 0))
        sv["top_score"] = sc
        mg, mid = int(sv.get("cur_map_group") or 1), int(sv.get("cur_map_id") or 1)
        if not any(int(x.get("MapGroupId") or 0) == mg and int(x.get("MapId") or 0) == mid for x in sv["stages"]):
            sv["stages"].append({"MapGroupId": mg, "MapId": mid})
        repo.save_section(account_id, SEC_MG, st)
        rw = economy.grant_rewards(account_id, [{"Type": 4, "Id": 0, "Count": 500}], source="mg_survival")
        return {
            "RewardInfoBundle": rw,
            "ServerGetCoin": max(int(coins or 0), int(sv.get("run_coin") or 0)),
            "ServerTotalExp": max(int(total_exp or 0), int(sv.get("run_exp") or 0)),
        }


def survival_char_upgrade(account_id: int, upg_id: int, target_lv: int) -> None:
    uid = max(1, int(upg_id or 1))
    with UnitOfWork(account_id):
        st = _mg_state(account_id)
        sv = _surv_state(st)
        sv["upgrades"][str(uid)] = max(1, int(target_lv or 1))
        repo.save_section(account_id, SEC_MG, st)


def survival_char_upgrade_reset(account_id: int) -> dict:
    with UnitOfWork(account_id):
        st = _mg_state(account_id)
        sv = _surv_state(st)
        sv["upgrades"] = {}
        repo.save_section(account_id, SEC_MG, st)
    return {"RewardInfoBundle": economy.empty_bundle()}


def survival_user_record(account_id: int) -> dict:
    st = _mg_state(account_id)
    sv = _surv_state(st)
    return {"RecordInfo": {"Point": int(sv.get("top_score") or 0), "TopPercent": 1.0}}


def minigame_user_record_info(account_id: int) -> dict:
    st = _mg_state(account_id)
    sv = _surv_state(st)
    sc_best = max([float(v.get("best") or 0.0) for v in st["sichuan"].values()] or [0.0])
    ry_out = []
    for rec in st["rhythm"].values():
        for p in (rec.get("plays") or {}).values():
            ry_out.append({"Point": int(p.get("BestRecordValue") or 0), "RhythmGameId": int(p.get("Id") or 1), "TopPercent": 1.0})
    return {
        "SurvivalRecord": {"Point": int(sv.get("top_score") or 0), "TopPercent": 1.0},
        "SichuanRecord": {"Score": sc_best, "TopPercent": 1.0},
        "ActionSingleRecord": action_user_record_info(account_id).get("RecordInfo") or [],
        "ActionMultiRecord": [],
        "RhythmRecord": ry_out,
        "HopscotchRecord": [],
    }
