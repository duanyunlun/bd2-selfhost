# -*- coding: utf-8 -*-
"""餐厅、有缘之客、好感度、小屋、钓鱼、领地生活、魔石秘境与小游戏静态配表。"""
from __future__ import annotations

import os

from ._core import (
    COMMON_TABLE_DIR,
    _cached_table,
    _load_group_id_map,
    _load_jsonl,
    _load_id_map,
)
from .items import _random_box_table, _reward_group_table


def cafeteria_default() -> dict:
    rows: list = _cached_table("caf_def", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "CafeteriaDefaultTable.jsonl")))
    return dict(rows[0]) if rows else {}


def cafeteria_level_row(level: int) -> dict | None:
    tbl: dict = _cached_table("caf_lvl", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "CafeteriaLevelTable.jsonl")))
    r = tbl.get(int(level or 1))
    return dict(r) if r else None


def cafeteria_max_level() -> int:
    def _build():
        tbl = _load_id_map(os.path.join(COMMON_TABLE_DIR, "CafeteriaLevelTable.jsonl"))
        return max((int(k) for k in tbl), default=1)
    return int(_cached_table("caf_max_lvl", _build))


def _cafeteria_manage_map() -> dict[tuple[int, int], dict]:
    def _build():
        out: dict[tuple[int, int], dict] = {}
        for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "CafeteriaManageTable.jsonl")):
            gid = int(r.get("GroupId") or 0)
            rid = int(r.get("Id") or 0)
            if rid > 0:
                out[(gid, rid)] = r
        return out
    return _cached_table("caf_mng_gid", _build)


def cafeteria_manage_row(group_id: int, manage_id: int | None = None) -> dict | None:
    if manage_id is None:
        gid, mid = 1, int(group_id or 1)
    else:
        gid, mid = int(group_id or 0), int(manage_id or 0)
    r = _cafeteria_manage_map().get((gid, mid))
    return dict(r) if r else None


def cafeteria_manage_rows(group_id: int) -> list[dict]:
    gid = int(group_id or 0)
    rows = [dict(r) for (g, _), r in _cafeteria_manage_map().items() if g == gid]
    rows.sort(key=lambda r: int(r.get("Id") or 0))
    return rows


def cafeteria_manage_last_id(group_id: int) -> int:
    rows = cafeteria_manage_rows(group_id)
    return max((int(r.get("Id") or 0) for r in rows), default=0)


def cafeteria_all_manage_ids() -> tuple[list[int], list[int]]:
    def _build():
        rows = _cafeteria_manage_map().values()
        facilities = {int(r.get("FacilityId") or 0) for r in rows}
        parttimes = {int(r.get("ParttimeId") or 0) for r in rows}
        return sorted(facilities - {0}), sorted(parttimes - {0})
    facilities, parttimes = _cached_table("caf_all_manage_ids", _build)
    return list(facilities), list(parttimes)


def cafeteria_costume_ids() -> list[int]:
    def _build():
        seen: set[int] = set()
        out: list[int] = []
        for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "CafeteriaCostumeTable.jsonl")):
            cid = int(r.get("CostumeId") or 0)
            if cid > 0 and cid not in seen:
                seen.add(cid)
                out.append(cid)
        return out
    return list(_cached_table("caf_cos_ids", _build))


def cafeteria_costume_row(costume_id: int) -> dict | None:
    def _build():
        return {int(r.get("CostumeId") or 0): r
                for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "CafeteriaCostumeTable.jsonl"))
                if int(r.get("CostumeId") or 0) > 0}
    mp: dict = _cached_table("caf_cos", _build)
    r = mp.get(int(costume_id or 0))
    return dict(r) if r else None


def cafeteria_event_row(group_id: int, event_id: int) -> dict | None:
    tbl: dict = _cached_table("caf_ev", lambda: _load_group_id_map("CafeteriaEventTable.jsonl"))
    r = tbl.get((int(group_id or 0), int(event_id or 0)))
    return dict(r) if r else None


def cafeteria_npc_row(npc_id: int) -> dict | None:
    tbl: dict = _cached_table("caf_npc", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "CafeteriaNpcTable.jsonl")))
    r = tbl.get(int(npc_id or 0))
    return dict(r) if r else None


def dating_default() -> dict:
    rows: list = _cached_table("dat_def", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "DatingDefaultTable.jsonl")))
    return dict(rows[0]) if rows else {}


def dating_costume_rows() -> list[dict]:
    rows: list = _cached_table("dat_cos", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "DatingCostumeTable.jsonl")))
    return [dict(r) for r in rows]


def dating_costume_by_episode_group(ep_group_id: int) -> dict | None:
    egid = int(ep_group_id or 0)
    for r in dating_costume_rows():
        if int(r.get("EpisodeGroupId") or 0) == egid:
            return r
    return None


def dating_episode_group_for_message_group(msg_group_id: int) -> int:
    def _build():
        mp: dict[int, int] = {}
        for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "DatingEpisodeTable.jsonl")):
            egid = int(r.get("GroupId") or 0)
            if egid <= 0:
                continue
            for k in ("DatingMessage1", "DatingMessage2", "DatingMessage3"):
                mg = int(r.get(k) or 0)
                if mg > 0:
                    mp[mg] = egid
        return mp
    mp: dict = _cached_table("dat_msg_ep_map", _build)
    return int(mp.get(int(msg_group_id or 0)) or 0)


def dating_episode_row(group_id: int, ep_id: int) -> dict | None:
    tbl: dict = _cached_table("dat_ep", lambda: _load_group_id_map("DatingEpisodeTable.jsonl"))
    r = tbl.get((int(group_id or 0), int(ep_id or 0)))
    return dict(r) if r else None


def dating_episode_summary() -> dict[int, tuple[int, int]]:
    def _build():
        episodes = _cached_table("dat_ep", lambda: _load_group_id_map("DatingEpisodeTable.jsonl"))
        out: dict[int, tuple[int, int]] = {}
        for (gid, ep_id), row in episodes.items():
            last, points = out.get(gid, (0, 0))
            out[gid] = max(last, ep_id), points + int(row.get("RewardDatingPoint") or 0)
        return out
    return dict(_cached_table("dat_ep_summary", _build))


def dating_message_row(group_id: int, msg_id: int) -> dict | None:
    tbl: dict = _cached_table("dat_msg", lambda: _load_group_id_map("DatingMessageTable.jsonl"))
    r = tbl.get((int(group_id or 0), int(msg_id or 0)))
    return dict(r) if r else None


def dating_unlock_rewards() -> list[tuple[int, int]]:
    """返回格鲁 TALK 全剧情与结局消息解锁的非货币奖励 [(Type, Id), ...]，含 16 个心契之约 (Type=25)。"""
    def _build():
        rboxes = _random_box_table()
        rgroups = _reward_group_table()
        dating_costumes = {int(r.get("CostumeId") or 0) for r in dating_costume_rows()}
        currency_types = {0, 2, 3, 4, 44}
        items: set[tuple[int, int]] = set()

        def _collect(item_type: int, item_id: int) -> None:
            it, iid = int(item_type or 0), int(item_id or 0)
            if it == 9 and iid in rboxes:
                rgid = int(rboxes[iid].get("RewardGroupId") or 0)
                rg = rgroups.get(rgid) or {}
                rts = rg.get("ItemType") or []
                ris = rg.get("ItemId") or []
                for sub_t, sub_i in zip(rts, ris):
                    st, si = int(sub_t or 0), int(sub_i or 0)
                    if st not in currency_types and si > 0:
                        items.add((st, si))
            elif it not in currency_types and iid > 0:
                items.add((it, iid))

        for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "DatingEpisodeTable.jsonl")):
            _collect(int(r.get("RewardType") or 0), int(r.get("RewardId") or 0))

        for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "DatingMessageTable.jsonl")):
            rts = r.get("RewardType") or []
            ris = r.get("RewardId") or []
            if not isinstance(rts, list):
                rts = [rts]
            if not isinstance(ris, list):
                ris = [ris]
            for rt, ri in zip(rts, ris):
                _collect(int(rt or 0), int(ri or 0))

        for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "LobbySettingItemTable.jsonl")):
            rid = int(r.get("Id") or 0)
            if rid > 0 and int(r.get("InteractionId") or 0) > 0 and int(r.get("CostumeId") or 0) in dating_costumes:
                items.add((25, rid))

        return sorted(items)

    return list(_cached_table("dat_unlock_rewards", _build))


def friendship_default() -> dict:
    rows: list = _cached_table("fr_def", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "FriendshipDefaultTable.jsonl")))
    return dict(rows[0]) if rows else {}


def friendship_gift_row(item_type: int, item_id: int) -> dict | None:
    def _build():
        return {(int(r.get("ItemType") or 0), int(r.get("ItemId") or 0)): r
                for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "FriendshipGiftTable.jsonl"))}
    mp: dict = _cached_table("fr_gift", _build)
    r = mp.get((int(item_type or 0), int(item_id or 0)))
    return dict(r) if r else None


def friendship_level_row(costume_id: int, level: int) -> dict | None:
    tbl: dict = _cached_table("fr_lvl", lambda: _load_group_id_map("FriendshipLevelTable.jsonl"))
    r = tbl.get((int(costume_id or 0), int(level or 1)))
    return dict(r) if r else None


def friendship_special_episode_row(group_id: int, ep_id: int) -> dict | None:
    tbl: dict = _cached_table("fr_sep", lambda: _load_group_id_map("FriendshipSpecialEpisodeTable.jsonl"))
    r = tbl.get((int(group_id or 0), int(ep_id or 0)))
    return dict(r) if r else None


def friendship_costume_ids() -> list[int]:
    def _build():
        seen: set[int] = set()
        out: list[int] = []
        for r in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "FriendshipCostumeTable.jsonl")):
            cid = int(r.get("CostumeId") or r.get("Id") or 0)
            if cid > 0 and cid not in seen:
                seen.add(cid)
                out.append(cid)
        return out
    return list(_cached_table("fr_costume_ids", _build))


def likability_partner_rows() -> list[dict]:
    rows: list = _cached_table("partner_tbl", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "LikabilityPartnerTable.jsonl")))
    return [dict(r) for r in rows]


def myroom_default() -> dict:
    rows: list = _cached_table("mr_def", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "MyRoomDefaultTable.jsonl")))
    return dict(rows[0]) if rows else {}


def myroom_expand_row(room_id: int) -> dict | None:
    tbl: dict = _cached_table("mr_exp", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "MyRoomExpandTable.jsonl")))
    r = tbl.get(int(room_id or 1))
    return dict(r) if r else None


def myroom_item_row(item_id: int) -> dict | None:
    tbl: dict = _cached_table("mr_item", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "MyRoomItemTable.jsonl")))
    r = tbl.get(int(item_id or 0))
    return dict(r) if r else None


def myroom_default_room_ids() -> list[int]:
    tbl: dict = _cached_table("mr_exp", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "MyRoomExpandTable.jsonl")))
    ids = sorted(int(r.get("Id") or 0) for r in tbl.values() if int(r.get("DefaultRoom") or 0) == 1)
    return ids or [1, 2, 3]


def myroom_shop_row(shop_id: int) -> dict | None:
    tbl: dict = _cached_table("mr_shop", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "MyRoomItemShopTable.jsonl")))
    r = tbl.get(int(shop_id or 0))
    return dict(r) if r else None


def fishing_fish_rows() -> list[dict]:
    rows: list = _cached_table("fish_rows", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "FishingFishTable.jsonl")))
    return [dict(r) for r in rows]


def fishing_fish_row(fish_id: int) -> dict | None:
    tbl: dict = _cached_table("fish_by_id", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "FishingFishTable.jsonl")))
    r = tbl.get(int(fish_id or 0))
    return dict(r) if r else None


def fishing_buy_item_row(group_id: int, item_id: int) -> dict | None:
    tbl: dict = _cached_table("fish_buy", lambda: _load_group_id_map("FishingBuyItemTable.jsonl"))
    r = tbl.get((int(group_id or 0), int(item_id or 0)))
    return dict(r) if r else None


def fishing_boat_row(level: int) -> dict | None:
    tbl: dict = _cached_table("fish_boat", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "FishingBoatTable.jsonl")))
    r = tbl.get(int(level or 1))
    return dict(r) if r else None


def _unlock_ids(filename: str) -> list[int]:
    return sorted(_load_id_map(os.path.join(COMMON_TABLE_DIR, filename)))


def fishing_char_row(level: int) -> dict | None:
    tbl: dict = _cached_table("fish_char", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "FishingCharTable.jsonl")))
    r = tbl.get(int(level or 1))
    return dict(r) if r else None


def fishing_char_max_level() -> int:
    tbl: dict = _cached_table("fish_char", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "FishingCharTable.jsonl")))
    return max((int(k) for k in tbl), default=1)


def fishing_unlock_catalog() -> dict:
    def _build():
        maps = _load_jsonl(os.path.join(COMMON_TABLE_DIR, "FishingMapTable.jsonl"))
        last_map = max((int(r.get("GroupId") or 0) for r in maps), default=0)
        boats = _cached_table("fish_boat", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "FishingBoatTable.jsonl")))
        skins = {int(i) for r in boats.values() for i in (r.get("DesignId") or []) if int(i) > 0}
        return {
            "map_ids": list(range(1, last_map + 1)),
            "boat_max_level": max(boats, default=0),
            "char_max_level": fishing_char_max_level(),
            "boat_skin_ids": sorted(skins),
            "rod_ids": _unlock_ids("FishingRodTable.jsonl"),
            "fishing_item_ids": _unlock_ids("FishingItemTable.jsonl"),
        }
    catalog = _cached_table("fish_unlock_catalog", _build)
    out = {k: list(v) if isinstance(v, list) else v for k, v in catalog.items()}
    out["fish_rows"] = fishing_fish_rows()
    return out


def life_unlock_catalog() -> dict:
    def _build():
        defaults = _load_jsonl(os.path.join(COMMON_TABLE_DIR, "LifeDefaultTable.jsonl"))
        tools: dict[int, int] = {}
        for row in _load_jsonl(os.path.join(COMMON_TABLE_DIR, "LifeToolTable.jsonl")):
            gid = int(row.get("GroupId") or 0)
            tools[gid] = max(tools.get(gid, 0), int(row.get("Id") or 0))
        return {
            "chunk_ids": _unlock_ids("LifeChunkExpandTable.jsonl"),
            "char_max_level": int(defaults[0].get("CharMaxLevel") or 0) if defaults else 0,
            "tool_max_by_group": tools,
            "collection_ids": _unlock_ids("LifeCollectionTable.jsonl"),
            "artifact_ids": _unlock_ids("LifeActionArtifactTable.jsonl"),
        }
    catalog = _cached_table("life_unlock_catalog", _build)
    return {k: v.copy() if isinstance(v, (list, dict)) else v for k, v in catalog.items()}


def life_action_artifact_rows() -> list[dict]:
    rows: list = _cached_table("la_art", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "LifeActionArtifactTable.jsonl")))
    return [dict(r) for r in rows]


def life_action_artifact_row(art_id: int) -> dict | None:
    tbl: dict = _cached_table("la_art_by_id", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "LifeActionArtifactTable.jsonl")))
    r = tbl.get(int(art_id or 0))
    return dict(r) if r else None


def life_action_stage_row(stage_id: int) -> dict | None:
    tbl: dict = _cached_table("la_stage", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "LifeActionStageTable.jsonl")))
    r = tbl.get(int(stage_id or 1))
    return dict(r) if r else None


def life_cook_row(cook_id: int) -> dict | None:
    tbl: dict = _cached_table("life_cook", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "LifeCookTable.jsonl")))
    r = tbl.get(int(cook_id or 0))
    return dict(r) if r else None


def life_shop_item_row(group_id: int, item_id: int) -> dict | None:
    tbl: dict = _cached_table("life_shop", lambda: _load_group_id_map("LifeShopTable.jsonl"))
    r = tbl.get((int(group_id or 0), int(item_id or 0)))
    return dict(r) if r else None


def life_buy_item_row(group_id: int, item_id: int) -> dict | None:
    tbl: dict = _cached_table("life_buy_item", lambda: _load_group_id_map("LifeBuyItemTable.jsonl"))
    r = tbl.get((int(group_id or 0), int(item_id or 0)))
    return dict(r) if r else None


def life_sell_item_row(group_id: int, item_id: int) -> dict | None:
    tbl: dict = _cached_table("life_sell_item", lambda: _load_group_id_map("LifeSellItemTable.jsonl"))
    r = tbl.get((int(group_id or 0), int(item_id or 0)))
    return dict(r) if r else None


def ib_dungeon_row(dungeon_id: int) -> dict | None:
    tbl: dict = _cached_table("ib_dgn", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "IBDungeonTable.jsonl")))
    r = tbl.get(int(dungeon_id or 0))
    return dict(r) if r else None


def ib_equip_rows() -> list[dict]:
    rows: list = _cached_table("ib_eq", lambda: _load_jsonl(os.path.join(COMMON_TABLE_DIR, "IBEquipItemTable.jsonl")))
    return [dict(r) for r in rows]


def ib_season_dungeons(season: int) -> list[int]:
    tbl: dict = _cached_table("ib_season", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "IBSeasonTable.jsonl")))
    if not tbl:
        return []
    row = tbl.get(int(season or 1))
    if row is None:
        keys = sorted(int(k) for k in tbl)
        row = tbl.get(keys[0]) if int(season or 1) < keys[0] else tbl.get(keys[-1])
    return [int(x) for x in ((row or {}).get("DungeonId") or []) if int(x) > 0]


def mg_bingo_row(bid: int) -> dict | None:
    tbl: dict = _cached_table("mg_bingo", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "MiniGameBingoTable.jsonl")))
    r = tbl.get(int(bid or 0))
    return dict(r) if r else None


def mg_board_row(bid: int) -> dict | None:
    tbl: dict = _cached_table("mg_board", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "MiniGameBoardTable.jsonl")))
    r = tbl.get(int(bid or 0))
    return dict(r) if r else None


def mg_roulette_row(rid: int) -> dict | None:
    tbl: dict = _cached_table("mg_roul", lambda: _load_id_map(os.path.join(COMMON_TABLE_DIR, "MiniGameRouletteTable.jsonl")))
    r = tbl.get(int(rid or 0))
    return dict(r) if r else None

