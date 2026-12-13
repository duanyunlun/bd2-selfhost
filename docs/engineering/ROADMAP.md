# BD2SelfHost 工程治理路线图（ROADMAP）

> 原则：渐进式、兼容式、可验证重构；先数据可靠性与事务一致性，后业务闭环，再客户端可靠性与架构模块化；每阶段有明确门禁与可回退边界。

| 阶段 | 名称 | 核心任务 | 门禁验收标准 |
| --- | --- | --- | --- |
| **0** | 现状审计与基线 | 只读盘点 72 项问题、L0–L5 基线与真文件指纹 | 审计报告完成，零文件误改 |
| **0.5** | 治理文档与安全隔离底座 | 落盘 `docs/engineering/*`；`store/coverage/config/player` 环境变量隔离与惰性加载；建 `server/tests/` 与 `run_regression.py` | 跑完 `quick` 套件，真实存档与配置哈希/mtime 零变化 |
| **1** | 数据库、事务与异常体系 | 重构 `uow.py` 与 `init_db` 缓存；清理 58 处直交；建 `errors.py` 与写路由严格解析；统一单请求与 Batch（子请求 SAVEPOINT + 原子语义）事务边界；修 `tcp_gateway` ID 混淆与 `app.py` 优雅退出 | 事务/Batch/解析失败/TCP 身份回归全 PASS，静态检无绕过提交 |
| **2** | 多账号隔离、存档与快照恢复 | 退役全局 `player.data`；修 Admin 切槽清他人会话与失效 Cookie 回退；建档/克隆/重置/删档原子化与完整清理；修 `baseline.py`（`auth_web_session`、配置-DB 补偿回滚、跨线程失效）与 `state_backup.py` | 双账号并发零串号、建/克隆/重置故障不留坏档、还原配置+DB 故障补偿 PASS |
| **3** | 经济系统、SSOT 与业务闭环 | 统一时钟与资产入口（修 `grant_item_admin`、防材料吞没、防空卖）；`cash_shop_buy` 先校验后扣款与 `player_shop_purchase` 限购持久化；修任务阶段奖励与周期刷新；通行证领域化；修 `guild`/`pvp`/`social_life`/`side_*`/Projector 纯净化 | 全资产操作五段断言 + 失败路径测试全 PASS |
| **4** | 客户端管理与启动器可靠性 | PS `$LASTEXITCODE` 检查、中文 Windows `Get-IntegrityLabel`、PS 5.1 兼容；原版独立 `backup_manifest.json`；模式切换状态机；热更新暂存回滚与 `VERSION` 后置；禁止分发根 CA 私钥；消除 3 秒轮询风暴 | 临时模拟目录驱动 `pwsh` + `powershell.exe` 5.1 故障测试全 PASS，零触碰真实客户端与系统证书 |
| **5** | 模块化重构与技术债务清理 | 拆分 `gamedata`、`domain/economy`、`admin_ui.html`、`launcher/src/*.cs`；清除循环导入与越界；补 DB 索引、优化 N+1、日志轮转、清理硬编码路径与杂物 | 全套回归 + 架构边界静态门禁 + `.NET 4.x csc.exe` 编译通过 |
| **6** | 统一回归补全与旧档兼容演练 | 补齐全部失败路径、多账号并发、合成 v1→v2/v3 迁移；可选只读 `.backup()` 快照兼容验证；重算真实 L0–L5 完成度 | 统一回归入口 0 FAIL、无隐匿 SKIP/NOT RUN |
| **7** | 全量验收与最终交付 | 全差异审查、基线对比、同步文档、产出 20 项完整工程治理终报告 | 全部验收项达标 |
