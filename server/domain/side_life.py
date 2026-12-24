# -*- coding: utf-8 -*-
"""Category 2 独立玩法域 B：生活系统 + 生活动作 (Life & LifeAction, 41 个端点)。"""
from __future__ import annotations

import copy
import random
import time

import gamedata
import live_ops
from store import repo
from store.repos import economy_repo
from store.uow import UnitOfWork

from . import clock, economy

SEC_LIFE = "side:life"
SEC_LIFE_ACTION = "side:life_action"


def _now_ms() -> int:
    return int(time.time() * 1000)


def _load_dict(account_id: int, sec: str) -> dict:
    raw = repo.get_section(account_id, sec)
    return copy.deepcopy(raw) if isinstance(raw, dict) else {}


# ================================================================== 生活系统 (29)
def _life_state(account_id: int) -> dict:
    st = _load_dict(account_id, SEC_LIFE)
    st.setdefault("coin", 5000)
    st.setdefault("world_id", 1)
    st.setdefault("chunks", [1, 2])
    st.setdefault("char_level", {
        "LoggingLevel": 1, "LoggingExp": 0,
        "MiningLevel": 1, "MiningExp": 0,
        "FarmingLevel": 1, "FarmingExp": 0,
    })
    st.setdefault("places", {})
    st.setdefault("tools", {"1": 1, "2": 1, "3": 1})
    st.setdefault("buffs", [])
    st.setdefault("citizens", {})
    st.setdefault("next_citizen", 1)
    st.setdefault("collections", [])
    st.setdefault("helpers", {})
    st.setdefault("next_helper", 1)
    st.setdefault("helper_gacha", {})
    st.setdefault("assign_time", _now_ms())
    st.setdefault("shop_buys", {})
    return st


def _user_info_dict(st: dict) -> dict:
    return {
        "LifeCoin": int(st.get("coin") or 0),
        "LifeWorldId": int(st.get("world_id") or 1),
        "LifeCharLevelInfo": dict(st.get("char_level") or {}),
        "ChunkId": [int(x) for x in (st.get("chunks") or [1])],
    }


def _place_list(st: dict) -> list[dict]:
    mp = st.get("places") or {}
    return [dict(mp[k]) for k in sorted(mp, key=lambda x: int(x) if str(x).isdigit() else 0)]


def _helper_list(st: dict) -> list[dict]:
    mp = st.get("helpers") or {}
    return [dict(mp[k]) for k in sorted(mp, key=lambda x: int(x) if str(x).isdigit() else 0)]


def _citizen_list(st: dict) -> list[dict]:
    mp = st.get("citizens") or {}
    return [dict(mp[k]) for k in sorted(mp, key=lambda x: int(x) if str(x).isdigit() else 0)]


def add_life_coin(account_id: int, delta: int) -> int:
    with UnitOfWork(account_id):
        st = _life_state(account_id)
        st["coin"] = max(0, int(st.get("coin") or 0) + int(delta))
        repo.save_section(account_id, SEC_LIFE, st)
        return int(st["coin"])


def add_mana_crystal(account_id: int, delta: int) -> int:
    with UnitOfWork(account_id):
        st = _la_state(account_id)
        st["mana_crystal"] = max(0, int(st.get("mana_crystal") or 0) + int(delta))
        repo.save_section(account_id, SEC_LIFE_ACTION, st)
        return int(st["mana_crystal"])


def grant_life_artifact(account_id: int, art_id: int, count: int = 1) -> list[dict]:
    aid = int(art_id or 0)
    if aid <= 0:
        return []
    row = gamedata.life_action_artifact_row(aid) or {}
    grade = max(1, int(row.get("Grade") or 3))
    created: list[dict] = []
    with UnitOfWork(account_id):
        st = _la_state(account_id)
        arts = st.setdefault("artifacts", {})
        cols = [int(x) for x in (st.get("collection_ids") or [])]
        for _ in range(max(1, int(count or 1))):
            seq = int(st.get("next_art") or 1)
            st["next_art"] = seq + 1
            art = _make_artifact(seq, aid)
            art["Artifact"]["Grade"] = grade
            art["Artifact"]["SourceKey"] = "mail"
            arts[str(seq)] = art
            created.append(art)
        if aid not in cols:
            cols.append(aid)
        st["collection_ids"] = cols
        repo.save_section(account_id, SEC_LIFE_ACTION, st)
    return created


def life_info(account_id: int) -> dict:
    st = _life_state(account_id)
    owned_items = economy_repo.list_items(account_id)
    life_items = [dict(it) for it in owned_items if int(it.get("Type") or 0) == 66 and int(it.get("Count") or 0) > 0]
    life_furn = [dict(it) for it in owned_items if int(it.get("Type") or 0) == 65 and int(it.get("Count") or 0) > 0]
    return {
        "ObjectPlaceInfo": _place_list(st),
        "LifeUserInfo": _user_info_dict(st),
        "LifeItemInfo": life_items,
        "LifeFurnishingsInfo": life_furn,
        "LifeToolInfo": [{"GroupId": int(k), "Id": int(v)} for k, v in sorted((st.get("tools") or {}).items())],
        "LifeDurationBuffInfo": list(st.get("buffs") or []),
        "LifeCitizenList": _citizen_list(st),
        "LifeCollectionId": [int(x) for x in (st.get("collections") or [])],
        "HelperInfo": _helper_list(st),
        "HelperGachaInfo": list((st.get("helper_gacha") or {}).values()),
    }


def life_user_info(account_id: int) -> dict:
    st = _life_state(account_id)
    return {
        "LifeUserInfo": _user_info_dict(st),
        "LifeCitizenList": _citizen_list(st),
        "HelperInfo": _helper_list(st),
    }


def life_world_choice(account_id: int, world_id: int) -> dict:
    wid = max(1, int(world_id or 1))
    with UnitOfWork(account_id):
        st = _life_state(account_id)
        st["world_id"] = wid
        repo.save_section(account_id, SEC_LIFE, st)
    return {
        "RewardInfoBundle": economy.empty_bundle(),
        "ChunkId": [int(x) for x in st["chunks"]],
        "ActionObjectEffect": [],
        "ActionObjectEffectValid": True,
    }


def life_world_chunk_expand(account_id: int, chunk_id: int) -> dict:
    cid = int(chunk_id or 0)
    with UnitOfWork(account_id):
        st = _life_state(account_id)
        chunks = [int(x) for x in (st.get("chunks") or [1])]
        if cid > 0 and cid not in chunks:
            chunks.append(cid)
            st["chunks"] = chunks
            repo.save_section(account_id, SEC_LIFE, st)
    return {"LifeUserInfo": _user_info_dict(st)}


def life_object_place_save(account_id: int, place_info: dict) -> dict:
    p = dict(place_info or {"ChunkId": 1, "Object": []})
    cid = int(p.get("ChunkId") or 1)
    with UnitOfWork(account_id):
        st = _life_state(account_id)
        st["places"][str(cid)] = p
        repo.save_section(account_id, SEC_LIFE, st)
    return {
        "ObjectPlaceInfo": p,
        "ActionObjectEffect": [],
        "ActionObjectEffectValid": True,
    }


def life_object_unplace_save(account_id: int, unplace_info: dict) -> dict:
    up = dict(unplace_info or {})
    cid = int(up.get("ChunkId") or 1)
    rm_indices = {int(o.get("Index") or 0) for o in (up.get("Object") or []) if isinstance(o, dict)}
    with UnitOfWork(account_id):
        st = _life_state(account_id)
        cur = dict(st["places"].get(str(cid)) or {"ChunkId": cid, "Object": []})
        if rm_indices:
            cur["Object"] = [o for o in (cur.get("Object") or []) if int(o.get("Index") or 0) not in rm_indices]
        else:
            cur["Object"] = []
        st["places"][str(cid)] = cur
        repo.save_section(account_id, SEC_LIFE, st)
    return {
        "RewardInfoBundle": economy.empty_bundle(),
        "HelperInfo": _helper_list(st),
        "ActionObjectEffect": [],
        "ActionObjectEffectValid": True,
    }


def life_object_build_completed(account_id: int, place_info: dict) -> dict:
    p = dict(place_info or {"ChunkId": 1, "Object": []})
    for o in (p.get("Object") or []):
        if isinstance(o, dict):
            o["Status"] = 2
    cid = int(p.get("ChunkId") or 1)
    with UnitOfWork(account_id):
        st = _life_state(account_id)
        st["places"][str(cid)] = p
        repo.save_section(account_id, SEC_LIFE, st)
    return {"ObjectPlaceInfo": p}


def life_cheat_build_complete(account_id: int) -> dict:
    """调试作弊：将生活区所有区块内建筑立即设为建造完成状态。"""
    completed = 0
    with UnitOfWork(account_id):
        st = _life_state(account_id)
        places = st.get("places") or {}
        for p in places.values():
            if not isinstance(p, dict):
                continue
            for o in (p.get("Object") or []):
                if isinstance(o, dict):
                    o["Status"] = 2
                    for tk in ("CompleteTime", "BuildEndTime", "EndTime"):
                        if tk in o:
                            o[tk] = 0
                    completed += 1
        repo.save_section(account_id, SEC_LIFE, st)
    return {"completed_count": completed}


def life_cheat_regen(account_id: int) -> dict:
    """调试作弊：立即重置生活区全部采集点与生产建筑的再生冷却时间。"""
    refreshed = 0
    with UnitOfWork(account_id):
        st = _life_state(account_id)
        st["regen_at"] = _now_ms()
        places = st.get("places") or {}
        for p in places.values():
            if not isinstance(p, dict):
                continue
            for o in (p.get("Object") or []):
                if isinstance(o, dict):
                    for ck in ("RegenTime", "NextRegenTime", "CooldownEndTime", "CoolTime"):
                        if ck in o:
                            o[ck] = 0
                    refreshed += 1
        repo.save_section(account_id, SEC_LIFE, st)
    return {"regen_count": refreshed, "regen_at": st["regen_at"]}


def life_object_position_save(account_id: int, move_infos: list[dict]) -> None:
    with UnitOfWork(account_id):
        st = _life_state(account_id)
        for mv in (move_infos or []):
            after = mv.get("AfterObjectPlaceInfo") if isinstance(mv, dict) else None
            if isinstance(after, dict):
                st["places"][str(int(after.get("ChunkId") or 1))] = after
        repo.save_section(account_id, SEC_LIFE, st)


def life_object_position_delta_save(account_id: int, dx: int, dy: int, move_infos: list[dict]) -> None:
    with UnitOfWork(account_id):
        st = _life_state(account_id)
        for mv in (move_infos or []):
            if not isinstance(mv, dict):
                continue
            cid = str(int(mv.get("ChunkId") or 1))
            oid = int(mv.get("ObjectId") or 0)
            p = dict(st["places"].get(cid) or {"ChunkId": int(cid), "Object": []})
            objs = [dict(o) for o in (p.get("Object") or []) if isinstance(o, dict)]
            for o in objs:
                if int(o.get("ObjectId") or 0) == oid:
                    o["X"] = int(mv.get("X") or o.get("X") or 0) + int(dx or 0)
                    o["Y"] = int(mv.get("Y") or o.get("Y") or 0) + int(dy or 0)
                    o["Rotate"] = int(mv.get("Rotate") or o.get("Rotate") or 0)
            p["Object"] = objs
            st["places"][cid] = p
        repo.save_section(account_id, SEC_LIFE, st)


def life_object_gathering(account_id: int, places: list[dict]) -> dict:
    with UnitOfWork(account_id):
        st = _life_state(account_id)
        cl = dict(st.get("char_level") or {})
        cl["LoggingExp"] = int(cl.get("LoggingExp") or 0) + 25
        if cl["LoggingExp"] >= int(cl.get("LoggingLevel") or 1) * 100:
            cl["LoggingExp"] = 0
            cl["LoggingLevel"] = int(cl.get("LoggingLevel") or 1) + 1
        cl["MiningExp"] = int(cl.get("MiningExp") or 0) + 25
        cl["FarmingExp"] = int(cl.get("FarmingExp") or 0) + 25
        st["char_level"] = cl
        for p in (places or []):
            if isinstance(p, dict):
                st["places"][str(int(p.get("ChunkId") or 1))] = p
        repo.save_section(account_id, SEC_LIFE, st)
        bundle = economy.grant_rewards(account_id, [{"Type": 4, "Id": 0, "Count": 500}], source="life_gathering")
        return {
            "LifeCharLevelInfo": cl,
            "RewardInfoBundle": bundle,
            "ObjectPlaceInfo": list(places or []) or _place_list(st),
            "NewCollectionId": [],
        }


def life_seeding(account_id: int, seedings: list[dict]) -> dict:
    with UnitOfWork(account_id):
        st = _life_state(account_id)
        out: list[dict] = []
        for row in (seedings or []):
            if isinstance(row, dict) and isinstance(row.get("ObjectPlaceInfo"), dict):
                p = row["ObjectPlaceInfo"]
                st["places"][str(int(p.get("ChunkId") or 1))] = p
                out.append(p)
        repo.save_section(account_id, SEC_LIFE, st)
    return {"ObjectPlaceInfo": out or _place_list(st)}


def life_citizen_save(account_id: int, citizen_info: dict, place_info: dict | None = None, recruit: bool = False) -> dict:
    c = dict(citizen_info or {})
    with UnitOfWork(account_id):
        st = _life_state(account_id)
        if isinstance(place_info, dict) and place_info.get("ChunkId"):
            st["places"][str(int(place_info["ChunkId"]))] = place_info
        cidx = int(c.get("CitizenIndex") or 0)
        if not cidx or recruit:
            cidx = int(st.get("next_citizen") or 1)
            st["next_citizen"] = cidx + 1
            c["CitizenIndex"] = cidx
        c.setdefault("CitizenSlotId", 1)
        c.setdefault("AvatarInfo", {"UseCharId": 10, "UseCostumeId": 101})
        st["citizens"][str(cidx)] = c
        repo.save_section(account_id, SEC_LIFE, st)
    return {"CitizenInfo": c}


def life_helper_gacha(account_id: int, place_info: dict | None = None) -> dict:
    cid = int((place_info or {}).get("ChunkId") or 1)
    with UnitOfWork(account_id):
        st = _life_state(account_id)
        seq = int(st.get("next_helper") or 1)
        st["next_helper"] = seq + 1
        cand = {
            "HelperIndex": seq,
            "HelperId": 101,
            "HelperSlotId": cid,
            "HelperName": f"助手{seq}",
            "AvatarInfo": {"UseCharId": 10, "UseCostumeId": 101},
            "WorkType": 1,
            "WorkId": 1,
            "AssignDate": _now_ms(),
        }
        st["helper_gacha"][str(cid)] = {"HelperSlotId": cid, "Gacha": [cand]}
        repo.save_section(account_id, SEC_LIFE, st)
    return {"HelperInfo": [cand]}


def life_helper_gacha_delete(account_id: int, place_info: dict | None = None) -> None:
    cid = str(int((place_info or {}).get("ChunkId") or 1))
    with UnitOfWork(account_id):
        st = _life_state(account_id)
        st["helper_gacha"].pop(cid, None)
        repo.save_section(account_id, SEC_LIFE, st)


def life_helper_recruit(account_id: int, helper_info: dict) -> dict:
    h = dict(helper_info or {})
    with UnitOfWork(account_id):
        st = _life_state(account_id)
        hidx = int(h.get("HelperIndex") or 0)
        if not hidx:
            hidx = int(st.get("next_helper") or 1)
            st["next_helper"] = hidx + 1
            h["HelperIndex"] = hidx
        h.setdefault("HelperId", 101)
        h.setdefault("HelperSlotId", 1)
        h.setdefault("HelperName", f"助手{hidx}")
        h.setdefault("AssignDate", _now_ms())
        st["helpers"][str(hidx)] = h
        repo.save_section(account_id, SEC_LIFE, st)
    return {"HelperInfo": _helper_list(st), "RewardBundle": economy.empty_bundle()}


def life_helper_assign(account_id: int, helper_info: dict) -> dict:
    return life_helper_recruit(account_id, helper_info)


def life_helper_fire(account_id: int, helper_info: dict) -> dict:
    hidx = str(int((helper_info or {}).get("HelperIndex") or 0))
    with UnitOfWork(account_id):
        st = _life_state(account_id)
        st["helpers"].pop(hidx, None)
        repo.save_section(account_id, SEC_LIFE, st)
    return {"RewardBundle": economy.empty_bundle(), "HelperInfo": _helper_list(st)}


def life_helper_rename(account_id: int, helper_info: dict) -> None:
    h = dict(helper_info or {})
    hidx = str(int(h.get("HelperIndex") or 0))
    with UnitOfWork(account_id):
        st = _life_state(account_id)
        if hidx in st["helpers"]:
            st["helpers"][hidx]["HelperName"] = str(h.get("HelperName") or st["helpers"][hidx].get("HelperName") or "助手")
            repo.save_section(account_id, SEC_LIFE, st)


def life_helper_reward_info(account_id: int) -> dict:
    st = _life_state(account_id)
    return {"AssignTime": int(st.get("assign_time") or _now_ms()), "RewardBundle": economy.empty_bundle()}


def life_helper_reward_claim(account_id: int) -> dict:
    with UnitOfWork(account_id):
        st = _life_state(account_id)
        st["assign_time"] = _now_ms()
        repo.save_section(account_id, SEC_LIFE, st)
        bundle = economy.grant_rewards(account_id, [{"Type": 4, "Id": 0, "Count": 500}], source="life_helper_rw")
        return {"RewardBundle": bundle, "HelperInfo": _helper_list(st)}


def life_cooking(account_id: int, cook_id: int, count: int) -> dict:
    cid = int(cook_id or 1)
    cnt = max(1, int(count or 1))
    row = gamedata.life_cook_row(cid) or {}
    rid = int(row.get("ResultItemId") or 1001)
    rt = int(row.get("ResultItemType") or 5)
    bundle = economy.grant_rewards(account_id, [{"Type": rt, "Id": rid, "Count": cnt}], source=f"life_cook {cid}")
    return {"RewardInfoBundle": bundle}


def life_crafting(account_id: int, craft_id: int, count: int) -> dict:
    cnt = max(1, int(count or 1))
    bundle = economy.grant_rewards(account_id, [{"Type": 4, "Id": 0, "Count": 300 * cnt}], source=f"life_craft {craft_id}")
    return {"RewardInfoBundle": bundle}


def life_eat_food(account_id: int, use_items: list[dict]) -> dict:
    now = _now_ms() + 1800_000
    buffs = [{"ItemId": int(it.get("Id") or 1001), "EndTime": now} for it in (use_items or []) if isinstance(it, dict)]
    if not buffs:
        buffs = [{"ItemId": 1001, "EndTime": now}]
    with UnitOfWork(account_id):
        st = _life_state(account_id)
        st["buffs"] = buffs
        repo.save_section(account_id, SEC_LIFE, st)
    return {"EatFoodInfo": buffs}


def life_tool_upgrade(account_id: int, group_id: int) -> dict:
    gid = max(1, int(group_id or 1))
    with UnitOfWork(account_id):
        st = _life_state(account_id)
        new_id = int((st.get("tools") or {}).get(str(gid)) or 1) + 1
        st.setdefault("tools", {})[str(gid)] = new_id
        repo.save_section(account_id, SEC_LIFE, st)
    return {"GroupId": gid, "Id": new_id}


def life_shop_buy_info(account_id: int) -> dict:
    st = _life_state(account_id)
    now = clock.now_ms()
    return {
        "BuyInfo": list((st.get("shop_buys") or {}).values()),
        "DailyResetTime": clock.next_daily_ms(now),
        "WeeklyResetTime": clock.next_weekly_ms(now),
        "MonthlyResetTime": clock.next_monthly_ms(now),
    }


def life_shop_buy(account_id: int, group_id: int, item_id: int, buy_count: int) -> dict:
    gid = int(group_id or 1)
    iid = int(item_id or 1)
    cnt = int(buy_count or 1)
    if cnt <= 0 or cnt > 999:
        raise ValueError(f"Invalid life_shop_buy count={cnt}")
    row = gamedata.life_buy_item_row(gid, iid)
    if not row:
        raise ValueError(f"Unknown LifeBuyItem group={gid} id={iid}")
    rt = int(row.get("ItemType") or 0)
    rid = int(row.get("ItemId") or 0)
    rc = max(1, int(row.get("ItemCount") or 1)) * cnt
    if rt <= 0:
        raise ValueError(f"Invalid reward config for LifeBuyItem {gid}/{iid}")

    shop_free = bool(live_ops.get_overrides().get("shop_free", False))
    ptype = int(row.get("PriceType") or 64)
    pcnt = int(row.get("PriceCount") or 0) * cnt
    lim_cnt = int(row.get("PurchaseLimitCount") or 0)
    k = f"{gid}:{iid}"
    with UnitOfWork(account_id):
        st = _life_state(account_id)
        cur = dict(st["shop_buys"].get(k) or {"GroupId": gid, "Id": iid, "BuyCount": 0})
        if lim_cnt > 0 and int(cur.get("BuyCount") or 0) + cnt > lim_cnt:
            raise ValueError(f"Life shop limit exceeded {k}: {cur.get('BuyCount')}+{cnt}>{lim_cnt}")
        if ptype > 0 and pcnt > 0 and not shop_free:
            economy.consume_currency(account_id, ptype, pcnt)
        cur["BuyCount"] = int(cur.get("BuyCount") or 0) + cnt
        st["shop_buys"][k] = cur
        repo.save_section(account_id, SEC_LIFE, st)
        bundle = economy.grant_rewards(account_id, [{"Type": rt, "Id": rid, "Count": rc}], source=f"life_shop {k}")
        return {"RewardInfo": bundle}


def life_shop_sell(account_id: int, sell_items: list[dict]) -> dict:
    if not sell_items:
        return {"RewardInfo": economy.empty_bundle()}
    payout_total = 0
    payout_type = 64
    with UnitOfWork(account_id):
        for x in sell_items:
            if not isinstance(x, dict):
                continue
            inven = int(x.get("InvenIndex") or 0)
            cnt = int(x.get("SellCount") if "SellCount" in x else (x.get("Count") if "Count" in x else 1))
            if inven <= 0 or cnt <= 0:
                raise ValueError(f"Invalid life_shop_sell item inven={inven} count={cnt}")
            owned = economy_repo.get_item_by_inven(account_id, inven)
            if not owned:
                raise ValueError(f"Life sell item not found: inven={inven}")
            economy_repo.consume_item_by_inven(account_id, inven, cnt)
            gid = int(x.get("GroupId") or 1)
            iid = int(x.get("Id") or owned.get("Id") or 0)
            srow = gamedata.life_sell_item_row(gid, iid)
            if srow:
                payout_type = int(srow.get("PriceType") or 64)
                payout_total += max(1, int(srow.get("PriceCount") or 1)) * cnt
            else:
                payout_total += 50 * cnt
        bundle = (
            economy.grant_rewards(account_id, [{"Type": payout_type, "Id": 0, "Count": payout_total}], source="life_sell")
            if payout_total > 0
            else economy.empty_bundle()
        )
        return {"RewardInfo": bundle}


# ================================================================== 生活动作 (12)
def _la_state(account_id: int) -> dict:
    st = _load_dict(account_id, SEC_LIFE_ACTION)
    st.setdefault("mana_crystal", 1000)
    st.setdefault("next_art", 1)
    st.setdefault("next_battle", 1)
    st.setdefault("pending_battle_id", 0)
    st.setdefault("pending_battle", {})
    st.setdefault("last_settlement", {
        "BattleId": 0, "Result": 0, "SettleSource": 0, "FirstClearGranted": False,
        "GrantResult": {"Version": 1, "Reward": [], "FirstClear": [], "Artifact": [], "PromotedArtifactInstanceId": []},
        "StageId": 0,
    })
    st.setdefault("stages", {})
    st.setdefault("artifacts", {})
    st.setdefault("characters", {})
    st.setdefault("last_char_id", 1)
    st.setdefault("collection_ids", [])
    return st


def _make_artifact(seq: int, art_id: int = 1) -> dict:
    return {
        "Artifact": {
            "ArtifactInstanceId": seq,
            "ArtifactId": art_id,
            "Grade": 3,
            "Level": 1,
            "MainOption": {"StatsType": 1, "Value": 10.0, "CalculationType": 1},
            "SubOption": [],
            "IsActive": True,
            "CollectionNew": True,
            "SourceKey": "battle",
        },
        "IsLock": False,
        "EquipCharacterId": 0,
        "EquipSlot": 0,
    }


def _la_char_list(st: dict) -> list[dict]:
    arts = list((st.get("artifacts") or {}).values())
    chars = st.get("characters") or {}
    out: list[dict] = []
    for cid_str, cobj in sorted(chars.items(), key=lambda kv: int(kv[0]) if str(kv[0]).isdigit() else 0):
        cid = int(cid_str)
        eq_arts = [dict(a) for a in arts if int(a.get("EquipCharacterId") or 0) == cid]
        out.append({
            "CharacterId": cid,
            "SkillLevel": list(cobj.get("SkillLevel") or []),
            "EquippedArtifact": eq_arts,
            "SetEffect": [],
        })
    return out


def la_info(account_id: int) -> dict:
    st = _la_state(account_id)
    arts = list((st.get("artifacts") or {}).values())
    cols = [int(x) for x in (st.get("collection_ids") or [])]
    return {
        "PendingBattleId": int(st.get("pending_battle_id") or 0),
        "PendingBattle": dict(st.get("pending_battle") or {}),
        "Settlement": dict(st.get("last_settlement") or {}),
        "StageInfo": list((st.get("stages") or {}).values()),
        "CurrentStatus": {
            "ManaCrystal": int(st.get("mana_crystal") or 0),
            "ArtifactCount": len(arts),
            "ActiveArtifactCount": len(arts),
            "CollectionArtifactId": cols,
        },
        "ManagementStatus": {
            "LastCharacterId": int(st.get("last_char_id") or 1),
            "Character": _la_char_list(st),
            "CollectionEffect": [],
            "ObjectEffect": [],
        },
        "Artifact": arts,
    }


def la_battle_enter(account_id: int, stage_id: int, char_id: int) -> dict:
    sid = max(1, int(stage_id or 1))
    cid = max(1, int(char_id or 1))
    with UnitOfWork(account_id):
        st = _la_state(account_id)
        bid = int(st.get("next_battle") or 1)
        st["next_battle"] = bid + 1
        st["last_char_id"] = cid
        st["pending_battle_id"] = bid
        binfo = {
            "BattleId": bid,
            "StageId": sid,
            "CharacterId": cid,
            "CharacterSnapshot": {
                "SnapshotVersion": 1,
                "CharacterId": cid,
                "SkillLevel": [],
                "EquippedArtifact": [],
                "ManagementArtifact": [],
                "CollectionEffect": [],
                "SetEffect": [],
                "ObjectEffect": [],
            },
            "SpawnInfo": [],
        }
        st["pending_battle"] = binfo
        repo.save_section(account_id, SEC_LIFE_ACTION, st)
    return {"BattleInfo": binfo, "Replayed": False}


def la_battle_settle(account_id: int, battle_id: int, aborted: bool = False) -> dict:
    with UnitOfWork(account_id):
        st = _la_state(account_id)
        bid = int(battle_id or st.get("pending_battle_id") or 1)
        sid = int((st.get("pending_battle") or {}).get("StageId") or 1)
        seq = int(st.get("next_art") or 1)
        st["next_art"] = seq + 1
        rows = gamedata.life_action_artifact_rows()
        aid_val = int(random.choice(rows).get("Id") or 1) if rows else 1
        art = _make_artifact(seq, aid_val)
        st["artifacts"][str(seq)] = art
        if aid_val not in st["collection_ids"]:
            st["collection_ids"].append(aid_val)
        st["mana_crystal"] = int(st.get("mana_crystal") or 0) + 100
        srow = dict(st["stages"].get(str(sid)) or {
            "StageId": sid, "ClearCount": 0, "FirstClearRewardClaimed": False, "BestBossDefeatTimeMs": 0,
        })
        first_clear = not bool(srow.get("FirstClearRewardClaimed")) and not aborted
        if not aborted:
            srow["ClearCount"] = int(srow.get("ClearCount") or 0) + 1
            srow["FirstClearRewardClaimed"] = True
            srow["BestBossDefeatTimeMs"] = int(srow.get("BestBossDefeatTimeMs") or 15000)
        st["stages"][str(sid)] = srow
        from . import mission_tracker
        mission_tracker.safe_record(account_id, 365, 1)
        settle = {
            "BattleId": bid,
            "Result": 2 if aborted else 1,
            "SettleSource": 1,
            "FirstClearGranted": first_clear,
            "GrantResult": {
                "Version": 1,
                "Reward": [],
                "FirstClear": [],
                "Artifact": [art["Artifact"]],
                "PromotedArtifactInstanceId": [],
            },
            "StageId": sid,
        }
        st["pending_battle_id"] = 0
        st["pending_battle"] = {}
        st["last_settlement"] = settle
        repo.save_section(account_id, SEC_LIFE_ACTION, st)
    out = {"Settlement": settle, "Replayed": False, "CollectionEffect": []}
    if aborted:
        out["Outcome"] = 1
    return out


def la_artifact_lock(account_id: int, inst_id: int, is_lock: bool) -> dict:
    key = str(int(inst_id or 0))
    with UnitOfWork(account_id):
        st = _la_state(account_id)
        if key not in st["artifacts"]:
            raise ValueError(f"Artifact not found: {key}")
        art = dict(st["artifacts"][key])
        art["IsLock"] = bool(is_lock)
        st["artifacts"][key] = art
        repo.save_section(account_id, SEC_LIFE_ACTION, st)
    return {"Artifact": art}


def la_artifact_upgrade(account_id: int, inst_id: int, count: int) -> dict:
    key = str(int(inst_id or 0))
    inc = max(1, int(count or 1))
    with UnitOfWork(account_id):
        st = _la_state(account_id)
        if key not in st["artifacts"]:
            raise ValueError(f"Artifact not found: {key}")
        need_mana = 20 * inc
        have_mana = int(st.get("mana_crystal") or 0)
        if have_mana < need_mana:
            raise ValueError(f"Not enough mana_crystal: need={need_mana}, have={have_mana}")
        art = dict(st["artifacts"][key])
        inner = dict(art.get("Artifact") or {})
        inner["Level"] = min(15, int(inner.get("Level") or 1) + inc)
        art["Artifact"] = inner
        st["artifacts"][key] = art
        st["mana_crystal"] = have_mana - need_mana
        repo.save_section(account_id, SEC_LIFE_ACTION, st)
    return {"Artifact": art, "Cost": [{"ItemType": 1, "ItemId": 0, "ItemCount": need_mana, "RemainingCount": int(st["mana_crystal"])}]}


def la_artifact_equip(account_id: int, inst_id: int, char_id: int) -> dict:
    key = str(int(inst_id or 0))
    cid = max(1, int(char_id or 1))
    with UnitOfWork(account_id):
        st = _la_state(account_id)
        if key not in st["artifacts"]:
            raise ValueError(f"Artifact not found: {key}")
        st["characters"].setdefault(str(cid), {"SkillLevel": []})
        st["artifacts"][key]["EquipCharacterId"] = cid
        st["artifacts"][key]["EquipSlot"] = 1
        st["last_char_id"] = cid
        repo.save_section(account_id, SEC_LIFE_ACTION, st)
    return {"Character": _la_char_list(st)}


def la_artifact_unequip(account_id: int, inst_id: int) -> dict:
    key = str(int(inst_id or 0))
    with UnitOfWork(account_id):
        st = _la_state(account_id)
        if key not in st["artifacts"]:
            raise ValueError(f"Artifact not found: {key}")
        st["artifacts"][key]["EquipCharacterId"] = 0
        st["artifacts"][key]["EquipSlot"] = 0
        repo.save_section(account_id, SEC_LIFE_ACTION, st)
    return {"Character": _la_char_list(st)}


def la_artifact_swap(account_id: int, inst_ids: list[int]) -> dict:
    with UnitOfWork(account_id):
        st = _la_state(account_id)
        if len(inst_ids or []) < 2:
            raise ValueError("Need 2 artifacts to swap")
        a1 = st["artifacts"].get(str(int(inst_ids[0])))
        a2 = st["artifacts"].get(str(int(inst_ids[1])))
        if not a1 or not a2:
            raise ValueError("Artifact not found for swap")
        c1, s1 = a1.get("EquipCharacterId", 0), a1.get("EquipSlot", 0)
        a1["EquipCharacterId"], a1["EquipSlot"] = a2.get("EquipCharacterId", 0), a2.get("EquipSlot", 0)
        a2["EquipCharacterId"], a2["EquipSlot"] = c1, s1
        repo.save_section(account_id, SEC_LIFE_ACTION, st)
    return {"Character": _la_char_list(st)}


def la_artifact_combine(account_id: int, inst_ids: list[int]) -> dict:
    with UnitOfWork(account_id):
        st = _la_state(account_id)
        deleted = [int(x) for x in (inst_ids or []) if str(int(x)) in st["artifacts"]]
        if not deleted:
            raise ValueError("No valid artifacts to combine")
        for d in deleted:
            art = st["artifacts"][str(d)]
            if art.get("IsLock") or int(art.get("EquipCharacterId") or 0) > 0:
                raise ValueError(f"Cannot combine locked/equipped artifact {d}")
        for d in deleted:
            st["artifacts"].pop(str(d), None)
        seq = int(st.get("next_art") or 1)
        st["next_art"] = seq + 1
        new_art = _make_artifact(seq, 2)
        st["artifacts"][str(seq)] = new_art
        repo.save_section(account_id, SEC_LIFE_ACTION, st)
    return {
        "DeletedArtifactInstanceId": deleted,
        "Artifact": [new_art],
        "Cost": [],
        "Reward": [],
        "PromotedArtifactInstanceId": [],
        "NewCollectionArtifactId": [2],
        "CollectionEffect": [],
    }


def la_artifact_split(account_id: int, inst_ids: list[int]) -> dict:
    with UnitOfWork(account_id):
        st = _la_state(account_id)
        deleted = [int(x) for x in (inst_ids or []) if str(int(x)) in st["artifacts"]]
        if not deleted:
            raise ValueError("No valid artifacts to split")
        for d in deleted:
            art = st["artifacts"][str(d)]
            if art.get("IsLock") or int(art.get("EquipCharacterId") or 0) > 0:
                raise ValueError(f"Cannot split locked/equipped artifact {d}")
        for d in deleted:
            st["artifacts"].pop(str(d), None)
        gain = 50 * len(deleted)
        st["mana_crystal"] = int(st.get("mana_crystal") or 0) + gain
        repo.save_section(account_id, SEC_LIFE_ACTION, st)
    return {
        "DeletedArtifactInstanceId": deleted,
        "Artifact": [],
        "Cost": [],
        "Reward": [{"ItemType": 1, "ItemId": 0, "ItemCount": gain, "RemainingCount": int(st["mana_crystal"])}],
        "PromotedArtifactInstanceId": [],
        "NewCollectionArtifactId": [],
    }


def la_skill_upgrade(account_id: int, char_id: int, skill_group_id: int) -> dict:
    cid = max(1, int(char_id or 1))
    sgid = max(1, int(skill_group_id or 1))
    with UnitOfWork(account_id):
        st = _la_state(account_id)
        cobj = dict(st["characters"].get(str(cid)) or {"SkillLevel": []})
        slist = [dict(s) for s in (cobj.get("SkillLevel") or [])]
        hit = next((s for s in slist if int(s.get("SkillGroupId") or 0) == sgid), None)
        if hit:
            hit["Level"] = int(hit.get("Level") or 1) + 1
            new_lv = int(hit["Level"])
        else:
            new_lv = 2
            slist.append({"SkillGroupId": sgid, "Level": new_lv})
        cobj["SkillLevel"] = slist
        st["characters"][str(cid)] = cobj
        repo.save_section(account_id, SEC_LIFE_ACTION, st)
    return {"CharacterId": cid, "SkillGroupId": sgid, "Level": new_lv, "Cost": []}
