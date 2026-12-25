# -*- coding: utf-8 -*-
"""声明式 CRUD 路由引擎：按 account_id 将外围 Info/Save/Update 接口持久化到 SQLite section 表。

覆盖三类纯状态持久化模型（均在注册时自动跳过已有专用领域路由的端点）：
1. scoped_set_add : 按作用域字段（如 PackId）累加去重 ID 列表（如 WaypointSave -> WaypointInfo）；
2. kv_fields      : 将 Save 请求里指定字段直接持久化并在 Info 原样回放（支持 Save->Info 字段名映射与非空子消息预水合）；
3. slot_map       : 将 Save 请求里携带单条槽位/预设对象按主键（Slot/Id）写入字典表并在 Info 排序返回数组。
"""
from __future__ import annotations

import copy

import protocol
from protocol import parse_request
from routes import ROUTES, Request, Response, route
from store import repo
from store.repos import economy_repo, world_repo
from store.uow import UnitOfWork

from ._util import account_id_of, key_of, parse_req_optional, reply

# 只放已核对好 Req/Resp 字段契约、无经济发奖/复杂状态机副作用的外围持久化接口
SCOPED_SET_SPECS: list[dict] = []

KV_FIELD_SPECS: list[dict] = [
    {
        "info_ep": "BattleRecordInfo",
        "save_ep": "BattleRecordSave",
        "section": "crud:battle_record",
        "save_to_info": {
            "BattleMode": "BattleMode",
            "ContentId": "ContentId",
            "RecordHistory": "RecordHistory",
            "HighestDamage": "HighestDamage",
        },
        "info_defaults": {
            "RecordHistory": {},
            "CodeInfo": [],
        },
    },
    {
        "info_ep": "BattleReplayInfo",
        "save_ep": "BattleReplaySave",
        "section": "crud:battle_replay",
        "save_to_info": {
            "BattleMode": "BattleMode",
            "ContentId": "ContentId",
            "ReplayHistory": "ReplayHistory",
            "HighestDamage": "HighestDamage",
        },
        "info_defaults": {
            "ReplayHistory": {},
        },
    },
    {
        "info_ep": "GuildRaidDeckInfo",
        "save_ep": "GuildRaidDeckSave",
        "section": "crud:guild_raid_deck",
        "save_to_info": {
            "DeckInfo": "DeckInfo",
            "SupporterDeckInfo": "SupporterDeckInfo",
            "DeckCostumeSettingInfo": "DeckCostumeSettingInfo",
        },
        "info_defaults": {
            "DeckInfo": [],
            "SupporterDeckInfo": [],
            "DeckCostumeSettingInfo": [],
        },
    },
    {
        "info_ep": "GuildNoticeInfo",
        "save_ep": "GuildNoticeUpdate",
        "section": "crud:guild_notice",
        "save_to_info": {"Notice": "Notice"},
        "info_defaults": {"Notice": ""},
    },
    {
        "info_ep": "MonsterHuntDeckInfo",
        "save_ep": "MonsterHuntDeckSave",
        "section": "crud:monster_hunt_deck",
        "save_to_info": {
            "MonsterHuntDeckInfo": "MonsterHuntDeckInfo",
            "DeckCostumeSettingInfo": "DeckCostumeSettingInfo",
        },
        "info_defaults": {
            "MonsterHuntDeckInfo": [],
            "DeckCostumeSettingInfo": [],
        },
    },
    {
        "info_ep": "IbDeckInfo",
        "save_ep": "IbDeckSave",
        "section": "crud:ib_deck",
        "save_to_info": {"DeckInfo": "DeckInfo"},
        "info_defaults": {"DeckInfo": []},
    },
    {
        "info_ep": "ColosseumDeckInfo",
        "save_ep": "ColosseumDeckSave",
        "section": "crud:colosseum_deck",
        "save_to_info": {
            "DeckInfo": "DeckInfo",
            "ContentsItemInfo": "DeckItemInfo",
        },
        "info_defaults": {"DeckInfo": [], "DeckItemInfo": []},
    },
    {
        "info_ep": "TotalWarDeckInfo",
        "save_ep": "TotalWarDeckSave",
        "section": "crud:total_war_deck",
        "save_to_info": {
            "DeckInfo": "DeckInfo",
            "ContentsItemInfo": "ContentsItemInfo",
        },
        "info_defaults": {"DeckInfo": [], "ContentsItemInfo": []},
    },
    {
        "info_ep": "AvatarShopWishListInfo",
        "save_ep": "AvatarShopWishListSave",
        "section": "crud:avatar_wishlist",
        "save_to_info": {"ShopId": "ShopId"},
        "info_defaults": {"ShopId": []},
    },
    {
        "info_ep": "AvatarInfo",
        "save_ep": "AvatarSave",
        "section": "crud:avatar",
        "save_to_info": {"AvatarUseInfo": "AvatarUseInfo"},
        "info_defaults": {
            "AvatarUseInfo": protocol.fill_defaults("AvatarUseDBInfo"),
            "ItemInfo": [],
        },
    },
]

SLOT_MAP_SPECS: list[dict] = [
    {
        "info_ep": "MonsterHuntPresetInfo",
        "save_ep": "MonsterHuntPresetSave",
        "section": "crud:monster_hunt_preset",
        "save_item_field": "PresetInfo",
        "info_list_field": "PresetInfo",
        "key_field": "Slot",
    },
    {
        "info_ep": "ColosseumPresetInfo",
        "save_ep": "ColosseumPresetSave",
        "section": "crud:colosseum_preset",
        "save_item_field": "PresetInfo",
        "info_list_field": "PresetInfo",
        "key_field": "Slot",
    },
    {
        "info_ep": "TotalWarDeckPresetInfo",
        "save_ep": "TotalWarDeckPresetSave",
        "section": "crud:total_war_preset",
        "save_item_field": "PresetInfo",
        "info_list_field": "PresetInfo",
        "key_field": "Slot",
    },
    {
        "info_ep": "IdCardPresetInfo",
        "save_ep": "IdCardPresetSave",
        "section": "crud:id_card_preset",
        "save_item_field": "PresetInfo",
        "info_list_field": "PresetInfo",
        "key_field": "Id",
    },
]


def _safe_req(ep: str, req: Request) -> dict:
    return parse_req_optional(ep, req)


def _load_dict(aid: int, section: str) -> dict:
    d = repo.get_section(aid, section)
    return dict(d) if isinstance(d, dict) else {}


def _make_scoped_set_save(spec: dict):
    ep = spec["save_ep"]
    sec = spec["section"]
    scope_f = spec["scope_field"]
    item_f = spec["item_field"]
    def_scope = int(spec.get("default_scope") or 1)

    def _handler(req: Request) -> Response:
        aid = account_id_of(req)
        r = _safe_req(ep, req)
        scope = str(int(r.get(scope_f) or 0) or def_scope)
        val = int(r.get(item_f) or 0)
        if val:
            with UnitOfWork(aid):
                cur = _load_dict(aid, sec)
                arr = [int(x) for x in (cur.get(scope) or [])]
                if val not in arr:
                    arr.append(val)
                    cur[scope] = sorted(arr)
                    repo.save_section(aid, sec, cur)
        return reply(req, ep, {})

    return _handler


def _make_kv_handlers(spec: dict):
    info_ep = spec["info_ep"]
    save_ep = spec["save_ep"]
    sec = spec["section"]
    s2i = spec["save_to_info"]
    defaults = spec.get("info_defaults") or {}

    def _info(req: Request) -> Response:
        aid = account_id_of(req)
        stored = _load_dict(aid, sec)
        out = copy.deepcopy(defaults)
        for k, v in stored.items():
            out[k] = copy.deepcopy(v)
        if info_ep == "AvatarInfo":
            use_info = dict(out.get("AvatarUseInfo") or {})
            if int(use_info.get("UseCharId") or 0) <= 0 and (
                world_repo.get_pack(aid, 3010)
                or world_repo.get_pack(aid, 3009)
                or world_repo.get_pack(aid, 3011)
            ):
                use_info["UseCharId"] = 1
                if int(use_info.get("UseHairId") or 0) <= 0:
                    use_info["UseHairId"] = 10001
                if int(use_info.get("UseCostumeId") or 0) <= 0:
                    use_info["UseCostumeId"] = 40001
                out["AvatarUseInfo"] = use_info
            owned_items = list(out.get("ItemInfo") or [])
            seen = {(int(x.get("Type") or 0), int(x.get("Id") or 0)) for x in owned_items}
            for it in economy_repo.list_items(aid):
                t = int(it.get("Type") or 0)
                iid = int(it.get("Id") or 0)
                if t in (49, 50, 61) and iid > 0 and (t, iid) not in seen:
                    seen.add((t, iid))
                    owned_items.append(it)
            out["ItemInfo"] = owned_items
        return reply(req, info_ep, out)

    def _save(req: Request) -> Response:
        aid = account_id_of(req)
        r = _safe_req(save_ep, req)
        with UnitOfWork(aid):
            cur = _load_dict(aid, sec)
            changed = False
            for req_k, info_k in s2i.items():
                if req_k in r and r[req_k] is not None:
                    cur[info_k] = copy.deepcopy(r[req_k])
                    changed = True
            if changed:
                repo.save_section(aid, sec, cur)
            if save_ep == "AvatarSave" and int((cur.get("AvatarUseInfo") or {}).get("UseCharId") or 0) > 0:
                missing_tickets = [
                    {"Type": 19, "Id": tid, "Count": 1}
                    for tid in (3010, 3011)
                    if economy_repo.item_count(aid, 19, tid) <= 0
                ]
                if missing_tickets:
                    from domain import economy
                    economy.grant_rewards(aid, missing_tickets, source="avatar_save_unlock")
                from domain import world_quest
                world_quest.unlock_packs_for_tickets(aid, (3010, 3011))
        return reply(req, save_ep, {})

    return _info, _save


def _make_slot_handlers(spec: dict):
    info_ep = spec["info_ep"]
    save_ep = spec["save_ep"]
    sec = spec["section"]
    save_f = spec["save_item_field"]
    list_f = spec["info_list_field"]
    key_f = spec["key_field"]

    def _info(req: Request) -> Response:
        aid = account_id_of(req)
        cur = _load_dict(aid, sec)
        items = [cur[k] for k in sorted(cur, key=lambda s: int(s) if str(s).isdigit() else 0)]
        return reply(req, info_ep, {list_f: copy.deepcopy(items)})

    def _save(req: Request) -> Response:
        aid = account_id_of(req)
        r = _safe_req(save_ep, req)
        obj = r.get(save_f)
        if isinstance(obj, dict):
            key_val = int(obj.get(key_f) or 0)
            if key_val:
                with UnitOfWork(aid):
                    cur = _load_dict(aid, sec)
                    cur[str(key_val)] = copy.deepcopy(obj)
                    repo.save_section(aid, sec, cur)
        return reply(req, save_ep, {})

    return _info, _save


def register_declarative_routes() -> list[str]:
    """将声明式 CRUD 路由挂入 ROUTES（已存在专用实现时自动让路）。"""
    registered: list[str] = []

    for spec in SCOPED_SET_SPECS:
        ep = spec["save_ep"]
        if ep not in ROUTES:
            route(ep)(_make_scoped_set_save(spec))
            registered.append(ep)

    for spec in KV_FIELD_SPECS:
        info_h, save_h = _make_kv_handlers(spec)
        if spec["info_ep"] not in ROUTES:
            route(spec["info_ep"])(info_h)
            registered.append(spec["info_ep"])
        if spec["save_ep"] not in ROUTES:
            route(spec["save_ep"])(save_h)
            registered.append(spec["save_ep"])

    for spec in SLOT_MAP_SPECS:
        info_h, save_h = _make_slot_handlers(spec)
        if spec["info_ep"] not in ROUTES:
            route(spec["info_ep"])(info_h)
            registered.append(spec["info_ep"])
        if spec["save_ep"] not in ROUTES:
            route(spec["save_ep"])(save_h)
            registered.append(spec["save_ep"])

    return registered
