-- BD2 自建服 SQLite schema（v2 - 核心实体正规表 + 多存档槽位）
-- 原则：
-- 1. 账号/存档槽位（account）作为多存档唯一隔离键，所有核心表均以 account_id 归属并 CASCADE 清理；
-- 2. 超出 SQLite 有符号 64 位整数上限的字段（如 uint64 ExpiryTime=18446744073677151616）存 TEXT；
-- 3. 边缘低频/未实装接口暂存 section 过渡表，随后续阶段逐项拆空。

PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- ------------------------------------------------------------------ 存档槽位与账号域
CREATE TABLE IF NOT EXISTS account (
    id                          INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_index                 INTEGER UNIQUE NOT NULL,
    user_id                     TEXT    NOT NULL,
    user_key                    TEXT    NOT NULL,
    created_at                  INTEGER NOT NULL,
    last_login                  INTEGER NOT NULL DEFAULT 0,
    last_play_pack              INTEGER NOT NULL DEFAULT 21,
    position_json               TEXT    NOT NULL DEFAULT '',
    schema_version              INTEGER NOT NULL DEFAULT 2,
    slot_name                   TEXT    NOT NULL DEFAULT '默认存档',
    slot_tag                    TEXT    NOT NULL DEFAULT 'main',
    is_protected                INTEGER NOT NULL DEFAULT 0,
    next_inven_index            INTEGER NOT NULL DEFAULT 552133984,
    field_char_control_deck_type INTEGER NOT NULL DEFAULT 2,
    is_fresh                    INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS account_profile (
    account_id                  INTEGER PRIMARY KEY,
    gold                        INTEGER NOT NULL DEFAULT 0,
    free_jewelry                INTEGER NOT NULL DEFAULT 0,
    jewelry                     INTEGER NOT NULL DEFAULT 0,
    catalyst                    INTEGER NOT NULL DEFAULT 0,
    mileage                     INTEGER NOT NULL DEFAULT 0,
    exp                         INTEGER NOT NULL DEFAULT 0,
    level_reward                INTEGER NOT NULL DEFAULT 1,
    newbie_pass_step            INTEGER NOT NULL DEFAULT 1,
    preset_slot                 INTEGER NOT NULL DEFAULT 5,
    guild_raid_preset_slot      INTEGER NOT NULL DEFAULT 5,
    portrait_costume_id         INTEGER NOT NULL DEFAULT 0,
    portrait_costume_design_id  INTEGER NOT NULL DEFAULT 0,
    title_id                    INTEGER NOT NULL DEFAULT 0,
    greeting                    TEXT    NOT NULL DEFAULT '',
    total_battle_power          INTEGER NOT NULL DEFAULT 0,
    highest_total_battle_power  INTEGER NOT NULL DEFAULT 0,
    is_all_private              INTEGER NOT NULL DEFAULT 0,
    privacy_options_json        TEXT    NOT NULL DEFAULT '[]',
    sort_ids_json               TEXT    NOT NULL DEFAULT '[]',
    master_title_name           TEXT    NOT NULL DEFAULT '',
    master_title_month          INTEGER NOT NULL DEFAULT 0,
    master_title_day            INTEGER NOT NULL DEFAULT 0,
    extra_user_json             TEXT    NOT NULL DEFAULT '{}',
    extra_contents_json         TEXT    NOT NULL DEFAULT '{}',
    updated_at                  INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS account_tutorial (
    account_id  INTEGER NOT NULL,
    tutorial_id INTEGER NOT NULL,
    cleared_at  INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (account_id, tutorial_id),
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);

-- 一次性标记与幂等发奖记录
CREATE TABLE IF NOT EXISTS user_flag (
    account_id INTEGER NOT NULL,
    key        TEXT    NOT NULL,
    value      TEXT    NOT NULL,
    updated_at INTEGER NOT NULL,
    PRIMARY KEY (account_id, key),
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS reward_log (
    account_id INTEGER NOT NULL,
    kind       TEXT    NOT NULL,
    ref_id     INTEGER NOT NULL,
    granted_at INTEGER NOT NULL,
    PRIMARY KEY (account_id, kind, ref_id),
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);

-- ------------------------------------------------------------------ 经济：背包与装备
CREATE TABLE IF NOT EXISTS player_item (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id  INTEGER NOT NULL,
    inven_index INTEGER NOT NULL DEFAULT 0,
    item_type   INTEGER NOT NULL,
    item_id     INTEGER NOT NULL DEFAULT 0,
    count       INTEGER NOT NULL DEFAULT 0,
    keep_flag   INTEGER NOT NULL DEFAULT 0,
    expiry_time TEXT    NOT NULL DEFAULT '0',
    sort_id     INTEGER NOT NULL DEFAULT 0,
    extra_json  TEXT    NOT NULL DEFAULT '{}',
    updated_at  INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_player_item_acct ON player_item(account_id, item_type, item_id);

CREATE TABLE IF NOT EXISTS player_equip (
    account_id     INTEGER NOT NULL,
    inven_index    INTEGER NOT NULL,
    equip_id       INTEGER NOT NULL DEFAULT 0,
    level          INTEGER NOT NULL DEFAULT 0,
    use_char_inven INTEGER NOT NULL DEFAULT 0,
    keep_flag      INTEGER NOT NULL DEFAULT 0,
    lock_flag      INTEGER NOT NULL DEFAULT 0,
    extra_json     TEXT    NOT NULL DEFAULT '{}',
    updated_at     INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (account_id, inven_index),
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);

-- ------------------------------------------------------------------ 角色、服装与编队
CREATE TABLE IF NOT EXISTS player_char (
    account_id                INTEGER NOT NULL,
    inven_index               INTEGER NOT NULL,
    char_id                   INTEGER NOT NULL,
    hp                        INTEGER NOT NULL DEFAULT 100,
    level                     INTEGER NOT NULL DEFAULT 1,
    exp                       INTEGER NOT NULL DEFAULT 0,
    use_costume_inven         INTEGER NOT NULL DEFAULT 0,
    talent_level              INTEGER NOT NULL DEFAULT 1,
    solidarity_reward         INTEGER NOT NULL DEFAULT 1,
    connect_potential_costume INTEGER NOT NULL DEFAULT 0,
    expiry_time               TEXT    NOT NULL DEFAULT '0',
    extra_json                TEXT    NOT NULL DEFAULT '{}',
    updated_at                INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (account_id, inven_index),
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS player_costume (
    account_id     INTEGER NOT NULL,
    inven_index    INTEGER NOT NULL,
    costume_id     INTEGER NOT NULL,
    level          INTEGER NOT NULL DEFAULT 0,
    use_char_inven INTEGER NOT NULL DEFAULT 0,
    design_id      INTEGER NOT NULL DEFAULT 0,
    time_value     INTEGER NOT NULL DEFAULT 0,
    extra_json     TEXT    NOT NULL DEFAULT '{}',
    updated_at     INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (account_id, inven_index),
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS player_deck (
    account_id       INTEGER NOT NULL,
    deck_kind        TEXT    NOT NULL,
    sequence         INTEGER NOT NULL,
    char_inven_index INTEGER NOT NULL,
    position         TEXT    NOT NULL DEFAULT '0',
    extra_json       TEXT    NOT NULL DEFAULT '{}',
    PRIMARY KEY (account_id, deck_kind, sequence),
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS player_deck_costume_setting (
    account_id       INTEGER NOT NULL,
    char_inven_index INTEGER NOT NULL,
    battle_mode      INTEGER NOT NULL DEFAULT 0,
    monster_id       INTEGER NOT NULL DEFAULT 0,
    payload_json     TEXT    NOT NULL DEFAULT '{}',
    updated_at       INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (account_id, char_inven_index, battle_mode, monster_id),
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS player_preset (
    account_id     INTEGER NOT NULL,
    slot           INTEGER NOT NULL,
    name           TEXT    NOT NULL DEFAULT '',
    resource_id    INTEGER NOT NULL DEFAULT 0,
    resource_color INTEGER NOT NULL DEFAULT 0,
    deck_json      TEXT    NOT NULL DEFAULT '[]',
    extra_json     TEXT    NOT NULL DEFAULT '{}',
    updated_at     INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (account_id, slot),
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);

-- ------------------------------------------------------------------ 卡带、世界、任务与地图
CREATE TABLE IF NOT EXISTS pack_state (
    account_id        INTEGER NOT NULL,
    pack_id           INTEGER NOT NULL,
    is_buy            INTEGER NOT NULL DEFAULT 0,
    clear_quest_count INTEGER NOT NULL DEFAULT 0,
    is_complete       INTEGER NOT NULL DEFAULT 0,
    quest_level       INTEGER NOT NULL DEFAULT 0,
    quest_opt         INTEGER NOT NULL DEFAULT 0,
    sub_quest_count   INTEGER NOT NULL DEFAULT 0,
    active_time       INTEGER NOT NULL DEFAULT 0,
    position_json     TEXT    NOT NULL DEFAULT '',
    position_saved    INTEGER NOT NULL DEFAULT 0,
    extra_pack_json   TEXT    NOT NULL DEFAULT '{}',
    extra_ingame_json TEXT    NOT NULL DEFAULT '{}',
    updated_at        INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (account_id, pack_id),
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS quest (
    account_id INTEGER NOT NULL,
    pack_id    INTEGER NOT NULL,
    quest_id   INTEGER NOT NULL,
    value      INTEGER NOT NULL DEFAULT 0,
    object_ids TEXT    NOT NULL DEFAULT '[]',
    is_cleared INTEGER NOT NULL DEFAULT 0,
    updated_at INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (account_id, pack_id, quest_id),
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS pack_field_object (
    account_id  INTEGER NOT NULL,
    pack_id     INTEGER NOT NULL,
    object_kind TEXT    NOT NULL,
    object_id   INTEGER NOT NULL,
    obtained_at INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (account_id, pack_id, object_kind, object_id),
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS map_active (
    account_id  INTEGER NOT NULL,
    pack_id     INTEGER NOT NULL,
    map_id      INTEGER NOT NULL,
    active_info TEXT    NOT NULL DEFAULT '[]',
    updated_at  INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (account_id, pack_id, map_id),
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);

-- 兼容旧接口表名保留
CREATE TABLE IF NOT EXISTS pack_progress (
    account_id        INTEGER NOT NULL,
    pack_id           INTEGER NOT NULL,
    clear_quest_count INTEGER NOT NULL DEFAULT 0,
    extra_json        TEXT    NOT NULL DEFAULT '{}',
    updated_at        INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (account_id, pack_id),
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);

-- ------------------------------------------------------------------ 邮件、成就任务与战斗
CREATE TABLE IF NOT EXISTS player_mail (
    account_id          INTEGER NOT NULL,
    inven_index         INTEGER NOT NULL,
    mail_type           INTEGER NOT NULL DEFAULT 2,
    mail_id             INTEGER NOT NULL DEFAULT 0,
    sender_text         TEXT    NOT NULL DEFAULT '',
    title_text          TEXT    NOT NULL DEFAULT '',
    message_text        TEXT    NOT NULL DEFAULT '',
    reward_expire_time  TEXT    NOT NULL DEFAULT '0',
    item_types_json     TEXT    NOT NULL DEFAULT '[]',
    item_ids_json       TEXT    NOT NULL DEFAULT '[]',
    item_counts_json    TEXT    NOT NULL DEFAULT '[]',
    is_open             INTEGER NOT NULL DEFAULT 0,
    open_time           INTEGER NOT NULL DEFAULT 0,
    create_time         INTEGER NOT NULL DEFAULT 0,
    history_delete_time TEXT    NOT NULL DEFAULT '0',
    is_cash             INTEGER NOT NULL DEFAULT 0,
    extra_json          TEXT    NOT NULL DEFAULT '{}',
    PRIMARY KEY (account_id, inven_index),
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS player_mission (
    account_id  INTEGER NOT NULL,
    group_id    INTEGER NOT NULL,
    mission_id  INTEGER NOT NULL,
    group_type  INTEGER NOT NULL DEFAULT 0,
    value       INTEGER NOT NULL DEFAULT 0,
    is_complete INTEGER NOT NULL DEFAULT 0,
    extra_json  TEXT    NOT NULL DEFAULT '{}',
    updated_at  INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (account_id, group_id, mission_id),
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS battle_state (
    account_id INTEGER NOT NULL,
    battle_id  INTEGER NOT NULL,
    phase      INTEGER NOT NULL DEFAULT 0,
    payload    TEXT    NOT NULL DEFAULT '{}',
    PRIMARY KEY (account_id, battle_id),
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS player_shop_purchase (
    account_id INTEGER NOT NULL,
    shop_kind  TEXT    NOT NULL, -- 'shop' | 'cash'
    shop_id    INTEGER NOT NULL,
    product_id INTEGER NOT NULL,
    period_key TEXT    NOT NULL,
    buy_count  INTEGER NOT NULL DEFAULT 0,
    updated_at INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (account_id, shop_kind, shop_id, product_id, period_key),
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);

-- 过渡/边缘静态分节兜底（不再存核心实体）
CREATE TABLE IF NOT EXISTS section (
    account_id INTEGER NOT NULL,
    name       TEXT    NOT NULL,
    payload    TEXT    NOT NULL,
    updated_at INTEGER NOT NULL,
    PRIMARY KEY (account_id, name),
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS schema_meta (
    key        TEXT    PRIMARY KEY,
    value      TEXT    NOT NULL,
    updated_at INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_char_acct_cid        ON player_char(account_id, char_id);
CREATE INDEX IF NOT EXISTS idx_costume_acct_cid     ON player_costume(account_id, costume_id);
CREATE INDEX IF NOT EXISTS idx_item_acct_type_id    ON player_item(account_id, item_type, item_id);
CREATE INDEX IF NOT EXISTS idx_equip_acct_use       ON player_equip(account_id, use_char_inven);
CREATE INDEX IF NOT EXISTS idx_mail_acct_open       ON player_mail(account_id, is_open);
CREATE INDEX IF NOT EXISTS idx_mission_acct_gt      ON player_mission(account_id, group_type);
CREATE INDEX IF NOT EXISTS idx_quest_acct_pack      ON quest(account_id, pack_id);
CREATE INDEX IF NOT EXISTS idx_field_obj_acct_pack  ON pack_field_object(account_id, pack_id);
CREATE INDEX IF NOT EXISTS idx_reward_log_acct_kind ON reward_log(account_id, kind);
