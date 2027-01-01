# -*- coding: utf-8 -*-
"""Debug、多存档管理与 Live-Ops 运营控制台：全部业务走 Domain Services + Live-Ops。

* 跑在同一个进程中（`app.py` 启动拉线程），改完立刻持久化到 sqlite / live_ops.json 并实时生效；
* UI 模板位于同目录 `admin_ui.html`（1080p 一屏模块化布局，左侧分模块导航 + 多栏列表 + 按需折叠）；
* 通过「存档槽位管理」支持新建空白档、克隆副本、切换存档、保护锁防误删与重置存档；
* 通过「Live-Ops 运营配置」支持抽卡卡池动态上下架/概率倍率/保底重置、限时活动排期、通行证、公告与全局开关；
* 通过「全品类邮件发放」向当前激活档投递服装、专武/装备、货币体力、道具材料、料理食谱、宝箱与装扮（领取后无需重启游戏即时生效）。

地址：http://127.0.0.1:8899/admin
"""
from __future__ import annotations

import json
import os
import threading
import time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import gamedata
import live_ops
import projectors
from config import config
from domain import account as account_dom
from domain import auth_accounts as auth_dom
from domain import baseline as baseline_dom
from domain import cheats as cheats_dom
from domain import economy as economy_dom
from domain import endgame as eg_dom
from domain import gacha as gacha_dom
from domain import gear_editor as gear_dom
from domain import mail_shop as mail_dom
from domain import progression as prog_dom
from domain import side_fishing_ib as fish_dom
from domain import side_life as life_dom
from domain import slots as slots_dom
from domain import social_life as sl_dom
from domain import update_check
from domain import world_quest as world_dom
from state.player import player
from store.repos import account_repo, auth_repo, economy_repo, mail_mission_repo, roster_repo, world_repo

_srv = None
UI_HTML_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "admin_ui.html")
ASSETS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "admin_assets")
AUTH_HTML_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "auth_ui.html")
SESSION_COOKIE = "bd2_admin_sid"
_PLAYER_GET_PATHS = {"/admin/summary", "/admin/mail/catalog"}
_PLAYER_POST_PATHS = {"/admin/send_mail", "/admin/auth/change_password"}


def _active_id() -> int:
    return int(slots_dom.get_active_slot()["id"])


def _user_aid(auth_user: dict | None) -> int:
    if auth_user is not None:
        uaid = int(auth_user.get("account_id") or 0)
        if uaid > 0 and account_repo.get_account_by_id(uaid) is not None:
            return uaid
    return _active_id()


def _resolve_target(auth_user: dict, headers, raw_path: str, body: dict | None = None) -> tuple[int, int]:
    actor_uid = int(auth_user["id"])
    actor_aid = _user_aid(auth_user)
    if str(auth_user.get("role") or "") != "admin":
        return actor_uid, actor_aid
    cand = (body or {}).get("target_user_id") if isinstance(body, dict) else None
    if cand in (None, ""):
        qs = parse_qs(urlparse(raw_path or "/").query)
        cand = (qs.get("target_user_id") or [""])[0]
    if cand in (None, "") and headers is not None:
        cand = headers.get("X-Target-User-Id") or ""
    try:
        tid = int(str(cand).strip())
    except Exception:
        tid = 0
    if tid > 0 and tid != actor_uid:
        tu = auth_repo.get_by_id(tid)
        if tu is not None:
            return int(tu["id"]), _user_aid(tu)
    return actor_uid, actor_aid


def _resolve_target_strict(auth_user: dict, headers, raw_path: str, body: dict | None = None) -> tuple[int, int]:
    """严格解析操作目标：禁止在显式目标无效或目标未绑定存档时静默回退。"""
    actor_uid = int(auth_user["id"])
    has_cand = False
    cand = None
    if isinstance(body, dict) and "target_user_id" in body and body["target_user_id"] is not None:
        raw_body_tid = body["target_user_id"]
        if not isinstance(raw_body_tid, str) or raw_body_tid.strip():
            cand = raw_body_tid
            has_cand = True
    if not has_cand:
        qs = parse_qs(urlparse(raw_path or "/").query)
        qval = (qs.get("target_user_id") or [""])[0]
        if qval.strip():
            cand = qval
            has_cand = True
    if not has_cand and headers is not None:
        hval = headers.get("X-Target-User-Id") or ""
        if str(hval).strip():
            cand = hval
            has_cand = True

    target_user = auth_user
    if has_cand:
        if str(auth_user.get("role") or "") != "admin":
            raise ValueError("无权代管其他账号")
        if isinstance(cand, bool):
            raise ValueError(f"无效的目标账号 ID: {cand}")
        try:
            tid = int(str(cand).strip())
        except Exception as e:
            raise ValueError(f"无效的目标账号 ID: {cand}") from e
        if tid <= 0:
            raise ValueError(f"无效的目标账号 ID: {cand}")
        if tid != actor_uid:
            tu = auth_repo.get_by_id(tid)
            if tu is None:
                raise ValueError(f"目标账号不存在: {tid}")
            target_user = tu

    uaid = int(target_user.get("account_id") or 0)
    if uaid <= 0 or account_repo.get_account_by_id(uaid) is None:
        raise ValueError("目标用户未绑定有效游戏存档")
    return int(target_user["id"]), uaid


def _load_html(path: str) -> bytes | None:
    if not os.path.exists(path):
        return None
    with open(path, "rb") as f:
        return f.read()


def _load_ui_html() -> bytes | None:
    return _load_html(UI_HTML_PATH)


def _extract_session_id(headers) -> str:
    raw = headers.get("Cookie") if headers else ""
    if not raw:
        return ""
    try:
        ck = SimpleCookie()
        ck.load(raw)
        m = ck.get(SESSION_COOKIE)
        return m.value if m else ""
    except Exception:
        return ""


def _current_web_user(headers) -> dict | None:
    sid = _extract_session_id(headers)
    if not sid:
        return None
    return auth_dom.resolve_web_session(sid)


def _session_cookie_header(sid: str) -> tuple[str, str]:
    return ("Set-Cookie", f"{SESSION_COOKIE}={sid}; Path=/; HttpOnly; SameSite=Lax; Max-Age=604800")


def _clear_cookie_header() -> tuple[str, str]:
    return ("Set-Cookie", f"{SESSION_COOKIE}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0")


def try_handle_auth(method: str, raw_path: str, headers, body_bytes: bytes = b""):
    """统一认证网关入口（同时供 8899 Admin 端与 443 HTTPS 端复用）。"""
    parsed = urlparse(raw_path or "/")
    p = parsed.path
    if p not in ("/auth/login", "/auth/register", "/login", "/auth/api/me", "/auth/poll",
                 "/auth/validate", "/auth/update_check", "/auth/api/login", "/auth/api/register", "/auth/api/logout"):
        return None
    if method == "GET" and p in ("/auth/login", "/auth/register", "/login"):
        with player.lock:
            auth_dom.ensure_default_admin()
        html = _load_html(AUTH_HTML_PATH)
        if html is None:
            return 500, "text/plain; charset=utf-8", f"Missing auth template: {AUTH_HTML_PATH}".encode("utf-8"), []
        return 200, "text/html; charset=utf-8", html, []

    if method == "GET" and p == "/auth/update_check":
        qs = parse_qs(parsed.query)
        force = str((qs.get("force") or [""])[0]).strip().lower() in ("1", "true", "yes")
        return 200, "application/json; charset=utf-8", json.dumps(
            update_check.check_github_update(force=force), ensure_ascii=False,
        ).encode("utf-8"), []

    with player.lock:
        return _try_handle_auth_locked(method, parsed, p, headers, body_bytes)


def _try_handle_auth_locked(method: str, parsed, p: str, headers, body_bytes: bytes = b""):
    auth_dom.ensure_default_admin()

    def _json_resp(obj: dict, status: int = 200, extra=None):
        return status, "application/json; charset=utf-8", json.dumps(obj, ensure_ascii=False).encode("utf-8"), list(extra or [])

    if method == "GET" and p == "/auth/api/me":
        u = _current_web_user(headers)
        return _json_resp({"ok": True, "authenticated": u is not None, "user": u})

    if method == "GET" and p == "/auth/poll":
        qs = parse_qs(parsed.query)
        st = (qs.get("state") or [""])[0]
        res = auth_dom.poll_login_state(st)
        return _json_resp(res, status=200 if res.get("ok") else 400)

    if method == "GET" and p == "/auth/validate":
        qs = parse_qs(parsed.query)
        tok = (qs.get("token") or [""])[0]
        return _json_resp(auth_dom.validate_game_token(tok))

    try:
        b = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
    except Exception:
        b = {}

    if method == "POST" and p == "/auth/api/login":
        try:
            u = auth_dom.authenticate(str(b.get("username") or ""), str(b.get("password") or ""))
            sid = auth_dom.create_web_session(int(u["id"]))
            if b.get("state"):
                auth_dom.approve_login_state(str(b.get("state")), u)
            return _json_resp({"ok": True, "user": u}, extra=[_session_cookie_header(sid)])
        except ValueError as e:
            return _json_resp({"ok": False, "error": str(e)}, status=401)

    if method == "POST" and p == "/auth/api/register":
        try:
            u = auth_dom.register_user(
                str(b.get("username") or ""),
                str(b.get("password") or ""),
                display_name=str(b.get("display_name") or ""),
                role="player",
            )
            sid = auth_dom.create_web_session(int(u["id"]))
            if b.get("state"):
                auth_dom.approve_login_state(str(b.get("state")), u)
            return _json_resp({"ok": True, "user": u}, extra=[_session_cookie_header(sid)])
        except ValueError as e:
            return _json_resp({"ok": False, "error": str(e)}, status=400)

    if method == "POST" and p == "/auth/api/logout":
        sid = _extract_session_id(headers)
        auth_dom.logout_web_session(sid)
        return _json_resp({"ok": True}, extra=[_clear_cookie_header()])

    return _json_resp({"ok": False, "error": "method not allowed"}, status=405)


def state_summary(account_id: int | None = None) -> dict:
    acct = account_repo.get_account_by_id(int(account_id)) if account_id is not None else slots_dom.get_active_slot()
    if acct is None:
        acct = slots_dom.get_active_slot()
    aid = int(acct["id"])
    prof = account_repo.get_profile(aid)
    gold = max(int(prof.get("gold") or 0), economy_repo.item_count(aid, 4, 0))
    free_jewelry = max(int(prof.get("free_jewelry") or 0), economy_repo.item_count(aid, 3, 0))
    now_t = int(time.time() * 1000)
    return {
        "slot": {
            "id": aid,
            "slot_no": slots_dom.slot_no_for(aid),
            "slot_name": str(acct.get("slot_name") or f"存档 {aid}"),
            "slot_tag": str(acct.get("slot_tag") or "main"),
            "is_protected": bool(acct.get("is_protected")),
            "last_play_pack": int(acct.get("last_play_pack") or 21),
            "field_char_control_deck_type": (
                2 if acct.get("field_char_control_deck_type") is None
                else int(acct["field_char_control_deck_type"])
            ),
        },
        "user": {
            "OwnerIndex": int(acct["owner_index"]),
            "UserId": str(acct["user_id"]),
            "Level": int(prof.get("level_reward") or 1),
            "Gold": gold,
            "FreeJewelry": free_jewelry,
            "MasterTitle": str(prof.get("master_title_name") or ""),
        },
        "counts": {
            "characters": len(roster_repo.list_chars(aid)),
            "costumes": len(roster_repo.list_costumes(aid)),
            "items": len(economy_repo.list_items(aid)),
            "equips": len(economy_repo.list_equips(aid)),
            "mails": len(mail_mission_repo.list_active_mails(aid, now_t)),
            "tutorials": len(account_repo.list_tutorials(aid)),
        },
        "schema_version": int(acct.get("schema_version") or 2),
        "state_file": player.path,
    }


def export_state(account_id: int | None = None) -> dict:
    acct = account_repo.get_account_by_id(int(account_id)) if account_id is not None else slots_dom.get_active_slot()
    if acct is None:
        acct = slots_dom.get_active_slot()
    aid = int(acct["id"])
    return {
        "slot": dict(acct),
        "profile": account_repo.get_profile(aid),
        "tutorials": account_repo.list_tutorials(aid),
        "characters": roster_repo.list_chars(aid),
        "costumes": roster_repo.list_costumes(aid),
        "items": economy_repo.list_items(aid),
        "equips": economy_repo.list_equips(aid),
        "decks": {
            "battle": roster_repo.list_deck(aid, "battle"),
            "field": roster_repo.list_deck(aid, "field"),
        },
        "presets": roster_repo.list_presets(aid),
        "packs": world_repo.list_packs(aid),
        "mails": mail_mission_repo.list_active_mails(aid, int(time.time() * 1000)),
        "missions": mail_mission_repo.list_missions(aid),
        "gacha": gacha_dom.get_account_gacha_state(aid),
    }


# ------------------------------------------------------------------ HTTP
class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "BD2Admin/0.4"

    def log_message(self, fmt, *args):
        return

    def _send(self, body: bytes, ctype="application/json; charset=utf-8", status=200, extra_headers=None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for hk, hv in (extra_headers or []):
            self.send_header(hk, hv)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, status=200, extra_headers=None):
        self._send(json.dumps(obj, ensure_ascii=False).encode("utf-8"), status=status, extra_headers=extra_headers)

    def _raw_body(self) -> bytes:
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return b""
        return self.rfile.read(n)

    def _body(self):
        raw = self._raw_body()
        if not raw:
            return {}
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return {}

    def _require_access(self, path: str, allowed_player_paths: set[str]) -> dict | None:
        u = _current_web_user(self.headers)
        if u is None:
            self._json({"ok": False, "error": "unauthorized"}, 401)
            return None
        if u["role"] != "admin" and path not in allowed_player_paths:
            self._json({"ok": False, "error": "forbidden: admin only"}, 403)
            return None
        return u

    def do_GET(self):
        auth_res = try_handle_auth("GET", self.path, self.headers)
        if auth_res is not None:
            st, ct, body, hdrs = auth_res
            return self._send(body, ct, status=st, extra_headers=hdrs)

        p = urlparse(self.path).path
        if p in ("/", "/admin", "/admin/"):
            auth_dom.ensure_default_admin()
            html_bytes = _load_ui_html()
            if html_bytes is None:
                return self._send(
                    f"Missing UI template: {UI_HTML_PATH}".encode("utf-8"),
                    "text/plain; charset=utf-8",
                    status=500,
                )
            return self._send(html_bytes, "text/html; charset=utf-8")

        if p == "/favicon.ico":
            return self._send(b"", "image/x-icon", status=204)

        if p.startswith("/admin/assets/"):
            rel = p[len("/admin/assets/"):].lstrip("/")
            base_real = os.path.realpath(ASSETS_DIR)
            target = os.path.realpath(os.path.join(base_real, rel.replace("/", os.sep)))
            try:
                ok_root = os.path.commonpath([base_real, target]) == base_real
            except ValueError:
                ok_root = False
            if not ok_root or not os.path.isfile(target):
                return self._send(b"not found", "text/plain; charset=utf-8", status=404)
            ext = os.path.splitext(target)[1].lower()
            ctype = "text/css; charset=utf-8" if ext == ".css" else (
                "application/javascript; charset=utf-8" if ext == ".js" else "application/octet-stream"
            )
            with open(target, "rb") as af:
                return self._send(af.read(), ctype)

        with player.lock:
            u = self._require_access(p, _PLAYER_GET_PATHS)
            if u is None:
                return
            uid, aid = _resolve_target(u, self.headers, self.path)
            return self._get_locked(p, u, uid, aid)

    def _get_locked(self, p: str, u: dict, uid: int, aid: int):

        if p == "/admin/slots":
            return self._json({"ok": True, "slots": slots_dom.list_slots(auth_user_id=uid, active_id=aid)})
        if p == "/admin/state":
            return self._json(export_state(aid))
        if p == "/admin/summary":
            return self._json(state_summary(aid))
        if p == "/admin/progression/status":
            try:
                _, strict_aid = _resolve_target_strict(u, self.headers, self.path)
            except ValueError as e:
                return self._json({"ok": False, "error": str(e)}, 400)
            return self._json({"ok": True, **prog_dom.get_progression_status(strict_aid)})
        if p == "/admin/gear":
            try:
                _, strict_aid = _resolve_target_strict(u, self.headers, self.path)
            except ValueError as e:
                return self._json({"ok": False, "error": str(e)}, 400)
            return self._json({"ok": True, **gear_dom.list_equipped(strict_aid)})
        if p == "/admin/accounts":
            return self._json({"current": aid,
                               "accounts": account_repo.list_accounts_for_user(uid)})
        if p == "/admin/users":
            return self._json({"ok": True, "users": auth_dom.list_users_with_progress()})
        if p == "/admin/chars":
            have = {int(c.get("Id") or 0) for c in roster_repo.list_chars(aid)}
            rows = [dict(c, owned=c["Id"] in have) for c in gamedata.base_char_table()]
            return self._json(rows)
        if p == "/admin/costumes":
            owned = {int(c.get("Id") or 0): int(c.get("Level") or 0)
                     for c in roster_repo.list_costumes(aid)}
            rows = [dict(c, owned=c["CostumeId"] in owned, level=owned.get(c["CostumeId"], -1))
                    for c in gamedata.playable_costumes()]
            return self._json(rows)
        if p == "/admin/mail/catalog":
            qs = parse_qs(urlparse(self.path).query)
            cat = (qs.get("category") or [""])[0].strip()
            if not cat or cat == "meta":
                return self._json({"ok": True, "categories": gamedata.mail_catalog_meta()})
            items = gamedata.mail_catalog_items(cat)
            if cat == "costume":
                owned = {int(c.get("Id") or 0): int(c.get("Level") or 0)
                         for c in roster_repo.list_costumes(aid)}
                for it in items:
                    cid = int(it["Id"])
                    it["owned"] = cid in owned
                    it["level"] = owned.get(cid, -1)
            elif cat == "equip":
                eq_counts: dict[int, int] = {}
                for eq in economy_repo.list_equips(aid):
                    eid = int((eq.get("BaseInfo") or {}).get("Id") or 0)
                    if eid > 0:
                        eq_counts[eid] = eq_counts.get(eid, 0) + 1
                for it in items:
                    cnt = eq_counts.get(int(it["Id"]), 0)
                    it["owned"] = cnt > 0
                    it["owned_count"] = cnt
            elif cat in ("cosmetic", "material", "food", "box", "other"):
                from store import repo as _repo
                now_ms = int(time.time() * 1000)
                owned_counts: dict[tuple[int, int], int] = {}
                for row in economy_repo.list_items(aid):
                    rc = int(row.get("Count") or 0)
                    if rc <= 0:
                        continue
                    rt = int(row.get("Type") or 0)
                    ri = int(row.get("Id") or 0)
                    if rt == 19:
                        exp = int(row.get("ExpiryTime") or 0)
                        if exp and exp <= now_ms:
                            continue
                    k = (rt, ri)
                    owned_counts[k] = owned_counts.get(k, 0) + rc
                if cat == "cosmetic":
                    skins = _repo.get_section(aid, "prestige:skins") or {}
                    if isinstance(skins, dict):
                        for sk, sv in skins.items():
                            sid = int((sv.get("CostumeDesignId") if isinstance(sv, dict) else 0) or (sk if str(sk).isdigit() else 0))
                            if sid > 0:
                                owned_counts[(45, sid)] = max(owned_counts.get((45, sid), 0), 1)
                    trophies = _repo.get_section(aid, "myroom:trophies") or {}
                    if isinstance(trophies, dict):
                        for tk, tv in trophies.items():
                            tid = int((tv.get("Id") if isinstance(tv, dict) else 0) or (tk if str(tk).isdigit() else 0))
                            if tid > 0:
                                owned_counts[(28, tid)] = max(owned_counts.get((28, tid), 0), 1)
                elif cat == "other":
                    la = life_dom._la_state(aid)
                    for art_id in (la.get("collection_ids") or []):
                        aid_i = int(art_id or 0)
                        if aid_i > 0:
                            owned_counts[(74, aid_i)] = max(owned_counts.get((74, aid_i), 0), 1)
                    arts = la.get("artifacts") or {}
                    if isinstance(arts, dict):
                        for entry in arts.values():
                            if isinstance(entry, dict):
                                aid_i = int((entry.get("Artifact") or {}).get("ArtifactId") or 0)
                                if aid_i > 0:
                                    owned_counts[(74, aid_i)] = max(owned_counts.get((74, aid_i), 0), 1)
                for it in items:
                    cnt = owned_counts.get((int(it["Type"]), int(it["Id"])), 0)
                    it["owned"] = cnt > 0
                    it["owned_count"] = cnt
            return self._json({"ok": True, "category": cat, "items": items})
        # Live-Ops GET 接口
        if p == "/admin/ops/config":
            return self._json({"ok": True, "config": live_ops.get_all()})
        if p == "/admin/ops/gacha/catalog":
            return self._json({"ok": True, "catalog": gamedata.gacha_catalog()})
        if p == "/admin/ops/gacha/state":
            return self._json({"ok": True, "state": gacha_dom.get_account_gacha_state(aid)})
        if p == "/admin/ops/events/catalog":
            return self._json({"ok": True, "catalog": gamedata.event_catalog()})
        if p == "/admin/ops/events/meta":
            return self._json({
                "ok": True,
                "types": gamedata.EVENT_TYPE_META,
                "definitions": gamedata.event_definitions_catalog(),
                "hubs_catalog": gamedata.event_hub_catalog(),
            })
        if p == "/admin/ops/passes/catalog":
            return self._json({"ok": True, "catalog": gamedata.pass_catalog()})
        if p == "/admin/ops/unlocks":
            return self._json({"ok": True, **economy_dom.get_content_open_status(aid)})
        if p == "/admin/cheats/state":
            return self._json({"ok": True, **cheats_dom.get_cheat_state(aid)})
        if p == "/admin/baseline/list":
            return self._json({"ok": True, "items": baseline_dom.list_baselines(), "dir": baseline_dom.backups_dir()})
        return self._json({"error": "not found"}, 404)

    def do_POST(self):
        raw_b = self._raw_body()
        auth_res = try_handle_auth("POST", self.path, self.headers, raw_b)
        if auth_res is not None:
            st, ct, body, hdrs = auth_res
            return self._send(body, ct, status=st, extra_headers=hdrs)

        p = urlparse(self.path).path
        u = self._require_access(p, _PLAYER_POST_PATHS)
        if u is None:
            return
        try:
            b = json.loads(raw_b.decode("utf-8")) if raw_b else {}
        except Exception:
            if p == "/admin/progression/apply":
                return self._json({"ok": False, "error": "无效的 JSON 请求体"}, 400)
            b = {}
        if p == "/admin/progression/apply" and not isinstance(b, dict):
            return self._json({"ok": False, "error": "请求体必须为 JSON 对象"}, 400)
        try:
            with player.lock:
                self._post(p, b, u)
        except ValueError as e:
            return self._json({"ok": False, "error": str(e)}, 400)
        except FileNotFoundError as e:
            return self._json({"ok": False, "error": str(e)}, 404)
        except Exception as e:
            return self._json({"ok": False, "error": str(e)}, 500)

    def _post(self, p: str, b: dict, auth_user: dict):
        uid, aid = _resolve_target(auth_user, self.headers, self.path, b)
        if p == "/admin/progression/apply":
            _, strict_aid = _resolve_target_strict(auth_user, self.headers, self.path, b)
            if "expected_account_id" in b:
                exp_raw = b["expected_account_id"]
                if isinstance(exp_raw, bool) or not isinstance(exp_raw, (int, str)) or str(exp_raw).strip() != str(strict_aid):
                    raise ValueError("目标存档已切换，请刷新进度后再执行")
            auto_backup = b.get("auto_backup", True)
            if not isinstance(auto_backup, bool):
                raise ValueError("auto_backup 必须为布尔值")
            has_mod = "module" in b and b["module"] not in (None, "")
            has_mods = "modules" in b and b["modules"] is not None
            if has_mod and has_mods:
                raise ValueError("不能同时指定单模块和批量模块")
            if has_mod:
                if not isinstance(b["module"], str) or not b["module"].strip():
                    raise ValueError("module 必须为非空字符串")
                opts = b.get("options", {})
                if not isinstance(opts, dict):
                    raise ValueError("options 必须为对象")
                res = prog_dom.apply_progression(
                    strict_aid,
                    single_module=b["module"].strip(),
                    single_options=opts,
                    auto_backup=auto_backup,
                )
            else:
                mods = b.get("modules")
                if not isinstance(mods, dict):
                    raise ValueError("modules 必须为对象")
                res = prog_dom.apply_progression(
                    strict_aid,
                    mods,
                    auto_backup=auto_backup,
                )
            return self._json({"ok": True, **res, "summary": state_summary(strict_aid)})
        if p == "/admin/gear/edit":
            _, strict_aid = _resolve_target_strict(auth_user, self.headers, self.path, b)
            if b.get("expected_account_id") != strict_aid:
                raise ValueError("目标存档已切换，请刷新后再保存")
            return self._json({"ok": True, "gear": gear_dom.edit_equipped(strict_aid, b)})
        if p == "/admin/auth/change_password":
            auth_dom.change_password(int(auth_user["id"]), str(b.get("old_password") or ""), str(b.get("new_password") or ""))
            return self._json({"ok": True})
        if p == "/admin/users/create":
            nu = auth_dom.admin_create_user(
                str(b.get("username") or ""),
                str(b.get("password") or ""),
                display_name=str(b.get("display_name") or ""),
                role=str(b.get("role") or "player"),
            )
            return self._json({"ok": True, "user": nu})
        if p == "/admin/users/reset_save":
            return self._json({"ok": True, **auth_dom.admin_reset_user_save(int(b.get("id") or 0))})
        if p == "/admin/users/role":
            return self._json({"ok": True, "user": auth_dom.admin_set_role(int(b.get("id") or 0), str(b.get("role") or "player"))})
        if p == "/admin/users/reset_password":
            auth_dom.change_password(int(b.get("id") or 0), "", str(b.get("new_password") or ""), bypass_old=True)
            return self._json({"ok": True})
        if p == "/admin/users/delete":
            res = auth_dom.admin_delete_user(
                int(b.get("id") or 0),
                actor_user_id=int(auth_user["id"]),
                delete_save=bool(b.get("delete_save", True)),
            )
            return self._json({"ok": True, **res})
        if p == "/admin/slots/create":
            sl = slots_dom.create_fresh_slot(
                str(b.get("slot_name") or ""),
                slot_tag=str(b.get("slot_tag") or "fresh"),
                activate=bool(b.get("activate")),
                auth_user_id=uid,
            )
            return self._json({"ok": True, "slot": sl})
        if p == "/admin/slots/clone":
            sl = slots_dom.clone_slot(
                int(b.get("id") or aid),
                str(b.get("slot_name") or ""),
                activate=bool(b.get("activate")),
                auth_user_id=uid,
            )
            return self._json({"ok": True, "slot": sl})
        if p == "/admin/slots/switch":
            sl = slots_dom.switch_user_slot(uid, int(b.get("id") or 0))
            return self._json({"ok": True, "slot": sl})
        if p == "/admin/slots/rename":
            sl = slots_dom.rename_slot(int(b.get("id") or aid), str(b.get("slot_name") or ""), auth_user_id=uid)
            return self._json({"ok": True, "slot": sl})
        if p == "/admin/slots/protect":
            sl = slots_dom.set_protected(int(b.get("id") or aid), bool(b.get("protected")), auth_user_id=uid)
            return self._json({"ok": True, "slot": sl})
        if p == "/admin/slots/delete":
            res = slots_dom.delete_slot(int(b.get("id") or 0), auth_user_id=uid, active_account_id=aid)
            return self._json({"ok": True, **res})
        if p == "/admin/reset_save":
            return self._reset_save(b, uid, aid)
        if p == "/admin/send_mail":
            return self._json(mail_dom.send_admin_mail(aid, b))
        if p == "/admin/grant_item":
            return self._json(economy_dom.grant_item_admin(
                aid, int(b.get("itemId")), int(b.get("count", 1)), int(b.get("itemType", 1))
            ))
        if p == "/admin/set_currency":
            return self._json(account_dom.set_currency(aid, **b))
        if p == "/admin/set_level":
            return self._json(account_dom.set_level(aid, int(b.get("level", 1))))
        if p == "/admin/switch_account":
            owner = int(b.get("owner_index") or 0)
            acct = account_repo.get_account(owner)
            if acct is None:
                return self._json({"ok": False, "error": f"no account {owner}"}, 404)
            if int(acct.get("auth_user_id") or 0) != uid:
                return self._json({"ok": False, "error": "无权切换到其他账号的存档"}, 403)
            sl = slots_dom.switch_user_slot(uid, int(acct["id"]))
            return self._json({"ok": True, "owner_index": owner, "account_id": acct["id"], "slot": sl})
        if p == "/admin/unlock_all":
            return self._json({"ok": True, "packs": world_dom.unlock_all_packs(aid)})

        # Live-Ops POST 接口
        if p == "/admin/ops/gacha/config":
            return self._json({"ok": True, "gacha": live_ops.update_gacha_config(b)})
        if p == "/admin/ops/gacha/banner/upsert":
            return self._json({"ok": True, "banner": live_ops.upsert_gacha_banner(b)})
        if p == "/admin/ops/gacha/banner/delete":
            return self._json({"ok": True, "deleted": live_ops.delete_gacha_banner(int(b.get("GroupId") or 0))})
        if p == "/admin/ops/gacha/state/reset":
            st = gacha_dom.admin_modify_gacha_state(
                aid,
                str(b.get("action") or "reset_pity"),
                int(b.get("GroupId") or 0),
                int(b.get("Point") or 0),
            )
            return self._json({"ok": True, "state": st})
        if p == "/admin/ops/events/upsert":
            return self._json({"ok": True, "event": live_ops.upsert_event_schedule(b)})
        if p == "/admin/ops/events/delete":
            return self._json({"ok": True, "deleted": live_ops.delete_event_schedule(int(b.get("Id") or 0))})
        if p == "/admin/ops/events/hub/upsert":
            return self._json({"ok": True, "hub": live_ops.upsert_event_hub(b)})
        if p == "/admin/ops/events/hub/delete":
            return self._json({"ok": True, "deleted": live_ops.delete_event_hub(int(b.get("Uid") or 0))})
        if p == "/admin/ops/passes/save":
            return self._json({"ok": True, "passes": live_ops.save_pass_config(b)})
        if p == "/admin/ops/notices/mode":
            return self._json({"ok": True, "notices": live_ops.save_notice_mode(str(b.get("mode") or "template"))})
        if p == "/admin/ops/notices/upsert":
            return self._json({"ok": True, "notice": live_ops.upsert_notice(b)})
        if p == "/admin/ops/notices/delete":
            return self._json({"ok": True, "deleted": live_ops.delete_notice(int(b.get("Id") or 0))})
        if p == "/admin/ops/overrides":
            return self._json({"ok": True, "overrides": live_ops.save_overrides(b)})
        if p == "/admin/ops/unlocks/account":
            tids = [int(x) for x in (b.get("ticket_ids") or []) if int(x) > 0]
            unlocked = bool(b.get("unlocked", True))
            via_mail = bool(b.get("via_mail", False))
            days = max(1, int(b.get("days") or 365))
            if via_mail and unlocked and tids:
                label = str(b.get("title") or "").strip() or f"功能开放节点 x{len(tids)}"
                mail_res = mail_dom.send_admin_mail(aid, {
                    "title": f"解锁：{label}",
                    "items": [{"Type": 19, "Id": tid, "Count": 1} for tid in tids],
                })
                return self._json({"ok": True, "via_mail": True, "mail": mail_res, **economy_dom.get_content_open_status(aid)})
            return self._json({"ok": True, "via_mail": False, **economy_dom.set_account_content_tickets(aid, tids, unlocked, days=days)})
        if p == "/admin/ops/unlocks/global":
            live_ops.save_content_open_config(b)
            return self._json({"ok": True, **economy_dom.get_content_open_status(aid)})
        if p == "/admin/ops/unlocks/preset":
            res = economy_dom.apply_content_open_preset(
                aid,
                str(b.get("preset") or ""),
                scope=str(b.get("scope") or "account"),
                via_mail=bool(b.get("via_mail", False)),
                days=max(1, int(b.get("days") or 365)),
            )
            return self._json({"ok": True, **res})
        # GM 调试作弊 POST 接口
        if p == "/admin/cheats/cafeteria_rewind":
            res = sl_dom.cafeteria_cheat_rewind_time(aid, int(b.get("minutes") or 60))
            return self._json({"ok": True, **res, "state": cheats_dom.get_cheat_state(aid)})
        if p == "/admin/cheats/cafeteria_spawn_reset":
            res = sl_dom.cafeteria_cheat_spawn_reset(aid)
            return self._json({"ok": True, **res, "state": cheats_dom.get_cheat_state(aid)})
        if p == "/admin/cheats/fishing_force":
            res = fish_dom.fishing_cheat_set_next_fish(aid, int(b.get("fish_id") or 0), bool(b.get("persist", False)))
            return self._json({"ok": True, **res, "state": cheats_dom.get_cheat_state(aid)})
        if p == "/admin/cheats/fishing_bite_now":
            res = fish_dom.fishing_bite_start_cheat(aid, int(b.get("fish_id") or 0))
            return self._json({"ok": True, **res, "state": cheats_dom.get_cheat_state(aid)})
        if p == "/admin/cheats/life_build_complete":
            res = life_dom.life_cheat_build_complete(aid)
            return self._json({"ok": True, **res, "state": cheats_dom.get_cheat_state(aid)})
        if p == "/admin/cheats/life_regen":
            res = life_dom.life_cheat_regen(aid)
            return self._json({"ok": True, **res, "state": cheats_dom.get_cheat_state(aid)})
        if p == "/admin/cheats/evil_castle_ping":
            res = eg_dom.evil_castle_ping(aid, int(b.get("stage_index") or 1))
            return self._json({"ok": True, **res, "state": cheats_dom.get_cheat_state(aid)})
        if p == "/admin/cheats/battle_end_test":
            res = cheats_dom.admin_battle_end_test(aid, int(b.get("pack_id") or 1), int(b.get("battle_result") or 1))
            return self._json({"ok": True, **res, "state": cheats_dom.get_cheat_state(aid)})
        if p == "/admin/cheats/client_log":
            entry = cheats_dom.record_client_custom_log(aid, str(b.get("log_data") or ""), source="admin")
            return self._json({"ok": True, "entry": entry, "state": cheats_dom.get_cheat_state(aid)})
        if p == "/admin/cheats/client_log_clear":
            cheats_dom.clear_client_custom_logs(account_id=aid)
            return self._json({"ok": True, "state": cheats_dom.get_cheat_state(aid)})
        if p == "/admin/ops/sync_templates":
            res = baseline_dom.sync_ops_from_templates(
                preserve_custom_notices=bool(b.get("preserve_custom_notices", True)),
                sync_passes=bool(b.get("sync_passes", True)),
            )
            return self._json({"ok": True, **res})
        # 服务端基线与快照一键还原 POST 接口
        if p == "/admin/baseline/save":
            res = baseline_dom.save_baseline(
                str(b.get("name") or ""),
                str(b.get("note") or ""),
                include_db=bool(b.get("include_db", True)),
            )
            return self._json({"ok": True, "item": res})
        if p == "/admin/baseline/restore":
            if b.get("confirm") is not True:
                return self._json({"ok": False, "error": "需要 confirm=true 确认执行快照还原。"}, 400)
            snap_id = str(b.get("id") or "").strip()
            r_ops = bool(b.get("restore_ops", True))
            r_db = bool(b.get("restore_db", True))
            res = baseline_dom.restore_baseline(
                snap_id,
                restore_ops=r_ops,
                restore_db=r_db,
                preserve_session_id=_extract_session_id(self.headers),
            )
            if r_db:
                player.account = {}
                player.load()
            return self._json({"ok": True, **res})
        if p == "/admin/baseline/reset_ops":
            if b.get("confirm") is not True:
                return self._json({"ok": False, "error": "需要 confirm=true 确认重置运营基线。"}, 400)
            return self._json({"ok": True, **baseline_dom.reset_ops_to_baseline()})
        if p == "/admin/baseline/delete":
            return self._json({"ok": True, **baseline_dom.delete_baseline(str(b.get("id") or "").strip())})
        return self._json({"error": "not found"}, 404)

    def _reset_save(self, body: dict, uid: int, aid: int):
        port = self.server.server_port
        hosts = {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}
        host = self.headers.get("Host", "").lower()
        origin = self.headers.get("Origin")
        if (self.client_address[0] not in ("127.0.0.1", "::1") or host not in hosts
                or (origin is not None and origin != f"http://{host}")):
            return self._json({"ok": False, "error": "请从本机管理台发起重置。"}, 403)
        if (self.headers.get_content_type() != "application/json"
                or not isinstance(body, dict) or body.get("confirm") is not True):
            return self._json({"ok": False, "error": "需要确认重置。"}, 400)
        try:
            slots_dom.reset_slot(aid, check_game_running=True, auth_user_id=uid)
        except RuntimeError as e:
            return self._json({"ok": False, "error": str(e)}, 409)
        except ValueError as e:
            return self._json({"ok": False, "error": str(e)}, 400)
        return self._json({"ok": True, "counts": state_summary(aid)["counts"]})


def start_admin() -> ThreadingHTTPServer | None:
    global _srv
    auth_dom.ensure_default_admin()
    if not config.get("admin.enabled", True):
        return None
    host = str(config.get("admin.host", "127.0.0.1"))
    port = int(config.get("admin.port", 8899))
    _srv = ThreadingHTTPServer((host, port), Handler)
    _srv.daemon_threads = True
    t = threading.Thread(target=_srv.serve_forever, daemon=True)
    t.start()
    print(f"  Debug 控制台: http://{host}:{port}/admin")
    return _srv
