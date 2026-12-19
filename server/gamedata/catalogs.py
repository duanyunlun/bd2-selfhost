# -*- coding: utf-8 -*-
"""管理后台邮件发放全品类目录与功能开放节点目录聚合。"""
from __future__ import annotations

import os

from ._core import (
    COMMON_TABLE_DIR,
    _cached_table,
    _ensure_tables,
    _load_id_map,
    _load_jsonl,
    _pick_text,
    local_text,
)
from .items import random_box_text
from .roster import base_char_for_unique, playable_costumes
from .world import _pack_table


# 官方客户端 catalog_alpha.json 中不存在对应 .prefab 资源且无任何奖励引用的废弃大厅条目
UNSHIPPED_LOBBY_SETTING_IDS: frozenset[int] = frozenset({211})


def unshipped_lobby_setting_ids() -> frozenset[int]:
    return UNSHIPPED_LOBBY_SETTING_IDS


def _clean_item_name(name: str) -> str:
    s = str(name or "").strip()
    if not s or "不使用" in s or "虚拟" in s or s == "0":
        return ""
    return s


MAIL_CATALOG_CATEGORIES: list[dict] = [
    {
        "key": "costume",
        "label": "角色服装",
        "subcategories": [
            {"key": "all", "label": "全部服装"},
        ],
        "has_grade": True,
    },
    {
        "key": "equip",
        "label": "武器装备",
        "subcategories": [
            {"key": "all", "label": "全部装备"},
            {"key": "exclusive", "label": "专属装备"},
            {"key": "regular", "label": "普通装备"},
        ],
        "has_grade": True,
    },
    {
        "key": "currency",
        "label": "货币体力",
        "subcategories": [
            {"key": "all", "label": "全部货币"},
            {"key": "core", "label": "核心货币"},
            {"key": "ap", "label": "体力票券"},
            {"key": "coin", "label": "玩法代币"},
        ],
        "has_grade": False,
    },
    {
        "key": "material",
        "label": "道具材料",
        "subcategories": [
            {"key": "all", "label": "全部道具材料"},
            {"key": "ticket", "label": "抽卡与兑换券"},
            {"key": "growth", "label": "史莱姆与技能书"},
            {"key": "crystal", "label": "潜能圣石与魔石"},
            {"key": "mat", "label": "强化精炼与活动素材"},
            {"key": "pattern", "label": "服装图样"},
            {"key": "use", "label": "特殊使用道具"},
        ],
        "has_grade": True,
    },
    {
        "key": "food",
        "label": "料理食谱",
        "subcategories": [
            {"key": "all", "label": "全部料理食谱"},
            {"key": "dish", "label": "成品料理"},
            {"key": "ingredient", "label": "料理食材"},
            {"key": "recipe", "label": "料理食谱"},
        ],
        "has_grade": True,
    },
    {
        "key": "box",
        "label": "随机/自选箱",
        "subcategories": [
            {"key": "all", "label": "全部宝箱"},
            {"key": "open", "label": "背包可开/自选箱"},
            {"key": "direct", "label": "直接开启支援箱"},
        ],
        "has_grade": True,
    },
    {
        "key": "cosmetic",
        "label": "皮肤装扮",
        "subcategories": [
            {"key": "all", "label": "全部装扮"},
            {"key": "prestige", "label": "至臻皮肤"},
            {"key": "title", "label": "玩家称号"},
            {"key": "lobby", "label": "大厅背景/特别视频"},
            {"key": "myroom", "label": "小屋家具"},
            {"key": "trophy", "label": "小屋奖杯"},
            {"key": "avatar", "label": "形象外观"},
            {"key": "motion", "label": "形象动作"},
            {"key": "avatar_char", "label": "形象角色"},
            {"key": "avatar_set", "label": "形象套装"},
            {"key": "idcard", "label": "名片装扮"},
        ],
        "has_grade": False,
    },
    {
        "key": "other",
        "label": "票券与其他",
        "subcategories": [
            {"key": "all", "label": "全部其他"},
            {"key": "content_ticket", "label": "玩法/内容包解锁券"},
            {"key": "collection", "label": "图鉴收藏物"},
            {"key": "quest_item", "label": "任务道具"},
            {"key": "fishing", "label": "钓鱼竿与渔具"},
            {"key": "life", "label": "生活系统道具"},
            {"key": "life_object", "label": "领地建筑"},
            {"key": "life_artifact", "label": "生活魔力神器"},
        ],
        "has_grade": True,
    },
]


_EQUIP_SLOT_LABEL: dict[int | None, str] = {
    None: "武器",
    0: "武器",
    1: "铠甲",
    2: "头盔",
    3: "饰品",
    4: "手套",
}


_EQUIP_QUALITY_LABEL: dict[int, str] = {
    0: "I普通",
    1: "II高级",
    2: "III顶级",
    3: "IV传说",
}


_CURRENCY_CATALOG_SPECS: list[tuple[int, str, str, str, int]] = [
    # (ElementType, sub, subLabel, fallbackName, defaultCount)
    (3, "core", "核心货币", "免费钻石", 3000),
    (2, "core", "核心货币", "付费钻石", 3000),
    (4, "core", "核心货币", "金币", 50000),
    (12, "core", "核心货币", "天赋特效药", 500),
    (22, "core", "核心货币", "希望粉末", 200),
    (20, "core", "核心货币", "金线", 1000),
    (68, "core", "核心货币", "精炼痕迹", 500),
    (21, "ap", "体力票券", "米饭", 100),
    (23, "ap", "体力票券", "额外米饭", 100),
    (32, "ap", "体力票券", "火把", 100),
    (33, "ap", "体力票券", "额外火把", 100),
    (15, "ap", "体力票券", "鲜血鸡尾酒", 40),
    (24, "ap", "体力票券", "堆叠鲜血鸡尾酒", 40),
    (30, "ap", "体力票券", "活动体力", 20),
    (31, "ap", "体力票券", "堆叠活动体力", 20),
    (35, "ap", "体力票券", "救赎之钥匙", 10),
    (38, "ap", "体力票券", "堆叠救赎钥匙", 10),
    (41, "ap", "体力票券", "约会体力", 10),
    (42, "ap", "体力票券", "堆叠约会体力", 10),
    (71, "ap", "体力票券", "亲密度谈心次数", 10),
    (72, "ap", "体力票券", "堆叠亲密度谈心次数", 10),
    (52, "ap", "体力票券", "角斗场体力", 20),
    (53, "ap", "体力票券", "堆叠角斗场体力", 20),
    (55, "ap", "体力票券", "大型船只出航许可证", 10),
    (16, "coin", "玩法代币", "斗魂奖牌", 1000),
    (18, "coin", "玩法代币", "魔王币", 1000),
    (39, "coin", "玩法代币", "佣兵联盟证书(公会币)", 1000),
    (40, "coin", "玩法代币", "格鲁菲之星", 10000),
    (43, "coin", "玩法代币", "网络币(小游戏币)", 1000),
    (44, "coin", "玩法代币", "装饰币", 1000),
    (54, "coin", "玩法代币", "幸运银币(钓鱼币)", 1000),
    (60, "coin", "玩法代币", "鎏光金币(角斗场币)", 1000),
    (64, "coin", "玩法代币", "领地积分", 10000),
    (73, "coin", "玩法代币", "魔力结晶", 5000),
    (70, "coin", "玩法代币", "阿勒亚筹码", 1000),
]


_RESOURCE_SUB_META: dict[int, tuple[str, str, int]] = {
    9: ("ticket", "抽卡与兑换券", 10),
    3: ("growth", "史莱姆与技能书", 50),
    4: ("crystal", "潜能圣石与魔石", 100),
    8: ("mat", "强化精炼与素材", 100),
    7: ("pattern", "服装图样", 1),
}


def _build_mail_catalog() -> dict[str, list[dict]]:
    names = _ensure_tables()["names"]

    # 1. costume
    cat_costume: list[dict] = []
    for c in playable_costumes():
        cat_costume.append({
            "Type": 11,
            "Id": int(c["CostumeId"]),
            "Name": f"{c['CharName']} · {c['CostumeName']}",
            "CharId": int(c["CharId"]),
            "CharName": str(c["CharName"]),
            "CostumeName": str(c["CostumeName"]),
            "MaxLevel": int(c["MaxLevel"]),
            "Sub": f"g{int(c['Grade'])}",
            "SubLabel": f"★{int(c['Grade'])} 服装",
            "Desc": f"角色Id={int(c['CharId'])} / 满破+{int(c['MaxLevel'])}",
            "Grade": int(c["Grade"]),
            "DefaultCount": 1,
        })

    # 2. equip
    best_equip: dict[tuple[str, int, str], dict] = {}
    eq_tbl: dict = _cached_table("equip", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "EquipmentTable.jsonl")))
    pic_equip_ids: set[int] = set()
    for pr in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "EquipmentPictorialBookTable.jsonl")):
        peid = pr.get("EquipmentId")
        if isinstance(peid, list):
            pic_equip_ids.update(int(x) for x in peid if x)
        elif peid:
            pic_equip_ids.add(int(peid))
    pic_exclusive_puids: set[int] = {
        int(eq_tbl[peid].get("PrivateUniqueCharId") or 0)
        for peid in pic_equip_ids
        if peid in eq_tbl and int(eq_tbl[peid].get("PrivateUniqueCharId") or 0) > 0
    }
    for eid in sorted(eq_tbl):
        r = eq_tbl[eid]
        nm = _clean_item_name(names.get(int(r.get("ItemNameTextId") or 0), ""))
        if not nm:
            continue
        puid = int(r.get("PrivateUniqueCharId") or 0)
        slot_lbl = _EQUIP_SLOT_LABEL.get(r.get("SlotType"), "装备")
        grade = int(r.get("Grade") or 1)
        quality = int(r.get("QualityType") or 0)
        if puid:
            # 专属装备仅保留官服图鉴正式收录项（或未收录角色兜底的 SR/UR 传说档），过滤非图鉴占位档位避免选发混淆
            if int(eid) not in pic_equip_ids and not (
                puid not in pic_exclusive_puids and quality == 3 and grade in (3, 4)
            ):
                continue
        q_lbl = _EQUIP_QUALITY_LABEL.get(quality, "")
        if puid:
            owner_ch = base_char_for_unique(puid)
            owner_nm = names.get(int((owner_ch or {}).get("CharNameTextId") or 0), f"角色#{puid}")
            sub, sub_lbl = "exclusive", "专属装备"
            desc = f"{owner_nm}专属 · {slot_lbl}"
        else:
            sub, sub_lbl = "regular", "普通装备"
            desc = f"{slot_lbl} · MaxLv={int(r.get('MaxLevel') or 9)}"
        dedup_key = (sub, puid, nm)
        item = {
            "Type": 10,
            "Id": int(eid),
            "Name": nm,
            "Sub": sub,
            "SubLabel": sub_lbl,
            "Desc": desc,
            "Grade": grade,
            "Quality": quality,
            "QualityLabel": q_lbl,
            "DefaultCount": 1,
        }
        prev = best_equip.get(dedup_key)
        if prev is None or (grade, quality, int(eid)) > (prev["Grade"], prev["Quality"], prev["Id"]):
            best_equip[dedup_key] = item
    cat_equip: list[dict] = list(best_equip.values())
    cat_equip.sort(key=lambda x: (x["SubLabel"], x["Name"], -x["Grade"], -x["Quality"], x["Id"]))

    # 3. currency
    cur_tbl: dict = _cached_table("currency", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "CurrencyTable.jsonl")))
    cat_currency: list[dict] = []
    for rtype, sub, sub_lbl, fb_name, dcnt in _CURRENCY_CATALOG_SPECS:
        cr = cur_tbl.get(rtype) or {}
        tbl_name = _clean_item_name(names.get(int(cr.get("ItemNameTextId") or 0), ""))
        if rtype == 3:
            disp = "免费钻石"
        elif rtype == 2:
            disp = "付费钻石"
        elif tbl_name and tbl_name != fb_name and rtype in (23, 24, 31, 33, 38, 42):
            disp = f"{fb_name} ({tbl_name})"
        else:
            disp = tbl_name or fb_name
        desc = _clean_item_name(names.get(int(cr.get("ItemDescNameTextId") or 0), ""))
        cat_currency.append({
            "Type": rtype,
            "Id": 0,
            "Name": disp,
            "Sub": sub,
            "SubLabel": sub_lbl,
            "Desc": desc,
            "Grade": 0,
            "DefaultCount": dcnt,
        })

    # 4. material
    cat_material: list[dict] = []
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "ResourceTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(names.get(int(r.get("ItemNameTextId") or 0), ""))
        if rid <= 0 or not nm:
            continue
        st = int(r.get("SortType") or 8)
        sub, sub_lbl, dcnt = _RESOURCE_SUB_META.get(st, ("mat", "道具材料", 10))
        if rid == 1000:
            dcnt = 50
        desc = _clean_item_name(names.get(int(r.get("ItemDescNameTextId") or 0), ""))
        cat_material.append({
            "Type": 8,
            "Id": rid,
            "Name": nm,
            "Sub": sub,
            "SubLabel": sub_lbl,
            "Desc": desc,
            "Grade": int(r.get("Grade") or 1),
            "DefaultCount": dcnt,
        })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "UseItemTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(names.get(int(r.get("ItemNameTextId") or 0), ""))
        if rid > 0 and nm:
            cat_material.append({
                "Type": 14,
                "Id": rid,
                "Name": nm,
                "Sub": "use",
                "SubLabel": "特殊使用道具",
                "Desc": _clean_item_name(names.get(int(r.get("ItemDescNameTextId") or 0), "")),
                "Grade": int(r.get("Grade") or 1),
                "DefaultCount": 1,
            })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "InstantUseItemTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(names.get(int(r.get("ItemNameTextId") or 0), ""))
        if rid > 0 and nm:
            cat_material.append({
                "Type": 29,
                "Id": rid,
                "Name": nm,
                "Sub": "use",
                "SubLabel": "特殊使用道具",
                "Desc": _clean_item_name(names.get(int(r.get("ItemDescNameTextId") or 0), "")),
                "Grade": 1,
                "DefaultCount": 1,
            })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "EquipmentRankChangeItemTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(names.get(int(r.get("ItemNameTextId") or 0), ""))
        if rid > 0 and nm:
            cat_material.append({
                "Type": 69,
                "Id": rid,
                "Name": nm,
                "Sub": "use",
                "SubLabel": "特殊使用道具",
                "Desc": _clean_item_name(names.get(int(r.get("ItemDescNameTextId") or 0), "")),
                "Grade": 4,
                "DefaultCount": 1,
            })
    cat_material.sort(key=lambda x: (x["Type"], x["Sub"] != "ticket", x["Sub"] != "growth", -x["Grade"], x["Id"]))

    # 5. food
    cat_food: list[dict] = []
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "FoodTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(names.get(int(r.get("ItemNameTextId") or 0), ""))
        if rid <= 0 or not nm:
            continue
        ft = int(r.get("FoodType") or 0)
        sub, sub_lbl, dcnt = ("ingredient", "料理食材", 20) if ft == 2 else ("dish", "成品料理", 5)
        cat_food.append({
            "Type": 5,
            "Id": rid,
            "Name": nm,
            "Sub": sub,
            "SubLabel": sub_lbl,
            "Desc": _clean_item_name(names.get(int(r.get("ItemDescNameTextId") or 0), "")),
            "Grade": int(r.get("Grade") or 1),
            "DefaultCount": dcnt,
        })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "CookingTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(names.get(int(r.get("RecipeNameTextId") or 0), ""))
        if rid <= 0 or not nm:
            continue
        cat_food.append({
            "Type": 7,
            "Id": rid,
            "Name": nm,
            "Sub": "recipe",
            "SubLabel": "料理食谱",
            "Desc": _clean_item_name(names.get(int(r.get("ItemDescNameTextId") or 0), "")),
            "Grade": int(r.get("Grade") or 1),
            "DefaultCount": 1,
        })

    # 6. box
    cat_box: list[dict] = []
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "RandomBoxTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(random_box_text(int(r.get("ItemNameRandomBoxTextId") or 0)))
        if rid <= 0 or not nm:
            continue
        dt = int(r.get("DropType") or 0)
        sub, sub_lbl = ("open", "背包可开/自选箱") if dt == 0 else ("direct", "直接开启支援箱")
        desc = _clean_item_name(random_box_text(int(r.get("ItemDescRandomBoxTextId") or 0)))
        cat_box.append({
            "Type": 9,
            "Id": rid,
            "Name": nm,
            "Sub": sub,
            "SubLabel": sub_lbl,
            "Desc": desc,
            "Grade": int(r.get("Grade") or 1),
            "DefaultCount": 1,
        })
    cat_box.sort(key=lambda x: (-x["Grade"], x["Id"]))

    # 7. cosmetic
    cat_cosmetic: list[dict] = []
    costume_labels: dict[int, str] = {int(c["Id"]): str(c["Name"]) for c in cat_costume}
    prestige_labels: dict[int, str] = {}
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "PrestigeSkinTable.jsonl")):
        rid = int(r.get("Id") or 0)
        coid = int(r.get("CostumeId") or 0)
        nm = _clean_item_name(_pick_text(int(r.get("SkinNameTextId") or 0), prefer_name=True))
        if rid > 0 and nm:
            prestige_labels[rid] = nm
            cat_cosmetic.append({
                "Type": 45,
                "Id": rid,
                "Name": nm,
                "Sub": "prestige",
                "SubLabel": "至臻皮肤",
                "Desc": f"对应服装 CostumeId={coid}",
                "Grade": 5,
                "DefaultCount": 1,
            })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "TitleItemTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(_pick_text(int(r.get("TitleNameTextId") or 0)))
        if rid > 0 and nm:
            cat_cosmetic.append({
                "Type": 26,
                "Id": rid,
                "Name": nm,
                "Sub": "title",
                "SubLabel": "玩家称号",
                "Desc": _clean_item_name(local_text(int(r.get("TitleMissionTextId") or 0))),
                "Grade": int(r.get("Grade") or 1),
                "DefaultCount": 1,
            })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "LobbySettingItemTable.jsonl")):
        rid = int(r.get("Id") or 0)
        if rid <= 0 or rid in UNSHIPPED_LOBBY_SETTING_IDS:
            continue
        nm = _clean_item_name(_pick_text(int(r.get("ItemNameTextId") or 0), prefer_name=True))
        inter_id = int(r.get("InteractionId") or 0)
        coid = int(r.get("CostumeId") or 0)
        clabel = costume_labels.get(coid) or prestige_labels.get(coid) or ""
        ltype = int(r.get("Type") or 0)
        if not nm:
            if inter_id > 0:
                nm = f"心契之约 · {clabel}" if clabel else f"心契之约 #{inter_id} (Lobby #{rid})"
            elif ltype in (1, 2, 5):
                nm = f"特别插画 · {clabel} (#{rid})" if clabel else f"特别插画 #{rid}"
            elif ltype == 3:
                nm = f"卡带壁纸 #{rid}"
            elif ltype == 4:
                nm = f"大厅背景 #{rid}"
            else:
                nm = f"大厅装扮 #{rid}"
        item_paths = r.get("ItemPath") or []
        wp_paths = r.get("WallpaperPath") or []
        desc = (
            str(r.get("InteractionResourceName") or "")
            or (str(item_paths[0]) if isinstance(item_paths, list) and item_paths else str(item_paths or ""))
            or (str(wp_paths[0]) if isinstance(wp_paths, list) and wp_paths else str(wp_paths or ""))
            or str(r.get("PrefabName") or "")
        )
        cat_cosmetic.append({
            "Type": 25,
            "Id": rid,
            "Name": nm,
            "Sub": "lobby",
            "SubLabel": "大厅背景/视频",
            "Desc": desc,
            "Grade": 5 if inter_id > 0 else 0,
            "DefaultCount": 1,
        })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "MyRoomItemTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(names.get(int(r.get("ObjectNameTextId") or 0), ""))
        if rid > 0 and nm:
            cat_cosmetic.append({
                "Type": 27,
                "Id": rid,
                "Name": nm,
                "Sub": "myroom",
                "SubLabel": "小屋家具",
                "Desc": _clean_item_name(names.get(int(r.get("ObjectDescNameTextId") or 0), "")),
                "Grade": 0,
                "DefaultCount": 1,
            })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "MyRoomTrophyItemTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(names.get(int(r.get("ObjectNameTextId") or 0), ""))
        if rid > 0 and nm:
            cat_cosmetic.append({
                "Type": 28,
                "Id": rid,
                "Name": nm,
                "Sub": "trophy",
                "SubLabel": "小屋奖杯",
                "Desc": _clean_item_name(names.get(int(r.get("ObjectDescNameTextId") or 0), "")),
                "Grade": 0,
                "DefaultCount": 1,
            })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "AvatarItemTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(names.get(int(r.get("ItemNameTextId") or 0), ""))
        if rid > 0 and nm:
            cat_cosmetic.append({
                "Type": 49,
                "Id": rid,
                "Name": nm,
                "Sub": "avatar",
                "SubLabel": "形象外观",
                "Desc": _clean_item_name(names.get(int(r.get("ItemDescNameTextId") or 0), "")),
                "Grade": 0,
                "DefaultCount": 1,
            })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "AvatarMotionTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(names.get(int(r.get("MotionNameTextId") or 0), ""))
        if rid > 0 and nm:
            cat_cosmetic.append({
                "Type": 50,
                "Id": rid,
                "Name": nm,
                "Sub": "motion",
                "SubLabel": "形象动作",
                "Desc": _clean_item_name(names.get(int(r.get("MotionDescNameTextId") or 0), "")),
                "Grade": 0,
                "DefaultCount": 1,
            })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "AvatarCharTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(names.get(int(r.get("ItemNameTextId") or 0), ""))
        if rid > 0 and nm:
            cat_cosmetic.append({
                "Type": 61,
                "Id": rid,
                "Name": nm,
                "Sub": "avatar_char",
                "SubLabel": "形象角色",
                "Desc": _clean_item_name(names.get(int(r.get("ItemDescNameTextId") or 0), "")),
                "Grade": 0,
                "DefaultCount": 1,
            })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "AvatarSetTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(names.get(int(r.get("ItemNameTextId") or 0), ""))
        if rid > 0 and nm:
            cat_cosmetic.append({
                "Type": 62,
                "Id": rid,
                "Name": nm,
                "Sub": "avatar_set",
                "SubLabel": "形象套装",
                "Desc": _clean_item_name(names.get(int(r.get("ItemDescNameTextId") or 0), "")),
                "Grade": 0,
                "DefaultCount": 1,
            })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "IdCardItemTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(names.get(int(r.get("ItemNameTextId") or 0), ""))
        if rid > 0 and nm:
            sub_nm = _clean_item_name(names.get(int(r.get("ItemSubNameTextId") or 0), ""))
            cat_cosmetic.append({
                "Type": 47,
                "Id": rid,
                "Name": nm,
                "Sub": "idcard",
                "SubLabel": "名片装扮",
                "Desc": sub_nm or _clean_item_name(names.get(int(r.get("FilterNameTextId") or 0), "")),
                "Grade": 0,
                "DefaultCount": 1,
            })

    # 8. other
    cat_other: list[dict] = []
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "ContentTicketTable.jsonl")):
        rid = int(r.get("Id") or 0)
        desc = str(r.get("Description") or "").strip()
        if rid > 0:
            cat_other.append({
                "Type": 19,
                "Id": rid,
                "Name": desc or f"内容券 #{rid}",
                "Sub": "content_ticket",
                "SubLabel": "玩法/内容包解锁券",
                "Desc": f"TicketType={int(r.get('Type') or 0)}",
                "Grade": 0,
                "DefaultCount": 1,
            })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "CollectionTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(names.get(int(r.get("ItemNameTextId") or 0), ""))
        if rid > 0 and nm:
            cat_other.append({
                "Type": 17,
                "Id": rid,
                "Name": nm,
                "Sub": "collection",
                "SubLabel": "图鉴收藏物",
                "Desc": _clean_item_name(names.get(int(r.get("ItemDescNameTextId") or 0), "")),
                "Grade": int(r.get("Grade") or 1),
                "DefaultCount": 1,
            })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "QuestItemTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(names.get(int(r.get("ItemNameTextId") or 0), ""))
        if rid > 0 and nm:
            cat_other.append({
                "Type": 13,
                "Id": rid,
                "Name": nm,
                "Sub": "quest_item",
                "SubLabel": "任务道具",
                "Desc": _clean_item_name(names.get(int(r.get("ItemDescNameTextId") or 0), "")),
                "Grade": 0,
                "DefaultCount": 1,
            })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "FishingRodTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(_pick_text(int(r.get("NameTextId") or 0), prefer_name=True))
        if rid > 0 and nm:
            cat_other.append({
                "Type": 57,
                "Id": rid,
                "Name": nm,
                "Sub": "fishing",
                "SubLabel": "钓鱼竿",
                "Desc": _clean_item_name(_pick_text(int(r.get("DescLocalTextId") or 0))),
                "Grade": 0,
                "DefaultCount": 1,
            })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "FishingItemTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(_pick_text(int(r.get("NameTextId") or 0), prefer_name=True))
        if rid > 0 and nm:
            cat_other.append({
                "Type": 58,
                "Id": rid,
                "Name": nm,
                "Sub": "fishing",
                "SubLabel": "渔具道具",
                "Desc": _clean_item_name(_pick_text(int(r.get("DescLocalTextId") or 0))),
                "Grade": 0,
                "DefaultCount": 1,
            })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "LifeItemTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(_pick_text(int(r.get("NameTextId") or 0), prefer_name=True))
        if rid > 0 and nm:
            cat_other.append({
                "Type": 66,
                "Id": rid,
                "Name": nm,
                "Sub": "life",
                "SubLabel": "生活系统道具",
                "Desc": _clean_item_name(_pick_text(int(r.get("DescLocalTextId") or 0))),
                "Grade": 0,
                "DefaultCount": 10,
            })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "LifeObjectGroupTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(_pick_text(int(r.get("NameTextId") or 0), prefer_name=True))
        if rid > 0 and nm:
            cat_other.append({
                "Type": 65,
                "Id": rid,
                "Name": nm,
                "Sub": "life_object",
                "SubLabel": "领地建筑",
                "Desc": _clean_item_name(_pick_text(int(r.get("DescLocalTextId") or 0))),
                "Grade": 0,
                "DefaultCount": 1,
            })
    for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "LifeActionArtifactTable.jsonl")):
        rid = int(r.get("Id") or 0)
        nm = _clean_item_name(names.get(int(r.get("ItemNameTextId") or 0), ""))
        if rid > 0 and nm:
            cat_other.append({
                "Type": 74,
                "Id": rid,
                "Name": nm,
                "Sub": "life_artifact",
                "SubLabel": "生活魔力神器",
                "Desc": _clean_item_name(names.get(int(r.get("ItemDescNameTextId") or 0), "")),
                "Grade": int(r.get("Grade") or 1),
                "DefaultCount": 1,
            })

    return {
        "costume": cat_costume,
        "equip": cat_equip,
        "currency": cat_currency,
        "material": cat_material,
        "food": cat_food,
        "box": cat_box,
        "cosmetic": cat_cosmetic,
        "other": cat_other,
    }


def mail_catalog_meta() -> list[dict]:
    """返回邮件发放全品类目录元数据（含各分类数量与子分类列表）。"""
    by_cat: dict = _cached_table("mail_catalog", _build_mail_catalog)
    out: list[dict] = []
    for meta in MAIL_CATALOG_CATEGORIES:
        items = by_cat.get(meta["key"]) or []
        out.append({
            "key": meta["key"],
            "label": meta["label"],
            "count": len(items),
            "subcategories": list(meta["subcategories"]),
            "has_grade": bool(meta.get("has_grade")),
        })
    return out


def mail_catalog_items(category: str) -> list[dict]:
    """返回指定大类下的所有可发放物品（返回浅拷贝避免污染只读缓存）。"""
    by_cat: dict = _cached_table("mail_catalog", _build_mail_catalog)
    return [dict(r) for r in (by_cat.get(str(category or "").strip()) or [])]


def progression_cosmetic_catalog() -> dict[str, list[dict]]:
    categories = {
        26: "titles", 25: "lobby", 27: "myroom", 28: "trophies",
        49: "avatar", 50: "avatar", 61: "avatar", 47: "idcards",
    }
    out: dict[str, list[dict]] = {key: [] for key in categories.values()}
    for row in mail_catalog_items("cosmetic"):
        key = categories.get(int(row.get("Type") or 0))
        if key:
            out[key].append(row)
    return out


CONTENT_OPEN_GROUP_META: dict[int, tuple[str, str]] = {
    1: ("pack", "内容包(Pack)"),
    2: ("hunting", "狩猎场"),
    4: ("core_ui", "抽卡系统"),
    5: ("core_ui", "限时活动入口"),
    6: ("core_ui", "商店入口"),
    11: ("core_ui", "魔兽追踪者"),
    13: ("monthly", "月卡与高级签到"),
    14: ("core_ui", "狩猎派遣"),
    16: ("core_ui", "我的小屋"),
    17: ("core_ui", "公会系统"),
    18: ("core_ui", "救赎之塔(肉鸽)"),
    19: ("core_ui", "格鲁菲餐厅(约会)"),
    20: ("core_ui", "钓鱼捕鱼笼"),
    21: ("core_ui", "策略宾果"),
    22: ("core_ui", "角色人气投票"),
    23: ("core_ui", "亲密度系统"),
    24: ("core_ui", "奇幻广场领地"),
}


_MONTHLY_TICKET_NAMES: dict[int, str] = {
    1: "标准月卡签到",
    2: "豪华月卡签到",
    3: "月卡钻石 1",
    4: "月卡钻石 2",
    5: "每日抽卡券月卡 1",
    6: "每日抽卡券月卡 2",
    7: "每日筛选抽卡券月卡 1",
    8: "每日抽卡券月卡 3",
    9: "每日筛选抽卡券月卡 2",
    10: "每日抽卡券月卡 4",
}


CONTENT_OPEN_CORE_UI_TICKETS: list[int] = [
    41, 51, 61, 11, 12, 14, 110, 1101, 13001, 13003, 3007, 42, 800001, 800002,
]


def _strip_rich_tags(text: str) -> str:
    import re
    s = re.sub(r"<[^>]+>", "", str(text or ""))
    return s.replace("\\n", " ").replace("\n", " ").strip()


def content_open_catalog() -> list[dict]:
    """返回全部 90 个官方功能开放节点（按核心UI / 内容包 / 狩猎场 / 月卡分类，带共用票券标注）。"""
    def _build():
        names = _ensure_tables()["names"]
        ct_tbl: dict = _cached_table("content_ticket", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "ContentTicketTable.jsonl")))
        packs = _pack_table()
        raw_rows = _load_jsonl(os.path.join(COMMON_TABLE_DIR, "ContentOpenTable.jsonl"))

        prelim: list[dict] = []
        by_ticket: dict[int, list[str]] = {}
        for r in raw_rows:
            gid = int(r.get("GroupId") or 0)
            eid = int(r.get("Id") or 0)
            tid = int(r.get("TicketId") or 0)
            cat, glabel = CONTENT_OPEN_GROUP_META.get(gid, ("core_ui", f"功能组 {gid}"))
            ct = ct_tbl.get(tid) or {}
            ct_desc = str(ct.get("Description") or "").strip()
            help_txt = _strip_rich_tags(local_text(int(r.get("OpenHelpLocalTextId") or 0)))

            if gid == 1:
                pr = packs.get(eid) or {}
                pnm = _clean_item_name(names.get(int(pr.get("PackNameTextId") or 0), "") or local_text(int(pr.get("PackNameTextId") or 0)))
                title = f"{pnm or f'Pack {eid}'} (Pack {eid})"
            elif gid == 2:
                pr = packs.get(eid) or {}
                pnm = _clean_item_name(names.get(int(pr.get("PackNameTextId") or 0), "") or local_text(int(pr.get("PackNameTextId") or 0)))
                title = f"{pnm or f'故事包 {eid}'} · 狩猎场 (Pack {eid})"
            elif gid == 13:
                title = _MONTHLY_TICKET_NAMES.get(eid, f"月卡/高级签到 #{eid}")
            elif gid == 23:
                title = "亲密度入口解锁" if eid == 1 else "亲密度互动解锁"
            else:
                title = glabel

            row = {
                "GroupId": gid,
                "Id": eid,
                "Category": cat,
                "GroupLabel": glabel,
                "Title": title,
                "TicketId": tid,
                "TicketDesc": ct_desc,
                "HelpText": help_txt,
                "IsTimed": gid == 13,
            }
            prelim.append(row)
            if tid > 0:
                by_ticket.setdefault(tid, []).append(title)

        for row in prelim:
            shared = by_ticket.get(int(row["TicketId"]), [])
            row["SharedCount"] = len(shared)
            others = [t for t in shared if t != row["Title"]]
            row["SharedPreview"] = "、".join(others[:4]) + ("..." if len(others) > 4 else "")

        cat_order = {"core_ui": 0, "pack": 1, "hunting": 2, "monthly": 3}
        prelim.sort(key=lambda x: (cat_order.get(x["Category"], 9), x["GroupId"], x["Id"]))
        return prelim

    return [dict(r) for r in _cached_table("content_open_catalog", _build)]


def content_open_timed_tickets() -> set[int]:
    return {int(r["TicketId"]) for r in content_open_catalog() if r.get("IsTimed") and int(r.get("TicketId") or 0) > 0}


def content_open_ticket_is_timed(ticket_id: int) -> bool:
    return int(ticket_id or 0) in content_open_timed_tickets()


def content_open_preset_tickets(preset: str) -> list[int]:
    p = str(preset or "").strip().lower()
    rows = content_open_catalog()
    if p == "core_ui":
        return list(CONTENT_OPEN_CORE_UI_TICKETS)
    if p == "all_packs":
        return sorted({int(r["TicketId"]) for r in rows if r["Category"] in ("pack", "hunting") and int(r["TicketId"] or 0) > 0})
    if p == "all_monthly":
        return sorted({int(r["TicketId"]) for r in rows if r["IsTimed"] and int(r["TicketId"] or 0) > 0})
    if p == "all_permanent":
        return sorted({int(r["TicketId"]) for r in rows if not r["IsTimed"] and int(r["TicketId"] or 0) > 0})
    return []

