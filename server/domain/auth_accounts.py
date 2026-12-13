# -*- coding: utf-8 -*-
"""统一账号认证服务：注册/登录/密码哈希/Web 会话/游戏客户端登录凭据下发/RBAC 管理。"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time

import store
from config import config
from domain import slots
from store.repos import account_repo, auth_repo, economy_repo, mail_mission_repo, multiplayer_repo, roster_repo
from store.uow import UnitOfWork, tx

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")
STATE_RE = re.compile(r"^[A-Za-z0-9_-]{8,128}$")
PBKDF2_ITERS = 120_000


def _now_ms() -> int:
    return int(time.time() * 1000)


def hash_password(password: str) -> str:
    pw = str(password or "")
    if len(pw) < 4:
        raise ValueError("密码长度至少需要 4 位")
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt, PBKDF2_ITERS)
    return f"pbkdf2_sha256${PBKDF2_ITERS}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        alg, iters_s, salt_hex, dk_hex = str(stored or "").split("$", 3)
        if alg != "pbkdf2_sha256":
            return False
        calc = hashlib.pbkdf2_hmac(
            "sha256",
            str(password or "").encode("utf-8"),
            bytes.fromhex(salt_hex),
            int(iters_s),
        ).hex()
        return hmac.compare_digest(calc, dk_hex)
    except Exception:
        return False


def public_user_view(user: dict | None) -> dict | None:
    if not user:
        return None
    acct = account_repo.get_account_by_id(int(user["account_id"]))
    if acct is None and user["role"] == "admin":
        try:
            acct = slots.get_active_slot()
        except Exception:
            pass
    return {
        "id": int(user["id"]),
        "username": str(user["username"]),
        "display_name": str(user.get("display_name") or user["username"]),
        "role": str(user["role"]),
        "account_id": int(acct["id"]) if acct else int(user["account_id"]),
        "owner_index": int(acct["owner_index"]) if acct else 0,
        "user_id": str(acct.get("user_id") or "") if acct else "",
        "game_token": str(user["game_token"]),
        "created_at": int(user.get("created_at") or 0),
        "last_login": int(user.get("last_login") or 0),
    }


def ensure_default_admin() -> dict:
    store.init_db()
    if auth_repo.count_admins() > 0:
        admins = [u for u in auth_repo.list_users() if u.get("role") == "admin"]
        adm = admins[0]
        with tx() as conn:
            conn.execute("UPDATE account SET auth_user_id=? WHERE id=? AND auth_user_id=0", (int(adm["id"]), int(adm["account_id"])))
            conn.execute("UPDATE account SET auth_user_id=? WHERE auth_user_id=0 AND slot_tag!='peer'", (int(adm["id"]),))
        return public_user_view(adm) or {}
    active = slots.get_active_slot()
    default_pw = str(config.get("auth.default_admin_password", "admin123") or "admin123")
    tok = "bd2u_" + secrets.token_hex(20)
    with UnitOfWork(int(active["id"])):
        u = auth_repo.create_user(
            username="admin",
            password_hash=hash_password(default_pw),
            role="admin",
            account_id=int(active["id"]),
            game_token=tok,
            display_name="管理员",
        )
        account_repo.set_account_owner(int(active["id"]), int(u["id"]))
        with tx() as conn:
            conn.execute("UPDATE account SET auth_user_id=? WHERE auth_user_id=0 AND slot_tag!='peer'", (int(u["id"]),))
        multiplayer_repo.bind_account_token(tok, int(active["id"]))
    return public_user_view(u) or {}


def register_user(username: str, password: str, *, display_name: str = "", role: str = "player") -> dict:
    ensure_default_admin()
    uname = str(username or "").strip()
    if not USERNAME_RE.match(uname):
        raise ValueError("用户名需为 3~32 位字母/数字/_.- 组合")
    if auth_repo.get_by_username(uname) is not None:
        raise ValueError(f"用户名 '{uname}' 已被注册")
    pw_hash = hash_password(password)
    tok = "bd2u_" + secrets.token_hex(20)
    dname = str(display_name or "").strip() or uname
    clean_role = "admin" if role == "admin" else "player"
    acct = slots.create_peer_account(tok, user_id=dname, slot_name=f"玩家 {uname}")
    u = auth_repo.create_user(
        username=uname,
        password_hash=pw_hash,
        role=clean_role,
        account_id=int(acct["id"]),
        game_token=tok,
        display_name=dname,
    )
    account_repo.set_account_owner(int(acct["id"]), int(u["id"]))
    return public_user_view(u) or {}


def authenticate(username: str, password: str) -> dict:
    ensure_default_admin()
    u = auth_repo.get_by_username(str(username or "").strip())
    if u is None or not verify_password(password, u["password_hash"]):
        raise ValueError("用户名或密码错误")
    auth_repo.touch_login(int(u["id"]))
    u = auth_repo.get_by_id(int(u["id"]))
    return public_user_view(u) or {}


def create_web_session(user_id: int, ttl_seconds: int = 7 * 86400) -> str:
    ensure_default_admin()
    auth_repo.purge_expired_sessions()
    sid = secrets.token_urlsafe(32)
    auth_repo.create_session(sid, int(user_id), _now_ms() + int(ttl_seconds) * 1000)
    return sid


def resolve_web_session(session_id: str) -> dict | None:
    if not session_id:
        return None
    ensure_default_admin()
    s = auth_repo.get_session(session_id)
    if s is None:
        return None
    if int(s["expires_at"]) < _now_ms():
        auth_repo.delete_session(session_id)
        return None
    u = auth_repo.get_by_id(int(s["user_id"]))
    if u is None:
        auth_repo.delete_session(session_id)
        return None
    return public_user_view(u)


def logout_web_session(session_id: str) -> None:
    if session_id:
        auth_repo.delete_session(session_id)


def approve_login_state(state: str, user_view: dict) -> None:
    st = str(state or "").strip()
    if not st or not STATE_RE.match(st):
        return
    ensure_default_admin()
    auth_repo.approve_ticket(
        st,
        int(user_view["id"]),
        str(user_view["game_token"]),
        str(user_view["username"]),
        str(user_view["role"]),
        _now_ms() + 10 * 60_000,
    )


def poll_login_state(state: str) -> dict:
    st = str(state or "").strip()
    if not st or not STATE_RE.match(st):
        return {"ok": False, "status": "invalid", "error": "invalid state"}
    ensure_default_admin()
    auth_repo.purge_expired_tickets()
    row = auth_repo.get_ticket(st)
    if row is None:
        auth_repo.create_or_touch_ticket(st, _now_ms() + 10 * 60_000)
        return {"ok": True, "status": "pending"}
    status = str(row["status"])
    if status == "pending":
        return {"ok": True, "status": "pending"}
    if status == "consumed":
        return {"ok": True, "status": "consumed"}
    if int(row["expires_at"]) < _now_ms():
        return {"ok": True, "status": "expired"}
    auth_repo.consume_ticket(st)
    u = auth_repo.get_by_id(int(row["user_id"]))
    uv = public_user_view(u) if u else None
    return {
        "ok": True,
        "status": "ok",
        "game_token": str(row["game_token"]),
        "username": str(row["username"]),
        "role": str(row["role"]),
        "owner_index": int((uv or {}).get("owner_index") or 0),
    }


def validate_game_token(token: str) -> dict:
    ensure_default_admin()
    tok = str(token or "").strip()
    if not tok:
        return {"ok": True, "valid": False, "reason": "empty token"}
    u = auth_repo.get_by_game_token(tok)
    if u is None:
        return {"ok": True, "valid": False, "reason": "unknown token"}
    acct = account_repo.get_account_by_id(int(u["account_id"]))
    if acct is None:
        return {"ok": True, "valid": False, "reason": "missing account"}
    return {
        "ok": True,
        "valid": True,
        "username": str(u["username"]),
        "role": str(u["role"]),
        "account_id": int(acct["id"]),
        "owner_index": int(acct["owner_index"]),
    }


def change_password(user_id: int, old_password: str, new_password: str, *, bypass_old: bool = False) -> None:
    u = auth_repo.get_by_id(int(user_id))
    if u is None:
        raise ValueError("用户不存在")
    if not bypass_old and not verify_password(old_password, u["password_hash"]):
        raise ValueError("原密码错误")
    auth_repo.update_password(int(user_id), hash_password(new_password))
    auth_repo.delete_user_sessions(int(user_id))


def list_users_with_progress() -> list[dict]:
    ensure_default_admin()
    out: list[dict] = []
    for u in auth_repo.list_users():
        aid = int(u["account_id"])
        acct = account_repo.get_account_by_id(aid)
        if u["role"] == "admin" and acct is None:
            acct = slots.get_active_slot()
            aid = int(acct["id"])
        prof = account_repo.get_profile(aid) if acct else {}
        chars = roster_repo.list_chars(aid) if acct else []
        costumes = roster_repo.list_costumes(aid) if acct else []
        out.append({
            "id": int(u["id"]),
            "username": str(u["username"]),
            "display_name": str(u.get("display_name") or u["username"]),
            "role": str(u["role"]),
            "account_id": aid,
            "owner_index": int((acct or {}).get("owner_index") or 0),
            "user_id": str((acct or {}).get("user_id") or ""),
            "pack": int((acct or {}).get("last_play_pack") or 1),
            "slot_count": len(account_repo.list_accounts_for_user(int(u["id"]))),
            "char_count": len(chars),
            "costume_count": len(costumes),
            "gold": int(prof.get("gold") or 0),
            "diamonds": int(prof.get("free_jewelry") or 0) + int(prof.get("jewelry") or 0),
            "mail_unread": len(mail_mission_repo.list_active_mails(aid, _now_ms())) if acct else 0,
            "last_login": int(u.get("last_login") or 0),
            "created_at": int(u.get("created_at") or 0),
        })
    return out


def admin_create_user(username: str, password: str, *, display_name: str = "", role: str = "player") -> dict:
    ensure_default_admin()
    return register_user(username, password, display_name=display_name, role=role)


def admin_reset_user_save(target_user_id: int) -> dict:
    ensure_default_admin()
    u = auth_repo.get_by_id(int(target_user_id))
    if u is None:
        raise ValueError("用户不存在")
    uid_int = int(u["id"])
    aid = int(u["account_id"])
    if account_repo.get_account_by_id(aid) is None:
        raise ValueError("该账号暂无有效激活存档")
    summary = slots.reset_slot(aid, check_game_running=False, auth_user_id=uid_int)
    return {"reset": True, "id": uid_int, "account_id": aid, "slot": summary}


def admin_set_role(target_user_id: int, role: str) -> dict:
    ensure_default_admin()
    clean = "admin" if role == "admin" else "player"
    u = auth_repo.get_by_id(int(target_user_id))
    if u is None:
        raise ValueError("用户不存在")
    if u["role"] == "admin" and clean != "admin" and auth_repo.count_admins() <= 1:
        raise ValueError("至少需要保留 1 个管理员账号")
    auth_repo.update_role(int(target_user_id), clean)
    return public_user_view(auth_repo.get_by_id(int(target_user_id))) or {}


def admin_delete_user(target_user_id: int, *, actor_user_id: int = 0, delete_save: bool = True) -> dict:
    from domain import guild as guild_dom
    from state.store import store as user_store
    ensure_default_admin()
    u = auth_repo.get_by_id(int(target_user_id))
    if u is None:
        raise ValueError("用户不存在")
    if int(u["id"]) == int(actor_user_id):
        raise ValueError("不能删除当前登录账号")
    if u["role"] == "admin" and auth_repo.count_admins() <= 1:
        raise ValueError("不能删除最后一个管理员账号")
    uid_int = int(u["id"])
    aid = int(u["account_id"])
    tok = str(u["game_token"])
    owners_to_clear: list[int] = []
    with UnitOfWork(aid):
        auth_repo.delete_user(uid_int)
        multiplayer_repo.delete_account_token(tok)
        if delete_save:
            owned = account_repo.list_accounts_for_user(uid_int)
            owned_ids = [int(a["id"]) for a in owned] or [aid]
            for target_aid in owned_ids:
                if target_aid == account_repo.current_account_id():
                    continue
                acct = account_repo.get_account_by_id(target_aid)
                if acct is not None and int(acct.get("is_protected") or 0) == 0:
                    owners_to_clear.append(int(acct["owner_index"]))
                    guild_dom.guild_leave(target_aid)
                    account_repo.delete_account(target_aid)
    if owners_to_clear:
        user_store.clear_sessions_for_owners(owners_to_clear)
    return {"deleted": True, "id": uid_int, "username": str(u["username"])}
