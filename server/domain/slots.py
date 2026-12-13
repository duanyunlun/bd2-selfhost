# -*- coding: utf-8 -*-
"""多存档槽位管理领域服务（Multi-Save Slot System）。

规则：
1. 每个存档槽位本质上是 SQLite `account` 表的一条独立记录（以 `account_id` 彻底隔离全部子表）。
2. 客户端登录路径只允许使用当前激活槽位（`meta.current_account`），绝不允许隐式自动新建第 2 个档。
3. 新建、克隆、切换、重命名、锁定/解锁保护、重置、删除全部收口在本模块与 Admin/CLI 中。
4. 受保护槽位（`is_protected=1`）禁止重置或删除。
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time

import protocol
import starter
from config import config
from state import player as player_mod
from state.store import store
from store import get_conn, init_db
from store.repos import account_repo, economy_repo, mail_mission_repo, roster_repo, world_repo
from store.uow import UnitOfWork, tx

# 仍由边缘/静态模板表承载的分节（非核心实体）
PERIPHERAL_FRESH_SECTIONS = (
    "AchievementInfo",
    "Attendance",
    "AttendanceInfo",
    "CashShopInfo",
    "CharPartnerInfo",
    "ChargeCostInfo",
    "EventScheduleInfo",
    "GachaInfo",
    "PassInfo",
    "ScheduleInfo",
)


def _now_ms() -> int:
    return int(time.time() * 1000)


def _derive_key(owner_index: int) -> str:
    return hashlib.sha256(f"bd2-local:{owner_index}".encode("utf-8")).hexdigest()[:32]


def is_game_running() -> bool:
    if os.name != "nt":
        return False
    try:
        tasks = subprocess.run(
            ["tasklist.exe", "/FI", "IMAGENAME eq BrownDust II.exe", "/FO", "CSV", "/NH"],
            capture_output=True,
            timeout=5,
        )
        return b'"browndust ii.exe"' in tasks.stdout.lower()
    except Exception:
        return False


def slot_no_for(account_id: int) -> int:
    aid = int(account_id)
    for idx, acct in enumerate(account_repo.list_accounts(), 1):
        if int(acct["id"]) == aid:
            return idx
    return 0


def get_active_slot() -> dict:
    """获取当前激活的存档槽位；仅当库里完全无账号时才建出首个默认存档。"""
    init_db()
    aid = account_repo.current_account_id()
    if aid:
        acct = account_repo.get_account_by_id(aid)
        if acct is not None:
            acct["slot_no"] = slot_no_for(int(acct["id"]))
            return acct
    owner = int(config.get("auth.owner_index", 32000001))
    uid = str(config.get("auth.user_id") or f"Guest_{owner}")
    key = str(config.get("auth.user_key") or _derive_key(owner))
    acct = account_repo.create_account(
        owner,
        uid,
        key,
        last_play_pack=21,
        slot_name="主力存档",
        slot_tag="main",
        is_protected=1,
    )
    account_repo.set_current_account(int(acct["id"]))
    seed_fresh_slot(int(acct["id"]), owner, uid)
    acct = account_repo.get_account_by_id(int(acct["id"]))
    acct["slot_no"] = slot_no_for(int(acct["id"]))
    return acct


def _slot_summary(acct: dict, active_id: int, slot_no: int | None = None) -> dict:
    aid = int(acct["id"])
    no = int(slot_no) if slot_no is not None else slot_no_for(aid)
    chars = roster_repo.list_chars(aid)
    costumes = roster_repo.list_costumes(aid)
    items = economy_repo.list_items(aid)
    equips = economy_repo.list_equips(aid)
    mails = mail_mission_repo.list_active_mails(aid, _now_ms())
    prof = account_repo.get_profile(aid)
    gold = max(int(prof.get("gold") or 0), economy_repo.item_count(aid, 4, 0))
    free_jewelry = max(int(prof.get("free_jewelry") or 0), economy_repo.item_count(aid, 3, 0))
    return {
        "id": aid,
        "slot_no": no,
        "slot_name": str(acct.get("slot_name") or f"存档 {aid}"),
        "slot_tag": str(acct.get("slot_tag") or "main"),
        "is_protected": bool(acct.get("is_protected")),
        "is_active": aid == int(active_id),
        "is_fresh": bool(acct.get("is_fresh")),
        "owner_index": int(acct["owner_index"]),
        "user_id": str(acct["user_id"]),
        "auth_user_id": int(acct.get("auth_user_id") or 0),
        "last_play_pack": int(acct.get("last_play_pack") or 21),
        "last_login": int(acct.get("last_login") or 0),
        "created_at": int(acct.get("created_at") or 0),
        "field_char_control_deck_type": (
            2 if acct.get("field_char_control_deck_type") is None
            else int(acct["field_char_control_deck_type"])
        ),
        "master_title_name": str(prof.get("master_title_name") or ""),
        "counts": {
            "characters": len(chars),
            "costumes": len(costumes),
            "items": len(items),
            "equips": len(equips),
            "mails": len(mails),
            "gold": gold,
            "free_jewelry": free_jewelry,
        },
    }


def list_slots(auth_user_id: int | None = None, active_id: int | None = None) -> list[dict]:
    init_db()
    if auth_user_id is not None:
        accounts = account_repo.list_accounts_for_user(int(auth_user_id))
        cur_id = int(active_id) if active_id is not None else 0
    else:
        accounts = account_repo.list_accounts()
        cur_id = int(active_id) if active_id is not None else account_repo.current_account_id()
    return [
        _slot_summary(a, cur_id, slot_no=idx)
        for idx, a in enumerate(accounts, 1)
    ]


def seed_fresh_slot(account_id: int, owner_index: int | None = None, user_id: str | None = None) -> dict:
    """用官方 JoinUser 初始内容将指定槽位初始化为干净的全新存档（全量写入 v2 正规表）。"""
    aid = int(account_id)
    acct = account_repo.get_account_by_id(aid)
    if acct is None:
        raise ValueError(f"存档不存在: {aid}")
    owner = int(owner_index or acct["owner_index"])
    uid = str(user_id or acct["user_id"] or f"Guest_{owner}")
    ts = _now_ms()

    with UnitOfWork(aid):
        with tx() as conn:
            account_repo.clear_account_data_in_conn(conn, aid)
        account_repo.reset_account_row(aid, last_play_pack=21)

        su = dict(starter.STARTER_USER)
        extra_user_excl = {
            "Gold", "FreeJewelry", "Jewelry", "Catalyst", "Mileage", "Exp",
            "LevelReward", "NewbiePassStep", "PresetSlot", "GuildRaidPresetSlot",
            "PortraitCostumeId", "PortraitCostumeDesignId", "TitleId", "Greeting",
            "TotalBattlePower", "LastPlayPackId",
        }
        starter_items = starter.starter_item_rows()
        init_gold = sum(int(it.get("Count") or 0) for it in starter_items if int(it.get("Type") or 0) == 4)
        init_free_gem = sum(int(it.get("Count") or 0) for it in starter_items if int(it.get("Type") or 0) == 3)
        account_repo.upsert_profile(aid, {
            "gold": init_gold,
            "free_jewelry": init_free_gem,
            "jewelry": 0,
            "catalyst": 0,
            "mileage": 0,
            "exp": 0,
            "level_reward": 1,
            "newbie_pass_step": 1,
            "preset_slot": int(su.get("PresetSlot") or 5),
            "guild_raid_preset_slot": int(su.get("GuildRaidPresetSlot") or 5),
            "portrait_costume_id": int(starter.STARTER_CHARS[0]["costume_id"]),
            "portrait_costume_design_id": 0,
            "title_id": 0,
            "greeting": "",
            "total_battle_power": 0,
            "highest_total_battle_power": 0,
            "is_all_private": False,
            "privacy_options": [],
            "sort_ids": [],
            "master_title_name": "",
            "master_title_month": 0,
            "master_title_day": 0,
            "extra_user": {k: v for k, v in su.items() if k not in extra_user_excl},
            "extra_contents": {
                "PvpSeason": 0,
                "PvpVp": 0,
                "RoomInfo": {
                    "OwnerIndex": owner,
                    "UserId": uid,
                    "PortraitCostumeId": starter.STARTER_CHARS[0]["costume_id"],
                    "PrimaryMyRoomId": 1,
                },
                "GuildBaseInfo": {},
                "AchievementLevel": 1,
                "IdCardInfo": {},
                "MonsterhuntRankTopPercent": 100.0,
                "ColosseumSeason": 0,
            },
        })

        for r in starter.starter_char_rows():
            clean = {k: v for k, v in r.items() if not k.startswith("_")}
            roster_repo.upsert_char(aid, clean)
        for c in starter.starter_costume_rows():
            roster_repo.upsert_costume(aid, c)
        for it in starter.starter_item_rows():
            economy_repo.insert_raw_item(aid, it)

        deck = starter.starter_deck()
        roster_repo.replace_deck(aid, "battle", deck)
        roster_repo.replace_deck(aid, "field", deck)

        for pid in (21, 1):
            world_repo.upsert_pack(aid, pid, {
                "is_buy": True,
                "clear_quest_count": 0,
                "is_complete": False,
                "quest_level": 0,
                "quest_opt": 0,
                "sub_quest_count": 0,
                "active_time": 0,
                "position_json": starter.blank_position(0) if pid == 21 else "",
                "position_saved": False,
            })

        # 边缘/静态分节保留到 section（防新号漏回官方成熟账号模板）
        dirty_names = set(player_mod.SECTIONS.keys())
        with tx() as conn:
            for ep in PERIPHERAL_FRESH_SECTIONS:
                msg = player_mod.SECTIONS.get(ep)
                if not msg:
                    continue
                if ep in starter.STATIC_SECTIONS:
                    obj = starter._template_obj(ep, msg)
                else:
                    obj = starter.fresh_section(ep, owner, uid)
                    if obj is None:
                        obj = starter._template_obj(ep, msg)
                        for k in list(obj.keys()):
                            if isinstance(obj[k], list):
                                obj[k] = []
                conn.execute(
                    "INSERT INTO section(account_id,name,payload,updated_at) VALUES(?,?,?,?) "
                    "ON CONFLICT(account_id,name) DO UPDATE SET payload=excluded.payload,updated_at=excluded.updated_at",
                    (aid, ep, json.dumps(obj, ensure_ascii=False), ts),
                )
        account_repo.set_flag(aid, "_dirty", ",".join(sorted(dirty_names)))

    if aid == account_repo.current_account_id():
        player_mod.player.reload()
    return _slot_summary(account_repo.get_account_by_id(aid), account_repo.current_account_id())


def _require_slot_owner(account_id: int, auth_user_id: int | None) -> dict:
    acct = account_repo.get_account_by_id(int(account_id))
    if acct is None:
        raise ValueError(f"存档不存在: {account_id}")
    if auth_user_id is not None and int(acct.get("auth_user_id") or 0) != int(auth_user_id):
        raise ValueError("无权操作其他账号的存档槽位")
    return acct


def create_fresh_slot(slot_name: str, *, slot_tag: str = "fresh",
                      activate: bool = False, is_protected: bool = False,
                      auth_user_id: int = 0) -> dict:
    init_db()
    with UnitOfWork(0):
        existing_cnt = len(account_repo.list_accounts_for_user(auth_user_id)) if auth_user_id else account_repo.count_accounts()
        name = str(slot_name or "").strip() or f"新档 {existing_cnt + 1}"
        owner = account_repo.next_owner_index()
        uid = f"Guest_{owner}"
        key = str(config.get("auth.user_key") or _derive_key(owner))
        acct = account_repo.create_slot(
            owner_index=owner,
            user_id=uid,
            user_key=key,
            slot_name=name,
            slot_tag=slot_tag,
            is_protected=1 if is_protected else 0,
            last_play_pack=21,
            auth_user_id=int(auth_user_id),
        )
        aid = int(acct["id"])
        seed_fresh_slot(aid, owner, uid)
    if activate:
        if auth_user_id:
            return switch_user_slot(auth_user_id, aid)
        return switch_slot(aid)
    cur_active = account_repo.current_account_id()
    return _slot_summary(account_repo.get_account_by_id(aid), cur_active)


def create_peer_account(access_token: str, *, user_id: str = "", slot_name: str = "") -> dict:
    """为联机好友 / 模拟多账号创建独立账号记录并绑定 AccessToken（不切换当前单机激活槽位）。"""
    from store.repos import multiplayer_repo
    init_db()
    existing = multiplayer_repo.resolve_account_by_token(access_token)
    if existing is not None:
        return existing
    with UnitOfWork(0):
        owner = account_repo.next_owner_index()
        clean_uid = str(user_id or "").strip() or f"Peer_{owner}"
        key = _derive_key(owner)
        s_name = str(slot_name or "").strip() or f"联机账号 {clean_uid}"
        acct = account_repo.create_slot(
            owner_index=owner,
            user_id=clean_uid,
            user_key=key,
            slot_name=s_name,
            slot_tag="peer",
            is_protected=0,
            last_play_pack=21,
        )
        aid = int(acct["id"])
        seed_fresh_slot(aid, owner, clean_uid)
        multiplayer_repo.bind_account_token(access_token, aid)
    return account_repo.get_account_by_id(aid)


def clone_slot(src_account_id: int, slot_name: str = "", *, activate: bool = False,
               auth_user_id: int | None = None) -> dict:
    init_db()
    src = _require_slot_owner(src_account_id, auth_user_id)
    target_owner_user = int(auth_user_id) if auth_user_id is not None else int(src.get("auth_user_id") or 0)
    name = str(slot_name or "").strip() or f"{src.get('slot_name') or '存档'} · 副本"
    with UnitOfWork(0):
        owner = account_repo.next_owner_index()
        uid = f"Guest_{owner}"
        key = str(src.get("user_key") or config.get("auth.user_key") or _derive_key(owner))
        dst = account_repo.create_slot(
            owner_index=owner,
            user_id=uid,
            user_key=key,
            slot_name=name,
            slot_tag="clone",
            is_protected=0,
            last_play_pack=int(src.get("last_play_pack") or 21),
            auth_user_id=target_owner_user,
        )
        dst_id = int(dst["id"])
        account_repo.clone_account_data(int(src["id"]), dst_id, dst_owner_index=owner, dst_user_id=uid)
    if activate:
        if target_owner_user:
            return switch_user_slot(target_owner_user, dst_id)
        return switch_slot(dst_id)
    return _slot_summary(account_repo.get_account_by_id(dst_id), account_repo.current_account_id())


def switch_slot(account_id: int) -> dict:
    init_db()
    acct = account_repo.get_account_by_id(int(account_id))
    if acct is None:
        raise ValueError(f"存档不存在: {account_id}")
    prev_id = account_repo.current_account_id()
    prev_acct = account_repo.get_account_by_id(prev_id) if prev_id and prev_id != int(acct["id"]) else None
    account_repo.set_current_account(int(acct["id"]))
    store.user_for_account(acct)
    if prev_acct is not None:
        store.clear_sessions_for_owners([int(prev_acct["owner_index"])])
    player_mod.player.reload()
    summary = _slot_summary(acct, int(acct["id"]))
    summary["game_running"] = is_game_running()
    return summary


def switch_user_slot(auth_user_id: int, account_id: int) -> dict:
    init_db()
    from store.repos import auth_repo
    acct = _require_slot_owner(account_id, auth_user_id)
    aid = int(acct["id"])
    auth_u = auth_repo.get_by_id(int(auth_user_id))
    prev_aid = int(auth_u.get("account_id") or 0) if auth_u else 0
    prev_acct = account_repo.get_account_by_id(prev_aid) if prev_aid and prev_aid != aid else None
    auth_repo.update_account_id(int(auth_user_id), aid)
    admins = [u for u in auth_repo.list_users() if u.get("role") == "admin"]
    if admins and int(admins[0]["id"]) == int(auth_user_id):
        if prev_acct is not None:
            store.clear_sessions_for_owners([int(prev_acct["owner_index"])])
        return switch_slot(aid)
    store.user_for_account(acct)
    if prev_acct is not None:
        store.clear_sessions_for_owners([int(prev_acct["owner_index"])])
    summary = _slot_summary(acct, aid)
    summary["game_running"] = is_game_running()
    return summary


def rename_slot(account_id: int, slot_name: str, *, auth_user_id: int | None = None) -> dict:
    _require_slot_owner(account_id, auth_user_id)
    name = str(slot_name or "").strip()
    if not name:
        raise ValueError("存档名称不能为空")
    acct = account_repo.update_slot(int(account_id), slot_name=name)
    if acct is None:
        raise ValueError(f"存档不存在: {account_id}")
    return _slot_summary(acct, account_repo.current_account_id())


def set_protected(account_id: int, protected: bool, *, auth_user_id: int | None = None) -> dict:
    _require_slot_owner(account_id, auth_user_id)
    acct = account_repo.update_slot(int(account_id), is_protected=1 if protected else 0)
    if acct is None:
        raise ValueError(f"存档不存在: {account_id}")
    return _slot_summary(acct, account_repo.current_account_id())


def reset_slot(account_id: int, *, check_game_running: bool = False,
               auth_user_id: int | None = None) -> dict:
    from domain import guild as guild_dom
    aid = int(account_id)
    acct = _require_slot_owner(aid, auth_user_id)
    if bool(acct.get("is_protected")):
        raise ValueError(f"存档「{acct.get('slot_name')}」已启用保护锁，禁止重置（请先克隆或解锁后再操作）。")
    if check_game_running and is_game_running():
        raise RuntimeError("请先关闭游戏客户端再重置存档。")
    with UnitOfWork(aid):
        guild_dom.guild_leave(aid)
        with tx() as conn:
            account_repo.clear_multiplayer_data_in_conn(conn, aid, include_token_map=False)
        res = seed_fresh_slot(aid, int(acct["owner_index"]), str(acct["user_id"]))
    store.clear_sessions_for_owners([int(acct["owner_index"])])
    return res


def delete_slot(account_id: int, *, auth_user_id: int | None = None,
                active_account_id: int | None = None) -> dict:
    from domain import guild as guild_dom
    from store.repos import auth_repo
    aid = int(account_id)
    acct = _require_slot_owner(aid, auth_user_id)
    if bool(acct.get("is_protected")):
        raise ValueError(f"存档「{acct.get('slot_name')}」已启用保护锁，禁止删除。")
    cur_active = int(active_account_id) if active_account_id is not None else account_repo.current_account_id()
    if aid == cur_active or aid == account_repo.current_account_id():
        raise ValueError("不能删除当前正在激活的存档，请先切换到其它槽位。")
    bound_user = auth_repo.get_by_account_id(aid)
    if bound_user is not None:
        raise ValueError(f"存档正被用户 {bound_user['username']} 绑定使用，请先切换该用户的激活槽位后再删除。")
    cnt = len(account_repo.list_accounts_for_user(auth_user_id)) if auth_user_id is not None else account_repo.count_accounts()
    if cnt <= 1:
        raise ValueError("不能删除最后一个存档。")
    with UnitOfWork(aid):
        guild_dom.guild_leave(aid)
        account_repo.delete_account(aid)
    store.clear_sessions_for_owners([int(acct["owner_index"])])
    return {"deleted": aid, "slots": list_slots(auth_user_id=auth_user_id, active_id=cur_active)}
