# -*- coding: utf-8 -*-
"""Admin 控制台与 UI 路由契约隔离验证。

严格隔离：使用临时 BD2_STATE_DB 与临时 BD2_LIVE_OPS_PATH，拉起随机端口的 admin.Handler，
验证 admin.py 中的 GET 和 POST 路由（含正反用例、保护锁防删、
重置守卫、跨连接与 live_ops 重载持久化）以及 admin_ui.html 引用的路径一致性。
"""
from __future__ import annotations

import http.cookiejar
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
TMP_USERS = os.path.join(TMP_DIR, "users.json")
TMP_COV = os.path.join(TMP_DIR, "coverage.json")
TMP_SRV = os.path.join(TMP_DIR, "server.json")

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER_DIR = os.path.dirname(HERE)
if SERVER_DIR not in sys.path:
    sys.path.insert(0, SERVER_DIR)

os.environ["BD2_STATE_DB"] = TMP_DB
os.environ["BD2_LIVE_OPS_PATH"] = TMP_OPS
os.environ["BD2_USERS_JSON"] = TMP_USERS
os.environ["BD2_COVERAGE_PATH"] = TMP_COV
os.environ["BD2_SERVER_CONFIG"] = TMP_SRV
os.environ["BD2_LOGS_DIR"] = os.path.join(TMP_DIR, "logs")
os.environ["BD2_BACKUPS_DIR"] = os.path.join(TMP_DIR, "backups")

real_srv = os.path.join(SERVER_DIR, "config", "server.json")
if os.path.exists(real_srv):
    shutil.copy2(real_srv, TMP_SRV)

SRC_DB = os.path.join(SERVER_DIR, "state", "bd2.sqlite3")
# 默认使用全新临时库；与回归入口一致，只有显式选择时才读取真实库快照。
if os.environ.get("BD2_WITH_LIVE_SNAPSHOT") == "1" and os.path.exists(SRC_DB):
    from tests.fixtures.sandbox import snapshot_live_db_readonly  # noqa: E402
    snapshot_live_db_readonly(TMP_DB, SRC_DB)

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
cj = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))


def reset_cookies() -> None:
    cj.clear()


def http_req(method: str, path: str, body: dict | None = None, headers: dict | None = None) -> tuple[int, str, bytes]:
    hdr = dict(headers or {})
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        hdr.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=hdr)
    try:
        with opener.open(req, timeout=10) as r:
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
    # 0. 核对 admin_ui.html + admin_assets/ 引用路径与 admin.py 完全吻合
    print("\n[0] admin_ui.html 与 admin_assets 引用路径核对")
    ui_html = open(admin.UI_HTML_PATH, encoding="utf-8").read()
    js_path = os.path.join(SERVER_DIR, "admin_assets", "admin.js")
    js_src = open(js_path, encoding="utf-8").read() if os.path.isfile(js_path) else ""
    ui_paths = {
        p.split("?")[0]
        for p in re.findall(r"/admin/[a-zA-Z0-9_/?=&-]+", ui_html + "\n" + js_src)
        if not p.startswith("/admin/assets/")
    }
    py_txt = open(os.path.join(SERVER_DIR, "admin.py"), encoding="utf-8").read()
    py_paths = set(re.findall(r'"(/admin/[^"]+)"', py_txt))
    missing_paths = sorted(ui_paths - py_paths)
    check(len(ui_paths) >= 35 and not missing_paths,
          f"admin UI/JS 全部 {len(ui_paths)} 条路径均在 admin.py 中定义 (missing={missing_paths})")
    st_css, ct_css, raw_css = http_req("GET", "/admin/assets/admin.css")
    st_js, ct_js, raw_js = http_req("GET", "/admin/assets/admin.js")
    check(st_css == 200 and "text/css" in ct_css and len(raw_css) > 1000
          and st_js == 200 and "javascript" in ct_js and len(raw_js) > 5000,
          "GET /admin/assets/admin.css & admin.js 正常返回静态资源")

    # 0b. 统一认证、注册票据与 RBAC 权限隔离验证
    print("\n[0b] 统一认证、注册票据轮询与 RBAC 权限隔离")
    reset_cookies()
    st_lg, ct_lg, raw_lg = http_req("GET", "/auth/login")
    check(st_lg == 200 and "text/html" in ct_lg and b"/auth/api/login" in raw_lg, "GET /auth/login 返回登录页面 HTML")
    st_me0, rme0 = jget("/auth/api/me")
    st_401g, _ = jget("/admin/slots")
    st_401p, _ = jpost("/admin/send_mail", {"title": "unauth", "items": []})
    check(st_me0 == 200 and rme0.get("authenticated") is False and st_401g == 401 and st_401p == 401,
          "未登录访问 /admin/* 全部返回 401")

    st_p0, rp0 = jget("/auth/poll?state=verify_st_001")
    st_reg, rreg = jpost("/auth/api/register", {
        "username": "alice_test", "password": "pass1234", "display_name": "Alice Test", "state": "verify_st_001",
    })
    st_p1, rp1 = jget("/auth/poll?state=verify_st_001")
    st_p2, rp2 = jget("/auth/poll?state=verify_st_001")
    check(
        st_p0 == 200 and rp0.get("status") == "pending"
        and st_reg == 200 and rreg.get("ok") and (rreg.get("user") or {}).get("role") == "player"
        and st_p1 == 200 and rp1.get("status") == "ok" and bool(rp1.get("game_token"))
        and st_p2 == 200 and rp2.get("status") == "consumed",
        "注册账号 + ?state= 票据轮询与单次消费通过",
    )

    alice_u = rreg.get("user") or {}
    alice_uid = int(alice_u.get("id") or 0)
    alice_aid = int(alice_u.get("account_id") or 0)
    alice_tok = str(rp1.get("game_token") or "")
    st_val1, rval1 = jget(f"/auth/validate?token={alice_tok}")
    check(st_val1 == 200 and rval1.get("valid") is True and int(rval1.get("account_id") or 0) == alice_aid,
          "GET /auth/validate 确认有效玩家令牌通过")
    st_as, ras = jget("/admin/summary")
    st_am, ram = jget("/admin/mail/catalog?category=meta")
    orig_active_aid = int(slots_dom.get_active_slot()["id"])
    orig_active_mail = int(admin.state_summary(orig_active_aid)["counts"]["mails"])
    st_sm, _ = jpost("/admin/send_mail", {"title": "玩家自发测试", "items": [{"Type": 3, "Id": 0, "Count": 123}]})
    _, ras2 = jget("/admin/summary")
    now_active_mail = int(admin.state_summary(orig_active_aid)["counts"]["mails"])
    st_sp, _, raw_sp = http_req("GET", "/admin/summary", headers={"X-Target-User-Id": "1"})
    rsp = json.loads(raw_sp.decode("utf-8"))
    check(
        st_as == 200 and (ras.get("slot") or {}).get("id") == alice_aid
        and st_sp == 200 and (rsp.get("slot") or {}).get("id") == alice_aid
        and st_am == 200 and ram.get("ok")
        and st_sm == 200 and ras2["counts"]["mails"] == ras["counts"]["mails"] + 1
        and now_active_mail == orig_active_mail,
        "普通注册玩家仅可操作自己存档的邮件目录与发送邮件（且 X-Target-User-Id 提权无效）",
    )

    fb_gets = ("/admin/slots", "/admin/state", "/admin/accounts", "/admin/users",
               "/admin/ops/config", "/admin/cheats/state", "/admin/chars", "/admin/costumes",
               "/admin/baseline/list")
    fb_posts = ("/admin/set_currency", "/admin/unlock_all", "/admin/slots/create",
                "/admin/users/role", "/admin/cheats/life_regen",
                "/admin/ops/sync_templates",
                "/admin/baseline/save", "/admin/baseline/reset_ops")
    all_403 = all(jget(gp)[0] == 403 for gp in fb_gets) and all(jpost(pp, {})[0] == 403 for pp in fb_posts)
    check(all_403, f"普通玩家访问 {len(fb_gets) + len(fb_posts)} 个管理员端点全部返回 403")

    st_cp, rcp = jpost("/admin/auth/change_password", {"old_password": "pass1234", "new_password": "pass5678"})
    jpost("/auth/api/logout", {})
    st_badpw, _ = jpost("/auth/api/login", {"username": "alice_test", "password": "pass1234"})
    st_newpw, _ = jpost("/auth/api/login", {"username": "alice_test", "password": "pass5678"})
    jpost("/auth/api/logout", {})
    check(st_cp == 200 and rcp.get("ok") and st_badpw == 401 and st_newpw == 200,
          "玩家改密、登出与新密码重新登录通过")

    admin_pw = admin.config.get("auth.default_admin_password", "admin123")
    # 临时测试库可能继承了用户自己改过密的 live DB，仅在 TMP_DB 上重置测试管理员密码以便自动化登录
    adm_rec = admin.auth_dom.ensure_default_admin()
    admin.auth_dom.change_password(int(adm_rec["id"]), "", admin_pw, bypass_old=True)
    st_adm, radm = jpost("/auth/api/login", {"username": "admin", "password": admin_pw})
    check(st_adm == 200 and radm.get("ok") and (radm.get("user") or {}).get("role") == "admin",
          "管理员 admin 登录成功并获取最高权限")

    st_uc, r_uc = jget("/auth/update_check")
    check(
        st_uc == 200 and r_uc.get("ok") and "current_version" in r_uc and "has_update" in r_uc and "release_url" in r_uc,
        f"GET /auth/update_check 正常返回 (cur={r_uc.get('current_version')}, has_update={r_uc.get('has_update')})",
    )

    # 1. 基础 GET 接口
    print("\n[1] 基础 GET 接口")
    for p in ("/", "/admin", "/admin/"):
        st, ct, raw = http_req("GET", p)
        check(st == 200 and "text/html" in ct and b"admin" in raw.lower(), f"GET {p} 返回 HTML ({len(raw)} B)")

    st, r_slots = jget("/admin/slots")
    slot_ids = {int(s.get("id") or 0) for s in (r_slots.get("slots") or [])}
    check(st == 200 and r_slots.get("ok") and len(slot_ids) >= 1 and alice_aid not in slot_ids,
          "GET /admin/slots 严格按当前管理员归属隔离（不含 alice_test 存档）")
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
    check(st_del_blk in (400, 500) and not del_blk.get("ok"), "受保护槽位删除被阻止")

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

    # 6. 注册玩家账号管理闭环 (/admin/users* + 提权管理员视角存档严格隔离)
    print("\n[6] 管理员用户与进度管理端点 (/admin/users* & 多账号存档隔离)")
    st_lu, rlu = jget("/admin/users")
    unames = {u.get("username") for u in (rlu.get("users") or [])}
    st_r1, rr1 = jpost("/admin/users/role", {"id": alice_uid, "role": "admin"})

    # 以被提权为 admin 的 alice_test 登录，确认她看到的 /admin/slots、summary、state 仅属于她自己，绝不会串档到默认 admin
    jpost("/auth/api/logout", {})
    st_al, _ = jpost("/auth/api/login", {"username": "alice_test", "password": "pass5678"})
    _, al_slots = jget("/admin/slots")
    _, al_sum = jget("/admin/summary")
    _, al_state = jget("/admin/state")
    al_slot_ids = {int(s.get("id") or 0) for s in (al_slots.get("slots") or [])}
    check(
        st_al == 200 and al_slot_ids == {alice_aid}
        and int((al_sum.get("slot") or {}).get("id") or 0) == alice_aid
        and int((al_state.get("slot") or {}).get("id") or 0) == alice_aid,
        "多账号管理员视角严格绑定本人名下存档（不串档至系统默认 admin 槽位）",
    )
    jpost("/auth/api/logout", {})
    jpost("/auth/api/login", {"username": "admin", "password": admin_pw})

    st_r2, rr2 = jpost("/admin/users/role", {"id": alice_uid, "role": "player"})
    st_rp, rrp = jpost("/admin/users/reset_password", {"id": alice_uid, "new_password": "reset999"})
    st_del, rdel = jpost("/admin/users/delete", {"id": alice_uid, "delete_save": True})
    st_lu2, rlu2 = jget("/admin/users")
    unames2 = {u.get("username") for u in (rlu2.get("users") or [])}
    st_val2, rval2 = jget(f"/auth/validate?token={alice_tok}")
    check(
        st_lu == 200 and "admin" in unames and "alice_test" in unames
        and st_r1 == 200 and (rr1.get("user") or {}).get("role") == "admin"
        and st_r2 == 200 and (rr2.get("user") or {}).get("role") == "player"
        and st_rp == 200 and rrp.get("ok")
        and st_del == 200 and rdel.get("ok") and "alice_test" not in unames2
        and st_val2 == 200 and rval2.get("valid") is False,
        "管理员用户列表、升降权、重置密码、删除账号及令牌失效校验全部通过",
    )

    # Admin 视角代管其它账号（建号/槽位/定向功能解锁/改数值/重置存档/删号）
    st_bc, rbc = jpost("/admin/users/create", {
        "username": "bob_admin_created", "password": "pass1234", "display_name": "BobAdmin", "role": "player",
    })
    bob_u = rbc.get("user") or {}
    bob_uid = int(bob_u.get("id") or 0)
    bob_aid = int(bob_u.get("account_id") or 0)
    thdr = {"X-Target-User-Id": str(bob_uid)}
    _, bs_raw = http_req("GET", "/admin/slots", headers=thdr)[0], json.loads(http_req("GET", "/admin/slots", headers=thdr)[2].decode("utf-8"))
    st_bsc, bsc_r = jpost("/admin/slots/create", {"slot_name": "Bob第二档", "activate": False}, headers=thdr)
    bob_slot2 = int((bsc_r.get("slot") or {}).get("id") or 0)
    st_bsd, _ = jpost("/admin/slots/delete", {"id": bob_slot2}, headers=thdr)
    _, adm_ul0 = jget("/admin/ops/unlocks")
    st_bu, _ = jpost("/admin/ops/unlocks/account", {"ticket_ids": [19], "unlocked": True, "via_mail": False}, headers=thdr)
    _, adm_ul1 = jget("/admin/ops/unlocks")
    st_bcur, _ = jpost("/admin/set_currency", {"gold": 54321}, headers=thdr)
    _, bsum1 = json.loads(http_req("GET", "/admin/summary", headers=thdr)[2].decode("utf-8")), json.loads(http_req("GET", "/admin/summary", headers=thdr)[2].decode("utf-8"))
    st_brst, r_brst = jpost("/admin/users/reset_save", {"id": bob_uid})
    bsum2 = json.loads(http_req("GET", "/admin/summary", headers=thdr)[2].decode("utf-8"))
    st_bdel, r_bdel = jpost("/admin/users/delete", {"id": bob_uid, "delete_save": True})
    check(
        st_bc == 200 and bob_uid > 0 and bob_aid > 0
        and {int(s.get("id") or 0) for s in (bs_raw.get("slots") or [])} == {bob_aid}
        and st_bsc == 200 and bob_slot2 > 0 and st_bsd == 200
        and st_bu == 200 and adm_ul0.get("items") == adm_ul1.get("items")
        and st_bcur == 200 and int((bsum1.get("user") or {}).get("Gold") or 0) == 54321
        and st_brst == 200 and r_brst.get("reset") is True and int((bsum2.get("user") or {}).get("Gold") or 0) == 10000
        and st_bdel == 200 and r_bdel.get("deleted") is True,
        "管理员跨账号新建、代管槽位/解锁/资产、重置他号存档与删号全部通过",
    )

    # 7. 服务端基线与快照一键还原 (/admin/baseline/*)
    print("\n[7] 服务端基线与快照一键还原 (/admin/baseline/*)")
    _, sum_before = jget("/admin/summary")
    gold_before = int((sum_before.get("user") or {}).get("Gold") or 0)
    st_bs, r_bs = jpost("/admin/baseline/save", {"name": "基线测试", "note": "自动验收快照", "include_db": True})
    snap_id = str((r_bs.get("item") or {}).get("id") or "")
    st_bl, r_bl = jget("/admin/baseline/list")
    snap_ids = [x.get("id") for x in (r_bl.get("items") or [])]

    # 篡改 Live-Ops 与当前存档金币
    jpost("/admin/ops/overrides", {"shop_free": True, "unlock_all": True})
    jpost("/admin/ops/unlocks/global", {"unlock_all_features": True})
    jpost("/admin/set_currency", {"gold": 987654})
    _, cfg_dirty = jget("/admin/ops/config")
    _, sum_dirty = jget("/admin/summary")

    # 一键重置运营基线 (Live-Ops)
    st_ro, r_ro = jpost("/admin/baseline/reset_ops", {"confirm": True})
    auto_ops_bid = str(r_ro.get("auto_backup_id") or "")
    _, cfg_reset = jget("/admin/ops/config")
    _, sum_after_ro = jget("/admin/summary")

    # 同步最新官方模板（验证保留个性化开关与自动备份）
    jpost("/admin/ops/overrides", {"shop_free": True})
    st_st, r_st = jpost("/admin/ops/sync_templates", {"preserve_custom_notices": True, "sync_passes": True})
    auto_sync_bid = str(r_st.get("auto_backup_id") or "")
    _, cfg_synced = jget("/admin/ops/config")
    check(
        st_st == 200 and r_st.get("ok") is True and r_st.get("synced") is True
        and bool(auto_sync_bid) and isinstance(r_st.get("summary"), dict)
        and bool((cfg_synced.get("config") or {}).get("overrides", {}).get("shop_free")),
        "管理员 POST /admin/ops/sync_templates 正常同步并保留个性化开关",
    )

    # 全量还原至初始快照 (含 Live-Ops + 数据库，同时校验管理员登录会话未失效)
    st_rs, r_rs = jpost("/admin/baseline/restore", {"id": snap_id, "restore_ops": True, "restore_db": True, "confirm": True})
    auto_full_bid = str(r_rs.get("auto_backup_id") or "")
    _, sum_restored = jget("/admin/summary")
    st_me_after, me_after = jget("/auth/api/me")

    # 删除测试快照与自动备份
    cleaned = True
    for del_id in [x for x in (snap_id, auto_ops_bid, auto_sync_bid, auto_full_bid) if x]:
        st_d, r_d = jpost("/admin/baseline/delete", {"id": del_id})
        if st_d != 200 or not r_d.get("deleted"):
            cleaned = False
    _, r_bl2 = jget("/admin/baseline/list")
    rem_ids = {x.get("id") for x in (r_bl2.get("items") or [])}

    check(
        st_bs == 200 and bool(snap_id) and st_bl == 200 and snap_id in snap_ids
        and bool((cfg_dirty.get("config") or {}).get("overrides", {}).get("shop_free"))
        and int((sum_dirty.get("user") or {}).get("Gold") or 0) == 987654
        and st_ro == 200 and r_ro.get("reset") is True
        and not bool((cfg_reset.get("config") or {}).get("overrides", {}).get("shop_free"))
        and not bool((cfg_reset.get("config") or {}).get("content_open", {}).get("unlock_all_features"))
        and int((sum_after_ro.get("user") or {}).get("Gold") or 0) == 987654
        and st_rs == 200 and r_rs.get("restored") == snap_id
        and int((sum_restored.get("user") or {}).get("Gold") or 0) == gold_before
        and st_me_after == 200 and me_after.get("authenticated") is True
        and cleaned and snap_id not in rem_ids,
        "基线快照保存 / 一键重置运营基线 / 全量还原(保活会话) / 删除清理全部通过",
    )

    print("\n[8] 满练度工坊 (/admin/progression/*)")
    prog_get = "/admin/progression/status"
    prog_post = "/admin/progression/apply"
    st_pg, pg = jget(prog_get)
    check(st_pg == 200 and pg.get("ok") and pg["roster"]["chars"]["total"] == 88
          and pg["pictorial"]["core"]["total"] >= 1236, "管理员 GET /admin/progression/status")
    st_pa, pa = jpost(prog_post, {"module": "pictorial", "options": {"life_collection": False},
                                  "expected_account_id": pg.get("account_id")})
    backup_id = (pa.get("backup") or {}).get("id")
    try:
        check(st_pa == 200 and pa.get("ok") and list(pa["results"]) == ["pictorial"]
              and pa["status"]["pictorial"]["core"]["cur"] == pg["pictorial"]["core"]["total"]
              and pa["summary"]["slot"]["id"] == pg["account_id"]
              and backup_id and pa["backup"]["has_db"],
              "管理员 POST /admin/progression/apply 单模块执行与自动快照")
    finally:
        if backup_id:
            st_del, deleted = jpost("/admin/baseline/delete", {"id": backup_id})
            check(st_del == 200 and deleted.get("deleted"), "清理工坊自动快照")
    jpost("/auth/api/logout", {})
    st_player, player_res = jpost("/auth/api/register", {"username": "workshop_player", "password": "pass1234"})
    pg_denied, pg_err = jget(prog_get)
    pa_denied, pa_err = jpost(prog_post, {"module": "items"})
    check(st_player == 200 and player_res["user"]["role"] == "player"
          and pg_denied == pa_denied == 403
          and pg_err.get("error") == pa_err.get("error") == "forbidden: admin only",
          "普通玩家访问工坊两个接口均返回 403 forbidden: admin only")
finally:
    srv.shutdown()
    srv.server_close()
    store.reset_thread_conn()
    shutil.rmtree(TMP_DIR, ignore_errors=True)

if fails:
    print(f"\nFAIL: {len(fails)} 项失败: {fails}")
    sys.exit(1)
print("\nPASS: Admin 后台 HTTP 端点与 UI 路径一致性全部验证通过（含满练度工坊）")
