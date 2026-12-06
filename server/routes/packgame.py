# -*- coding: utf-8 -*-
"""包内（进关卡后）数据：PackInGameInfo / SaveUserPosition / QuestUpdate / QuestClear。

真机验证 + 客户端源码推导出的规则：

1. `PackInGameInfo.QuestInfo` 是**当前激活任务列表**（`PackManager.cs:2083`），只放 1 条，
   后续任务由 `QuestClear` 响应带下去（客户端 `AddQuest`）。
2. 切图时客户端会重新请求 `PackInGameInfo`，服务端必须按请求 `PackId` 回对应包，
   并保存 `SaveUserPosition` 上报的位置，否则会卡 NOW LOADING。
3. **proto3 陷阱**：空 message 不写字段 → 客户端解析出来是 `null`。
   `QuestClearResponse.RewardInfoBundle` 被客户端**无条件解引用**
   （`list.AddRange(response.RewardInfoBundle.CharInfo)`，`ὬὯὦὦὣὣὫὧὭὩὬ.cs:1777`），
   所以奖励包必须是**非空 message**，且奖励要按 `QuestTable` 真实发放。
"""
from __future__ import annotations

import copy
import json

import packdata
import starter
from protocol import parse_request
from routes import Request, Response, route
from state.player import player

from ._util import key_of, reply

SECTION = "PackInGameInfo"

# 奖励里的"角色/服装"类型；其它都进 ItemInfo
REWARD_TYPE_CHAR = 6
REWARD_TYPE_COSTUME = 11


def _state(pack_id: int | None = None) -> dict:
    sec = player.data["sections"].get(SECTION)
    if not isinstance(sec, dict) or "QuestInfo" not in sec:
        sec = starter.pack_in_game_base(pack_id or 21)
        player.data["sections"][SECTION] = sec
    if pack_id and int(sec.get("PackId") or 0) != pack_id:
        sec = starter.pack_in_game_base(pack_id)
        player.data["sections"][SECTION] = sec
        player.mark_dirty(SECTION)
    return sec


def _map_id(position: str) -> int:
    try:
        return int(json.loads(position).get("MapId") or 0)
    except Exception:
        return 0


# ------------------------------------------------------------------ 奖励
def _char_section() -> dict:
    sec = player.data["sections"].setdefault("CharInfo", {})
    sec.setdefault("CharInfo", [])
    return sec


def _costume_section() -> dict:
    sec = player.data["sections"].setdefault("CostumeInfo", {})
    sec.setdefault("CostumeInfo", [])
    return sec


def _item_section() -> dict:
    sec = player.data["sections"].setdefault("ItemInfo", {})
    sec.setdefault("ItemInfo", [])
    return sec


def _apply_reward_entry(entry: dict) -> dict:
    """把一条奖励写进状态，返回要回给客户端的条目。"""
    rtype = int(entry.get("Type") or 0)
    rid = int(entry.get("Id") or 0)
    count = int(entry.get("Count") or 0)

    if rtype == REWARD_TYPE_COSTUME:
        costumes = _costume_section()["CostumeInfo"]
        exist = next((c for c in costumes if int(c.get("Id") or 0) == rid), None)
        if exist:
            return {"InvenIndex": exist["InvenIndex"], "Id": rid, "UseChar": exist.get("UseChar", 0)}
        # 服装 Id 约定是 charId*10+1，反推角色
        char_id = rid // 10
        char = next((c for c in _char_section()["CharInfo"] if int(c.get("Id") or 0) == char_id), None)
        inven = player.next_inven_index()
        costumes.append({"InvenIndex": inven, "Id": rid,
                         "UseChar": int(char["InvenIndex"]) if char else 0,
                         "Level": 1, "TimeValue": 0})
        return {"InvenIndex": inven, "Id": rid,
                "UseChar": int(char["InvenIndex"]) if char else 0}

    if rtype == REWARD_TYPE_CHAR:
        chars = _char_section()["CharInfo"]
        exist = next((c for c in chars if int(c.get("Id") or 0) == rid), None)
        if exist:
            return dict(exist)
        inven = player.next_inven_index()
        costume_inven = player.next_inven_index()
        _costume_section()["CostumeInfo"].append(
            {"InvenIndex": costume_inven, "Id": rid * 10 + 1, "UseChar": inven,
             "Level": 1, "TimeValue": 0})
        row = {"InvenIndex": inven, "Id": rid, "Hp": 100, "Level": 1,
               "UseCostume": costume_inven, "TalentLevel": 1, "SolidarityReward": 1,
               "ExpiryTime": starter.SENTINEL, "ConnectPotentialCostume": rid * 10 + 1}
        chars.append(row)
        return dict(row)

    items = _item_section()["ItemInfo"]
    for it in items:
        if int(it.get("Id") or 0) == rid and int(it.get("Type") or 0) == rtype:
            it["Count"] = int(it.get("Count") or 0) + count
            # 回给客户端的是"本次新增"（不是累计值），否则奖励弹窗会显示错误数量
            return {"InvenIndex": it.get("InvenIndex", 0), "Id": rid,
                    "Type": rtype, "Count": count}
    inven = player.next_inven_index()
    items.append({"InvenIndex": inven, "Id": rid, "Type": rtype, "Count": count})
    return {"InvenIndex": inven, "Id": rid, "Type": rtype, "Count": count}


def _apply_rewards(pack_id: int, quest_id: int) -> dict:
    """按 QuestTable 发奖 + 写进状态，返回非空 RewardDBInfoBundle。"""
    entries = starter.quest_rewards(pack_id, quest_id)
    bundle: dict = {}
    for e in entries:
        kind = ("CostumeInfo" if int(e["Type"]) == REWARD_TYPE_COSTUME
                else "CharInfo" if int(e["Type"]) == REWARD_TYPE_CHAR
                else "ItemInfo")
        bundle.setdefault(kind, []).append(_apply_reward_entry(e))
    # 兜底：真没奖励也要让 message 非空（否则客户端拿到 null → NRE）
    if not bundle:
        bundle = {"ItemInfo": [{"Id": 0, "Type": 4, "Count": 0}]}
    player.mark_dirty("ItemInfo", "CharInfo", "CostumeInfo")
    return bundle


def _empty_bundle() -> dict:
    """非空但无实际奖励的 bundle（给 QuestUpdate 这类不应当发奖的响应）。"""
    return {"ItemInfo": [{"Id": 0, "Type": 4, "Count": 0}]}


# ------------------------------------------------------------------ 路由
@route("PackInGameInfo")
def pack_in_game_info(req: Request) -> Response:
    try:
        r = parse_request("PackInGameInfo", req.body, key_of(req))
    except Exception:
        r = {}
    pack_id = int(r.get("PackId") or 0) or None
    obj = packdata.sanitize(copy.deepcopy(_state(pack_id)), None, "PackInGameInfo")
    # 官方"首次进入"奖励：PackInGameInfo.RewardInfoBundle = ItemInfo[{Type:3,Count:150}]
    # （抓包 entry 622 /PackInGameInfo 实证）。只发一次，靠 reward_log 幂等。
    if player.grant_once("pack_entry", int(obj.get("PackId") or 21)):
        obj["RewardInfoBundle"] = {
            "ItemInfo": [{"Type": 3, "Count": 150}],
            "ViewItemInfo": [{"Type": 3, "Count": 150}],
        }
        player.mark_dirty(SECTION)
    else:
        obj.pop("RewardInfoBundle", None)

    # 已看完演出的任务 id：客户端 willPlayProlog 依赖它，缺了会卡在加载幕布
    cleared = (player.data.get("progress") or {}).get("cleared_quests") or []
    if cleared:
        obj["ClearQuestIds"] = [int(x) for x in cleared]
    if not obj.get("QuestInfo"):
        first = starter.first_quest(obj.get("PackId") or 21)
        if first:
            obj["QuestInfo"] = [first]
    print(f"[PackInGameInfo] request packId={pack_id} -> state pack="
          f"{obj.get('PackId')} mapId={_map_id(obj.get('Position') or '')} "
          f"activeQuest={[q.get('Id') for q in obj.get('QuestInfo') or []]}")
    return reply(req, "PackInGameInfo", obj)


@route("SaveUserPosition")
def save_user_position(req: Request) -> Response:
    """客户端上报位置（切图/走路都会发），存下来供下次 PackInGameInfo 返回。"""
    try:
        r = parse_request("SaveUserPosition", req.body, key_of(req))
    except Exception:
        r = {}
    pack_id = int(r.get("PackId") or 0)
    position = str(r.get("PackPosition") or "")
    if position:
        obj = _state(pack_id or None)
        old = _map_id(obj.get("Position") or "")
        obj["Position"] = position
        obj["PackId"] = pack_id or obj.get("PackId")
        player.mark_dirty(SECTION)
        print(f"[SaveUserPosition] pack={pack_id} map {old} -> {_map_id(position)}")
    return reply(req, "SaveUserPosition", {})


@route("QuestUpdate")
def quest_update(req: Request) -> Response:
    try:
        r = parse_request("QuestUpdate", req.body, key_of(req))
    except Exception:
        r = {}
    quest_id = int(r.get("QuestId") or 0)
    pack_id = int(r.get("PackId") or 0)
    values = [int(v) for v in (r.get("QuestValue") or [])]

    obj = _state(pack_id or None)
    pack_id = pack_id or int(obj.get("PackId") or 21)
    quests = obj.setdefault("QuestInfo", [])
    quest = next((q for q in quests if int(q.get("Id") or 0) == quest_id), None)
    if quest is None:
        quest = {"Id": quest_id, "PackId": pack_id, "Value": 0}
        quests.append(quest)

    ctype = starter.quest_condition_type(pack_id, quest_id)
    if ctype in starter.OBJECT_ID_CONDITION_TYPES:
        ids = quest.setdefault("ObjectId", [])
        for v in values:
            if v not in ids:
                ids.append(v)
    elif values:
        quest["Value"] = values[0]

    player.mark_dirty(SECTION)
    return reply(req, "QuestUpdate",
                 {"UpdateQuestId": quest_id, "RewardInfoBundle": _empty_bundle()})


@route("QuestClear")
def quest_clear(req: Request) -> Response:
    """主线通关：发奖（写状态）+ 激活下一条（响应里带 QuestInfo）。"""
    try:
        r = parse_request("QuestClear", req.body, key_of(req))
    except Exception:
        r = {}
    quest_id = int(r.get("QuestId") or 0)
    pack_id = int(r.get("PackId") or 0)

    obj = _state(pack_id or None)
    pack_id = pack_id or int(obj.get("PackId") or 21)
    nxt = starter.next_quest(pack_id, quest_id)
    obj["QuestInfo"] = [nxt] if nxt else []

    packs = player.data["sections"].setdefault("PackInfo", {}).setdefault("PackInfo", [])
    for p in packs:
        if int(p.get("Id") or 0) == pack_id:
            p["ClearQuestCount"] = max(int(p.get("ClearQuestCount") or 0), quest_id)
    prog = player.data.setdefault("progress", {})
    cleared = prog.setdefault("cleared_quests", [])
    if quest_id not in cleared:
        cleared.append(quest_id)
    player.mark_dirty(SECTION, "PackInfo")

    # 幂等发奖：同一任务只发一次（reward_log 唯一键）
    if player.grant_once("quest", quest_id):
        bundle = _apply_rewards(pack_id, quest_id)
    else:
        bundle = _empty_bundle()
        print(f"[QuestClear] quest={quest_id} 已发过奖励，跳过")
    body = {"ClearQuestId": quest_id, "RewardInfoBundle": bundle}
    if nxt:
        body["QuestInfo"] = nxt
    print(f"[QuestClear] pack={pack_id} {quest_id} -> next={nxt.get('Id') if nxt else None} "
          f"rewards={ {k: len(v) for k, v in bundle.items()} }")
    return reply(req, "QuestClear", body)
