-- BD2 自建服 SQLite schema（v1）
-- 说明：账号级实体用正規表；大型嵌套结构（角色/服装/道具/装备/牌组等）
-- 先以 JSON 分节存放（section 表），需要拆表时再按 schema_version 迁移。

PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS account (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_index    INTEGER UNIQUE NOT NULL,
    user_id        TEXT NOT NULL,
    user_key       TEXT NOT NULL,
    created_at     INTEGER NOT NULL,
    last_login     INTEGER NOT NULL DEFAULT 0,
    last_play_pack INTEGER NOT NULL DEFAULT 21,
    position_json  TEXT NOT NULL DEFAULT '',
    schema_version INTEGER NOT NULL DEFAULT 1
);

-- 一次性/进度标记：first_dimension_reward / prolog_played / tutorial_clear ...
CREATE TABLE IF NOT EXISTS user_flag (
    account_id INTEGER NOT NULL,
    key        TEXT    NOT NULL,
    value      TEXT    NOT NULL,
    updated_at INTEGER NOT NULL,
    PRIMARY KEY (account_id, key)
);

-- 发放幂等表：同一 (kind, ref_id) 只发一次
CREATE TABLE IF NOT EXISTS reward_log (
    account_id INTEGER NOT NULL,
    kind       TEXT    NOT NULL,
    ref_id     INTEGER NOT NULL,
    granted_at INTEGER NOT NULL,
    PRIMARY KEY (account_id, kind, ref_id)
);

-- 分节 JSON（characters/costumes/items/equips/decks/gacha/mails/...）
CREATE TABLE IF NOT EXISTS section (
    account_id INTEGER NOT NULL,
    name       TEXT    NOT NULL,
    payload    TEXT    NOT NULL,
    updated_at INTEGER NOT NULL,
    PRIMARY KEY (account_id, name)
);

-- 任务进度（当前包激活/已清任务）
CREATE TABLE IF NOT EXISTS quest (
    account_id  INTEGER NOT NULL,
    pack_id     INTEGER NOT NULL,
    quest_id    INTEGER NOT NULL,
    value       INTEGER NOT NULL DEFAULT 0,
    object_ids  TEXT    NOT NULL DEFAULT '[]',
    is_cleared  INTEGER NOT NULL DEFAULT 0,
    updated_at  INTEGER NOT NULL,
    PRIMARY KEY (account_id, pack_id, quest_id)
);

-- 卡带进度
CREATE TABLE IF NOT EXISTS pack_progress (
    account_id        INTEGER NOT NULL,
    pack_id           INTEGER NOT NULL,
    clear_quest_count INTEGER NOT NULL DEFAULT 0,
    extra_json        TEXT    NOT NULL DEFAULT '{}',
    updated_at        INTEGER NOT NULL,
    PRIMARY KEY (account_id, pack_id)
);

-- 地图激活状态（客户端 ActiveMap 上报）
CREATE TABLE IF NOT EXISTS map_active (
    account_id  INTEGER NOT NULL,
    pack_id     INTEGER NOT NULL,
    map_id      INTEGER NOT NULL,
    active_info TEXT    NOT NULL,
    updated_at  INTEGER NOT NULL,
    PRIMARY KEY (account_id, pack_id, map_id)
);

-- 战斗状态（S3 用）
CREATE TABLE IF NOT EXISTS battle_state (
    account_id INTEGER NOT NULL,
    battle_id  INTEGER NOT NULL,
    phase      INTEGER NOT NULL DEFAULT 0,
    payload    TEXT    NOT NULL DEFAULT '{}',
    PRIMARY KEY (account_id, battle_id)
);
