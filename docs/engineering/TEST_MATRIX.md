# BD2SelfHost 自动化测试分层与隔离矩阵（TEST_MATRIX）

## 一、绝对隔离约束

任何自动化测试必须满足以下 5 条红线：
1. 必须设置全部 6 项隔离环境变量指入独立临时目录：`BD2_STATE_DB`、`BD2_USERS_JSON`、`BD2_COVERAGE_PATH`、`BD2_LIVE_OPS_PATH`、`BD2_SERVER_CONFIG`、`BD2_BACKUPS_DIR`、`BD2_LOGS_DIR`。
2. 导入任意 `server/` 模块不得产生真实磁盘写入副作用。
3. 禁止对正在运行的 `server/state/bd2.sqlite3` 执行裸文件拷贝；如需真实存档兼容性验证，仅允许通过 `sqlite3.connect("file:...?mode=ro", uri=True)` + `.backup()` 导出只读快照到 `%TEMP%`。
4. 测试必须支持中文路径与含空格路径，不硬编码 `D:\BD2SelfHost`。
5. 统一回归入口 `server/tools/run_regression.py` 必须明确报告 `PASS / FAIL / SKIP / NOT RUN`，严禁把 `SKIP` 或 `NOT RUN` 计为 `PASS`。

## 二、测试目录分层

- `server/tests/fixtures/`：沙箱隔离上下文、可重复纯数据种子生成器、SQLite 只读快照辅助器。
- `server/tests/unit/`：UoW 嵌套/故障恢复、DB 初始化去重、时钟周期、纯经济计算、GameData 规则。
- `server/tests/integration/`：单请求/Batch 事务、写路由解析拒收、TCP 身份与网关、多账号并发隔离、存档生命周期原子性、基线快照恢复补偿、经济/商店/通行证/任务闭环、SSOT 投影、公会/PVP/社交。
- `server/tests/regression/`：PowerShell 客户端切换/备份清单/热更新回滚模拟测试、v1→v2/v3 旧档无损迁移、架构边界静态门禁（禁裸 commit/禁循环导入/禁越界）。
- `server/tests/contracts/`：全协议契约水合、L0–L5 完成度统计核验。

## 三、统一回归入口与实测分布（阶段 7 终验基线）

统一入口：`python server/tools/run_regression.py --suite <name> -v`（每次运行前后自动校验真实运行文件 SHA-256 指纹，确保 `REAL_FILES_UNCHANGED=OK`）。

| 套件 | 覆盖目录/模式 | 用例数 | 最近实测结果 |
| --- | --- | ---: | --- |
| `quick` | `unit`（隔离沙箱、UoW/初始化） | 9 | PASS=9, FAIL=0, SKIP=0, NOT RUN=0 |
| `tx` | 单请求/Batch/直提清查/解析拒收/TCP 身份 | 16 | PASS=16, FAIL=0, SKIP=0, NOT RUN=0 |
| `saves` | 多账号/槽位生命周期/基线恢复/v1 迁移与实库只读快照 | 13 | PASS=13, FAIL=0, SKIP=0, NOT RUN=0 |
| `economy` | 商店限购/随机箱/通行证/任务/SSOT 投影器 | 10 | PASS=10, FAIL=0, SKIP=0, NOT RUN=0 |
| `multiaccount` | 多账号隔离与 4 线程并发压测 | 4 | PASS=4, FAIL=0, SKIP=0, NOT RUN=0 |
| `multiplayer` | 公会/PVP/助战/生活/钓鱼/TCP 身份 | 4 | PASS=4, FAIL=0, SKIP=0, NOT RUN=0 |
| `launcher` | 客户端脚本退出码/中文 IL/备份清单/热更新回滚/安全打包 | 7 | PASS=7, FAIL=0, SKIP=0, NOT RUN=0 |
| `arch` | 分层依赖 AST/惰性加载/索引版本/模块化导出兼容性 | 7 | PASS=7, FAIL=0, SKIP=0, NOT RUN=0 |
| **`all`** | 全部分层（`unit + integration + contracts + regression`） | **60** | **PASS=60, FAIL=0, SKIP=0, NOT RUN=0** |

配套独立隔离专项验证脚本（均采用临时库 + 只读 Online Backup 快照，退出码 0）：
- `server/tools/verify_architecture.py`（v1→v2 迁移对账 + 多槽位 + UoW + Batch1~3 全链路）
- `server/tools/verify_persistence.py`（重启持久化/邮件重复突破/越界等级钳制）
- `server/tools/verify_admin_all.py`（45 个 Admin HTTP 端点 + 59 条 UI/JS 路径 + `/admin/assets/*`）
- `server/tools/audit_completion.py`（L0–L5 完成度统计）
