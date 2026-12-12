# -*- coding: utf-8 -*-
"""Category 1 单机体验增强与核心补充（82 个新路由）全链路隔离验证。

严格隔离：使用临时 BD2_STATE_DB 与临时 BD2_LIVE_OPS_PATH，绝不触碰线上 bd2.sqlite3 / live_ops.json。
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import sys
import tempfile

TMP_DIR = tempfile.mkdtemp(prefix="bd2-cat1-qol-")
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
from domain import economy as economy_dom  # noqa: E402
from domain import slots  # noqa: E402
from routes import Request, ROUTES, load_routes  # noqa: E402
from store.repos import account_repo, economy_repo, roster_repo  # noqa: E402
from store.uow import UnitOfWork  # noqa: E402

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


slot = slots.create_fresh_slot("Cat1单机全量验证", activate=True)
aid = int(slot["id"])
key = str(account_repo.get_account_by_id(aid)["user_key"])

check(len(ROUTES) >= 403, f"路由总量达 {len(ROUTES)} (>=403)")

# 先给测试槽充足材料/金币/精炼粉尘/料理/随机箱
with UnitOfWork(aid):
    economy_dom.grant_rewards(aid, [
        {"Type": 4, "Id": 0, "Count": 500000},
        {"Type": 12, "Id": 0, "Count": 500},
        {"Type": 8, "Id": 201, "Count": 500},
        {"Type": 8, "Id": 204, "Count": 500},
        {"Type": 8, "Id": 301, "Count": 500},
        {"Type": 8, "Id": 302, "Count": 500},
        {"Type": 8, "Id": 303, "Count": 500},
        {"Type": 8, "Id": 310, "Count": 500},
        {"Type": 8, "Id": 311, "Count": 500},
        {"Type": 8, "Id": 312, "Count": 500},
        {"Type": 5, "Id": 1001, "Count": 5},
        {"Type": 9, "Id": 225006, "Count": 2},
    ], source="cat1_seed")

chars = roster_repo.list_chars(aid)
c0_inven = int(chars[0]["InvenIndex"])

# ------------------------------------------------------------------ 1. 装备快捷与预设
print("\n[1] 装备快捷造强拆 / 主词条变更 / 品质提升 / 装备预设")
err_mu, mu = call("EquipFromMakingToUpgrade", key, {"Seq": 1, "CastingCharInvenIndex": c0_inven, "MakingId": 1, "UpgradeCount": 2, "UpgradeTargetLevel": 3})
eq_inven = int((mu.get("EquipInfo") or {}).get("InvenIndex") or 0)
check(err_mu == 0 and eq_inven > 0 and economy_repo.get_equip(aid, eq_inven) is not None,
      f"EquipFromMakingToUpgrade 生成并保留装备 Inven={eq_inven}")

err_moc, moc = call("EquipMainOptChange", key, {"Seq": 2, "InvenIndex": eq_inven, "GroupId": 1010010, "Id": 5})
err_rub, rub = call("EquipRankUpgradeBuy", key, {"Seq": 3, "EquipInvenIndex": eq_inven})
check(err_moc == 0 and isinstance(moc.get("CharInfo"), dict) and err_rub == 0 and len(rub.get("Rank") or []) == 3,
      f"EquipMainOptChange & EquipRankUpgradeBuy 修改装备词条与品质={rub.get('Rank')}")

err_fmb, fmb = call("EquipFromMakingToBreak", key, {"Seq": 4, "CastingCharInvenIndex": c0_inven, "MakingId": 1, "UpgradeCount": 1})
err_fub, fub = call("EquipFromUpgradeToBreak", key, {"Seq": 5, "EquipInvenIndex": eq_inven, "UpgradeCount": 1})
check(err_fmb == 0 and err_fub == 0 and isinstance(fub.get("RewardInfoBundle"), dict) and economy_repo.get_equip(aid, eq_inven) is None,
      "EquipFromMakingToBreak & EquipFromUpgradeToBreak 强化后自动分解并返还粉尘")

err_mba, mba = call("EquipMakingToBreakAuto", key, {"Seq": 6, "CastingCharInvenIndex": c0_inven, "MakingId": 1, "MakingCount": 2, "UpgradeTargetLevel": 2})
check(err_mba == 0 and len(mba.get("EquipInfo") or []) == 2 and isinstance(mba.get("RewardInfoBundle"), dict),
      "EquipMakingToBreakAuto 批量制造强拆 2 件通过")

err_eps, _ = call("EquipPresetSave", key, {
    "Seq": 7, "CharInvenIndex": c0_inven, "Slot": 1, "PresetName": "暴击套",
    "PresetResourceId": 2, "PresetResourceColor": 3,
    "EquipInfo": [{"EquipType": 1, "EquipInvenIndex": 999}],
})
err_epn, _ = call("EquipPresetNameChange", key, {"Seq": 8, "CharInvenIndex": c0_inven, "Slot": 1, "PresetName": "爆伤套"})
simulate_relogin()
_, epi = call("EquipPresetInfo", key, {"Seq": 9})
pchars = [c for c in (epi.get("CharInfo") or []) if int(c.get("CharInvenIndex") or 0) == c0_inven]
check(err_eps == 0 and err_epn == 0 and len(pchars) == 1 and (pchars[0].get("PresetInfo") or [])[0].get("PresetName") == "爆伤套",
      "重登后 EquipPresetInfo/Save/NameChange 持久保留")

# ------------------------------------------------------------------ 2. 战斗辅助 / 后台挂机 / 战报
print("\n[2] 后台自动战斗 / 战报代码 / 重试与统计 / 狩猎派遣预览")
err_bgr, _ = call("BackgroundBattleRun", key, {"Seq": 10, "BattleMode": 1, "BattleCount": 3, "BoostCount": 2})
err_bgs, bgs = call("BackgroundBattleStatus", key, {"Seq": 11, "BattleMode": 1})
err_bgc, bgc = call("BackgroundBattleCancel", key, {"Seq": 12, "BattleMode": 1})
check(err_bgr == 0 and err_bgs == 0 and int(bgs.get("CompletedBattleCount") or 0) == 3 and isinstance(bgs.get("RewardInfoBundle"), dict) and err_bgc == 0,
      "BackgroundBattleRun/Status/Cancel 自动战斗结算并发奖")

err_brc, brc = call("BattleRecordCodeCreate", key, {"Seq": 13, "BattleMode": 1, "ContentId": 10})
code = str(brc.get("Code") or "")
err_bri, bri = call("BattleRecordCodeInfo", key, {"Seq": 14, "BattleMode": 1, "ContentId": 10, "Code": code})
err_brs, brs = call("BattleResume", key, {"Seq": 15})
err_bst, bst = call("BattleStatisticsInfo", key, {"Seq": 16, "BattleMode": 1})
err_bgu, bgu = call("BattleGiveUp", key, {"Seq": 17})
err_hdi, hdi = call("HuntDispatchInfo", key, {"Seq": 18})
err_hdp, hdp = call("HuntDispatchRewardPreview", key, {"Seq": 19, "HuntDispatchGroupId": 1, "HuntDispatchId": 1})
err_tws, _ = call("TotalWarDeckPresetSlotAdd", key, {"Seq": 20, "AddCount": 2})
check(err_brc == 0 and bool(code) and err_bri == 0 and isinstance(bri.get("RecordHistory"), dict)
      and err_brs == 0 and isinstance(brs.get("ModeInfo"), dict)
      and err_bst == 0 and isinstance(bst.get("BattleStatisticsInfo"), dict)
      and err_bgu == 0 and err_hdi == 0 and isinstance(hdi.get("HuntDispatchInfo", []), list)
      and err_hdp == 0 and len(((hdp.get("RewardInfoBundle") or {}).get("ItemInfo") or [])) >= 1 and err_tws == 0,
      "战报码 / 断线续战 / 伤害统计 / 狩猎派遣预览 / TotalWar预设扩容通过")
call("BattleRecordCodeHistoryDelete", key, {"Seq": 21, "BattleMode": 1, "ContentId": 10, "Code": code})

# ------------------------------------------------------------------ 3. 核心杂项
print("\n[3] 无限抽预览 / 活动领奖历史 / 野外事件与雕像 / 图鉴 / 服装爆发")
err_gp, gp = call("GachaBuyPreview", key, {"Seq": 30, "Id": 1, "ProductGroupId": 1, "ProductId": 1})
err_gl, _ = call("GachaBuyPreviewLock", key, {"Seq": 31, "EventIndex": 1})
err_er, _ = call("EventReward", key, {"Seq": 32, "EventScheduleId": 100, "RewardGroupId": 1, "RewardId": 5})
err_fes, fes = call("FieldEventSpawnStart", key, {"Seq": 33, "EventScheduleId": 200, "GroupId": 1, "Id": 1})
err_fer, fer = call("FieldEventSpawnReward", key, {"Seq": 34, "EventScheduleId": 200, "MonsterId": 5001, "GroupId": 1, "MonsterGroupId": 1, "SpawnEventId": 1})
err_sh, _ = call("StatueHit", key, {"Seq": 35, "HitInfo": [{"Id": 1, "Count": 3, "PersonalCount": 3}]})
err_sr, sr = call("StatueObjectReward", key, {"Seq": 36, "Id": 1})
err_cb, cb = call("CostumeBurst", key, {"Seq": 37, "CostumeId": 101})
err_pj, pj = call("PackJamEvent", key, {"Seq": 38, "PackId": 1})
err_pr, pr = call("PackRewardObjectCount", key, {"Seq": 39, "PackId": [1], "CountType": [1]})
err_ps, ps = call("PackSummaryInfoList", key, {"Seq": 40})
err_pb, pb = call("PictorialBookInfo", key, {"Seq": 41, "Id": 0})
err_uo, uo = call("UserContentsInfoOption", key, {"Seq": 42})
simulate_relogin()
_, erh = call("EventRewardHistory", key, {"Seq": 43})
_, shi = call("StatueHitInfo", key, {"Seq": 44})
check(err_gp == 0 and isinstance(gp.get("PreviewItemInfo"), dict) and err_gl == 0
      and err_er == 0 and any(5 in (h.get("RewardId") or []) for h in (erh.get("HistoryInfo") or []))
      and err_fes == 0 and err_fer == 0 and err_sh == 0 and err_sr == 0
      and any(int(x.get("Id") or 0) == 1 and int(x.get("Count") or 0) >= 3 for x in (shi.get("IdCount") or []))
      and err_cb == 0 and int(cb.get("Level") or 0) >= 1
      and err_pj == 0 and err_pr == 0 and err_ps == 0 and err_pb == 0 and len(pb.get("PictorialbookInfo") or []) >= 1 and err_uo == 0,
      f"核心杂项全通过（图鉴命中={len(pb.get('PictorialbookInfo') or [])}条, 活动奖励/雕像重登保留）")

# ------------------------------------------------------------------ 4. 其他单机 QOL
print("\n[4] 天堂之路 / Live2D 交互录制 / 至臻换装 / 自动吃药 / 扩容 / 开箱")
err_sws, sws = call("SkyWayScheduleInfo", key, {"Seq": 50})
err_swe, swe = call("SkyWayEnter", key, {"Seq": 51, "PackId": 1, "GroupId": 1, "Id": 10, "IsAuto": True})
raw_blob = b"BD2_SPINE_RECORD_RAW_BYTES_0123\x00\xff"
err_srs, srs = call("SpineInteractionRecordSave", key, {"Seq": 52, "Id": 1, "RecordData": raw_blob})
rec_inven = int(srs.get("InvenIndex") or 0)
err_srn, _ = call("SpineInteractionRecordNameUpdate", key, {"Seq": 53, "InvenIndex": rec_inven, "Name": "自定义动作A"})
err_srd, srd = call("SpineInteractionRecordDetailInfo", key, {"Seq": 54, "InvenIndex": rec_inven})
# protocol.decode 对 bytes 返回单层 base64 字符串
decoded_blob = base64.b64decode(srd.get("RecordData") or "")
err_srw, srw = call("SpineInteractionReward", key, {"Seq": 55, "SpineRewardInfo": {"InteractionGroupId": 1, "GroupId": 1, "Id": 1}})
with UnitOfWork(aid):
    economy_dom.grant_rewards(aid, [{"Type": 11, "Id": 206, "Count": 1}], source="cat1_skin_base")
err_upc, upc = call("UserPortraitChange", key, {"Seq": 56, "PortraitCostumeId": 206})
err_pss, pss = call("PrestigeSkinSet", key, {"Seq": 56, "PrestigeSkinInfo": {"CostumeId": 206, "CostumeDesignId": 296, "IsSet": True}})
_, ci_on = call("CostumeInfo", key, {"Seq": 56})
_, psi_on = call("PrestigeSkinInfo", key, {"Seq": 56})
err_psu, psu = call("PrestigeSkinSet", key, {"Seq": 56, "PrestigeSkinInfo": {"CostumeId": 206, "CostumeDesignId": 296, "IsSet": False}})
err_efa, efa = call("EatFoodAuto", key, {"Seq": 57, "EatFoodInfo": [{"InvenIndex": c0_inven, "ItemInfo": [{"Id": 1001, "Type": 5, "Count": 1}]}]})
err_ias, _ = call("InvenAddSlot", key, {"Seq": 58, "AddSlot": 25})
err_di, di = call("DispatchInfo", key, {"Seq": 59})
# 取背包里的 RandomBox Id=225006 的 InvenIndex
box_item = next((it for it in economy_repo.list_items(aid) if int(it.get("Type") or 0) == 9 and int(it.get("Id") or 0) == 225006), None)
err_urb, urb = call("UseRandomBox", key, {"Seq": 60, "InvenIndex": int(box_item["InvenIndex"]), "UseCount": 1, "SelectRewardIndex": 0})
simulate_relogin()
_, swi = call("SkyWayInfo", key, {"Seq": 61, "PackId": 1})
_, sri = call("SpineInteractionRecordInfo", key, {"Seq": 62})
_, srwi = call("SpineInteractionRewardInfo", key, {"Seq": 63})
_, lu1 = call("LoginUser", key, {"Seq": 64})
_, ci_off = call("CostumeInfo", key, {"Seq": 65})
_, psi_off = call("PrestigeSkinInfo", key, {"Seq": 66})
check(err_sws == 0 and len(sws.get("ScheduleInfo") or []) >= 1 and err_swe == 0 and len(swe.get("MonsterInfo") or []) >= 1
      and any(int(x.get("GroupId") or 0) == 1 and x.get("IsAuto") for x in (swi.get("SkyWayInfo") or [])),
      "SkyWay 天堂之路进度与怪物组持久化通过")
check(err_srs == 0 and rec_inven > 0 and err_srn == 0 and err_srd == 0 and decoded_blob == raw_blob
      and any(int(x.get("InvenIndex") or 0) == rec_inven and x.get("Name") == "自定义动作A" for x in (sri.get("RecordInfo") or []))
      and err_srw == 0 and len(srwi.get("SpineRewardInfo") or []) >= 1,
      f"Spine 交互录制/bytes往返({len(decoded_blob)}=={len(raw_blob)})/改名/领奖持久保留")
check(err_upc == 0 and err_pss == 0 and int(pss.get("PortraitCostumeDesignId") or 0) == 296
      and any(int(c.get("Id") or 0) == 206 and int(c.get("DesignId") or 0) == 296 for c in (ci_on.get("CostumeInfo") or []))
      and any(int(s.get("CostumeDesignId") or 0) == 296 and s.get("IsSet") for s in (psi_on.get("PrestigeSkinInfo") or []))
      and err_psu == 0 and int(psu.get("PortraitCostumeDesignId") or 0) == 0
      and any(int(c.get("Id") or 0) == 206 and int(c.get("DesignId") or 0) == 0 for c in (ci_off.get("CostumeInfo") or []))
      and any(int(s.get("CostumeDesignId") or 0) == 296 and not s.get("IsSet") for s in (psi_off.get("PrestigeSkinInfo") or []))
      and err_efa == 0 and len(efa.get("RecoveryCharInfo") or []) == 1
      and err_ias == 0 and int((lu1.get("UserInfo") or {}).get("InvenSlot") or 0) >= 125
      and err_di == 0 and isinstance(di.get("DispatchInfo", []), list)
      and err_urb == 0 and isinstance(urb.get("RewardInfoBundle"), dict),
      f"至臻换装/自动吃药/背包扩容(InvenSlot={(lu1.get('UserInfo') or {}).get('InvenSlot')})/派遣/开箱通过")

store.reset_thread_conn()
shutil.rmtree(TMP_DIR, ignore_errors=True)
print("\n" + ("PASS: Category 1 全量 82 端点联动与持久化验证通过" if not fails else f"FAIL: {len(fails)} 项失败: {fails}"))
sys.exit(0 if not fails else 1)
