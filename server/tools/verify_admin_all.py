# -*- coding: utf-8 -*-
"""Admin 控制台全量 45 端点与 UI 路由契约隔离验证。

严格隔离：使用临时 BD2_STATE_DB 与临时 BD2_LIVE_OPS_PATH，拉起随机端口的 admin.Handler，
逐一验证 admin.py 中全部 15 个 GET 路由与 30 个 POST 路由（含正反用例、保护锁防删、
重置守卫、跨连接与 live_ops 重载持久化）以及 admin_ui.html 引用的路径一致性。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

TMP_DIR = tempfile.mkdtemp(prefix="bd2-admin-all-")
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
import live_ops  # noqa: E402
import store  # noqa: E402
from domain import slots as slots_dom  # noqa: E402
from store.repos import account_repo  # noqa: E402

store.init_db(TMP_DB)
live_ops.reload()

fails: list[str] = []


def check(cond: bool, msg: str) -> None:
    print(("  OK  " if cond else "  !!  ") + msg)
    if not cond:
        fails.append(msg)


srv = ThreadingHTTPServer(("127.0.0.1", 0), admin.Handler)
srv.daemon_threads = True
port = srv.server_port
th = threading.Thread(target=srv.serve_forever, daemon=True)
th.start()
BASE = f"http://127.0.0.1:{port}"


def http_req(method: str, path: str, body: dict | None = None, headers: dict | None = None) -> tuple[int, str, bytes]:
    hdr = dict(headers or {})
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        hdr.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=hdr)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.headers.get("Content-Type", ""), r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Content-Type", ""), e.read()


def jget(path: str) -> tuple[int, dict]:
    st, _, raw = http_req("GET", path)
    return st, json.loads(raw.decode("utf-8"))


def jpost(path: str, body: dict | None = None, headers: dict | None = None) -> tuple[int, dict]:
    st, _, raw = http_req("POST", path, body if body is not None else {}, headers=headers)
    return st, json.loads(raw.decode("utf-8"))


try:
    # 0. 核对 admin_ui.html 中的 /admin/... 路径与 admin.py 完全吻合
    print("\n[0] admin_ui.html 引用路径核对")
    ui_html = open(admin.UI_HTML_PATH, encoding="utf-8").read()
    ui_paths = {p.split("?")[0] for p in re.findall(r"/admin/[a-zA-Z0-9_/?=&-]+", ui_html)}
    py_txt = open(os.path.join(SERVER_DIR, "admin.py"), encoding="utf-8").read()
    py_paths = set(re.findall(r'"(/admin/[^"]+)"', py_txt))
    missing_paths = sorted(ui_paths - py_paths)
    check(len(ui_paths) >= 35 and not missing_paths,
          f"admin_ui.html 全部 {len(ui_paths)} 条路径均在 admin.py 中定义 (missing={missing_paths})")

    # 1. GET 接口全覆盖 (15 路由)
    print("\n[1] 全部 15 个 GET 接口")
    for p in ("/", "/admin", "/admin/"):
        st, ct, raw = http_req("GET", p)
        check(st == 200 and "text/html" in ct and b"admin" in raw.lower(), f"GET {p} 返回 HTML ({len(raw)} B)")

    st, r_slots = jget("/admin/slots")
    check(st == 200 and r_slots.get("ok") and len(r_slots.get("slots") or []) >= 1, "GET /admin/slots")
    st, r_state = jget("/admin/state")
    check(st == 200 and "slot" in r_state and "profile" in r_state and "gacha" in r_state, "GET /admin/state")
    st, r_sum = jget("/admin/summary")
    check(st == 200 and "user" in r_sum and "counts" in r_sum, "GET /admin/summary")
    st, r_acc = jget("/admin/accounts")
    check(st == 200 and r_acc.get("current") and len(r_acc.get("accounts") or []) >= 1, "GET /admin/accounts")
    st, r_ch = jget("/admin/chars")
    check(st == 200 and isinstance(r_ch, list) and len(r_ch) > 10, f"GET /admin/chars ({len(r_ch)})")
    st, r_co = jget("/admin/costumes")
    check(st == 200 and isinstance(r_co, list) and len(r_co) > 10, f"GET /admin/costumes ({len(r_co)})")

    st, r_meta = jget("/admin/mail/catalog?category=meta")
    cats = [c.get("key") for c in (r_meta.get("categories") or []) if c.get("key")]
    check(st == 200 and r_meta.get("ok") and len(cats) >= 5, f"GET /admin/mail/catalog?category=meta ({cats})")
    cat_ok = True
    for c in cats:
        stc, rc = jget(f"/admin/mail/catalog?category={c}")
        if stc != 200 or not rc.get("ok"):
            cat_ok = False
    check(cat_ok, f"GET /admin/mail/catalog 全 {len(cats)} 个分类正常返回")

    st, r_cfg = jget("/admin/ops/config")
    check(st == 200 and r_cfg.get("ok") and "gacha" in (r_cfg.get("config") or {}), "GET /admin/ops/config")
    st, r_gc = jget("/admin/ops/gacha/catalog")
    check(st == 200 and r_gc.get("ok") and len(r_gc.get("catalog") or []) > 50, "GET /admin/ops/gacha/catalog")
    st, r_gs = jget("/admin/ops/gacha/state")
    check(st == 200 and r_gs.get("ok") and isinstance(r_gs.get("state"), dict), "GET /admin/ops/gacha/state")
    st, r_ec = jget("/admin/ops/events/catalog")
    check(st == 200 and r_ec.get("ok") and len(r_ec.get("catalog") or []) >= 1, "GET /admin/ops/events/catalog")
    st, r_em = jget("/admin/ops/events/meta")
    check(st == 200 and r_em.get("ok") and "types" in r_em and "hubs_catalog" in r_em, "GET /admin/ops/events/meta")
    st, r_pc = jget("/admin/ops/passes/catalog")
    check(st == 200 and r_pc.get("ok") and len(r_pc.get("catalog") or []) >= 1, "GET /admin/ops/passes/catalog")
    st, r_ul = jget("/admin/ops/unlocks")
    check(st == 200 and r_ul.get("ok") and len(r_ul.get("catalog") or []) == 90, "GET /admin/ops/unlocks")

    st404, _ = jget("/admin/nonexistent")
    check(st404 == 404, "GET 未知路径返回 404")

    # 2. 存档槽位管理与账护栏 (create/clone/switch/rename/protect/delete/reset/switch_account/unlock_all)
    print("\n[2] 存档槽位生命周期、保护锁、重置守卫与数值修改")
    orig_id = int(r_acc["current"])
    st, c_res = jpost("/admin/slots/create", {"slot_name": "Admin测试新档", "slot_tag": "fresh", "activate": True})
    new_id = int((c_res.get("slot") or {}).get("id") or 0)
    check(st == 200 and c_res.get("ok") and new_id > 0, f"POST /admin/slots/create -> id={new_id}")

    st, cl_res = jpost("/admin/slots/clone", {"id": new_id, "slot_name": "Admin测试克隆", "activate": True})
    clone_id = int((cl_res.get("slot") or {}).get("id") or 0)
    check(st == 200 and cl_res.get("ok") and clone_id > new_id, f"POST /admin/slots/clone -> id={clone_id}")

    st, rn_res = jpost("/admin/slots/rename", {"id": clone_id, "slot_name": "已改名测试档"})
    check(st == 200 and (rn_res.get("slot") or {}).get("slot_name") == "已改名测试档", "POST /admin/slots/rename")

    st, pr_res = jpost("/admin/slots/protect", {"id": clone_id, "protected": True})
    check(st == 200 and (pr_res.get("slot") or {}).get("is_protected") is True, "POST /admin/slots/protect=True")

    st_del_blk, del_blk = jpost("/admin/slots/delete", {"id": clone_id})
    check(st_del_blk == 500 and not del_blk.get("ok"), "受保护槽位删除被阻止")

    st, pr_off = jpost("/admin/slots/protect", {"id": clone_id, "protected": False})
    check(st == 200 and (pr_off.get("slot") or {}).get("is_protected") is False, "POST /admin/slots/protect=False")

    # 在 clone_id 上验证货币/等级/发道具/发邮件/全解锁/重置
    st, cur_res = jpost("/admin/set_currency", {"gold": 88888, "freeJewelry": 7777})
    _, sum1 = jget("/admin/summary")
    check(st == 200 and cur_res.get("ok") and sum1["user"]["Gold"] == 88888 and sum1["user"]["FreeJewelry"] == 7777,
          "POST /admin/set_currency 即时更新资产")

    st, lv_res = jpost("/admin/set_level", {"level": 42})
    _, sum2 = jget("/admin/summary")
    check(st == 200 and lv_res.get("ok") and sum2["user"]["Level"] == 42, "POST /admin/set_level 更新等级=42")

    st, gi_res = jpost("/admin/grant_item", {"itemId": 1000, "count": 25, "itemType": 8})
    _, sum3 = jget("/admin/summary")
    check(st == 200 and gi_res.get("ok") and sum3["counts"]["items"] > sum2["counts"]["items"],
          "POST /admin/grant_item 发放道具生效")

    st, sm_res = jpost("/admin/send_mail", {"title": "Admin审计邮件", "items": [{"Type": 3, "Id": 0, "Count": 500}]})
    _, sum4 = jget("/admin/summary")
    check(st == 200 and sm_res.get("ok") and sum4["counts"]["mails"] >= 1, "POST /admin/send_mail 投递邮件")

    st, ua_res = jpost("/admin/unlock_all", {})
    check(st == 200 and ua_res.get("ok") and int(ua_res.get("packs") or 0) >= 40,
          f"POST /admin/unlock_all 解锁 {ua_res.get('packs')} 张卡带")

    # 重置守卫验证：缺 confirm 返回 400；非法 Origin 返回 403；合法确认返回 200
    st_bad, _ = jpost("/admin/reset_save", {"confirm": False})
    st_ori, _ = jpost("/admin/reset_save", {"confirm": True}, headers={"Origin": "http://evil.example"})
    st_rst, rst_res = jpost("/admin/reset_save", {"confirm": True}, headers={"Origin": f"http://127.0.0.1:{port}"})
    check(st_bad == 400 and st_ori == 403 and st_rst == 200 and rst_res.get("ok"),
          "POST /admin/reset_save 守卫与正常重置全部通过")

    # 切回原槽位并验证 switch_account + 删除临时槽位
    st, sw_res = jpost("/admin/slots/switch", {"id": orig_id})
    orig_owner = int((account_repo.get_account_by_id(orig_id) or {}).get("owner_index") or 0)
    st_sa, sa_res = jpost("/admin/switch_account", {"owner_index": orig_owner})
    st_sa_404, _ = jpost("/admin/switch_account", {"owner_index": 999999999})
    st_d1, _ = jpost("/admin/slots/delete", {"id": clone_id})
    st_d2, _ = jpost("/admin/slots/delete", {"id": new_id})
    check(st == 200 and sw_res.get("ok") and st_sa == 200 and sa_res.get("ok")
          and st_sa_404 == 404 and st_d1 == 200 and st_d2 == 200,
          "POST /admin/slots/switch, /admin/switch_account(含404), /admin/slots/delete 通过")

    # 3. Live-Ops 运营端点全覆盖 (Gacha / Events / Hubs / Passes / Notices / Overrides / Unlocks)
    print("\n[3] 全部 17 个 /admin/ops/* Live-Ops 运营端点")
    st, gc_res = jpost("/admin/ops/gacha/config", {"free": False, "mode": "table", "pity_limit": 100})
    check(st == 200 and gc_res.get("ok") and gc_res["gacha"]["free"] is False, "POST /admin/ops/gacha/config")

    st, gb_up = jpost("/admin/ops/gacha/banner/upsert", {
        "GroupId": 999001, "active": True, "rate_multiplier": 2.0,
        "StartTime": int(time.time() * 1000) - 1000, "EndTime": int(time.time() * 1000) + 86400_000,
    })
    st_d, gb_del = jpost("/admin/ops/gacha/banner/delete", {"GroupId": 999001})
    check(st == 200 and gb_up.get("ok") and st_d == 200 and gb_del.get("deleted") is True,
          "POST /admin/ops/gacha/banner/upsert & delete")

    st_pt, gs_pt = jpost("/admin/ops/gacha/state/reset", {"action": "set_points", "GroupId": 1, "Point": 55})
    st_rs, gs_rs = jpost("/admin/ops/gacha/state/reset", {"action": "reset_pity", "GroupId": 1})
    check(st_pt == 200 and gs_pt.get("ok") and st_rs == 200 and gs_rs.get("ok"),
          "POST /admin/ops/gacha/state/reset (set_point & reset_pity)")

    now_ms = int(time.time() * 1000)
    st, ev_up = jpost("/admin/ops/events/upsert", {
        "Id": 99001, "EventType": 1, "EventId": 1,
        "StartDate": now_ms - 1000, "EndDate": now_ms + 86400_000, "active": True,
    })
    st_ed, ev_del = jpost("/admin/ops/events/delete", {"Id": 99001})
    check(st == 200 and ev_up.get("ok") and st_ed == 200 and ev_del.get("deleted") is True,
          "POST /admin/ops/events/upsert & delete")

    st, hb_up = jpost("/admin/ops/events/hub/upsert", {
        "Uid": 99002, "HubId": 1001, "StartTime": now_ms - 1000, "EndTime": now_ms + 86400_000, "IsActive": True,
    })
    st_hd, hb_del = jpost("/admin/ops/events/hub/delete", {"Uid": 99002})
    check(st == 200 and hb_up.get("ok") and st_hd == 200 and hb_del.get("deleted") is True,
          "POST /admin/ops/events/hub/upsert & delete")

    st, ps_res = jpost("/admin/ops/passes/save", {"active_ids": [1, 2], "free_premium": True})
    check(st == 200 and ps_res.get("ok") and 1 in (ps_res["passes"].get("active_ids") or []),
          "POST /admin/ops/passes/save")

    st_nm, nm_res = jpost("/admin/ops/notices/mode", {"mode": "custom"})
    st_nu, nu_res = jpost("/admin/ops/notices/upsert", {
        "Id": 9901, "Title": "审计测试公告", "Contents": "全链路验证",
        "StartTime": now_ms - 1000, "EndTime": now_ms + 86400_000, "active": True,
    })
    st_nd, nd_res = jpost("/admin/ops/notices/delete", {"Id": 9901})
    check(st_nm == 200 and nm_res["notices"]["mode"] == "custom"
          and st_nu == 200 and nu_res.get("ok") and st_nd == 200 and nd_res.get("deleted") is True,
          "POST /admin/ops/notices/mode & upsert & delete")

    st, ov_res = jpost("/admin/ops/overrides", {"unlock_all": True, "gacha_free": True})
    check(st == 200 and ov_res.get("ok"), "POST /admin/ops/overrides")

    st_ua1, ua1 = jpost("/admin/ops/unlocks/account", {"ticket_ids": [19], "unlocked": True, "via_mail": False})
    st_ua2, ua2 = jpost("/admin/ops/unlocks/account", {"ticket_ids": [19], "unlocked": True, "via_mail": True, "title": "解锁券"})
    st_ug, ug = jpost("/admin/ops/unlocks/global", {"unlock_all_features": True})
    st_up, up = jpost("/admin/ops/unlocks/preset", {"preset": "core_ui", "scope": "account", "via_mail": False})
    check(st_ua1 == 200 and ua1.get("ok") and st_ua2 == 200 and ua2.get("via_mail") is True
          and st_ug == 200 and ug.get("ok") and st_up == 200 and up.get("ok"),
          "POST /admin/ops/unlocks/{account(直改+邮件),global,preset}")

    # 4. GM 调试作弊端点 (/admin/cheats/*)
    print("\n[4] GM 调试作弊 11 个端点 (/admin/cheats/*)")
    st_cs, cs0 = jget("/admin/cheats/state")
    check(st_cs == 200 and cs0.get("ok") and len((cs0.get("fishing") or {}).get("catalog") or []) > 0,
          f"GET /admin/cheats/state (fish_catalog={len((cs0.get('fishing') or {}).get('catalog') or [])})")

    st1, r1 = jpost("/admin/cheats/cafeteria_rewind", {"minutes": 120})
    st2, r2 = jpost("/admin/cheats/cafeteria_spawn_reset", {})
    st3, r3 = jpost("/admin/cheats/fishing_force", {"fish_id": 5, "persist": True})
    st4, r4 = jpost("/admin/cheats/fishing_bite_now", {"fish_id": 5})
    st5, r5 = jpost("/admin/cheats/life_build_complete", {})
    st6, r6 = jpost("/admin/cheats/life_regen", {})
    st7, r7 = jpost("/admin/cheats/evil_castle_ping", {"stage_index": 3})
    st8, r8 = jpost("/admin/cheats/battle_end_test", {"pack_id": 1, "battle_result": 1})
    st9, r9 = jpost("/admin/cheats/client_log", {"log_data": "verify_admin_all test log"})
    st10, r10 = jpost("/admin/cheats/client_log_clear", {})
    check(
        st1 == 200 and r1.get("ok") and int(r1.get("NewRewardReceiptTime") or 0) < int((cs0.get("cafeteria") or {}).get("reward_receipt_time") or 0)
        and st2 == 200 and r2.get("ok") and st3 == 200 and int(r3.get("forced_fish_id") or 0) == 5
        and st4 == 200 and int((r4.get("FishInfo") or {}).get("Id") or 0) == 5
        and st5 == 200 and r5.get("ok") and st6 == 200 and r6.get("ok")
        and st7 == 200 and int(r7.get("Point") or 0) >= 1
        and st8 == 200 and r8.get("ok") and int(r8.get("BattleResult") or 0) == 1
        and st9 == 200 and r9.get("ok") and st10 == 200 and r10.get("ok"),
        "全部 10 个 POST /admin/cheats/* 接口功能正常",
    )

    # 5. 断开 SQLite & 重载 live_ops 验证持久化
    store.reset_thread_conn()
    store.init_db(TMP_DB)
    live_ops.reload()
    _, cfg_after = jget("/admin/ops/config")
    _, cs_after = jget("/admin/cheats/state")
    check(cfg_after["config"]["notices"]["mode"] == "custom"
          and 1 in (cfg_after["config"]["passes"].get("active_ids") or [])
          and int((cs_after.get("fishing") or {}).get("forced_fish_id") or 0) == 5
          and int(((cs_after.get("evil_castle") or {}).get("last_ping") or {}).get("StageIndex") or 0) == 3,
          "重连 SQLite 与重载 live_ops.json 后全部配置及作弊状态持久化保留")
finally:
    srv.shutdown()
    srv.server_close()

if fails:
    print(f"\nFAIL: {len(fails)} 项失败: {fails}")
    sys.exit(1)
print("\nPASS: Admin 后台 45 个 HTTP 端点与 UI 路径一致性全部验证通过")
