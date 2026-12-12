# -*- coding: utf-8 -*-
"""账号资料、引导、称号、货币与设置领域服务。"""
from __future__ import annotations

from state.store import store
from store import repo
from store.repos import account_repo, economy_repo
from store.uow import UnitOfWork


def clear_tutorial(account_id: int, tutorial_id: int) -> list[int]:
    tid = int(tutorial_id or 0)
    if tid <= 0:
        return account_repo.list_tutorials(account_id)
    with UnitOfWork(account_id):
        res = account_repo.add_tutorial(account_id, tid)
    print(f"[TutorialClear] account={account_id} id={tid} 累计={len(res)}")
    return res


def update_master_title(account_id: int, name: str, month: int, day: int) -> dict:
    clean = str(name or "").strip()
    prof = account_repo.get_profile(account_id)
    if clean:
        with UnitOfWork(account_id):
            prof["master_title_name"] = clean
            prof["master_title_month"] = int(month or 0)
            prof["master_title_day"] = int(day or 0)
            prof = account_repo.upsert_profile(account_id, prof)
    return {
        "Name": str(prof.get("master_title_name") or ""),
        "Month": int(prof.get("master_title_month") or 0),
        "Day": int(prof.get("master_title_day") or 0),
    }


def save_total_battle_power(account_id: int, power: int) -> int:
    val = max(0, int(power or 0))
    with UnitOfWork(account_id):
        prof = account_repo.get_profile(account_id)
        highest = max(int(prof.get("highest_total_battle_power") or 0), int(prof.get("total_battle_power") or 0), val)
        prof["total_battle_power"] = val
        prof["highest_total_battle_power"] = highest
        account_repo.upsert_profile(account_id, prof)
    return highest


def change_nickname(account_id: int, user_id: str) -> str:
    uid = str(user_id or "").strip()
    if not uid:
        return ""
    with UnitOfWork(account_id):
        account_repo.set_user_id(account_id, uid)
    acct = account_repo.get_account_by_id(account_id)
    if acct is not None:
        store.user_for_account(acct)
    print(f"[UserNicknameChange] account={account_id} UserId -> {uid}")
    return uid


def change_portrait(account_id: int, costume_id: int) -> tuple[int, int]:
    cid = int(costume_id or 0)
    with UnitOfWork(account_id):
        prof = account_repo.get_profile(account_id)
        if cid:
            matched_did = 0
            skins = repo.get_section(account_id, "prestige:skins") or {}
            if isinstance(skins, dict):
                for k, v in skins.items():
                    if isinstance(v, dict) and v.get("IsSet") and int(v.get("CostumeId") or 0) == cid:
                        matched_did = int(v.get("CostumeDesignId") or (k if str(k).isdigit() else 0) or 0)
                        if matched_did > 0:
                            break
            prof["portrait_costume_id"] = cid
            prof["portrait_costume_design_id"] = matched_did
            account_repo.upsert_profile(account_id, prof)
            print(f"[UserPortraitChange] account={account_id} PortraitCostumeId -> {cid} design={matched_did}")
        return int(prof.get("portrait_costume_id") or cid), int(prof.get("portrait_costume_design_id") or 0)


def change_greeting(account_id: int, greeting: str) -> None:
    with UnitOfWork(account_id):
        prof = account_repo.get_profile(account_id)
        prof["greeting"] = str(greeting or "")
        account_repo.upsert_profile(account_id, prof)


def change_title(account_id: int, title_id: int) -> None:
    with UnitOfWork(account_id):
        prof = account_repo.get_profile(account_id)
        prof["title_id"] = int(title_id or 0)
        account_repo.upsert_profile(account_id, prof)


def update_contents_options(account_id: int, *,
                            is_all_private: bool | None = None,
                            options: list[int] | None = None,
                            sort_ids: list[int] | None = None) -> None:
    with UnitOfWork(account_id):
        prof = account_repo.get_profile(account_id)
        if is_all_private is not None:
            prof["is_all_private"] = bool(is_all_private)
        if options is not None:
            prof["privacy_options"] = [int(x) for x in options]
        if sort_ids is not None:
            prof["sort_ids"] = [int(x) for x in sort_ids]
        account_repo.upsert_profile(account_id, prof)


def set_currency(account_id: int, **kw) -> dict:
    """Admin 设置货币（同时更新 account_profile 与 ItemInfo 里的货币行）。"""
    field_map = {
        "gold": ("gold", 4),
        "freeJewelry": ("free_jewelry", 3),
        "jewelry": ("jewelry", None),
        "catalyst": ("catalyst", None),
        "mileage": ("mileage", None),
    }
    changed: dict[str, int] = {}
    with UnitOfWork(account_id):
        prof = account_repo.get_profile(account_id)
        for arg, (col, item_type) in field_map.items():
            if arg in kw and kw[arg] is not None:
                val = max(0, int(kw[arg]))
                prof[col] = val
                changed[col] = val
                if item_type is not None:
                    economy_repo.set_item_count(
                        account_id, item_type, 0, val,
                        default_inven_fn=lambda: account_repo.next_inven_index(account_id),
                    )
        account_repo.upsert_profile(account_id, prof)
    return {"ok": True, "changed": changed}


def set_level(account_id: int, level: int) -> dict:
    lv = max(1, int(level or 1))
    with UnitOfWork(account_id):
        prof = account_repo.get_profile(account_id)
        prof["exp"] = lv * 1000
        prof["level_reward"] = lv
        account_repo.upsert_profile(account_id, prof)
    return {"ok": True, "level": lv, "Exp": lv * 1000, "note": "UserDBInfo 无 Level 字段，按 Exp 近似"}
