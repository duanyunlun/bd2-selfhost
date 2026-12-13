# BD2SelfHost 核心业务数据所有权清单（SSOT 规范）

> 目的：消除 SQLite 正规表、`section` JSON、全局 `player.data`、旧文件与 `.bin` 模板之间的多源漂移。

## 一、权威数据源矩阵

| 业务域 / 实体 | 权威表（SSOT） | 唯一写入领域 | 投影出口 | 过渡/冗余状态处理策略 |
| --- | --- | --- | --- | --- |
| 账号槽位与登录凭证 | `account` + `auth_user` + `account_token_map` | `domain/slots.py`, `domain/auth_accounts.py` | `projectors._user_db_info` | 禁用 `player.account` 跨请求缓存；`users.json` 仅作 HTTP Session 缓存且与槽位同步清理 |
| 个人档案与基础货币 | `account_profile`（Gold/FreeJewelry/Jewelry/Catalyst/Mileage/Exp/ExtraUser） | `domain/account.py`, `domain/economy.py` | `projectors._user_db_info`, `project_user_contents_info` | `slots.py` 按 `starter` 同步初始金钻；`economy.py` 对称扣减同步（阶段 3 完成） |
| 新手引导 | `account_tutorial` | `domain/account.py` | `project_tutorial_info` | — |
| 角色与觉醒 | `player_char` | `domain/roster.py`, `domain/economy.py` | `project_char_info` | 消除 `section("roster:awake")` 双写 |
| 服装与威望设计 | `player_costume` | `domain/roster.py`, `domain/economy.py`, `domain/singleplayer_qol.py` | `project_costume_info` | 移除只读投影写库副作用 |
| 道具与消耗品 | `player_item` | `domain/economy.py` | `project_item_info` | `storage:items` 统一键 `f"{type}:{id}"`；禁模板叠加 |
| 装备 | `player_equip` | `domain/economy.py` | `project_equip_info` | 移除投影器随机词条未持久化行为 |
| 战斗/野外队伍与预设 | `player_deck`, `player_deck_costume_setting`, `player_preset`, `section("guild:raid_presets")` | `domain/roster.py`, `domain/guild.py` | `project_deck_info`, `project_field_deck_info`, `project_preset_info` | 公会讨伐预设已隔离至 `guild:raid_presets`，不再覆盖 PvE 预设（阶段 3 完成） |
| 卡带、任务与探索点 | `pack_state`, `quest`, `pack_field_object`, `map_active` | `domain/world_quest.py` | `project_pack_info`, `project_pack_in_game_info` | `pack_progress` 与 `account.position_json` 标记废弃 |
| 邮件 | `player_mail` | `domain/mail_shop.py` | `project_mail_info`, `project_mail_history_info` | — |
| 任务与周期幂等 | `player_mission`, `reward_log` | `domain/mission_battle.py`, `domain/events_daily.py` | `project_mission_info` | 日常/周常采用周期键 `kind` + 周期刷新清理 |
| 商店限购次数 | `player_shop_purchase`（阶段 3 新增） | `domain/economy.py` | `project_shop_info`, `routes/shop.py` | 消除 `BuyCount: 0` 硬编码 |
| 通行证 | `section("PassInfo")`（过渡，由 `domain/pass_service.py` 独占） | `domain/pass_service.py` | `projectors.project_pass_info` | 彻底移除 `player.data["progress"]["pass_exp"]` |
| 成就 | `section("AchievementInfo")`（由 `domain/mission_battle.py` 独占） | `domain/mission_battle.py` | `projectors.project_achievement_info` | 彻底移除 `player.data["progress"]["achievement_values"]` |
| 好友/助战/公会/PVP/排行 | `friend_relation`, `supporter_slot`, `guild*`, `pvp_*`, `colosseum_*`, `char_vote`, `chat_state` | `domain/social_multiplayer.py`, `domain/guild.py`, `domain/pvp_arena.py` | 各自领域只读查询 | 全部以 `account_id` 为键；克隆禁止复制，重置/删档明确清理或移交 |
| 静态配表 | `analysis/export/**/*.jsonl` | `gamedata`（只读） | — | 禁止运行时写回；`.bin` 模板仅作静态白名单兜底，严禁充当玩家进度源 |
| 统一游戏时钟 | `domain/clock.py`（KST 05:00 = UTC 20:00） | 只读计算模块 | `routes/_time.py` 委托 | 统一每日/每周/每月周期键与下次刷新时间，替代多套冲突时钟 |

## 二、克隆与重置关联表分类规矩

- **核心业务数据（克隆复制 + 重置清空）**：`account_profile`（克隆改写 `OwnerIndex`/`UserId`）、`account_tutorial`、`user_flag`、`reward_log`、`player_item`、`player_equip`、`player_char`、`player_costume`、`player_deck`、`player_deck_costume_setting`、`player_preset`、`player_shop_purchase`、`pack_state`、`quest`、`pack_field_object`、`map_active`、`player_mail`、`player_mission`、`battle_state`、`section`（除玩家社交身份外）。
- **多人社交与竞技状态（禁止克隆 + 重置清空）**：`friend_relation`（双向）、`supporter_slot`、`guild_member`（重置/删档先走 `guild_leave` 处理会长移交/解散）、`guild_join_request`、`guild_supporter`、`guild_raid_play_log`、`pvp_user`、`pvp_history`、`colosseum_user`、`colosseum_history`、`char_vote`、`chat_state`。
- **认证与外部映射（禁止克隆 + 重置保留 + 删档受保护检查）**：`auth_user`、`account_token_map`。
