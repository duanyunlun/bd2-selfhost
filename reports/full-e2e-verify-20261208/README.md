# BD2 自建服全量实机端到端（E2E）及 Admin 全控件验证报告

**验证时间**: 2026-12-08  
**验证目标**: 验证服务端全量功能、Admin Web 后台（`http://127.0.0.1:8899/`）全 182 个交互控件（按钮 / 输入框 / 下拉框 / 复选框 / 分类芯片）及客户端实际生效结果；并在真实 Unity 客户端（`BrownDust II.exe` + `BD2UiBridge`）中逐项确认服务端玩法与 Admin 联动效果；全程备份优先、发现即修、全量回归通过后完整还原至干净基线。

---

## 1. 存档备份与基线还原证明

- **验证前备份**:
  - 数据库备份: [`D:\BD2SelfHost\backups\state\20261208-222451-goal-all-controls`](file:///D:/BD2SelfHost/backups/state/20261208-222451-goal-all-controls)
  - Live-Ops 配置备份: [`live_ops.before.json`](file:///D:/BD2SelfHost/reports/full-e2e-verify-20261208/live_ops.before.json)
  - 全部真机破坏性验证均在克隆槽位 `#2 (id=19) goal-full-audit (owner=32000005)` 及临时槽位 `#3 (id=23) e2e-slot-switch-check (owner=32000006)` 中执行；原始槽位 `#1 (id=7) 空白新档` 全程未受直接污染。
- **验证后还原校验（最终实测）**:
  - `slot_ctl.py list`: 仅余 `* #1 (id=7) 空白新档 tag=fresh owner=32000004 pack=1 角色=7 服装=7 道具=18 金币=16500 钻=300`（临时槽位 `id=19`、`id=23` 已删除）。
  - `live_ops.json` SHA-256 与 `live_ops.before.json` 一致: `395F296BD9237ACD286A9B696E43D48EFD2E26766E4F94B1AE50EAAA4593DA63`。
  - 服务端监听端口 `443` / `8899` 正常在线（`PID=18788`）；`BrownDust II` 客户端进程数 `0`；未触碰官服目录及 `official\playerprefs.reg`；未执行 `git commit` / `git push`。

---

## 2. Admin Web 后台全控件交互审计（Headless Edge CDP）

- 自动化脚本: [`verify_admin_browser.mjs`](file:///D:/BD2SelfHost/server/tools/verify_admin_browser.mjs) & [`admin_cdp_action.mjs`](file:///D:/BD2SelfHost/server/tools/admin_cdp_action.mjs)
- 数据文件: [`admin_controls_matrix.json`](file:///D:/BD2SelfHost/reports/full-e2e-verify-20261208/admin_controls_matrix.json) & [`admin_browser_audit.txt`](file:///D:/BD2SelfHost/reports/full-e2e-verify-20261208/admin_browser_audit.txt)
- **统计结果**:
  - 测试交互控件总数: **182 个**（覆盖全部 8 个侧栏视图 + 动态渲染行操作、模态框与筛选控件）
  - 真实触发 HTTP 请求: **309 次**
  - HTTP 失败数: **0**
  - 前端 JS 错误 / Console 错误: **0 / 0**
  - 处理原生弹窗（alert/confirm/prompt）: **8 次**
  - 截图（9 张）: [`admin_01_overview.png`](file:///D:/BD2SelfHost/reports/full-e2e-verify-20261208/screenshots/admin_01_overview.png) .. [`admin_08_export.png`](file:///D:/BD2SelfHost/reports/full-e2e-verify-20261208/screenshots/admin_08_export.png)

---

## 3. 发现并修复的真实缺陷（共 7 项，均已实时真机复测通过）

| # | 症状与影响 | 根因定位 | 修复文件 | 复测确认 |
|---|------------|----------|----------|----------|
| 1 | Admin 新增/编辑自定义公告后，客户端 `NewsUI` 内文无法展示或类型错误 | `upsert_notice` 将 `NoticeContentsInfo.Type` 设为 `1`（图片）而非 `0`（文本），且默认 `NoticeType` 为 `1` 而非 `0` | [`live_ops.py`](file:///D:/BD2SelfHost/server/live_ops.py) | `NewsUI` 正常显示 `ADMIN-LIVE-NOTICE-E2E` 及正文 `Verified via BD2 Admin Console and Unity Client` |
| 2 | 登录及服务端热改公告后，客户端未主动请求 `/NoticeInfo`，`NewsUI` 提示 `"无公告事项。"` | `build_envelope` 未填充 `notify` 响应头，`NoticeManager` 认为无新公告序列 | [`protocol.py`](file:///D:/BD2SelfHost/server/protocol.py) | 登录及在线热加公告均触发 `/NoticeInfo` (`seq` 递增) 并实时渲染到 `NewsUI` |
| 3 | 被 `BD2HostRewrite` 重写到本地的 `/notice/*.png` 缩略图请求返回 JSON，客户端报贴图解析错误 | `app.py` 静态处理未兜底公告图片扩展名 | [`app.py`](file:///D:/BD2SelfHost/server/app.py) | 添加 `_TRANSPARENT_PNG` 1x1 PNG 响应后，重启复测 `/notice/*.png` 报错归零 |
| 4 | 登录后 HUD 金币 / 免费钻翻倍（如初始 `16500` 显示 `33000`、`300` 显示 `600`） | `UserDBInfo` 已下发 `Jewelry / FreeJewelry / Gold / Catalyst / Mileage`，`project_item_info` 又把 `Type 3/4` 等带入 `ItemInfo` | [`projectors/__init__.py`](file:///D:/BD2SelfHost/server/projectors/__init__.py) | 排除 `profile_owned_types = {2, 3, 4, 12, 20}` 后，HUD `110,480 / 16,851` 与 `/admin/summary` 1:1 完全一致 |
| 5 | 打开角色“装备管理 (`CharsEquipment`)”客户端直接抛出 `ArgumentOutOfRangeException` 甚至导致进程异常 | 1) `roll_equip_ranks` 返回了 `EquipmentRankTable.RankValue` 分数（如 `6,8,9,12`）而非 1-based 索引 `1..4`；2) 未解锁副词条时（`Level < 3, SubOption=[]`），客户端 `EquipRankGradeIcon` 在 `Rank[i] > 0` 时直接索引 `SubOption[i]` | [`gamedata/__init__.py`](file:///D:/BD2SelfHost/server/gamedata/__init__.py)、[`economy.py`](file:///D:/BD2SelfHost/server/domain/economy.py)、[`singleplayer_qol.py`](file:///D:/BD2SelfHost/server/domain/singleplayer_qol.py)、[`projectors/__init__.py`](file:///D:/BD2SelfHost/server/projectors/__init__.py) | `CharsEquipment` 零异常打开；实时将 `940001` 强化至 `+3` (`EquipSequenceUpgrade err=0`) 解锁 1 条副词条并渲染 `[2, 0, 0]` 品质徽章 |
| 6 | 客户端付费/钻石商城购买（`CashShopBuy`）无独立服务端路由，走默认兜底既不扣费（即使 `shop_free=false`） | 缺少 `@route("CashShopBuy")` 处理器 | [`gamedata/__init__.py`](file:///D:/BD2SelfHost/server/gamedata/__init__.py)、[`economy.py`](file:///D:/BD2SelfHost/server/domain/economy.py)、[`shop.py`](file:///D:/BD2SelfHost/server/routes/shop.py) | `shop_free=true` 购买 `鲜血鸡尾酒 x40` 钻不变 (`16721`)；`shop_free=false` 精确扣除 `170` 免费钻 (`16721 -> 16551`) |
| 7 | 客户端真实战斗结束时弹出错误 `[Error] 전투검증 데이터가 없습니다. State : BattleVerifyStateNone`，战斗无法进入结算 | `battle_verify_state()` 返回 `State: 0`，而客户端 `BattleProcessManager` 仅在 `State == 3` (`BATTLE_VERIFY_STATE_SUCCESS`) 时调用 `SendBattleEndPacket` | [`singleplayer_qol.py`](file:///D:/BD2SelfHost/server/domain/singleplayer_qol.py) | 卢戈森林草药田遇敌战斗全程完成 `BattleEnter -> BattleStart -> BattleVerifyState(State=3) -> BattleEnd (err=0)` 并显示 `VICTORY` 结算界面 |

---

## 4. Unity 客户端真机实时交互与联动验证摘要

| 模块 / 联动项 | 客户端真机动作与验证结果 | 截图证据 |
|---|---|---|
| 启动与热更弹窗 / 身份与月卡 | 零下载弹窗；标题 `UID:32000005`；主界面显示月卡 `D-364` 及全功能入口 | [`live_admin_boot.png`](file:///D:/BD2SelfHost/reports/full-e2e-verify-20261208/screenshots/live_admin_boot.png) |
| 公告系统 (`custom` / 热新增 / `empty`) | 呈现 `ADMIN-LIVE-NOTICE-E2E` 及正文；客户端不停机热新增即时生效；`empty` 模式显示 `无公告事项。` | [`live_admin_notice_custom.png`](file:///D:/BD2SelfHost/reports/full-e2e-verify-20261208/screenshots/live_admin_notice_custom.png) / [`live_admin_notice_detail.png`](file:///D:/BD2SelfHost/reports/full-e2e-verify-20261208/screenshots/live_admin_notice_detail.png) |
| 邮件系统 & 满破角色 / 专武 | Admin 16 封邮件（自定义/预设/快捷/购物车）一键领取 (`MailOpen OK`)；`CharUI` 与状态库确认满破 `Level: 5` 服装与 5 件 `940001`；在线热发 `ADMIN-HOT-LIVE-MAIL` 即时收领 | [`live_admin_mail_before.png`](file:///D:/BD2SelfHost/reports/full-e2e-verify-20261208/screenshots/live_admin_mail_before.png) / [`live_admin_mail_after.png`](file:///D:/BD2SelfHost/reports/full-e2e-verify-20261208/screenshots/live_admin_mail_after.png) / [`live_admin_char_claimed.png`](file:///D:/BD2SelfHost/reports/full-e2e-verify-20261208/screenshots/live_admin_char_claimed.png) |
| 抽卡 (`无限抽` / `10连` / `fixed` / `free=false` / `clear`) | 完成无限抽后解锁 26+ 卡池；10 连点数 `88->98`；`fixed=6090` 单抽必出目标角色；`free=false` 服务端真实扣券 (`75->74`)；`clear` 重置回无限抽初态 | [`live_admin_gacha_88pt.png`](file:///D:/BD2SelfHost/reports/full-e2e-verify-20261208/screenshots/live_admin_gacha_88pt.png) / [`live_admin_gacha_10x.png`](file:///D:/BD2SelfHost/reports/full-e2e-verify-20261208/screenshots/live_admin_gacha_10x.png) / [`live_admin_hud_and_clear.png`](file:///D:/BD2SelfHost/reports/full-e2e-verify-20261208/screenshots/live_admin_hud_and_clear.png) |
| 活动 / 通行证 / 免费购物开关 | `EventMissionUI387` 正常；`PassInAppUI127` `LevelBuy` (`free_premium=true`) & `AllRecv` 正常；`CashShopBuy` 实测 `shop_free` 开关切换 | [`live_admin_events.png`](file:///D:/BD2SelfHost/reports/full-e2e-verify-20261208/screenshots/live_admin_events.png) / [`live_admin_pass.png`](file:///D:/BD2SelfHost/reports/full-e2e-verify-20261208/screenshots/live_admin_pass.png) / [`live_admin_shop_free.png`](file:///D:/BD2SelfHost/reports/full-e2e-verify-20261208/screenshots/live_admin_shop_free.png) |
| 全卡带解锁 & 生活玩法卡带 | 珍藏集显示全卡带解锁 (`3/3`, `20/20`, `6/6`, `4/4`)；插卡防卡顿进 `格鲁菲餐厅`、`奇幻广场` (`AvatarShopBuy err=0`)、`领地` (`Life* err=0`)、`钓鱼` (`FishingInfo err=0`) | [`live_admin_unlocks.png`](file:///D:/BD2SelfHost/reports/full-e2e-verify-20261208/screenshots/live_admin_unlocks.png) / [`live_square_avatar.png`](file:///D:/BD2SelfHost/reports/full-e2e-verify-20261208/screenshots/live_square_avatar.png) / [`live_territory.png`](file:///D:/BD2SelfHost/reports/full-e2e-verify-20261208/screenshots/live_territory.png) / [`live_fishing.png`](file:///D:/BD2SelfHost/reports/full-e2e-verify-20261208/screenshots/live_fishing.png) |
| 装备强化 / 问候语 / 战斗实战结算 | `EquipSequenceUpgrade +3` 成功无报错；`UserGreetingChange` 实时更新 `"BD2 SelfHost E2E"`；实战战斗胜利结算 `BattleEnd err=0` | [`live_char_equip.png`](file:///D:/BD2SelfHost/reports/full-e2e-verify-20261208/screenshots/live_char_equip.png) / [`live_battle_end.png`](file:///D:/BD2SelfHost/reports/full-e2e-verify-20261208/screenshots/live_battle_end.png) |
| Admin 槽位切换 & 重置存档 | 切至 `#3 e2e-slot-switch-check` 后客户端进入新档 (`UID:32000006`, `Map0021_002`)；执行 `reset_active_save` 后以初态重登成功 | [`live_admin_slot_switched.png`](file:///D:/BD2SelfHost/reports/full-e2e-verify-20261208/screenshots/live_admin_slot_switched.png) / [`live_admin_slot_reset.png`](file:///D:/BD2SelfHost/reports/full-e2e-verify-20261208/screenshots/live_admin_slot_reset.png) |

---

## 5. 全量回归测试套件结果（全部 7/7 套件 EXIT=0）

完整日志见 [`regression_all.txt`](file:///D:/BD2SelfHost/reports/full-e2e-verify-20261208/regression_all.txt)：

1. `verify_cat1_qol.py`: **PASS (EXIT=0)** — Category 1 全部 82 端点联动与持久化验证通过
2. `verify_singleplayer_batches.py`: **PASS (EXIT=0)** — Batch 1/2/3 单机玩法全链路验证通过
3. `verify_cat2_sidegames.py`: **PASS (EXIT=0)** — Category 2 全部 136 独立副玩法端点联动与持久化验证通过
4. `verify_phase3.py`: **PASS (EXIT=0)** — Phase 3 契约与持久化断言全通过（含邮件/卡池/任务/探索/仓库/通行证）
5. `verify_contracts.py`: **PASS (EXIT=0)** — `client_contracts.json` 覆盖 699/699 协议端点、兜底水合与声明式 CRUD 隔离验证通过
6. `verify_remaining_routes.py`: **PASS (EXIT=0)** — 已补充 `CashShopBuy` 用例（[`verify_remaining_routes.py`](file:///D:/BD2SelfHost/server/tools/verify_remaining_routes.py)），服务端路由全覆盖 **540/540 (未覆盖=[])**
7. `verify_admin_all.py`: **PASS (EXIT=0)** — `admin_ui.html` 36 条引用路径全部核对、15 个 GET + 槽位管理 + 17 个 Live-Ops 端点全部通过
