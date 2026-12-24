# -*- coding: utf-8 -*-
"""邮件、日常/周常任务与战斗状态仓储。"""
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


# ------------------------------------------------------------------ player_mail
def _row_to_mail(r) -> dict:
    extra = _loads(r["extra_json"], {})
    d = {
        "InvenIndex": int(r["inven_index"]),
        "Type": int(r["mail_type"]),
        "MailId": int(r["mail_id"]),
        "SenderText": str(r["sender_text"] or ""),
        "TitleText": str(r["title_text"] or ""),
        "MessageText": str(r["message_text"] or ""),
        "RewardExpireTime": int(r["reward_expire_time"] or 0),
        "ItemType": _loads(r["item_types_json"], []),
        "ItemId": _loads(r["item_ids_json"], []),
        "ItemCount": _loads(r["item_counts_json"], []),
        "IsOpen": bool(r["is_open"]),
        "OpenTime": int(r["open_time"] or 0),
        "CreateTime": int(r["create_time"] or 0),
        "HistoryDeleteTime": int(r["history_delete_time"] or 0),
        "IsCash": bool(r["is_cash"]),
    }
    d.update(extra)
    return d


def list_active_mails(account_id: int, now_ts: int) -> list[dict]:
    rows = get_conn().execute(
        """SELECT * FROM player_mail
        WHERE account_id=? AND is_open=0
          AND (CAST(reward_expire_time AS INTEGER)=0 OR CAST(reward_expire_time AS INTEGER)>?)
        ORDER BY inven_index DESC""",
        (int(account_id), int(now_ts)),
    ).fetchall()
    return [_row_to_mail(r) for r in rows]


def list_history_mails(account_id: int) -> list[dict]:
    rows = get_conn().execute(
        "SELECT * FROM player_mail WHERE account_id=? AND is_open=1 ORDER BY inven_index DESC",
        (int(account_id),),
    ).fetchall()
    return [_row_to_mail(r) for r in rows]


def list_all_mails(account_id: int) -> list[dict]:
    rows = get_conn().execute(
        "SELECT * FROM player_mail WHERE account_id=? ORDER BY inven_index DESC",
        (int(account_id),),
    ).fetchall()
    return [_row_to_mail(r) for r in rows]


def update_mail_items(
    account_id: int,
    inven_index: int,
    item_types: list[int],
    item_ids: list[int],
    item_counts: list[int],
) -> None:
    with tx() as conn:
        conn.execute(
            """UPDATE player_mail
            SET item_types_json=?, item_ids_json=?, item_counts_json=?
            WHERE account_id=? AND inven_index=?""",
            (
                json.dumps([int(x) for x in item_types]),
                json.dumps([int(x) for x in item_ids]),
                json.dumps([int(x) for x in item_counts]),
                int(account_id),
                int(inven_index),
            ),
        )


def delete_mails(account_id: int, inven_indices: list[int]) -> None:
    clean_ids = [int(x) for x in (inven_indices or [])]
    if not clean_ids:
        return
    with tx() as conn:
        for idx in clean_ids:
            conn.execute(
                "DELETE FROM player_mail WHERE account_id=? AND inven_index=?",
                (int(account_id), idx),
            )


def insert_mail(account_id: int, mail: dict) -> dict:
    excl = {
        "InvenIndex", "Type", "MailId", "SenderText", "TitleText", "MessageText",
        "RewardExpireTime", "ItemType", "ItemId", "ItemCount", "IsOpen", "OpenTime",
        "CreateTime", "HistoryDeleteTime", "IsCash",
    }
    extra = {k: v for k, v in mail.items() if k not in excl}
    with tx() as conn:
        conn.execute(
            """INSERT OR REPLACE INTO player_mail(
                account_id, inven_index, mail_type, mail_id, sender_text, title_text,
                message_text, reward_expire_time, item_types_json, item_ids_json,
                item_counts_json, is_open, open_time, create_time, history_delete_time,
                is_cash, extra_json
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                int(account_id),
                int(mail["InvenIndex"]),
                int(mail.get("Type") or 2),
                int(mail.get("MailId") or 0),
                str(mail.get("SenderText") or ""),
                str(mail.get("TitleText") or ""),
                str(mail.get("MessageText") or ""),
                str(int(mail.get("RewardExpireTime") or 0)),
                json.dumps([int(x) for x in (mail.get("ItemType") or [])]),
                json.dumps([int(x) for x in (mail.get("ItemId") or [])]),
                json.dumps([int(x) for x in (mail.get("ItemCount") or [])]),
                1 if mail.get("IsOpen") else 0,
                int(mail.get("OpenTime") or 0),
                int(mail.get("CreateTime") or 0),
                str(int(mail.get("HistoryDeleteTime") or 0)),
                1 if mail.get("IsCash") else 0,
                json.dumps(extra, ensure_ascii=False) if extra else "{}",
            ),
        )
    return dict(mail)


def mark_mails_opened(account_id: int, inven_indices: list[int], open_time: int, history_delete_time: int) -> None:
    if not inven_indices:
        return
    with tx() as conn:
        for idx in inven_indices:
            conn.execute(
                """UPDATE player_mail
                SET is_open=1, open_time=?, history_delete_time=?
                WHERE account_id=? AND inven_index=?""",
                (int(open_time), str(int(history_delete_time)), int(account_id), int(idx)),
            )


# ------------------------------------------------------------------ player_mission
def list_missions(account_id: int) -> list[dict]:
    rows = get_conn().execute(
        "SELECT * FROM player_mission WHERE account_id=? ORDER BY group_id, mission_id",
        (int(account_id),),
    ).fetchall()
    out: list[dict] = []
    for r in rows:
        extra = _loads(r["extra_json"], {})
        d = {
            "GroupId": int(r["group_id"]),
            "Id": int(r["mission_id"]),
            "GroupType": int(r["group_type"]),
            "Value": int(r["value"]),
            "IsComplete": bool(r["is_complete"]),
        }
        d.update(extra)
        out.append(d)
    return out


def upsert_mission(account_id: int, group_id: int, mission_id: int, value: int,
                   group_type: int = 0, event_id: int = 0) -> None:
    aid, gid, mid, val, gt = int(account_id), int(group_id), int(mission_id), int(value), int(group_type)
    eid = int(event_id or 0)
    with tx() as conn:
        existing = conn.execute(
            "SELECT extra_json FROM player_mission WHERE account_id=? AND group_id=? AND mission_id=?",
            (aid, gid, mid),
        ).fetchone()
        extra = _loads(existing["extra_json"], {}) if existing is not None else {}
        if eid > 0:
            extra["EventId"] = eid
        extra_str = json.dumps(extra, ensure_ascii=False) if extra else "{}"
        conn.execute(
            """INSERT INTO player_mission(
                account_id, group_id, mission_id, group_type, value, is_complete, extra_json, updated_at
            ) VALUES(?,?,?,?,?,0,?,?)
            ON CONFLICT(account_id, group_id, mission_id) DO UPDATE SET
                value=MAX(player_mission.value, excluded.value),
                group_type=CASE WHEN excluded.group_type>0 THEN excluded.group_type ELSE player_mission.group_type END,
                extra_json=CASE WHEN ? > 0 THEN excluded.extra_json ELSE player_mission.extra_json END,
                updated_at=excluded.updated_at""",
            (aid, gid, mid, gt, val, extra_str, _now(), eid),
        )


def mark_mission_complete(account_id: int, group_id: int, mission_id: int,
                          group_type: int = 0, event_id: int = 0) -> None:
    aid, gid, mid, gt = int(account_id), int(group_id), int(mission_id), int(group_type)
    eid = int(event_id or 0)
    with tx() as conn:
        existing = conn.execute(
            "SELECT extra_json FROM player_mission WHERE account_id=? AND group_id=? AND mission_id=?",
            (aid, gid, mid),
        ).fetchone()
        extra = _loads(existing["extra_json"], {}) if existing is not None else {}
        if eid > 0:
            extra["EventId"] = eid
        extra_str = json.dumps(extra, ensure_ascii=False) if extra else "{}"
        conn.execute(
            """INSERT INTO player_mission(
                account_id, group_id, mission_id, group_type, value, is_complete, extra_json, updated_at
            ) VALUES(?,?,?,?,1,1,?,?)
            ON CONFLICT(account_id, group_id, mission_id) DO UPDATE SET
                is_complete=1,
                group_type=CASE WHEN excluded.group_type>0 THEN excluded.group_type ELSE player_mission.group_type END,
                extra_json=CASE WHEN ? > 0 THEN excluded.extra_json ELSE player_mission.extra_json END,
                updated_at=excluded.updated_at""",
            (aid, gid, mid, gt, extra_str, _now(), eid),
        )


def reset_periodic_missions(account_id: int, group_types: tuple[int, ...]) -> int:
    if not group_types:
        return 0
    placeholders = ",".join("?" for _ in group_types)
    with tx() as conn:
        cur = conn.execute(
            f"UPDATE player_mission SET value=0, is_complete=0, updated_at=? "
            f"WHERE account_id=? AND group_type IN ({placeholders})",
            (_now(), int(account_id), *[int(g) for g in group_types]),
        )
        return int(cur.rowcount or 0)


def reset_mission_groups(account_id: int, group_ids: list[int] | tuple[int, ...]) -> int:
    clean = sorted({int(g) for g in (group_ids or []) if int(g or 0) > 0})
    if not clean:
        return 0
    placeholders = ",".join("?" for _ in clean)
    with tx() as conn:
        cur = conn.execute(
            f"UPDATE player_mission SET value=0, is_complete=0, updated_at=? "
            f"WHERE account_id=? AND group_id IN ({placeholders})",
            (_now(), int(account_id), *clean),
        )
        return int(cur.rowcount or 0)


def list_claimed_section_rewards(account_id: int, group_type: int, period_tag: str) -> list[int]:
    kind = f"mission_section:{int(group_type)}:{period_tag}"
    rows = get_conn().execute(
        "SELECT ref_id FROM reward_log WHERE account_id=? AND kind=? ORDER BY ref_id",
        (int(account_id), kind),
    ).fetchall()
    return [int(r["ref_id"]) for r in rows]


# ------------------------------------------------------------------ battle_state
def get_battle(account_id: int) -> dict | None:
    row = get_conn().execute(
        "SELECT * FROM battle_state WHERE account_id=? ORDER BY battle_id DESC LIMIT 1",
        (int(account_id),),
    ).fetchone()
    if row is None:
        return None
    d = dict(row)
    d["payload"] = _loads(d.get("payload"), {})
    return d


def save_battle(account_id: int, battle_id: int, phase: int, payload: dict) -> None:
    with tx() as conn:
        conn.execute(
            "INSERT INTO battle_state(account_id, battle_id, phase, payload) VALUES(?,?,?,?) "
            "ON CONFLICT(account_id, battle_id) DO UPDATE SET phase=excluded.phase, payload=excluded.payload",
            (int(account_id), int(battle_id), int(phase), json.dumps(payload, ensure_ascii=False)),
        )
