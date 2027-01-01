# -*- coding: utf-8 -*-
"""道具、装备与发奖幂等记录仓储。"""
from __future__ import annotations

import json
import time

from store import get_conn
from store.uow import tx
import gamedata


def _now() -> int:
    return int(time.time() * 1000)


def _loads(raw: str | None, default):
    if not raw:
        return default
    try:
        return json.loads(raw)
    except Exception:
        return default


# ------------------------------------------------------------------ player_item
def _row_to_item(r) -> dict:
    extra = _loads(r["extra_json"], {})
    omit_inven = bool(extra.pop("_omit_inven", False))
    omit_id = bool(extra.pop("_omit_id", False))
    d: dict = {}
    if not omit_inven and int(r["inven_index"] or 0):
        d["InvenIndex"] = int(r["inven_index"])
    if not omit_id:
        d["Id"] = int(r["item_id"] or 0)
    elif int(r["item_id"] or 0):
        d["Id"] = int(r["item_id"])
    d["Type"] = int(r["item_type"] or 0)
    d["Count"] = int(r["count"] or 0)
    if int(r["keep_flag"] or 0):
        d["KeepFlag"] = int(r["keep_flag"])
    exp_v = int(r["expiry_time"] or 0)
    if exp_v:
        d["ExpiryTime"] = exp_v
    if int(r["sort_id"] or 0):
        d["SortId"] = int(r["sort_id"])
    d.update(extra)
    return d


def list_items(account_id: int) -> list[dict]:
    rows = get_conn().execute(
        "SELECT * FROM player_item WHERE account_id=? ORDER BY id",
        (int(account_id),),
    ).fetchall()
    return [_row_to_item(r) for r in rows]


def item_count(account_id: int, item_type: int, item_id: int = 0) -> int:
    row = get_conn().execute(
        "SELECT COALESCE(SUM(count), 0) AS total FROM player_item WHERE account_id=? AND item_type=? AND item_id=?",
        (int(account_id), int(item_type), int(item_id)),
    ).fetchone()
    return int(row["total"] or 0) if row else 0


def set_item_count(account_id: int, item_type: int, item_id: int, count: int, *,
                   default_inven_fn=None) -> dict:
    """设置某 (Type, Id) 道具/货币数量（不存在则按需新建）。"""
    aid = int(account_id)
    itype = int(item_type)
    iid = int(item_id)
    cnt = max(0, int(count))
    ts = _now()
    with tx() as conn:
        row = conn.execute(
            "SELECT * FROM player_item WHERE account_id=? AND item_type=? AND item_id=? ORDER BY id LIMIT 1",
            (aid, itype, iid),
        ).fetchone()
        if row is not None:
            conn.execute(
                "UPDATE player_item SET count=?, updated_at=? WHERE id=?",
                (cnt, ts, int(row["id"])),
            )
            inven = int(row["inven_index"] or 0)
        else:
            inven = int(default_inven_fn()) if default_inven_fn else 0
            conn.execute(
                """INSERT INTO player_item(
                    account_id, inven_index, item_type, item_id, count, updated_at
                ) VALUES(?,?,?,?,?,?)""",
                (aid, inven, itype, iid, cnt, ts),
            )
    return {"InvenIndex": inven, "Type": itype, "Id": iid, "Count": cnt}


def add_item(account_id: int, item_type: int, item_id: int, delta: int, *,
             next_inven_fn) -> dict:
    """累加发放 (Type, Id) 道具/货币，返回 InvenIndex。"""
    aid = int(account_id)
    itype = int(item_type)
    iid = int(item_id)
    delta = int(delta)
    ts = _now()
    with tx() as conn:
        row = conn.execute(
            "SELECT * FROM player_item WHERE account_id=? AND item_type=? AND item_id=? ORDER BY id LIMIT 1",
            (aid, itype, iid),
        ).fetchone()
        if row is not None:
            new_cnt = int(row["count"] or 0) + delta
            inven = int(row["inven_index"] or 0)
            if not inven and itype == 3:
                # 首次钻石补齐 InvenIndex（与旧版一致）
                inven = int(next_inven_fn())
                extra = _loads(row["extra_json"], {})
                extra.pop("_omit_inven", None)
                conn.execute(
                    "UPDATE player_item SET count=?, inven_index=?, extra_json=?, updated_at=? WHERE id=?",
                    (new_cnt, inven, json.dumps(extra, ensure_ascii=False) if extra else "{}", ts, int(row["id"])),
                )
            else:
                conn.execute(
                    "UPDATE player_item SET count=?, updated_at=? WHERE id=?",
                    (new_cnt, ts, int(row["id"])),
                )
            return {"InvenIndex": inven, "Id": iid, "Type": itype, "Count": delta, "Total": new_cnt}
        inven = int(next_inven_fn())
        conn.execute(
            """INSERT INTO player_item(
                account_id, inven_index, item_type, item_id, count, updated_at
            ) VALUES(?,?,?,?,?,?)""",
            (aid, inven, itype, iid, delta, ts),
        )
        return {"InvenIndex": inven, "Id": iid, "Type": itype, "Count": delta, "Total": delta}


def list_recipe_ids(account_id: int) -> list[int]:
    """查询账号已解锁配方 ID（Type=7 且 Count>0）。"""
    rows = get_conn().execute(
        "SELECT item_id FROM player_item WHERE account_id=? AND item_type=7 AND count>0 ORDER BY item_id, id",
        (int(account_id),),
    ).fetchall()
    return [int(r[0]) for r in rows if int(r[0]) > 0]


def get_item_by_inven(account_id: int, inven_index: int) -> dict | None:
    row = get_conn().execute(
        "SELECT * FROM player_item WHERE account_id=? AND inven_index=? LIMIT 1",
        (int(account_id), int(inven_index)),
    ).fetchone()
    return _row_to_item(row) if row is not None else None


def consume_item_by_inven(account_id: int, inven_index: int, count: int) -> dict:
    """按 InvenIndex 原子扣减道具，不足时抛出 ValueError。"""
    aid = int(account_id)
    inven = int(inven_index)
    need = int(count)
    if need <= 0:
        raise ValueError(f"Invalid consume count: {need}")
    ts = _now()
    with tx() as conn:
        row = conn.execute(
            "SELECT * FROM player_item WHERE account_id=? AND inven_index=? ORDER BY id LIMIT 1",
            (aid, inven),
        ).fetchone()
        have = int(row["count"] or 0) if row is not None else 0
        if row is None or have < need:
            raise ValueError(f"Not enough item inven={inven}: need={need}, have={have}")
        itype = int(row["item_type"] or 0)
        iid = int(row["item_id"] or 0)
        new_cnt = have - need
        if new_cnt <= 0 and itype not in (3, 4, 12):
            conn.execute("DELETE FROM player_item WHERE id=?", (int(row["id"]),))
            new_cnt = 0
        else:
            conn.execute(
                "UPDATE player_item SET count=?, updated_at=? WHERE id=?",
                (new_cnt, ts, int(row["id"])),
            )
        return {"InvenIndex": inven, "Id": iid, "Type": itype, "Count": new_cnt, "Consumed": need}


def consume_item(account_id: int, item_type: int, item_id: int, count: int) -> dict:
    """原子扣减 (Type, Id) 道具/货币，不足时抛出 ValueError。"""
    aid = int(account_id)
    itype = int(item_type)
    iid = int(item_id)
    need = int(count)
    if need <= 0:
        raise ValueError(f"Invalid consume count: {need}")
    ts = _now()
    with tx() as conn:
        row = conn.execute(
            "SELECT * FROM player_item WHERE account_id=? AND item_type=? AND item_id=? ORDER BY id LIMIT 1",
            (aid, itype, iid),
        ).fetchone()
        have = int(row["count"] or 0) if row is not None else 0
        if row is None or have < need:
            raise ValueError(f"Not enough item ({itype}, {iid}): need={need}, have={have}")
        inven = int(row["inven_index"] or 0)
        new_cnt = have - need
        if new_cnt <= 0 and itype not in (3, 4, 12):
            conn.execute("DELETE FROM player_item WHERE id=?", (int(row["id"]),))
            new_cnt = 0
        else:
            conn.execute(
                "UPDATE player_item SET count=?, updated_at=? WHERE id=?",
                (new_cnt, ts, int(row["id"])),
            )
        return {"InvenIndex": inven, "Id": iid, "Type": itype, "Count": new_cnt, "Consumed": need}


def insert_raw_item(account_id: int, item: dict) -> None:
    extra_excl = {"InvenIndex", "Type", "Id", "Count", "KeepFlag", "ExpiryTime", "SortId"}
    extra_d = {k: v for k, v in item.items() if k not in extra_excl}
    if "InvenIndex" not in item:
        extra_d["_omit_inven"] = True
    if "Id" not in item:
        extra_d["_omit_id"] = True
    with tx() as conn:
        conn.execute(
            """INSERT INTO player_item(
                account_id, inven_index, item_type, item_id, count,
                keep_flag, expiry_time, sort_id, extra_json, updated_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (
                int(account_id),
                int(item.get("InvenIndex") or 0),
                int(item.get("Type") or 0),
                int(item.get("Id") or 0),
                int(item.get("Count") or 0),
                int(item.get("KeepFlag") or 0),
                str(int(item.get("ExpiryTime") or 0)),
                int(item.get("SortId") or 0),
                json.dumps(extra_d, ensure_ascii=False) if extra_d else "{}",
                _now(),
            ),
        )


def upsert_content_ticket(account_id: int, ticket_id: int, expiry_time: int, *,
                          next_inven_fn=None) -> dict:
    """直写或更新 Type=19 功能开放票券（保留已有 InvenIndex，设置 Count=1 与 ExpiryTime）。"""
    aid = int(account_id)
    tid = int(ticket_id)
    exp = int(expiry_time)
    ts = _now()
    with tx() as conn:
        row = conn.execute(
            "SELECT * FROM player_item WHERE account_id=? AND item_type=19 AND item_id=? ORDER BY id LIMIT 1",
            (aid, tid),
        ).fetchone()
        if row is not None:
            inven = int(row["inven_index"] or 0)
            cnt = max(1, int(row["count"] or 0))
            conn.execute(
                "UPDATE player_item SET count=?, expiry_time=?, updated_at=? WHERE id=?",
                (cnt, str(exp), ts, int(row["id"])),
            )
            return {"InvenIndex": inven, "Type": 19, "Id": tid, "Count": cnt, "ExpiryTime": exp}
        inven = int(next_inven_fn()) if next_inven_fn else 0
        conn.execute(
            """INSERT INTO player_item(
                account_id, inven_index, item_type, item_id, count, expiry_time, updated_at
            ) VALUES(?,?,?,?,?,?,?)""",
            (aid, inven, 19, tid, 1, str(exp), ts),
        )
    return {"InvenIndex": inven, "Type": 19, "Id": tid, "Count": 1, "ExpiryTime": exp}


def delete_item(account_id: int, item_type: int, item_id: int) -> bool:
    """从 player_item 中移除指定 (Type, Id) 行。"""
    with tx() as conn:
        cur = conn.execute(
            "DELETE FROM player_item WHERE account_id=? AND item_type=? AND item_id=?",
            (int(account_id), int(item_type), int(item_id)),
        )
        return cur.rowcount > 0


# ------------------------------------------------------------------ player_equip
def _row_to_equip(r) -> dict:
    extra = _loads(r["extra_json"], {})
    base = extra.pop("BaseInfo", None)
    if not isinstance(base, dict):
        base = {
            "Id": int(r["equip_id"] or 0),
            "Level": int(r["level"] or 0),
        }
    else:
        base = dict(base)
        base.setdefault("Id", int(r["equip_id"] or 0))
        base.setdefault("Level", int(r["level"] or 0))
    base = gamedata.ensure_equip_base(base, int(r["equip_id"] or 0))
    d = {
        "InvenIndex": int(r["inven_index"]),
        "UseChar": int(r["use_char_inven"] or 0),
        "KeepFlag": int(r["keep_flag"] or 0),
        "LockFlag": int(r["lock_flag"] or 0),
        "BaseInfo": base,
    }
    d.update(extra)
    return d


def list_equips(account_id: int) -> list[dict]:
    rows = get_conn().execute(
        "SELECT * FROM player_equip WHERE account_id=? ORDER BY inven_index",
        (int(account_id),),
    ).fetchall()
    return [_row_to_equip(r) for r in rows]


def get_equip(account_id: int, inven_index: int) -> dict | None:
    row = get_conn().execute(
        "SELECT * FROM player_equip WHERE account_id=? AND inven_index=? LIMIT 1",
        (int(account_id), int(inven_index)),
    ).fetchone()
    return _row_to_equip(row) if row is not None else None


def upsert_equip(account_id: int, eq: dict) -> dict:
    inven = int(eq.get("InvenIndex") or 0)
    if not inven:
        raise ValueError("Equip InvenIndex 不能为空")
    base = eq.get("BaseInfo") if isinstance(eq.get("BaseInfo"), dict) else {}
    equip_id = int(base.get("Id") or eq.get("Id") or 0)
    level = int(base.get("Level") if base.get("Level") is not None else (eq.get("Level") or 0))
    excl = {"InvenIndex", "Id", "Level", "UseChar", "KeepFlag", "LockFlag"}
    extra = {k: v for k, v in eq.items() if k not in excl}
    if base:
        extra["BaseInfo"] = dict(base)
    with tx() as conn:
        conn.execute(
            """INSERT INTO player_equip(
                account_id, inven_index, equip_id, level, use_char_inven,
                keep_flag, lock_flag, extra_json, updated_at
            ) VALUES(?,?,?,?,?,?,?,?,?)
            ON CONFLICT(account_id, inven_index) DO UPDATE SET
                equip_id=excluded.equip_id, level=excluded.level,
                use_char_inven=excluded.use_char_inven, keep_flag=excluded.keep_flag,
                lock_flag=excluded.lock_flag, extra_json=excluded.extra_json,
                updated_at=excluded.updated_at""",
            (
                int(account_id), inven, equip_id, level,
                int(eq.get("UseChar") or 0), int(eq.get("KeepFlag") or 0),
                int(eq.get("LockFlag") or 0),
                json.dumps(extra, ensure_ascii=False) if extra else "{}",
                _now(),
            ),
        )
    return get_equip(account_id, inven) or dict(eq)


def delete_equip(account_id: int, inven_index: int) -> bool:
    with tx() as conn:
        cur = conn.execute(
            "DELETE FROM player_equip WHERE account_id=? AND inven_index=?",
            (int(account_id), int(inven_index)),
        )
        return cur.rowcount > 0


def update_equip_use_char(account_id: int, equip_inven: int, char_inven: int) -> bool:
    with tx() as conn:
        cur = conn.execute(
            "UPDATE player_equip SET use_char_inven=?, updated_at=? WHERE account_id=? AND inven_index=?",
            (int(char_inven), _now(), int(account_id), int(equip_inven)),
        )
        return cur.rowcount > 0


def update_equip_lock(account_id: int, equip_inven: int, lock_flag: int) -> bool:
    with tx() as conn:
        cur = conn.execute(
            "UPDATE player_equip SET lock_flag=?, updated_at=? WHERE account_id=? AND inven_index=?",
            (int(lock_flag), _now(), int(account_id), int(equip_inven)),
        )
        return cur.rowcount > 0


def update_item_keep_flag(account_id: int, inven_index: int, keep_flag: int) -> bool:
    with tx() as conn:
        cur = conn.execute(
            "UPDATE player_item SET keep_flag=?, updated_at=? WHERE account_id=? AND inven_index=?",
            (int(keep_flag), _now(), int(account_id), int(inven_index)),
        )
        return cur.rowcount > 0


# ------------------------------------------------------------------ reward_log
def granted(account_id: int, kind: str, ref_id: int) -> bool:
    row = get_conn().execute(
        "SELECT 1 FROM reward_log WHERE account_id=? AND kind=? AND ref_id=?",
        (int(account_id), str(kind), int(ref_id)),
    ).fetchone()
    return row is not None


def grant_once(account_id: int, kind: str, ref_id: int) -> bool:
    with tx() as conn:
        cur = conn.execute(
            "INSERT OR IGNORE INTO reward_log(account_id, kind, ref_id, granted_at) VALUES(?,?,?,?)",
            (int(account_id), str(kind), int(ref_id), _now()),
        )
        return cur.rowcount > 0


def list_rewards(account_id: int) -> list[dict]:
    rows = get_conn().execute(
        "SELECT kind, ref_id, granted_at FROM reward_log WHERE account_id=? ORDER BY granted_at",
        (int(account_id),),
    ).fetchall()
    return [dict(r) for r in rows]


# ------------------------------------------------------------------ player_shop_purchase
def get_shop_buy_counts(account_id: int, shop_kind: str, shop_id: int, period_key: str) -> dict[int, int]:
    rows = get_conn().execute(
        "SELECT product_id, buy_count FROM player_shop_purchase "
        "WHERE account_id=? AND shop_kind=? AND shop_id=? AND period_key=?",
        (int(account_id), str(shop_kind), int(shop_id), str(period_key)),
    ).fetchall()
    return {int(r["product_id"]): int(r["buy_count"]) for r in rows}


def get_shop_product_buy_count(
    account_id: int, shop_kind: str, shop_id: int, product_id: int, period_key: str
) -> int:
    row = get_conn().execute(
        "SELECT buy_count FROM player_shop_purchase "
        "WHERE account_id=? AND shop_kind=? AND shop_id=? AND product_id=? AND period_key=?",
        (int(account_id), str(shop_kind), int(shop_id), int(product_id), str(period_key)),
    ).fetchone()
    return int(row["buy_count"]) if row else 0


def list_shop_buy_rows(account_id: int, shop_kind: str) -> list[dict]:
    rows = get_conn().execute(
        "SELECT shop_id, product_id, period_key, buy_count FROM player_shop_purchase "
        "WHERE account_id=? AND shop_kind=? AND buy_count>0 ORDER BY shop_id, product_id",
        (int(account_id), str(shop_kind)),
    ).fetchall()
    return [dict(r) for r in rows]


def add_shop_buy_count(
    account_id: int, shop_kind: str, shop_id: int, product_id: int, period_key: str, delta: int
) -> int:
    d = int(delta)
    if d <= 0:
        return get_shop_product_buy_count(account_id, shop_kind, shop_id, product_id, period_key)
    now = _now()
    with tx() as conn:
        conn.execute(
            "INSERT INTO player_shop_purchase(account_id, shop_kind, shop_id, product_id, period_key, buy_count, updated_at) "
            "VALUES(?,?,?,?,?,?,?) "
            "ON CONFLICT(account_id, shop_kind, shop_id, product_id, period_key) "
            "DO UPDATE SET buy_count = buy_count + excluded.buy_count, updated_at = excluded.updated_at",
            (int(account_id), str(shop_kind), int(shop_id), int(product_id), str(period_key), d, now),
        )
        row = conn.execute(
            "SELECT buy_count FROM player_shop_purchase "
            "WHERE account_id=? AND shop_kind=? AND shop_id=? AND product_id=? AND period_key=?",
            (int(account_id), str(shop_kind), int(shop_id), int(product_id), str(period_key)),
        ).fetchone()
        return int(row["buy_count"]) if row else d
