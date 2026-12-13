# BD2SelfHost 工程治理进度台账（PROGRESS）

> 会话恢复指南：新会话只需阅读本文件与 `AUDIT.md`、`ROADMAP.md`，即可立即掌握当前所处阶段、已完成整改单元、已通过回归与待办事项。

---

## 阶段总览

| 阶段 | 状态 | 开始时间 | 完成时间 | 本阶段测试结果 | 真实文件隔离校验 |
| --- | --- | --- | --- | --- | --- |
| 阶段 0：现状审计与基线 | **DONE** | 2026-12-12 | 2026-12-12 | 只读审计（无写操作） | 零变更 |
| 阶段 0.5：治理文档与隔离底座 | **DONE** | 2026-12-12 | 2026-12-12 | `quick` 3/3 PASS；`verify_architecture`/`verify_persistence`/`verify_admin_all` 全 PASS | 零变更 |
| 阶段 1：数据库、事务与异常体系 | **DONE** | 2026-12-12 | 2026-12-12 | `tx` 16/16 PASS；`quick` 9/9 PASS；`verify_architecture`/`verify_persistence`/`verify_admin_all` 全 PASS | 零变更 |
| 阶段 2：多账号隔离、存档与恢复 | **DONE** | 2026-12-12 | 2026-12-12 | `saves` 10/10、`multiaccount` 3/3、`tx` 16/16、`quick` 9/9 及 3 项既有用例全 PASS | 零变更 |
| 阶段 3：经济、SSOT 与业务闭环 | **DONE** | 2026-12-12 | 2026-12-12 | `economy` 10/10、`multiplayer` 4/4 及全链路脚本全 PASS | 零变更 |
| 阶段 4：客户端与启动器可靠性 | **DONE** | 2026-12-12 | 2026-12-12 | `launcher` 7/7、42 个 `.ps1` PS5.1/BOM 与 C# 编译全 PASS | 零变更 |
| 阶段 5：模块化重构与债务清理 | **DONE** | 2026-12-12 | 2026-12-12 | `arch` 7/7、4 大核心包/前端/启动器拆分与 Admin 45 端点全 PASS | 零变更 |
| 阶段 6：全量失败路径与回归补全 | **DONE** | 2026-12-12 | 2026-12-12 | `saves` 13/13、`multiaccount` 4/4 与 L0–L5 客观盘点通过 | 零变更 |
| 阶段 7：最终验收与报告交付 | **DONE** | 2026-12-12 | 2026-12-12 | `--suite all` 60/60 PASS、`verify_*` 3 项退出 0、PID 28332 未受影响 | 零变更 |

---

## 分阶段执行流水记录

### 阶段 0（已完成）
- **实际完成**：盘点 6 大子系统，定位 72 项具体问题（P0: 19 / P1: 27 / P2: 17 / P3: 9），完成 703 端点 L0–L5 真实统计，锁定运行中 PID `28332` 与实时存档基线指纹。

### 阶段 0.5（已完成）
- **实际完成**：
  - 建立 `docs/engineering/` 下 6 份持久化工程治理文档；
  - 改造 `server/state/store.py`、`server/coverage.py`、`server/config.py`、`server/state/player.py` 支持全环境变量隔离与惰性加载（消除导入期写实库副作用，解决 P0-19）；
  - 新建 `server/tests/fixtures/sandbox.py`、`server/tests/unit/test_isolation_base.py`、`server/tools/run_regression.py`；
  - 修复 `verify_architecture.py`、`verify_persistence.py`、`verify_admin_all.py` 的硬编码路径、裸拷 WAL 及实时状态泄漏漏洞。
- **验证命令与结果**：
  - `run_regression.py --suite quick -v`：PASS=3, FAIL=0, SKIP=0, NOT RUN=0；
  - `verify_architecture.py` / `verify_persistence.py` / `verify_admin_all.py`：全部退出码 0；
  - 真实运行文件指纹（`bd2.sqlite3*` / `users.json` / `coverage.json` / `server.json` / `live_ops.json`）：零变化。
- **下一步**：进入阶段 1（数据库、事务体系与异常分层治理）。

### 阶段 1（已完成）
- **修复问题**：`P0-01`、`P0-02`、`P0-03`、`P0-04`、`P0-05`、`P0-12`、`P0-14`、`P1-20(GachaMultiBuy 异常)`、`P1-21(核心 UoW/请求锁)`、`P1-22`、`P1-23`、`P2-16`、`P3(Recorder.write 加锁)`。
- **实际完成**：
  - **1.1 UoW 与初始化去重**：`store/uow.py` 按 `id(conn)` 追踪事务深度、`tx()` 递增深度并使用递增唯一 `SAVEPOINT`、写事务用 `BEGIN IMMEDIATE`、支持 `readonly` 与 `mark_rollback()`、`commit()` 失败执行补偿回滚；`store/__init__.py` 启用 `_initialized_paths` 去重与 `_db_generation` 跨线程重连机制（`invalidate_db_init()` / `reset_conn_depth()`）。
  - **1.2 消除直接提交绕过**：清理 `multiplayer_repo.py`（30 处）、`auth_repo.py`（14 处）、`store/repo.py`（4 处）、`domain/social_multiplayer.py` 与 `domain/auth_accounts.py` 内直接 `.commit()`/`with conn:`，新增静态防回归测试确保除 `uow.py`/`init`/`baseline` 外零直接提交。
  - **1.3 分层异常、单请求/Batch 事务边界、路由严格解析与 TCP 网关修正**：新增 `errors.py` 分层异常体系；`protocol.py` 新增 `decode_request_strict`/`parse_request_strict` 严格校验密文与 PKCS7/Base64；`routes/_util.py` 与全量 34 个路由模块清理吞 `parse_request` 异常回退 `{}` 缺陷（保留 `LoginUser`/`JoinUser` 单机空体兜底）；`dispatch.py`、`routes/batch.py` 与 `app.py` 统一入口事务拥有者、Batch 子请求独立 `SAVEPOINT` + 非零 `errorType` 回滚、信号优雅停机及 `Recorder` 线程锁；`tcp_gateway.py` 区分 `account_id` 与 `owner_index`、切房防幽灵成员与补全线程锁。
- **验证命令与结果**：
  - `run_regression.py --suite tx -v`：PASS=16, FAIL=0, SKIP=0, NOT RUN=0；
  - `run_regression.py --suite quick -v`：PASS=9, FAIL=0, SKIP=0, NOT RUN=0；
  - `verify_architecture.py` / `verify_persistence.py` / `verify_admin_all.py`：全部 PASS；
  - 真实存档与配置指纹校验：`REAL_FILES_UNCHANGED=OK`。
- **下一步**：进入阶段 2（多账号隔离、存档生命周期原子性与快照恢复一致性）。

### 阶段 2（已完成）
- **修复问题**：`P0-06`、`P0-07`、`P0-08`、`P0-09`、`P0-10`、`P1-21(完全完成)`、`P2-15`。
- **实际完成**：
  - **全局 `player.data` 退役与日志隔离（P0-07）**：清理 `routes/achievement.py`、`routes/passinfo.py`、`routes/schedule.py`、`routes/user.py` 对全局 `player.data` / `player.raw_if_clean` 的跨账号读取与覆写；`state/player.py` `account_id`/`owner_index` 优先取 `RequestContext` 且 `reset_data()` 增加 `is_protected` 保护；`domain/cheats.py` 与 `admin.py` 按 `account_id` 隔离客户端自定义日志。
  - **会话隔离、TTL、登出与并发锁（P0-06, P1-21, P2-15）**：`state/store.py` 升级会话记录支持 `ttl_ms` 过期清理、`revoke_session()` 与 `clear_sessions_for_owners()`；`domain/slots.py` 切槽位仅撤销旧槽位会话；`app.py` 携带无效/过期/已删槽位 `s=` Cookie 访问受保护接口返回 `errorType=2` 绝不回退 Admin 槽位；`protocol.py` `build_envelope` 修复无密钥错误响应加密崩溃；`LogoutUser` 撤销会话、`change_password` 销毁旧 Web 会话；`admin.py` `do_GET` 与 `/auth/*` 全部纳入 `player.lock`。
  - **存档生命周期原子性与 FK 防护（P0-08, P0-09）**：`slots.py` 将 `create_fresh_slot`、`create_peer_account`、`clone_slot` 包入单一 `UnitOfWork`；`account_repo.py` 新增 `clear_multiplayer_data_in_conn` 与 `account_profile.extra_contents.RoomInfo` 克隆重写；`reset_slot` / `delete_slot` / `admin_delete_user` 先优雅离会并全清 12 张联机表且禁止删仍被 `auth_user` 绑定的槽位；`schema_multiplayer.sql` 中 `auth_user.account_id` 外键改为 `ON DELETE RESTRICT`；`tools/new_account.py` 默认尊重 `is_protected=1`（需 `--force`）。
  - **基线快照恢复一致性（P0-10）**：`domain/baseline.py` 预检快照 JSON 与数据库 `PRAGMA integrity_check`，改为先库后配置还原、修复 `auth_web_session` 表名、失败从 `auto_snap` 自动补偿回滚并调用 `invalidate_db_init()` / `clear_sessions()` / `player.load()`；`tools/state_backup.py` 检测本机线上服务进程防止热覆盖，使用临时校验复制后原子替换再清 WAL。
- **验证命令与结果**：
  - `run_regression.py --suite saves -v`：PASS=10, FAIL=0, SKIP=0, NOT RUN=1（`regression/test_v1_migration*` 留待阶段 6）；
  - `run_regression.py --suite multiaccount -v`：PASS=3, FAIL=0, SKIP=0, NOT RUN=0；
  - `run_regression.py --suite tx -v`：PASS=16, FAIL=0, SKIP=0, NOT RUN=0；
  - `run_regression.py --suite quick -v`：PASS=9, FAIL=0, SKIP=0, NOT RUN=0；
  - `verify_architecture.py` / `verify_persistence.py` / `verify_admin_all.py`：全部 PASS；
  - 真实存档与配置指纹校验：`REAL_FILES_UNCHANGED=OK`。
- **下一步**：进入阶段 3（经济系统、SSOT 与核心玩法业务闭环）。

### 阶段 3（已完成）
- **修复问题**：`P0-11`、`P0-13`、`P1-01` ~ `P1-20`。
- **实际完成**：
  - **统一时钟与限购基建**：新增 `domain/clock.py` 统一全服 KST 05:00（UTC 20:00）日/周/月切，收敛 `routes/_time.py`、`events_daily.py`、`mission_battle.py`、`guild.py`；在 `schema_v2.sql` / `account_repo.py` / `economy_repo.py` 新增并级联清理 `player_shop_purchase` 限购持久表。
  - **经济与商店闭环（P0-11, P1-04, P1-06~P1-12）**：`grant_item_admin` 拒绝 `<=0` 并统一走 `grant_rewards`；`consume_currency` 对称同步 `player_item` 与 `account_profile`；`slots.py` `seed_fresh_slot` 按初始发放金额对齐 `account_profile.gold/free_jewelry`；`shop_buy` 服务端按 `ProductTable` 计价并持久化校验 `BuyMaxCount`（`project_shop_info` 真实回读 `BuyCount`）；`cash_shop_buy` 校验商品存在性、购买数量 `(0, 999]`、限购与随机箱（前置校验/预抽）后再扣款，保留 `is_direct_random_box` 作 Type 9 背包道具；`shop_sell` 校验持有槽位与数量；`equip_upgrade`/`equip_smelting` 每次强化包入内层 `UnitOfWork`；统一 `item_storage_update` 键 `f"{t}:{i}"`；`roster.use_costume` 清旧服装 `UseChar=0`；`singleplayer_qol.py` 不再吞 `ValueError` 且修复威望皮肤图鉴 `CostumeDesignId`。
  - **任务、活动与通行证领域化（P1-01, P1-02, P1-05, P1-19）**：`events_daily.ensure_daily_reset` 真实重置日/周常 `player_mission`，`event_exchange_reward` 空池先拒后扣，`event_mission_info` 合并 DB 完成态；`mission_battle.claim_mission_section_reward` 与 `claim_mission` 按 `GroupType`、完成度与周期幂等领奖（`mission_section:{gt}:{pkey}`，修复 `_mission_row_group_type` 将配表省略的 proto3 默认 `GroupType=0` 正确识别为日课）；新增 `domain/pass_service.py` 并瘦身 `routes/passinfo.py`，严格校验 `PassId`、`PassBuyTable`、`PassBuyType` 语义、防重买与 `PassReward` 权限。
  - **SSOT 投影器与道具路由去膨胀（P1-13, P1-14）**：移除 `project_costume_info`、`project_item_info`、`project_deck_info`、`project_pack_info` 写库副作用（登录同步收敛至 `routes/auth.py` `LoginUser`）；`PrestigeSkinInfo` / `MyRoomItemInfo` / `FishingItemInfo` 停止叠加官服模板伪造库存。
  - **公会/PVP/助战与生活钓鱼小游戏闭环（P0-13, P1-15~P1-18, P1-20）**：修复 `domain/guild.py`（补导 `economy_repo`、入盟申请前置校验、跨会防抢、`guild_member_ban`/`role_edit` 严格权限层级、隔离 `guild:raid_presets`）；`pvp_arena.py` `pvp_battle_end` 防重放并同步扣减防守方真实 `vp`；`supporter_borrow` 禁自借；完善 `life_shop_*`、`la_artifact_*`、`fishing_*`、`ib_stage_end`、`side_minigames` 实名、`cafeteria_regular_note_reward`、`char_partner_reward` 与 `myroom_expand`/`share_option`。
- **验证命令与结果**：
  - `run_regression.py --suite economy -v`：PASS=10, FAIL=0, SKIP=0, NOT RUN=0；
  - `run_regression.py --suite multiplayer -v`：PASS=4, FAIL=0, SKIP=0, NOT RUN=0；
  - `run_regression.py --suite tx -v`：PASS=16, FAIL=0, SKIP=0, NOT RUN=0；
  - `run_regression.py --suite saves -v`：PASS=10, FAIL=0, SKIP=0, NOT RUN=1（`regression/test_v1_migration*` 留待阶段 6）；
  - `run_regression.py --suite quick -v`：PASS=9, FAIL=0, SKIP=0, NOT RUN=0；
  - `verify_architecture.py` / `verify_persistence.py` / `verify_admin_all.py`：全部退出码 0；
  - 真实存档与配置指纹校验：`REAL_FILES_UNCHANGED=OK`。
- **下一步**：进入阶段 4（客户端脚本、备份清单与热更新可靠性）。

### 阶段 4（已完成）
- **修复问题**：`P0-15`、`P0-16`、`P0-17`、`P0-18`、`P1-24`、`P1-25`、`P1-26`、`P1-27`、`P3(apply_update server.json 保留)`。
- **实际完成**：
  - **子脚本与完整性隔离（P0-15, P1-24, P1-27）**：`client/env_config.ps1` 新增 `.NET SHA256` 工具函数 `Get-BD2FileSha256`（免疫 `pwsh` 跨调用 `powershell.exe 5.1` 时 `Get-FileHash`/`PSModulePath` 冲突）、支持中英文与 SDDL `(ML;...;LW/ME/HI/SI)` 的 `Resolve-BD2IntegrityFromText`/`Get-BD2IntegrityLabel`、`Invoke-BD2SubScript` 严格传播 `$LASTEXITCODE` 与 `Write-BD2OriginalBackupManifest`；`profile_lib.ps1` 实现 `Begin-ModeSwitch`/`Complete-ModeSwitch` 与 `switch_state.json` 状态机并自动建全 `client\profiles\`；`switch_official.ps1`、`switch_private.ps1`、`apply_private.ps1`、`launch.ps1`、`setup_env.ps1` 全部改用 `$LASTEXITCODE` 硬中止与 `-Wait -PassThru` 提权等待；`deploy_plugins.ps1` 在 `BepInEx` 存在时自动补建 `plugins\`。
  - **备份清单与 `-KeepTrace` 复验（P0-16）**：`restore_original.ps1` 通过 `backup_manifest.json` + `manifest.json` 先验证原版备份文件 SHA-256 与大小，拒绝损坏备份覆盖客户端；捕获并传播隔离/停用失败并在最终复验检查非 `BD2Trace` 插件残留。
  - **热更新原子回滚与安全发包（P0-17, P0-18, P1-25, P1-26, P3）**：`apply_update.ps1` 保留 `server/config/server.json` 与 `server/cert/`、增加可用磁盘空间预检、写入前备份旧文件并在任何覆盖失败时自动补偿回滚，将 `VERSION` 与 `.payload_sha256` 严格放在最后写入；`make_cert.ps1` 改为 `basicConstraints=CA:FALSE` 服务器叶子证书；`build_release.ps1` 禁止将私钥 `server.key`/`server.pem` 打入发行包并补齐 `bepinex-base\BepInEx\plugins`；`BD2SelfHostPackStub.cs` 保留既有 `server.json` 与 `server/cert/`；`BD2Launcher.cs` 强制要求 64 位十六进制 `SHA-256` 校验、为 PowerShell 子进程设置 180 秒超时、用 `Interlocked` 保护 `_refreshInFlight` 并将空闲轮询放缓至 5 秒；`server/server_ctrl.ps1` 新增 `Test-IsWorkspaceServerProc` 按当前工作区限定启停对象，防止误杀其他 Python 服务。
- **验证命令与结果**：
  - `run_regression.py --suite launcher -v`：PASS=7, FAIL=0, SKIP=0, NOT RUN=0（全临时目录/模拟进程，未触碰真实客户端与证书库）；
  - `launcher\build.ps1` 与 `BD2SelfHostPackStub.cs` `csc.exe` 编译：全部成功（`BD2Launcher.exe` 78.5 KB）；
  - 42 个 `.ps1` 脚本 PS 5.1 语法与 UTF-8 BOM 全量检查：42/42 通过；
  - 真实存档与配置指纹校验：`REAL_FILES_UNCHANGED=OK`。
- **下一步**：进入阶段 5（大文件模块化拆分与分层/索引/日志技术债务治理）。

### 阶段 5（已完成）
- **修复问题**：`P2-01(部分)`、`P2-02`、`P2-03`、`P2-04(核实无冗余)`、`P2-05`、`P2-06`、`P2-07`、`P2-08`、`P2-09`、`P2-12`、`P2-13`、`P2-14`、`P3(commonpath / 日志轮转 / version.py 对齐)`。
- **实际完成**：
  - **分层收敛与缓存（P2-02~P2-05）**：`config.py` 新增 `state_mode()` 解除 `world_quest.py -> dispatch` 反向依赖；`roster.py` / `world_quest.py` 改用 `domain.clock.next_daily_ms`；`domain/__init__.py` 改为 PEP 562 `__getattr__` 惰性加载；`packdata.py` 与 `starter.py` 增加表级内存缓存。
  - **Schema 版本与二级索引（P2-12, P2-13）**：`schema_v2.sql` / `schema_multiplayer.sql` / `store/__init__.py` 新增 `schema_meta` 表、`SCHEMA_VERSION = 3` 与 10 处常用查询二级索引。
  - **安全与日志轮转（P2-14, P3）**：`app.py` 静态路径越界检查改用 `os.path.commonpath`，新增 `cdn.log`（10 MB）与 `Recorder`（20 MB）滚动轮转；`version.py` 对齐 `1.1.25`。
  - **四大核心包/前端/启动器拆分（P2-06~P2-09）**：
    - `server/gamedata/` -> `_core.py`, `roster.py`, `items.py`, `world.py`, `social_side.py`, `catalogs.py` + `__init__.py` 门面；
    - `server/domain/economy/` -> `currencies.py`, `rewards.py`, `shop.py`, `equipment.py`, `crafting_storage.py` + `__init__.py` 门面；
    - `server/admin_ui.html` -> 提取原生 `server/admin_assets/admin.css` + `admin.js`，`admin.py` 新增 `GET /admin/assets/*` 与 `commonpath` 校验；
    - `launcher/BD2Launcher.cs` -> 拆分为 `launcher/src/{Models,Backend,HotUpdate,SettingsWindow,MainWindow,Program}.cs`，更新 `launcher/build.ps1` 与 `build_release.ps1`。
- **验证命令与结果**：
  - `run_regression.py --suite arch -v`：PASS=7, FAIL=0, SKIP=0, NOT RUN=0；
  - `run_regression.py --suite launcher -v`：PASS=7, FAIL=0；`quick`：9/9 PASS；`tx`：16/16 PASS；`saves`：10/10 PASS (1 NOT RUN 留待阶段 6)；`economy`：10/10 PASS；`multiplayer`：4/4 PASS；
  - `verify_architecture.py` / `verify_persistence.py` / `verify_admin_all.py`（45 HTTP + 59 路径 + `/admin/assets/*`）：全部退出码 0；
  - `launcher\build.ps1`：6 源码文件编译 `BD2Launcher.exe`（78.5 KB）成功；
  - 真实存档与配置指纹校验：`REAL_FILES_UNCHANGED=OK`。
- **下一步**：进入阶段 6（v1 无损迁移测试、多账号并发压力、L0–L5 真实完成度盘点）与阶段 7（文档全量同步与最终验收）。

### 阶段 6 & 阶段 7（已完成）
- **新增与验证完成**：
  - **v1 无损迁移与线上只读快照兼容性测试（`server/tests/regression/test_v1_migration.py`）**：验证纯 v1 `section` JSON 库无损迁移至 `schema_version=3`、10 处索引建齐、重复 `init_db(force=True)` 幂等，并利用只读 URI + SQLite Online Backup API 对真实 `bd2.sqlite3` 副本做全表一致性检查（`PRAGMA integrity_check == ok`）。
  - **多账号并发压力与锁安全测试（`server/tests/integration/test_multi_account_concurrency.py`）**：4 并发线程对 2 个独立账号交替调用 `UserContentsInfo`、`ShopBuy`、`ShopInfo`、`ItemInfo`，零异常、零 `SQLITE_BUSY`、零 `OwnerIndex` 串号，余额精准扣减（`20000 -> 19500`，`50000 -> 49500`）。
  - **L0–L5 客观完成度盘点（`server/tools/audit_completion.py` + `tests/contracts/test_completion_and_contracts.py`）**：确认 `ROUTES=670`、追踪总端点 `697`、`L5=103`（严格解析 + 领域 + UoW）、`L4=491`、`L3=36`、`L2=6`、`L1=34`、`L0=24`、`L0_TEMPLATE=3`，TCP `CS*Request` `43/80`，11 个刻意未实现端点未伪装注册。
  - **文档全量同步**：同步更新 `docs/ARCHITECTURE.md`、`docs/未实现协议登记册.md`、`docs/engineering/{AUDIT,PROGRESS,TEST_MATRIX,DATA_OWNERSHIP,TRANSACTION_RULES}.md`。
- **终验命令与真实结果**：
  - `run_regression.py --suite all -v`：**PASS=60, FAIL=0, SKIP=0, NOT RUN=0**（耗时 11.94s）；
  - `verify_architecture.py` / `verify_persistence.py` / `verify_admin_all.py`：全部 PASS（退出码 0）；
  - `launcher\build.ps1`：6 源文件编译 `BD2Launcher.exe`（80,384 B）成功；
  - `Get-Process -Id 28332`：线上服务端保持稳定运行（启动时间 `2026/12/12 9:51:01`，未触碰/未重启）；
  - 真实运行文件指纹校验：`REAL_FILES_UNCHANGED=OK`。

### 遗留文件清理（已获确认完成）
- **清理内容**：经用户明确授权，精确清理 `server/state/` 下 50 个历史遗留文件（`_ea4.txt`～`_qd.txt` 46 个、0 字节 `bd2.sqlite` 1 个、`player.json.migrated-20261206-*` 3 个），关闭 `P2-17`。
- **核心留存**：`server/state/` 完整保留 `bd2.sqlite3*`、`users.json`、`coverage.json`、`backups/`、`__pycache__/`、`__init__.py`、`player.py`、`store.py`。
