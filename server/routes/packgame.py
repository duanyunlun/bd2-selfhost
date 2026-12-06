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
import rewards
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
    """把一条奖励写进状态，返回要回给客户端的条目。

    实现已统一收敛到 rewards.grant_one()：先落库再回包，
    避免"发了就走过程"（历史上 PackInGameInfo 的 150 钻石就是这么丢的）。
    """
    return rewards.grant_one(entry)


def _apply_rewards(pack_id: int, quest_id: int, save: bool = True) -> dict:
    """按 QuestTable 发奖 + 写进状态，返回非空 RewardDBInfoBundle。

    save=False 时只改内存，由 quest_clear 在同一个事务里和进度一起落库。
    """
    entries = starter.quest_rewards(pack_id, quest_id)
    if not entries:
        # 兜底：真没奖励也要让 message 非空（否则客户端拿到 null → NRE）
        return rewards.empty_bundle()
    return rewards.grant(entries, source=f"quest pack{pack_id}/{quest_id}", save=save)


def _empty_bundle() -> dict:
    """非空但无实际奖励的 bundle（给 QuestUpdate 这类不应当发奖的响应）。"""
    return rewards.empty_bundle()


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
    # 注意：必须**写进状态**（ItemInfo），不能只放在响应里——否则客户端只看到一次，
    # 重启后从存档重建就没了（表现为"拿到过 150 钻石但不见了"）。
    # 而且"发奖记录"和"分节内容"要在同一个事务里提交，避免坏档。
    from store import repo  # noqa
    entry_pack = int(obj.get("PackId") or 21)
    already = repo.granted(player.account_id, "pack_entry", entry_pack)
    if not already:
        applied = _apply_reward_entry({"Type": 3, "Id": 0, "Count": 150})
        obj["RewardInfoBundle"] = {
            "ItemInfo": [applied],
            "ViewItemInfo": [{"Type": 3, "Id": 0, "Count": 150}],
        }
        print(f"[PackInGameInfo] 首次进入奖励: {applied}")
    else:
        obj.pop("RewardInfoBundle", None)
    player.mark_dirty(SECTION, "ItemInfo", save=False)
    newly = player.save_atomic(reward_kind="pack_entry", reward_ref=entry_pack)
    if newly != (not already):
        print(f"[!] PackInGameInfo 事务判定不一致: already={already} newly={newly} "
              f"pack={entry_pack}")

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

    # 幂等发奖：同一任务只发一次（reward_log 唯一键）。
    # 关键：进度与奖励必须**同一个事务**落库——否则中途崩溃会留下
    # "任务已清但奖励没发"的坏档。所以先判断是否已发，再只改内存，
    # 最后用 player.save_atomic(reward_kind="quest") 一次性提交。
    from store import repo  # noqa
    already = repo.granted(player.account_id, "quest", quest_id)
    if not already:
        bundle = _apply_rewards(pack_id, quest_id, save=False)
    else:
        bundle = _empty_bundle()
        print(f"[QuestClear] quest={quest_id} 已发过奖励，跳过")

    packs = player.data["sections"].setdefault("PackInfo", {}).setdefault("PackInfo", [])
    for p in packs:
        if int(p.get("Id") or 0) == pack_id:
            p["ClearQuestCount"] = max(int(p.get("ClearQuestCount") or 0), quest_id)
    prog = player.data.setdefault("progress", {})
    cleared = prog.setdefault("cleared_quests", [])
    if quest_id not in cleared:
        cleared.append(quest_id)
    player.mark_dirty(SECTION, "PackInfo", save=False)

    newly = player.save_atomic(reward_kind="quest", reward_ref=quest_id)
    if newly == already:
        # 理论上不该发生（单机串行）；发生说明有并发重复请求
        print(f"[!] QuestClear 事务判定不一致: already={already} newly={newly} "
              f"quest={quest_id}")

    body = {"ClearQuestId": quest_id, "RewardInfoBundle": bundle}
    if nxt:
        body["QuestInfo"] = nxt
    print(f"[QuestClear] pack={pack_id} {quest_id} -> next={nxt.get('Id') if nxt else None} "
          f"rewards={ {k: len(v) for k, v in bundle.items()} } 已落库")
    return reply(req, "QuestClear", body)
