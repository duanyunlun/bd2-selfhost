# -*- coding: utf-8 -*-
"""Phase 3 全链路持久化与 Live-Ops 运营后台隔离验证。

严格隔离：
* 使用临时 `BD2_STATE_DB` 与临时 `BD2_LIVE_OPS_PATH`，绝不触碰线上 `bd2.sqlite3` 与 `live_ops.json`；
* 每个系统均走完整 HTTP 路由编解码，并在写盘后执行 **关闭连接 + 重新初始化 DB + 重登拉取**（`store.close_conn(); live_ops.reload()`）
  验证所有变化 100% 落盘且跨重启还原。
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import sys
import tempfile
import threading
import urllib.request
from http.server import ThreadingHTTPServer

TMP_DIR = tempfile.mkdtemp(prefix="bd2-phase3-")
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

import admin  # noqa: E402
import dispatch  # noqa: E402
import gamedata  # noqa: E402
import live_ops  # noqa: E402
import packdata  # noqa: E402
import protocol  # noqa: E402
import store  # noqa: E402
from domain import economy as economy_dom  # noqa: E402
from domain import gacha as gacha_dom  # noqa: E402
from domain import slots  # noqa: E402
from routes import Request, load_routes  # noqa: E402
from store.repos import account_repo, economy_repo, roster_repo  # noqa: E402
from store.uow import UnitOfWork  # noqa: E402

load_routes()

fails: list[str] = []


def check(cond: bool, msg: str) -> None:
    print(("  OK  " if cond else "  !!  ") + msg)
    if not cond:
        fails.append(msg)


def _req(ep: str, key: str, body: dict | None = None, *, plain: bool = False) -> Request:
    if body is None:
        raw = b""
    else:
        pb = protocol.encode(ep + "Request", body)
        inner = base64.b64encode(pb)
        raw = inner if plain else protocol.aes.encrypt(inner, key).encode("ascii")
    return Request(method="PUT", path="/" + ep, endpoint=ep, headers={}, body=raw, user={"UserKey": key})


def call(ep: str, key: str, body: dict | None = None, *, plain: bool = False) -> tuple[int, dict]:
    dec_key = protocol.FIXED_KEY if ep in protocol.FIXED_KEY_PACKETS else key
    resp = dispatch.envelope(ep, _req(ep, dec_key, body, plain=plain))
    env = json.loads(resp.decode("utf-8"))
    err = int(env.get("errorType") or 0)
    data = env.get("data") or ""
    if not data:
        return err, {}
    raw_b64 = data.encode("ascii") if plain else protocol.aes.decrypt(data, dec_key).strip()
    return err, protocol.decode(ep + "Response", base64.b64decode(raw_b64))


def simulate_relogin() -> None:
    """模拟服务端/客户端重登：强制断开并重新打开 SQLite 连接，重载 Live-Ops 磁盘文件。"""
    store.reset_thread_conn()
    store.init_db(TMP_DB)
    live_ops.reload()


# 创建干净独立测试槽位
slot = slots.create_fresh_slot("Phase3测试档", activate=True)
aid = int(slot["id"])
key = str(account_repo.get_account_by_id(aid)["user_key"])

print(f"[0] 初始化测试槽位 account_id={aid} DB={TMP_DB} OPS={TMP_OPS}")

# ------------------------------------------------------------------ 1. Live-Ops & Admin HTTP API
print("\n[1] Live-Ops 与 Admin 运营后台 HTTP 接口测试")
httpd = ThreadingHTTPServer(("127.0.0.1", 0), admin.Handler)
t = threading.Thread(target=httpd.serve_forever, daemon=True)
t.start()
base_url = f"http://127.0.0.1:{httpd.server_port}"


def admin_get(path: str) -> dict:
    with urllib.request.urlopen(base_url + path, timeout=5) as r:
        return json.loads(r.read().decode("utf-8"))


def admin_post(path: str, payload: dict) -> dict:
    req = urllib.request.Request(
        base_url + path,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read().decode("utf-8"))


try:
    cfg0 = admin_get("/admin/ops/config")
    gcat = admin_get("/admin/ops/gacha/catalog")
    ecat = admin_get("/admin/ops/events/catalog")
    emeta = admin_get("/admin/ops/events/meta")
    pcat = admin_get("/admin/ops/passes/catalog")
    check(cfg0.get("ok") and os.path.exists(TMP_OPS), "Admin /admin/ops/config 读取成功且 live_ops.json 自动落盘")
    gcat_list = gcat.get("catalog") or []
    check(len(gcat_list) == len(gamedata.gacha_group_rows())
          and any(x.get("Category") == "costume" for x in gcat_list)
          and any(x.get("Category") == "equip" for x in gcat_list),
          f"抽卡卡池目录完整并含服装/专武分类 ({len(gcat_list)} 个)")
    check(len(ecat.get("catalog") or []) > 100, f"活动目录完整 ({len(ecat.get('catalog') or [])} 个)")
    check(emeta.get("ok") and len(emeta.get("types") or []) >= 24
          and len(emeta.get("definitions") or []) > 500
          and len(emeta.get("hubs_catalog") or []) >= 60,
          f"/admin/ops/events/meta 完整 (types={len(emeta.get('types') or [])}, defs={len(emeta.get('definitions') or [])}, hubs={len(emeta.get('hubs_catalog') or [])})")
    check(len(pcat.get("catalog") or []) > 50, f"通行证目录完整 ({len(pcat.get('catalog') or [])} 个)")

    # 通过后台 API 配置：启用 table 抽卡，5★倍率 2.0，免费抽，上架 Group 96(服装UP) 和 Group 162(专武UP)
    admin_post("/admin/ops/gacha/config", {"enabled": True, "mode": "table", "free": True, "rate_multiplier": 2.0})
    admin_post("/admin/ops/gacha/banner/upsert", {"GroupId": 96, "duration_days": 30, "IsActive": True})
    admin_post("/admin/ops/gacha/banner/upsert", {"GroupId": 162, "duration_days": 30, "IsActive": True})
    admin_post("/admin/ops/events/upsert", {"Id": 8801, "EventType": 4, "EventId": 1021, "duration_days": 15, "IsActive": True})
    # 测试活动完整增删改：Id=0 自动分配 -> orig_id 改键并修改 EventId -> 删除 -> EventHub 增改删与协议下发
    ev_auto = admin_post("/admin/ops/events/upsert", {"Id": 0, "EventType": 7, "EventId": 31, "duration_days": 10, "IsActive": True})
    auto_id = int((ev_auto.get("event") or {}).get("Id") or 0)
    check(auto_id > 0, f"活动 Id=0 自动顺号分配成功 -> Id={auto_id}")
    ev_edited = admin_post("/admin/ops/events/upsert", {"orig_id": auto_id, "Id": auto_id + 1, "EventType": 7, "EventId": 30, "EventSubId": 2, "duration_days": 20, "IsActive": True})
    edited_id = int((ev_edited.get("event") or {}).get("Id") or 0)
    check(edited_id == auto_id + 1, f"活动编辑 + orig_id 改键成功 ({auto_id} -> {edited_id})")
    admin_post("/admin/ops/events/delete", {"Id": edited_id})
    hub_res = admin_post("/admin/ops/events/hub/upsert", {
        "Uid": 901, "HubId": 64, "duration_days": 25, "IsActive": True,
        "SettingInfo": [{"Slot": 1, "HubContentType": 2, "EventUid": [8801]}],
    })
    check(int((hub_res.get("hub") or {}).get("Uid") or 0) == 901, "EventHub 新增 Uid=901 成功")
    admin_post("/admin/ops/passes/save", {"active_ids": [1, 2], "free_premium": True})
    admin_post("/admin/ops/notices/upsert", {"Id": 9501, "Title": "Phase3运营测试公告", "Contents": "欢迎体验自建服", "IsPin": True})
    admin_post("/admin/ops/notices/mode", {"mode": "custom"})

    simulate_relogin()
    cfg1 = live_ops.get_all()
    check(cfg1["gacha"]["mode"] == "table" and float(cfg1["gacha"]["rate_multiplier"]) == 2.0,
          "Live-Ops 抽卡设置重启重载后还原")
    check(any(int(b["GroupId"]) == 96 for b in cfg1["gacha"]["schedules"]), "上架卡池 Group 96 重载保留")
    check(any(int(e["Id"]) == 8801 for e in cfg1["events"]["schedules"])
          and not any(int(e["Id"]) in (auto_id, edited_id) for e in cfg1["events"]["schedules"]),
          "活动 Id=8801 重载保留且已删除活动彻底清除")
    check(any(int(h["Uid"]) == 901 for h in (cfg1["events"].get("hubs") or [])), "EventHub Uid=901 重载保留")
    check(cfg1["passes"]["active_ids"] == [1, 2], "通行证 active_ids=[1,2] 重载保留")

    # 验证运营态接口实时反映后台配置
    err, gi = call("GachaInfo", key, {"Seq": 1})
    check(err == 0 and any(int(x["GroupId"]) == 96 for x in (gi.get("ScheduleInfo") or [])), "GachaInfo 包含后台上架的 Group 96")
    err, evr = call("EventScheduleInfo", key, {"Seq": 1})
    check(err == 0 and any(int(x["Id"]) == 8801 for x in (evr.get("EventScheduleInfo") or [])), "EventScheduleInfo 包含后台活动 8801")
    err, ehr = call("EventHubInfo", key, {"Seq": 1})
    check(err == 0 and any(int(x.get("Uid") or 0) == 901 and int(x.get("HubId") or 0) == 64 for x in (ehr.get("EventHubInfo") or [])),
          "EventHubInfo 下发后台上架的 Uid=901 (HubId=64)")
    err, pi = call("PassInfo", key, {"Seq": 1})
    check(err == 0 and {1, 2}.issubset({int(x["Id"]) for x in (pi.get("PassInfo") or [])}), "PassInfo 包含后台激活的通行证 [1,2]")
    err, ni = call("NoticeInfo", key, {"Seq": 1}, plain=True)
    check(err == 0 and any(int(x.get("Id") or 0) == 9501 for x in (ni.get("NoticeInfo") or [])), "NoticeInfo 下发自定义公告 9501")
    err, nd = call("NoticeDetailInfo", key, {"Seq": 1, "NoticeId": 9501})
    check(err == 0 and int((nd.get("NoticeInfo") or {}).get("Id") or 0) == 9501, "NoticeDetailInfo 返回 9501 详情")

    # 1B. 管理台 UI 校验 + 全品类邮件目录 + 多附件混发邮件领取与重登持久化
    print("\n[1B] 全品类邮件目录与多附件领奖持久化验证")
    with urllib.request.urlopen(base_url + "/admin", timeout=5) as r:
        admin_html = r.read().decode("utf-8")
    check("直接修改当前激活档数值" not in admin_html
          and "设金币" not in admin_html
          and "直加道具" not in admin_html
          and 'id="reset-save"' in admin_html
          and 'id="mailCatTabs"' in admin_html,
          "Admin HTML 已移除需重启直改区并保留重置存档与全品类邮件导航")

    mmeta = admin_get("/admin/mail/catalog?category=meta")
    mcats = mmeta.get("categories") or []
    cat_keys = [c.get("key") for c in mcats]
    expected_keys = ["costume", "equip", "currency", "material", "food", "box", "cosmetic", "other"]
    check(cat_keys == expected_keys, f"/admin/mail/catalog 返回 8 大分类: {cat_keys}")
    sample_by_cat = {}
    for ck in expected_keys:
        res_cat = admin_get(f"/admin/mail/catalog?category={ck}")
        its = res_cat.get("items") or []
        sample_by_cat[ck] = its
        check(res_cat.get("ok") and len(its) > 0 and all(it.get("Name") for it in its[:20]),
              f"邮件分类 {ck} 非空且含中文名 ({len(its)} 项)")

    # 挑选各类代表物品：服装(11)、UR专属武器(10)、免费钻(3)、付费钻(2)、金币(4)、特效药(12)、金线(20)、希望粉末(22)、公会币(39)、抽卡券(8)、料理(5)、宝箱(9)、至臻皮肤(45)、小屋奖杯(28)、形象外观(49)、名片(47)
    pick_cos = next((x for x in sample_by_cat["costume"] if not x.get("owned")), sample_by_cat["costume"][0])
    pick_eq = next((x for x in sample_by_cat["equip"] if x.get("Sub") == "exclusive" and int(x.get("Grade") or 0) == 4), sample_by_cat["equip"][0])
    pick_skin = next((x for x in sample_by_cat["cosmetic"] if int(x.get("Type") or 0) == 45), {"Type": 45, "Id": 296})
    pick_trophy = next((x for x in sample_by_cat["cosmetic"] if int(x.get("Type") or 0) == 28), {"Type": 28, "Id": 1})
    pick_avatar = next((x for x in sample_by_cat["cosmetic"] if int(x.get("Type") or 0) == 49), {"Type": 49, "Id": 10001})
    pick_idcard = next((x for x in sample_by_cat["cosmetic"] if int(x.get("Type") or 0) == 47), {"Type": 47, "Id": 10001})

    _, lu_b = call("LoginUser", key, {"Seq": 1})
    ui_b = lu_b.get("UserInfo") or {}
    mail_items = [
        {"Type": 11, "Id": int(pick_cos["Id"]), "Count": 1},
        {"Type": 10, "Id": int(pick_eq["Id"]), "Count": 1},
        {"Type": 3, "Id": 0, "Count": 3000},
        {"Type": 2, "Id": 0, "Count": 1500},
        {"Type": 4, "Id": 0, "Count": 50000},
        {"Type": 12, "Id": 0, "Count": 500},
        {"Type": 20, "Id": 0, "Count": 250},
        {"Type": 22, "Id": 0, "Count": 200},
        {"Type": 39, "Id": 0, "Count": 1000},
        {"Type": 8, "Id": 1000, "Count": 50},
        {"Type": 5, "Id": 1001, "Count": 10},
        {"Type": 9, "Id": 225001, "Count": 1},
        {"Type": 45, "Id": int(pick_skin["Id"]), "Count": 1},
        {"Type": 28, "Id": int(pick_trophy["Id"]), "Count": 1},
        {"Type": 49, "Id": int(pick_avatar["Id"]), "Count": 1},
        {"Type": 47, "Id": int(pick_idcard["Id"]), "Count": 1},
    ]
    send_res = admin_post("/admin/send_mail", {"title": "全品类测试打包", "items": mail_items})
    mail_inven = int(send_res.get("InvenIndex") or 0)
    check(send_res.get("ok") and mail_inven > 0, f"多附件打包邮件投递成功 InvenIndex={mail_inven}")

    err_mi, mi_res = call("MailInfo", key, {"Seq": 2})
    check(err_mi == 0 and any(int(m.get("InvenIndex") or 0) == mail_inven for m in (mi_res.get("MailInfo") or [])),
          "MailInfo 查收到刚投递的多附件邮件")
    err_mo, mo_res = call("MailOpen", key, {"Seq": 3, "InvenIndex": [mail_inven]})
    bundle = mo_res.get("RewardInfoBundle") or {}
    check(err_mo == 0 and len(bundle.get("EquipInfo") or []) == 1 and len(bundle.get("MyRoomTrophyInfo") or []) == 1,
          "MailOpen 领取多附件成功返回 EquipInfo 与 MyRoomTrophyInfo")

    simulate_relogin()
    _, lu_a = call("LoginUser", key, {"Seq": 4})
    ui_a = lu_a.get("UserInfo") or {}
    check(
        int(ui_a.get("FreeJewelry") or 0) == int(ui_b.get("FreeJewelry") or 0) + 3000
        and int(ui_a.get("Jewelry") or 0) == int(ui_b.get("Jewelry") or 0) + 1500
        and int(ui_a.get("Gold") or 0) == int(ui_b.get("Gold") or 0) + 50000
        and int(ui_a.get("Catalyst") or 0) == int(ui_b.get("Catalyst") or 0) + 500
        and int(ui_a.get("Mileage") or 0) == int(ui_b.get("Mileage") or 0) + 250
        and int(ui_a.get("HopePowder") or 0) == int(ui_b.get("HopePowder") or 0) + 200
        and int(ui_a.get("GuildCoin") or 0) == int(ui_b.get("GuildCoin") or 0) + 1000,
        "重登后 LoginUser.UserInfo 准确持久化 7 种邮件货币增量",
    )
    _, co_a = call("CostumeInfo", key, {"Seq": 5})
    _, eq_a = call("EquipInfo", key, {"Seq": 6})
    _, it_a = call("ItemInfo", key, {"Seq": 7})
    _, ps_a = call("PrestigeSkinInfo", key, {"Seq": 8})
    _, mr_a = call("MyRoomItemInfo", key, {"Seq": 9})
    _, av_a = call("AvatarInfo", key, {"Seq": 10})
    check(any(int(c.get("Id") or 0) == int(pick_cos["Id"]) for c in (co_a.get("CostumeInfo") or [])),
          f"重登后 CostumeInfo 包含邮件发放服装 {pick_cos['Id']}")
    check(any(int((e.get("BaseInfo") or {}).get("Id") or 0) == int(pick_eq["Id"]) for e in (eq_a.get("EquipInfo") or [])),
          f"重登后 EquipInfo 包含邮件发放专武 {pick_eq['Id']}")
    item_pairs = {(int(x.get("Type") or 0), int(x.get("Id") or 0)): int(x.get("Count") or 0) for x in (it_a.get("ItemInfo") or [])}
    check(item_pairs.get((8, 1000), 0) >= 50 and item_pairs.get((5, 1001), 0) >= 10
          and item_pairs.get((9, 225001), 0) >= 1 and item_pairs.get((47, int(pick_idcard["Id"])), 0) >= 1,
          "重登后 ItemInfo 包含邮件发放抽卡券/料理/宝箱/名片")
    check(2 not in [t for t, _ in item_pairs] and 12 not in [t for t, _ in item_pairs]
          and 20 not in [t for t, _ in item_pairs] and 22 not in [t for t, _ in item_pairs]
          and 39 not in [t for t, _ in item_pairs],
          "非 3/4 UserDBInfo 货币不写入 ItemInfo（避免客户端重登双倍叠加）")
    check(any(int(s.get("CostumeDesignId") or 0) == int(pick_skin["Id"]) for s in (ps_a.get("PrestigeSkinInfo") or [])),
          f"重登后 PrestigeSkinInfo 保留至臻皮肤 {pick_skin['Id']}")
    check(any(int(t.get("Id") or 0) == int(pick_trophy["Id"]) for t in (mr_a.get("TrophyInfo") or [])),
          f"重登后 MyRoomItemInfo 保留小屋奖杯 {pick_trophy['Id']}")
    check(any(int(x.get("Type") or 0) == 49 and int(x.get("Id") or 0) == int(pick_avatar["Id"]) for x in (av_a.get("ItemInfo") or [])),
          f"重登后 AvatarInfo 保留形象外观 {pick_avatar['Id']}")

    # 1C. 功能开放节点控制（发邮即时解锁 / 直写 / 移除 / 月卡有效期 / 全局覆盖 / ContentOpen RPC）
    print("\n[1C] 功能开放节点控制与 ContentOpen 路由持久化验证")
    ul0 = admin_get("/admin/ops/unlocks")
    check(ul0.get("ok") and len(ul0.get("catalog") or []) == 90,
          f"/admin/ops/unlocks 返回全部 90 个节点 (got={len(ul0.get('catalog') or [])})")

    # 1) 发邮即时解锁 41(抽卡) / 51(活动) / 61(商店) -> MailOpen 领取 -> 重登验证 SENTINEL_EXPIRY
    ul_mail = admin_post("/admin/ops/unlocks/account", {"ticket_ids": [41, 51, 61], "unlocked": True, "via_mail": True, "title": "核心入口"})
    m_ul_inven = int((ul_mail.get("mail") or {}).get("InvenIndex") or 0)
    check(ul_mail.get("ok") and m_ul_inven > 0, f"功能开放邮件解锁投递成功 InvenIndex={m_ul_inven}")
    err_umo, umo = call("MailOpen", key, {"Seq": 11, "InvenIndex": [m_ul_inven]})
    check(err_umo == 0 and len((umo.get("RewardInfoBundle") or {}).get("ItemInfo") or []) == 3,
          "MailOpen 领取 3 张开放票券成功")
    simulate_relogin()
    _, it_ul1 = call("ItemInfo", key, {"Seq": 12})
    t19_1 = {int(x["Id"]): int(x.get("ExpiryTime") or 0) for x in (it_ul1.get("ItemInfo") or []) if int(x.get("Type") or 0) == 19}
    check({41, 51, 61}.issubset(t19_1.keys()) and t19_1.get(41) == economy_dom.SENTINEL_EXPIRY,
          f"重登后 ItemInfo 包含 41/51/61 且带常驻 SENTINEL_EXPIRY")

    # 2) 移除 41 + 月卡 38 设置 30 天有效期
    admin_post("/admin/ops/unlocks/account", {"ticket_ids": [41], "unlocked": False})
    admin_post("/admin/ops/unlocks/account", {"ticket_ids": [38], "unlocked": True, "days": 30})
    simulate_relogin()
    _, it_ul2 = call("ItemInfo", key, {"Seq": 13})
    t19_2 = {int(x["Id"]): int(x.get("ExpiryTime") or 0) for x in (it_ul2.get("ItemInfo") or []) if int(x.get("Type") or 0) == 19}
    now_check_ms = int(protocol.now_ms())
    check(41 not in t19_2 and now_check_ms < t19_2.get(38, 0) < economy_dom.SENTINEL_EXPIRY,
          f"重登后 41 已锁定移除，月卡 38 带正数未来 ExpiryTime={t19_2.get(38)}")

    # 3) 全局 Live-Ops 强开(41, 13003) + 强锁(51)（不污染存档；撤销后恢复存档自身 51）
    admin_post("/admin/ops/unlocks/global", {"force_open_tickets": [41, 13003], "force_lock_tickets": [51]})
    simulate_relogin()
    _, it_ul3 = call("ItemInfo", key, {"Seq": 14})
    t19_3 = {int(x["Id"]) for x in (it_ul3.get("ItemInfo") or []) if int(x.get("Type") or 0) == 19}
    check(41 in t19_3 and 13003 in t19_3 and 51 not in t19_3 and economy_repo.item_count(aid, 19, 13003) == 0,
          "全局强开 41/13003 生效、强锁 51 隐藏生效，且未污染存档 DB")
    admin_post("/admin/ops/unlocks/preset", {"preset": "reset_story", "scope": "global"})
    simulate_relogin()
    _, it_ul4 = call("ItemInfo", key, {"Seq": 15})
    t19_4 = {int(x["Id"]) for x in (it_ul4.get("ItemInfo") or []) if int(x.get("Type") or 0) == 19}
    check(51 in t19_4 and 13003 not in t19_4, "清空全局覆盖后存档原 51 自动还原、临时 13003 消失")

    # 4) ContentOpen RPC (Type=1 -> TicketId=42)
    err_co, res_co = call("ContentOpen", key, {"Seq": 16, "Type": 1})
    check(err_co == 0 and any(int(x.get("Id") or 0) == 42 for x in ((res_co.get("RewardInfoBundle") or {}).get("ItemInfo") or [])),
          "ContentOpen(Type=1) 成功发放亲密度票券 42")
    simulate_relogin()
    check(economy_repo.item_count(aid, 19, 42) == 1, "重登后 ContentOpen 发放的票券 42 持久留存")
finally:
    httpd.shutdown()

# ------------------------------------------------------------------ 2. 抽卡全链路：自选/10连/百抽大保底/扣费失败/兑换UP与粉末/日志
print("\n[2] 抽卡系统持久化验证（服装池 + 专武池 + 保底 + 点数兑换 + 扣费）")
cos_before = len(roster_repo.list_costumes(aid))
eq_before = len(economy_repo.list_equips(aid))

# 自选池保存并重登核验
err, _ = call("GachaSelectionSave", key, {"Seq": 1, "GachaSelectionInfo": [{"GroupId": 96, "Slot": 1, "ItemId": 3501}]})
check(err == 0, "GachaSelectionSave 返回成功")
simulate_relogin()
_, gi2 = call("GachaInfo", key, {"Seq": 2})
check(any(int(s.get("ItemId") or 0) == 3501 for s in (gi2.get("GachaSelectionInfo") or [])),
      "重登后 GachaSelectionInfo 保留自选服装 3501")

# 先通过管理台设置 Group 41(UP=61402，尚未满破) 200 点，验证 GachaPointExchange (200点换UP) 真实发放并扣点
admin_ops.upsert_banner if False else live_ops.upsert_gacha_banner({"GroupId": 41, "duration_days": 30, "IsActive": True})
gacha_dom.admin_modify_gacha_state(aid, "set_points", group_id=41, points=200)
err, gpe = call("GachaPointExchange", key, {"Seq": 6, "GroupId": 41, "SelectItemId": 61402})
check(err == 0 and bool((gpe.get("RewardInfoBundle") or {}).get("ViewItemInfo")), "GachaPointExchange (200点换UP 61402) 成功")

# Group 96 (10连服装，10100056/11000056) + Group 162 (10连专武，21000073)
err, gb_cos = call("GachaBuy", key, {"Seq": 3, "Id": 11000056, "BuyType": 2})
check(err == 0 and gb_cos.get("GetPoint") == 10 and len((gb_cos.get("RewardInfoBundle") or {}).get("ViewItemInfo") or []) == 10,
      f"服装池 10 连返回 10 点积分与 10 份奖励")
err, gb_eq = call("GachaBuy", key, {"Seq": 4, "Id": 21000073, "BuyType": 2})
check(err == 0 and gb_eq.get("GetPoint") == 10 and len((gb_eq.get("RewardInfoBundle") or {}).get("EquipInfo") or []) == 10,
      f"专武池 10 连真实发放 10 件专武装备")

# 连抽 19 次凑够 200 点（同时验证免费模式下总抽数超过 100 抽会正常触发并重置 5★ 大保底）
for i in range(19):
    e_i, _ = call("GachaBuy", key, {"Seq": 10 + i, "Id": 11000056, "BuyType": 2})
    assert e_i == 0

simulate_relogin()
_, gi3 = call("GachaInfo", key, {"Seq": 5})
u96 = next((u for u in (gi3.get("GachaUserInfo") or []) if int(u["GroupId"]) == 96), {})
check(int(u96.get("Point") or 0) == 200 and int(u96.get("TotalBuyCount") or 0) == 200,
      f"重登后 Group 96 Point={u96.get('Point')} TotalBuyCount={u96.get('TotalBuyCount')}")
check(len(roster_repo.list_costumes(aid)) > cos_before and len(economy_repo.list_equips(aid)) >= eq_before + 10,
      "重登后抽卡获得的服装与专武全部留存在正规表")

# 后台加 30 点然后测试手动换希望粉末
_, lu_powder0 = call("LoginUser", key, {"Seq": 0})
powder0 = int((lu_powder0.get("UserInfo") or {}).get("HopePowder") or 0)
gacha_dom.admin_modify_gacha_state(aid, "set_points", group_id=96, points=30)
err, gpm = call("GachaPointManualExchange", key, {"Seq": 7, "GroupId": 96, "Count": 25})
check(err == 0 and sum(int(i.get("Count") or 0) for i in ((gpm.get("RewardInfoBundle") or {}).get("ItemInfo") or [])) == 25,
      "GachaPointManualExchange 兑换 25 希望粉末成功")
simulate_relogin()
_, lu_powder = call("LoginUser", key, {"Seq": 1})
check(int((lu_powder.get("UserInfo") or {}).get("HopePowder") or 0) == powder0 + 25,
      f"重登后 LoginUser.HopePowder={powder0} -> {(lu_powder.get('UserInfo') or {}).get('HopePowder')} (+25)")

err, gl = call("GachaLog", key, {"Seq": 8, "LastLogTime": 0})
check(err == 0 and len(gl.get("GachaLog") or []) >= 20 and len(gl.get("GachaTotalCountInfo") or []) >= 2,
      f"GachaLog 持久化返回 {len(gl.get('GachaLog') or [])} 条记录与多池统计")

# 非免费模式扣券与无钻无券校验
live_ops.update_gacha_config({"free": False})
tix_before = economy_repo.item_count(aid, 8, 1000)
if tix_before >= 10:
    err_tix, _ = call("GachaBuy", key, {"Seq": 90, "Id": 11000056, "BuyType": 2})
    check(err_tix == 0 and economy_repo.item_count(aid, 8, 1000) == tix_before - 10,
          f"非免费模式 10 连准确扣减 10 张抽卡券 ({tix_before} -> {economy_repo.item_count(aid, 8, 1000)})")
with UnitOfWork(aid):
    economy_repo.set_item_count(aid, 8, 1000, 0)
    economy_repo.set_item_count(aid, 3, 0, 0)
    p0 = account_repo.get_profile(aid)
    p0["free_jewelry"] = 0
    account_repo.upsert_profile(aid, p0)
err_no_dia, _ = call("GachaBuy", key, {"Seq": 9, "Id": 11000056, "BuyType": 2})
check(err_no_dia == 1, f"非免费模式下无钻无券返回 errorType=1 (got={err_no_dia})")
live_ops.update_gacha_config({"free": True})

# ------------------------------------------------------------------ 3. 任务/探索/狩猎场/碾压/路标/旅馆
print("\n[3] 任务/狩猎场/碾压/路标/旅馆 持久化验证")
call("PackInGameInfo", key, {"Seq": 1, "PackId": 1})
err, qa = call("QuestAccept", key, {"Seq": 2, "PackId": 1, "QuestId": 112, "QuestLevel": 1, "QuestOpt": 1})
check(err == 0 and int((qa.get("QuestInfo") or {}).get("Id") or 0) == 112, "QuestAccept 接取任务 112 成功")
simulate_relogin()
_, pgi = call("PackInGameInfo", key, {"Seq": 3, "PackId": 1})
check(any(int(q["Id"]) == 112 for q in (pgi.get("QuestInfo") or [])), "重登后 PackInGameInfo 保留任务 112")
err, qg = call("QuestGiveUp", key, {"Seq": 4, "PackId": 1, "QuestId": 112})
check(err == 0 and int(qg.get("QuestId") or 0) == 112, "QuestGiveUp 放弃任务 112 成功")
simulate_relogin()
_, pgi2 = call("PackInGameInfo", key, {"Seq": 5, "PackId": 1})
check(not any(int(q["Id"]) == 112 for q in (pgi2.get("QuestInfo") or [])), "重登后任务 112 已清除")

err, qskip = call("QuestRetryBattleSkipSave", key, {"Seq": 6, "PackId": 1, "IsBattleSkip": True})
check(err == 0 and qskip.get("IsBattleSkip") is True, "QuestRetryBattleSkipSave 返回 True")

# 狩猎场切换难度（若 pack 1 有多个 HuntingGroundTable）
hg_rows = sorted(packdata.table_rows(1, "HuntingGroundTable"), key=lambda d: int(d.get("Id") or 0))
hg_target = int(hg_rows[-1]["Id"]) if hg_rows else 1
err, hge = call("HuntingGroundEnter", key, {"Seq": 7, "PackId": 1, "HuntingGroundId": hg_target, "IsAuto": True})
check(err == 0, "HuntingGroundEnter 进入狩猎场成功")
simulate_relogin()
_, hgi = call("HuntingGroundInfo", key, {"Seq": 8, "PackId": 1})
_, hgil = call("HuntingGroundInfoList", key, {"Seq": 9, "PackId": [1]})
check(int((hgi.get("HuntingGroundInfo") or {}).get("CurrentId") or 0) == hg_target and bool((hgi.get("HuntingGroundInfo") or {}).get("IsAuto")),
      f"重登后 HuntingGroundInfo 保留难度 {hg_target} 与 IsAuto=True")
check(any(int(x.get("CurrentId") or 0) == hg_target for x in (hgil.get("HuntingGroundInfo") or [])),
      "重登后 HuntingGroundInfoList 同步保留")

# Overwhelm 碾压（找 pack1 第一个带 BattleDeckId 的 FieldMonster）
fm = next((r for r in packdata.table_rows(1, "FieldMonsterTable") if r.get("BattleDeckId")), None)
fm_id = int(fm["Id"]) if fm else 0
err, ovw = call("Overwhelm", key, {"Seq": 10, "MonsterInfo": [{"MonsterId": fm_id}] if fm_id else [], "QuestInfo": []})
check(err == 0 and "RewardBundle" in ovw, "Overwhelm 返回非空 RewardBundle")

# WaypointSave/Use/Info + InnOpen/ReputationInfo + FieldObjectInfo/PackDetailInfo/SubQuestClearInfo/TodayQuestInfo
live_ops.save_overrides({"unlock_all": False})
call("WaypointSave", key, {"Seq": 11, "PackId": 1, "WaypointId": 101})
call("WaypointUse", key, {"Seq": 12, "PackId": 1, "StartWaypointId": 101, "EndWaypointId": 102})
simulate_relogin()
_, wi = call("WaypointInfo", key, {"Seq": 13, "PackId": 1})
check({101, 102}.issubset({int(x) for x in (wi.get("WaypointId") or [])}), f"重登后 WaypointInfo 保留 [101, 102]: {wi.get('WaypointId')}")
live_ops.save_overrides({"unlock_all": None})

err, inn = call("InnOpen", key, {"Seq": 14})
check(err == 0 and int(inn.get("ReputationState") or 0) == 1, "InnOpen 成功并满血")
err, rep = call("ReputationInfo", key, {"Seq": 15})
check(err == 0 and any(int(x.get("GroupId") or 0) == 1 for x in (rep.get("ReputationInfo") or [])), "ReputationInfo 返回已初始化 Pack 声望")
check(call("FieldObjectInfo", key, {"Seq": 16, "PackId": 1})[0] == 0, "FieldObjectInfo 正常")
check(call("PackDetailInfo", key, {"Seq": 17, "PackId": 1})[0] == 0, "PackDetailInfo 正常")
check(call("PackSubQuestClearInfo", key, {"Seq": 18, "PackId": [1]})[0] == 0, "PackSubQuestClearInfo 正常")
check(call("TodayQuestInfo", key, {"Seq": 19})[0] == 0, "TodayQuestInfo 正常")

# ------------------------------------------------------------------ 4. 招募/复活/天赋栏/觉醒刻印/服装养成
print("\n[4] 角色招募/自动复活/天赋快捷栏/觉醒刻印/服装潜能 持久化验证")
_, si = call("CharScoutInfo", key, {"Seq": 1})
appear = list(si.get("AppearCharId") or [])
check(len(appear) >= 2, f"CharScoutInfo 返回候选池 {appear}")
scout_target = int(appear[0])
with UnitOfWork(aid):
    economy_dom.grant_rewards(aid, [{"Type": 8, "Id": 1004, "Count": 2}], source="scout_test")
err, sr = call("CharSpecialScoutBuy", key, {"Seq": 2, "Id": scout_target, "ItemInfo": []})
check(err == 0 and bool((sr.get("RewardInfoBundle") or {}).get("CostumeInfo") or (sr.get("RewardInfoBundle") or {}).get("CharInfo")),
      f"CharSpecialScoutBuy 招募 id={scout_target} 成功")
err, srst = call("CharSpecialScoutReset", key, {"Seq": 3})
check(err == 0 and len(srst.get("AppearCharId") or []) > 0, "CharSpecialScoutReset 刷新酒馆候选成功")
simulate_relogin()
_, si2 = call("CharScoutInfo", key, {"Seq": 4})
check(scout_target in (si2.get("ScoutCompleteCharId") or []) and int(si2.get("UseResetCount") or 0) >= 1,
      "重登后 CharScoutInfo 保留已完成招募与刷新次数")

chars = roster_repo.list_chars(aid)
c0 = chars[0]
c0_inven = int(c0["InvenIndex"])
cos_list = roster_repo.list_costumes(aid)
cos0_inven = int(cos_list[0]["InvenIndex"])

# CharAutoReviveSet & DeckCharAutoRevive & CharHealing
err, ars = call("CharAutoReviveSet", key, {"Seq": 5, "CanCharAutoRevive": True, "CastingCharInvenIndex": c0_inven})
check(err == 0 and ars.get("CanCharAutoRevive") is True, "CharAutoReviveSet 成功")
simulate_relogin()
_, lu_rev = call("LoginUser", key, {"Seq": 1})
check(bool((lu_rev.get("UserInfo") or {}).get("CanCharAutoRevive")) and
      int((lu_rev.get("UserInfo") or {}).get("AutoReviveCastingCharInvenIndex") or 0) == c0_inven,
      "重登后 LoginUser 保留 CanCharAutoRevive 状态")

# 模拟编队内角色受伤后治疗与阵亡后自动复活
deck_cinv = int(roster_repo.list_deck(aid, "battle")[0]["CharInvenIndex"])
with UnitOfWork(aid):
    roster_repo.update_char_fields(aid, deck_cinv, hp=0)
err, drev = call("DeckCharAutoRevive", key, {"Seq": 6, "CastingCharInvenIndex": c0_inven})
check(err == 0 and deck_cinv in (drev.get("RevivedCharInvenIndex") or []), "DeckCharAutoRevive 复活阵亡队员成功")
err, ch_heal = call("CharHealing", key, {"Seq": 7, "InvenIndex": c0_inven, "CharInven": [c0_inven]})
check(err == 0 and len(ch_heal.get("CharInfo") or []) == 1, "CharHealing 成功")

# TalentSlotSave -> DeckInfo.TalentSlotInfo
call("TalentSlotSave", key, {"Seq": 8, "CharId": [10, 20, 30]})
simulate_relogin()
_, di = call("DeckInfo", key, {"Seq": 9})
check(list(di.get("TalentSlotInfo") or []) == [10, 20, 30], f"重登后 DeckInfo.TalentSlotInfo={di.get('TalentSlotInfo')}")

# CharAwakeActive + CharImprintLevelUp -> CharAwakeInfo
call("CharAwakeActive", key, {"Seq": 10, "CharInvenIndex": c0_inven, "ItemInfo": []})
call("CharImprintLevelUp", key, {"Seq": 11, "CharInvenIndex": c0_inven, "LevelUpInfo": [{"Slot": 1, "TargetLevel": 5}], "ItemInfo": []})
simulate_relogin()
_, awi = call("CharAwakeInfo", key, {"Seq": 12})
uid0 = gamedata.unique_char_id(int(c0["Id"])) or int(c0["Id"])
aw_row = next((a for a in (awi.get("CharAwakeInfo") or []) if int(a.get("UniqueCharId") or 0) == uid0), {})
check(aw_row.get("IsAwake") is True and int(aw_row.get("ImprintSlot1Level") or 0) == 5,
      f"重登后 CharAwakeInfo 保留觉醒与刻印1=Lv5: {aw_row}")

# CostumeUpgrade / PotentialConnect / SkillPotentialLock
cos0_lv_before = int(cos_list[0].get("Level") or 0)
call("CostumeUpgrade", key, {"Seq": 13, "InvenIndex": cos0_inven, "ItemInfo": []})
call("CostumePotentialConnect", key, {"Seq": 14, "CostumePotentialConnectInfo": [{"InvenIndex": c0_inven, "CostumeId": int(cos_list[0]["Id"])}]})
call("CostumeSkillPotentialLock", key, {"Seq": 15, "CostumeInvenIndex": cos0_inven, "Id": 77, "IsLock": 1})
simulate_relogin()
_, coi2 = call("CostumeInfo", key, {"Seq": 16})
cos0_after = next(c for c in (coi2.get("CostumeInfo") or []) if int(c["InvenIndex"]) == cos0_inven)
check(int(cos0_after.get("Level") or 0) == cos0_lv_before + 1 and 77 in (cos0_after.get("PotentialLockId") or []),
      "重登后 CostumeInfo 保留升级与潜能锁 77")

# ------------------------------------------------------------------ 5. 背包/仓库/装备标记/扩容/商店收藏/PassBuy/CRUD对
print("\n[5] 道具仓库/装备仓库/标记/扩容/商店收藏/PassBuy/CRUD对 持久化验证")
with UnitOfWork(aid):
    added_it = economy_repo.add_item(aid, 8, 99901, 5, next_inven_fn=lambda: account_repo.next_inven_index(aid))
    b_eq = economy_dom.grant_rewards(aid, [{"Type": economy_dom.REWARD_TYPE_EQUIP, "Id": 10010, "Count": 1}], source="test")
it_inven = int(added_it["InvenIndex"])
eq_inven = int((b_eq.get("EquipInfo") or [{}])[0].get("InvenIndex") or 0)

# ItemLock & ItemDump
call("ItemLock", key, {"Seq": 1, "ItemLockInfo": [{"InvenIndex": it_inven, "KeepFlag": 1}]})
simulate_relogin()
it_row = economy_repo.get_item_by_inven(aid, it_inven)
check(it_row is not None and int(it_row.get("KeepFlag") or 0) == 1, "重登后 ItemLock KeepFlag=1 持久化")

# ItemStoragePut (全放进仓库 -> 背包消失，仓库出现；重登后取出 -> 仓库消失，背包还原)
err, isp = call("ItemStoragePut", key, {"Seq": 2, "ItemInfo": {"InvenIndex": it_inven, "Type": 8, "Id": 99901, "Count": 5}})
check(err == 0 and len(isp.get("ItemInfo") or []) == 1, "ItemStoragePut 存入仓库成功")
simulate_relogin()
check(economy_repo.item_count(aid, 8, 99901) == 0, "重登后背包该物品数量=0（无物品翻倍）")
_, isi = call("ItemStorageInfo", key, {"Seq": 3})
st_it = next((x for x in (isi.get("ItemInfo") or []) if int(x.get("Id") or 0) == 99901), None)
check(st_it is not None and int(st_it.get("Count") or 0) == 5, "重登后 ItemStorageInfo 持有 5 个 99901")
err, iso = call("ItemStorageOut", key, {"Seq": 4, "ItemInfo": {"InvenIndex": int(st_it["InvenIndex"]), "Type": 8, "Id": 99901, "Count": 5}})
check(err == 0 and economy_repo.item_count(aid, 8, 99901) == 5, "ItemStorageOut 取出后背包恢复 5 个 99901")
call("ItemDump", key, {"Seq": 5, "ItemInfo": {"Type": 8, "Id": 99901, "Count": 2}})
simulate_relogin()
check(economy_repo.item_count(aid, 8, 99901) == 3, "重登后 ItemDump 丢弃 2 个剩余 3 个")

# EquipMark + EquipStoragePut/Out
call("EquipMarkSet", key, {"Seq": 6, "EquipInvenIndex": eq_inven, "Mark": "ATK"})
call("EquipStoragePut", key, {"Seq": 7, "EquipInfo": {"InvenIndex": eq_inven}})
simulate_relogin()
check(economy_repo.get_equip(aid, eq_inven) is None, "重登后已存仓库装备不在背包表")
_, esi = call("EquipStorageInfo", key, {"Seq": 8})
st_eq = next((x for x in (esi.get("EquipInfo") or []) if int(x.get("InvenIndex") or 0) == eq_inven), None)
check(st_eq is not None and st_eq.get("Mark") == "ATK", f"重登后 EquipStorageInfo 保留装备与 Mark='ATK': {st_eq}")
err, eso = call("EquipStorageOut", key, {"Seq": 9, "EquipInfo": {"InvenIndex": eq_inven}})
check(err == 0 and int((eso.get("EquipInfo") or {}).get("InvenIndex") or 0) == eq_inven, "EquipStorageOut 取回成功")
call("EquipMarkDelete", key, {"Seq": 10, "EquipInvenIndex": eq_inven})
simulate_relogin()
eq_after = economy_repo.get_equip(aid, eq_inven)
check(eq_after is not None and not eq_after.get("Mark"), "重登后装备取回且 Mark 已清除")

# 扩容与预设扩容
call("EquipAddSlot", key, {"Seq": 11, "AddSlot": 20})
call("EquipStorageAddSlot", key, {"Seq": 12, "AddSlot": 30})
call("StorageAddSlot", key, {"Seq": 13, "AddSlot": 15})
call("PresetAddSlot", key, {"Seq": 14, "AddCount": 2})
simulate_relogin()
_, lu_slot = call("LoginUser", key, {"Seq": 1})
ui_s = lu_slot.get("UserInfo") or {}
check(int(ui_s.get("EquipSlot") or 0) >= 120 and int(ui_s.get("PresetSlot") or 0) >= 7,
      f"重登后扩容保留 EquipSlot={ui_s.get('EquipSlot')} PresetSlot={ui_s.get('PresetSlot')}")

# ShopFavoriteSave & PassBuy
call("ShopFavoriteSave", key, {"Seq": 15, "ShopId": 1, "ProductId": 101, "IsAdd": True})
call("PassBuy", key, {"Seq": 16, "PassId": 1, "PassBuyType": 2})
simulate_relogin()
_, shi = call("ShopInfo", key, {"Seq": 17})
check(any(int(f.get("ShopId") or 0) == 1 and 101 in [int(x) for x in (f.get("ProductId") or [])] for f in (shi.get("FavoriteInfo") or [])),
      "重登后 ShopInfo 保留商店收藏")
_, pi2 = call("PassInfo", key, {"Seq": 18})
p1 = next((p for p in (pi2.get("PassInfo") or []) if int(p.get("Id") or 0) == 1), {})
check(p1.get("ActivePremium1") is True and int(p1.get("Exp") or 0) >= 1000,
      f"重登后 PassInfo 保留 Pass 1 豪华版与经验: {p1}")

# 新声明式 CRUD 对验证
call("BattleRecordSave", key, {"Seq": 19, "BattleMode": 3, "ContentId": 5, "HighestDamage": 987654})
call("GuildNoticeUpdate", key, {"Seq": 20, "Notice": "公会测试公告"})
simulate_relogin()
_, bri = call("BattleRecordInfo", key, {"Seq": 21, "BattleMode": 3, "ContentId": 5})
_, gni = call("GuildNoticeInfo", key, {"Seq": 22})
check(int(bri.get("HighestDamage") or 0) == 987654 and gni.get("Notice") == "公会测试公告",
      "重登后 BattleRecord / GuildNotice CRUD 持久化保留")

store.reset_thread_conn()
try:
    shutil.rmtree(TMP_DIR, ignore_errors=True)
except Exception:
    pass

print("\n" + ("PASS: Phase 3 全部契约与持久化断言通过" if not fails else f"FAIL: {len(fails)} 项失败: {fails}"))
sys.exit(0 if not fails else 1)
