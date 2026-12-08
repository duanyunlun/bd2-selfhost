# -*- coding: utf-8 -*-
"""Category 2 独立玩法路由 C：限时小游戏 / 拼图 / 烟花 / 战术宾果 / 广场奖励 (60 个端点)。"""
from __future__ import annotations

from domain import economy as economy_dom
from domain import side_minigames as mg_dom
from protocol import parse_request
from routes import Request, Response, route

from ._util import account_id_of, key_of, reply


def _req(ep: str, req: Request) -> dict:
    try:
        return parse_request(ep, req.body, key_of(req))
    except Exception:
        return {}


def _int_list(val) -> list[int]:
    if isinstance(val, list):
        return [int(x) for x in val if int(x or 0) > 0]
    iv = int(val or 0)
    return [iv] if iv > 0 else [1]


# ------------------------------------------------------------------ FieldTrap / FireWorks / Hub / Square / TacticsBingo
@route("FieldTrapInfo")
def field_trap_info(req: Request) -> Response:
    r = _req("FieldTrapInfo", req)
    pid = int(r.get("PackId") or 1)
    return reply(req, "FieldTrapInfo", mg_dom.field_trap_info(account_id_of(req), pid, int(r.get("MapId") or 0)))


@route("FireWorksInfo")
def fireworks_info(req: Request) -> Response:
    return reply(req, "FireWorksInfo", mg_dom.fireworks_info(account_id_of(req)))


@route("FireWorksReward")
def fireworks_reward(req: Request) -> Response:
    r = _req("FireWorksReward", req)
    res = mg_dom.fireworks_reward(account_id_of(req), int(r.get("EventScheduleId") or 0), int(r.get("GroupId") or 1))
    res.setdefault("RewardBundle", economy_dom.empty_bundle())
    return reply(req, "FireWorksReward", res)


@route("MiniGameHubInfo")
def minigame_hub_info(req: Request) -> Response:
    _ = req
    return reply(req, "MiniGameHubInfo", {"MiniGameHubInfo": []})


@route("SquareRewardInfo")
def square_reward_info(req: Request) -> Response:
    return reply(req, "SquareRewardInfo", mg_dom.square_reward_info(account_id_of(req)))


@route("SquareReward")
def square_reward(req: Request) -> Response:
    res = mg_dom.square_reward_claim(account_id_of(req))
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "SquareReward", res)


@route("TacticsBingoInfo")
def tactics_bingo_info(req: Request) -> Response:
    r = _req("TacticsBingoInfo", req)
    return reply(req, "TacticsBingoInfo", mg_dom.tactics_bingo_info(account_id_of(req), int(r.get("EventScheduleId") or 0)))


@route("TacticsBingoDeckSave")
def tactics_bingo_deck_save(req: Request) -> Response:
    r = _req("TacticsBingoDeckSave", req)
    mg_dom.tactics_bingo_deck_save(account_id_of(req), list(r.get("DeckInfo") or []))
    return reply(req, "TacticsBingoDeckSave", {})


# ------------------------------------------------------------------ Bingo / Board / Roulette / Puzzle
@route("MiniGameBingoInfo")
def mg_bingo_info(req: Request) -> Response:
    r = _req("MiniGameBingoInfo", req)
    return reply(req, "MiniGameBingoInfo", mg_dom.bingo_info(account_id_of(req), _int_list(r.get("EventScheduleId"))))


@route("MiniGameBingoPlay")
def mg_bingo_play(req: Request) -> Response:
    r = _req("MiniGameBingoPlay", req)
    res = mg_dom.bingo_play(account_id_of(req), int(r.get("EventScheduleId") or 1), int(r.get("PlayCount") or 1))
    for k in ("BeforeMiniGameBingoInfo", "MiniGameBingoInfo", "SpaceReward", "LineReward", "CompleteReward"):
        res.setdefault(k, {})
    return reply(req, "MiniGameBingoPlay", res)


@route("MiniGameBoardInfo")
def mg_board_info(req: Request) -> Response:
    r = _req("MiniGameBoardInfo", req)
    return reply(req, "MiniGameBoardInfo", mg_dom.board_info(account_id_of(req), _int_list(r.get("EventScheduleId"))))


@route("MiniGameBoardPlay")
def mg_board_play(req: Request) -> Response:
    r = _req("MiniGameBoardPlay", req)
    res = mg_dom.board_play(account_id_of(req), int(r.get("EventScheduleId") or 1))
    for k in ("MiniGameBoardInfo", "ScaffoldReward", "CompleteReward"):
        res.setdefault(k, {})
    return reply(req, "MiniGameBoardPlay", res)


@route("MiniGameRouletteInfo")
def mg_roulette_info(req: Request) -> Response:
    r = _req("MiniGameRouletteInfo", req)
    return reply(req, "MiniGameRouletteInfo", mg_dom.roulette_info(account_id_of(req), _int_list(r.get("EventScheduleId"))))


@route("MiniGameRouletteDraw")
def mg_roulette_draw(req: Request) -> Response:
    r = _req("MiniGameRouletteDraw", req)
    res = mg_dom.roulette_draw(account_id_of(req), int(r.get("EventScheduleId") or 1), int(r.get("DrawCount") or 1))
    for k in ("RouletteInfo", "RouletteReward", "RouletteAccumulatedReward"):
        res.setdefault(k, {})
    return reply(req, "MiniGameRouletteDraw", res)


@route("MiniPuzzleInfo")
def mini_puzzle_info(req: Request) -> Response:
    r = _req("MiniPuzzleInfo", req)
    return reply(req, "MiniPuzzleInfo", mg_dom.puzzle_info(account_id_of(req), _int_list(r.get("EventScheduleId"))))


@route("MiniPuzzleOpen")
def mini_puzzle_open(req: Request) -> Response:
    r = _req("MiniPuzzleOpen", req)
    res = mg_dom.puzzle_open(account_id_of(req), int(r.get("EventScheduleId") or 1), int(r.get("PuzzleRewardId") or 0), open_all=False)
    for k in ("BeforePuzzleInfo", "MiniPuzzleInfo", "OpenReward", "WordCompleteReward"):
        res.setdefault(k, {})
    return reply(req, "MiniPuzzleOpen", res)


@route("MiniPuzzleAllOpen")
def mini_puzzle_all_open(req: Request) -> Response:
    r = _req("MiniPuzzleAllOpen", req)
    res = mg_dom.puzzle_open(account_id_of(req), int(r.get("EventScheduleId") or 1), open_all=True)
    for k in ("BeforePuzzleInfo", "MiniPuzzleInfo", "OpenReward", "WordCompleteReward"):
        res.setdefault(k, {})
    return reply(req, "MiniPuzzleAllOpen", res)


@route("MiniPuzzleRenew")
def mini_puzzle_renew(req: Request) -> Response:
    r = _req("MiniPuzzleRenew", req)
    res = mg_dom.puzzle_renew(account_id_of(req), int(r.get("EventScheduleId") or 1))
    res.setdefault("BeforePuzzleInfo", {})
    res.setdefault("MiniPuzzleInfo", {})
    return reply(req, "MiniPuzzleRenew", res)


# ------------------------------------------------------------------ Action / Defense / Field / Hopscotch / PackMan
@route("MiniGameActionInfo")
def mg_action_info(req: Request) -> Response:
    return reply(req, "MiniGameActionInfo", mg_dom.action_info(account_id_of(req)))


@route("MiniGameActionStart")
def mg_action_start(req: Request) -> Response:
    _ = req
    return reply(req, "MiniGameActionStart", {})


@route("MiniGameActionEnd")
def mg_action_end(req: Request) -> Response:
    r = _req("MiniGameActionEnd", req)
    res = mg_dom.action_end(account_id_of(req), int(r.get("ActionMonster") or 1), int(r.get("Score") or 1000))
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "MiniGameActionEnd", res)


@route("MiniGameActionUserRecordInfo")
def mg_action_user_record_info(req: Request) -> Response:
    return reply(req, "MiniGameActionUserRecordInfo", mg_dom.action_user_record_info(account_id_of(req)))


@route("MiniGameDefenseInfo")
def mg_defense_info(req: Request) -> Response:
    return reply(req, "MiniGameDefenseInfo", mg_dom.defense_info(account_id_of(req)))


@route("MiniGameDefenseStart")
def mg_defense_start(req: Request) -> Response:
    _ = req
    return reply(req, "MiniGameDefenseStart", {})


@route("MiniGameDefenseEnd")
def mg_defense_end(req: Request) -> Response:
    r = _req("MiniGameDefenseEnd", req)
    res = mg_dom.defense_end(account_id_of(req), int(r.get("SpawnMaxLevel") or 1))
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "MiniGameDefenseEnd", res)


@route("MiniGameFieldInfo")
def mg_field_info(req: Request) -> Response:
    r = _req("MiniGameFieldInfo", req)
    return reply(req, "MiniGameFieldInfo", mg_dom.field_info(account_id_of(req), _int_list(r.get("EventScheduleId"))))


@route("MiniGameFieldStart")
def mg_field_start(req: Request) -> Response:
    r = _req("MiniGameFieldStart", req)
    return reply(req, "MiniGameFieldStart", mg_dom.field_start(account_id_of(req), int(r.get("EventScheduleId") or 1)))


@route("MiniGameFieldScore")
def mg_field_score(req: Request) -> Response:
    r = _req("MiniGameFieldScore", req)
    return reply(req, "MiniGameFieldScore", mg_dom.field_score(
        account_id_of(req), int(r.get("EventScheduleId") or 1), list(r.get("ObjectId") or []),
    ))


@route("MiniGameFieldEnd")
def mg_field_end(req: Request) -> Response:
    _ = _req("MiniGameFieldEnd", req)
    res = mg_dom.field_end(account_id_of(req))
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "MiniGameFieldEnd", res)


@route("MiniGameFieldQuickReward")
def mg_field_quick_reward(req: Request) -> Response:
    r = _req("MiniGameFieldQuickReward", req)
    res = mg_dom.field_quick_reward(account_id_of(req), int(r.get("EventScheduleId") or 1))
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "MiniGameFieldQuickReward", res)


@route("MiniGameHopscotchInfo")
def mg_hopscotch_info(req: Request) -> Response:
    r = _req("MiniGameHopscotchInfo", req)
    return reply(req, "MiniGameHopscotchInfo", mg_dom.hopscotch_info(account_id_of(req), int(r.get("EventScheduleId") or 1)))


@route("MiniGameHopscotchGameStart")
def mg_hopscotch_start(req: Request) -> Response:
    r = _req("MiniGameHopscotchGameStart", req)
    mg_dom.hopscotch_start(account_id_of(req), int(r.get("EventScheduleId") or 1), int(r.get("StageId") or 1))
    return reply(req, "MiniGameHopscotchGameStart", {})


@route("MiniGameHopscotchGameEnd")
def mg_hopscotch_end(req: Request) -> Response:
    r = _req("MiniGameHopscotchGameEnd", req)
    res = mg_dom.hopscotch_end(account_id_of(req), int(r.get("CapturedArea") or 80), int(r.get("ClearTime") or 30))
    res.setdefault("RewardBundleInfo", economy_dom.empty_bundle())
    res.setdefault("StageInfo", {})
    return reply(req, "MiniGameHopscotchGameEnd", res)


@route("MiniGameHopscotchUserRecordInfo")
def mg_hopscotch_user_record(req: Request) -> Response:
    r = _req("MiniGameHopscotchUserRecordInfo", req)
    res = mg_dom.hopscotch_user_record(account_id_of(req), int(r.get("EventScheduleId") or 1), int(r.get("StageId") or 1))
    res.setdefault("RecordInfo", {})
    return reply(req, "MiniGameHopscotchUserRecordInfo", res)


@route("MiniGamePackManInfo")
def mg_packman_info(req: Request) -> Response:
    r = _req("MiniGamePackManInfo", req)
    return reply(req, "MiniGamePackManInfo", mg_dom.packman_info(account_id_of(req), int(r.get("EventScheduleId") or 1)))


@route("MiniGamePackManStart")
def mg_packman_start(req: Request) -> Response:
    r = _req("MiniGamePackManStart", req)
    mg_dom.packman_start(account_id_of(req), int(r.get("EventScheduleId") or 1), int(r.get("Mode") or 1))
    return reply(req, "MiniGamePackManStart", {})


@route("MiniGamePackManStageClear")
def mg_packman_stage_clear(req: Request) -> Response:
    _ = _req("MiniGamePackManStageClear", req)
    return reply(req, "MiniGamePackManStageClear", {})


@route("MiniGamePackManEnd")
def mg_packman_end(req: Request) -> Response:
    r = _req("MiniGamePackManEnd", req)
    res = mg_dom.packman_end(account_id_of(req), int(r.get("Score") or 100))
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "MiniGamePackManEnd", res)


# ------------------------------------------------------------------ Rhythm / Run / Sichuan / Survival / UserRecord
@route("MiniGameRhythmInfo")
def mg_rhythm_info(req: Request) -> Response:
    r = _req("MiniGameRhythmInfo", req)
    res = mg_dom.rhythm_info(account_id_of(req), int(r.get("EventScheduleId") or 1))
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "MiniGameRhythmInfo", res)


@route("MiniGameRhythmPlayStart")
def mg_rhythm_play_start(req: Request) -> Response:
    r = _req("MiniGameRhythmPlayStart", req)
    mg_dom.rhythm_play_start(
        account_id_of(req), int(r.get("EventScheduleId") or 1), int(r.get("Id") or 1), int(r.get("ModeType") or 1),
    )
    return reply(req, "MiniGameRhythmPlayStart", {})


@route("MiniGameRhythmPlayEnd")
def mg_rhythm_play_end(req: Request) -> Response:
    r = _req("MiniGameRhythmPlayEnd", req)
    res = mg_dom.rhythm_play_end(
        account_id_of(req), int(r.get("Score") or 1000), int(r.get("GradeType") or 1), int(r.get("ComboType") or 1),
    )
    res.setdefault("PlayInfo", {})
    return reply(req, "MiniGameRhythmPlayEnd", res)


@route("MiniGameRhythmUserRecordInfo")
def mg_rhythm_user_record(req: Request) -> Response:
    r = _req("MiniGameRhythmUserRecordInfo", req)
    res = mg_dom.rhythm_user_record(account_id_of(req), int(r.get("EventScheduleId") or 1), int(r.get("Id") or 1))
    res.setdefault("RecordInfo", {})
    return reply(req, "MiniGameRhythmUserRecordInfo", res)


@route("MiniGameRunInfo")
def mg_run_info(req: Request) -> Response:
    r = _req("MiniGameRunInfo", req)
    return reply(req, "MiniGameRunInfo", mg_dom.run_info(account_id_of(req), _int_list(r.get("EventScheduleId"))))


@route("MiniGameRunStart")
def mg_run_start(req: Request) -> Response:
    r = _req("MiniGameRunStart", req)
    mg_dom.run_start(account_id_of(req), int(r.get("EventScheduleId") or 1))
    return reply(req, "MiniGameRunStart", {})


@route("MiniGameRunEnd")
def mg_run_end(req: Request) -> Response:
    r = _req("MiniGameRunEnd", req)
    res = mg_dom.run_end(account_id_of(req), int(r.get("RecordValue") or 100))
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "MiniGameRunEnd", res)


@route("MiniGameRunQuickReward")
def mg_run_quick_reward(req: Request) -> Response:
    r = _req("MiniGameRunQuickReward", req)
    res = mg_dom.run_quick_reward(account_id_of(req), int(r.get("EventScheduleId") or 1))
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "MiniGameRunQuickReward", res)


@route("MiniGameSichuanInfo")
def mg_sichuan_info(req: Request) -> Response:
    r = _req("MiniGameSichuanInfo", req)
    return reply(req, "MiniGameSichuanInfo", mg_dom.sichuan_info(account_id_of(req), _int_list(r.get("EventScheduleId"))))


@route("MiniGameSichuanStart")
def mg_sichuan_start(req: Request) -> Response:
    r = _req("MiniGameSichuanStart", req)
    mg_dom.sichuan_start(account_id_of(req), int(r.get("EventScheduleId") or 1))
    return reply(req, "MiniGameSichuanStart", {})


@route("MiniGameSichuanEnd")
def mg_sichuan_end(req: Request) -> Response:
    r = _req("MiniGameSichuanEnd", req)
    res = mg_dom.sichuan_end(account_id_of(req), int(r.get("Score") or 100))
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "MiniGameSichuanEnd", res)


@route("MiniGameSichuanUserRecordInfo")
def mg_sichuan_user_record(req: Request) -> Response:
    r = _req("MiniGameSichuanUserRecordInfo", req)
    res = mg_dom.sichuan_user_record(account_id_of(req), int(r.get("EventScheduleId") or 1))
    res.setdefault("RecordInfo", {})
    return reply(req, "MiniGameSichuanUserRecordInfo", res)


@route("MiniGameSurvivalInfo")
def mg_survival_info(req: Request) -> Response:
    return reply(req, "MiniGameSurvivalInfo", mg_dom.survival_info(account_id_of(req)))


@route("MiniGameSurvivalStart")
def mg_survival_start(req: Request) -> Response:
    r = _req("MiniGameSurvivalStart", req)
    return reply(req, "MiniGameSurvivalStart", mg_dom.survival_start(
        account_id_of(req), int(r.get("MapGroupId") or 1), int(r.get("MapId") or 1),
    ))


@route("MiniGameSurvivalPlay")
def mg_survival_play(req: Request) -> Response:
    r = _req("MiniGameSurvivalPlay", req)
    return reply(req, "MiniGameSurvivalPlay", mg_dom.survival_play(
        account_id_of(req), int(r.get("IncreaseCoin") or 0), int(r.get("IncreaseExp") or 0),
    ))


@route("MiniGameSurvivalSkillSelectList")
def mg_survival_skill_select_list(req: Request) -> Response:
    return reply(req, "MiniGameSurvivalSkillSelectList", mg_dom.survival_skill_select_list(account_id_of(req)))


@route("MiniGameSurvivalSkillUp")
def mg_survival_skill_up(req: Request) -> Response:
    r = _req("MiniGameSurvivalSkillUp", req)
    return reply(req, "MiniGameSurvivalSkillUp", mg_dom.survival_skill_up(account_id_of(req), int(r.get("SkillId") or 1)))


@route("MiniGameSurvivalEnd")
def mg_survival_end(req: Request) -> Response:
    r = _req("MiniGameSurvivalEnd", req)
    res = mg_dom.survival_end(
        account_id_of(req),
        int(r.get("KillMonsterCount") or 0),
        int(r.get("GetCoinCount") or 0),
        int(r.get("TotalExp") or 0),
    )
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "MiniGameSurvivalEnd", res)


@route("MiniGameSurvivalCharUpgrade")
def mg_survival_char_upgrade(req: Request) -> Response:
    r = _req("MiniGameSurvivalCharUpgrade", req)
    mg_dom.survival_char_upgrade(account_id_of(req), int(r.get("UpgradeId") or 1), int(r.get("TargetLevel") or 1))
    return reply(req, "MiniGameSurvivalCharUpgrade", {})


@route("MiniGameSurvivalCharUpgradeReset")
def mg_survival_char_upgrade_reset(req: Request) -> Response:
    res = mg_dom.survival_char_upgrade_reset(account_id_of(req))
    res.setdefault("RewardInfoBundle", economy_dom.empty_bundle())
    return reply(req, "MiniGameSurvivalCharUpgradeReset", res)


@route("MiniGameSurvivalUserRecordInfo")
def mg_survival_user_record(req: Request) -> Response:
    res = mg_dom.survival_user_record(account_id_of(req))
    res.setdefault("RecordInfo", {})
    return reply(req, "MiniGameSurvivalUserRecordInfo", res)


@route("MiniGameUserRecordInfo")
def mg_user_record_info(req: Request) -> Response:
    res = mg_dom.minigame_user_record_info(account_id_of(req))
    res.setdefault("SurvivalRecord", {})
    res.setdefault("SichuanRecord", {})
    return reply(req, "MiniGameUserRecordInfo", res)
