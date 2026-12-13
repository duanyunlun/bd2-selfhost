# -*- coding: utf-8 -*-
"""装备：EquipInfo / EquipUse / EquipChange / EquipClear / EquipBatchUse / EquipLock（薄路由适配层）。"""
from __future__ import annotations

import projectors
from domain import economy as economy_dom
from protocol import parse_request
from routes import Request, Response, route

from ._util import account_id_of, parse_req_strict, reply


@route("EquipInfo")
def equip_info(req: Request) -> Response:
    return reply(req, "EquipInfo", projectors.project_equip_info(account_id_of(req)))


@route("EquipUse", "EquipChange")
def equip_use(req: Request) -> Response:
    ep = req.endpoint
    r = parse_req_strict(ep, req)
    ch = economy_dom.equip_use(
        account_id_of(req),
        int(r.get("EquipIndex") or 0),
        int(r.get("CharIndex") or 0),
    )
    return reply(req, ep, {"CharInfo": ch} if ch else {})


@route("EquipClear")
def equip_clear(req: Request) -> Response:
    r = parse_req_strict("EquipClear", req)
    ch = economy_dom.equip_clear(
        account_id_of(req),
        int(r.get("EquipIndex") or 0),
        int(r.get("CharIndex") or 0),
    )
    return reply(req, "EquipClear", {"CharInfo": ch} if ch else {})


@route("EquipBatchUse")
def equip_batch_use(req: Request) -> Response:
    r = parse_req_strict("EquipBatchUse", req)
    affected = economy_dom.equip_batch_use(account_id_of(req), r.get("EquipBatchInfo") or [])
    return reply(req, "EquipBatchUse", {"CharInfo": affected})


@route("EquipLock")
def equip_lock(req: Request) -> Response:
    r = parse_req_strict("EquipLock", req)
    economy_dom.equip_lock(
        account_id_of(req),
        int(r.get("InvenIndex") or 0),
        int(r.get("LockFlag") or 0),
    )
    return reply(req, "EquipLock", {})


@route("EquipMaking")
def equip_making(req: Request) -> Response:
    r = parse_req_strict("EquipMaking", req)
    try:
        equips, add_exp = economy_dom.equip_making(
            account_id_of(req),
            int(r.get("InvenIndex") or 0),
            int(r.get("MakingId") or 0),
            int(r.get("MakingCount") or 1),
        )
    except ValueError as e:
        print(f"[EquipMaking] 失败: {e}")
        return reply(req, "EquipMaking", {"EquipInfo": [], "AddTalentExp": 0}, error_type=1)
    return reply(req, "EquipMaking", {"EquipInfo": equips, "AddTalentExp": add_exp})


@route("EquipUpgrade")
def equip_upgrade(req: Request) -> Response:
    r = parse_req_strict("EquipUpgrade", req)
    try:
        res = economy_dom.equip_upgrade(account_id_of(req), int(r.get("InvenIndex") or 0), max_tries=1)
    except ValueError as e:
        print(f"[EquipUpgrade] 失败: {e}")
        return reply(req, "EquipUpgrade", {"ResultType": 4}, error_type=1)
    body = {"EquipInfo": res["EquipInfo"], "ResultType": int(res["ResultType"])}
    if res.get("CharInfo"):
        body["CharInfo"] = res["CharInfo"]
    return reply(req, "EquipUpgrade", body)


@route("EquipSequenceUpgrade")
def equip_sequence_upgrade(req: Request) -> Response:
    r = parse_req_strict("EquipSequenceUpgrade", req)
    try:
        res = economy_dom.equip_upgrade(
            account_id_of(req),
            int(r.get("InvenIndex") or 0),
            target_level=int(r.get("UpgradeTargetLevel") or 0),
            max_tries=int(r.get("UpgradeCount") or 0),
            gold_limit=int(r.get("UpgradeGoldLimit") or 0),
        )
    except ValueError as e:
        print(f"[EquipSequenceUpgrade] 失败: {e}")
        return reply(req, "EquipSequenceUpgrade", {"ResultType": 4}, error_type=1)
    return reply(req, "EquipSequenceUpgrade", {k: v for k, v in res.items() if v is not None})


@route("EquipSmelting")
def equip_smelting(req: Request) -> Response:
    r = parse_req_strict("EquipSmelting", req)
    try:
        res = economy_dom.equip_smelting(account_id_of(req), int(r.get("InvenIndex") or 0), max_tries=1)
    except ValueError as e:
        print(f"[EquipSmelting] 失败: {e}")
        return reply(req, "EquipSmelting", {"ResultType": 4}, error_type=1)
    body = {
        "EquipInfo": res["EquipInfo"],
        "ResultType": int(res["ResultType"]),
        "ResultGrade": res["ResultGrade"],
        "EquipMileageExchangeGage": int(res["EquipMileageExchangeGage"]),
        "RewardInfoBundle": res["RewardInfoBundle"],
    }
    if res.get("CharInfo"):
        body["CharInfo"] = res["CharInfo"]
    return reply(req, "EquipSmelting", body)


@route("EquipSequenceSmelting")
def equip_sequence_smelting(req: Request) -> Response:
    r = parse_req_strict("EquipSequenceSmelting", req)
    try:
        res = economy_dom.equip_smelting(
            account_id_of(req),
            int(r.get("InvenIndex") or 0),
            max_tries=int(r.get("SmeltingCount") or 1),
            target_score=int(r.get("TargetScore") or 0),
        )
    except ValueError as e:
        print(f"[EquipSequenceSmelting] 失败: {e}")
        return reply(req, "EquipSequenceSmelting", {"ResultType": 4}, error_type=1)
    return reply(req, "EquipSequenceSmelting", {k: v for k, v in res.items() if v is not None})


@route("EquipBreak")
def equip_break(req: Request) -> Response:
    r = parse_req_strict("EquipBreak", req)
    invens = [int(x) for x in (r.get("InvenIndex") or []) if int(x)]
    bundle = economy_dom.equip_break(account_id_of(req), invens)
    return reply(req, "EquipBreak", {"RewardInfoBundle": bundle})


@route("EquipOptionReRoll")
def equip_option_reroll(req: Request) -> Response:
    r = parse_req_strict("EquipOptionReRoll", req)
    try:
        new_main, new_sub = economy_dom.equip_option_reroll(
            account_id_of(req),
            int(r.get("EquipInvenIndex") or 0),
            list(r.get("MainOptLock") or []),
            list(r.get("SubOptLock") or []),
            list(r.get("ConsumeItem") or []),
        )
    except ValueError as e:
        print(f"[EquipOptionReRoll] 失败: {e}")
        return reply(req, "EquipOptionReRoll", {"MainOption": [], "SubOption": []}, error_type=1)
    return reply(req, "EquipOptionReRoll", {"MainOption": new_main, "SubOption": new_sub})


@route("EquipOptionReRollConfirm")
def equip_option_reroll_confirm(req: Request) -> Response:
    r = parse_req_strict("EquipOptionReRollConfirm", req)
    eq, ch = economy_dom.equip_option_reroll_confirm(
        account_id_of(req),
        int(r.get("EquipInvenIndex") or 0),
        bool(r.get("IsConfirm", True)),
    )
    body: dict = {}
    if eq:
        body["EquipInfo"] = eq
    if ch:
        body["CharInfo"] = ch
    return reply(req, "EquipOptionReRollConfirm", body)


@route("EquipMarkSet")
def equip_mark_set(req: Request) -> Response:
    r = parse_req_strict("EquipMarkSet", req)
    economy_dom.equip_mark_set(
        account_id_of(req),
        int(r.get("EquipInvenIndex") or 0),
        str(r.get("Mark") or ""),
    )
    return reply(req, "EquipMarkSet", {})


@route("EquipMarkDelete")
def equip_mark_delete(req: Request) -> Response:
    r = parse_req_strict("EquipMarkDelete", req)
    economy_dom.equip_mark_delete(account_id_of(req), int(r.get("EquipInvenIndex") or 0))
    return reply(req, "EquipMarkDelete", {})


@route("EquipAddSlot")
def equip_add_slot(req: Request) -> Response:
    r = parse_req_strict("EquipAddSlot", req)
    economy_dom.expand_user_slot(account_id_of(req), "EquipSlot", int(r.get("AddSlot") or 0), default_base=100)
    return reply(req, "EquipAddSlot", {})


@route("EquipStorageInfo")
def equip_storage_info(req: Request) -> Response:
    return reply(req, "EquipStorageInfo", {"EquipInfo": economy_dom.list_equip_storage(account_id_of(req))})


@route("EquipStoragePut")
def equip_storage_put(req: Request) -> Response:
    r = parse_req_strict("EquipStoragePut", req)
    try:
        eq = economy_dom.equip_storage_put(account_id_of(req), r.get("EquipInfo") or {})
    except ValueError as e:
        print(f"[EquipStoragePut] 失败: {e}")
        return reply(req, "EquipStoragePut", {"EquipInfo": {}}, error_type=1)
    return reply(req, "EquipStoragePut", {"EquipInfo": eq or {}})


@route("EquipStorageOut")
def equip_storage_out(req: Request) -> Response:
    r = parse_req_strict("EquipStorageOut", req)
    try:
        eq = economy_dom.equip_storage_out(account_id_of(req), r.get("EquipInfo") or {})
    except ValueError as e:
        print(f"[EquipStorageOut] 失败: {e}")
        return reply(req, "EquipStorageOut", {"EquipInfo": {}}, error_type=1)
    return reply(req, "EquipStorageOut", {"EquipInfo": eq or {}})


@route("EquipStorageAddSlot")
def equip_storage_add_slot(req: Request) -> Response:
    r = parse_req_strict("EquipStorageAddSlot", req)
    economy_dom.expand_user_slot(account_id_of(req), "EquipStorageSlot", int(r.get("AddSlot") or 0), default_base=100)
    return reply(req, "EquipStorageAddSlot", {})
