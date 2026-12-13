# BD2SelfHost 工程质量审计基线报告（Phase 0）

> 审计基准：`v1.1.25`（HEAD `eb52e57`），只读源码核查于 `D:\BD2SelfHost`。
> 实时存档基线：运行中服务端 PID `28332`（`443/8899/9900`），`bd2.sqlite3`（1.46 MB）+ `bd2.sqlite3-wal`（1.41 MB）。

---

## 一、审计统计总览

| 严重程度 | 数量 | 核心领域分布 |
| --- | ---: | --- |
| **P0（严重）** | **19** | 事务边界与直接提交（5）、多账号与全局状态（5）、经济与联机崩溃/劫持（3）、路由异常解析（1）、客户端/备份/热更/证书安全（4）、测试隔离（1） |
| **P1（高）** | **27** | 任务与周期刷新（3）、商店与通行证（4）、资产双写与 SSOT（7）、生活/钓鱼/小游戏/PVP 玩法闭环（6）、并发/网关/启动器稳定性（7） |
| **P2（中）** | **17** | 分层越界与循环依赖（5）、大文件模块化拆分（6）、DB 索引/N+1/日志轮转/过期会话/覆盖率失真（6） |
| **P3（低）** | **9** | 静态路径校验、日志锁、明文记密、硬编码路径、版本号兜底、UI 细节等 |
| **合计** | **72** | — |

### 协议与玩法真实完成度基线（L0–L5）

- HTTP Schema 总端点：`699`（客户端实际引用 `661`，`dead_unused` `38`）
- `ROUTES` 已注册路由：`670`（含 4 个扩展别名）
- 未注册端点：`33`（3 个 `.bin` 模板回退 + 30 个契约空结构回退）
- L0–L5 真实分类（总计 `703` = `699 + 4`）：
  - **L0**（未注册契约空壳）：`30`（含 8 个客户端有引用 + 22 个死接口）
  - **L0→L2**（未注册 `.bin` 模板）：`3`（`CashBonusInfo`、`CashShopPurchaseCountInfo`、`LoginEvent`）
  - **L1**（已注册纯空桩/恒常无副作用）：`33`
  - **L2**（已注册模板/静态表/配置）：`17`
  - **L3**（动态读取当前数据库状态）：`204`
  - **L4**（动态写入持久化，但缺成本/校验/幂等/规则闭环）：`339`
  - **L5**（完整业务规则 + UoW 事务 + 校验/扣费/幂等/异常处理）：`77`（`11.5%`）
- TCP/UDP 实时协议（`tcp_schema.json`）：`217` 已映射消息（`79` `CS*Request` 中 `43` 个实装、`36` 个空 ACK 兜底）。

---

## 二、P0 问题清单（19 项）

| 编号 | 分类 | 涉及文件与位置 | 现有行为与根因 | 阶段 | 状态 |
| --- | --- | --- | --- | --- | --- |
| P0-01 | 事务 | `server/app.py:144,162-168`; `context.py:44-53`; `dispatch.py:189-200` | `req_ctx.uow` 创建后从未进入；`dispatch.handle` 捕获全部异常，复合写无外层原子保护 | 1 | **已修复（阶段 1.3）** |
| P0-02 | 事务 | `server/routes/batch.py:40-81` | Batch 无子请求 `SAVEPOINT`、内层吞异常、提交后才检 `errorType` | 1 | **已修复（阶段 1.3）** |
| P0-03 | 事务 | `multiplayer_repo.py`(30); `auth_repo.py`(14); `social_multiplayer.py:175`; `store/__init__.py:77,94,111`; `store/repo.py`(4); `auth_accounts.py`(3) | 58 处直接 `conn.commit()`/`with conn:`/`executescript()` 绕过 UoW；在 Batch/嵌套 UoW 中销毁 savepoint 触发 `no such savepoint` 崩溃 | 1 | **已修复（阶段 1.2）** |
| P0-04 | 事务 | `server/store/uow.py:20-101`; `store/__init__.py:36-61` | `_tls.depth` 未按连接隔离、`tx()` 不递增深度、`commit()` 失败留僵尸事务、吞回滚异常 | 1 | **已修复（阶段 1.1）** |
| P0-05 | 初始化 | `server/store/__init__.py:23,64-96`; `slots.py:74`; `auth_accounts.py:74` | `_initialized_paths` 只写不读，高频热路径反复跑 `executescript()` 隐式提交在途事务 | 1 | **已修复（阶段 1.1）** |
| P0-06 | 多账号 | `server/domain/slots.py:372,385-387`; `app.py:132-148`; `state/store.py:117-122` | Admin 切槽位调用 `clear_sessions()` 踢掉所有玩家，且无效/已删会话静默回退到 Admin 槽位 | 2 | **已修复（阶段 2）** |
| P0-07 | 多账号 | `server/state/player.py:66-126,179-206,238`; `routes/achievement.py:23`; `passinfo.py:33`; `schedule.py:123`; `user.py:92` | 导入期写实库；全局 `player.data` 与 `RequestContext.account_id` 串号，`save()` 可跨账号污染 | 2 | **已修复（阶段 2）** |
| P0-08 | 存档 | `server/domain/slots.py:84-94,290-301,321-332,345-357`; `account_repo.py:214-226` | 建档/克隆先提交 `account` 再初始化，失败留空壳坏档；重置漏清 12 张联机表 | 2 | **已修复（阶段 2）** |
| P0-09 | 存档 | `schema_multiplayer.sql:45,231`; `slots.py:424-437`; `tools/new_account.py:36-40` | `auth_user.account_id` CASCADE 误删注册用户；删公会会长留僵尸公会；`new_account.py` 绕过 `is_protected` | 2 | **已修复（阶段 2）** |
| P0-10 | 恢复 | `domain/baseline.py:270-306`; `tools/state_backup.py:236-243` | 还原会话查不存在表 `auth_session`；先改配置后还库无回滚；未清多线程连接与 `users.json`；CLI 还原不检进程且先删 WAL | 2 | **已修复（阶段 2）** |
| P0-11 | 经济 | `domain/economy.py:1010-1025,1292-1303,1363-1375` | `cash_shop_buy` 先扣款后开箱、空箱提交扣款；`equip_upgrade`/`equip_smelting` 第 2 材料不足吞掉第 1 材料 | 3 | **已修复（阶段 3）** |
| P0-12 | 网关 | `server/tcp_gateway.py:381,389-395,429,548,639,670` | 将 `owner_index` 当 `account_id` 传入 DB，致公会聊天失效、`CSChatSettingUpdateRequest` 外键崩溃断线 | 1 | **已修复（阶段 1.3）** |
| P0-13 | 联机 | `server/domain/guild.py:14,257-264,292-316,630` | `guild_raid_preset_use` 必崩 `NameError`；`guild_accept` 跨会抢人；副会长踢会长/会长转非成员致公会锁死 | 3 | **已修复（阶段 3）** |
| P0-14 | 异常 | `server/routes/*.py`（134 处 `except Exception` / 435 调用点） | 25+ 写接口吞 `parse_request` 失败成 `{}` 后仍落库（清空编队/签名，或白送胜利/钻石/金币/`PassId=0`） | 1 | **已修复（阶段 1.3）** |
| P0-15 | 客户端 | `switch_official.ps1`; `switch_private.ps1`; `apply_private.ps1`; `setup_env.ps1`; `launch.ps1`; `profile_lib.ps1` | 子进程漏检 `$LASTEXITCODE`、提权不等待、PS 5.1 `Get-FileHash`/`PSModulePath` 冲突、失败仍写 `mode.txt` | 4 | **已修复（阶段 4）** |
| P0-16 | 备份 | `client/restore_original.ps1`; `apply_private.ps1`; `env_config.ps1` | 备份以自身当前哈希自证完整性；`-KeepTrace` 停用插件失败漏复验；未写独立 `backup_manifest.json` | 4 | **已修复（阶段 4）** |
| P0-17 | 热更新 | `apply_update.ps1`; `BD2Launcher.cs`; `BD2SelfHostPackStub.cs`; `build_release.ps1` | 无暂存/回滚且先覆写 `VERSION` 致混合态死锁；空 SHA-256 静默放行；缺 `BepInEx\plugins` 目录 | 4 | **已修复（阶段 4）** |
| P0-18 | 安全 | `make_cert.ps1`; `build_release.ps1`; `setup_env.ps1` | 公开 Release 分发 `CA:TRUE` 根证书私钥并安装至用户 `LocalMachine\Root` | 4 | **已修复（阶段 4）** |
| P0-19 | 测试 | `server/tools/verify_*.py`; `state/store.py`; `coverage.py`; `config.py`; `state/player.py` | 测试裸拷 WAL 丢数据、覆写真实 `server.json`/`users.json`/`coverage.json`，导入即连实库 | 0.5 | **已修复（阶段 0.5）** |

---

## 三、P1 / P2 / P3 问题索引摘要

### P1（27 项）
- **P1-01**：`claim_mission_section_reward` 忽略 `group_type`、忽略活跃度 `SectionValue`、`grant_once` 永久锁死周期奖励（`mission_battle.py:187-205`）→ **已修复（阶段 3）**
- **P1-02**：日常/周常 `claim_mission` 缺条件校验、`grant_once` 永久锁死、`ensure_daily_reset` 不重置 `player_mission`、`EventMissionInfo` 不合并 DB 完成态；成就/用户等级缺进度校验 → **已修复（阶段 3）**
- **P1-03**：全项目存在 5 套冲突日切时钟（UTC 20:00 / UTC+8 / UTC 00:00 / localtime / 滑动 24h）→ **已修复（阶段 3，`domain/clock.py` 统一 KST 05:00）**
- **P1-04**：村镇/点数/活动商店无 `BuyCount` 持久化与限购校验（`ShopInfo` 恒 `0`，`CashShopInfo` 恒 `[]`）→ **已修复（阶段 3，`player_shop_purchase`）**
- **P1-05**：`PassBuy` 缺配置仍激活高级、`PassBuyType` 语义反转、无防重买、吞 `ValueError` 未处理、`PassReward` 不校高级与等级（`routes/passinfo.py`, `mission_battle.py:269`）→ **已修复（阶段 3，`domain/pass_service.py`）**
- **P1-06**：`shop_sell` 不校验 `InvenIndex`/库存可空卖无限刷金（`economy.py:1040-1057`）；`shop_buy` 信任客户端 `Rate` → **已修复（阶段 3）**
- **P1-07**：`cash_shop_buy` 缺失商品静默跳过、负/0 数量强转 1、无上限、`DirectRandomBox` 被按 index 0 强开（`economy.py:1009-1020`）→ **已修复（阶段 3）**
- **P1-08**：`grant_item_admin` 跳过统一管线致 Jewelry(2)/Mileage(20) 写入后被过滤消失、支持负数扣减（`economy.py:752-761`）→ **已修复（阶段 3）**
- **P1-09**：Gold/FreeJewelry/CafeteriaCoin/Obsidian 双写漂移靠只读 `max()` 掩盖 → **已修复（阶段 3，`slots.py` + `economy.py` 对称同步）**
- **P1-10**：`singleplayer_qol.py:298-301,709-712,737-740` 吞 `ValueError` 白嫖升级 → **已修复（阶段 3）**
- **P1-11**：`roster.use_costume` 换装不清旧服装 `UseChar=0`（`roster.py:67-81`）→ **已修复（阶段 3）**
- **P1-12**：`item_storage_put` vs `item_storage_update` 键格式冲突（`economy.py:1567,1639`）→ **已修复（阶段 3）**
- **P1-13**：`FishingItemInfo`/`PrestigeSkinInfo`/`MyRoomItemInfo` 混入官方模板且虚增数量（`routes/item.py:118-193`）→ **已修复（阶段 3）**
- **P1-14**：4 个只读 Projector 执行写库副作用（`project_costume_info`, `project_item_info`, `project_deck_info`, `project_pack_info`）→ **已修复（阶段 3）**
- **P1-15**：`life_shop_buy` 发金币而非道具、`fishing_shop_*`/`life_shop_sell` 零扣费零删道具、`side_life` 挖矿耕作永不升级、`la_artifact_*` 凭空造遗物与忽略锁/装备 → **已修复（阶段 3）**
- **P1-16**：`side_fishing_ib.py:105-115`（`fishing_user_info` 返 `"Guest"` 且忽略目标）、`468-496`（`ib_stage_end` 忽略失败结算）→ **已修复（阶段 3）**
- **P1-17**：`side_minigames.py` 返回内部 `account_id` 作 `OwnerIndex` 与 `"Guest"`（`329,586,616,651`）→ **已修复（阶段 3）**
- **P1-18**：`social_life.py` `myroom_expand` 先扣费后判空、`MyRoomShareOptionUpdate` 写错 section、`cafeteria_regular_note_reward` 跳校验、`char_partner_reward` 无幂等 → **已修复（阶段 3）**
- **P1-19**：`singleplayer_qol.py:1052` 威望皮肤图鉴读错键 `"Id"` 致永不解锁；`events_daily.py:355` 兑换池空仍扣币 → **已修复（阶段 3）**
- **P1-20**：`pvp_battle_end` 不更新防守方 `pvp_user.vp`、可重放、`supporter_borrow` 可自借刷金、`routes/guild.py` 讨伐预设覆盖 PvE 预设、`GachaMultiBuy` 吞 `ValueError` → **已修复（阶段 1.3 + 阶段 3）**
- **P1-21**：`app.py:132-148`/`admin do_GET`/`/auth/*`/`tcp_gateway` 绕过锁 + `BEGIN` 非 `BEGIN IMMEDIATE` 致 `SQLITE_BUSY` 风险 → **已修复（阶段 1.3 + 阶段 2）**
- **P1-22**：`app.py:428-438` 信号回调动态 import + SQLite + `os._exit(0)`，且从不调用 `tcp_gateway.stop()` → **已修复（阶段 1.3）**
- **P1-23**：`tcp_gateway.py` 切房泄漏幽灵成员、`udp_peers` 与写缓冲无上限、锁覆盖不全、吞异常断线、端口绑定失败无感知 → **已修复（阶段 1.3）**
- **P1-24**：中文 Windows 下 `Get-IntegrityLabel` 正则永久失效（`fix_integrity.ps1:38-42`; `setup_env.ps1:30-35`）→ **已修复（阶段 4，`Get-BD2IntegrityLabel` 支持中英文与 SDDL）**
- **P1-25**：`BD2Launcher.cs:1462-1468` 每 3 秒全量重检风暴 + `_busy` 异步竞态 + 脚本无超时 → **已修复（阶段 4，`Interlocked` 防重入 + 5s + 180s 超时）**
- **P1-26**：`server_ctrl.ps1` 端口占用误判与全局误杀 `app.py` 进程；`apply_update.ps1` 漏杀系统 Python 服务 → **已修复（阶段 4，`Test-IsWorkspaceServerProc` 按工作区隔离）**
- **P1-27**：模式切换中断后按 DLL 判态致重启串档、`client\profiles\` 不存在崩溃 → **已修复（阶段 4，`Begin/Complete-ModeSwitch` + `switch_state.json`）**

### P2（17 项，阶段 2/1/5 治理清单）
- **P2-01（部分收敛/阶段 3+5）**：通行证与核心经济逻辑已收敛至 `domain/pass_service.py` / `domain/economy/`，路由异常与写越界已清理；其余简单读取路由与部分 Admin 兼容读取留作增量收敛。
- **P2-02（已修复，阶段 5）**：`domain/__init__.py` 改用 PEP 562 `__getattr__` 惰性按需加载，消除顶层循环导入。
- **P2-03（已修复，阶段 5）**：`domain/roster.py` 与 `domain/world_quest.py` 改用 `domain.clock.next_daily_ms` 与 `config.state_mode()`，彻底消除 `domain -> routes._time / dispatch` 反向依赖。
- **P2-04（已核实并保留兼容壳）**：经 AST 核查，`server/rewards.py` 早已全部委托 `domain.economy` / `domain.roster` / `gamedata`，仅保留给旧验证脚本向后兼容（无重复发奖逻辑）。
- **P2-05（已修复，阶段 5）**：`packdata.py` 与 `starter.py` 的 JSONL/NodeGroup 读取已加入进程内存缓存与 `clear_cache()`。
- **P2-06~P2-09（已修复，阶段 5）**：
  - `server/gamedata/__init__.py` 拆分为 `_core.py`、`roster.py`、`items.py`、`world.py`、`social_side.py`、`catalogs.py` 6 个模块 + `__init__.py` 统一导出；
  - `server/domain/economy.py` 拆分为 `currencies.py`、`rewards.py`、`shop.py`、`equipment.py`、`crafting_storage.py` 5 个模块 + `__init__.py` 统一导出；
  - `server/admin_ui.html`（150 KB -> 51 KB）提取出原生 `server/admin_assets/admin.css` 与 `admin.js`，`admin.py` 新增 `commonpath` 静态路由并全部通过 45 端点 & 59 路径校验；
  - `launcher/BD2Launcher.cs` 拆分为 `launcher/src/{Models,Backend,HotUpdate,SettingsWindow,MainWindow,Program}.cs` 并同步更新 `launcher/build.ps1` 与 `build_release.ps1`。
- **P2-10 / P2-11（刻意延后，保持可读与兼容）**：`domain/singleplayer_qol.py` 与 `domain/social_life.py` 均按单一玩法群聚合且边界清晰，已建立单元测试闭环，本轮不作无收益机械拆碎。
- **P2-12 / P2-13（已修复，阶段 5）**：`schema_v2.sql` / `schema_multiplayer.sql` 与 `store/__init__.py` 新增 10 处高频二级索引与正式 `schema_meta` 版本号（`SCHEMA_VERSION = 3`）。
- **P2-14（已修复，阶段 5）**：`app.py` 为 `cdn.log`（10 MB）与 `Recorder`（20 MB）加入滚动轮转。
- **P2-15 / P2-16（已修复，阶段 2 & 1）**：会话 TTL 与清理、`coverage.hit` 追踪补全。
- **P2-17（已获确认并清理完成）**：`server/state/` 中 50 个历史调试残余（`_ea4.txt`～`_qd.txt` 共 46 个、0 字节 `bd2.sqlite` 1 个、`player.json.migrated-20261206-*` 3 个）已获用户授权精确清理；核心存档 `bd2.sqlite3*`、`users.json`、`coverage.json` 与 `backups/` 完整保留。

### P3（9 项，阶段 1/4/5）
- **已修复**：`app.py` `_serve_static` 改用 `os.path.commonpath`；`Recorder.write()` 加线程锁（阶段 1）+ 大小轮转（阶段 5）；`version.py` `DEFAULT_VERSION` 对齐 `1.1.25`；`apply_update.ps1` 保留 `server.json` 与 `server/cert/`（阶段 4）。
- **已登记保持兼容 / 建议后续迭代**：`BD2AuthBridge.cs` / `BD2TrafficDump.cs` 属于自建单机调试日志提示（阶段 4 未扩大客户端反编译改动范围）；跨文档与注释中剩余的少量个人默认路径与历史脚本 `grant_char.py`/`seed_fresh.py` 已在已知债务中列明。

### `server/state/` 历史遗留文件清理记录（已获用户确认完成）
经用户确认授权，已精确清理以下 50 个历史调试/迁移残留文件，核心存档 `server/state/bd2.sqlite3*`、`users.json`、`coverage.json`、`backups/` 与工作区 `scratch/` 均完整保留未动：
- `server/state/_ea4.txt` ～ `_qd.txt`（46 个调试文本导出残片）
- `server/state/bd2.sqlite`（1 个 0 字节历史空文件名）
- `server/state/player.json.migrated-20261206-*`（3 份早期 v1->v2 迁移前 `player.json` 留档）

---

## 四、有意单机便利设计 & 刻意未实现接口

- **有意单机设计（保留并统一收口至配置开关）**：`live_ops.overrides.shop_free`、`live_ops.gacha.free`、`live_ops.passes.free_premium`、PvP/竞技场 AI 镜像对手、单人公会讨伐自动建 `Solo_<owner>` 公会、格鲁菲约会便利模式、8 项 GM 调试面板。
- **刻意未实现接口（11 个，不伪装完成）**：`CashBonusInfo`、`CashBonusReward`、`CashShopPurchaseCountInfo`、`ClearPackageReward`、`CustomPackageSelectionInfo`、`CustomPackageSelectionSave`、`CancelLeaveUser`、`LeaveUser`、`LoginEvent`、`PlatformLogin`、`SelectPlatformOtherData`。

---

## 五、全周期治理验收统计（Phase 0.5 → Phase 7）

- **P0（19/19 已修复并实测通过）**：事务与直提（P0-01~05）、多账号隔离/存档原子生命周期/基线恢复（P0-06~10）、经济/联机权限/严格解析（P0-11~14）、客户端子进程/备份清单/热更新回滚/证书私钥安全（P0-15~18）、测试环境全隔离（P0-19）。
- **P1（27/27 已修复并实测通过）**：任务周期/商店限购/通行证/SSOT/双写同步/生活钓鱼小游戏/并发锁与优雅停机/TCP 网关与启动器稳定性（P1-01~P1-27）。
- **P2（17 项：14 项已修复/已清理，1 项核实无冗余 [P2-04]，2 项刻意保留整体结构 [P2-10/11]）**。
- **P3（9 项：已修复核心安全路径/日志锁与轮转/版本对齐/`server.json` 保留；历史工具与调试日志提示归档保留）**。
- **阶段 7 全量实测**：`run_regression.py --suite all -v` 60/60 PASS（0 FAIL / 0 SKIP / 0 NOT RUN），`REAL_FILES_UNCHANGED=OK`，线上服务端 PID `28332` 零中断、零变化。
