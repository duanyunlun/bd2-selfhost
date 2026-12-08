# -*- coding: utf-8 -*-
"""背包道具：ItemInfo（薄路由适配层）。"""
from __future__ import annotations

import copy
import time

import projectors
from domain import economy as economy_dom
from protocol import parse_request
from routes import Request, Response, route
from store import repo
from store.repos import economy_repo
from templates import templates

from ._util import account_id_of, key_of, reply


@route("ItemInfo")
def item_info(req: Request) -> Response:
    return reply(req, "ItemInfo", projectors.project_item_info(account_id_of(req)))


@route("UseResourceItem")
def use_resource_item(req: Request) -> Response:
    try:
        r = parse_request("UseResourceItem", req.body, key_of(req))
    except Exception:
        r = {}
    inven = int(r.get("InvenIndex") or 0)
    cnt = int(r.get("UseCount") or 1)
    sel = int(r.get("SelectValue") or 0)
    try:
        bundle = economy_dom.use_resource_item(account_id_of(req), inven, cnt, sel)
    except ValueError as e:
        print(f"[UseResourceItem] 使用失败 inven={inven}: {e}")
        return reply(req, "UseResourceItem", {"RewardInfoBundle": economy_dom.empty_bundle()}, error_type=1)
    return reply(req, "UseResourceItem", {"RewardInfoBundle": bundle})


@route("ItemLock")
def item_lock(req: Request) -> Response:
    try:
        r = parse_request("ItemLock", req.body, key_of(req))
    except Exception:
        r = {}
    economy_dom.item_lock(account_id_of(req), list(r.get("ItemLockInfo") or []))
    return reply(req, "ItemLock", {})


@route("ItemDump")
def item_dump(req: Request) -> Response:
    try:
        r = parse_request("ItemDump", req.body, key_of(req))
    except Exception:
        r = {}
    try:
        economy_dom.item_dump(account_id_of(req), r.get("ItemInfo") or {})
    except ValueError as e:
        print(f"[ItemDump] 失败: {e}")
        return reply(req, "ItemDump", {}, error_type=1)
    return reply(req, "ItemDump", {})


@route("ItemStorageInfo")
def item_storage_info(req: Request) -> Response:
    return reply(req, "ItemStorageInfo", {"ItemInfo": economy_dom.list_item_storage(account_id_of(req))})


@route("ItemStoragePut")
def item_storage_put(req: Request) -> Response:
    try:
        r = parse_request("ItemStoragePut", req.body, key_of(req))
    except Exception:
        r = {}
    try:
        items = economy_dom.item_storage_put(account_id_of(req), r.get("ItemInfo") or {})
    except ValueError as e:
        print(f"[ItemStoragePut] 失败: {e}")
        return reply(req, "ItemStoragePut", {"ItemInfo": []}, error_type=1)
    return reply(req, "ItemStoragePut", {"ItemInfo": items})


@route("ItemStorageOut")
def item_storage_out(req: Request) -> Response:
    try:
        r = parse_request("ItemStorageOut", req.body, key_of(req))
    except Exception:
        r = {}
    try:
        items = economy_dom.item_storage_out(account_id_of(req), r.get("ItemInfo") or {})
    except ValueError as e:
        print(f"[ItemStorageOut] 失败: {e}")
        return reply(req, "ItemStorageOut", {"ItemInfo": []}, error_type=1)
    return reply(req, "ItemStorageOut", {"ItemInfo": items})


@route("ItemStorageUpdate")
def item_storage_update(req: Request) -> Response:
    try:
        r = parse_request("ItemStorageUpdate", req.body, key_of(req))
    except Exception:
        r = {}
    economy_dom.item_storage_update(account_id_of(req), list(r.get("ItemInfo") or []))
    return reply(req, "ItemStorageUpdate", {})


@route("StorageAddSlot")
def storage_add_slot(req: Request) -> Response:
    try:
        r = parse_request("StorageAddSlot", req.body, key_of(req))
    except Exception:
        r = {}
    economy_dom.expand_user_slot(account_id_of(req), "StorageSlot", int(r.get("AddSlot") or 0), default_base=100)
    return reply(req, "StorageAddSlot", {})


@route("PrestigeSkinInfo")
def prestige_skin_info(req: Request) -> Response:
    aid = account_id_of(req)
    base_list = list((templates.obj("PrestigeSkinInfo") or {}).get("PrestigeSkinInfo") or [])
    owned = repo.get_section(aid, "prestige:skins") or {}
    seen: dict[int, dict] = {}
    for row in base_list:
        did = int(row.get("CostumeDesignId") or 0)
        if did:
            seen[did] = copy.deepcopy(row)
    if isinstance(owned, dict):
        for row in owned.values():
            if isinstance(row, dict):
                did = int(row.get("CostumeDesignId") or 0)
                if did:
                    seen[did] = copy.deepcopy(row)
    return reply(req, "PrestigeSkinInfo", {"PrestigeSkinInfo": list(seen.values())})


@route("MyRoomItemInfo")
def my_room_item_info(req: Request) -> Response:
    aid = account_id_of(req)
    base_list = list((templates.obj("MyRoomItemInfo") or {}).get("TrophyInfo") or [])
    owned = repo.get_section(aid, "myroom:trophies") or {}
    seen: dict[int, dict] = {}
    for row in base_list:
        tid = int(row.get("Id") or 0)
        if tid:
            seen[tid] = copy.deepcopy(row)
    if isinstance(owned, dict):
        for row in owned.values():
            if isinstance(row, dict):
                tid = int(row.get("Id") or 0)
                if tid:
                    seen[tid] = copy.deepcopy(row)
    return reply(req, "MyRoomItemInfo", {"TrophyInfo": list(seen.values())})


@route("FishingItemInfo")
def fishing_item_info(req: Request) -> Response:
    aid = account_id_of(req)
    base = copy.deepcopy(templates.obj("FishingItemInfo") or {})
    rods = list(base.get("RodInfo") or [])
    rod_ids = {int(r.get("Id") or 0) for r in rods}
    items = list(base.get("ItemInfo") or [])
    item_by_id = {int(i.get("Id") or 0): i for i in items}
    now_t = int(time.time() * 1000)
    for it in economy_repo.list_items(aid):
        t = int(it.get("Type") or 0)
        iid = int(it.get("Id") or 0)
        if t == 57 and iid > 0 and iid not in rod_ids:
            rod_ids.add(iid)
            rods.append({
                "InvenIndex": int(it.get("InvenIndex") or 0),
                "Id": iid,
                "TimeValue": int(it.get("TimeValue") or now_t),
            })
        elif t == 58 and iid > 0:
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
    if not rods:
        rods.append({"InvenIndex": 2514379, "Id": 1, "TimeValue": now_t})
    base["RodInfo"] = rods
    base["ItemInfo"] = items
    base.setdefault("FishInfo", [])
    return reply(req, "FishingItemInfo", base)


@route("ContentOpen")
def content_open(req: Request) -> Response:
    try:
        r = parse_request("ContentOpen", req.body, key_of(req))
    except Exception:
        r = {}
    aid = account_id_of(req)
    req_type = int(r.get("Type") or 0)
    tid = economy_dom.resolve_content_open_ticket(req_type)
    if tid > 0 and economy_repo.item_count(aid, economy_dom.REWARD_TYPE_CONTENT_TICKET, tid) <= 0:
        bundle = economy_dom.grant_rewards(
            aid,
            [{"Type": economy_dom.REWARD_TYPE_CONTENT_TICKET, "Id": tid, "Count": 1}],
            source=f"ContentOpen type={req_type} ticket={tid}",
        )
    else:
        bundle = economy_dom.empty_bundle()
    return reply(req, "ContentOpen", {"RewardInfoBundle": bundle})
