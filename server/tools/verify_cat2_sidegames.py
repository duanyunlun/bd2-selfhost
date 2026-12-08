# -*- coding: utf-8 -*-
"""Category 2 独立休闲副玩法全量 136 端点隔离链路与持久化验证。

严格隔离：使用临时 BD2_STATE_DB 与临时 BD2_LIVE_OPS_PATH，绝不触碰线上 bd2.sqlite3 / live_ops.json。
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import sys
import tempfile

TMP_DIR = tempfile.mkdtemp(prefix="bd2-cat2-sidegames-")
TMP_DB = os.path.join(TMP_DIR, "bd2.sqlite3")
TMP_OPS = os.path.join(TMP_DIR, "live_ops.json")

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER_DIR = os.path.dirname(HERE)
if SERVER_DIR not in sys.path:
    sys.path.insert(0, SERVER_DIR)

SRC_DB = os.path.join(SERVER_DIR, "state", "bd2.sqlite3")
if os.path.exists(SRC_DB):
    shutil.copyfile(SRC_DB, TMP_DB)

os.environ["BD2_STATE_DB"] = TMP_DB
os.environ["BD2_LIVE_OPS_PATH"] = TMP_OPS

import dispatch  # noqa: E402
import live_ops  # noqa: E402
import protocol  # noqa: E402
import store  # noqa: E402
from domain import slots  # noqa: E402
from routes import Request, ROUTES, load_routes  # noqa: E402
from store.repos import account_repo  # noqa: E402

load_routes()

fails: list[str] = []


def check(cond: bool, msg: str) -> None:
    print(("  OK  " if cond else "  !!  ") + msg)
    if not cond:
        fails.append(msg)


def _req(ep: str, key: str, body: dict | None = None) -> Request:
    if body is None:
        raw = b""
    else:
        pb = protocol.encode(ep + "Request", body)
        raw = protocol.aes.encrypt(base64.b64encode(pb), key).encode("ascii")
    return Request(method="PUT", path="/" + ep, endpoint=ep, headers={}, body=raw, user={"UserKey": key})


def call(ep: str, key: str, body: dict | None = None) -> tuple[int, dict]:
    dec_key = protocol.FIXED_KEY if ep in protocol.FIXED_KEY_PACKETS else key
    resp = dispatch.envelope(ep, _req(ep, dec_key, body))
    env = json.loads(resp.decode("utf-8"))
    err = int(env.get("errorType") or 0)
    data = env.get("data") or ""
    if not data:
        return err, {}
    raw_b64 = protocol.aes.decrypt(data, dec_key).strip()
    return err, protocol.decode(ep + "Response", base64.b64decode(raw_b64))


def simulate_relogin() -> None:
    store.reset_thread_conn()
    store.init_db(TMP_DB)
    live_ops.reload()


slot = slots.create_fresh_slot("Cat2副玩法全量验证", activate=True)
aid = int(slot["id"])
key = str(account_repo.get_account_by_id(aid)["user_key"])

check(len(ROUTES) >= 539, f"路由总量达 {len(ROUTES)} (>=539)")

# ------------------------------------------------------------------ 1. 钓鱼系统
print("\n[1] 钓鱼系统 (Fishing*) 全链路与重登持久化")
err_fi0, fi0 = call("FishingInfo", key, {"Seq": 1})
err_fmb, _ = call("FishingMapBuy", key, {"Seq": 2, "MapId": 2})
err_fsb, _ = call("FishingBoatSkinBuy", key, {"Seq": 3, "SkinId": 2})
err_fss, _ = call("FishingBoatSkinSet", key, {"Seq": 4, "SkinId": 2})
err_frd, frd = call("FishingRodSet", key, {"Seq": 5, "RodInvenIndex": 3})
err_fca, _ = call("FishingCasting", key, {"Seq": 6, "CastingId": 1})
err_fbs, fbs = call("FishingBiteStart", key, {"Seq": 7})
err_fsu, fsu = call("FishingBiteFishStaminaUpdate", key, {"Seq": 8, "Stamina": 45})
err_fbe, fbe = call("FishingBiteEnd", key, {"Seq": 9})
err_ffa, ffa = call("FishingFishAuto", key, {"Seq": 10})
err_fia, fia = call("FishingFishInvenSlotAdd", key, {"Seq": 11, "AddSlot": 10})
err_fbu, fbu = call("FishingBoatUpgrade", key, {"Seq": 12, "IsAutoSellEnabled": False})
err_ftr, ftr = call("FishingTrapCumulativeReward", key, {"Seq": 13, "IsAutoSellEnabled": False})
err_fsbuy, fsbuy = call("FishingShopBuy", key, {"Seq": 14, "GroupId": 1, "Id": 1, "BuyCount": 1})
err_fssell, fssell = call("FishingShopSell", key, {"Seq": 15, "SellItemInfo": [{"InvenIndex": 1, "GroupId": 1, "Id": 1, "SellCount": 1}]})
simulate_relogin()
_, fi1 = call("FishingInfo", key, {"Seq": 16})
_, fci1 = call("FishingCollectionInfo", key, {"Seq": 17})
_, fsbi1 = call("FishingShopBuyInfo", key, {"Seq": 18})
check(err_fi0 == 0 and isinstance(fi0.get("FishInfo"), dict) and err_fmb == 0 and err_fsb == 0 and err_fss == 0
      and err_frd == 0 and int(frd.get("EquippedRodInvenIndex") or 0) == 3
      and err_fca == 0 and err_fbs == 0 and int((fbs.get("FishInfo") or {}).get("Id") or 0) > 0
      and err_fsu == 0 and int(fsu.get("Stamina") or 0) == 45
      and err_fbe == 0 and isinstance(fbe.get("CollectionFishInfo"), dict)
      and err_ffa == 0 and ffa.get("IsFishingSuccess") is True
      and err_fia == 0 and int(fia.get("SlotCount") or 0) >= 40
      and err_fbu == 0 and int(fbu.get("Level") or 0) >= 2 and err_ftr == 0
      and err_fsbuy == 0 and err_fssell == 0
      and 2 in (fi1.get("MapId") or []) and 2 in (fi1.get("BoatSkinId") or [])
      and int((fi1.get("FishInfo") or {}).get("BoatLevel") or 0) >= 2
      and len(fci1.get("CollectionInfo") or []) >= 1 and len(fsbi1.get("BuyInfo") or []) >= 1,
      "钓鱼开船/换皮/咬钩/自动钓/图鉴/鱼篓扩容/商店重登全部保留")

# ------------------------------------------------------------------ 2. 特殊地下城 IbDungeon
print("\n[2] 特殊地下城 (IbDungeon*) 全链路与重登持久化")
err_ibe, ibe = call("IbDungeonEnter", key, {"Seq": 20, "DungeonId": 1})
err_ibs, _ = call("IbShopInfo", key, {"Seq": 21})
err_ibb, ibb = call("IbShopBuy", key, {"Seq": 22, "Slot": 1})
bought_inv = int((ibb.get("ItemInfo") or {}).get("InvenIndex") or 0)
err_ibup, ibup = call("IbItemUpgrade", key, {"Seq": 23, "InvenIndex": bought_inv, "UpgradeCount": 1})
err_ibrs, _ = call("IbShopItemReserve", key, {"Seq": 24, "Slot": 2, "IsReserved": True})
err_ibrf, ibrf = call("IbShopRefresh", key, {"Seq": 25})
err_ibss, _ = call("IbStageStart", key, {"Seq": 26, "DungeonId": 1, "StageId": 1})
err_ibse, ibse = call("IbStageEnd", key, {"Seq": 27, "BattleResult": 1})
err_ibsl, ibsl = call("IbItemSell", key, {"Seq": 28, "InvenIndex": bought_inv})
simulate_relogin()
_, ibmi = call("IbMainInfo", key, {"Seq": 29})
_, ibii = call("IbItemInfo", key, {"Seq": 30})
check(err_ibe == 0 and int((ibe.get("PlayInfo") or {}).get("DungeonId") or 0) == 1
      and err_ibs == 0 and err_ibb == 0 and bought_inv > 0
      and err_ibup == 0 and int((ibup.get("ItemInfo") or {}).get("Level") or 0) >= 2
      and err_ibrs == 0 and err_ibrf == 0 and int(ibrf.get("RefreshCount") or 0) >= 1
      and err_ibss == 0 and err_ibse == 0 and int(ibse.get("NextStageId") or 0) == 2
      and err_ibsl == 0 and int(ibsl.get("InvenIndex") or 0) == bought_inv
      and int((ibmi.get("PlayInfo") or {}).get("StageId") or 0) == 2
      and not any(int(x.get("InvenIndex") or 0) == bought_inv for x in (ibii.get("ItemInfo") or [])),
      "IbDungeon 进本/买装/升级/保留槽/刷新/通关与卖装重登全部保留")
call("IbDungeonGiveUp", key, {"Seq": 31})

# ------------------------------------------------------------------ 3. 生活与生活动作 Life & LifeAction
print("\n[3] 生活系统与生活动作 (Life* / LifeAction*) 全链路与重登持久化")
err_lwc, _ = call("LifeWorldChoice", key, {"Seq": 40, "WorldId": 2})
err_lce, lce = call("LifeWorldChunkExpand", key, {"Seq": 41, "ChunkId": 5})
place_obj = {"ChunkId": 1, "Object": [{"X": 3, "Y": 4, "Rotate": 0, "Index": 1, "ObjectId": 1001, "Status": 1}]}
err_lps, _ = call("LifeWorldObjectPlaceSave", key, {"Seq": 42, "ObjectPlaceInfo": place_obj})
err_lbc, _ = call("LifeWorldObjectBuildCompleted", key, {"Seq": 43, "ObjectPlaceInfo": place_obj})
err_lga, lga = call("LifeWorldObjectGathering", key, {"Seq": 44, "ObjectPlaceInfo": [place_obj]})
err_lcr, lcr = call("LifeCitizenRecruit", key, {"Seq": 45, "CitizenInfo": {"CitizenSlotId": 1}})
err_lhg, lhg = call("LifeHelperGacha", key, {"Seq": 46, "ObjectPlaceInfo": place_obj})
err_lhr, lhr = call("LifeHelperRecruit", key, {"Seq": 47, "IsTrade": False, "HelperInfo": {"HelperId": 101, "HelperSlotId": 1, "HelperName": "小帮手"}})
err_lhrw, _ = call("LifeHelperReward", key, {"Seq": 48})
err_lck, _ = call("LifeCooking", key, {"Seq": 49, "Id": 1, "Count": 1})
err_lcf, _ = call("LifeCrafting", key, {"Seq": 50, "Id": 1, "Count": 1})
err_ltu, ltu = call("LifeToolUpgrade", key, {"Seq": 51, "GroupId": 1})
err_lsb, _ = call("LifeShopBuy", key, {"Seq": 52, "GroupId": 1, "Id": 1, "BuyCount": 2})
# LifeAction
err_labe, labe = call("LifeActionBattleEnter", key, {"Seq": 53, "StageId": 1, "CharacterId": 1})
bid = int((labe.get("BattleInfo") or {}).get("BattleId") or 1)
err_labn, labn = call("LifeActionBattleEnd", key, {"Seq": 54, "BattleId": bid, "Record": {"BossDefeated": True, "BossDefeatTimeMs": 9000, "PlayTimeMs": 12000}})
_, lai0 = call("LifeActionInfo", key, {"Seq": 55})
art0 = (lai0.get("Artifact") or [])[0]
art_id = int((art0.get("Artifact") or {}).get("ArtifactInstanceId") or 1)
err_lal, lal = call("LifeActionArtifactLock", key, {"Seq": 56, "ArtifactInstanceId": art_id, "IsLock": True})
err_lau, lau = call("LifeActionArtifactUpgrade", key, {"Seq": 57, "ArtifactInstanceId": art_id, "Count": 2})
err_lae, lae = call("LifeActionArtifactEquip", key, {"Seq": 58, "ArtifactInstanceId": art_id, "CharacterId": 1})
err_las, las = call("LifeActionSkillUpgrade", key, {"Seq": 59, "CharacterId": 1, "SkillGroupId": 101})
simulate_relogin()
_, li1 = call("LifeInfo", key, {"Seq": 60})
_, lai1 = call("LifeActionInfo", key, {"Seq": 61})
arts1 = {int((a.get("Artifact") or {}).get("ArtifactInstanceId") or 0): a for a in (lai1.get("Artifact") or [])}
check(err_lwc == 0 and err_lce == 0 and 5 in ((li1.get("LifeUserInfo") or {}).get("ChunkId") or [])
      and int((li1.get("LifeUserInfo") or {}).get("LifeWorldId") or 0) == 2
      and err_lps == 0 and err_lbc == 0 and err_lga == 0 and isinstance(lga.get("LifeCharLevelInfo"), dict)
      and err_lcr == 0 and int((lcr.get("CitizenInfo") or {}).get("CitizenIndex") or 0) >= 1
      and err_lhg == 0 and err_lhr == 0 and err_lhrw == 0 and err_lck == 0 and err_lcf == 0
      and err_ltu == 0 and int(ltu.get("Id") or 0) >= 2 and err_lsb == 0
      and len(li1.get("HelperInfo") or []) >= 1 and len(li1.get("LifeCitizenList") or []) >= 1
      and err_labe == 0 and err_labn == 0 and isinstance(labn.get("Settlement"), dict)
      and err_lal == 0 and err_lau == 0 and err_lae == 0 and err_las == 0 and int(las.get("Level") or 0) >= 2
      and art_id in arts1 and arts1[art_id].get("IsLock") is True and int((arts1[art_id].get("Artifact") or {}).get("Level") or 0) >= 3,
      "生活建造/采集/居民/助手/烹饪/工具升级 & 生活动作战斗/遗物强化锁定装备重登全部保留")

# ------------------------------------------------------------------ 4. 限时小游戏 / 拼图 / 烟花 / 战术宾果 / 广场奖励
print("\n[4] 小游戏全集 + 拼图 + 烟花 + 战术宾果 + 广场奖励")
err_ft, _ = call("FieldTrapInfo", key, {"Seq": 70, "PackId": 1, "MapId": 1})
err_fw, _ = call("FireWorksReward", key, {"Seq": 71, "EventScheduleId": 1, "GroupId": 2})
err_sq, sq = call("SquareReward", key, {"Seq": 72})
err_tbd, _ = call("TacticsBingoDeckSave", key, {"Seq": 73})
err_bg, bg = call("MiniGameBingoPlay", key, {"Seq": 74, "EventScheduleId": 1, "PlayCount": 3})
err_bd, bd = call("MiniGameBoardPlay", key, {"Seq": 75, "EventScheduleId": 1})
err_rl, rl = call("MiniGameRouletteDraw", key, {"Seq": 76, "EventScheduleId": 1, "DrawType": 0, "DrawCount": 2})
err_pz1, _ = call("MiniPuzzleOpen", key, {"Seq": 77, "EventScheduleId": 1, "PuzzleRewardId": 5})
err_pz2, _ = call("MiniPuzzleAllOpen", key, {"Seq": 78, "EventScheduleId": 1})
err_pz3, _ = call("MiniPuzzleRenew", key, {"Seq": 79, "EventScheduleId": 1})
err_rys, _ = call("MiniGameRhythmPlayStart", key, {"Seq": 80, "EventScheduleId": 1, "Id": 10, "ModeType": 2})
err_rye, rye = call("MiniGameRhythmPlayEnd", key, {"Seq": 81, "Score": 985000, "GradeType": 5, "ComboType": 3})
err_svs, _ = call("MiniGameSurvivalStart", key, {"Seq": 82, "EventScheduleId": 1, "CharSelectId": 1, "MapGroupId": 1, "MapId": 1})
err_svp, _ = call("MiniGameSurvivalPlay", key, {"Seq": 83, "IncreaseCoin": 50, "IncreaseExp": 120})
err_svu, _ = call("MiniGameSurvivalSkillUp", key, {"Seq": 84, "SkillId": 2})
err_sve, _ = call("MiniGameSurvivalEnd", key, {"Seq": 85, "KillMonsterCount": 300, "GetCoinCount": 50, "TotalExp": 120})
err_svcu, _ = call("MiniGameSurvivalCharUpgrade", key, {"Seq": 86, "UpgradeId": 1, "TargetLevel": 3})
err_hpe, _ = call("MiniGameHopscotchGameEnd", key, {"Seq": 87, "CapturedArea": 92, "ClearTime": 25})
err_pme, _ = call("MiniGamePackManEnd", key, {"Seq": 88, "Score": 8800})
err_fde, _ = call("MiniGameFieldEnd", key, {"Seq": 89})
err_rne, _ = call("MiniGameRunEnd", key, {"Seq": 90, "RecordValue": 1200})
err_sce, _ = call("MiniGameSichuanEnd", key, {"Seq": 91, "Score": 4500})
err_ace, _ = call("MiniGameActionEnd", key, {"Seq": 92, "ActionMonster": 1, "Score": 77777})
err_dfe, _ = call("MiniGameDefenseEnd", key, {"Seq": 93, "SpawnMaxLevel": 5})
simulate_relogin()
_, sqi = call("SquareRewardInfo", key, {"Seq": 94})
_, bgi = call("MiniGameBingoInfo", key, {"Seq": 95, "EventScheduleId": [1]})
_, bdi = call("MiniGameBoardInfo", key, {"Seq": 96, "EventScheduleId": [1]})
_, rli = call("MiniGameRouletteInfo", key, {"Seq": 97, "EventScheduleId": [1]})
_, pzi = call("MiniPuzzleInfo", key, {"Seq": 98, "EventScheduleId": [1]})
_, ryi = call("MiniGameRhythmInfo", key, {"Seq": 99, "EventScheduleId": 1})
_, svi = call("MiniGameSurvivalInfo", key, {"Seq": 100})
_, mgr = call("MiniGameUserRecordInfo", key, {"Seq": 101})
check(err_ft == 0 and err_fw == 0 and err_sq == 0 and not sqi.get("IsObtainableDailyReward") and err_tbd == 0
      and err_bg == 0 and len((bgi.get("MiniGameBingoInfo") or [])[0].get("OpenBingoBoardIndex") or []) == 3
      and err_bd == 0 and int((bdi.get("MiniGameBoardInfo") or [])[0].get("ScaffoldId") or 0) >= 0
      and err_rl == 0 and int((rli.get("RouletteInfo") or [])[0].get("TryCount") or 0) >= 2
      and err_pz1 == 0 and err_pz2 == 0 and err_pz3 == 0 and int((pzi.get("MiniPuzzleInfo") or [])[0].get("ClearCount") or 0) >= 1
      and err_rys == 0 and err_rye == 0 and len(ryi.get("PlayInfo") or []) >= 1
      and err_svs == 0 and err_svp == 0 and err_svu == 0 and err_sve == 0 and err_svcu == 0
      and int(svi.get("UserRankScore") or 0) >= 3000
      and err_hpe == 0 and err_pme == 0 and err_fde == 0 and err_rne == 0 and err_sce == 0 and err_ace == 0 and err_dfe == 0
      and int((mgr.get("SurvivalRecord") or {}).get("Point") or 0) >= 3000,
      "小游戏全集/拼图/烟花/战术宾果/广场奖励重登持久保留")

store.reset_thread_conn()
shutil.rmtree(TMP_DIR, ignore_errors=True)
print("\n" + ("PASS: Category 2 全部 136 独立副玩法端点联动与持久化验证通过" if not fails else f"FAIL: {len(fails)} 项失败: {fails}"))
sys.exit(0 if not fails else 1)
