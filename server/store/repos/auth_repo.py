# -*- coding: utf-8 -*-
"""统一账号认证、Web 会话与游戏登录 Ticket 仓储。"""
from __future__ import annotations

import time

from store import get_conn


def _now_ms() -> int:
    return int(time.time() * 1000)


# ------------------------------------------------------------------ auth_user
def get_by_id(user_id: int) -> dict | None:
    row = get_conn().execute("SELECT * FROM auth_user WHERE id=?", (int(user_id),)).fetchone()
    return dict(row) if row else None


def get_by_username(username: str) -> dict | None:
    row = get_conn().execute(
        "SELECT * FROM auth_user WHERE username=? COLLATE NOCASE",
        (str(username or "").strip(),),
    ).fetchone()
    return dict(row) if row else None


def get_by_game_token(game_token: str) -> dict | None:
    tok = str(game_token or "").strip()
    if not tok:
        return None
    row = get_conn().execute("SELECT * FROM auth_user WHERE game_token=?", (tok,)).fetchone()
    return dict(row) if row else None


def get_by_account_id(account_id: int) -> dict | None:
    row = get_conn().execute("SELECT * FROM auth_user WHERE account_id=?", (int(account_id),)).fetchone()
    return dict(row) if row else None


def list_users() -> list[dict]:
    rows = get_conn().execute("SELECT * FROM auth_user ORDER BY id").fetchall()
    return [dict(r) for r in rows]


def count_admins() -> int:
    return int(get_conn().execute("SELECT COUNT(*) FROM auth_user WHERE role='admin'").fetchone()[0])


def create_user(
    username: str,
    password_hash: str,
    role: str,
    account_id: int,
    game_token: str,
    display_name: str = "",
) -> dict:
    now = _now_ms()
    conn = get_conn()
    cur = conn.execute(
        "INSERT INTO auth_user(username, password_hash, role, account_id, game_token, display_name, created_at, last_login) "
        "VALUES(?, ?, ?, ?, ?, ?, ?, 0)",
        (str(username).strip(), password_hash, role, int(account_id), game_token, str(display_name or username).strip(), now),
    )
    conn.commit()
    return get_by_id(int(cur.lastrowid)) or {}


def update_password(user_id: int, password_hash: str) -> None:
    conn = get_conn()
    conn.execute("UPDATE auth_user SET password_hash=? WHERE id=?", (password_hash, int(user_id)))
    conn.commit()


def update_role(user_id: int, role: str) -> None:
    conn = get_conn()
    conn.execute("UPDATE auth_user SET role=? WHERE id=?", (role, int(user_id)))
    conn.commit()


def update_account_id(user_id: int, account_id: int) -> None:
    conn = get_conn()
    conn.execute("UPDATE auth_user SET account_id=? WHERE id=?", (int(account_id), int(user_id)))
    conn.commit()


def touch_login(user_id: int) -> None:
    conn = get_conn()
    conn.execute("UPDATE auth_user SET last_login=? WHERE id=?", (_now_ms(), int(user_id)))
    conn.commit()


def delete_user(user_id: int) -> None:
    conn = get_conn()
    conn.execute("DELETE FROM auth_web_session WHERE user_id=?", (int(user_id),))
    conn.execute("DELETE FROM auth_user WHERE id=?", (int(user_id),))
    conn.commit()


# ------------------------------------------------------------------ auth_web_session
def create_session(session_id: str, user_id: int, expires_at: int) -> None:
    conn = get_conn()
    conn.execute(
        "INSERT OR REPLACE INTO auth_web_session(session_id, user_id, expires_at, created_at) VALUES(?, ?, ?, ?)",
        (session_id, int(user_id), int(expires_at), _now_ms()),
    )
    conn.commit()


def get_session(session_id: str) -> dict | None:
    if not session_id:
        return None
    row = get_conn().execute(
        "SELECT * FROM auth_web_session WHERE session_id=?",
        (str(session_id),),
    ).fetchone()
    return dict(row) if row else None


def delete_session(session_id: str) -> None:
    if not session_id:
        return
    conn = get_conn()
    conn.execute("DELETE FROM auth_web_session WHERE session_id=?", (str(session_id),))
    conn.commit()


def delete_user_sessions(user_id: int) -> None:
    conn = get_conn()
    conn.execute("DELETE FROM auth_web_session WHERE user_id=?", (int(user_id),))
    conn.commit()


def purge_expired_sessions() -> None:
    conn = get_conn()
    conn.execute("DELETE FROM auth_web_session WHERE expires_at < ?", (_now_ms(),))
    conn.commit()


# ------------------------------------------------------------------ auth_login_ticket
def create_or_touch_ticket(state: str, expires_at: int) -> dict:
    st = str(state or "").strip()
    conn = get_conn()
    row = conn.execute("SELECT * FROM auth_login_ticket WHERE state=?", (st,)).fetchone()
    if row is None:
        conn.execute(
            "INSERT INTO auth_login_ticket(state, status, expires_at, created_at) VALUES(?, 'pending', ?, ?)",
            (st, int(expires_at), _now_ms()),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM auth_login_ticket WHERE state=?", (st,)).fetchone()
    return dict(row) if row else {}


def approve_ticket(state: str, user_id: int, game_token: str, username: str, role: str, expires_at: int) -> None:
    st = str(state or "").strip()
    if not st:
        return
    conn = get_conn()
    conn.execute(
        "INSERT INTO auth_login_ticket(state, user_id, game_token, username, role, status, expires_at, created_at) "
        "VALUES(?, ?, ?, ?, ?, 'approved', ?, ?) "
        "ON CONFLICT(state) DO UPDATE SET user_id=excluded.user_id, game_token=excluded.game_token, "
        "username=excluded.username, role=excluded.role, status='approved', expires_at=excluded.expires_at",
        (st, int(user_id), game_token, username, role, int(expires_at), _now_ms()),
    )
    conn.commit()


def consume_ticket(state: str) -> None:
    conn = get_conn()
    conn.execute("UPDATE auth_login_ticket SET status='consumed' WHERE state=?", (str(state),))
    conn.commit()


def get_ticket(state: str) -> dict | None:
    row = get_conn().execute("SELECT * FROM auth_login_ticket WHERE state=?", (str(state or "").strip(),)).fetchone()
    return dict(row) if row else None


def purge_expired_tickets() -> None:
    conn = get_conn()
    conn.execute("DELETE FROM auth_login_ticket WHERE expires_at < ?", (_now_ms(),))
    conn.commit()
