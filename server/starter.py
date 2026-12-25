# -*- coding: utf-8 -*-
"""官方"全新账号"内容（唯一权威来源：fixtures/JoinUser.json 的响应）。

用途有两个：
1. `tools/seed_fresh.py` 把这里的内容**拆成状态**写进 `state/player.json`；
2. `JoinUser` 处理器据此**现场生成** `RewardInfoBundle`（不缓存整段响应字节）。

注意区分：
* 角色/服装/道具 → 落库成状态，之后所有读接口从状态生成；
* `ViewItemInfo` → 只是"获得弹窗展示什么"的表现层，不落库；
* `JoinTime/LoginDate` → 用当前时间；`OwnerIndex/UserKey` → 用我们自己的固定账号。
"""
from __future__ import annotations

import json

import os

NAMES_TSV = os.path.join(os.path.expanduser("~"), "AppData", "LocalLow", "Gamfs",
                         "BrownDust II", "bd2_offline", "char_names.tsv")
_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QUEST_TABLE_DIR = os.path.join(os.environ.get("BD2_EXPORT_DIR") or os.path.join(_REPO_ROOT, "analysis", "export"), "common")
SENTINEL = 18446744073677151616
_QUEST_ROWS_CACHE: dict[int, list[dict]] = {}
_NODE_GROUP_CACHE: set[int] | None = None
_TEMPLATE_CACHE: dict[tuple[str, str], dict] = {}
_TODAY_QUEST_ROWS_CACHE: list[dict] | None = None
_TODAY_QUEST_BY_ID_CACHE: dict[int, dict] | None = None


def clear_cache() -> None:
    _QUEST_ROWS_CACHE.clear()
    _TEMPLATE_CACHE.clear()
    global _NODE_GROUP_CACHE, _TODAY_QUEST_ROWS_CACHE, _TODAY_QUEST_BY_ID_CACHE
    _NODE_GROUP_CACHE = None
    _TODAY_QUEST_ROWS_CACHE = None
    _TODAY_QUEST_BY_ID_CACHE = None

# 用 ObjectId 记录进度（而不是 Value）的任务条件类型（见 Define_QuestConditionType）
OBJECT_ID_CONDITION_TYPES = {2, 5, 6, 9, 10, 16, 17, 18}

# 官方 JoinUser 的 5 个初始角色（数据照抄样本，不要自己编）。
# 注意：店长(99600)/贝拉(99500) 是 Type=2 的剧情角色，**没有可渲染的场上服装**
# （CostumeNodeGroupTable 里没有 996000），放进 deck 会崩在 CostumeNodeGroupTable。
STARTER_CHARS = [
    {"char_inven": 553252076, "char_id": 6470, "hp": 264, "costume_inven": 627269960,
     "costume_id": 64701},
    {"char_inven": 553252077, "char_id": 6480, "hp": 181, "costume_inven": 627269963,
     "costume_id": 64801},
    {"char_inven": 553252078, "char_id": 6490, "hp": 164, "costume_inven": 627269964,
     "costume_id": 64901},
    {"char_inven": 553252079, "char_id": 6500, "hp": 160, "costume_inven": 627269965,
     "costume_id": 65001},
    {"char_inven": 553252080, "char_id": 6010, "hp": 7, "costume_inven": 627269966,
     "costume_id": 60101},
]

# 官方 JoinUser 的 5 个初始角色（顺序即 JoinUser 顺序）；引导期场上主控由剧情演出接管。
LEADER_CHAR = None

# 新手引导阶段官方**没有队伍**：场上角色由剧情演出接管，不经过 DeckInfo。
# 开关便于快速对比（True=空队伍；False=1 槽主控）。
EMPTY_DECK = False

# 引导阶段连角色都还没发放（官方只有演出角色）。True 时 CharInfo/CostumeInfo 为空。
# 注意：客户端拿到空 DeckInfo 会自动从 CharInfo 补 5 人；所以要真的 0 队伍必须连 roster 也空。
EMPTY_ROSTER = False

# 队伍/野外队伍

# 官方新账号的 6 个初始道具
STARTER_ITEMS = [
    {"Id": 101, "Type": 7, "Count": 1},
    {"InvenIndex": 74616782, "Id": 27, "Type": 13, "Count": 1},
    {"InvenIndex": 918793951, "Id": 1, "Type": 14, "Count": 1},
    {"Id": 1, "Type": 25, "Count": 1},
    {"Id": 181, "Type": 25, "Count": 1},
    {"Type": 4, "Count": 10000},
]

# UserInfo 里"新账号"的槽位/上限类字段（数值取自官方 JoinUser 响应）
STARTER_USER = {
    "LastPlayPackId": 21,   # 序章在 pack 21
    "InvenSlot": 100,
    "StorageSlot": 100,
    "EquipSlot": 500,
    "EquipStorageSlot": 100,
    "PresetSlot": 5,
    "LevelReward": 1,
    "NewbiePassStep": 1,
    "MyRoomSlot": 9,
    "TotalWarPresetSlot": 5,
    "MonsterHuntPresetSlot": 5,
    "GuildRaidPresetSlot": 5,
    "ColosseumPresetSlot": 5,
    "ColosseumApFree": 100,
    "FishingFishInvenSlot": 30,
    "FishingRodInvenSlot": 30,
    "FishingItemInvenSlot": 200,
    "DatingApFree": 999,
    "EventApFree": 5,
    "FreeTorchLightAp": 60,
    "RogueLikeAp": 10,
    "FishingMultiAp": 10,
    "FriendshipApFree": 3,
    "ReturnStatusEndTime": SENTINEL,
    "OptimizeInfo": [
        {"OptimizeValue": True},
        {"OptimizeIndex": 2, "OptimizeValue": True, "OptimizeProperty": "10,1.5"},
        {"OptimizeIndex": 3, "OptimizeValue": True},
        {"OptimizeIndex": 4, "OptimizeValue": True},
        {"OptimizeIndex": 5, "OptimizeValue": True, "OptimizeProperty": "30,3"},
        {"OptimizeIndex": 6, "OptimizeValue": True, "OptimizeProperty": "5"},
        {"OptimizeIndex": 8, "OptimizeValue": True, "OptimizeProperty": "0"},
        {"OptimizeIndex": 9, "OptimizeValue": True},
        {"OptimizeIndex": 10, "OptimizeValue": True},
    ],
}

_names = None


def char_names() -> dict[int, str]:
    global _names
    if _names is not None:
        return _names
    out: dict[int, str] = {}
    try:
        with open(NAMES_TSV, encoding="utf-8") as f:
            for line in f:
                parts = line.rstrip("\n").split("\t")
                if len(parts) >= 2 and parts[0].isdigit():
                    out.setdefault(int(parts[0]), parts[1])
    except Exception:
        pass
    _names = out
    return out


def starter_char_rows() -> list[dict]:
    """CharInfo section 用的 CharDBInfo 列表（主控拉德尔 + 5 个 roster）。"""
    if EMPTY_ROSTER:
        return []
    names = char_names()
    rows = []
    for c in STARTER_CHARS:
        rows.append({
            "InvenIndex": c["char_inven"],
            "Id": c["char_id"],
            "Hp": c["hp"],
            "Level": 1,
            "UseCostume": c["costume_inven"],
            "TalentLevel": 1,
            "SolidarityReward": 1,
            "ExpiryTime": SENTINEL,
            "ConnectPotentialCostume": c["char_id"] * 10 + 1,
            "_name": names.get(c["char_id"], ""),
        })
    return rows


def starter_costume_rows() -> list[dict]:
    if EMPTY_ROSTER:
        return []
    return [{"InvenIndex": c["costume_inven"], "Id": c["costume_id"],
             "UseChar": c["char_inven"], "Level": 1, "TimeValue": 0}
            for c in STARTER_CHARS]


def starter_item_rows() -> list[dict]:
    return [dict(i) for i in STARTER_ITEMS]


def starter_deck() -> list[dict]:
    """队伍/野外队伍：引导阶段为空（空则客户端 SetChar(-1)，由剧情演出接管）。"""
    if EMPTY_DECK:
        return []
    # 官方 FieldDeckInfo 顺序：威格(6010) → 比阿特丽丝(6500) → 莉兹内(6490) → 黎迪雅(6480) → 卡森(6470)
    order = [6010, 6500, 6490, 6480, 6470]
    by_id = {c["char_id"]: c for c in STARTER_CHARS}
    return [{"CharInvenIndex": by_id[cid]["char_inven"], "Position": -1,
             "Sequence": i + 1} for i, cid in enumerate(order)]


def join_reward_bundle() -> dict:
    """JoinUser 响应里的 RewardInfoBundle（现场生成，不落库）。"""
    view = []
    for c in STARTER_CHARS:
        view.append({"Id": c["costume_id"], "Type": 11, "Count": 1})   # 服装
        view.append({"Id": c["char_id"], "Type": 6, "Count": 1})       # 角色
    for i in STARTER_ITEMS:
        view.append({"Id": i.get("Id", 0), "Type": i.get("Type", 0),
                     "Count": i.get("Count", 0)})
    return {
        "ItemInfo": starter_item_rows(),
        "CharInfo": [dict(r) for r in starter_char_rows()],
        "CostumeInfo": starter_costume_rows(),
        "ViewItemInfo": view,
    }

def pack_quests(pack_id: int = 1) -> list[dict]:
    """该卡带的全部任务（Id/PackId），Value=0、ObjectId 空。

    数据来源：客户端本地表 QuestTable<packId>.jsonl（发包时导出）。
    客户端 PackManager.Enter 会把这里的内容塞进当前包任务列表，
    之后 GetCurrentPackQuest(id) 才查得到；缺条目就会 NRE。
    """
    path = os.path.join(QUEST_TABLE_DIR, f"QuestTable{pack_id}.jsonl")
    rows = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                d = json.loads(line)
                qid = int(d.get("Id") or 0)
                if qid:
                    rows.append({"Id": qid, "PackId": pack_id, "Value": 0})
    except Exception as e:
        print(f"[starter] QuestTable{pack_id} 读取失败: {e}")
    return sorted(rows, key=lambda r: r["Id"])


def quest_condition_type(pack_id: int, quest_id: int) -> int:
    for d in _quest_rows(pack_id):
        if int(d.get("Id") or 0) == quest_id:
            return int(d.get("ConditionType") or 0)
    tq = today_quest_row(quest_id)
    if tq is not None:
        return int(tq.get("ConditionType") or 0)
    return -1


def first_quest_map(pack_id: int = 1) -> int:
    f = first_quest(pack_id)
    if not f:
        return 1
    for d in _quest_rows(pack_id):
        if int(d["Id"]) == int(f["Id"]):
            return int(d.get("MapId") or 1)
    return 1


def blank_position(map_id: int = 0) -> str:
    """合法的空 MapPositionData JSON；MapId=0 表示交由客户端 GateSpotData 选入口。"""
    return json.dumps(
        {"MapId": int(map_id),
         "PlayerPosition": {"x": 0, "y": 0, "z": 0},
         "ColleaguePositions": None}, separators=(",", ":"))


def pack_in_game_base(pack_id: int = 1, *, use_client_spawn: bool = True) -> dict:
    """构造全新卡带状态：不继承官方模板进度，默认 MapId=0 交由客户端选择出生点。"""
    # 只放"当前激活"的任务：官服此时通常 1 条；后续任务由 QuestClear 响应带下去
    first = first_quest(pack_id)
    # 关键：严禁从官方 PackInGameInfo.bin（成熟 Pack 1 账号抓包）继承 ClearQuestIds /
    # MapActiveInfo / MonsterInfo 等玩家进度；否则客户端会误判任务已清，导致：
    #   1. GateSpotData 选到 _questAfterMapData（新卡带出生地图/坐标错误）；
    #   2. willPlayProlog 为 false，跳序章且失去客户端出生点兜底。
    # MapId=0 让客户端通过 GateSpotData 读取卡带真实入口坐标，并触发 SaveUserPosition 落库。
    return {
        "PackId": int(pack_id),
        "CharInfo": [],
        "TalentNpcInfo": [],
        "TalentObjectInfo": [],
        "TalentSkillInfo": [],
        "FieldBuffInfo": [],
        "ResearchObjectId": [],
        "ClearQuestIds": [],
        "QuestInfo": [first] if first else [],
        "Position": blank_position(0 if use_client_spawn else first_quest_map(pack_id)),
        "MonsterInfo": [],
        "ContentRankStatueInfo": [],
        "StatueRewardObtainId": [],
        "ReputationInfo": [],
        "MapActiveInfo": [],
        "HasActiveBattle": False,
    }

def _quest_rows(pack_id: int = 1) -> list[dict]:
    pid = int(pack_id)
    cached = _QUEST_ROWS_CACHE.get(pid)
    if cached is not None:
        return cached
    path = os.path.join(QUEST_TABLE_DIR, f"QuestTable{pid}.jsonl")
    rows = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                d = json.loads(line)
                if d.get("Id"):
                    rows.append(d)
    except Exception as e:
        print(f"[starter] QuestTable{pid} 读取失败: {e}")
    _QUEST_ROWS_CACHE[pid] = rows
    return rows


def quest_chain(pack_id: int = 1) -> dict[int, int]:
    """任务链：QuestTable 里的 NextQuestId 就是权威的下一步（94/99 条有值）。"""
    chain = {}
    for d in _quest_rows(pack_id):
        nxt = d.get("NextQuestId")
        if nxt:
            chain[int(d["Id"])] = int(nxt)
    return chain


def first_quest(pack_id: int = 1) -> dict | None:
    rows = _quest_rows(pack_id)
    if not rows:
        return None
    # 有 PriorQuestId 的 = 不是首条；剩下里取 Id 最小的
    has_prior = {int(d["Id"]) for d in rows if d.get("PriorQuestId")}
    starts = [d for d in rows if int(d["Id"]) not in has_prior]
    start = min(starts, key=lambda d: int(d["Id"])) if starts else min(rows, key=lambda d: int(d["Id"]))
    return {"Id": int(start["Id"]), "PackId": pack_id, "Value": 0}


def _today_quest_rows() -> list[dict]:
    global _TODAY_QUEST_ROWS_CACHE, _TODAY_QUEST_BY_ID_CACHE
    if _TODAY_QUEST_ROWS_CACHE is not None:
        return _TODAY_QUEST_ROWS_CACHE
    path = os.path.join(QUEST_TABLE_DIR, "TodayQuestTable.jsonl")
    rows: list[dict] = []
    by_id: dict[int, dict] = {}
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                d = json.loads(line)
                qid = int(d.get("Id") or 0)
                if qid:
                    rows.append(d)
                    by_id[qid] = d
    except Exception as e:
        print(f"[starter] TodayQuestTable 读取失败: {e}")
    _TODAY_QUEST_ROWS_CACHE = rows
    _TODAY_QUEST_BY_ID_CACHE = by_id
    return rows


def _today_quest_by_id() -> dict[int, dict]:
    if _TODAY_QUEST_BY_ID_CACHE is None:
        _today_quest_rows()
    return _TODAY_QUEST_BY_ID_CACHE or {}


def today_quest_row(quest_id: int) -> dict | None:
    qid = int(quest_id or 0)
    if not qid:
        return None
    return _today_quest_by_id().get(qid)


def is_today_quest(quest_id: int) -> bool:
    return today_quest_row(quest_id) is not None


def today_quest_starters_by_pack() -> dict[int, list[int]]:
    grouped: dict[int, list[int]] = {}
    for d in _today_quest_rows():
        if int(d.get("PriorQuestId") or 0):
            continue
        pid = int(d.get("PackId") or 0)
        qid = int(d.get("Id") or 0)
        if pid > 0 and qid > 0:
            grouped.setdefault(pid, []).append(qid)
    for pid in grouped:
        grouped[pid].sort()
    return grouped


def today_quest_chain_ids(quest_id: int) -> list[int]:
    by_id = _today_quest_by_id()
    cur = int(quest_id or 0)
    if cur not in by_id:
        return []
    seen: set[int] = set()
    while cur and cur in by_id and cur not in seen:
        seen.add(cur)
        prior = int(by_id[cur].get("PriorQuestId") or 0)
        if prior and prior in by_id:
            cur = prior
        else:
            break
    chain: list[int] = []
    seen_fwd: set[int] = set()
    while cur and cur in by_id and cur not in seen_fwd:
        seen_fwd.add(cur)
        chain.append(cur)
        cur = int(by_id[cur].get("NextQuestId") or 0)
    return chain


def today_quest_next(quest_id: int) -> dict | None:
    row = today_quest_row(quest_id)
    if not row:
        return None
    nxt = int(row.get("NextQuestId") or 0)
    if not nxt:
        return None
    return {"Id": nxt, "PackId": int(row.get("PackId") or 0), "Value": 0}


def today_quest_rewards(quest_id: int) -> list[dict]:
    d = today_quest_row(quest_id)
    if not d:
        return []
    out: list[dict] = []
    types = list(d.get("RewardType") or [])
    ids = list(d.get("RewardId") or [])
    counts = list(d.get("RewardCount") or [])
    for idx, t in enumerate(types):
        rt = int(t or 0)
        if rt <= 0:
            continue
        ri = int(ids[idx] or 0) if idx < len(ids) else 0
        rc = int(counts[idx] or 0) if idx < len(counts) else 0
        if rt in (6, 10, 11) and rc <= 0:
            rc = 1
        if rc > 0:
            out.append({"Type": rt, "Id": ri, "Count": rc})
    existing_colls = {(int(e["Type"]), int(e["Id"])) for e in out}
    for cid in _quest_int_list(d.get("CollectionId")):
        if (17, cid) not in existing_colls:
            existing_colls.add((17, cid))
            out.append({"Type": 17, "Id": cid, "Count": 1})
    return out


def next_quest(pack_id: int, quest_id: int) -> dict | None:
    if is_today_quest(quest_id):
        return today_quest_next(quest_id)
    nxt = quest_chain(pack_id).get(int(quest_id))
    if not nxt:
        return None
    return {"Id": int(nxt), "PackId": pack_id, "Value": 0}


def quest_type(pack_id: int, quest_id: int) -> int:
    """返回 QuestTable<pack_id> 指定任务的 Type（0=主线，1=支线，2=告示板今日任务）。"""
    qid = int(quest_id or 0)
    if not qid:
        return 0
    for d in _quest_rows(pack_id):
        if int(d.get("Id") or 0) == qid:
            return int(d.get("Type") or 0)
    if today_quest_row(qid) is not None:
        return 2
    return 0


def is_terminal_main_quest(pack_id: int, quest_id: int) -> bool:
    """是否为当前卡带的主线终章任务（Type==0 且无后续 NextQuestId）。"""
    qid = int(quest_id or 0)
    if not qid:
        return False
    for d in _quest_rows(pack_id):
        if int(d.get("Id") or 0) == qid:
            return int(d.get("Type") or 0) == 0 and not d.get("NextQuestId")
    return False


def terminal_main_quest_id(pack_id: int) -> int:
    """返回当前卡带的主线终章任务 Id（无则返回 0）。"""
    for d in _quest_rows(pack_id):
        if int(d.get("Type") or 0) == 0 and not d.get("NextQuestId"):
            return int(d.get("Id") or 0)
    return 0


def quest_char_group_id(pack_id: int, quest_id: int) -> int:
    """返回 QuestTable<pack_id> 指定任务的 CharGroupId（剧情临时同伴组，0 表示无）。"""
    qid = int(quest_id or 0)
    if not qid:
        return 0
    for d in _quest_rows(pack_id):
        if int(d.get("Id") or 0) == qid:
            return int(d.get("CharGroupId") or 0)
    return 0


def _quest_int_list(raw) -> list[int]:
    if isinstance(raw, list):
        vals = raw
    elif raw:
        vals = [raw]
    else:
        return []
    out: list[int] = []
    seen: set[int] = set()
    for x in vals:
        iv = int(x or 0)
        if iv > 0 and iv not in seen:
            seen.add(iv)
            out.append(iv)
    return out


def quest_collection_ids(pack_id: int, quest_id: int) -> list[int]:
    """返回 QuestTable<pack_id> 指定任务附带的 CollectionId 列表（Type=17 收藏品）。"""
    qid = int(quest_id or 0)
    if not qid:
        return []
    for d in _quest_rows(pack_id):
        if int(d.get("Id") or 0) == qid:
            return _quest_int_list(d.get("CollectionId"))
    return []


def quest_give_item_ids(pack_id: int, quest_id: int) -> list[int]:
    """返回 QuestTable<pack_id> 指定任务发放的 GiveQuestItemId 列表（Type=13 任务道具）。"""
    qid = int(quest_id or 0)
    if not qid:
        return []
    for d in _quest_rows(pack_id):
        if int(d.get("Id") or 0) == qid:
            return _quest_int_list(d.get("GiveQuestItemId"))
    tq = today_quest_row(qid)
    if tq is not None:
        return _quest_int_list(tq.get("GiveQuestItemId"))
    return []


def quest_rewards(pack_id: int, quest_id: int, quest_level: int = 0) -> list[dict]:
    """该任务实际发放的奖励（按 QuestLevel 选择基础列或 1/2 后缀难度列）。

    重要：绝不能把 5 档全累加；0=普通 (RewardType), 1=困难 (RewardType1), 2=超困难 (RewardType2)。
    若高难度列在某条任务未单独配置且需要返回空，直接按对应列解析。
    """
    lv = int(quest_level or 0)
    suffix = "" if lv <= 0 else str(lv)
    t_key = f"RewardType{suffix}"
    i_key = f"RewardId{suffix}"
    c_key = f"RewardCount{suffix}"
    for d in _quest_rows(pack_id):
        if int(d.get("Id") or 0) != int(quest_id):
            continue
        out = []
        types = list(d.get(t_key) or [])
        ids = list(d.get(i_key) or [])
        counts = list(d.get(c_key) or [])
        for idx, t in enumerate(types):
            rt = int(t or 0)
            if rt <= 0:
                continue
            ri = int(ids[idx] or 0) if idx < len(ids) else 0
            rc = int(counts[idx] or 0) if idx < len(counts) else 0
            if rt in (6, 10, 11) and rc <= 0:
                rc = 1
            if rc > 0:
                out.append({"Type": rt, "Id": ri, "Count": rc})
        if lv <= 0:
            existing_colls = {(int(e["Type"]), int(e["Id"])) for e in out}
            for cid in _quest_int_list(d.get("CollectionId")):
                if (17, cid) not in existing_colls:
                    existing_colls.add((17, cid))
                    out.append({"Type": 17, "Id": cid, "Count": 1})
        return out
    if lv <= 0 and is_today_quest(quest_id):
        return today_quest_rewards(quest_id)
    return []

def _node_group_costumes() -> set[int]:
    global _NODE_GROUP_CACHE
    if _NODE_GROUP_CACHE is not None:
        return _NODE_GROUP_CACHE
    path = os.path.join(QUEST_TABLE_DIR, "CostumeNodeGroupTable.jsonl")
    ids = set()
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    d = json.loads(line)
                    if d.get("Id"):
                        ids.add(int(d["Id"]))
    except Exception as e:
        print(f"[starter] 读取 CostumeNodeGroupTable 失败: {e}")
    _NODE_GROUP_CACHE = ids
    return ids


def validate_starter() -> None:
    """启动自检：种子里的服装必须都能渲染（在 CostumeNodeGroupTable 里）。

    店长(99600)/贝拉(99500) 就是踩过这个坑：Type=2 剧情角色没有场上服装，
    放进 deck 会崩在 CostumeNodeGroupTable。
    """
    ids = _node_group_costumes()
    if not ids:
        print("[starter] 服装自检跳过（没读到 CostumeNodeGroupTable）")
        return
    rows = STARTER_CHARS
    missing = [c["costume_id"] for c in rows if c["costume_id"] not in ids]
    if missing:
        raise RuntimeError(f"种子服装缺少渲染节点(CostumeNodeGroupTable): {missing}")
    print(f"[starter] 服装自检通过: {len(rows)}/{len(rows)} "
          f"(角色 {len(rows)} 个)")


# ---------------------------------------------------------------------------
# 新号全量分节（防止"新号读到旧存档/官方模板进度"）
# ---------------------------------------------------------------------------
# 官方模板 data/templates/*.bin 是**官方一个成熟账号**的快照（39 角色 / 76 道具 /
# 51 成就 / 22 个已过教程 / 充值记录 / 抽卡次数 / 甚至官方账号的 OwnerIndex）。
# 建新号时如果让 player.seed() 去"补缺失分节"，就会把这些旧进度灌进新号，
# 表现就是：一进游戏就有资源、没有新手引导、成就已解锁。
#
# 所以新号必须**显式写满所有分节**：
#   * 玩家状态类 -> 用下面的空白值（或 starter 的官方 JoinUser 初始内容）
#   * 纯静态池类（商店目录 / 活动排期）-> 才允许取模板（对所有玩家都一样）

# 这些分节的内容对所有玩家完全相同，取模板无副作用
STATIC_SECTIONS = {
    "EventScheduleInfo",     # 活动排期表
    "ScheduleInfo",          # 常规赛季/排期
    "CashShopInfo",          # 商店商品目录
}


def _template_obj(endpoint: str, msg: str) -> dict:
    """读官方模板并解码（仅用于 STATIC_SECTIONS）。"""
    import protocol
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "templates", endpoint + ".bin")
    try:
        with open(path, "rb") as f:
            raw = f.read()
        return protocol.decode(msg, raw) if raw else {}
    except Exception as e:
        print(f"[starter] 模板解码失败 {endpoint}: {e}")
        return {}


def fresh_section(endpoint: str, owner_index: int = 32000001,
                  user_id: str = "Guest_32000001") -> dict | None:
    """返回某个分节的「全新账号」内容。None 表示交给上层（静态类取模板）。

    原则：凡是随玩家进度变化的字段一律清零；身份字段一律换成本机账号。
    """
    deck = starter_deck()

    if endpoint == "CharInfo":
        return {"CharInfo": [{k: v for k, v in r.items() if not k.startswith("_")}
                             for r in starter_char_rows()]}
    if endpoint == "CostumeInfo":
        return {"CostumeInfo": starter_costume_rows()}
    if endpoint == "ItemInfo":
        return {"ItemInfo": starter_item_rows()}
    if endpoint in ("DeckInfo", "FieldDeckInfo"):
        return {endpoint: deck}
    if endpoint == "EquipInfo":
        return {"EquipInfo": []}
    if endpoint == "MailInfo":
        return {"MailInfo": []}
    if endpoint == "AchievementInfo":
        return {"AchievementInfo": []}
    if endpoint == "MissionInfo":
        # 任务进度清零；重置时间由服务端按当前时间发放，这里给 0 让客户端重建
        return {"MissionInfo": [], "DailyMissionResetTime": 0, "WeeklyMissionResetTime": 0}
    if endpoint == "Attendance":
        return {"AttendanceAlwaysInfo": [], "LoginPassPackageInfo": []}
    if endpoint == "AttendanceInfo":
        return {"AttendanceTime": []}
    if endpoint == "PassInfo":
        return {"PassInfo": [], "PassRewardInfo": []}
    if endpoint == "QuestMaxClearInfo":
        return {"MaxClearInfo": []}
    if endpoint == "TutorialInfo":
        return {"TutorialClearId": []}
    if endpoint == "PackInfo":
        # 只放初始两张卡带，进度都从 0 开始、未购买
        return {"PackInfo": [{"Id": 21, "ClearQuestCount": 0},
                             {"Id": 1, "ClearQuestCount": 0}]}
    if endpoint == "PackInGameInfo":
        return pack_in_game_base(21)
    if endpoint == "CharPartnerInfo":
        return {}
    if endpoint == "GachaInfo":
        # 保留卡池排期（静态），清空玩家侧抽卡计数
        obj = _template_obj(endpoint, "GachaInfoResponse")
        obj["GachaUserInfo"] = []
        obj["GachaFixedInfo"] = []
        return obj
    if endpoint == "ChargeCostInfo":
        # 清空充值/限购计时，保留活动排期
        obj = _template_obj(endpoint, "ChargeCostInfoResponse")
        obj["CostTimeInfo"] = []
        return obj
    if endpoint == "UserContentsInfo":
        # 模板里带着官方账号身份（OwnerIndex=32010837 等），必须整个换成本机账号
        return {
            "OwnerIndex": int(owner_index),
            "UserId": str(user_id),
            "PortraitCostumeId": STARTER_CHARS[0]["costume_id"],
            "PvpSeason": 0,
            "PvpVp": 0,
            "RoomInfo": {
                "OwnerIndex": int(owner_index),
                "UserId": str(user_id),
                "PortraitCostumeId": STARTER_CHARS[0]["costume_id"],
                "PrimaryMyRoomId": 1,
            },
            "TotalBattlePower": 0,
            "GuildBaseInfo": {},
            "AchievementLevel": 1,
            "IdCardInfo": {},
            "MonsterhuntRankTopPercent": 100.0,
            "ColosseumSeason": 0,
        }
    return None


def fresh_sections(owner_index: int = 32000001,
                   user_id: str = "Guest_32000001") -> dict:
    """新号的全量分节：覆盖 state.player.SECTIONS 里的每一个键。

    保证 seed() 没有"缺失分节"可以回退到官方模板。
    """
    import state.player as _p
    out = {}
    for ep, msg in _p.SECTIONS.items():
        if ep in STATIC_SECTIONS:
            out[ep] = _template_obj(ep, msg)
            continue
        obj = fresh_section(ep, owner_index, user_id)
        if obj is None:
            # 兜底：未知的玩家状态分节 -> 取模板但清空所有列表字段
            obj = _template_obj(ep, msg)
            for k in list(obj.keys()):
                if isinstance(obj[k], list):
                    obj[k] = []
        out[ep] = obj
    return out