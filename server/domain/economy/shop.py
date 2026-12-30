# -*- coding: utf-8 -*-
"""商店购买/出售、点数商店、开箱/自选箱与内容解锁券领域逻辑。"""
from __future__ import annotations

import gamedata
from domain import clock
from store.repos import account_repo, economy_repo
from store.uow import UnitOfWork

from .currencies import (
    REWARD_TYPE_CHAR,
    REWARD_TYPE_CONTENT_TICKET,
    REWARD_TYPE_COSTUME,
    REWARD_TYPE_EQUIP,
    REWARD_TYPE_FREE_JEWELRY,
    REWARD_TYPE_GOLD,
    REWARD_TYPE_JEWELRY,
    REWARD_TYPE_RANDOM_BOX,
    REWARD_TYPE_RESOURCE,
    SENTINEL_EXPIRY,
    _now_ms,
    consume_currency,
)
from .rewards import _grant_costume, empty_bundle, grant_rewards


def _resolve_resource_use_entries(iid: int, itype: int, cnt: int, select_value: int) -> list[dict]:
    """按 ItemType / ResourceTable.Type 解析消耗品实际发放结果，防止 Type=8 与 RandomBox ID 冲突。"""
    sel = int(select_value or 0)
    if itype == REWARD_TYPE_RANDOM_BOX:
        return gamedata.open_random_box(iid, cnt, sel)

    if itype == REWARD_TYPE_RESOURCE:
        res_row = gamedata.resource_row(iid)
        if res_row:
            res_type = int(res_row.get("Type") or 0)
            magic = int(res_row.get("MagicValue") or 0)
            if res_type == 6:
                cs = gamedata.costume_select_row(magic) or {}
                rg_id = int(cs.get("CostumeRewardGroupId") or 0)
                rg = gamedata.reward_group(rg_id) if rg_id > 0 else None
                if rg:
                    types = rg.get("ItemType") or []
                    ids = rg.get("ItemId") or []
                    counts = rg.get("ItemCount") or []
                    n = min(len(types), len(ids), len(counts))
                    if sel > 0 and sel in ids[:n]:
                        idx = list(ids[:n]).index(sel)
                        t = int(types[idx] or REWARD_TYPE_COSTUME)
                        raw_c = int(counts[idx] or 0)
                        if t in (REWARD_TYPE_CHAR, REWARD_TYPE_EQUIP, REWARD_TYPE_COSTUME) and raw_c <= 0:
                            raw_c = 1
                        return [{"Type": t, "Id": int(ids[idx]), "Count": max(1, raw_c) * cnt}]
                    if sel > 0 and gamedata.costume_row(sel) is not None:
                        return [{"Type": REWARD_TYPE_COSTUME, "Id": sel, "Count": cnt}]
                    if 0 <= sel < n and int(ids[sel] or 0) > 0:
                        t = int(types[sel] or REWARD_TYPE_COSTUME)
                        raw_c = int(counts[sel] or 0)
                        if t in (REWARD_TYPE_CHAR, REWARD_TYPE_EQUIP, REWARD_TYPE_COSTUME) and raw_c <= 0:
                            raw_c = 1
                        return [{"Type": t, "Id": int(ids[sel]), "Count": max(1, raw_c) * cnt}]
                if sel > 0 and gamedata.costume_row(sel) is not None:
                    return [{"Type": REWARD_TYPE_COSTUME, "Id": sel, "Count": cnt}]
                raise ValueError(f"Invalid costume select value={sel} for ticket={iid}")

            if res_type == 2:
                cid = sel if (sel > 0 and gamedata.costume_row(sel) is not None) else magic
                if cid <= 0:
                    raise ValueError(f"No costume target for resource={iid}")
                return [{"Type": REWARD_TYPE_COSTUME, "Id": cid, "Count": cnt}]

            raise ValueError(f"Unsupported resource item type={itype} id={iid} res_type={res_type}")

        if gamedata.random_box_row(iid) is not None:
            return gamedata.open_random_box(iid, cnt, sel)
        raise ValueError(f"Unknown resource item id={iid}")

    if gamedata.random_box_row(iid) is not None:
        return gamedata.open_random_box(iid, cnt, sel)
    raise ValueError(f"Unsupported item type={itype} id={iid}")


def use_resource_item(account_id: int, inven_index: int, use_count: int = 1, select_value: int = 0) -> dict:
    """使用背包消耗品（自选服装券/碎片）或开启随机箱/自选箱（RandomBoxTable -> RewardGroupTable）。"""
    cnt = max(1, int(use_count or 1))
    with UnitOfWork(account_id):
        item = economy_repo.get_item_by_inven(account_id, int(inven_index))
        if not item:
            raise ValueError(f"Item not found: inven={inven_index}")
        have = int(item.get("Count") or 0)
        if have < cnt:
            raise ValueError(f"Not enough item inven={inven_index}: need={cnt}, have={have}")
        iid = int(item.get("Id") or 0)
        itype = int(item.get("Type") or 0)
        entries = _resolve_resource_use_entries(iid, itype, cnt, int(select_value or 0))
        if not entries:
            raise ValueError(f"Item use produced empty reward: type={itype} id={iid}")
        economy_repo.consume_item_by_inven(account_id, int(inven_index), cnt)
        return grant_rewards(account_id, entries, source=f"use_item type={itype} id={iid} x{cnt}")


def _shop_reset_term(shop_id: int) -> int:
    for s in gamedata.list_shops():
        if int(s.get("Id") or 0) == int(shop_id):
            return int(s.get("ResetTermType") or 1)
    return 1


def _cash_limit_period_key(limit_type: int) -> str:
    t = int(limit_type or 0)
    if t == 1:
        return clock.period_key(1)
    if t == 2:
        return clock.period_key(2)
    if t == 3:
        return clock.period_key(3)
    return "PERM"


def cash_purchase_counts(account_id: int) -> list[dict]:
    """当前周期内各现金商店商品的已购次数（客户端据此显示已售罄/已领取）。"""
    out: list[dict] = []
    for r in economy_repo.list_shop_buy_rows(account_id, "cash"):
        gid, pid = int(r["shop_id"]), int(r["product_id"])
        # 同一商品的不同档位（SaleGroup>1，如各档首充钻石）用 "#sgN" 后缀分开计数
        pkey, _, sg = str(r["period_key"]).partition("#sg")
        prod = gamedata.cash_product_row(gid, pid, int(sg or 0))
        if not prod or pkey != _cash_limit_period_key(int(prod.get("PurchaseLimitType") or 0)):
            continue
        out.append({"GroupId": gid, "Id": pid, "SaleGroup": int(prod.get("SaleGroup") or 0), "Count": int(r["buy_count"])})
    return out


def shop_buy(account_id: int, buy_infos: list[dict]) -> tuple[dict, list[dict]]:
    """村镇商店购买：按 ProductTable 校验限购与价格并发放商品（支持 Live-Ops shop_free 覆盖）。"""
    import live_ops
    if not buy_infos:
        return (empty_bundle(), [])
    shop_free = bool(live_ops.get_overrides().get("shop_free", False))
    with UnitOfWork(account_id):
        costs: list[tuple[int, int, int]] = []
        reward_entries: list[dict] = []
        shop_infos: list[dict] = []
        limit_updates: list[tuple[int, int, str, int, list[dict]]] = []
        for sbi in buy_infos:
            sid = int(sbi.get("ShopId") or 0)
            pkey = clock.period_key(_shop_reset_term(sid))
            prod_updates: list[dict] = []
            for it in (sbi.get("ItemInfo") or []):
                pid = int(it.get("Id") or 0)
                raw_qty = int(it.get("ItemCount") if "ItemCount" in it else 1)
                if raw_qty <= 0 or raw_qty > 9999:
                    raise ValueError(f"Invalid shop buy count={raw_qty} shop={sid} id={pid}")
                qty = raw_qty
                prod = gamedata.product_row(sid, pid)
                if not prod:
                    raise ValueError(f"Unknown product shop={sid} id={pid}")
                max_cnt = int(prod.get("BuyMaxCount") or 0)
                if max_cnt > 0:
                    already = economy_repo.get_shop_product_buy_count(account_id, "shop", sid, pid, pkey)
                    pending = sum(
                        d for (s_i, p_i, pk_i, d, _) in limit_updates
                        if s_i == sid and p_i == pid and pk_i == pkey
                    )
                    if already + pending + qty > max_cnt:
                        raise ValueError(f"Shop product limit exceeded shop={sid} id={pid}: {already + pending}+{qty}>{max_cnt}")
                unit_price = int(prod.get("PriceCount") or 0)
                total_cost = unit_price * qty
                if total_cost > 0 and not shop_free:
                    costs.append((int(prod.get("PriceType") or 4), total_cost, int(prod.get("PriceId") or 0)))
                et = int(prod.get("ElementType") or 0)
                ei = int(prod.get("ElementId") or 0)
                ec = max(1, int(prod.get("ElementCount") or 1)) * qty
                if et > 0:
                    reward_entries.append({"Type": et, "Id": ei, "Count": ec})
                rec = {"Id": pid, "BuyCount": qty}
                prod_updates.append(rec)
                limit_updates.append((sid, pid, pkey, qty, prod_updates))
            if sid:
                shop_infos.append({"ShopId": sid, "ShopRemainTime": 86400, "ProductInfo": prod_updates})
        for ctype, c_amt, cid in costs:
            consume_currency(account_id, ctype, c_amt, cid)
        for sid, pid, pkey, qty, prod_updates in limit_updates:
            new_cnt = economy_repo.add_shop_buy_count(account_id, "shop", sid, pid, pkey, qty)
            for rec in prod_updates:
                if int(rec["Id"]) == pid:
                    rec["BuyCount"] = new_cnt
        bundle = grant_rewards(account_id, reward_entries, source="shop_buy") if reward_entries else empty_bundle()
        from domain import mission_tracker
        mission_tracker.safe_record(account_id, 211, 1)
    return (bundle, shop_infos)


def cash_shop_buy(account_id: int, group_id: int, buy_infos: list[dict]) -> dict:
    """充值/点数/玩法商店购买：先校验商品、限购与可交付奖励，再一次性扣费并发奖。"""
    import live_ops
    if not buy_infos:
        raise ValueError("Empty cash shop buy request")
    shop_free = bool(live_ops.get_overrides().get("shop_free", False))
    gid = int(group_id or 0)
    with UnitOfWork(account_id):
        costs: list[tuple[int, int, int]] = []
        reward_entries: list[dict] = []
        limit_updates: list[tuple[int, int, str, int]] = []
        for bi in buy_infos:
            pid = int(bi.get("ProductId") or bi.get("Id") or 0)
            sg = int(bi.get("SaleGroup") or 0)
            raw_qty = int(bi.get("BuyCount") if "BuyCount" in bi else (bi.get("Count") if "Count" in bi else 1))
            if raw_qty <= 0 or raw_qty > 999:
                raise ValueError(f"Invalid cash shop BuyCount={raw_qty} group={gid} id={pid}")
            qty = raw_qty
            prod = gamedata.cash_product_row(gid, pid, sg)
            if not prod:
                raise ValueError(f"Unknown cash product group={gid} id={pid} sale={sg}")

            lim_cnt = int(prod.get("PurchaseLimitCount") or 0)
            if lim_cnt > 0:
                pkey = _cash_limit_period_key(int(prod.get("PurchaseLimitType") or 0))
                if sg > 1:
                    pkey += f"#sg{sg}"
                already = economy_repo.get_shop_product_buy_count(account_id, "cash", gid, pid, pkey)
                pending = sum(d for (g_i, p_i, pk_i, d) in limit_updates if g_i == gid and p_i == pid and pk_i == pkey)
                if already + pending + qty > lim_cnt:
                    raise ValueError(f"Cash product limit exceeded group={gid} id={pid}: {already + pending}+{qty}>{lim_cnt}")
                limit_updates.append((gid, pid, pkey, qty))

            # 先解析并校验全部可交付内容，避免因空箱/缺表造成扣费无交付
            item_rewards: list[dict] = []
            rbox_id = int(prod.get("RandomboxId") or 0)
            if rbox_id > 0:
                if gamedata.random_box_row(rbox_id) is None:
                    raise ValueError(f"Missing random box {rbox_id} for cash product {gid}/{pid}")
                if gamedata.is_direct_random_box(rbox_id):
                    item_rewards.append({"Type": REWARD_TYPE_RANDOM_BOX, "Id": rbox_id, "Count": qty})
                else:
                    opened = gamedata.open_random_box(rbox_id, qty)
                    if not opened:
                        raise ValueError(f"RandomBox {rbox_id} resolved empty rewards for cash product {gid}/{pid}")
                    item_rewards.extend(opened)
            else:
                et = int(prod.get("ElementType") or 0)
                ei = int(prod.get("ElementId") or 0)
                ec = int(prod.get("ElementCount") or 0)
                if et > 0:
                    if et in (REWARD_TYPE_CHAR, REWARD_TYPE_EQUIP, REWARD_TYPE_COSTUME) and ec <= 0:
                        ec = 1
                    if ec > 0:
                        item_rewards.append({"Type": et, "Id": ei, "Count": ec * qty})
            if not item_rewards:
                raise ValueError(f"Cash product produced empty deliverable rewards group={gid} id={pid}")
            reward_entries.extend(item_rewards)

            ptype = int(prod.get("PriceType") or 0)
            pid_cost = int(prod.get("PriceId") or 0)
            pcnt = int(prod.get("PriceCount") or 0)
            if ptype > 1 and pcnt > 0 and not shop_free:
                costs.append((ptype, pcnt * qty, pid_cost))

        for ptype, amt, cid in costs:
            consume_currency(account_id, ptype, amt, cid)
        for g_i, p_i, pk_i, d in limit_updates:
            economy_repo.add_shop_buy_count(account_id, "cash", g_i, p_i, pk_i, d)
        bundle = grant_rewards(account_id, reward_entries, source=f"cash_shop_buy g={gid}")
    return bundle


def shop_sell(account_id: int, shop_id: int, sell_items: list[dict]) -> dict:
    """村镇商店出售：必须校验持有 InvenIndex 与足量库存，再按 SellItemTable 扣物返金。"""
    if not sell_items:
        return empty_bundle()
    with UnitOfWork(account_id):
        payouts: list[dict] = []
        for si in sell_items:
            inven = int(si.get("InvenIndex") or 0)
            sid = int(si.get("Id") or 0)
            raw_qty = int(si.get("ItemCount") if "ItemCount" in si else 1)
            if inven <= 0 or raw_qty <= 0:
                raise ValueError(f"Invalid shop_sell item inven={inven} count={raw_qty}")
            owned = economy_repo.get_item_by_inven(account_id, inven)
            if not owned:
                raise ValueError(f"Sell item not found: inven={inven}")
            economy_repo.consume_item_by_inven(account_id, inven, raw_qty)
            row = gamedata.sell_item_row(
                sell_id=sid,
                item_type=int(owned.get("Type") or 0),
                item_id=int(owned.get("Id") or 0),
            )
            if row:
                unit = int(row.get("PriceCount") or 0)
                payout = unit * raw_qty
                ptype = int(row.get("PriceType") or 4)
            else:
                payout = raw_qty * 10
                ptype = 4
            if payout > 0:
                payouts.append({"Type": ptype, "Id": 0, "Count": max(1, payout)})
        from domain import mission_tracker
        mission_tracker.safe_record(account_id, 212, 1)
        return grant_rewards(account_id, payouts, source=f"shop_sell shop={shop_id}") if payouts else empty_bundle()


def list_shop_favorites(account_id: int) -> list[dict]:
    from store import repo
    sec = repo.get_section(account_id, "shop:favorites") or []
    by_shop: dict[int, list[int]] = {}
    for x in sec:
        if not isinstance(x, dict):
            continue
        sid = int(x.get("ShopId") or 0)
        pids = x.get("ProductId")
        if isinstance(pids, list):
            arr = [int(p) for p in pids if int(p)]
        elif pids:
            arr = [int(pids)]
        else:
            arr = []
        cur = by_shop.setdefault(sid, [])
        for p in arr:
            if p not in cur:
                cur.append(p)
    return [{"ShopId": sid, "ProductId": sorted(pids)} for sid, pids in sorted(by_shop.items()) if pids]


def shop_favorite_save(account_id: int, shop_id: int, product_id: int, is_add: bool) -> list[dict]:
    from store import repo
    sid, pid = int(shop_id or 0), int(product_id or 0)
    with UnitOfWork(account_id):
        cur = list_shop_favorites(account_id)
        by_shop = {int(x["ShopId"]): list(x.get("ProductId") or []) for x in cur}
        arr = by_shop.setdefault(sid, [])
        if is_add:
            if pid and pid not in arr:
                arr.append(pid)
        else:
            by_shop[sid] = [p for p in arr if p != pid]
        out = [{"ShopId": k, "ProductId": sorted(v)} for k, v in sorted(by_shop.items()) if v]
        repo.save_section(account_id, "shop:favorites", out)
        return out


def shop_favorite_migration(account_id: int, favorites: list[dict]) -> list[dict]:
    from store import repo
    clean: list[dict] = []
    for x in (favorites or []):
        if not isinstance(x, dict):
            continue
        pids = x.get("ProductId")
        arr = [int(p) for p in pids if int(p)] if isinstance(pids, list) else ([int(pids)] if pids else [])
        clean.append({"ShopId": int(x.get("ShopId") or 0), "ProductId": sorted(set(arr))})
    with UnitOfWork(account_id):
        repo.save_section(account_id, "shop:favorites", clean)
    return clean


def resolve_content_open_ticket(req_type: int) -> int:
    """根据 ContentOpenRequest.Type 映射到待发放的 ContentTicket Id。"""
    t = int(req_type or 0)
    if t == 1:
        # FriendshipUIBase 访问亲密度系统时发起 ContentOpenRequest(Type=1) -> TicketId=42
        return 42
    rows = gamedata.content_open_catalog()
    for r in rows:
        if int(r.get("TicketId") or 0) == t:
            return t
    matches = [r for r in rows if int(r.get("GroupId") or 0) == t and int(r.get("TicketId") or 0) > 0]
    if len(matches) == 1:
        return int(matches[0]["TicketId"])
    return 0


def get_content_open_status(account_id: int) -> dict:
    import live_ops
    co = live_ops.get_content_open_config()
    owned_tickets: dict[str, dict] = {}
    for it in economy_repo.list_items(account_id):
        if int(it.get("Type") or 0) == REWARD_TYPE_CONTENT_TICKET:
            tid = int(it.get("Id") or 0)
            if tid > 0:
                owned_tickets[str(tid)] = {
                    "Count": max(1, int(it.get("Count") or 1)),
                    "ExpiryTime": int(it.get("ExpiryTime") or SENTINEL_EXPIRY),
                }
    lock_set = {int(x) for x in (co.get("force_lock_tickets") or []) if int(x) > 0}
    open_set = {int(x) for x in (co.get("force_open_tickets") or []) if int(x) > 0}
    if co.get("unlock_all_features"):
        open_set.update(gamedata.content_open_preset_tickets("all_permanent"))
    effective = sorted(({int(k) for k in owned_tickets} - (lock_set - open_set)) | open_set)
    return {
        "config": co,
        "owned_tickets": owned_tickets,
        "effective_tickets": effective,
        "catalog": gamedata.content_open_catalog(),
    }


def set_account_content_tickets(account_id: int, ticket_ids: list[int], unlocked: bool, *,
                                days: int = 365) -> dict:
    tids = sorted({int(x) for x in (ticket_ids or []) if int(x) > 0})
    timed_set = gamedata.content_open_timed_tickets()
    d = max(1, int(days or 365))
    timed_exp = _now_ms() + d * 86400 * 1000
    with UnitOfWork(account_id):
        for tid in tids:
            if unlocked:
                exp = timed_exp if tid in timed_set else SENTINEL_EXPIRY
                economy_repo.upsert_content_ticket(
                    account_id, tid, exp,
                    next_inven_fn=lambda: account_repo.next_inven_index(account_id),
                )
            else:
                economy_repo.delete_item(account_id, REWARD_TYPE_CONTENT_TICKET, tid)
    return get_content_open_status(account_id)


def apply_content_open_preset(account_id: int, preset: str, *, scope: str = "account",
                              via_mail: bool = False, days: int = 365) -> dict:
    import live_ops
    from domain import mail_shop
    p = str(preset or "").strip().lower()
    sc = str(scope or "account").strip().lower()

    if sc == "global":
        if p == "reset_story":
            live_ops.save_content_open_config({
                "unlock_all_features": False,
                "force_open_tickets": [],
                "force_lock_tickets": [],
            })
        elif p == "all_permanent":
            live_ops.save_content_open_config({"unlock_all_features": True})
        else:
            tids = gamedata.content_open_preset_tickets(p)
            cur = live_ops.get_content_open_config()
            merged = sorted(set(int(x) for x in (cur.get("force_open_tickets") or [])) | set(tids))
            live_ops.save_content_open_config({"force_open_tickets": merged})
        return get_content_open_status(account_id)

    if p == "reset_story":
        all_tids = sorted({int(r["TicketId"]) for r in gamedata.content_open_catalog() if int(r.get("TicketId") or 0) > 0})
        return set_account_content_tickets(account_id, all_tids, False)

    tids = gamedata.content_open_preset_tickets(p)
    if via_mail and tids:
        items = [{"Type": REWARD_TYPE_CONTENT_TICKET, "Id": tid, "Count": 1} for tid in tids]
        label_map = {
            "core_ui": "核心功能全开",
            "all_packs": "全部内容包与狩猎场",
            "all_monthly": "全部月卡签到",
            "all_permanent": "全部常驻功能节点",
        }
        mail_shop.send_admin_mail(
            account_id,
            {"title": f"功能开放：{label_map.get(p, p)}（共 {len(tids)} 项）", "items": items},
        )
        return get_content_open_status(account_id)

    return set_account_content_tickets(account_id, tids, True, days=days)

