# -*- coding: utf-8 -*-
"""联机与多账号数据访问仓储（好友、助战、公会、镜中之战、斗技场、投票、聊天）。"""
from __future__ import annotations

import json
import time

from store import get_conn
from store.uow import tx


def _now_ms() -> int:
    return int(time.time() * 1000)


# ------------------------------------------------------------------ Token -> Account
def resolve_account_by_token(access_token: str) -> dict | None:
    if not access_token:
        return None
    row = get_conn().execute(
        "SELECT a.* FROM account_token_map m "
        "JOIN account a ON a.id = m.account_id "
        "WHERE m.access_token = ?",
        (access_token,),
    ).fetchone()
    return dict(row) if row else None


def bind_account_token(access_token: str, account_id: int) -> None:
    if not access_token:
        return
    with tx() as conn:
        conn.execute(
            "INSERT INTO account_token_map(access_token, account_id, created_at) "
            "VALUES(?, ?, ?) "
            "ON CONFLICT(access_token) DO UPDATE SET account_id=excluded.account_id",
            (access_token, int(account_id), _now_ms()),
        )


def delete_account_token(access_token: str) -> None:
    if not access_token:
        return
    with tx() as conn:
        conn.execute("DELETE FROM account_token_map WHERE access_token=?", (str(access_token),))


# ------------------------------------------------------------------ 好友关系
def get_friend_relation(owner_aid: int, target_aid: int) -> dict | None:
    row = get_conn().execute(
        "SELECT * FROM friend_relation WHERE owner_account_id=? AND target_account_id=?",
        (int(owner_aid), int(target_aid)),
    ).fetchone()
    return dict(row) if row else None


def upsert_friend_relation(owner_aid: int, target_aid: int, status: str) -> None:
    now = _now_ms()
    with tx() as conn:
        conn.execute(
            "INSERT INTO friend_relation(owner_account_id, target_account_id, status, created_at, updated_at) "
            "VALUES(?, ?, ?, ?, ?) "
            "ON CONFLICT(owner_account_id, target_account_id) DO UPDATE SET "
            "status=excluded.status, updated_at=excluded.updated_at",
            (int(owner_aid), int(target_aid), status, now, now),
        )


def delete_friend_pair(a_id: int, b_id: int) -> None:
    with tx() as conn:
        conn.execute(
            "DELETE FROM friend_relation WHERE "
            "(owner_account_id=? AND target_account_id=?) OR "
            "(owner_account_id=? AND target_account_id=?)",
            (int(a_id), int(b_id), int(b_id), int(a_id)),
        )


def delete_pending_friend_send(owner_aid: int, target_aid: int) -> None:
    with tx() as conn:
        conn.execute(
            "DELETE FROM friend_relation WHERE owner_account_id=? AND target_account_id=? AND status='pending'",
            (int(owner_aid), int(target_aid)),
        )


def list_friend_ids(account_id: int, status: str) -> list[int]:
    rows = get_conn().execute(
        "SELECT target_account_id FROM friend_relation "
        "WHERE owner_account_id=? AND status=? ORDER BY updated_at DESC",
        (int(account_id), status),
    ).fetchall()
    return [int(r["target_account_id"]) for r in rows]


def list_incoming_friend_ids(account_id: int, status: str = "pending") -> list[int]:
    rows = get_conn().execute(
        "SELECT owner_account_id FROM friend_relation "
        "WHERE target_account_id=? AND status=? ORDER BY updated_at DESC",
        (int(account_id), status),
    ).fetchall()
    return [int(r["owner_account_id"]) for r in rows]


# ------------------------------------------------------------------ 助战
def list_supporters(account_id: int) -> list[dict]:
    rows = get_conn().execute(
        "SELECT * FROM supporter_slot WHERE account_id=? ORDER BY slot_index",
        (int(account_id),),
    ).fetchall()
    return [dict(r) for r in rows]


def upsert_supporter(account_id: int, slot_index: int, char_inven: int, costume_inven: int, power: int = 0) -> None:
    with tx() as conn:
        conn.execute(
            "INSERT INTO supporter_slot(account_id, slot_index, char_inven_index, costume_inven_index, power, updated_at) "
            "VALUES(?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(account_id, slot_index) DO UPDATE SET "
            "char_inven_index=excluded.char_inven_index, costume_inven_index=excluded.costume_inven_index, "
            "power=excluded.power, updated_at=excluded.updated_at",
            (int(account_id), int(slot_index), int(char_inven), int(costume_inven), int(power), _now_ms()),
        )


def delete_supporter(account_id: int, slot_index: int) -> None:
    with tx() as conn:
        conn.execute(
            "DELETE FROM supporter_slot WHERE account_id=? AND slot_index=?",
            (int(account_id), int(slot_index)),
        )


def increment_supporter_usage(account_id: int, slot_index: int) -> None:
    with tx() as conn:
        conn.execute(
            "UPDATE supporter_slot SET usage_count = usage_count + 1, updated_at=? "
            "WHERE account_id=? AND slot_index=?",
            (_now_ms(), int(account_id), int(slot_index)),
        )


def claim_supporter_rewards(account_id: int) -> int:
    with tx() as conn:
        row = conn.execute(
            "SELECT COALESCE(SUM(usage_count - reward_count), 0) AS pending "
            "FROM supporter_slot WHERE account_id=?",
            (int(account_id),),
        ).fetchone()
        pending = int(row["pending"] if row else 0)
        if pending > 0:
            conn.execute(
                "UPDATE supporter_slot SET reward_count = usage_count WHERE account_id=?",
                (int(account_id),),
            )
    return pending


# ------------------------------------------------------------------ 公会与讨伐
def get_guild(guild_id: int) -> dict | None:
    row = get_conn().execute("SELECT * FROM guild WHERE id=?", (int(guild_id),)).fetchone()
    return dict(row) if row else None


def get_guild_by_name(name: str) -> dict | None:
    row = get_conn().execute("SELECT * FROM guild WHERE name=?", (name,)).fetchone()
    return dict(row) if row else None


def list_guilds(limit: int = 50, keyword: str = "") -> list[dict]:
    if keyword:
        rows = get_conn().execute(
            "SELECT * FROM guild WHERE name LIKE ? ORDER BY id DESC LIMIT ?",
            (f"%{keyword}%", int(limit)),
        ).fetchall()
    else:
        rows = get_conn().execute(
            "SELECT * FROM guild ORDER BY id DESC LIMIT ?",
            (int(limit),),
        ).fetchall()
    return [dict(r) for r in rows]


def get_member_guild(account_id: int) -> tuple[dict | None, dict | None]:
    m = get_conn().execute(
        "SELECT * FROM guild_member WHERE account_id=?", (int(account_id),)
    ).fetchone()
    if not m:
        return None, None
    g = get_guild(int(m["guild_id"]))
    return g, dict(m)


def list_guild_members(guild_id: int) -> list[dict]:
    rows = get_conn().execute(
        "SELECT * FROM guild_member WHERE guild_id=? ORDER BY role DESC, joined_at ASC",
        (int(guild_id),),
    ).fetchall()
    return [dict(r) for r in rows]


def create_guild(name: str, icon: int, icon_color: str, message: str, join_type: int, leader_aid: int) -> dict:
    now = _now_ms()
    with tx() as conn:
        cur = conn.execute(
            "INSERT INTO guild(name, icon, icon_color, message, notice, join_type, leader_account_id, created_at, updated_at) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (name, int(icon), icon_color or "#FFFFFF", message or "", "", int(join_type), int(leader_aid), now, now),
        )
        gid = int(cur.lastrowid)
        conn.execute(
            "INSERT OR REPLACE INTO guild_member(guild_id, account_id, role, joined_at, action_time) "
            "VALUES(?, ?, 3, ?, ?)",
            (gid, int(leader_aid), now, now),
        )
        conn.execute("DELETE FROM guild_join_request WHERE account_id=?", (int(leader_aid),))
    return get_guild(gid)


def update_guild_fields(guild_id: int, **fields) -> None:
    if not fields:
        return
    fields["updated_at"] = _now_ms()
    cols = ", ".join(f"{k}=?" for k in fields)
    vals = list(fields.values()) + [int(guild_id)]
    with tx() as conn:
        conn.execute(f"UPDATE guild SET {cols} WHERE id=?", vals)


def delete_guild(guild_id: int) -> None:
    with tx() as conn:
        conn.execute("DELETE FROM guild WHERE id=?", (int(guild_id),))


def add_guild_member(guild_id: int, account_id: int, role: int = 1) -> None:
    now = _now_ms()
    with tx() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO guild_member(guild_id, account_id, role, joined_at, action_time) "
            "VALUES(?, ?, ?, ?, ?)",
            (int(guild_id), int(account_id), int(role), now, now),
        )
        conn.execute("DELETE FROM guild_join_request WHERE account_id=?", (int(account_id),))


def remove_guild_member(guild_id: int, account_id: int) -> None:
    with tx() as conn:
        conn.execute("DELETE FROM guild_member WHERE guild_id=? AND account_id=?", (int(guild_id), int(account_id)))
        conn.execute("DELETE FROM guild_supporter WHERE guild_id=? AND account_id=?", (int(guild_id), int(account_id)))


def update_guild_member(guild_id: int, account_id: int, **fields) -> None:
    if not fields:
        return
    cols = ", ".join(f"{k}=?" for k in fields)
    vals = list(fields.values()) + [int(guild_id), int(account_id)]
    with tx() as conn:
        conn.execute(f"UPDATE guild_member SET {cols} WHERE guild_id=? AND account_id=?", vals)


def add_guild_join_request(guild_id: int, account_id: int) -> None:
    with tx() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO guild_join_request(guild_id, account_id, created_at) VALUES(?, ?, ?)",
            (int(guild_id), int(account_id), _now_ms()),
        )


def remove_guild_join_request(guild_id: int, account_id: int) -> None:
    with tx() as conn:
        conn.execute(
            "DELETE FROM guild_join_request WHERE guild_id=? AND account_id=?",
            (int(guild_id), int(account_id)),
        )


def list_guild_join_requests_by_guild(guild_id: int) -> list[dict]:
    rows = get_conn().execute(
        "SELECT * FROM guild_join_request WHERE guild_id=? ORDER BY created_at DESC",
        (int(guild_id),),
    ).fetchall()
    return [dict(r) for r in rows]


def list_guild_join_requests_by_user(account_id: int) -> list[dict]:
    rows = get_conn().execute(
        "SELECT * FROM guild_join_request WHERE account_id=? ORDER BY created_at DESC",
        (int(account_id),),
    ).fetchall()
    return [dict(r) for r in rows]


def list_guild_supporters(guild_id: int, account_id: int | None = None) -> list[dict]:
    if account_id is not None:
        rows = get_conn().execute(
            "SELECT * FROM guild_supporter WHERE guild_id=? AND account_id=? ORDER BY slot_index",
            (int(guild_id), int(account_id)),
        ).fetchall()
    else:
        rows = get_conn().execute(
            "SELECT * FROM guild_supporter WHERE guild_id=? ORDER BY account_id, slot_index",
            (int(guild_id),),
        ).fetchall()
    return [dict(r) for r in rows]


def upsert_guild_supporter(guild_id: int, account_id: int, slot_index: int, char_inven: int, costume_inven: int, power: int = 0) -> None:
    with tx() as conn:
        conn.execute(
            "INSERT INTO guild_supporter(guild_id, account_id, slot_index, char_inven_index, costume_inven_index, power, updated_at) "
            "VALUES(?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(guild_id, account_id, slot_index) DO UPDATE SET "
            "char_inven_index=excluded.char_inven_index, costume_inven_index=excluded.costume_inven_index, "
            "power=excluded.power, updated_at=excluded.updated_at",
            (int(guild_id), int(account_id), int(slot_index), int(char_inven), int(costume_inven), int(power), _now_ms()),
        )


def delete_guild_supporter(guild_id: int, account_id: int, slot_index: int) -> None:
    with tx() as conn:
        conn.execute(
            "DELETE FROM guild_supporter WHERE guild_id=? AND account_id=? AND slot_index=?",
            (int(guild_id), int(account_id), int(slot_index)),
        )


def get_guild_raid_state(guild_id: int, season: int = 1) -> dict:
    row = get_conn().execute(
        "SELECT * FROM guild_raid_state WHERE guild_id=? AND season=?",
        (int(guild_id), int(season)),
    ).fetchone()
    if row:
        return dict(row)
    with tx() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO guild_raid_state(guild_id, season) VALUES(?, ?)",
            (int(guild_id), int(season)),
        )
        return dict(conn.execute(
            "SELECT * FROM guild_raid_state WHERE guild_id=? AND season=?",
            (int(guild_id), int(season)),
        ).fetchone())


def update_guild_raid_state(guild_id: int, season: int, **fields) -> None:
    if not fields:
        return
    get_guild_raid_state(guild_id, season)
    cols = ", ".join(f"{k}=?" for k in fields)
    vals = list(fields.values()) + [int(guild_id), int(season)]
    with tx() as conn:
        conn.execute(f"UPDATE guild_raid_state SET {cols} WHERE guild_id=? AND season=?", vals)


def add_guild_raid_play_log(guild_id: int, season: int, account_id: int, boss_level: int, score: int, is_practice: int = 0, payload: dict | None = None) -> int:
    with tx() as conn:
        cur = conn.execute(
            "INSERT INTO guild_raid_play_log(guild_id, season, account_id, boss_level, score, is_practice, payload_json, created_at) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
            (int(guild_id), int(season), int(account_id), int(boss_level), int(score), int(is_practice), json.dumps(payload or {}, ensure_ascii=False), _now_ms()),
        )
        return int(cur.lastrowid)


def list_guild_raid_logs(guild_id: int, season: int | None = None, account_id: int | None = None, limit: int = 50) -> list[dict]:
    sql = "SELECT * FROM guild_raid_play_log WHERE guild_id=?"
    params: list = [int(guild_id)]
    if season is not None:
        sql += " AND season=?"
        params.append(int(season))
    if account_id is not None:
        sql += " AND account_id=?"
        params.append(int(account_id))
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(int(limit))
    return [dict(r) for r in get_conn().execute(sql, params).fetchall()]


# ------------------------------------------------------------------ PvP & Colosseum
def ensure_pvp_user(account_id: int) -> dict:
    row = get_conn().execute("SELECT * FROM pvp_user WHERE account_id=?", (int(account_id),)).fetchone()
    if row:
        return dict(row)
    with tx() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO pvp_user(account_id, updated_at) VALUES(?, ?)",
            (int(account_id), _now_ms()),
        )
        return dict(conn.execute("SELECT * FROM pvp_user WHERE account_id=?", (int(account_id),)).fetchone())


def update_pvp_user(account_id: int, **fields) -> dict:
    ensure_pvp_user(account_id)
    fields["updated_at"] = _now_ms()
    cols = ", ".join(f"{k}=?" for k in fields)
    vals = list(fields.values()) + [int(account_id)]
    with tx() as conn:
        conn.execute(f"UPDATE pvp_user SET {cols} WHERE account_id=?", vals)
    return ensure_pvp_user(account_id)


def list_pvp_leaderboard(limit: int = 50) -> list[dict]:
    rows = get_conn().execute(
        "SELECT p.*, a.owner_index, a.user_id FROM pvp_user p "
        "JOIN account a ON a.id = p.account_id "
        "ORDER BY p.vp DESC, p.win_count DESC LIMIT ?",
        (int(limit),),
    ).fetchall()
    return [dict(r) for r in rows]


def add_pvp_history(account_id: int, enemy_owner: int, enemy_uid: str, is_attack: int, result: int, change_vp: int, seed: int, blue: dict, red: dict, payload: dict | None = None) -> int:
    with tx() as conn:
        cur = conn.execute(
            "INSERT INTO pvp_history(account_id, enemy_owner_index, enemy_user_id, is_attack, battle_result, change_vp, battle_seed, blue_deck_json, red_deck_json, payload_json, created_at) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                int(account_id),
                int(enemy_owner),
                enemy_uid or "",
                int(is_attack),
                int(result),
                int(change_vp),
                int(seed),
                json.dumps(blue or {}, ensure_ascii=False),
                json.dumps(red or {}, ensure_ascii=False),
                json.dumps(payload or {}, ensure_ascii=False),
                _now_ms(),
            ),
        )
        return int(cur.lastrowid)


def list_pvp_history(account_id: int, limit: int = 30) -> list[dict]:
    rows = get_conn().execute(
        "SELECT * FROM pvp_history WHERE account_id=? ORDER BY battle_index DESC LIMIT ?",
        (int(account_id), int(limit)),
    ).fetchall()
    return [dict(r) for r in rows]


def get_pvp_history_row(battle_index: int) -> dict | None:
    row = get_conn().execute(
        "SELECT * FROM pvp_history WHERE battle_index=?",
        (int(battle_index),),
    ).fetchone()
    return dict(row) if row else None


def ensure_colosseum_user(account_id: int) -> dict:
    row = get_conn().execute("SELECT * FROM colosseum_user WHERE account_id=?", (int(account_id),)).fetchone()
    if row:
        return dict(row)
    with tx() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO colosseum_user(account_id, updated_at) VALUES(?, ?)",
            (int(account_id), _now_ms()),
        )
        return dict(conn.execute("SELECT * FROM colosseum_user WHERE account_id=?", (int(account_id),)).fetchone())


def update_colosseum_user(account_id: int, **fields) -> dict:
    ensure_colosseum_user(account_id)
    fields["updated_at"] = _now_ms()
    cols = ", ".join(f"{k}=?" for k in fields)
    vals = list(fields.values()) + [int(account_id)]
    with tx() as conn:
        conn.execute(f"UPDATE colosseum_user SET {cols} WHERE account_id=?", vals)
    return ensure_colosseum_user(account_id)


def list_colosseum_leaderboard(limit: int = 50) -> list[dict]:
    rows = get_conn().execute(
        "SELECT c.*, a.owner_index, a.user_id FROM colosseum_user c "
        "JOIN account a ON a.id = c.account_id "
        "ORDER BY c.vp DESC, c.win_count DESC LIMIT ?",
        (int(limit),),
    ).fetchall()
    return [dict(r) for r in rows]


def add_colosseum_history(account_id: int, enemy_owner: int, enemy_uid: str, result: int, change_vp: int, seed: int, payload: dict | None = None) -> int:
    with tx() as conn:
        cur = conn.execute(
            "INSERT INTO colosseum_history(account_id, enemy_owner_index, enemy_user_id, battle_result, change_vp, battle_seed, payload_json, created_at) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
            (int(account_id), int(enemy_owner), enemy_uid or "", int(result), int(change_vp), int(seed), json.dumps(payload or {}, ensure_ascii=False), _now_ms()),
        )
        return int(cur.lastrowid)


def list_colosseum_history(account_id: int, limit: int = 30) -> list[dict]:
    rows = get_conn().execute(
        "SELECT * FROM colosseum_history WHERE account_id=? ORDER BY battle_index DESC LIMIT ?",
        (int(account_id), int(limit)),
    ).fetchall()
    return [dict(r) for r in rows]


def get_colosseum_history_row(battle_index: int) -> dict | None:
    row = get_conn().execute(
        "SELECT * FROM colosseum_history WHERE battle_index=?",
        (int(battle_index),),
    ).fetchone()
    return dict(row) if row else None


# ------------------------------------------------------------------ 角色投票 & 聊天状态
def get_char_votes(account_id: int, season: int = 1) -> list[dict]:
    rows = get_conn().execute(
        "SELECT * FROM char_vote WHERE account_id=? AND season=? ORDER BY char_id",
        (int(account_id), int(season)),
    ).fetchall()
    return [dict(r) for r in rows]


def upsert_char_vote(account_id: int, season: int, char_id: int, add_votes: int = 0, is_favorite: int | None = None) -> None:
    with tx() as conn:
        cur = conn.execute(
            "SELECT * FROM char_vote WHERE account_id=? AND season=? AND char_id=?",
            (int(account_id), int(season), int(char_id)),
        ).fetchone()
        prev_v = int(cur["votes"]) if cur else 0
        prev_fav = int(cur["is_favorite"]) if cur else 0
        new_v = prev_v + int(add_votes)
        new_fav = int(is_favorite) if is_favorite is not None else prev_fav
        conn.execute(
            "INSERT INTO char_vote(account_id, season, char_id, votes, is_favorite, updated_at) "
            "VALUES(?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(account_id, season, char_id) DO UPDATE SET "
            "votes=excluded.votes, is_favorite=excluded.is_favorite, updated_at=excluded.updated_at",
            (int(account_id), int(season), int(char_id), new_v, new_fav, _now_ms()),
        )


def char_vote_totals(season: int | None = None) -> list[dict]:
    if season is not None:
        rows = get_conn().execute(
            "SELECT char_id, SUM(votes) AS total_votes FROM char_vote "
            "WHERE season=? GROUP BY char_id ORDER BY total_votes DESC, char_id ASC",
            (int(season),),
        ).fetchall()
    else:
        rows = get_conn().execute(
            "SELECT char_id, SUM(votes) AS total_votes FROM char_vote "
            "GROUP BY char_id ORDER BY total_votes DESC, char_id ASC"
        ).fetchall()
    return [dict(r) for r in rows]


def ensure_chat_state(account_id: int) -> dict:
    row = get_conn().execute("SELECT * FROM chat_state WHERE account_id=?", (int(account_id),)).fetchone()
    if row:
        return dict(row)
    with tx() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO chat_state(account_id, updated_at) VALUES(?, ?)",
            (int(account_id), _now_ms()),
        )
        return dict(conn.execute("SELECT * FROM chat_state WHERE account_id=?", (int(account_id),)).fetchone())


def update_chat_state(account_id: int, **fields) -> dict:
    ensure_chat_state(account_id)
    fields["updated_at"] = _now_ms()
    cols = ", ".join(f"{k}=?" for k in fields)
    vals = list(fields.values()) + [int(account_id)]
    with tx() as conn:
        conn.execute(f"UPDATE chat_state SET {cols} WHERE account_id=?", vals)
    return ensure_chat_state(account_id)


def append_chat_message(channel_type: int, channel_key: str, owner_index: int, user_id: str, portrait_costume_id: int, title_id: int, message: str, extra: dict | None = None) -> int:
    with tx() as conn:
        cur = conn.execute(
            "INSERT INTO chat_message_log(channel_type, channel_key, owner_index, user_id, portrait_costume_id, title_id, message, extra_json, created_at) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                int(channel_type),
                channel_key or "global",
                int(owner_index),
                user_id or "",
                int(portrait_costume_id),
                int(title_id),
                message or "",
                json.dumps(extra or {}, ensure_ascii=False),
                _now_ms(),
            ),
        )
        return int(cur.lastrowid)


def list_chat_messages(channel_type: int, channel_key: str, limit: int = 50) -> list[dict]:
    rows = get_conn().execute(
        "SELECT * FROM chat_message_log WHERE channel_type=? AND channel_key=? ORDER BY id DESC LIMIT ?",
        (int(channel_type), channel_key or "global", int(limit)),
    ).fetchall()
    return [dict(r) for r in reversed(rows)]
