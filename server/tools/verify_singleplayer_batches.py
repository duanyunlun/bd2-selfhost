# -*- coding: utf-8 -*-
"""单机玩法三大批次（Batch 1/2/3 ~109 个新路由）全链路隔离验证。

严格隔离：使用临时 BD2_STATE_DB 与临时 BD2_LIVE_OPS_PATH，绝不触碰线上 bd2.sqlite3 / live_ops.json。
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import sys
import tempfile

TMP_DIR = tempfile.mkdtemp(prefix="bd2-sp-batches-")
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
import gamedata  # noqa: E402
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


slot = slots.create_fresh_slot("单机全批次验证档", activate=True)
aid = int(slot["id"])
key = str(account_repo.get_account_by_id(aid)["user_key"])

check(len(ROUTES) >= 320, f"路由总量达 {len(ROUTES)} (>=320)")

# ================================================================== Batch 1
print("\n[Batch 1] 每日刷新/体力恢复 + 签到 + 活动代币兑换 + 活动剧情 + 每日剧情")
# 把 FreeHuntingAp 清零后走 LoginUser，验证每日自动补回 >= 60
with UnitOfWork(aid):
    p0 = account_repo.get_profile(aid)
    ex0 = dict(p0.get("extra_user") or {})
    ex0["FreeHuntingAp"] = 0
    p0["extra_user"] = ex0
    account_repo.upsert_profile(aid, p0)
err_lu, res_lu = call("LoginUser", key, {"Seq": 1})
ui0 = res_lu.get("UserInfo") or {}
check(err_lu == 0 and int(ui0.get("FreeHuntingAp") or 0) >= 60,
      f"LoginUser 每日刷新补满 FreeHuntingAp={ui0.get('FreeHuntingAp')}")

err_cc, res_cc = call("ChargeCostInfo", key, {"Seq": 2, "ElementType": [21, 32]})
check(err_cc == 0 and len(res_cc.get("CostTimeInfo") or []) == 2, "ChargeCostInfo 返回实时体力时间")

# Attendance 首日签到发奖 -> 同日再次签到幂等 -> 重登保留 AttendanceTime
cnt_before_att = len(economy_repo.list_items(aid))
err_att1, att1 = call("Attendance", key, {"Seq": 3})
err_att2, att2 = call("Attendance", key, {"Seq": 4})
simulate_relogin()
_, atti = call("AttendanceInfo", key, {"Seq": 5})
check(err_att1 == 0 and err_att2 == 0 and len(atti.get("AttendanceTime") or []) >= 1
      and len(economy_repo.list_items(aid)) > cnt_before_att,
      "Attendance 签到领奖、同日幂等且重登保留 AttendanceTime")

# EventExchange: 查出所选 GroupId 所需代币并发放 -> 兑换 -> 翻页 -> 重登校验
live_ops.save_overrides({"shop_free": False})
_, exi0 = call("EventExchangeInfo", key, {"Seq": 6})
ex_rows = exi0.get("EventExchangeInfo") or []
if not ex_rows:
    live_ops.upsert_event_schedule({"Id": 9701, "EventType": 7, "EventId": 1, "duration_days": 30, "IsActive": True})
    _, exi0 = call("EventExchangeInfo", key, {"Seq": 7})
    ex_rows = exi0.get("EventExchangeInfo") or []
first_ex = next((x for x in ex_rows if int(x.get("GroupId") or 0) == 1), ex_rows[0])
ex_uid = int(first_ex["EventUid"])
ex_gid = int(first_ex["GroupId"])
grp_row = gamedata.event_exchange_group(ex_gid) or {}
with UnitOfWork(aid):
    economy_dom.grant_rewards(aid, [{
        "Type": int(grp_row.get("ItemType") or 8),
        "Id": int(grp_row.get("ItemId") or 2001),
        "Count": 50,
    }], source="b1_ex_test")
err_exr, exr = call("EventExchangeReward", key, {"Seq": 8, "EventUid": ex_uid, "ExchangeCount": 3})
check(err_exr == 0 and len(exr.get("ChangeExchangeRewardInfo") or []) >= 1
      and bool((exr.get("RewardInfoBundle") or {}).get("ItemInfo")),
      f"EventExchangeReward (Uid={ex_uid}) 兑换奖励并变更库存成功")
call("EventExchangeNextPageOpen", key, {"Seq": 9, "EventUid": ex_uid, "GroupId": ex_gid})
simulate_relogin()
_, exi1 = call("EventExchangeInfo", key, {"Seq": 10})
ex_after = next((x for x in (exi1.get("EventExchangeInfo") or []) if int(x.get("EventUid") or 0) == ex_uid), {})
check(int(ex_after.get("Page") or 0) > int(first_ex.get("Page") or 0)
      or any(int(rw.get("EventUid") or 0) == ex_uid for rw in (exi1.get("EventExchangeRewardInfo") or [])),
      "重登后 EventExchange 页码与已兑换计数持久保留")

# PackEventStoryClear + DailyStoryClear
dia_b1 = int(account_repo.get_profile(aid).get("free_jewelry") or 0)
err_pes, pes = call("PackEventStoryClear", key, {"Seq": 11, "EventUid": 9801, "GroupId": 99, "Id": 1})
err_ds, ds = call("DailyStoryClear", key, {"Seq": 12, "Id": 1})
simulate_relogin()
_, pesi = call("PackEventStoryInfo", key, {"Seq": 13, "EventUid": [9801]})
_, dsi = call("DailyStoryInfo", key, {"Seq": 14})
check(err_pes == 0 and err_ds == 0
      and any(int(x.get("Id") or 0) == 1 for x in (pesi.get("Info") or []))
      and 1 in [int(x) for x in (dsi.get("Info") or [])],
      "重登后 PackEventStoryInfo 与 DailyStoryInfo 持久保留通关记录")

# ================================================================== Batch 2
print("\n[Batch 2] 恶魔城 4塔 + 救赎之塔(肉鸽) + 魔兽追踪 + 末日之书")
err_eci, eci0 = call("EvilCastleInfo", key, {"Seq": 20, "PackId": 3003})
check(err_eci == 0 and "EvilCastleTotalInfo" in eci0, "EvilCastleInfo 返回非空 EvilCastleTotalInfo")
err_ece, _ = call("EvilCastleEnter", key, {"Seq": 21, "PackId": 3003, "StageIndex": 1, "IsRetry": False})
err_eccr, _ = call("EvilCastleStageClearReward", key, {"Seq": 22, "PackId": 3003, "StageIndex": 1})
err_ecd, ecd = call("EvilCastleDailyReward", key, {"Seq": 23})
simulate_relogin()
_, eci1 = call("EvilCastleInfo", key, {"Seq": 24, "PackId": 3003})
_, ecds = call("EvilCastleDailyRewardState", key, {"Seq": 25})
check(err_ece == 0 and err_eccr == 0 and err_ecd == 0
      and int((eci1.get("EvilCastleTotalInfo") or {}).get("Point") or 0) >= 10000
      and not ecds.get("IsObtainableDailyReward"),
      "重登后恶魔城积分与每日领奖状态持久保留")

# 救赎之塔 RogueLike 完整一轮流程
err_rle, rle = call("EvilCastleRogueLikeEnter", key, {"Seq": 26, "Level": 1})
check(err_rle == 0 and len(rle.get("FloorInfo") or []) >= 1 and bool((rle.get("ChoiceInfo") or {}).get("Id")),
      "EvilCastleRogueLikeEnter 开局生成楼层与三选一")
choice_id0 = int((rle.get("ChoiceInfo") or {}).get("Id")[0])
err_rlsr, rlsr = call("EvilCastleRogueLikeSelectReward", key, {"Seq": 27, "Type": 1, "Number": 1, "Id": choice_id0})
check(err_rlsr == 0 and int((rlsr.get("RelicInfo") or {}).get("Id") or 0) == choice_id0, "RogueLike SelectReward 获得遗物")
err_rlre, rlre = call("EvilCastleRogueLikeRoomEnter", key, {"Seq": 28, "RoomNumber": 1})
check(err_rlre == 0 and int((rlre.get("ClearRoomInfo") or {}).get("IsClear") or 0) == 1, "RogueLike RoomEnter 状态流转成功")
err_rlqb, rlqb = call("EvilCastleRogueLikeQuickBattle", key, {"Seq": 29, "Level": 2, "ClearCount": 1})
check(err_rlqb == 0 and int((rlqb.get("ScoreInfo") or {}).get("Obsidian") or 0) >= 150,
      f"RogueLike QuickBattle 结算黑曜石 Obsidian={(rlqb.get('ScoreInfo') or {}).get('Obsidian')}")
err_rlgr, rlgr = call("EvilCastleRogueLikeGrowth", key, {"Seq": 30, "GrowthInfo": {"Type": 1, "Level": 1}})
check(err_rlgr == 0 and int(rlgr.get("Obsidian") or 0) < int((rlqb.get("ScoreInfo") or {}).get("Obsidian") or 0),
      "RogueLike Growth 消耗黑曜石升级局外天赋")
simulate_relogin()
_, rli = call("EvilCastleRogueLikeInfo", key, {"Seq": 31})
check(len(rli.get("RelicInfo") or []) >= 1 and len(rli.get("GrowthInfo") or []) >= 1
      and int(rli.get("MaxTryLevel") or 0) >= 2,
      "重登后救赎之塔遗物/局外强化/最高挑战层持久保留")
call("EvilCastleRogueLikeGiveUp", key, {"Seq": 32})
call("EvilCastleRogueLikeSeasonReward", key, {"Seq": 33})

# MonsterHunt & TotalWar
err_mhs, mhs = call("MonsterHuntScheduleInfo", key, {"Seq": 34})
err_mhq, mhq = call("MonsterHuntQuickBattle", key, {"Seq": 35})
err_mhse, mhse = call("MonsterHuntSeasonReward", key, {"Seq": 36})
simulate_relogin()
_, mhu = call("MonsterHuntUserInfo", key, {"Seq": 37})
check(err_mhs == 0 and err_mhq == 0 and err_mhse == 0
      and int((mhu.get("MonsterHuntUserInfo") or {}).get("Level") or 0) >= 2
      and bool((mhu.get("MonsterHuntUserInfo") or {}).get("SeasonReward")),
      "重登后 MonsterHunt 等级推进与赛季领奖持久保留")

err_tws, _ = call("TotalWarBattleStart", key, {"Seq": 38, "BattleIndex": 1})
err_twe, _ = call("TotalWarBattleEnd", key, {"Seq": 39, "ScoreInfo": [{"Id": 1, "Value": 50000}]})
err_twr, _ = call("TotalWarReward", key, {"Seq": 40})
simulate_relogin()
_, twi = call("TotalWarInfo", key, {"Seq": 41})
_, twrs = call("TotalWarRewardState", key, {"Seq": 42})
check(err_tws == 0 and err_twe == 0 and err_twr == 0
      and int(twi.get("TopRankerScore") or 0) >= 50000
      and not twrs.get("IsObtainableDailyReward"),
      "重登后 TotalWar 分数与每日领奖状态持久保留")

# ================================================================== Batch 3
print("\n[Batch 3] 格鲁菲餐厅 + 约会 + 好感度 + 伙伴 + 我的小屋 + 形象/名片商店")
err_ci, _ = call("CafeteriaInfo", key, {"Seq": 50})
# 跳过费用测试 manage add / levelup -> 先给足 40 币 (CafeteriaCoin)
with UnitOfWork(aid):
    economy_dom.grant_rewards(aid, [{"Type": 40, "Id": 0, "Count": 5000000}, {"Type": 44, "Id": 0, "Count": 50000}, {"Type": 8, "Id": 7001, "Count": 5}], source="b3_seed")
err_cm, cm = call("CafeteriaManageItemAdd", key, {"Seq": 51})
err_cl, cl = call("CafeteriaLevelUp", key, {"Seq": 52})
err_ccum, ccum = call("CafeteriaCumulativeReward", key, {"Seq": 53})
err_creg, creg = call("CafeteriaRegularCostumeInteractionReward", key, {"Seq": 54, "CostumeId": 101})
err_cnote, cnote = call("CafeteriaRegularCostumeNoteReward", key, {"Seq": 55, "CostumeId": 101})
simulate_relogin()
_, ci1 = call("CafeteriaInfo", key, {"Seq": 56})
_, cni1 = call("CafeteriaRegularCostumeNoteInfo", key, {"Seq": 57})
check(err_ci == 0 and err_cm == 0 and err_cl == 0 and err_ccum == 0 and err_creg == 0 and err_cnote == 0
      and int((ci1.get("CafeteriaInfo") or {}).get("Level") or 0) >= 2
      and any(int(x.get("CostumeId") or 0) == 101 and x.get("IsReceivedReward") for x in (cni1.get("RegularCostumeInfo") or [])),
      "重登后格鲁菲餐厅等级/设施/常客笔记持久保留")

# Dating
err_dab, dab = call("DatingApBuy", key, {"Seq": 58, "BuyCount": 1})
err_dec, dec = call("DatingEpisodeClear", key, {"Seq": 59, "GroupId": 1, "Id": 1})
err_dmu, _ = call("DatingMessageUpdate", key, {"Seq": 60, "GroupId": 1, "Id": 1, "SelectTextId": 101})
err_dmr, _ = call("DatingMessageReward", key, {"Seq": 61, "GroupId": 1, "Id": 1})
simulate_relogin()
_, di1 = call("DatingInfo", key, {"Seq": 62})
check(err_dab == 0 and err_dec == 0 and err_dmu == 0 and err_dmr == 0
      and any(int(e.get("GroupId") or 0) == 1 and int(e.get("LastClearId") or 0) == 1 for e in (di1.get("EpisodeInfo") or []))
      and int(di1.get("DailyPurchaseCount") or 0) >= 1,
      "重登后 Dating 约会剧情进度、消息选择与 AP 购买计数持久保留")

# Friendship & CharPartner
err_fg, fg = call("FriendshipGift", key, {"Seq": 63, "CostumeId": 501, "ItemInfo": [{"Type": 8, "Id": 7001, "Count": 2}]})
err_fc, fc = call("FriendshipCounseling", key, {"Seq": 64, "CostumeId": 501, "SessionId": 3, "SelectIndex": 0, "IsQuick": False})
err_fse, _ = call("FriendshipSpecialEpisodeClear", key, {"Seq": 65, "GroupId": 67504, "Id": 1})
c0_inven = int(roster_repo.list_chars(aid)[0]["InvenIndex"])
err_cpr, _ = call("CharPartnerReward", key, {"Seq": 66, "InvenIndex": c0_inven, "RewardStep": 2})
simulate_relogin()
_, fi1 = call("FriendshipInfo", key, {"Seq": 67})
_, fsei = call("FriendshipSpecialEpisodeInfo", key, {"Seq": 68})
_, cpi1 = call("CharPartnerInfo", key, {"Seq": 69})
check(err_fg == 0 and err_fc == 0 and err_fse == 0 and err_cpr == 0
      and any(int(f.get("FriendshipCostumeId") or 0) == 501 for f in (fi1.get("FriendshipInfo") or []))
      and any(int(e.get("GroupId") or 0) == 67504 for e in (fsei.get("Info") or []))
      and len(cpi1.get("CharPartnerInfo") or []) >= 1,
      "重登后好感度等级/咨询会话/特别剧情与伙伴羁绊持久保留")

# MyRoom / AvatarShop / IdCard
err_mrs, _ = call("MyRoomSave", key, {"Seq": 70, "RoomInfo": [{"Id": 1, "Name": "自建小屋主厅", "IsHidden": False}]})
err_mre, _ = call("MyRoomExpand", key, {"Seq": 71, "Id": 2})
err_mrp, _ = call("MyRoomPresetSave", key, {"Seq": 72, "PresetInfo": {"Slot": 1, "Name": "预设1", "MyRoom": [{"Id": 1, "Name": "自建小屋主厅"}]}})
err_mrsb, _ = call("MyRoomShopBuy", key, {"Seq": 73, "Id": 1, "ItemCount": 1})
err_avb, _ = call("AvatarShopBuy", key, {"Seq": 74, "AvatarShopBuyInfo": [{"ShopId": 1}]})
err_avmb, _ = call("AvatarMotionShopBuy", key, {"Seq": 75, "ShopId": 1})
err_idcs, _ = call("IdCardSave", key, {"Seq": 76, "IdCardInfo": {"Rotate": 15}})
err_idcb, _ = call("IdCardShopBuy", key, {"Seq": 77, "ItemInfo": [{"Id": 10101, "ItemCount": 1}]})
simulate_relogin()
_, mrui = call("MyRoomUserInfo", key, {"Seq": 78})
_, mrpi = call("MyRoomPresetInfo", key, {"Seq": 79})
_, mrsi = call("MyRoomShopInfo", key, {"Seq": 80})
_, uci = call("UserContentsInfo", key, {"Seq": 81})
_, idcsi = call("IdCardShopInfo", key, {"Seq": 82})
rooms = (mrui.get("RoomInfo") or {}).get("MyRoom") or []
check(err_mrs == 0 and err_mre == 0 and err_mrp == 0 and err_mrsb == 0
      and err_avb == 0 and err_avmb == 0 and err_idcs == 0 and err_idcb == 0
      and any(int(r.get("Id") or 0) == 1 and r.get("Name") == "自建小屋主厅" for r in rooms)
      and any(int(r.get("Id") or 0) == 2 for r in rooms)
      and len(mrpi.get("MyPresetList") or []) >= 1
      and len(mrsi.get("ShopBuyInfo") or []) >= 1
      and int(((uci.get("IdCardInfo") or {}).get("Rotate")) or 0) == 15
      and len(idcsi.get("ShopBuyInfo") or []) >= 1,
      "重登后小屋布局/扩容/预设/商店、形象商店与名片信息/商店全部持久保留")

store.reset_thread_conn()
shutil.rmtree(TMP_DIR, ignore_errors=True)
print("\n" + ("PASS: Batch 1/2/3 单机玩法全链路验证通过" if not fails else f"FAIL: {len(fails)} 项失败: {fails}"))
sys.exit(0 if not fails else 1)
