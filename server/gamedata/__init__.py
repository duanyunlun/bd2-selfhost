# -*- coding: utf-8 -*-
"""静态游戏数据层（GameData 只读仓库 —— 分模块统一导出门面）。"""
from __future__ import annotations

from ._core import *  # noqa: F401,F403
from ._core import (
    COMMON_TABLE_DIR,
    EXPORT_ROOT,
    _ensure_tables,
    _load_group_id_map,
    _load_group_list_map,
    _load_id_map,
    _load_jsonl,
    _cached_table,
    _first_tid,
    _pick_text,
    _lock,
)
from .roster import *  # noqa: F401,F403
from .items import *  # noqa: F401,F403
from .items import (
    _cooking_table,
    _load_cash_product_map,
    _random_box_table,
    _reward_group_table,
    _sell_item_tables,
    _shop_tables,
    _talent_skill_table,
)
from .world import *  # noqa: F401,F403
from .world import (
    _EVENT_META_BY_TYPE,
    _common_battle_deck_table,
    _npc_quiz_table,
    _pack_field_tables,
    _pack_table,
)
from .social_side import *  # noqa: F401,F403
from .social_side import _cafeteria_manage_map
from .catalogs import *  # noqa: F401,F403
from .catalogs import _build_mail_catalog, _clean_item_name, _strip_rich_tags
