# -*- coding: utf-8 -*-
"""账号、存档槽位、个人资料、新手引导与通用旗标仓储。"""
from __future__ import annotations

import json
import time

from store import get_conn
from store.uow import tx


def _now() -> int:
    return int(time.time() * 1000)


def _loads(raw: str | None, default):
    if not raw:
        return default
    try:
        return json.loads(raw)
    except Exception:
        return default


# ------------------------------------------------------------------ account / slots
def list_accounts() -> list[dict]:
    rows = get_conn().execute("SELECT * FROM account ORDER BY id").fetchall()
    return [dict(r) for r in rows]


def list_accounts_for_user(auth_user_id: int) -> list[dict]:
    rows = get_conn().execute(
        "SELECT * FROM account WHERE auth_user_id=? ORDER BY id",
        (int(auth_user_id),),
    ).fetchall()
    return [dict(r) for r in rows]


def set_account_owner(account_id: int, auth_user_id: int) -> None:
    with tx() as conn:
        conn.execute(
            "UPDATE account SET auth_user_id=? WHERE id=?",
            (int(auth_user_id), int(account_id)),
        )


def count_accounts() -> int:
    return int(get_conn().execute("SELECT COUNT(*) FROM account").fetchone()[0])


def get_account(owner_index: int) -> dict | None:
    row = get_conn().execute("SELECT * FROM account WHERE owner_index=?", (int(owner_index),)).fetchone()
    return dict(row) if row else None


def get_account_by_id(account_id: int) -> dict | None:
    row = get_conn().execute("SELECT * FROM account WHERE id=?", (int(account_id),)).fetchone()
    return dict(row) if row else None


def current_account_id() -> int:
    row = get_conn().execute("SELECT value FROM meta WHERE key='current_account'").fetchone()
    if row:
        aid = int(row["value"] or 0)
        if aid and get_account_by_id(aid) is not None:
            return aid
    row = get_conn().execute("SELECT id FROM account ORDER BY id LIMIT 1").fetchone()
    return int(row["id"]) if row else 0


def set_current_account(account_id: int) -> None:
    with tx() as conn:
        conn.execute(
            "INSERT INTO meta(key,value) VALUES('current_account',?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (str(int(account_id)),),
        )


def next_owner_index() -> int:
    row = get_conn().execute("SELECT COALESCE(MAX(owner_index), 32000000) AS m FROM account").fetchone()
    return max(int(row["m"] or 32000000), 32000000) + 1


def create_account(owner_index: int, user_id: str, user_key: str,
                   last_play_pack: int = 21, *,
                   slot_name: str = "主力存档",
                   slot_tag: str = "main",
                   is_protected: int = 1) -> dict:
    """登录兜底：若库里已有账号直接返回既有账号，防止协议路径隐式孵出第二个号。"""
    existing = list_accounts()
    if existing:
        acct = existing[0]
        if int(acct["owner_index"]) != int(owner_index):
            raise RuntimeError(
                f"当前已存在主账号 owner_index={acct['owner_index']}，拒绝通过登录隐式新建 owner_index={owner_index}"
            )
        return acct
    return create_slot(
        owner_index=owner_index,
        user_id=user_id,
        user_key=user_key,
        slot_name=slot_name,
        slot_tag=slot_tag,
        is_protected=is_protected,
        last_play_pack=last_play_pack,
    )


def create_slot(*, owner_index: int, user_id: str, user_key: str,
                slot_name: str, slot_tag: str = "fresh",
                is_protected: int = 0, last_play_pack: int = 21,
                auth_user_id: int = 0) -> dict:
    ts = _now()
    with tx() as conn:
        cur = conn.execute(
            """INSERT INTO account(
                owner_index, user_id, user_key, created_at, last_login,
                last_play_pack, position_json, schema_version,
                slot_name, slot_tag, is_protected, next_inven_index,
                field_char_control_deck_type, is_fresh, auth_user_id
            ) VALUES(?,?,?,?,?,?,'',2,?,?,?,552133984,2,1,?)""",
            (
                int(owner_index), str(user_id), str(user_key), ts, ts,
                int(last_play_pack), str(slot_name), str(slot_tag), int(bool(is_protected)),
                int(auth_user_id),
            ),
        )
        aid = int(cur.lastrowid)
        conn.execute(
            "INSERT OR IGNORE INTO account_profile(account_id, updated_at) VALUES(?,?)",
            (aid, ts),
        )
    return get_account_by_id(aid)


def update_slot(account_id: int, *,
                slot_name: str | None = None,
                slot_tag: str | None = None,
                is_protected: int | None = None) -> dict | None:
    sets: list[str] = []
    vals: list = []
    if slot_name is not None:
        sets.append("slot_name=?")
        vals.append(str(slot_name))
    if slot_tag is not None:
        sets.append("slot_tag=?")
        vals.append(str(slot_tag))
    if is_protected is not None:
        sets.append("is_protected=?")
        vals.append(int(bool(is_protected)))
    if sets:
        vals.append(int(account_id))
        with tx() as conn:
            conn.execute(f"UPDATE account SET {', '.join(sets)} WHERE id=?", tuple(vals))
    return get_account_by_id(account_id)


def touch_login(account_id: int) -> None:
    with tx() as conn:
        conn.execute("UPDATE account SET last_login=? WHERE id=?", (_now(), int(account_id)))


def set_last_play_pack(account_id: int, pack_id: int) -> None:
    with tx() as conn:
        conn.execute("UPDATE account SET last_play_pack=? WHERE id=?", (int(pack_id), int(account_id)))


def set_user_id(account_id: int, user_id: str) -> None:
    with tx() as conn:
        conn.execute("UPDATE account SET user_id=? WHERE id=?", (str(user_id), int(account_id)))


def set_position(account_id: int, position_json: str) -> None:
    with tx() as conn:
        conn.execute("UPDATE account SET position_json=? WHERE id=?", (str(position_json), int(account_id)))


def set_control_deck_type(account_id: int, deck_type: int) -> None:
    with tx() as conn:
        conn.execute(
            "UPDATE account SET field_char_control_deck_type=? WHERE id=?",
            (int(deck_type), int(account_id)),
        )


def set_is_fresh(account_id: int, is_fresh: bool) -> None:
    with tx() as conn:
        conn.execute(
            "UPDATE account SET is_fresh=? WHERE id=?",
            (1 if is_fresh else 0, int(account_id)),
        )


def next_inven_index(account_id: int) -> int:
    with tx() as conn:
        row = conn.execute("SELECT next_inven_index FROM account WHERE id=?", (int(account_id),)).fetchone()
        n = int((row["next_inven_index"] if row else 0) or 552133984)
        conn.execute("UPDATE account SET next_inven_index=? WHERE id=?", (n + 1, int(account_id)))
        return n


def reset_account_row(account_id: int, last_play_pack: int = 21) -> None:
    with tx() as conn:
        conn.execute(
            """UPDATE account SET
                last_play_pack=?, position_json='', schema_version=2,
                next_inven_index=552133984, field_char_control_deck_type=2, is_fresh=1
            WHERE id=?""",
            (int(last_play_pack), int(account_id)),
        )


_ACCOUNT_CHILD_TABLES = (
    "account_profile", "account_tutorial", "user_flag", "reward_log",
    "player_item", "player_equip", "player_char", "player_costume",
    "player_deck", "player_deck_costume_setting", "player_preset",
    "pack_state", "quest", "pack_field_object", "map_active", "pack_progress",
    "player_mail", "player_mission", "player_shop_purchase", "battle_state", "section",
)

_MULTIPLAYER_ACCOUNT_TABLES = (
    "supporter_slot",
    "guild_member",
    "guild_join_request",
    "guild_supporter",
    "guild_raid_play_log",
    "pvp_user",
    "pvp_history",
    "colosseum_user",
    "colosseum_history",
    "char_vote",
    "chat_state",
)


def _existing_tables(conn) -> set[str]:
    return {
        str(r[0])
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }


def clear_multiplayer_data_in_conn(conn, account_id: int, *, include_token_map: bool = False) -> None:
    aid = int(account_id)
    tbls = _existing_tables(conn)
    if "friend_relation" in tbls:
        conn.execute(
            "DELETE FROM friend_relation WHERE owner_account_id=? OR target_account_id=?",
            (aid, aid),
        )
    if include_token_map and "account_token_map" in tbls:
        conn.execute("DELETE FROM account_token_map WHERE account_id=?", (aid,))
    for tbl in _MULTIPLAYER_ACCOUNT_TABLES:
        if tbl in tbls:
            conn.execute(f"DELETE FROM {tbl} WHERE account_id=?", (aid,))


def clear_account_data_in_conn(conn, account_id: int) -> None:
    aid = int(account_id)
    for tbl in _ACCOUNT_CHILD_TABLES:
        conn.execute(f"DELETE FROM {tbl} WHERE account_id=?", (aid,))


def clear_account_data(account_id: int) -> None:
    with tx() as conn:
        clear_account_data_in_conn(conn, account_id)


def delete_account(account_id: int) -> None:
    aid = int(account_id)
    with tx() as conn:
        tbls = _existing_tables(conn)
        if "auth_user" in tbls:
            bound = conn.execute(
                "SELECT username FROM auth_user WHERE account_id=?", (aid,)
            ).fetchone()
            if bound is not None:
                raise ValueError(f"存档 {aid} 正被注册用户 {bound['username']} 绑定使用，禁止直接删除")
        clear_multiplayer_data_in_conn(conn, aid, include_token_map=True)
        clear_account_data_in_conn(conn, aid)
        conn.execute("DELETE FROM account WHERE id=?", (aid,))


def clone_account_data(src_account_id: int, dst_account_id: int, *,
                       dst_owner_index: int, dst_user_id: str) -> None:
    """在单事务内把 src 槽位的全套核心与边缘表无损复制到 dst 槽位。"""
    src = int(src_account_id)
    dst = int(dst_account_id)
    with tx() as conn:
        src_row = conn.execute("SELECT * FROM account WHERE id=?", (src,)).fetchone()
        if src_row is None:
            raise ValueError(f"源存档不存在: {src}")
        clear_account_data_in_conn(conn, dst)
        conn.execute(
            """UPDATE account SET
                last_play_pack=?, position_json=?, schema_version=?,
                next_inven_index=?, field_char_control_deck_type=?, is_fresh=?
            WHERE id=?""",
            (
                int(src_row["last_play_pack"]),
                str(src_row["position_json"] or ""),
                int(src_row["schema_version"] or 2),
                int(src_row["next_inven_index"] or 552133984),
                2 if src_row["field_char_control_deck_type"] is None else int(src_row["field_char_control_deck_type"]),
                int(src_row["is_fresh"]),
                dst,
            ),
        )

        for tbl in _ACCOUNT_CHILD_TABLES:
            rows = conn.execute(f"SELECT * FROM {tbl} WHERE account_id=?", (src,)).fetchall()
            if not rows:
                continue
            cols = [k for k in rows[0].keys() if not (tbl == "player_item" and k == "id")]
            placeholders = ",".join("?" for _ in cols)
            col_sql = ",".join(cols)
            for r in rows:
                d = dict(r)
                d["account_id"] = dst
                if tbl == "account_profile":
                    ec = _loads(d.get("extra_contents_json"), {})
                    if isinstance(ec, dict) and isinstance(ec.get("RoomInfo"), dict):
                        ec["RoomInfo"]["OwnerIndex"] = int(dst_owner_index)
                        ec["RoomInfo"]["UserId"] = str(dst_user_id)
                        d["extra_contents_json"] = json.dumps(ec, ensure_ascii=False)
                elif tbl == "section" and d.get("name") == "UserContentsInfo":
                    try:
                        uci = json.loads(d["payload"])
                        uci["OwnerIndex"] = int(dst_owner_index)
                        uci["UserId"] = str(dst_user_id)
                        if isinstance(uci.get("RoomInfo"), dict):
                            uci["RoomInfo"]["OwnerIndex"] = int(dst_owner_index)
                            uci["RoomInfo"]["UserId"] = str(dst_user_id)
                        d["payload"] = json.dumps(uci, ensure_ascii=False)
                    except Exception:
                        pass
                conn.execute(
                    f"INSERT INTO {tbl}({col_sql}) VALUES({placeholders})",
                    tuple(d[c] for c in cols),
                )


# ------------------------------------------------------------------ account_profile
def get_profile(account_id: int) -> dict:
    row = get_conn().execute(
        "SELECT * FROM account_profile WHERE account_id=?", (int(account_id),)
    ).fetchone()
    if row is None:
        return {
            "account_id": int(account_id),
            "gold": 0, "free_jewelry": 0, "jewelry": 0, "catalyst": 0, "mileage": 0,
            "exp": 0, "level_reward": 1, "newbie_pass_step": 1,
            "preset_slot": 5, "guild_raid_preset_slot": 5,
            "portrait_costume_id": 0, "portrait_costume_design_id": 0,
            "title_id": 0, "greeting": "",
            "total_battle_power": 0, "highest_total_battle_power": 0,
            "is_all_private": False, "privacy_options": [], "sort_ids": [],
            "master_title_name": "", "master_title_month": 0, "master_title_day": 0,
            "extra_user": {}, "extra_contents": {}, "updated_at": 0,
        }
    d = dict(row)
    d["is_all_private"] = bool(d.get("is_all_private"))
    d["privacy_options"] = _loads(d.pop("privacy_options_json", "[]"), [])
    d["sort_ids"] = _loads(d.pop("sort_ids_json", "[]"), [])
    d["extra_user"] = _loads(d.pop("extra_user_json", "{}"), {})
    d["extra_contents"] = _loads(d.pop("extra_contents_json", "{}"), {})
    return d


def upsert_profile(account_id: int, profile: dict) -> dict:
    ts = _now()
    aid = int(account_id)
    with tx() as conn:
        conn.execute(
            """INSERT INTO account_profile(
                account_id, gold, free_jewelry, jewelry, catalyst, mileage, exp,
                level_reward, newbie_pass_step, preset_slot, guild_raid_preset_slot,
                portrait_costume_id, portrait_costume_design_id, title_id, greeting,
                total_battle_power, highest_total_battle_power, is_all_private,
                privacy_options_json, sort_ids_json,
                master_title_name, master_title_month, master_title_day,
                extra_user_json, extra_contents_json, updated_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(account_id) DO UPDATE SET
                gold=excluded.gold, free_jewelry=excluded.free_jewelry, jewelry=excluded.jewelry,
                catalyst=excluded.catalyst, mileage=excluded.mileage, exp=excluded.exp,
                level_reward=excluded.level_reward, newbie_pass_step=excluded.newbie_pass_step,
                preset_slot=excluded.preset_slot, guild_raid_preset_slot=excluded.guild_raid_preset_slot,
                portrait_costume_id=excluded.portrait_costume_id,
                portrait_costume_design_id=excluded.portrait_costume_design_id,
                title_id=excluded.title_id, greeting=excluded.greeting,
                total_battle_power=excluded.total_battle_power,
                highest_total_battle_power=excluded.highest_total_battle_power,
                is_all_private=excluded.is_all_private,
                privacy_options_json=excluded.privacy_options_json,
                sort_ids_json=excluded.sort_ids_json,
                master_title_name=excluded.master_title_name,
                master_title_month=excluded.master_title_month,
                master_title_day=excluded.master_title_day,
                extra_user_json=excluded.extra_user_json,
                extra_contents_json=excluded.extra_contents_json,
                updated_at=excluded.updated_at""",
            (
                aid,
                int(profile.get("gold") or 0),
                int(profile.get("free_jewelry") or 0),
                int(profile.get("jewelry") or 0),
                int(profile.get("catalyst") or 0),
                int(profile.get("mileage") or 0),
                int(profile.get("exp") or 0),
                int(profile.get("level_reward") or 1),
                int(profile.get("newbie_pass_step") or 1),
                int(profile.get("preset_slot") or 5),
                int(profile.get("guild_raid_preset_slot") or 5),
                int(profile.get("portrait_costume_id") or 0),
                int(profile.get("portrait_costume_design_id") or 0),
                int(profile.get("title_id") or 0),
                str(profile.get("greeting") or ""),
                int(profile.get("total_battle_power") or 0),
                int(profile.get("highest_total_battle_power") or 0),
                1 if profile.get("is_all_private") else 0,
                json.dumps([int(x) for x in (profile.get("privacy_options") or [])]),
                json.dumps([int(x) for x in (profile.get("sort_ids") or [])]),
                str(profile.get("master_title_name") or ""),
                int(profile.get("master_title_month") or 0),
                int(profile.get("master_title_day") or 0),
                json.dumps(profile.get("extra_user") or {}, ensure_ascii=False),
                json.dumps(profile.get("extra_contents") or {}, ensure_ascii=False),
                ts,
            ),
        )
    return get_profile(aid)


# ------------------------------------------------------------------ tutorials
def list_tutorials(account_id: int) -> list[int]:
    rows = get_conn().execute(
        "SELECT tutorial_id FROM account_tutorial WHERE account_id=? ORDER BY tutorial_id",
        (int(account_id),),
    ).fetchall()
    return [int(r["tutorial_id"]) for r in rows]


def add_tutorial(account_id: int, tutorial_id: int) -> list[int]:
    tid = int(tutorial_id)
    if tid:
        with tx() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO account_tutorial(account_id, tutorial_id, cleared_at) VALUES(?,?,?)",
                (int(account_id), tid, _now()),
            )
    return list_tutorials(account_id)


# ------------------------------------------------------------------ user_flag
def get_flag(account_id: int, key: str, default: str | None = None) -> str | None:
    row = get_conn().execute(
        "SELECT value FROM user_flag WHERE account_id=? AND key=?",
        (int(account_id), str(key)),
    ).fetchone()
    return row["value"] if row else default


def set_flag(account_id: int, key: str, value: str = "1") -> None:
    with tx() as conn:
        conn.execute(
            "INSERT INTO user_flag(account_id,key,value,updated_at) VALUES(?,?,?,?) "
            "ON CONFLICT(account_id,key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at",
            (int(account_id), str(key), str(value), _now()),
        )
