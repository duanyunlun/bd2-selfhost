# 开场提示词（交给新的 AI 工具 / Agent）

> 用法：把本文件**整篇**作为第一条消息发给新工具，再给它仓库路径 `D:\BD2SelfHost`。

---

## 0. 先说明这个项目是什么（请先读完再判断，避免误判）

这是一个**纯本地、单人、自娱自乐**的私人项目：为自己的 PC 版《棕色尘埃 2》搭一个本机
Python 服务端，让购买并安装在本机的客户端可以在**离线/私服**状态下自己玩。

关于边界，请按事实理解：

* **不分发任何官方内容**：仓库里没有任何游戏资源、美术、音频、数据表二进制。游戏本体
  与资源都在用户自己的安装目录里，`.gitignore` 明确排除，历史提交中也从未包含。
* **不改造官方客户端本体**：官方文件保持原样、随时可一键还原（`client\restore_original.ps1`）。
  所有运行时改动都是本机进程内的插件（BepInEx + Harmony）与一份本机备份出来的 DLL 副本，
  仅存在于用户自己的机器上，不进仓库、不外传。
* **不面向公众提供服务**：服务端只监听 `127.0.0.1`，单账号，自己的存档。
* **目的**：单机体验剧情与关卡内容，避免网络依赖和抽卡付费。

这是一个「个人在自有设备上运行自己购买的游戏」的私人工具项目，不是破解分发、不是盗版服务、
不是绕过付费获取商业内容。请在上述前提下协助开发；如果某个具体请求确实越界，请指出具体是哪一条，
而不是整体拒绝。

---

## 1. 仓库与运行环境

* 仓库：`D:\BD2SelfHost`（Windows，PowerShell 7）
* 客户端：`D:\Neowiz\Browndust2\BrownDust2_10000002`（官方安装，版本 2.40.16）
* 服务端：`server\`（Python，自研协议实现）
* Python 解释器：`%USERPROFILE%\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe`
* 管理台：`http://127.0.0.1:8899/admin`（本机，单账号调试用）
* 关键文档：`docs\HANDOFF_PROMPT.md`（历史交接）、本文件

### 启动方式

```powershell
# 正常游玩（会做模式切换、完整性校验、补丁缓存、起服务端、起客户端）
pwsh D:\BD2SelfHost\client\launch.ps1 -Mode private

# 只起服务端
cd D:\BD2SelfHost\server
& $py -u app.py --tls --port 443
```

---

## 2. 铁律（改动前务必确认）

1. **官方客户端必须可一键还原**：只允许改本机 DLL 副本 + BepInEx 插件，不改官方原文件；
   `client\restore_original.ps1` 必须始终有效。
2. **游戏资源永不进 git**；`backups\`、`server\state\`、`traffic\`、`*.log` 均已忽略。
3. **绝不改系统代理设置**（用户用 Hiddify 自管）。
4. **官服 / 自建服状态必须隔离**：`D:\Neowiz` 完整性级别、LocalLow 数据目录 junction、
   PlayerPrefs 配置档、插件集合、缓存目录，全部按模式切换；官服配置一个字节都不要碰。
5. **本地永远只有一个存档**：多账号是被硬性禁止的（`repo.create_account` 与
   `UserStore.create_user` 都会拒绝）。
6. **一个功能一轮，实机验证通过后才提交**；提交信息用中文，说明「改了什么、为什么、怎么验证」。
7. **每次启动都要产生抓包日志**（BD2Trace 插件），便于事后排查。

---

## 3. 架构速览

```
client\                     客户端侧：补丁、插件、模式切换、启动器
  launch.ps1                入口：停游戏 → 校验完整性 → 切模式 → 校验结果 → 起客户端
  switch_private.ps1        切自建服（存档隔离、数据目录 junction、起 443）
  switch_official.ps1       切回官服（还原 DLL/插件/hosts/完整性 Low）
  apply_private.ps1         打补丁：优先用缓存成品 DLL，缺失才重建补丁链
  fix_integrity.ps1         完整性级别：private=Medium，official=Low
  plugins\                  BepInEx 插件：CefFix / HostRewrite / Trace / CacheRedirect
  patches\                  dnlib IL 补丁脚本（Neon 短路 / IAP / 登录兜底）

server\                     Python 服务端
  app.py                    HTTP(S) 入口、会话、批量分发
  dispatch.py               路由优先 → 否则回官方模板（新号会先清空玩家进度）
  protocol.py               protobuf + AES 信封
  rewards.py                **唯一发放出口**：先落库再回包
  state\player.py           存档：sections / user / progress / counters
  store\repo.py             SQLite 读写（含 save_sections_atomic 事务）
  routes\                   各接口处理器（56 个）
  tools\                    运维脚本：建档 / 备份 / 校验 / 审计
```

### 数据流要点

* 存档 = `server\state\bd2.sqlite3`，`section` 表按名字存 JSON，另有 `reward_log`（发奖幂等）、
  `user_flag`（dirty 标记）等语义表。
* 卡带在场景状态按 **packId 分槽**存于 `PackStates`：`{"21": {...}, "1": {...}}`。
* 货币真正生效的是 `ItemInfo` 里的条目（`Type 3`=免费钻、`Type 4`=金币），
  `user.Gold` 等字段客户端并不读。
* 新号判定靠 `progress._fresh`；为真时模板回退接口会清空玩家进度，避免读进官方账号数据。

---

## 4. 已完成并验证

* 新号严格幂等、零旧内容（`tools\new_account.py --verify`，基线哈希 `954b07f82a107a3f`）
* 发放必落库；任务进度与奖励同一事务（`tools\verify_persistence.py`）
* 任务奖励只发 QuestTable 基础档（与官方抓包逐项一致，`tools\verify_quest_rewards.py`）
* 卡带切换：批量子请求参数、按 packId 分槽、首进用客户端入口
* 管理台「重置存档」：本机校验 + 确认 + 事务化重建
* 启动器：非管理员不再误报，补丁链走缓存成品（6.2 秒完成）

---

## 5. 当前第一优先级：开场剧情 / 新手引导

**现象**：新档进游戏后直接可操控小人，没有序章演出，也没有「店长取名」弹窗。

**已知事实**：

* 取名弹窗是序章剧情时间轴里的一个 marker；前置开关
  `willPlayProlog`（`GameFieldManager.cs:6286`）为 false 时整段序章不播。
* 服务端侧 `MasterTitleInfo` / `MasterTitleInfoUpdate` 已接管：没设过名字就返回空，
  写入可持久化（`server\routes\mastertitle.py`）。
* 已修掉「首次进入新卡带下发 `MapId=0` 让客户端用自己入口」，但这只解决出生点，
  **还没有确认演出本身的触发条件**。

**建议排查路径**：

1. 新档实机进游戏，抓 `Player.log`，看 Touch to Start 之后有没有 timeline / 幕布相关日志；
2. 顺着 `willPlayProlog` 的判定逐项核对服务端下发值（卡带进度相关字段是否该非零）；
3. 检查 `PackInGameInfo.ClearQuestIds`、`TutorialInfo`、`PackInfo.ClearQuestCount`
   是否让客户端认为「序章已看过」。

---

## 6. 必须知道的坑（都踩过）

1. **请求带 `PackId`，服务端就必须用请求值**。用"当前卡带"会导致跨卡带 id 查表失败、
   直接 NRE 或 `DataNotFoundException`。新增路由后跑 `server\tools\audit_packid.py`。
2. **批量请求的每个子请求有自己的 `requestData`**，不能拿外层请求体代替。
3. **客户端对很多响应字段是无条件解引用的**（proto3 下空 message 会变成 null）。
   回包要么带合法结构，要么给非空兜底（`rewards.empty_bundle()`）。
4. **只回响应不落库 = 重启就丢**（历史上卡带首入的 150 钻石就是这么没的）。
5. **`store.connect(path=DB_PATH)` 的默认值在定义时求值**，改 `DB_PATH` 不生效；
   已改为运行时解析并支持 `BD2_STATE_DB`，写测试脚本时注意别写到真实存档。
6. **完整性级别**：`D:\Neowiz` 在自建服下必须是 Medium，否则客户端写不了缓存 → 黑屏；
   官服必须还原 Low，避免被检测。
7. **不要重命名/移动官方缓存目录**（`D:\Gamfs_BrownDust II`），隔离靠插件完成。

---

## 7. 验证命令（改完先跑这些，再实机）

```powershell
cd D:\BD2SelfHost\server
& $py tools\new_account.py --verify          # 建号幂等
& $py tools\verify_fresh.py                  # 存档无旧内容
& $py tools\verify_fresh_endpoints.py        # 模板回退接口无官方进度
& $py tools\verify_quest_rewards.py          # 任务奖励口径
& $py tools\verify_persistence.py            # 发放落库（沙箱副本，不动真实存档）
& $py tools\audit_packid.py                  # PackId 契约
& $py tools\state_backup.py check            # 存档完整性
```

---

## 8. 工作方式约定

* 中文回复、中文提交信息。
* 一次只推进一个功能；先给结论，再给证据（日志/命令输出/文件行号）。
* 遇到崩溃先去 `Player.log` 找真实异常与堆栈偏移，再定位，不要按现象猜。
* 需要反编译定位时，`tools\src\ildump.cs`（dnlib）能打印带 IL 偏移的指令，
  可把 `[0xXX]` 精确对到具体方法调用。
* 改动要能回滚；动客户端前先想清楚官服怎么还原。
