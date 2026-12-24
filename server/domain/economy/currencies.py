# -*- coding: utf-8 -*-
"""货币常量、基础账本与对称扣除逻辑。"""
from __future__ import annotations

import time

from store.repos import account_repo, economy_repo
from store.uow import UnitOfWork


REWARD_TYPE_JEWELRY = 2


REWARD_TYPE_FREE_JEWELRY = 3


REWARD_TYPE_GOLD = 4


REWARD_TYPE_FOOD = 5


REWARD_TYPE_CHAR = 6


REWARD_TYPE_COOKING_RECIPE = 7


REWARD_TYPE_RESOURCE = 8


REWARD_TYPE_RANDOM_BOX = 9


REWARD_TYPE_EQUIP = 10


REWARD_TYPE_COSTUME = 11


REWARD_TYPE_CATALYST = 12


REWARD_TYPE_QUEST_ITEM = 13


REWARD_TYPE_COLLECTION = 17


REWARD_TYPE_CONTENT_TICKET = 19


REWARD_TYPE_MILEAGE = 20


REWARD_TYPE_LOBBY_DECO = 25


REWARD_TYPE_MY_ROOM_TROPHY = 28


REWARD_TYPE_PRESTIGE_SKIN = 45


SENTINEL_EXPIRY = 18446744073677151616


DEFAULT_MAX_COSTUME_LEVEL = 5


PROFILE_CURRENCY_COL: dict[int, str] = {
    REWARD_TYPE_JEWELRY: "jewelry",
    REWARD_TYPE_FREE_JEWELRY: "free_jewelry",
    REWARD_TYPE_GOLD: "gold",
    REWARD_TYPE_CATALYST: "catalyst",
    REWARD_TYPE_MILEAGE: "mileage",
}


EXTRA_USER_CURRENCY_FIELD: dict[int, str] = {
    15: "PvpTicket",
    16: "Medal",
    18: "EvilCastleCoin",
    21: "FreeHuntingAp",
    22: "HopePowder",
    23: "BonusHuntingAp",
    24: "PvpTicketStack",
    30: "EventApFree",
    31: "EventApStack",
    32: "FreeTorchLightAp",
    33: "TorchLightAp",
    35: "RogueLikeAp",
    38: "RogueLikeApStack",
    39: "GuildCoin",
    40: "CafeteriaCoin",
    41: "DatingApFree",
    42: "DatingApStack",
    43: "MiniGameCoin",
    44: "MyRoomDecoCoin",
    52: "ColosseumApFree",
    53: "ColosseumAp",
    54: "FishingCoin",
    55: "FishingMultiAp",
    60: "ColosseumCoin",
    68: "EquipMileage",
    70: "IbGold",
    71: "FriendshipApFree",
    72: "FriendshipApStack",
}


def _now_ms() -> int:
    return int(time.time() * 1000)


def empty_bundle() -> dict:
    """空 RewardDBInfoBundle（protocol.encode 会写出显式空子消息 `<tag> 0x00`，避免客户端 NRE 且不触发伪造 0 金币弹窗）。"""
    return {}


def _add_profile_currency(account_id: int, col: str, delta: int) -> int:
    prof = account_repo.get_profile(account_id)
    new_val = max(0, int(prof.get(col) or 0) + int(delta))
    prof[col] = new_val
    account_repo.upsert_profile(account_id, prof)
    return new_val


def _migrate_legacy_extra_currency(account_id: int, rtype: int, field: str, extra: dict) -> int:
    """将早期误落入 player_item(Type=40 等) 的货币余额一次性迁移回 extra_user。"""
    cur = int(extra.get(field) or 0)
    if int(rtype) == 40:
        legacy = economy_repo.item_count(account_id, 40, 0)
        if legacy > 0:
            cur = max(cur, legacy) if cur > 0 else legacy
            extra[field] = cur
            economy_repo.set_item_count(account_id, 40, 0, 0)
    return cur


def _add_extra_user_currency(account_id: int, field: str, delta: int, *, rtype: int = 0) -> int:
    prof = account_repo.get_profile(account_id)
    extra = dict(prof.get("extra_user") or {})
    cur = _migrate_legacy_extra_currency(account_id, rtype, field, extra)
    new_val = max(0, cur + int(delta))
    extra[field] = new_val
    prof["extra_user"] = extra
    account_repo.upsert_profile(account_id, prof)
    return new_val


def _record_currency_use(account_id: int, ctype: int, need: int, cid: int) -> None:
    from domain import mission_tracker
    mission_tracker.safe_record(account_id, 11, need, sub_type=ctype)
    if ctype == REWARD_TYPE_RESOURCE and cid > 0:
        mission_tracker.safe_record(account_id, 12, need, sub_type=cid)


def consume_currency(account_id: int, currency_type: int, amount: int, item_id: int = 0) -> None:
    """原子扣减指定货币/兑换道具，不足时抛出 ValueError（需在 UoW 内或外调用均可）。"""
    need = int(amount or 0)
    if need <= 0:
        return
    ctype = int(currency_type or 0)
    cid = int(item_id or 0)
    with UnitOfWork(account_id):
        if ctype in (REWARD_TYPE_JEWELRY, REWARD_TYPE_CATALYST, REWARD_TYPE_MILEAGE):
            col = PROFILE_CURRENCY_COL[ctype]
            prof = account_repo.get_profile(account_id)
            have = int(prof.get(col) or 0)
            if have < need:
                raise ValueError(f"Not enough {col}: need={need}, have={have}")
            prof[col] = have - need
            account_repo.upsert_profile(account_id, prof)
            _record_currency_use(account_id, ctype, need, cid)
            return
        if ctype in EXTRA_USER_CURRENCY_FIELD:
            field = EXTRA_USER_CURRENCY_FIELD[ctype]
            prof = account_repo.get_profile(account_id)
            extra = dict(prof.get("extra_user") or {})
            have = _migrate_legacy_extra_currency(account_id, ctype, field, extra)
            if have < need:
                raise ValueError(f"Not enough {field}: need={need}, have={have}")
            extra[field] = have - need
            prof["extra_user"] = extra
            account_repo.upsert_profile(account_id, prof)
            _record_currency_use(account_id, ctype, need, cid)
            return
        if ctype in (REWARD_TYPE_FREE_JEWELRY, REWARD_TYPE_GOLD):
            col = PROFILE_CURRENCY_COL[ctype]
            prof = account_repo.get_profile(account_id)
            p_val = int(prof.get(col) or 0)
            i_val = economy_repo.item_count(account_id, ctype, 0)
            if p_val > i_val:
                economy_repo.set_item_count(
                    account_id, ctype, 0, p_val,
                    default_inven_fn=lambda: account_repo.next_inven_index(account_id),
                )
            elif i_val > p_val:
                prof[col] = i_val
                account_repo.upsert_profile(account_id, prof)
            res = economy_repo.consume_item(account_id, ctype, 0, need)
            prof[col] = int(res["Count"])
            account_repo.upsert_profile(account_id, prof)
            _record_currency_use(account_id, ctype, need, cid)
            return
        economy_repo.consume_item(account_id, ctype, cid, need)
        _record_currency_use(account_id, ctype, need, cid)

