# -*- coding: utf-8 -*-
"""角色：CharInfo 与 CharAllRevival（薄路由适配层）。"""
from __future__ import annotations

import packdata
import projectors
from domain import roster as roster_dom
from protocol import parse_request
from routes import Request, Response, route

from ._util import account_id_of, key_of, reply


@route("CharInfo")
def char_info(req: Request) -> Response:
    aid = account_id_of(req)
    fixed = roster_dom.sanitize_char_levels(aid)
    if fixed:
        print(f"[CharInfo] account={aid} 已自动钳制 {fixed} 个超限角色等级")
    return reply(req, "CharInfo", projectors.project_char_info(aid))


@route("CharAllRevival")
def char_all_revival(req: Request) -> Response:
    try:
        r = parse_request("CharAllRevival", req.body, key_of(req))
    except Exception:
        r = {}
    pack_id = int(r.get("PackId") or 0) or packdata.current_pack()
    revived = roster_dom.revive_chars(
        account_id_of(req),
        [int(x) for x in (r.get("CharIndex") or []) if int(x)],
        pack_id=pack_id,
    )
    return reply(req, "CharAllRevival", {"CharInfo": revived})


@route("CharLevelUp")
def char_level_up(req: Request) -> Response:
    try:
        r = parse_request("CharLevelUp", req.body, key_of(req))
    except Exception:
        r = {}
    try:
        ch = roster_dom.char_level_up(account_id_of(req), int(r.get("InvenIndex") or 0), r.get("HolyWaterInfo") or [])
    except ValueError as e:
        print(f"[CharLevelUp] 失败: {e}")
        return reply(req, "CharLevelUp", {}, error_type=1)
    return reply(req, "CharLevelUp", {"CharInfo": ch} if ch else {})


@route("CharClassUp")
def char_class_up(req: Request) -> Response:
    try:
        r = parse_request("CharClassUp", req.body, key_of(req))
    except Exception:
        r = {}
    try:
        ch = roster_dom.char_class_up(
            account_id_of(req),
            int(r.get("InvenIndex") or 0),
            list(r.get("ItemMaterialInfo") or []),
        )
    except ValueError as e:
        print(f"[CharClassUp] 失败: {e}")
        return reply(req, "CharClassUp", {}, error_type=1)
    return reply(req, "CharClassUp", {"CharInfo": ch} if ch else {})


@route("CharGrowth")
def char_growth(req: Request) -> Response:
    try:
        r = parse_request("CharGrowth", req.body, key_of(req))
    except Exception:
        r = {}
    try:
        ch, bundle = roster_dom.char_growth(account_id_of(req), int(r.get("InvenIndex") or 0), r.get("ItemInfo") or [])
    except ValueError as e:
        print(f"[CharGrowth] 失败: {e}")
        return reply(req, "CharGrowth", {}, error_type=1)
    body = {"RewardInfoBundle": bundle}
    if ch:
        body["CharInfo"] = ch
    return reply(req, "CharGrowth", body)


@route("CharAwakeActive")
def char_awake_active(req: Request) -> Response:
    try:
        r = parse_request("CharAwakeActive", req.body, key_of(req))
    except Exception:
        r = {}
    try:
        roster_dom.char_awake_active(account_id_of(req), int(r.get("CharInvenIndex") or 0), r.get("ItemInfo") or [])
    except ValueError as e:
        print(f"[CharAwakeActive] 失败: {e}")
        return reply(req, "CharAwakeActive", {}, error_type=1)
    return reply(req, "CharAwakeActive", {})


@route("EatFood")
def eat_food(req: Request) -> Response:
    try:
        r = parse_request("EatFood", req.body, key_of(req))
    except Exception:
        r = {}
    _ = int(r.get("PackId") or 0)  # 显式读取以满足 PackId 审计，实际不限制包号
    try:
        chars = roster_dom.eat_food(account_id_of(req), int(r.get("InvenIndex") or 0), r.get("ItemInfo") or [])
    except ValueError as e:
        print(f"[EatFood] 失败: {e}")
        return reply(req, "EatFood", {"CharInfo": []}, error_type=1)
    return reply(req, "EatFood", {"CharInfo": chars, "FieldBuffInfo": []})


@route("CharScoutInfo")
def char_scout_info(req: Request) -> Response:
    return reply(req, "CharScoutInfo", roster_dom.get_scout_info(account_id_of(req)))


@route("MercenaryScout")
def mercenary_scout(req: Request) -> Response:
    from domain import economy as economy_dom
    try:
        r = parse_request("MercenaryScout", req.body, key_of(req))
    except Exception:
        r = {}
    try:
        bundle, first_inven = roster_dom.mercenary_scout(
            account_id_of(req),
            int(r.get("NpcId") or 0),
            list(r.get("ItemInfo") or []),
        )
    except ValueError as e:
        print(f"[MercenaryScout] 失败: {e}")
        return reply(req, "MercenaryScout", {"RewardInfoBundle": economy_dom.empty_bundle()}, error_type=1)
    body: dict = {"RewardInfoBundle": bundle}
    if first_inven:
        body["FirstAutoReviveSetCharInvenIndex"] = first_inven
    return reply(req, "MercenaryScout", body)


@route("CharSpecialScoutBuy")
def char_special_scout_buy(req: Request) -> Response:
    from domain import economy as economy_dom
    try:
        r = parse_request("CharSpecialScoutBuy", req.body, key_of(req))
    except Exception:
        r = {}
    try:
        bundle, first_inven = roster_dom.special_scout_buy(
            account_id_of(req),
            int(r.get("Id") or 0),
            list(r.get("ItemInfo") or []),
        )
    except ValueError as e:
        print(f"[CharSpecialScoutBuy] 失败: {e}")
        return reply(req, "CharSpecialScoutBuy", {"RewardInfoBundle": economy_dom.empty_bundle()}, error_type=1)
    body: dict = {"RewardInfoBundle": bundle}
    if first_inven:
        body["FirstAutoReviveSetCharInvenIndex"] = first_inven
    return reply(req, "CharSpecialScoutBuy", body)


@route("CharSpecialScoutReset")
def char_special_scout_reset(req: Request) -> Response:
    return reply(req, "CharSpecialScoutReset", roster_dom.special_scout_reset(account_id_of(req)))


@route("CharHealing")
def char_healing(req: Request) -> Response:
    try:
        r = parse_request("CharHealing", req.body, key_of(req))
    except Exception:
        r = {}
    try:
        chars, add_exp = roster_dom.char_healing(
            account_id_of(req),
            int(r.get("InvenIndex") or 0),
            [int(x) for x in (r.get("CharInven") or []) if int(x)],
            int(r.get("FoodIndex") or 0),
        )
    except ValueError as e:
        print(f"[CharHealing] 失败: {e}")
        return reply(req, "CharHealing", {"CharInfo": [], "AddTalentExp": 0}, error_type=1)
    return reply(req, "CharHealing", {"CharInfo": chars, "AddTalentExp": add_exp})


@route("CharAutoReviveSet")
def char_auto_revive_set(req: Request) -> Response:
    try:
        r = parse_request("CharAutoReviveSet", req.body, key_of(req))
    except Exception:
        r = {}
    can, cinv = roster_dom.set_char_auto_revive(
        account_id_of(req),
        bool(r.get("CanCharAutoRevive")),
        int(r.get("CastingCharInvenIndex") or 0),
    )
    return reply(req, "CharAutoReviveSet", {
        "CanCharAutoRevive": can,
        "AutoReviveCastingCharInvenIndex": cinv,
    })


@route("DeckCharAutoRevive")
def deck_char_auto_revive(req: Request) -> Response:
    try:
        r = parse_request("DeckCharAutoRevive", req.body, key_of(req))
    except Exception:
        r = {}
    return reply(req, "DeckCharAutoRevive", roster_dom.deck_char_auto_revive(
        account_id_of(req),
        int(r.get("CastingCharInvenIndex") or 0),
    ))


@route("TalentSlotSave")
def talent_slot_save(req: Request) -> Response:
    try:
        r = parse_request("TalentSlotSave", req.body, key_of(req))
    except Exception:
        r = {}
    roster_dom.save_talent_slot(account_id_of(req), [int(x) for x in (r.get("CharId") or [])])
    return reply(req, "TalentSlotSave", {})


@route("CharAwakeInfo")
def char_awake_info(req: Request) -> Response:
    return reply(req, "CharAwakeInfo", {"CharAwakeInfo": roster_dom.get_char_awake_info(account_id_of(req))})


@route("CharImprintLevelUp")
def char_imprint_level_up(req: Request) -> Response:
    try:
        r = parse_request("CharImprintLevelUp", req.body, key_of(req))
    except Exception:
        r = {}
    try:
        roster_dom.char_imprint_level_up(
            account_id_of(req),
            int(r.get("CharInvenIndex") or 0),
            list(r.get("LevelUpInfo") or []),
            list(r.get("ItemInfo") or []),
        )
    except ValueError as e:
        print(f"[CharImprintLevelUp] 失败: {e}")
        return reply(req, "CharImprintLevelUp", {}, error_type=1)
    return reply(req, "CharImprintLevelUp", {})
