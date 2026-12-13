-- BD2 自建服联机/多账号/社交/公会/PVP 扩展表结构（幂等追加，不破坏现有单机存档数据）

CREATE TABLE IF NOT EXISTS account_token_map (
    access_token TEXT PRIMARY KEY,
    account_id   INTEGER NOT NULL,
    created_at   INTEGER NOT NULL,
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_account_token_aid ON account_token_map(account_id);

-- ------------------------------------------------------------------ 好友与助战
CREATE TABLE IF NOT EXISTS friend_relation (
    owner_account_id  INTEGER NOT NULL,
    target_account_id INTEGER NOT NULL,
    status            TEXT    NOT NULL, -- 'pending' | 'accepted' | 'refused'
    created_at        INTEGER NOT NULL,
    updated_at        INTEGER NOT NULL,
    PRIMARY KEY (owner_account_id, target_account_id),
    FOREIGN KEY (owner_account_id) REFERENCES account(id) ON DELETE CASCADE,
    FOREIGN KEY (target_account_id) REFERENCES account(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS supporter_slot (
    account_id          INTEGER NOT NULL,
    slot_index          INTEGER NOT NULL,
    char_inven_index    INTEGER NOT NULL,
    costume_inven_index INTEGER NOT NULL,
    power               INTEGER NOT NULL DEFAULT 0,
    usage_count         INTEGER NOT NULL DEFAULT 0,
    reward_count        INTEGER NOT NULL DEFAULT 0,
    updated_at          INTEGER NOT NULL,
    PRIMARY KEY (account_id, slot_index),
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);

-- ------------------------------------------------------------------ 公会与公会讨伐
CREATE TABLE IF NOT EXISTS guild (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    name              TEXT    UNIQUE NOT NULL,
    icon              INTEGER NOT NULL DEFAULT 1,
    icon_color        TEXT    NOT NULL DEFAULT '#FFFFFF',
    message           TEXT    NOT NULL DEFAULT '',
    notice            TEXT    NOT NULL DEFAULT '',
    join_type         INTEGER NOT NULL DEFAULT 0,
    leader_account_id INTEGER NOT NULL,
    level             INTEGER NOT NULL DEFAULT 1,
    exp               INTEGER NOT NULL DEFAULT 0,
    delete_time       INTEGER NOT NULL DEFAULT 0,
    extra_json        TEXT    NOT NULL DEFAULT '{}',
    created_at        INTEGER NOT NULL,
    updated_at        INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS guild_member (
    guild_id        INTEGER NOT NULL,
    account_id      INTEGER UNIQUE NOT NULL,
    role            INTEGER NOT NULL DEFAULT 1, -- 3=Leader, 2=SubLeader, 1=Member
    attendance_date TEXT    NOT NULL DEFAULT '',
    raid_score      INTEGER NOT NULL DEFAULT 0,
    action_time     INTEGER NOT NULL DEFAULT 0,
    joined_at       INTEGER NOT NULL,
    PRIMARY KEY (guild_id, account_id),
    FOREIGN KEY (guild_id) REFERENCES guild(id) ON DELETE CASCADE,
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS guild_join_request (
    guild_id   INTEGER NOT NULL,
    account_id INTEGER NOT NULL,
    created_at INTEGER NOT NULL,
    PRIMARY KEY (guild_id, account_id),
    FOREIGN KEY (guild_id) REFERENCES guild(id) ON DELETE CASCADE,
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS guild_supporter (
    guild_id            INTEGER NOT NULL,
    account_id          INTEGER NOT NULL,
    slot_index          INTEGER NOT NULL,
    char_inven_index    INTEGER NOT NULL,
    costume_inven_index INTEGER NOT NULL,
    power               INTEGER NOT NULL DEFAULT 0,
    battle_use_count    INTEGER NOT NULL DEFAULT 0,
    updated_at          INTEGER NOT NULL,
    PRIMARY KEY (guild_id, account_id, slot_index),
    FOREIGN KEY (guild_id) REFERENCES guild(id) ON DELETE CASCADE,
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS guild_raid_state (
    guild_id    INTEGER NOT NULL,
    season      INTEGER NOT NULL,
    boss_level  INTEGER NOT NULL DEFAULT 1,
    boss_hp     INTEGER NOT NULL DEFAULT 1000000,
    boss_max_hp INTEGER NOT NULL DEFAULT 1000000,
    total_score INTEGER NOT NULL DEFAULT 0,
    extra_json  TEXT    NOT NULL DEFAULT '{}',
    PRIMARY KEY (guild_id, season),
    FOREIGN KEY (guild_id) REFERENCES guild(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS guild_raid_play_log (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id     INTEGER NOT NULL,
    season       INTEGER NOT NULL,
    account_id   INTEGER NOT NULL,
    boss_level   INTEGER NOT NULL DEFAULT 1,
    score        INTEGER NOT NULL DEFAULT 0,
    is_practice  INTEGER NOT NULL DEFAULT 0,
    payload_json TEXT    NOT NULL DEFAULT '{}',
    created_at   INTEGER NOT NULL,
    FOREIGN KEY (guild_id) REFERENCES guild(id) ON DELETE CASCADE,
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);

-- ------------------------------------------------------------------ 镜中之战 (PvP) 与黄金竞技场 (Colosseum)
CREATE TABLE IF NOT EXISTS pvp_user (
    account_id            INTEGER PRIMARY KEY,
    vp                    INTEGER NOT NULL DEFAULT 1000,
    best_vp               INTEGER NOT NULL DEFAULT 1000,
    win_count             INTEGER NOT NULL DEFAULT 0,
    lose_count            INTEGER NOT NULL DEFAULT 0,
    streak                INTEGER NOT NULL DEFAULT 0,
    season                INTEGER NOT NULL DEFAULT 1,
    attack_deck_json      TEXT    NOT NULL DEFAULT '[]',
    defense_deck_json     TEXT    NOT NULL DEFAULT '[]',
    presets_json          TEXT    NOT NULL DEFAULT '[]',
    once_rewards_json     TEXT    NOT NULL DEFAULT '[]',
    season_reward_claimed INTEGER NOT NULL DEFAULT 0,
    last_match_json       TEXT    NOT NULL DEFAULT '{}',
    updated_at            INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS pvp_history (
    battle_index      INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id        INTEGER NOT NULL,
    enemy_owner_index INTEGER NOT NULL,
    enemy_user_id     TEXT    NOT NULL DEFAULT '',
    is_attack         INTEGER NOT NULL DEFAULT 1,
    battle_result     INTEGER NOT NULL DEFAULT 1,
    change_vp         INTEGER NOT NULL DEFAULT 0,
    battle_seed       INTEGER NOT NULL DEFAULT 1,
    blue_deck_json    TEXT    NOT NULL DEFAULT '{}',
    red_deck_json     TEXT    NOT NULL DEFAULT '{}',
    payload_json      TEXT    NOT NULL DEFAULT '{}',
    created_at        INTEGER NOT NULL,
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS colosseum_user (
    account_id            INTEGER PRIMARY KEY,
    vp                    INTEGER NOT NULL DEFAULT 1000,
    best_vp               INTEGER NOT NULL DEFAULT 1000,
    win_count             INTEGER NOT NULL DEFAULT 0,
    lose_count            INTEGER NOT NULL DEFAULT 0,
    streak                INTEGER NOT NULL DEFAULT 0,
    ap                    INTEGER NOT NULL DEFAULT 10,
    max_ap                INTEGER NOT NULL DEFAULT 10,
    reload_count          INTEGER NOT NULL DEFAULT 0,
    reset_count           INTEGER NOT NULL DEFAULT 0,
    bless_json            TEXT    NOT NULL DEFAULT '[]',
    presets_json          TEXT    NOT NULL DEFAULT '[]',
    promo_rewards_json    TEXT    NOT NULL DEFAULT '[]',
    season_reward_claimed INTEGER NOT NULL DEFAULT 0,
    last_match_json       TEXT    NOT NULL DEFAULT '{}',
    updated_at            INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS colosseum_history (
    battle_index      INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id        INTEGER NOT NULL,
    enemy_owner_index INTEGER NOT NULL,
    enemy_user_id     TEXT    NOT NULL DEFAULT '',
    battle_result     INTEGER NOT NULL DEFAULT 1,
    change_vp         INTEGER NOT NULL DEFAULT 0,
    battle_seed       INTEGER NOT NULL DEFAULT 1,
    payload_json      TEXT    NOT NULL DEFAULT '{}',
    created_at        INTEGER NOT NULL,
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);

-- ------------------------------------------------------------------ 投票、聊天与消息日志
CREATE TABLE IF NOT EXISTS char_vote (
    account_id  INTEGER NOT NULL,
    season      INTEGER NOT NULL,
    char_id     INTEGER NOT NULL,
    votes       INTEGER NOT NULL DEFAULT 0,
    is_favorite INTEGER NOT NULL DEFAULT 0,
    updated_at  INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (account_id, season, char_id),
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS chat_state (
    account_id     INTEGER PRIMARY KEY,
    auto_translate INTEGER NOT NULL DEFAULT 0,
    global_chat    INTEGER NOT NULL DEFAULT 1,
    visual_flag    INTEGER NOT NULL DEFAULT 1,
    blocks_json    TEXT    NOT NULL DEFAULT '[]',
    reports_json   TEXT    NOT NULL DEFAULT '[]',
    updated_at     INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS chat_message_log (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    channel_type        INTEGER NOT NULL DEFAULT 0, -- 0=world/global, 1=guild, 2=room
    channel_key         TEXT    NOT NULL DEFAULT 'global',
    owner_index         INTEGER NOT NULL,
    user_id             TEXT    NOT NULL DEFAULT '',
    portrait_costume_id INTEGER NOT NULL DEFAULT 0,
    title_id            INTEGER NOT NULL DEFAULT 0,
    message             TEXT    NOT NULL DEFAULT '',
    extra_json          TEXT    NOT NULL DEFAULT '{}',
    created_at          INTEGER NOT NULL
);

-- ------------------------------------------------------------------ 统一认证与角色权限（Admin / 注册玩家）
CREATE TABLE IF NOT EXISTS auth_user (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT    NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT    NOT NULL,
    role          TEXT    NOT NULL DEFAULT 'player', -- 'admin' | 'player'
    account_id    INTEGER NOT NULL,
    game_token    TEXT    NOT NULL UNIQUE,
    display_name  TEXT    NOT NULL DEFAULT '',
    created_at    INTEGER NOT NULL,
    last_login    INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS auth_web_session (
    session_id TEXT    PRIMARY KEY,
    user_id    INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    created_at INTEGER NOT NULL,
    FOREIGN KEY (user_id) REFERENCES auth_user(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS auth_login_ticket (
    state      TEXT    PRIMARY KEY,
    user_id    INTEGER NOT NULL DEFAULT 0,
    game_token TEXT    NOT NULL DEFAULT '',
    username   TEXT    NOT NULL DEFAULT '',
    role       TEXT    NOT NULL DEFAULT 'player',
    status     TEXT    NOT NULL DEFAULT 'pending', -- 'pending' | 'approved' | 'consumed'
    expires_at INTEGER NOT NULL,
    created_at INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_guild_member_guild ON guild_member(guild_id);
