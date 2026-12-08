# -*- coding: utf-8 -*-
"""Schema v1 -> v2 无损幂等迁移器（含核心实体计数对账校验）。"""
from __future__ import annotations

import json
import os
import sqlite3
import time

SCHEMA_V2_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema_v2.sql")

ACCOUNT_EXTRA_COLS = {
    "slot_name": "TEXT NOT NULL DEFAULT '默认存档'",
    "slot_tag": "TEXT NOT NULL DEFAULT 'main'",
    "is_protected": "INTEGER NOT NULL DEFAULT 0",
    "next_inven_index": "INTEGER NOT NULL DEFAULT 552133984",
    "field_char_control_deck_type": "INTEGER NOT NULL DEFAULT 2",
    "is_fresh": "INTEGER NOT NULL DEFAULT 1",
}

_USER_CORE_KEYS = {
    "Gold", "FreeJewelry", "Jewelry", "Catalyst", "Mileage", "Exp",
    "LevelReward", "NewbiePassStep", "PresetSlot", "GuildRaidPresetSlot",
    "PortraitCostumeId", "PortraitCostumeDesignId", "TitleId", "Greeting",
    "TotalBattlePower", "OwnerIndex", "UserId", "UserKey", "LastPlayPackId",
    "JoinTime", "LoginDate",
}

_CONTENTS_CORE_KEYS = {
    "OwnerIndex", "UserId", "PortraitCostumeId", "PortraitCostumeDesignId",
    "TitleId", "Greeting", "TotalBattlePower", "IsAllPrivate", "Options", "SortId",
}


def _now_ms() -> int:
    return int(time.time() * 1000)


def _loads(raw: str | None, default):
    if not raw:
        return default
    try:
        return json.loads(raw)
    except Exception:
        return default


def _extra(d: dict, exclude: set[str]) -> str:
    rem = {k: v for k, v in d.items() if k not in exclude}
    return json.dumps(rem, ensure_ascii=False) if rem else "{}"


def _ensure_account_columns(conn: sqlite3.Connection) -> set[str]:
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='account'"
    ).fetchone()
    if row is None:
        return set()
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(account)").fetchall()}
    added: set[str] = set()
    for col, ddl in ACCOUNT_EXTRA_COLS.items():
        if col not in cols:
            conn.execute(f"ALTER TABLE account ADD COLUMN {col} {ddl}")
            added.add(col)
    if added:
        conn.commit()
    return added


def _migrate_one_account(conn: sqlite3.Connection, acct: sqlite3.Row, ts: int) -> None:
    aid = int(acct["id"])
    sec_rows = conn.execute("SELECT name, payload FROM section WHERE account_id=?", (aid,)).fetchall()
    sections = {r["name"]: _loads(r["payload"], {}) for r in sec_rows}

    user_d = sections.get("user") if isinstance(sections.get("user"), dict) else {}
    prog_d = sections.get("progress") if isinstance(sections.get("progress"), dict) else {}
    cnt_d = sections.get("counters") if isinstance(sections.get("counters"), dict) else {}
    uci_d = sections.get("UserContentsInfo") if isinstance(sections.get("UserContentsInfo"), dict) else {}
    mt_d = sections.get("MasterTitleInfo") if isinstance(sections.get("MasterTitleInfo"), dict) else {}
    char_sec = sections.get("CharInfo") if isinstance(sections.get("CharInfo"), dict) else {}
    cos_sec = sections.get("CostumeInfo") if isinstance(sections.get("CostumeInfo"), dict) else {}
    item_sec = sections.get("ItemInfo") if isinstance(sections.get("ItemInfo"), dict) else {}
    equip_sec = sections.get("EquipInfo") if isinstance(sections.get("EquipInfo"), dict) else {}
    deck_sec = sections.get("DeckInfo") if isinstance(sections.get("DeckInfo"), dict) else {}
    fdeck_sec = sections.get("FieldDeckInfo") if isinstance(sections.get("FieldDeckInfo"), dict) else {}
    dcs_sec = sections.get("DeckCostumeSettingInfo") if isinstance(sections.get("DeckCostumeSettingInfo"), dict) else {}
    preset_sec = sections.get("PresetInfo") if isinstance(sections.get("PresetInfo"), dict) else {}
    pack_sec = sections.get("PackInfo") if isinstance(sections.get("PackInfo"), dict) else {}
    tut_sec = sections.get("TutorialInfo") if isinstance(sections.get("TutorialInfo"), dict) else {}
    mail_sec = sections.get("MailInfo") if isinstance(sections.get("MailInfo"), dict) else {}
    mhist_sec = sections.get("MailHistoryInfo") if isinstance(sections.get("MailHistoryInfo"), dict) else {}
    mis_sec = sections.get("MissionInfo") if isinstance(sections.get("MissionInfo"), dict) else {}

    chars = list(char_sec.get("CharInfo") or [])
    costumes = list(cos_sec.get("CostumeInfo") or [])
    items = list(item_sec.get("ItemInfo") or [])
    equips = list(equip_sec.get("EquipInfo") or [])
    decks = list(deck_sec.get("DeckInfo") or [])
    fdecks = list(fdeck_sec.get("FieldDeckInfo") or [])
    dcs_rows = list(dcs_sec.get("CostumeSettingInfo") or [])
    presets = list(preset_sec.get("PresetInfo") or [])
    packs = list(pack_sec.get("PackInfo") or [])
    mails_unread = list(mail_sec.get("MailInfo") or [])
    mails_hist = list(mhist_sec.get("MailInfo") or [])
    missions = list(mis_sec.get("MissionInfo") or [])

    # 1. account 槽位元字段与控制模式
    next_idx = int(cnt_d.get("next_inven_index") or 552133984)
    for rows in (chars, costumes, items, equips, mails_unread, mails_hist):
        for r in rows:
            next_idx = max(next_idx, int((r or {}).get("InvenIndex") or 0) + 1)

    ctrl_type = char_sec.get("FieldCharControlDeckType")
    if ctrl_type is None:
        ctrl_type = prog_d.get("field_char_control_deck_type")
    ctrl_type = 2 if ctrl_type is None else int(ctrl_type)

    has_real_progress = bool(sections) or bool(chars) or bool(items)
    cur_slot_name = str(acct["slot_name"] or "")
    if cur_slot_name in ("", "默认存档") and aid == 1 and has_real_progress:
        slot_name = "主力存档"
        slot_tag = "main"
        is_protected = 1
    else:
        slot_name = cur_slot_name or f"存档 {aid}"
        slot_tag = str(acct["slot_tag"] or "main")
        is_protected = int(acct["is_protected"] or 0)

    is_fresh = 1 if prog_d.get("_fresh", True) else 0
    last_pack = int(prog_d.get("current_pack") or user_d.get("LastPlayPackId") or acct["last_play_pack"] or 21)

    # 2. account_profile
    portrait = int(uci_d.get("PortraitCostumeId") or user_d.get("PortraitCostumeId") or 0)
    portrait_design = int(uci_d.get("PortraitCostumeDesignId") or user_d.get("PortraitCostumeDesignId") or 0)
    title_id = int(uci_d.get("TitleId") or user_d.get("TitleId") or 0)
    greeting = str(uci_d.get("Greeting") if "Greeting" in uci_d else (user_d.get("Greeting") or ""))
    tbp = int(uci_d.get("TotalBattlePower") if "TotalBattlePower" in uci_d else (user_d.get("TotalBattlePower") or 0))
    highest_tbp = max(tbp, int(prog_d.get("highest_total_battle_power") or 0))

    conn.execute(
        """INSERT INTO account_profile(
            account_id, gold, free_jewelry, jewelry, catalyst, mileage, exp,
            level_reward, newbie_pass_step, preset_slot, guild_raid_preset_slot,
            portrait_costume_id, portrait_costume_design_id, title_id, greeting,
            total_battle_power, highest_total_battle_power, is_all_private,
            privacy_options_json, sort_ids_json,
            master_title_name, master_title_month, master_title_day,
            extra_user_json, extra_contents_json, updated_at
        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(account_id) DO UPDATE SET
            gold=excluded.gold, free_jewelry=excluded.free_jewelry, jewelry=excluded.jewelry,
            catalyst=excluded.catalyst, mileage=excluded.mileage, exp=excluded.exp,
            level_reward=excluded.level_reward, newbie_pass_step=excluded.newbie_pass_step,
            preset_slot=excluded.preset_slot, guild_raid_preset_slot=excluded.guild_raid_preset_slot,
            portrait_costume_id=excluded.portrait_costume_id,
            portrait_costume_design_id=excluded.portrait_costume_design_id,
            title_id=excluded.title_id, greeting=excluded.greeting,
            total_battle_power=excluded.total_battle_power,
            highest_total_battle_power=excluded.highest_total_battle_power,
            is_all_private=excluded.is_all_private,
            privacy_options_json=excluded.privacy_options_json,
            sort_ids_json=excluded.sort_ids_json,
            master_title_name=excluded.master_title_name,
            master_title_month=excluded.master_title_month,
            master_title_day=excluded.master_title_day,
            extra_user_json=excluded.extra_user_json,
            extra_contents_json=excluded.extra_contents_json,
            updated_at=excluded.updated_at""",
        (
            aid,
            int(user_d.get("Gold") or 0),
            int(user_d.get("FreeJewelry") or 0),
            int(user_d.get("Jewelry") or 0),
            int(user_d.get("Catalyst") or 0),
            int(user_d.get("Mileage") or 0),
            int(user_d.get("Exp") or 0),
            int(user_d.get("LevelReward") or 1),
            int(user_d.get("NewbiePassStep") or 1),
            int(user_d.get("PresetSlot") or 5),
            int(user_d.get("GuildRaidPresetSlot") or 5),
            portrait,
            portrait_design,
            title_id,
            greeting,
            tbp,
            highest_tbp,
            1 if uci_d.get("IsAllPrivate") else 0,
            json.dumps([int(x) for x in (uci_d.get("Options") or [])]),
            json.dumps([int(x) for x in (uci_d.get("SortId") or [])]),
            str(mt_d.get("Name") or ""),
            int(mt_d.get("Month") or 0),
            int(mt_d.get("Day") or 0),
            _extra(user_d, _USER_CORE_KEYS),
            _extra(uci_d, _CONTENTS_CORE_KEYS),
            ts,
        ),
    )

    # 3. 教程
    tut_ids = sorted({
        int(x)
        for x in list(tut_sec.get("TutorialClearId") or []) + list(prog_d.get("tutorial_clear") or [])
        if int(x)
    })
    conn.execute("DELETE FROM account_tutorial WHERE account_id=?", (aid,))
    for tid in tut_ids:
        conn.execute(
            "INSERT OR IGNORE INTO account_tutorial(account_id, tutorial_id, cleared_at) VALUES(?,?,?)",
            (aid, tid, ts),
        )

    # 4. 角色
    conn.execute("DELETE FROM player_char WHERE account_id=?", (aid,))
    char_excl = {
        "InvenIndex", "Id", "Hp", "Level", "Exp", "UseCostume",
        "TalentLevel", "SolidarityReward", "ConnectPotentialCostume", "ExpiryTime",
    }
    expected_chars = 0
    for c in chars:
        inven = int(c.get("InvenIndex") or 0)
        if not inven:
            continue
        expected_chars += 1
        conn.execute(
            """INSERT OR REPLACE INTO player_char(
                account_id, inven_index, char_id, hp, level, exp, use_costume_inven,
                talent_level, solidarity_reward, connect_potential_costume, expiry_time,
                extra_json, updated_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                aid, inven, int(c.get("Id") or 0), int(c.get("Hp") or 0),
                int(c.get("Level") or 1), int(c.get("Exp") or 0),
                int(c.get("UseCostume") or 0), int(c.get("TalentLevel") or 1),
                int(c.get("SolidarityReward") or 1), int(c.get("ConnectPotentialCostume") or 0),
                str(int(c.get("ExpiryTime") or 0)), _extra(c, char_excl), ts,
            ),
        )

    # 5. 服装
    conn.execute("DELETE FROM player_costume WHERE account_id=?", (aid,))
    cos_excl = {"InvenIndex", "Id", "Level", "UseChar", "DesignId", "TimeValue"}
    expected_costumes = 0
    for c in costumes:
        inven = int(c.get("InvenIndex") or 0)
        if not inven:
            continue
        expected_costumes += 1
        conn.execute(
            """INSERT OR REPLACE INTO player_costume(
                account_id, inven_index, costume_id, level, use_char_inven,
                design_id, time_value, extra_json, updated_at
            ) VALUES(?,?,?,?,?,?,?,?,?)""",
            (
                aid, inven, int(c.get("Id") or 0), int(c.get("Level") or 0),
                int(c.get("UseChar") or 0), int(c.get("DesignId") or 0),
                int(c.get("TimeValue") or 0), _extra(c, cos_excl), ts,
            ),
        )

    # 6. 道具（无 InvenIndex 的初始货币/道具照样完整迁入）
    conn.execute("DELETE FROM player_item WHERE account_id=?", (aid,))
    item_excl = {"InvenIndex", "Type", "Id", "Count", "KeepFlag", "ExpiryTime", "SortId"}
    for it in items:
        inven = int(it.get("InvenIndex") or 0)
        extra_d = {k: v for k, v in it.items() if k not in item_excl}
        if "InvenIndex" not in it:
            extra_d["_omit_inven"] = True
        if "Id" not in it:
            extra_d["_omit_id"] = True
        conn.execute(
            """INSERT INTO player_item(
                account_id, inven_index, item_type, item_id, count,
                keep_flag, expiry_time, sort_id, extra_json, updated_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (
                aid, inven, int(it.get("Type") or 0), int(it.get("Id") or 0),
                int(it.get("Count") or 0), int(it.get("KeepFlag") or 0),
                str(int(it.get("ExpiryTime") or 0)), int(it.get("SortId") or 0),
                json.dumps(extra_d, ensure_ascii=False) if extra_d else "{}", ts,
            ),
        )

    # 7. 装备
    conn.execute("DELETE FROM player_equip WHERE account_id=?", (aid,))
    eq_excl = {"InvenIndex", "Id", "Level", "UseChar", "KeepFlag", "LockFlag"}
    expected_equips = 0
    for eq in equips:
        inven = int(eq.get("InvenIndex") or 0)
        if not inven:
            continue
        expected_equips += 1
        conn.execute(
            """INSERT OR REPLACE INTO player_equip(
                account_id, inven_index, equip_id, level, use_char_inven,
                keep_flag, lock_flag, extra_json, updated_at
            ) VALUES(?,?,?,?,?,?,?,?,?)""",
            (
                aid, inven, int(eq.get("Id") or 0), int(eq.get("Level") or 0),
                int(eq.get("UseChar") or 0), int(eq.get("KeepFlag") or 0),
                int(eq.get("LockFlag") or 0), _extra(eq, eq_excl), ts,
            ),
        )

    # 8. 战斗队伍与野外队伍
    conn.execute("DELETE FROM player_deck WHERE account_id=?", (aid,))
    deck_excl = {"Sequence", "CharInvenIndex", "Position"}
    for kind, src_rows in (("battle", decks), ("field", fdecks)):
        for i, row in enumerate(src_rows, 1):
            cinv = int(row.get("CharInvenIndex") or 0)
            if not cinv:
                continue
            seq = int(row.get("Sequence") or i)
            pos = row.get("Position")
            pos_str = str(int(pos)) if pos is not None else "0"
            conn.execute(
                """INSERT OR REPLACE INTO player_deck(
                    account_id, deck_kind, sequence, char_inven_index, position, extra_json
                ) VALUES(?,?,?,?,?,?)""",
                (aid, kind, seq, cinv, pos_str, _extra(row, deck_excl)),
            )

    # 9. 自动战斗服装技能顺序
    conn.execute("DELETE FROM player_deck_costume_setting WHERE account_id=?", (aid,))
    for s in dcs_rows:
        cinv = int(s.get("CharInvenIndex") or 0)
        if not cinv:
            continue
        conn.execute(
            """INSERT OR REPLACE INTO player_deck_costume_setting(
                account_id, char_inven_index, battle_mode, monster_id, payload_json, updated_at
            ) VALUES(?,?,?,?,?,?)""",
            (
                aid, cinv, int(s.get("BattleMode") or 0), int(s.get("MonsterId") or 0),
                json.dumps(s, ensure_ascii=False), ts,
            ),
        )

    # 10. 编队预设
    conn.execute("DELETE FROM player_preset WHERE account_id=?", (aid,))
    pr_excl = {"Slot", "PresetName", "PresetResourceId", "PresetResourceColor", "DeckInfo"}
    for p in presets:
        sl = int(p.get("Slot") or 0)
        conn.execute(
            """INSERT OR REPLACE INTO player_preset(
                account_id, slot, name, resource_id, resource_color, deck_json, extra_json, updated_at
            ) VALUES(?,?,?,?,?,?,?,?)""",
            (
                aid, sl, str(p.get("PresetName") or ""),
                int(p.get("PresetResourceId") or 0),
                int(p.get("PresetResourceColor") or 0),
                json.dumps(p.get("DeckInfo") or [], ensure_ascii=False),
                _extra(p, pr_excl), ts,
            ),
        )

    # 11. 卡带、任务、探索点、地图激活
    pack_states_raw = sections.get("PackStates")
    if not isinstance(pack_states_raw, dict):
        pack_states_raw = {}
        old_pigi = sections.get("PackInGameInfo")
        if isinstance(old_pigi, dict) and "QuestInfo" in old_pigi:
            pack_states_raw[str(int(old_pigi.get("PackId") or 21))] = old_pigi

    pack_map: dict[int, dict] = {}
    for p in packs:
        pid = int(p.get("Id") or 0)
        if pid:
            pack_map[pid] = dict(p)

    all_pids = set(pack_map.keys())
    for k in pack_states_raw:
        try:
            all_pids.add(int(k))
        except Exception:
            pass
    by_pack_cleared = prog_d.get("cleared_quests_by_pack") or {}
    for k in by_pack_cleared:
        try:
            all_pids.add(int(k))
        except Exception:
            pass

    conn.execute("DELETE FROM pack_state WHERE account_id=?", (aid,))
    conn.execute("DELETE FROM pack_field_object WHERE account_id=?", (aid,))
    pack_excl = {"Id", "IsBuy", "ClearQuestCount", "IsPackComplete", "QuestLevel", "QuestOpt", "SubQuestCount", "ActiveTime"}
    ingame_excl = {
        "PackId", "Position", "_position_saved", "QuestInfo", "ClearQuestIds",
        "FieldRewardObtainIds", "ResearchObjectId", "MapActiveInfo", "HuntingGroundInfo",
    }

    for pid in sorted(all_pids):
        pinfo = pack_map.get(pid) or {}
        st = pack_states_raw.get(str(pid)) or {}
        if not isinstance(st, dict):
            st = {}
        conn.execute(
            """INSERT OR REPLACE INTO pack_state(
                account_id, pack_id, is_buy, clear_quest_count, is_complete,
                quest_level, quest_opt, sub_quest_count, active_time,
                position_json, position_saved, extra_pack_json, extra_ingame_json, updated_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                aid, pid,
                1 if pinfo.get("IsBuy") or pid in (1, 21) else 0,
                int(pinfo.get("ClearQuestCount") or 0),
                1 if pinfo.get("IsPackComplete") else 0,
                int(pinfo.get("QuestLevel") or 0),
                int(pinfo.get("QuestOpt") or 0),
                int(pinfo.get("SubQuestCount") or 0),
                int(pinfo.get("ActiveTime") or 0),
                str(st.get("Position") or ""),
                1 if st.get("_position_saved") else 0,
                _extra(pinfo, pack_excl),
                _extra(st, ingame_excl),
                ts,
            ),
        )

        # 任务状态：合并 PackStates.QuestInfo（激活）、PackStates.ClearQuestIds、progress.cleared_quests_by_pack
        cleared_ids = {
            int(x) for x in list(st.get("ClearQuestIds") or []) + list(by_pack_cleared.get(str(pid)) or [])
            if int(x)
        }
        active_by_qid = {
            int(q.get("Id") or 0): q for q in (st.get("QuestInfo") or [])
            if isinstance(q, dict) and int(q.get("Id") or 0)
        }
        # 移除已被新激活任务覆盖的已通记录之外的老激活态
        for qid in sorted(cleared_ids):
            if qid not in active_by_qid:
                conn.execute(
                    """INSERT INTO quest(account_id, pack_id, quest_id, value, object_ids, is_cleared, updated_at)
                    VALUES(?,?,?,?,?,1,?)
                    ON CONFLICT(account_id, pack_id, quest_id) DO UPDATE SET
                        is_cleared=1, updated_at=excluded.updated_at""",
                    (aid, pid, qid, 0, "[]", ts),
                )
        for qid, q in active_by_qid.items():
            conn.execute(
                """INSERT INTO quest(account_id, pack_id, quest_id, value, object_ids, is_cleared, updated_at)
                VALUES(?,?,?,?,?,0,?)
                ON CONFLICT(account_id, pack_id, quest_id) DO UPDATE SET
                    value=excluded.value, object_ids=excluded.object_ids,
                    is_cleared=0, updated_at=excluded.updated_at""",
                (
                    aid, pid, qid, int(q.get("Value") or 0),
                    json.dumps([int(x) for x in (q.get("ObjectId") or [])]), ts,
                ),
            )

        # 场景拾取与调查对象
        for oid in (st.get("FieldRewardObtainIds") or []):
            if int(oid):
                conn.execute(
                    "INSERT OR IGNORE INTO pack_field_object(account_id, pack_id, object_kind, object_id, obtained_at) "
                    "VALUES(?,?,?,?,?)", (aid, pid, "reward", int(oid), ts),
                )
        for oid in (st.get("ResearchObjectId") or []):
            if int(oid):
                conn.execute(
                    "INSERT OR IGNORE INTO pack_field_object(account_id, pack_id, object_kind, object_id, obtained_at) "
                    "VALUES(?,?,?,?,?)", (aid, pid, "research", int(oid), ts),
                )

        # 地图激活
        for m in (st.get("MapActiveInfo") or []):
            mid = int((m or {}).get("MapId") or 0)
            if mid:
                conn.execute(
                    """INSERT INTO map_active(account_id, pack_id, map_id, active_info, updated_at)
                    VALUES(?,?,?,?,?)
                    ON CONFLICT(account_id, pack_id, map_id) DO UPDATE SET
                        active_info=excluded.active_info, updated_at=excluded.updated_at""",
                    (aid, pid, mid, json.dumps([str(x) for x in (m.get("ActiveInfo") or [])], ensure_ascii=False), ts),
                )

    # 12. 邮件与邮件历史
    conn.execute("DELETE FROM player_mail WHERE account_id=?", (aid,))
    mail_excl = {
        "InvenIndex", "Type", "MailId", "SenderText", "TitleText", "MessageText",
        "RewardExpireTime", "ItemType", "ItemId", "ItemCount", "IsOpen", "OpenTime",
        "CreateTime", "HistoryDeleteTime", "IsCash",
    }
    seen_mails: dict[int, tuple[dict, bool]] = {}
    for m in mails_hist:
        idx = int(m.get("InvenIndex") or 0)
        if idx:
            seen_mails[idx] = (m, True)
    for m in mails_unread:
        idx = int(m.get("InvenIndex") or 0)
        if idx:
            seen_mails[idx] = (m, bool(m.get("IsOpen")))
    for idx, (m, is_open) in seen_mails.items():
        conn.execute(
            """INSERT INTO player_mail(
                account_id, inven_index, mail_type, mail_id, sender_text, title_text,
                message_text, reward_expire_time, item_types_json, item_ids_json,
                item_counts_json, is_open, open_time, create_time, history_delete_time,
                is_cash, extra_json
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                aid, idx, int(m.get("Type") or 2), int(m.get("MailId") or 0),
                str(m.get("SenderText") or ""), str(m.get("TitleText") or ""),
                str(m.get("MessageText") or ""), str(int(m.get("RewardExpireTime") or 0)),
                json.dumps([int(x) for x in (m.get("ItemType") or [])]),
                json.dumps([int(x) for x in (m.get("ItemId") or [])]),
                json.dumps([int(x) for x in (m.get("ItemCount") or [])]),
                1 if is_open else 0, int(m.get("OpenTime") or 0),
                int(m.get("CreateTime") or 0), str(int(m.get("HistoryDeleteTime") or 0)),
                1 if m.get("IsCash") else 0, _extra(m, mail_excl),
            ),
        )

    # 13. 任务系统（日常/周常）
    conn.execute("DELETE FROM player_mission WHERE account_id=?", (aid,))
    mis_excl = {"GroupId", "Id", "GroupType", "Value", "IsComplete"}
    seen_mis: set[tuple[int, int]] = set()
    for m in missions:
        gid = int(m.get("GroupId") or 0)
        mid = int(m.get("Id") or 0)
        seen_mis.add((gid, mid))
        conn.execute(
            """INSERT OR REPLACE INTO player_mission(
                account_id, group_id, mission_id, group_type, value, is_complete, extra_json, updated_at
            ) VALUES(?,?,?,?,?,?,?,?)""",
            (
                aid, gid, mid, int(m.get("GroupType") or 0),
                int(m.get("Value") or 0), 1 if m.get("IsComplete") else 0,
                _extra(m, mis_excl), ts,
            ),
        )

    # 14. 迁移计数对账校验（Parity Check）
    checks = [
        ("player_char", expected_chars),
        ("player_costume", expected_costumes),
        ("player_item", len(items)),
        ("player_equip", expected_equips),
        ("account_tutorial", len(tut_ids)),
        ("player_mail", len(seen_mails)),
        ("player_mission", len(seen_mis)),
    ]
    for tbl, expect in checks:
        got = int(conn.execute(f"SELECT COUNT(*) FROM {tbl} WHERE account_id=?", (aid,)).fetchone()[0])
        if got != expect:
            raise RuntimeError(f"v1->v2 迁移对账失败 account={aid} {tbl}: got={got}, expect={expect}")

    # 15. 更新 account 行（标记 schema_version=2、slot_name、is_protected 等）
    conn.execute(
        """UPDATE account SET
            schema_version=2,
            last_play_pack=?,
            slot_name=?,
            slot_tag=?,
            is_protected=?,
            next_inven_index=?,
            field_char_control_deck_type=?,
            is_fresh=?
        WHERE id=?""",
        (last_pack, slot_name, slot_tag, is_protected, next_idx, ctrl_type, is_fresh, aid),
    )


def ensure_v2(conn: sqlite3.Connection) -> bool:
    """确保库结构已升级到 v2，并对 schema_version < 2 的账号执行无损迁移。

    返回 True 表示本次实际执行了迁移。
    """
    _ensure_account_columns(conn)
    with open(SCHEMA_V2_PATH, encoding="utf-8") as f:
        conn.executescript(f.read())

    rows = conn.execute("SELECT * FROM account WHERE schema_version < 2 ORDER BY id").fetchall()
    migrated = False
    if rows:
        ts = _now_ms()
        with conn:
            for acct in rows:
                _migrate_one_account(conn, acct, ts)
                print(
                    f"[migrate_v2] 已迁移账号 id={acct['id']} owner={acct['owner_index']} "
                    f"-> schema_version=2"
                )
        migrated = True

    conn.execute(
        "INSERT INTO meta(key,value) VALUES('schema_version','2') "
        "ON CONFLICT(key) DO UPDATE SET value='2'"
    )
    conn.commit()
    return migrated
