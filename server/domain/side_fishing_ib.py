# -*- coding: utf-8 -*-
"""Category 2 独立玩法域 A：钓鱼系统 (Fishing 23) + 特殊地下城 (IbDungeon 12)。"""
from __future__ import annotations

import copy
import random
import time

import gamedata
import live_ops
from store import repo
from store.repos import account_repo, economy_repo
from store.uow import UnitOfWork
from templates import templates

from . import clock, economy

SEC_FISHING = "side:fishing"
SEC_IB = "side:ib"


def _now_ms() -> int:
    return int(time.time() * 1000)


def _load_dict(account_id: int, sec: str) -> dict:
    raw = repo.get_section(account_id, sec)
    return copy.deepcopy(raw) if isinstance(raw, dict) else {}


# ------------------------------------------------------------------ 钓鱼系统 (23)
def _default_rod_inven() -> int:
    rods = (templates.obj("FishingItemInfo") or {}).get("RodInfo") or []
    if rods:
        val = int(rods[0].get("InvenIndex") or 0)
        if val > 0:
            return val
    return 2496008


def effective_fishing_rods(account_id: int) -> list[dict]:
    rods: list[dict] = []
    rod_ids: set[int] = set()
    now_t = _now_ms()
    for it in economy_repo.list_items(account_id):
        t = int(it.get("Type") or 0)
        iid = int(it.get("Id") or 0)
        if t == 57 and iid > 0 and iid not in rod_ids:
            rod_ids.add(iid)
            rods.append({
                "InvenIndex": int(it.get("InvenIndex") or 0),
                "Id": iid,
                "TimeValue": int(it.get("TimeValue") or now_t),
            })
    if not rods:
        rods.append({"InvenIndex": _default_rod_inven(), "Id": 1, "TimeValue": now_t})
    return rods


def _reconcile_rod_inven(account_id: int, st: dict) -> bool:
    rods = effective_fishing_rods(account_id)
    valid_invens = {int(r["InvenIndex"]) for r in rods}
    cur = int(st.get("rod_inven") or 0)
    if cur in valid_invens:
        return False
    preferred = next((int(r["InvenIndex"]) for r in rods if int(r.get("Id") or 0) == 1), None)
    new_rod = preferred if preferred is not None else int(rods[0]["InvenIndex"])
    st["rod_inven"] = new_rod
    return True


def fishing_item_info(account_id: int) -> dict:
    rods = effective_fishing_rods(account_id)
    items: list[dict] = []
    item_by_id: dict[int, dict] = {}
    now_t = _now_ms()
    for it in economy_repo.list_items(account_id):
        t = int(it.get("Type") or 0)
        iid = int(it.get("Id") or 0)
        if t == 58 and iid > 0:
            if iid in item_by_id:
                item_by_id[iid]["Count"] = int(item_by_id[iid].get("Count") or 0) + int(it.get("Count") or 0)
            else:
                row = {
                    "InvenIndex": int(it.get("InvenIndex") or 0),
                    "Id": iid,
                    "Type": 58,
                    "Count": int(it.get("Count") or 1),
                    "TimeValue": int(it.get("TimeValue") or now_t),
                }
                item_by_id[iid] = row
                items.append(row)
    return {
        "RodInfo": rods,
        "ItemInfo": items,
        "FishInfo": [],
    }


def _clamp_fishing_state(st: dict) -> bool:
    max_lv = max(1, int(gamedata.fishing_char_max_level() or 35))
    max_boat = max(1, int(gamedata.fishing_unlock_catalog().get("boat_max_level") or 5))
    old_lv = int(st.get("level") or 1)
    old_exp = int(st.get("exp") or 0)
    old_boat = int(st.get("boat_level") or 1)
    lv = max(1, min(max_lv, old_lv))
    exp = 0 if lv >= max_lv else max(0, old_exp)
    boat_lv = max(1, min(max_boat, old_boat))
    changed = (lv != old_lv) or (exp != old_exp) or (boat_lv != old_boat)
    if changed:
        st["level"] = lv
        st["exp"] = exp
        st["boat_level"] = boat_lv
    return changed


def sanitize_fishing_state(account_id: int) -> bool:
    """自动修复旧存档中超出配表上限的钓鱼等级/船只等级及失配鱼竿索引。"""
    raw = repo.get_section(account_id, SEC_FISHING)
    if not isinstance(raw, dict) or not raw:
        return False
    st = copy.deepcopy(raw)
    clamped = _clamp_fishing_state(st)
    reconciled = _reconcile_rod_inven(account_id, st)
    if not (clamped or reconciled):
        return False
    with UnitOfWork(account_id):
        repo.save_section(account_id, SEC_FISHING, st)
    print(f"[Fishing] account={account_id} 自动修复钓鱼状态: lv {raw.get('level')}->{st['level']}, "
          f"boat {raw.get('boat_level')}->{st['boat_level']}, rod {raw.get('rod_inven')}->{st.get('rod_inven')}")
    return True


def _fish_state(account_id: int) -> dict:
    st = _load_dict(account_id, SEC_FISHING)
    now = _now_ms()
    default_rod = _default_rod_inven()
    st.setdefault("exp", 0)
    st.setdefault("level", 1)
    st.setdefault("boat_level", 1)
    st.setdefault("boat_skin_id", 1)
    st.setdefault("rod_inven", default_rod)
    if int(st.get("rod_inven") or 0) <= 1 and default_rod > 1:
        st["rod_inven"] = default_rod
    st.setdefault("maps", [1])
    st.setdefault("skins", [1])
    st.setdefault("collections", {})
    st.setdefault("locks", {})
    st.setdefault("trap_time", now)
    st.setdefault("shop_buys", {})
    st.setdefault("active_bite", None)
    st.setdefault("voyage_map", 1)
    _clamp_fishing_state(st)
    _reconcile_rod_inven(account_id, st)
    return st


def _add_fish_exp(st: dict, delta: int) -> tuple[int, int]:
    max_lv = max(1, int(gamedata.fishing_char_max_level() or 35))
    lv = max(1, min(max_lv, int(st.get("level") or 1)))
    if lv >= max_lv:
        st["level"] = max_lv
        st["exp"] = 0
        return max_lv, 0
    exp = max(0, int(st.get("exp") or 0)) + max(0, int(delta or 0))
    while lv < max_lv:
        row = gamedata.fishing_char_row(lv) or {}
        need = int(row.get("LevelupExp") or (lv * 100))
        if need <= 0 or exp < need:
            break
        exp -= need
        lv += 1
    if lv >= max_lv:
        lv = max_lv
        exp = 0
    st["exp"] = exp
    st["level"] = lv
    return lv, exp


def _pick_fish() -> dict:
    rows = gamedata.fishing_fish_rows()
    if not rows:
        return {"Id": 1, "Size": 50, "Stamina": 100, "Exp": 30}
    r = random.choice(rows)
    lo = max(1, int(r.get("MinSize") or 10))
    hi = max(lo, int(r.get("MaxSize") or 100))
    return {
        "Id": int(r.get("Id") or 1),
        "Size": random.randint(lo, hi),
        "Stamina": max(10, int(r.get("Stamina") or 100)),
        "Exp": max(10, int(r.get("Exp") or 30)),
    }


def fishing_info(account_id: int) -> dict:
    st = _fish_state(account_id)
    return {
        "FishInfo": {
            "Exp": int(st["exp"]),
            "Level": int(st["level"]),
            "BoatLevel": int(st["boat_level"]),
            "BoatSkinId": int(st["boat_skin_id"]),
            "UseRodInvenIndex": int(st["rod_inven"]),
            "MultiApResetTime": _now_ms() + 86400_000,
        },
        "MapId": [int(x) for x in st["maps"]],
        "BoatSkinId": [int(x) for x in st["skins"]],
        "RewardInfoBundle": economy.empty_bundle(),
    }


def fishing_user_info(account_id: int, target_owner: int = 0) -> dict:
    t_owner = int(target_owner or 0)
    target_acct = account_repo.get_account(t_owner) if t_owner > 0 else None
    target_aid = int(target_acct["id"]) if target_acct is not None else int(account_id)
    acct = target_acct or account_repo.get_account_by_id(target_aid) or {}
    st = _fish_state(target_aid)
    rod_inven = int(st["rod_inven"])
    rods = effective_fishing_rods(target_aid)
    rod_id = next((int(r.get("Id") or 1) for r in rods if int(r.get("InvenIndex") or 0) == rod_inven), 1)
    return {
        "UserId": str(acct.get("user_id") or f"User_{target_aid}"),
        "Exp": int(st["exp"]),
        "Level": int(st["level"]),
        "RodId": rod_id,
        "CollectionFishCount": len(st.get("collections") or {}),
    }


def fishing_voyage_start(account_id: int, map_id: int) -> dict:
    with UnitOfWork(account_id):
        st = _fish_state(account_id)
        st["voyage_map"] = int(map_id or 1)
        repo.save_section(account_id, SEC_FISHING, st)
    return {"IsMultiHost": False}


def fishing_map_buy(account_id: int, map_id: int) -> None:
    mid = int(map_id or 1)
    with UnitOfWork(account_id):
        st = _fish_state(account_id)
        if mid not in st["maps"]:
            st["maps"].append(mid)
            repo.save_section(account_id, SEC_FISHING, st)


def fishing_boat_skin_buy(account_id: int, skin_id: int) -> None:
    sid = int(skin_id or 1)
    with UnitOfWork(account_id):
        st = _fish_state(account_id)
        if sid not in st["skins"]:
            st["skins"].append(sid)
            repo.save_section(account_id, SEC_FISHING, st)


def fishing_boat_skin_set(account_id: int, skin_id: int) -> None:
    sid = int(skin_id or 1)
    with UnitOfWork(account_id):
        st = _fish_state(account_id)
        st["boat_skin_id"] = sid
        if sid not in st["skins"]:
            st["skins"].append(sid)
        repo.save_section(account_id, SEC_FISHING, st)


def fishing_rod_set(account_id: int, rod_inven: int) -> dict:
    rinv = int(rod_inven or 1)
    with UnitOfWork(account_id):
        st = _fish_state(account_id)
        st["rod_inven"] = rinv
        repo.save_section(account_id, SEC_FISHING, st)
    return {"EquippedRodInvenIndex": rinv}


def fishing_bait_use(account_id: int, use_item: dict | None) -> None:
    it = dict(use_item or {})
    t, i, c = int(it.get("Type") or 0), int(it.get("Id") or 0), int(it.get("Count") or 0)
    if t > 0 and c > 0:
        with UnitOfWork(account_id):
            try:
                economy.consume_currency(account_id, t, c, i)
            except ValueError:
                pass


def _pick_fish_by_id(fish_id: int) -> dict:
    fid = int(fish_id or 0)
    if fid <= 0:
        return _pick_fish()
    for r in gamedata.fishing_fish_rows():
        if int(r.get("Id") or 0) == fid:
            hi = max(1, int(r.get("MaxSize") or 100))
            return {"Id": fid, "Size": hi, "Stamina": 100, "Exp": int(r.get("Exp") or 30)}
    return {"Id": fid, "Size": 100, "Stamina": 100, "Exp": 30}


def fishing_bite_start(account_id: int) -> dict:
    with UnitOfWork(account_id):
        st = _fish_state(account_id)
        forced_id = int(st.get("forced_fish_id") or 0)
        fish = _pick_fish_by_id(forced_id) if forced_id > 0 else _pick_fish()
        if forced_id > 0 and not bool(st.get("forced_fish_persist", False)):
            st["forced_fish_id"] = 0
        st["active_bite"] = fish
        repo.save_section(account_id, SEC_FISHING, st)
    return {"FishInfo": {"Id": fish["Id"], "Size": fish["Size"]}}


def fishing_cheat_set_next_fish(account_id: int, fish_id: int = 0, persist: bool = False) -> dict:
    """调试作弊：锁定下一次钓鱼咬钩的鱼种（fish_id<=0 时取消锁定）。"""
    fid = max(0, int(fish_id or 0))
    keep = bool(persist) and fid > 0
    with UnitOfWork(account_id):
        st = _fish_state(account_id)
        st["forced_fish_id"] = fid
        st["forced_fish_persist"] = keep
        repo.save_section(account_id, SEC_FISHING, st)
    return {"forced_fish_id": fid, "forced_fish_persist": keep}


def fishing_bite_start_cheat(account_id: int, fish_id: int = 0) -> dict:
    """调试作弊：立即触发指定鱼种的咬钩状态。"""
    fish = _pick_fish_by_id(fish_id)
    with UnitOfWork(account_id):
        st = _fish_state(account_id)
        st["active_bite"] = fish
        repo.save_section(account_id, SEC_FISHING, st)
    return {"FishInfo": {"Id": fish["Id"], "Size": fish["Size"]}}


def fishing_bite_stamina_update(account_id: int, stamina: int) -> dict:
    sv = max(0, int(stamina or 0))
    with UnitOfWork(account_id):
        st = _fish_state(account_id)
        if isinstance(st.get("active_bite"), dict):
            st["active_bite"]["Stamina"] = sv
            repo.save_section(account_id, SEC_FISHING, st)
    return {"Stamina": sv}


def fishing_bite_settle(account_id: int, auto: bool = False) -> dict:
    with UnitOfWork(account_id):
        st = _fish_state(account_id)
        bite = st.get("active_bite") if isinstance(st.get("active_bite"), dict) else None
        if not bite or auto:
            bite = _pick_fish()
        st["active_bite"] = None
        fid = int(bite["Id"])
        size = int(bite["Size"])
        now = _now_ms()
        cols = dict(st.get("collections") or {})
        prev = dict(cols.get(str(fid)) or {})
        col_row = {
            "FishId": fid,
            "MaxSize": max(int(prev.get("MaxSize") or 0), size),
            "MinSize": min(int(prev.get("MinSize") or size), size) if prev else size,
            "CreateTime": int(prev.get("CreateTime") or now),
        }
        cols[str(fid)] = col_row
        st["collections"] = cols
        lv, exp = _add_fish_exp(st, int(bite.get("Exp") or 30))
        repo.save_section(account_id, SEC_FISHING, st)
        bundle = economy.grant_rewards(
            account_id,
            [{"Type": 54, "Id": 0, "Count": max(10, size)}],
            source=f"fishing_catch fish={fid}",
        )
        out = {
            "RewardInfo": bundle,
            "CollectionFishInfo": col_row,
            "Level": lv,
            "Exp": exp,
        }
        if auto:
            out["IsFishingSuccess"] = True
        from . import mission_tracker
        mission_tracker.safe_record(account_id, 341, 1)
        return out


def fishing_collection_info(account_id: int) -> dict:
    st = _fish_state(account_id)
    cols = st.get("collections") or {}
    return {"CollectionInfo": [dict(cols[k]) for k in sorted(cols, key=lambda s: int(s) if str(s).isdigit() else 0)]}


def fishing_fish_lock(account_id: int, locks: list[dict]) -> None:
    with UnitOfWork(account_id):
        st = _fish_state(account_id)
        mp = dict(st.get("locks") or {})
        for row in (locks or []):
            if isinstance(row, dict):
                mp[str(int(row.get("InvenIndex") or 0))] = bool(row.get("IsLock", False))
        st["locks"] = mp
        repo.save_section(account_id, SEC_FISHING, st)


def fishing_inven_slot_add(account_id: int, add_slot: int) -> dict:
    new_val = economy.expand_user_slot(account_id, "FishingFishInvenSlot", max(1, int(add_slot or 10)), default_base=30)
    return {"SlotCount": int(new_val)}


def fishing_trap_info(account_id: int) -> dict:
    raw_st = _load_dict(account_id, SEC_FISHING)
    st = _fish_state(account_id)
    if (not raw_st.get("trap_time") and int(st.get("exp") or 0) == 0
            and int(st.get("level") or 1) <= 1 and int(st.get("boat_level") or 1) <= 1
            and not st.get("collections")):
        return {
            "TrapRewardReceiptTime": 0,
            "FishTrapInfo": [],
            "TotalAddExp": 0,
            "AfterLevel": int(st.get("level") or 1),
            "AfterExp": 0,
        }
    max_lv = max(1, int(gamedata.fishing_char_max_level() or 35))
    at_max = int(st["level"]) >= max_lv
    rows = gamedata.fishing_fish_rows()[:3]
    traps = [{"FishId": int(r.get("Id") or 1), "Size": int(r.get("MinSize") or 20)} for r in rows] or [{"FishId": 1, "Size": 25}]
    return {
        "TrapRewardReceiptTime": int(st.get("trap_time") or _now_ms()),
        "FishTrapInfo": traps,
        "TotalAddExp": 0 if at_max else 30,
        "AfterLevel": max_lv if at_max else int(st["level"]),
        "AfterExp": 0 if at_max else int(st["exp"]),
    }


def fishing_trap_claim(account_id: int, upgrade_boat: bool = False) -> dict:
    max_lv = max(1, int(gamedata.fishing_char_max_level() or 35))
    max_boat = max(1, int(gamedata.fishing_unlock_catalog().get("boat_max_level") or 5))
    with UnitOfWork(account_id):
        st = _fish_state(account_id)
        if upgrade_boat:
            st["boat_level"] = min(max_boat, int(st.get("boat_level") or 1) + 1)
        at_max = int(st.get("level") or 1) >= max_lv
        add_exp = 0 if at_max else 50
        lv, exp = _add_fish_exp(st, add_exp)
        now = _now_ms()
        st["trap_time"] = now
        repo.save_section(account_id, SEC_FISHING, st)
        bundle = economy.grant_rewards(account_id, [{"Type": 54, "Id": 0, "Count": 200}], source="fishing_trap")
        out = {
            "TrapRewardReceiptTime": now,
            "RewardInfo": bundle,
            "TotalAddExp": add_exp,
        }
        if upgrade_boat:
            out["Level"] = int(st["boat_level"])
            out["FishingLevel"] = lv
            out["FishingExp"] = exp
        else:
            out["Level"] = lv
            out["Exp"] = exp
        return out


def fishing_shop_buy_info(account_id: int) -> dict:
    st = _fish_state(account_id)
    now = clock.now_ms()
    return {
        "BuyInfo": list((st.get("shop_buys") or {}).values()),
        "DailyResetTime": clock.next_daily_ms(now),
        "WeeklyResetTime": clock.next_weekly_ms(now),
        "MonthlyResetTime": clock.next_monthly_ms(now),
    }


def fishing_shop_buy(account_id: int, group_id: int, item_id: int, buy_count: int) -> dict:
    gid = int(group_id or 1)
    iid = int(item_id or 1)
    cnt = int(buy_count or 1)
    if cnt <= 0 or cnt > 999:
        raise ValueError(f"Invalid fishing_shop_buy count={cnt}")
    row = gamedata.fishing_buy_item_row(gid, iid)
    if not row:
        raise ValueError(f"Unknown fishing shop item {gid}/{iid}")
    rt = int(row.get("ItemType") or 54)
    rid = int(row.get("ItemId") or 0)
    rc = max(1, int(row.get("ItemCount") or 1)) * cnt
    ptype = int(row.get("PriceType") or 54)
    pcnt = int(row.get("PriceCount") or 0) * cnt
    lim_cnt = int(row.get("PurchaseLimitCount") or 0)
    shop_free = bool(live_ops.get_overrides().get("shop_free", False))
    with UnitOfWork(account_id):
        st = _fish_state(account_id)
        buys = dict(st.get("shop_buys") or {})
        k = f"{gid}:{iid}"
        cur = dict(buys.get(k) or {"GroupId": gid, "Id": iid, "BuyCount": 0})
        if lim_cnt > 0 and int(cur.get("BuyCount") or 0) + cnt > lim_cnt:
            raise ValueError(f"Fishing shop limit exceeded {k}: {cur.get('BuyCount')}+{cnt}>{lim_cnt}")
        if ptype > 0 and pcnt > 0 and not shop_free:
            economy.consume_currency(account_id, ptype, pcnt)
        cur["BuyCount"] = int(cur.get("BuyCount") or 0) + cnt
        buys[k] = cur
        st["shop_buys"] = buys
        repo.save_section(account_id, SEC_FISHING, st)
        bundle = economy.grant_rewards(account_id, [{"Type": rt, "Id": rid, "Count": rc}], source=f"fish_shop {k}")
        return {"RewardInfo": bundle}


def fishing_shop_sell(account_id: int, sell_items: list[dict]) -> dict:
    if not sell_items:
        return {"RewardInfo": economy.empty_bundle()}
    total = 0
    with UnitOfWork(account_id):
        for x in sell_items:
            if not isinstance(x, dict):
                continue
            inven = int(x.get("InvenIndex") or 0)
            cnt = int(x.get("SellCount") if "SellCount" in x else (x.get("Count") if "Count" in x else 1))
            if inven <= 0 or cnt <= 0:
                raise ValueError(f"Invalid fishing_shop_sell inven={inven} count={cnt}")
            owned = economy_repo.get_item_by_inven(account_id, inven)
            if not owned:
                raise ValueError(f"Fishing sell item not found: inven={inven}")
            economy_repo.consume_item_by_inven(account_id, inven, cnt)
            total += 50 * cnt
        bundle = (
            economy.grant_rewards(account_id, [{"Type": 54, "Id": 0, "Count": total}], source="fish_sell")
            if total > 0
            else economy.empty_bundle()
        )
        return {"RewardInfo": bundle}


# ------------------------------------------------------------------ 特殊地下城 IbDungeon (12)
def _ib_state(account_id: int) -> dict:
    st = _load_dict(account_id, SEC_IB)
    st.setdefault("play", {
        "DungeonId": 0,
        "StageId": 0,
        "Life": 3,
        "Coin": 500,
        "Season": 1,
        "ShopReloadCount": 0,
        "IsStageEnter": False,
    })
    st.setdefault("cleared", [])
    st.setdefault("items", [])
    st.setdefault("next_inven", 1)
    st.setdefault("shop", [])
    return st


def _build_ib_shop(st: dict) -> list[dict]:
    prev = {int(x.get("Slot") or 0): x for x in (st.get("shop") or []) if x.get("IsReserved")}
    eqs = gamedata.ib_equip_rows()
    out: list[dict] = []
    for slot in range(1, 5):
        if slot in prev and not prev[slot].get("IsSoldOut"):
            out.append(dict(prev[slot]))
            continue
        row = random.choice(eqs) if eqs else {"Id": 100 + slot}
        out.append({
            "Slot": slot,
            "Type": 1,
            "Id": int(row.get("Id") or (100 + slot)),
            "Price": 100,
            "OriginalPrice": 120,
            "IsDiscount": True,
            "IsReserved": False,
            "IsSoldOut": False,
        })
    return out


def ib_main_info(account_id: int) -> dict:
    st = _ib_state(account_id)
    return {
        "PlayInfo": dict(st["play"]),
        "IsSeasonReset": False,
        "ClearedDungeonId": [int(x) for x in st["cleared"]],
        "RegularSeason": 1,
    }


def ib_dungeon_enter(account_id: int, dungeon_id: int) -> dict:
    did = max(1, int(dungeon_id or 1))
    with UnitOfWork(account_id):
        st = _ib_state(account_id)
        st["play"] = {
            "DungeonId": did,
            "StageId": 1,
            "Life": 3,
            "Coin": 500,
            "Season": 1,
            "ShopReloadCount": 0,
            "IsStageEnter": False,
        }
        seq = int(st.get("next_inven") or 1)
        st["items"] = [{"InvenIndex": seq, "Type": 1, "Id": 101, "Level": 1}]
        st["next_inven"] = seq + 1
        st["shop"] = _build_ib_shop(st)
        repo.save_section(account_id, SEC_IB, st)
    return {"PlayInfo": dict(st["play"]), "ItemInfo": list(st["items"]), "DeckInfo": []}


def ib_dungeon_give_up(account_id: int) -> None:
    with UnitOfWork(account_id):
        st = _ib_state(account_id)
        st["play"]["IsStageEnter"] = False
        st["play"]["DungeonId"] = 0
        st["play"]["StageId"] = 0
        repo.save_section(account_id, SEC_IB, st)


def ib_stage_start(account_id: int, dungeon_id: int, stage_id: int) -> dict:
    with UnitOfWork(account_id):
        st = _ib_state(account_id)
        if dungeon_id:
            st["play"]["DungeonId"] = int(dungeon_id)
        st["play"]["StageId"] = max(1, int(stage_id or 1))
        st["play"]["IsStageEnter"] = True
        repo.save_section(account_id, SEC_IB, st)
    return {"ProcessInfo": "ok"}


def ib_stage_end(account_id: int, battle_result: int) -> dict:
    win = int(battle_result or 1) == 1
    with UnitOfWork(account_id):
        st = _ib_state(account_id)
        p = st["play"]
        did = int(p.get("DungeonId") or 1)
        cur_stage = int(p.get("StageId") or 1)
        if not win:
            p["Life"] = max(0, int(p.get("Life") or 3) - 1)
            p["IsStageEnter"] = False
            repo.save_section(account_id, SEC_IB, st)
            return {
                "RewardInfoBundle": economy.empty_bundle(),
                "IsDungeonCleared": 0,
                "IsFirstClear": 0,
                "Life": int(p["Life"]),
                "NextStageId": cur_stage,
                "GainCoin": 0,
                "CurrentCoin": int(p.get("Coin") or 0),
            }
        next_stage = cur_stage + 1
        is_cleared = 1 if cur_stage >= 3 else 0
        cleared_list = [int(x) for x in st["cleared"]]
        first_clear = 1 if (is_cleared and did not in cleared_list) else 0
        if is_cleared and did not in cleared_list:
            cleared_list.append(did)
            st["cleared"] = cleared_list
        gain_coin = 150
        p["Coin"] = int(p.get("Coin") or 0) + gain_coin
        p["StageId"] = 0 if is_cleared else next_stage
        p["IsStageEnter"] = False
        repo.save_section(account_id, SEC_IB, st)
        bundle = economy.grant_rewards(account_id, [{"Type": 3, "Id": 0, "Count": 50}], source=f"ib_stage {did}/{cur_stage}")
        return {
            "RewardInfoBundle": bundle,
            "IsDungeonCleared": is_cleared,
            "IsFirstClear": first_clear,
            "Life": int(p.get("Life") or 3),
            "NextStageId": next_stage,
            "GainCoin": gain_coin,
            "CurrentCoin": int(p["Coin"]),
        }


def ib_item_info(account_id: int) -> dict:
    st = _ib_state(account_id)
    return {"ItemInfo": list(st["items"])}


def ib_item_upgrade(account_id: int, inven_index: int, upgrade_count: int) -> dict:
    inven = int(inven_index or 0)
    cnt = max(1, int(upgrade_count or 1))
    with UnitOfWork(account_id):
        st = _ib_state(account_id)
        target = next((it for it in st["items"] if int(it.get("InvenIndex") or 0) == inven), None)
        cost = 50 * cnt
        coin = int(st["play"].get("Coin") or 0)
        if target and coin >= cost:
            st["play"]["Coin"] = coin - cost
            target["Level"] = int(target.get("Level") or 1) + cnt
            repo.save_section(account_id, SEC_IB, st)
            return {"ItemInfo": dict(target), "TotalUpgradePrice": cost, "CurrentCoin": int(st["play"]["Coin"])}
        return {"ItemInfo": dict(target or {}), "TotalUpgradePrice": 0, "CurrentCoin": coin}


def ib_item_sell(account_id: int, inven_index: int) -> dict:
    inven = int(inven_index or 0)
    with UnitOfWork(account_id):
        st = _ib_state(account_id)
        before = len(st["items"])
        st["items"] = [it for it in st["items"] if int(it.get("InvenIndex") or 0) != inven]
        price = 80 if len(st["items"]) < before else 0
        st["play"]["Coin"] = int(st["play"].get("Coin") or 0) + price
        repo.save_section(account_id, SEC_IB, st)
        return {"InvenIndex": inven & 0x7FFFFFFF, "SellPrice": price, "CurrentCoin": int(st["play"]["Coin"])}


def ib_shop_info(account_id: int) -> dict:
    st = _ib_state(account_id)
    if not st["shop"]:
        with UnitOfWork(account_id):
            st["shop"] = _build_ib_shop(st)
            repo.save_section(account_id, SEC_IB, st)
    return {"ShopItemInfo": list(st["shop"])}


def ib_shop_buy(account_id: int, slot: int) -> dict:
    s = int(slot or 1)
    with UnitOfWork(account_id):
        st = _ib_state(account_id)
        if not st["shop"]:
            st["shop"] = _build_ib_shop(st)
        coin = int(st["play"].get("Coin") or 0)
        new_item: dict = {}
        dec = 0
        for row in st["shop"]:
            if int(row.get("Slot") or 0) == s and not row.get("IsSoldOut"):
                price = int(row.get("Price") or 100)
                if coin >= price:
                    coin -= price
                    dec = price
                    row["IsSoldOut"] = True
                    seq = int(st.get("next_inven") or 1)
                    st["next_inven"] = seq + 1
                    new_item = {"InvenIndex": seq, "Type": int(row.get("Type") or 1), "Id": int(row.get("Id") or 101), "Level": 1}
                    st["items"].append(new_item)
                break
        st["play"]["Coin"] = coin
        repo.save_section(account_id, SEC_IB, st)
        return {"ItemInfo": new_item, "DecreaseCoin": dec, "CurrentCoin": coin}


def ib_shop_reserve(account_id: int, slot: int, is_reserved: bool) -> None:
    s = int(slot or 1)
    with UnitOfWork(account_id):
        st = _ib_state(account_id)
        for row in st["shop"]:
            if int(row.get("Slot") or 0) == s:
                row["IsReserved"] = bool(is_reserved)
                break
        repo.save_section(account_id, SEC_IB, st)


def ib_shop_refresh(account_id: int) -> dict:
    with UnitOfWork(account_id):
        st = _ib_state(account_id)
        cost = 50
        coin = int(st["play"].get("Coin") or 0)
        dec = cost if coin >= cost else 0
        st["play"]["Coin"] = coin - dec
        st["play"]["ShopReloadCount"] = int(st["play"].get("ShopReloadCount") or 0) + 1
        st["shop"] = _build_ib_shop(st)
        repo.save_section(account_id, SEC_IB, st)
        return {
            "ShopItemInfo": list(st["shop"]),
            "DecreaseCoin": dec,
            "CurrentCoin": int(st["play"]["Coin"]),
            "RefreshCount": int(st["play"]["ShopReloadCount"]),
        }
