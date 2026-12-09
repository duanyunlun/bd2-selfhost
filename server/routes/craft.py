# -*- coding: utf-8 -*-
"""料理与配方路由。"""
from __future__ import annotations

import packdata
import projectors
from domain import economy as economy_dom
from protocol import parse_request
from routes import Request, Response, route

from ._util import account_id_of, key_of, reply


@route("RecipeInfo")
def recipe_info(req: Request) -> Response:
    try:
        r = parse_request("RecipeInfo", req.body, key_of(req))
    except Exception:
        r = {}
    seq = int(r.get("Seq") or 0)
    _ = int(r.get("PackId") or 0)  # 保留字段校验以便 packId 审计识别
    return reply(req, "RecipeInfo", projectors.project_recipe_info(account_id_of(req), seq))


@route("Cooking")
def cooking(req: Request) -> Response:
    try:
        r = parse_request("Cooking", req.body, key_of(req))
    except Exception:
        r = {}
    inven = int(r.get("InvenIndex") or 0)
    recipe_id = int(r.get("RecipeId") or 0)
    count = int(r.get("CookingCount") or 1)
    try:
        items, add_exp = economy_dom.cook(account_id_of(req), inven, recipe_id, count)
    except ValueError as e:
        print(f"[Cooking] 制作失败 recipe={recipe_id}: {e}")
        return reply(req, "Cooking", {"ItemInfo": [], "AddTalentExp": 0}, error_type=1)
    return reply(req, "Cooking", {"ItemInfo": items, "AddTalentExp": add_exp})


@route("CookingResearch")
def cooking_research(req: Request) -> Response:
    try:
        r = parse_request("CookingResearch", req.body, key_of(req))
    except Exception:
        r = {}
    inven = int(r.get("InvenIndex") or 0)
    recipe_id = int(r.get("RecipeId") or 0)
    try:
        item = economy_dom.cooking_research(account_id_of(req), inven, recipe_id)
    except ValueError as e:
        print(f"[CookingResearch] 研发失败 recipe={recipe_id}: {e}")
        return reply(req, "CookingResearch", {}, error_type=1)
    return reply(req, "CookingResearch", {"ItemInfo": item} if item else {})


@route("Alchemy", "AlchemyBatch")
def alchemy(req: Request) -> Response:
    ep = req.endpoint
    try:
        r = parse_request(ep, req.body, key_of(req))
    except Exception:
        r = {}
    inven = int(r.get("InvenIndex") or 0)
    alchemy_id = int(r.get("AlchemyId") or 0)
    count = int(r.get("AlchemyCount") or 1)
    try:
        items, add_exp = economy_dom.alchemy(account_id_of(req), inven, alchemy_id, count)
    except ValueError as e:
        print(f"[{ep}] 失败 id={alchemy_id}: {e}")
        return reply(req, ep, {"ItemInfo": [], "AddTalentExp": 0}, error_type=1)
    return reply(req, ep, {"ItemInfo": items, "AddTalentExp": add_exp})


@route("TalentSkillUse")
def talent_skill_use(req: Request) -> Response:
    try:
        r = parse_request("TalentSkillUse", req.body, key_of(req))
    except Exception:
        r = {}
    inven = int(r.get("InvenIndex") or 0)
    obj_ids = [int(x) for x in (r.get("ObjectId") or []) if int(x)]
    try:
        res = economy_dom.talent_skill_use(account_id_of(req), inven, obj_ids, pack_id=packdata.current_pack())
    except ValueError as e:
        print(f"[TalentSkillUse] 失败: {e}")
        return reply(req, "TalentSkillUse", {"IsSuccess": False}, error_type=1)
    return reply(req, "TalentSkillUse", res)


@route("TalentSkillUpgrade")
def talent_skill_upgrade(req: Request) -> Response:
    try:
        r = parse_request("TalentSkillUpgrade", req.body, key_of(req))
    except Exception:
        r = {}
    inven = int(r.get("InvenIndex") or 0)
    try:
        items = economy_dom.talent_skill_upgrade(
            account_id_of(req),
            inven,
            list(r.get("ItemInfo") or []),
        )
    except ValueError as e:
        print(f"[TalentSkillUpgrade] 失败: {e}")
        return reply(req, "TalentSkillUpgrade", {"ItemInfo": []}, error_type=1)
    return reply(req, "TalentSkillUpgrade", {"ItemInfo": items})
