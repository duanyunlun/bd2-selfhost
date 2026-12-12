# -*- coding: utf-8 -*-
"""角色、服装、编队与预设仓储。"""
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


# ------------------------------------------------------------------ player_char
def _row_to_char(r) -> dict:
    extra = _loads(r["extra_json"], {})
    d = {
        "InvenIndex": int(r["inven_index"]),
        "Id": int(r["char_id"]),
        "Hp": int(r["hp"]),
        "Level": int(r["level"]),
        "Exp": int(r["exp"]),
        "UseCostume": int(r["use_costume_inven"]),
        "TalentLevel": int(r["talent_level"]),
        "SolidarityReward": int(r["solidarity_reward"]),
        "ConnectPotentialCostume": int(r["connect_potential_costume"]),
        "ExpiryTime": int(r["expiry_time"] or 0),
    }
    if not d["Exp"]:
        d.pop("Exp", None)
    d.update(extra)
    return d


def list_chars(account_id: int) -> list[dict]:
    rows = get_conn().execute(
        "SELECT * FROM player_char WHERE account_id=? ORDER BY inven_index",
        (int(account_id),),
    ).fetchall()
    return [_row_to_char(r) for r in rows]


def get_char(account_id: int, inven_index: int) -> dict | None:
    row = get_conn().execute(
        "SELECT * FROM player_char WHERE account_id=? AND inven_index=?",
        (int(account_id), int(inven_index)),
    ).fetchone()
    return _row_to_char(row) if row else None


def upsert_char(account_id: int, ch: dict) -> dict:
    inven = int(ch.get("InvenIndex") or 0)
    if not inven:
        raise ValueError("Char InvenIndex 不能为空")
    excl = {
        "InvenIndex", "Id", "Hp", "Level", "Exp", "UseCostume",
        "TalentLevel", "SolidarityReward", "ConnectPotentialCostume", "ExpiryTime",
    }
    extra = {k: v for k, v in ch.items() if k not in excl}
    with tx() as conn:
        conn.execute(
            """INSERT INTO player_char(
                account_id, inven_index, char_id, hp, level, exp, use_costume_inven,
                talent_level, solidarity_reward, connect_potential_costume, expiry_time,
                extra_json, updated_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(account_id, inven_index) DO UPDATE SET
                char_id=excluded.char_id, hp=excluded.hp, level=excluded.level,
                exp=excluded.exp, use_costume_inven=excluded.use_costume_inven,
                talent_level=excluded.talent_level, solidarity_reward=excluded.solidarity_reward,
                connect_potential_costume=excluded.connect_potential_costume,
                expiry_time=excluded.expiry_time, extra_json=excluded.extra_json,
                updated_at=excluded.updated_at""",
            (
                int(account_id), inven, int(ch.get("Id") or 0), int(ch.get("Hp") or 100),
                int(ch.get("Level") or 1), int(ch.get("Exp") or 0),
                int(ch.get("UseCostume") or 0), int(ch.get("TalentLevel") or 1),
                int(ch.get("SolidarityReward") or 1), int(ch.get("ConnectPotentialCostume") or 0),
                str(int(ch.get("ExpiryTime") or 0)),
                json.dumps(extra, ensure_ascii=False) if extra else "{}",
                _now(),
            ),
        )
    return get_char(account_id, inven)


def update_char_fields(account_id: int, inven_index: int, *,
                       hp: int | None = None,
                       level: int | None = None,
                       use_costume: int | None = None) -> bool:
    sets: list[str] = ["updated_at=?"]
    vals: list = [_now()]
    if hp is not None:
        sets.append("hp=?")
        vals.append(max(0, int(hp)))
    if level is not None:
        sets.append("level=?")
        vals.append(max(1, int(level)))
    if use_costume is not None:
        sets.append("use_costume_inven=?")
        vals.append(int(use_costume))
    vals.extend([int(account_id), int(inven_index)])
    with tx() as conn:
        cur = conn.execute(
            f"UPDATE player_char SET {', '.join(sets)} WHERE account_id=? AND inven_index=?",
            tuple(vals),
        )
        return cur.rowcount > 0


def delete_char(account_id: int, inven_index: int) -> bool:
    with tx() as conn:
        cur = conn.execute(
            "DELETE FROM player_char WHERE account_id=? AND inven_index=?",
            (int(account_id), int(inven_index)),
        )
        return cur.rowcount > 0


# ------------------------------------------------------------------ player_costume
def _row_to_costume(r) -> dict:
    extra = _loads(r["extra_json"], {})
    d = {
        "InvenIndex": int(r["inven_index"]),
        "Id": int(r["costume_id"]),
        "Level": int(r["level"]),
        "UseChar": int(r["use_char_inven"]),
    }
    if int(r["design_id"] or 0):
        d["DesignId"] = int(r["design_id"])
    if int(r["time_value"] or 0):
        d["TimeValue"] = int(r["time_value"])
    d.update(extra)
    return d


def _load_legacy_burst_map(account_id: int) -> dict:
    try:
        row = get_conn().execute(
            "SELECT payload FROM section WHERE account_id=? AND name=?",
            (int(account_id), "qol:costume_burst"),
        ).fetchone()
    except Exception:
        return {}
    if not row:
        return {}
    data = _loads(row["payload"], {})
    return data if isinstance(data, dict) else {}


def _apply_burst_level(costume: dict, legacy_burst: dict) -> dict:
    import gamedata

    cid = int(costume.get("Id") or 0)
    rows = gamedata.costume_burst_rows(cid) if cid > 0 else []
    max_lv = max((int(r.get("Id") or 0) for r in rows), default=0)
    lv = max(int(costume.get("BurstLevel") or 0), int(legacy_burst.get(str(cid)) or 0))
    if max_lv > 0 and lv > 0:
        costume["BurstLevel"] = min(max_lv, lv)
    else:
        costume.pop("BurstLevel", None)
    return costume


def list_costumes(account_id: int) -> list[dict]:
    rows = get_conn().execute(
        "SELECT * FROM player_costume WHERE account_id=? ORDER BY inven_index",
        (int(account_id),),
    ).fetchall()
    legacy_burst = _load_legacy_burst_map(account_id)
    return [_apply_burst_level(_row_to_costume(r), legacy_burst) for r in rows]


def get_costume(account_id: int, inven_index: int) -> dict | None:
    row = get_conn().execute(
        "SELECT * FROM player_costume WHERE account_id=? AND inven_index=?",
        (int(account_id), int(inven_index)),
    ).fetchone()
    if not row:
        return None
    return _apply_burst_level(_row_to_costume(row), _load_legacy_burst_map(account_id))


def upsert_costume(account_id: int, co: dict) -> dict:
    inven = int(co.get("InvenIndex") or 0)
    if not inven:
        raise ValueError("Costume InvenIndex 不能为空")
    excl = {"InvenIndex", "Id", "Level", "UseChar", "DesignId", "TimeValue"}
    extra = {k: v for k, v in co.items() if k not in excl}
    with tx() as conn:
        conn.execute(
            """INSERT INTO player_costume(
                account_id, inven_index, costume_id, level, use_char_inven,
                design_id, time_value, extra_json, updated_at
            ) VALUES(?,?,?,?,?,?,?,?,?)
            ON CONFLICT(account_id, inven_index) DO UPDATE SET
                costume_id=excluded.costume_id, level=excluded.level,
                use_char_inven=excluded.use_char_inven, design_id=excluded.design_id,
                time_value=excluded.time_value, extra_json=excluded.extra_json,
                updated_at=excluded.updated_at""",
            (
                int(account_id), inven, int(co.get("Id") or 0), int(co.get("Level") or 0),
                int(co.get("UseChar") or 0), int(co.get("DesignId") or 0),
                int(co.get("TimeValue") or 0),
                json.dumps(extra, ensure_ascii=False) if extra else "{}",
                _now(),
            ),
        )
    return get_costume(account_id, inven)


def update_costume_fields(account_id: int, inven_index: int, *,
                          level: int | None = None,
                          use_char: int | None = None,
                          design_id: int | None = None) -> bool:
    sets: list[str] = ["updated_at=?"]
    vals: list = [_now()]
    if level is not None:
        sets.append("level=?")
        vals.append(max(0, int(level)))
    if use_char is not None:
        sets.append("use_char_inven=?")
        vals.append(int(use_char))
    if design_id is not None:
        sets.append("design_id=?")
        vals.append(max(0, int(design_id)))
    vals.extend([int(account_id), int(inven_index)])
    with tx() as conn:
        cur = conn.execute(
            f"UPDATE player_costume SET {', '.join(sets)} WHERE account_id=? AND inven_index=?",
            tuple(vals),
        )
        return cur.rowcount > 0


# ------------------------------------------------------------------ player_deck
def list_deck(account_id: int, deck_kind: str) -> list[dict]:
    rows = get_conn().execute(
        "SELECT * FROM player_deck WHERE account_id=? AND deck_kind=? ORDER BY sequence",
        (int(account_id), str(deck_kind)),
    ).fetchall()
    out: list[dict] = []
    for r in rows:
        extra = _loads(r["extra_json"], {})
        d = {
            "CharInvenIndex": int(r["char_inven_index"]),
            "Position": int(r["position"] or 0),
            "Sequence": int(r["sequence"]),
        }
        d.update(extra)
        out.append(d)
    return out


def replace_deck(account_id: int, deck_kind: str, rows: list[dict]) -> None:
    aid = int(account_id)
    kind = str(deck_kind)
    excl = {"Sequence", "CharInvenIndex", "Position"}
    with tx() as conn:
        conn.execute("DELETE FROM player_deck WHERE account_id=? AND deck_kind=?", (aid, kind))
        for i, row in enumerate(rows, 1):
            cinv = int(row.get("CharInvenIndex") or 0)
            if not cinv:
                continue
            seq = int(row.get("Sequence") or i)
            pos = str(int(row.get("Position") if row.get("Position") is not None else 0))
            extra = {k: v for k, v in row.items() if k not in excl}
            conn.execute(
                """INSERT OR REPLACE INTO player_deck(
                    account_id, deck_kind, sequence, char_inven_index, position, extra_json
                ) VALUES(?,?,?,?,?,?)""",
                (aid, kind, seq, cinv, pos, json.dumps(extra, ensure_ascii=False) if extra else "{}"),
            )


# ------------------------------------------------------------------ deck_costume_setting
def list_deck_costume_settings(account_id: int) -> list[dict]:
    rows = get_conn().execute(
        "SELECT payload_json FROM player_deck_costume_setting WHERE account_id=? ORDER BY char_inven_index, battle_mode, monster_id",
        (int(account_id),),
    ).fetchall()
    return [_loads(r["payload_json"], {}) for r in rows]


def upsert_deck_costume_setting(account_id: int, info: dict) -> None:
    cinv = int(info.get("CharInvenIndex") or 0)
    if not cinv:
        return
    with tx() as conn:
        conn.execute(
            """INSERT INTO player_deck_costume_setting(
                account_id, char_inven_index, battle_mode, monster_id, payload_json, updated_at
            ) VALUES(?,?,?,?,?,?)
            ON CONFLICT(account_id, char_inven_index, battle_mode, monster_id) DO UPDATE SET
                payload_json=excluded.payload_json, updated_at=excluded.updated_at""",
            (
                int(account_id), cinv, int(info.get("BattleMode") or 0),
                int(info.get("MonsterId") or 0), json.dumps(info, ensure_ascii=False), _now(),
            ),
        )


# ------------------------------------------------------------------ presets
def list_presets(account_id: int) -> list[dict]:
    rows = get_conn().execute(
        "SELECT * FROM player_preset WHERE account_id=? ORDER BY slot",
        (int(account_id),),
    ).fetchall()
    out: list[dict] = []
    for r in rows:
        extra = _loads(r["extra_json"], {})
        d = {
            "Slot": int(r["slot"]),
            "PresetName": str(r["name"] or ""),
            "PresetResourceId": int(r["resource_id"] or 0),
            "PresetResourceColor": int(r["resource_color"] or 0),
            "DeckInfo": _loads(r["deck_json"], []),
        }
        d.update(extra)
        out.append(d)
    return out


def get_preset(account_id: int, slot: int) -> dict | None:
    row = get_conn().execute(
        "SELECT * FROM player_preset WHERE account_id=? AND slot=?",
        (int(account_id), int(slot)),
    ).fetchone()
    if row is None:
        return None
    extra = _loads(row["extra_json"], {})
    d = {
        "Slot": int(row["slot"]),
        "PresetName": str(row["name"] or ""),
        "PresetResourceId": int(row["resource_id"] or 0),
        "PresetResourceColor": int(row["resource_color"] or 0),
        "DeckInfo": _loads(row["deck_json"], []),
    }
    d.update(extra)
    return d


def upsert_preset(account_id: int, info: dict) -> None:
    sl = int(info.get("Slot") or 0)
    excl = {"Slot", "PresetName", "PresetResourceId", "PresetResourceColor", "DeckInfo"}
    extra = {k: v for k, v in info.items() if k not in excl}
    with tx() as conn:
        conn.execute(
            """INSERT INTO player_preset(
                account_id, slot, name, resource_id, resource_color, deck_json, extra_json, updated_at
            ) VALUES(?,?,?,?,?,?,?,?)
            ON CONFLICT(account_id, slot) DO UPDATE SET
                name=excluded.name, resource_id=excluded.resource_id,
                resource_color=excluded.resource_color, deck_json=excluded.deck_json,
                extra_json=excluded.extra_json, updated_at=excluded.updated_at""",
            (
                int(account_id), sl, str(info.get("PresetName") or ""),
                int(info.get("PresetResourceId") or 0), int(info.get("PresetResourceColor") or 0),
                json.dumps(info.get("DeckInfo") or [], ensure_ascii=False),
                json.dumps(extra, ensure_ascii=False) if extra else "{}",
                _now(),
            ),
        )
