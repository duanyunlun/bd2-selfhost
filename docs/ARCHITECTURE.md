# BD2 自建服顶层架构设计（v2 演进蓝图）

> 本文档定义 `D:\BD2SelfHost\server` 从“协议路由 + 大 JSON 分节存档”向“模块化、多存档、正规表持久化”的真正单机游戏服务器底子演进的顶层架构。
> 所有重构按阶段平滑推进，每个阶段结束都保持游戏客户端可正常登录游玩、现有存档可无损迁移。

---

## 1. 定位与核心设计原则

1. **纯 Python + SQLite 零重依赖架构**
   - 运行时保持 Python 标准库（`http.server` / `sqlite3` / `threading` / `ssl` / `json`）为主，轻量可控、独立后台进程运行，不为多人高并发引入多余中间件。
2. **显式多存档系统（Multi-Save Slot = `account_id` 隔离）**
   - 底层用多账号模型实现多存档槽位：每个存档拥有独立 `account_id`、独立进度/角色/背包/任务/邮件，互相零污染。
   - **禁止隐式建档**：客户端登录永远接入当前选定槽位；新建/切换/克隆/删除存档只通过 Admin 后台或 CLI 工具显式触发。
3. **单一真相源（SSOT）+ 协议视图投影**
   - 每个核心业务状态只在一个领域模型/正规表中存储，所有需要回传该状态的接口（以及同一字段在不同响应里的多处出现）统一由 Projector 投影生成，杜绝“写了 A 接口忘了 B 接口读回”的同步 bug。
4. **核心实体 SQLite 正规表化**
   - 角色、服装、道具、装备、编队、预设、卡带、任务、探索点、邮件等核心数据从 `section` 大 JSON 拆入正规关系表；边缘只读/未实装接口保留轻量兜底表，后续按需迁移。
5. **核心玩法优先，活动与末期模式后置**
   - 第一优先级跑通：登录建档与引导、个人资料、养成（角色/服装/装备/道具）、编队/预设/野外切换、卡带主线与探索拾取、战斗进出与复活、邮件与基础商店。
   - 活动、通行证、PVP/Rank、抽卡等非核心玩法在底座稳固后再按领域模块逐一接入。

---

## 2. 顶层五层架构与依赖规则

```mermaid
flowchart TD
    Client["BD2 客户端 / Admin 浏览器 / CLI 工具"]
    Gateway["1. Transport & Gateway<br/>(HTTPS · Batch · AES/Protobuf · RequestContext)"]
    Adapters["2. Protocol Adapters & Admin Controllers<br/>(routes/* · admin/*)"]
    Domains["3. Domain Services<br/>(Account · Economy · Roster · WorldQuest · MailShop · Battle)"]
    Projectors["Projectors (SSOT -> Protobuf Response DTO)"]
    Storage["4. Persistence & Unit of Work<br/>(Repositories · Tx/UoW · Migration v1->v2)"]
    GameData["5. Static GameData<br/>(只读游戏表索引 & 约束校验)"]
    DB[("SQLite WAL<br/>bd2.sqlite3")]

    Client --> Gateway
    Gateway --> Adapters
    Client -.->|"/admin REST/HTML"| Adapters
    Adapters --> Domains
    Adapters --> Projectors
    Projectors --> Domains
    Domains --> Storage
    Domains --> GameData
    Storage --> DB
```

### 硬性依赖边界（红线）

- **单向依赖**：`Gateway → Adapters → Domain Services → Storage / GameData`。禁止反向依赖。
- **Routes / Admin 禁止直写存储**：`routes/*` 与 `admin/*` 不允许直接写 SQL、不允许直接修改原始 `dict` 或 JSON；一律构造 `RequestContext` 调用 `Domain Services`（例如后台发邮件/改数值与客户端共用同一套 `Rewards/Roster/Mail` 校验逻辑，杜绝再出现“直写 `Level=100` 超出 `CharLevelTable` 上限导致客户端崩溃”）。
- **禁止 Route 跨模块读内部状态**：需要组合多个模块数据时（如 `FieldDeckInfo` 需要编队槽位 + 角色当前穿戴服装），通过各自 Domain/Repository 的只读接口获取，再由 Projector 组装响应。
- **全局 `player` 单例退场**：请求链路一律传递显式上下文 `ctx: RequestContext`（含 `account_id`、`uow`、`user`、`now_ms`），彻底移除隐式线程全局玩家状态。

---

## 3. 目标模块与目录划分

在现有 `D:\BD2SelfHost\server\` 基础上平滑演进，最终收敛为如下结构：

```text
server/
  app.py                     # 启动入口（TLS/HTTP 服务 + Admin 独立线程 + 信号优雅停机/checkpoint + 日志轮转）
  config.py                  # 配置加载（config/server.json + state_mode()）
  errors.py                  # 分层业务/协议异常体系（触发事务回滚并映射错误信封）
  server_ctrl.ps1            # 独立后台进程控制（WMI 脱离 + 按当前工作区隔离进程）
  dispatch.py                # 统一协议分发（单请求 UnitOfWork 拥有者 + 只读/写区分 + coverage.hit 记录）
  protocol.py                # schema 驱动 Protobuf + AES-256-CBC + 严格请求解密校验
  gamedata/                  # 只读静态配表分模块仓库（_core/roster/items/world/social_side/catalogs）
  domain/                    # 核心业务领域层（PEP 562 惰性加载，唯一业务修改入口）
    slots.py                 # 存档槽位原子生命周期（新建/克隆/重置/保护/切换）
    account.py               # UserInfo、UserContentsInfo、Tutorial、Option
    clock.py                 # 全服统一 KST 05:00（UTC 20:00）日/周/月切时钟
    economy/                 # 拆分为 currencies/rewards/shop/equipment/crafting_storage 5 子模块
    pass_service.py          # 通行证校验/激活/经验/领奖服务
    roster.py                # 角色/服装、等级与上限钳制、突破、Deck/FieldDeck/Preset
    world_quest.py           # 卡带解锁/PackInfo、Quest 状态机、探索拾取/狩猎场
    mail_shop.py             # 邮件投递/历史/领取
    mission_battle.py        # 战斗结算、任务/成就/派遣领奖（按 GroupType 与周期幂等）
  projectors/                # SSOT -> Protobuf Response 只读组装器（无写库副作用）
  store/                     # SQLite WAL 存储（连接池、per-conn UnitOfWork、schema_meta v3、10 处二级索引、v1->v3 迁移）
    __init__.py
    uow.py
    schema_v2.sql
    schema_multiplayer.sql
    migrate_v2.py
    repos/                   # account_repo / auth_repo / economy_repo / roster_repo / world_repo / mail_mission_repo / multiplayer_repo
  routes/                    # 薄适配层（parse_req_strict -> call domain -> reply(projector)；Batch 子请求 SAVEPOINT 隔离）
  admin.py                   # 独立控制台 + /auth/* + /admin/assets/* (commonpath 安全静态服务)
  admin_ui.html              # 精简 HTML 骨架（外链 admin_assets/admin.css & admin.js）
  admin_assets/              # 原生 CSS/JS 前端模块
  tests/                     # 隔离自动化测试分层（unit / integration / regression / contracts / fixtures）
  tools/                     # run_regression.py、audit_completion.py、verify_*、state_backup.py
```

> 注：配套桌面启动器 `launcher/` 采用 `.NET Framework 4.x WPF` 拆分为 `launcher/src/{Models,Backend,HotUpdate,SettingsWindow,MainWindow,Program}.cs`，经 `launcher/build.ps1` 零依赖编译为 `BD2Launcher.exe`；`apply_update.ps1` 支持暂存替换、配置/证书保留与失败回滚。

---

## 4. 多存档系统设计（Multi-Save Slot）

### 4.1 为什么用 `account_id` 统一表示存档槽位
- BD2 协议层一切实体本就围绕账号主键隔离，服务端用同一个 `account` 表表达多个本地存档槽位最为自然，不需要额外的“双套隔离键”。
- **单机约束的精确语义修正**：
  - 旧实现 `repo.create_account()` + `app.py._assert_single_account()` 禁止库里出现超过 1 个账号，目的是防止客户端登录时误生“幽灵新号”。
  - 新架构将这条规则升级为：**禁止客户端协议路径（`LoginUser` / `JoinUser`）自动新建或切换 `account`**；但允许服务端通过显式存档管理接口存在任意多个槽位，每次启动或热切换后只有一个 **当前激活存档（`meta.active_account_id`）**。

### 4.2 槽位模型与隔离字段

在 `account` 表上增加存档元数据字段：

| 字段 | 含义 | 说明 |
|---|---|---|
| `id` | 内部 `account_id` | 全部子表外键 |
| `slot_name` | 存档名称 | 如 `主线主力档`、`卡带测试新档`、`满角色体验档` |
| `slot_tag` | 类型标签 | `main` / `fresh` / `sandbox` / `template_clone` |
| `is_protected` | 保护锁 | 受保护槽位禁止覆盖、重置或一键删除 |
| `owner_index` | 对外 `OwnerIndex` | 可同用本机 `32000001`（或槽位独立），与 Session 绑定 |
| `user_id` / `user_key` | 登录凭证 | 兼容现有客户端配置 |
| `last_play_pack` | 最后所在卡带 | 切档登录直接进对应卡带 |
| `schema_version` | 存档结构版本 | 支持单槽位检验与升级 |

### 4.3 多存档核心操作流

1. **登录路由规则**：客户端调 `LoginUser` / `JoinUser` 时，Gateway 从 `meta.active_account_id` 取当前选定槽位并绑定到新 `session`；如果当前激活槽位是全新号，才允许客户端按引导进入，但**绝不悄悄再造一条新 `account` 记录**。
2. **切档流程**（Admin / CLI）：
   - 选定目标槽位 → 更新 `meta.active_account_id` → 使旧内存 Session 失效（或提示玩家重启/重登客户端拉取整包初始同步）。
3. **测试与开发隔离**：
   - `verify_*.py` 等自动化测试一律使用临时 SQLite 文件（`BD2_STATE_DB=<temp>`），或仅操作显式传入 `temp` 库路径；**绝不覆盖用户活跃存档**（如需验证 `fresh` 建档逻辑，也只在临时 DB 中执行，不再先洗掉正式 `bd2.sqlite3` 再恢复）。
4. **槽位管理能力**：
   - 新建空白槽位（`seed_fresh` 初始化，仅含初始拉德尔 5 人组，无模板残留）
   - 克隆现有槽位（例如先复制一份 `主力档_副本` 再去测试新功能）
   - 导出/导入单槽位 SQLite 或便携快照 JSON（方便分享或回滚）
   - 保护锁 `is_protected` 防止误删/误重置主力档

---

## 5. 核心实体 SQLite 正规表设计（Schema v2）

把所有高频变更、存在跨接口依赖的核心实体从 `section` 大 JSON 拆入正规表。所有外键均带 `ON DELETE CASCADE`，删除或重置单个存档槽位即可干净级联清理。

### 5.1 正规表分组清单

1. **账号与个人设置域（`domain/account.py`）**
   - `account`：槽位元数据、货币摘要（可选或放背包表）、`last_play_pack`、上次登录时间。
   - `account_profile`：`account_id (PK)`, `nickname`, `birthday_month`, `birthday_day`, `portrait_costume_id`, `greeting`, `title_id`, `total_battle_power`, `highest_total_battle_power`, `is_all_private`, `privacy_options_json`, `sort_ids_json`, `master_title_json`。
   - `account_tutorial`：`account_id`, `tutorial_id` (`PK(account_id, tutorial_id)`), `cleared_at`。
   - `user_flag` / `reward_log`：保留既有主键 `(account_id, key)` 与 `(account_id, kind, ref_id)`。

2. **经济、道具与装备域（`domain/economy.py`）**
   - `player_item`：`account_id`, `inven_index` (`PK(account_id, inven_index)`), `item_type`, `item_id`, `count`, `keep_flag`, `expiry_time`, `sort_id`, `updated_at`（含金币 Type 4、钻石 Type 3/2 等货币与普通道具；或拆 `account_wallet` + `player_item` 统一由 `economy` 管理）。
   - `player_equip`：`account_id`, `inven_index` (`PK(account_id, inven_index)`), `equip_id`, `level`, `use_char_inven`, `keep_flag`, `lock_flag`, `main_opt_json`, `sub_opt_json`, `updated_at`。

3. **角色、服装与编队域（`domain/roster.py`）**
   - `player_char`：`account_id`, `inven_index` (`PK(account_id, inven_index)`), `char_id`, `hp`, `level`, `exp`, `use_costume_inven`, `talent_level`, `solidarity_reward`, `connect_potential_costume`, `expiry_time`, `updated_at`。
   - `player_costume`：`account_id`, `inven_index` (`PK(account_id, inven_index)`), `costume_id`, `char_inven_index`, `level`, `use_char_inven`, `design_id`, `potential_json`, `updated_at`。
   - `player_deck`：`account_id`, `deck_kind`（`battle` / `field`）, `sequence`, `char_inven_index`, `position` (`PK(account_id, deck_kind, sequence)`）。
   - `player_deck_costume_setting`：`account_id`, `char_inven_index`, `costume_inven_index`, `setting_json`。
   - `player_preset`：`account_id`, `slot` (`PK(account_id, slot)`), `name`, `resource_id`, `resource_color`, `deck_json`, `updated_at`。
   - `account_field_control`：`account_id (PK)`, `deck_control_type`（`0=FccdBattle` / `1=FccdField` / `2=FccdStory`）。

4. **卡带、地图与任务域（`domain/world_quest.py`）**
   - `pack_progress`：`account_id`, `pack_id` (`PK(account_id, pack_id)`), `clear_quest_count`, `is_buy`, `is_complete`, `quest_level`, `quest_opt`, `sub_quest_count`, `active_time`, `position_json`, `hunting_current_id`, `hunting_highest_id`, `updated_at`。
   - `quest_state`：`account_id`, `pack_id`, `quest_id` (`PK(account_id, pack_id, quest_id)`), `status`（`active` / `cleared`）, `value`, `object_ids_json`, `updated_at`。
   - `pack_field_object`：`account_id`, `pack_id`, `object_kind`（`reward` / `research`）, `object_id` (`PK(account_id, pack_id, object_kind, object_id)`), `obtained_at`。
   - `map_active`：`account_id`, `pack_id`, `map_id` (`PK(account_id, pack_id, map_id)`), `active_info_json`, `updated_at`。
   - `pack_waypoint`：`account_id`, `pack_id`, `waypoint_id` (`PK(account_id, pack_id, waypoint_id)`), `unlocked_at`。

5. **邮件与任务（成就/日常）域（`domain/mail_shop.py` / `domain/mission.py`）**
   - `player_mail`：`account_id`, `inven_index` (`PK(account_id, inven_index)`), `mail_type`, `title`, `message`, `sender`, `attachments_json`, `status`（`unread` / `opened`）, `created_at`, `opened_at`, `expiry_at`。
   - `player_mission`：`account_id`, `group_id`, `mission_id` (`PK(account_id, group_id, mission_id)`), `value`, `is_complete`, `rewarded`, `updated_at`。

6. **战斗域与过渡兜底表**
   - `battle_state`：`account_id`, `battle_id`, `pack_id`, `phase`, `random_seed`, `snapshot_json`, `updated_at`。
   - `legacy_section`（仅过渡期保留）：`account_id`, `name`, `payload`, `updated_at`。专门承载暂未实体化的低频/未实装接口（如活动、Pass、图鉴、烹饪配方），随架构演进逐一清空并最终废弃。

### 5.2 SSOT 与多接口投影关系（消除跨接口不同步）

下面的设计直接根除之前遇到过的典型不同步问题：

| 单一真相源（DB 真相表/字段） | 自动同步投影的所有接口响应 |
|---|---|
| `account_field_control.deck_control_type` | `CharInfoResponse.FieldCharControlDeckType`（由 `SaveFieldCharControlDeckType` 唯一写入） |
| `reward_log (kind='pack_entry', ref_id=pack_id)` | `PackPreviewInfoResponse.IsPackEventReward` 与 `PackInGameInfoResponse.RewardInfoBundle` 共用同一判定 |
| `player_char.use_costume_inven` & `player_costume` | `CharInfoResponse`、`CostumeInfoResponse`、`FieldDeckInfoResponse.CostumeInvenIndex` 统一由此派生 |
| `player_equip.use_char_inven` | `EquipInfoResponse` 与角色穿戴校验共用，禁止出现“装备挂在已删除角色上” |
| `pack_progress` + `quest_state` + `pack_field_object` | `PackInfoResponse`、`QuestMaxClearInfoResponse`、`PackInGameInfoResponse`、`QuestInfoResponse` 同源构建 |
| `account_profile` + `account.user_id` | `LoginUserResponse`、`UserContentsInfoResponse`、`MasterTitleInfoResponse` 同源构建 |

---

## 6. 数据保存、事务与状态同步机制

### 6.1 Unit of Work（UoW）与请求级事务边界

1. **一次请求 = 一个 Unit of Work**：
   - `Gateway` 为每个普通请求开启一个 UoW（对应 `sqlite3` 连接上的一次事务 `with conn:`）。
   - 对于 `BatchRequest`（登录后一次下发 50+ 个子请求或打包写入），**整个 Batch 共享同一个 `RequestContext` 与事务边界**；任一关键写操作失败回滚，不会写出“奖励发了但任务没过”的半截档。
2. **局部写入代替全量 `sections` 覆盖**：
   - Domain Service 修改哪几个实体，就通过对应的 Repo 执行针对性 `INSERT/UPDATE/DELETE`，不再每次把 29 个 JSON 分节整包序列化一遍。
3. **写盘时序与 WAL 安全**：
   - 保持 `PRAGMA journal_mode=WAL` + `synchronous=NORMAL` + `foreign_keys=ON`。
   - 长连接请求与 Admin 修改走同一进程内 SQLite 事务队列（写锁按进程序列化，读操作 WAL 并发无阻塞）；服务优雅退出或切换槽位前触发 `WAL checkpoint`。

### 6.2 客户端-服务端状态同步协议规则

《棕色尘埃 II》客户端缓存模型分两类，后端模块必须严格区分：

| 同步类型 | 触发时机 | 后端响应要求 | 典型接口 |
|---|---|---|---|
| **全量快照同步** | 登录 / 重连进大厅 | 必须与当前持久化状态 100% 一致，不能漏字段或回旧模板 | `LoginUser`、`CharInfo`、`CostumeInfo`、`ItemInfo`、`EquipInfo`、`DeckInfo`、`FieldDeckInfo`、`PresetInfo`、`PackInfo`、`TutorialInfo`、`UserContentsInfo`、`MailInfo`、`MissionInfo` |
| **增量结果同步** | 操作当场返回 | 写接口响应里必须带回变更增量包，客户端才能不重启即刻刷新内存 | `QuestClear`、`MailOpen`（带 `CharDBInfo`/`CostumeDBInfo`/`ItemAutoUpgradeInfo`）、`BattleEnd`、`PackInGameInfo`（首次 150 钻）、`UserPortraitChange`、`UserNicknameChange`、`SaveTotalBattlePower` |
| **幂等保护** | 重复请求/断线重放 | 依赖 `reward_log` 或业务唯一键；如客户端重启后再发旧序号或重复 `MailOpen`/`PackInGameInfo`/`TutorialClear`，服务端返回一致且安全的幂等响应，绝不二次发奖 | `PackInGameInfo`、`QuestClear`、`MailOpen`、`TutorialClear` |

### 6.3 v1（`section` JSON）→ v2（正规表）无损迁移方案

1. **自动备份 + 幂等迁移器（`storage/migrate_v1_to_v2.py`）**：
   - 检测到 `account.schema_version == 1` 时，自动调用备份机制保留原始快照到 `backups/state/`。
   - 在单个事务内解析该 `account` 的 v1 `section` / `progress` / `quest` / `reward_log`，逐领域写入 v2 正规表，并在迁移前按 `GameData` 执行数据洗白/修正（例如越界角色等级钳制、悬空 `UseCostume` 指针修复、跨包任务污染隔离）。
2. **迁移对账校验（Parity Check）**：
   - 迁移完成后立即对比迁移前后的关键不变量：角色数、服装数、装备数、道具与货币总额、`reward_log` 条数、各卡带已完成任务数、引导列表；任一项不等则整事务回滚并报错退出，**绝不吞数据**。
3. **双写/影子读过渡（按 Phase 推进）**：
   - 每个领域重构时，先切到“写正规表 + Projector 读正规表”，保留回归脚本对比新旧输出差异，确认无误后再从 `legacy_section` 摘除对应分节。

---

## 7. 静态游戏数据层（`gamedata/`）

将分散在 `rewards.py`、`starter.py`、`packdata.py` 中的查表逻辑收拢到统一只读仓库 `gamedata/`：

- **启动时加载与索引**：启动一次读取常用解包表（`CharTable`、`CostumeTable`、`ItemTable`、`EquipTable`、`CharLevelTable`、`QuestTable`、`PackTable`、`MonsterTable`、`NameTextTable` 等），建立内存只读字典与索引。
- **不变量查询接口**：提供 `max_level_for_char(char_id)`、`char_row(char_id)`、`costume_row(costume_id)`、`pack_quests(pack_id)`、`quest_rewards(pack_id, quest_id)` 等，确保任何域逻辑（发奖、升级、任务、战斗、Admin）都受统一数值规则约束。
- **启动自检（Fail-Fast）**：启动阶段即运行 `starter` 校验与关键表完整性检查，缺表或外键不匹配立即报警。

---

## 8. 核心玩法优先路线图（分阶段重构）

> 每一阶段都是可独立编译/启动/进游戏实机验证的闭环；做完一阶段、跑通全量测试与实机后再进入下一阶段。

### Phase 1：底座基础设施 + 多存档槽位（不改业务表现）
- **目标**：建立 `RequestContext`、`UnitOfWork`、`gamedata` 统一只读层；取消“仅允许 1 个账号”的硬限制，落地显式多存档槽位管理（`meta.active_account_id` + 保护锁 + 客户端登录不自动建档）。
- **验证门禁**：Admin 可切换/新建/克隆存档；现有主力档无损进入；测试脚本全部跑在临时/独立库，绝不覆盖主力档。

### Phase 2：账号引导 & 经济背包 & 角色养成与编队正规化
- **目标**：迁移最核心、最容易产生同步问题的三大域：`account/profile/tutorial`、`economy (item/equip/rewards)`、`roster (char/costume/deck/fielddeck/preset/control_type)` 到正规表与 Projector。
- **验证门禁**：角色升级/突破/潜能、服装切换与野外同步、装备穿戴与上锁、编队与预设保存、个人资料与引导持久化全部在正规表与客户端实机闭环。

### Phase 3：卡带世界、主线任务与探索正规化
- **目标**：将 `world_quest`（卡带解锁/购买、场景位置、主线任务链、探索拾取与调查点、路标传送、`ActiveMap`、狩猎场基础）迁出 `PackStates` 大 JSON，实现 `Pack`/`Quest`/`Map` 全同源投影。
- **验证门禁**：多卡带切换、新卡带出生点、任务接取/推进/领奖/防重领、Loading 首进提示、路标与拾取物重启不丢失。

### Phase 4：战斗、恢复与邮件/商店玩法闭环
- **目标**：完善 `battle` 域（入场上下文与随机种子持久化、战后结算扣血/掉血与复活、`BattleRetry` 等边界）；完善 `mail_shop` 域（通用商店购买与刷新、Admin 邮件工具统一走 Domain Service）。
- **验证门禁**：完整游玩卡带推进、遇敌战斗、战后残血与复活恢复、商店买道具、邮件发角色/装备/突破道具全流程稳定。

### Phase 5：非核心与后续玩法扩展（底座稳固后）
- 底座与核心循环稳定后，再按同样方式接入独立域模块：抽卡模拟（卡池与保底）、通行证与长期任务、活动剧情与活动战斗、图鉴收集度、魔兽/恶魔城等终局玩法；并最终清理废弃 `legacy_section`。
