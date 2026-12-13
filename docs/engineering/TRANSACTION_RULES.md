# BD2SelfHost 事务边界与异常处理规范（TRANSACTION_RULES）

## 一、核心硬规矩

1. **单一事务拥有者**：
   - 普通写 HTTP 请求：由 Gateway / `dispatch` 在持锁后、解析上下文后开启请求级 `UnitOfWork(account_id)`；业务成功且响应无错误则提交，任意未捕获异常或业务错误均回滚。
   - 只读 HTTP 请求（明确标记 `readonly=True` 且无写库副作用）：**不开启写事务**，避免无谓写锁竞争。
   - Batch 请求（`BatchRequest`）：外层开启根 `UnitOfWork(account_id)`；默认子请求使用独立内层 `UnitOfWork`（即独立 `SAVEPOINT`），单个子请求抛异常或返回非零 `errorType` 时回滚该子请求的 `SAVEPOINT`，不影响同批其他独立子请求；强原子复合批次支持整批回滚。
2. **禁止仓储直接提交**：
   - `store/repos/*.py` 一律使用 `with tx() as conn:`，严禁出现 `conn.commit()`、`conn.rollback()`、`with conn:`、`conn.executescript()`。
   - `UnitOfWork` 与 `tx()` 均按 `id(conn)` 追踪嵌套深度，使用全局递增不重名 `SAVEPOINT`；`BEGIN IMMEDIATE` 用于根写事务防止 WAL 读升写瞬时 `SQLITE_BUSY`；`commit()` 失败必须执行补偿 `rollback()` 并抛错，严禁留下僵尸未提交事务。
3. **初始化与业务事务隔离**：
   - `store.init_db()` 仅在启动阶段或快照恢复/新库首次建连时运行（通过 `_initialized_paths` + 连接代际版本严格去重）；正常请求路径严禁重复触发 `executescript()`。
4. **分层异常与响应映射**：
   - `ProtocolError`（密文损坏/protobuf 解码失败）：写路由立即拒收，回滚事务，返回协议错误（严禁回退 `{}` 继续用默认参数写库）。
   - `ValidationError` / `BusinessRuleError` / `DataConfigError`：回滚当前原子边界，映射为客户端协议 `errorType = 1`（或明确业务码）。
   - `PersistenceError` / 未预期异常：回滚事务，映射为 `errorType = -1`，记录 `endpoint`、`account_id`、`stage` 与堆栈，**严禁记录密码或完整会话凭据**。
