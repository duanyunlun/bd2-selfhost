# 交接提示词（新会话开场用）

> 用途：在新会话里贴下面这段，即可接手本仓库的后续工作。

---

## 提示词正文

```
你在 D:\BD2SelfHost 这个 git 仓库里继续开发「棕色尘埃2（Brown Dust II）自建服」。

## 项目目标
官方 PC 客户端（2.40.16）+ 自建 Python 服务端，实现单机游玩全部内容。
登录/支付/抽卡等联网功能不是目标，可以绕过或简化为本地实现。

## 硬性规范（必须遵守）
1. 原版客户端必须能一键还原：我们只改「让客户端走自建服」所需的 DLL 与插件，
   其余文件一律不动。还原脚本 client\restore_original.ps1（-Verify 只校验）。
2. 每轮只做一个功能点，等用户真机验证通过后，才 git commit + push 到远端私有仓库。
3. 网络基础：用户自己在 Hiddify 里配好系统代理与 bypass，**不要改系统代理设置**。
   自建服的方案是客户端插件把官服域名改写成 localhost（BepInEx\plugins\BD2HostRewrite），
   不依赖 hosts/DNS/代理。
4. 游戏资源（CDN）绝不入库。配置里只有本地路径：
   server\config\server.json → cdn.root_dir = D:\BD2CDN
   （与 D:\Gamfs_BrownDust II 官服缓存硬链接，官服更新后需同步）
5. 官服与自建服的状态必须隔离：client\switch_official.ps1 / client\switch_private.ps1
   用 client\profiles\{official,private} 切换 PlayerPrefs + LocalLow\Neo。
   profiles 含令牌，已在 .gitignore 中。
6. 每次启动游戏都要有抓包日志（官服/自建服都抓）：BepInEx 插件 BD2Trace，
   输出到 游戏目录\BepInEx\plugins\BD2Trace\traffic\{official|private}-<时间>\traffic.jsonl。

## 目录
D:\BD2SelfHost\
  server\            自建服（Python3.12，stdlib ThreadingHTTPServer，HTTPS 443，调试台 8899）
    app.py routes\ store\（SQLite）data\templates\（官方响应模板）docs\ tools\
  client\
    patches\         IL 补丁：patch_only_neon / patch_iap / patch_login_bypass
    plugins\         BepInEx 插件源码：BD2CefFix / BD2HostRewrite / BD2Trace
    apply_private.ps1 / restore_original.ps1 / switch_official.ps1 / switch_private.ps1
    manifest.json    官方原版哈希清单
  docs\              协议与评估文档
  data\fixtures\     官方响应样本（169 个，不入库）
  analysis\          游戏数据表导出（不入库）
  decompiled\src\    源码反编译产物（tools\decompile_client.ps1 生成）
  backups\           DLL/客户端/账号备份
  tools\bin\         dnlib / dnSpy 等（不入库）
D:\Neowiz\Browndust2\BrownDust2_10000002\   游戏本体（保持原位）
D:\BD2CDN                                    CDN 镜像（服务端唯一来源）
D:\Gamfs_BrownDust II                        官服缓存（16GB，Unity 内容寻址）
client\state\{official,private}              按模式隔离的游戏数据（.gitignore 挡住；LocalLow 是指向它的 junction）
D:\Work\Unity\UnitySandbox2022\Assets\Scripts\ILSpy\   客户端源码反编译（参考用）

## 客户端当前状态
- DLL = ADFF5F54（官方原版 1F4C8DDE → Neon 短路 → IAP → 登录 AES key 兜底）；哈希基准在 manifest.json 的 current_patched
- 插件按模式部署（client\deploy_plugins.ps1）：
  自建服 private = BD2CefFix + BD2HostRewrite + BD2Trace；
  官服 official = 仅 BD2Trace（HostRewrite 必须移走，否则官服域名被改写成本地）
- 官服抓包不需要改官方 DLL：BepInEx 是 winhttp.dll + doorstop 进程级注入，
  插件运行时用 Harmony patch；DLL 还原成原版后 BD2Trace 照样加载。
  官服抓包前还要 client\switch_official.ps1 里的 disable_hosts（hosts 里那 3 条 127.0.0.1）
- 服务端 config: public.base_url = https://localhost/，cdn.root_dir = D:\BD2CDN
- 存档（SQLite state\bd2.sqlite3）：5 角色（卡森/黎迪雅/莉兹内/比阿特丽丝/威格）、
  队伍 5 槽、pack=21、MapId=211、QuestInfo=[1]

## 已知问题 / 下一步
1. ~~自建服卡在引导登录页 / intro_server_info_timeout~~ 已解决（2026-12-06）：
   根因是 patch_only_neon.ps1 默认的 -Original 指向已不存在的 D:\Neowiz\BD2_original_managed\，
   apply_private.ps1 又不检查退出码，于是 Neon 短路补丁每次都被静默跳过，
   DLL 实际只有 IAP + 登录兜底。修的：默认路径改到 backups\original-managed，
   apply_private 现在任一补丁失败就抛错；哈希基准改从 manifest.json 的 current_patched 读。
   现在自建服启动 → 自动登录 UID=32000001 → TOUCH TO START，全程零操作。
2. ~~session.json 末尾有多余逗号~~ 已修（BD2Trace.cs，2026-12-06）。
3. 待做：CDN 缓存直读（按 bundle 文件名里的 32 位哈希去 D:\Gamfs_BrownDust II\<h1>\<hash>\__data 取，
   这样官服更新后自建服自动用新资源，无需重建镜像）。
4. ~~点 Touch to Start 后卡黑屏（pack 加载不动）~~ 已解决（2026-12-06）：根因是完整性级别，
   见下面「完整性级别」一节。现在 pack 能加载完（日志到 fb_068_pack_enter_complete）并进入场景。
   待做：引导期剧情演出（willPlayProlog）、战斗流程真机验证。
5. 抓包解码工具 tools\trace_decode.py 尚未实现（base64→AES→protobuf）。

## 常用命令
cd D:\BD2SelfHost\server; python -u app.py --tls --port 443          # 起服务端
pwsh D:\BD2SelfHost\client\launch.ps1 -Mode official|private          # 切模式 + 启动游戏（桌面快捷方式指向它）
pwsh D:\BD2SelfHost\client\switch_private.ps1                        # 切自建服（打补丁+插件+起服务）
pwsh D:\BD2SelfHost\client\switch_official.ps1                       # 切官服（原版 DLL+只留 Trace+隔离状态）
pwsh D:\BD2SelfHost\client\restore_original.ps1 -Verify              # 只校验原版性
pwsh D:\BD2SelfHost\client\restore_original.ps1                      # 彻底还原（连 BepInEx 一起移走）
pwsh D:\BD2SelfHost\client\deploy_plugins.ps1 -Mode private|official # 按模式部署插件（-DryRun 预览）
pwsh D:\BD2SelfHost\client\plugins\build.ps1 [名字]                  # csc 编译插件
pwsh D:\BD2SelfHost\client\create_shortcuts.ps1                      # 重建桌面两个快捷方式
python D:\BD2SelfHost\server\tools\golden_test.py                    # 模板回归
python D:\BD2SelfHost\server\tools\fresh_boot_check.py               # 新号链路
explorer.exe "D:\Neowiz\Browndust2\BrownDust2_10000002\BrownDust II.exe"   # 启动客户端（必须用 explorer）

## 两种模式（桌面快捷方式）
- 「棕色尘埃2 官服」（蓝图标 官）= 原版 DLL 1F4C8DDE + 仅 BD2Trace 抓包，不启动本地服务端
- 「棕色尘埃2 自建服」（绿图标 自）= 补丁 DLL 98209821 + 三插件 + 本地 443 服务端
- 两个快捷方式都会先校验 DLL 哈希，不符就报错停住，不会带着错状态启动
- launch.ps1 启动前会打印当前模式横幅，肉眼可确认
- hosts 不再使用（2026-12-06 已清空并备份到 backups\hosts.bak-*），域名改写全靠 BD2HostRewrite

## 状态隔离（2026-12-06 起）
- **唯一的破坏性修改**是对官方 DLL 打补丁；其余都不碰官服。
- PlayerPrefs（HKCU\Software\Gamfs\BrownDust II）：跨模式时快照到 client\profiles\<模式>\playerprefs.reg，
  切回时「先删键再导入」（reg import 是合并语义，不删会串档）。同模式切换不写档。
- LocalLow 数据：`%USERPROFILE%\AppData\LocalLow\Gamfs\BrownDust II` 是 junction，
  按模式指向 client\state\official / client\state\private —— 缓存/日志/Neo 会话物理分开，
  自建服目录里没有任何官服账号数据（已剥掉 neon_access_token / neon_udid / user_id / 32010837:* 等）。
- 公共实现：client\profile_lib.ps1；一次性迁移：client\migrate_state.ps1（已执行过，别重复跑）
- 回退物理隔离：删掉 junction，把 client\state\official 搬回 LocalLow 原路径即可。

## 排障入口
- 客户端日志: %USERPROFILE%\AppData\LocalLow\Gamfs\BrownDust II\Player.log
- BepInEx 日志: 游戏目录\BepInEx\LogOutput.log
- 抓包: 游戏目录\BepInEx\plugins\BD2Trace\traffic\<mode>-<时间>\traffic.jsonl
- 服务端: D:\BD2SelfHost\server\logs\requests-*.jsonl 与 stdout443.log

## 工作方式
- 用户负责操作游戏，你负责改代码、起环境、查日志；改完让用户验收。
- 启动游戏前确认：没有子代理在改代码、443 没被占用、DLL 哈希与预期一致。
- 协议细节优先查客户端源码（ILSpy 目录），不要凭猜。
```

---

## 使用说明

1. 新开一个会话，把上面代码块整段贴进去。
2. 新会话的工作目录设为 `D:\BD2SelfHost`。
3. 若本轮有未完成项，先在提示词末尾补充"当前正在做什么"。

## 完整性级别（2026-12-06，必读）
- 发行方把整个 `D:\Neowiz` 打上了 **Low Mandatory Level**；Windows 下「进程完整性 = min(父进程, exe 标签)」，
  所以 `BrownDust II.exe` 永远是**低完整性进程**，写不进任何 Medium 目录。
- 后果：`Player.log` 建不出来、bundle 缓存 `D:\Gamfs_BrownDust II` 写不进去、资源加载永远
  `ConnectionError : Request timeout`（看起来像网络问题，其实是权限）。
- **按模式切换（必须）**：`D:\Neowiz` 的完整性属于「自建服专属配置」——
  自建服必须是 Medium（否则进不了游戏），官服必须还原成发行方默认的 Low（防止被反作弊侧检测）。
- switch_private.ps1 / switch_official.ps1 会自动调用
  `client\fix_integrity.ps1 -Mode private|official` 完成切换；
  `client\state\{official,private}` 始终保持 Low（向下写总是允许，两种模式都写得进）。
- 需要管理员：launch.ps1 会先 `-Check`，标签不匹配且当前非管理员时自动提权（弹一次 UAC）；
  同模式重复启动不会弹。
- 手动：`pwsh client\fix_integrity.ps1 -Mode private|official`、`-Check`、`-Mode official`（= -Revert）。
- 官服启动器更新/重装会把标签打回 Low，症状会复现（进游戏卡黑屏 + 满屏 Request timeout），重跑一次即可。

## 本机账号与存档机制（2026-12-06 梳理）

### 账号
- **固定单账号**：`server\config\server.json` 的 `auth.owner_index = 32000001`、
  `user_id = Guest_32000001`、`user_key = 0123...`（32 hex）。
- 服务端按 `owner_index` 找账号，找不到就建。客户端身份不参与判定
  （Neon 登录已被补丁短路），所以换客户端存档/清 LocalLow 都**不会**变成新号。
- 账号记录在 `server\state\users.json`（`UserStore`），只存 OwnerIndex/UserId/UserKey/时间戳；
  删掉它会按配置重建同一个号（owner_index 不变），不影响 SQLite 里的进度。

### 存档
- 进度全在 `server\state\bd2.sqlite3`（SQLite，WAL 模式）：
  - `account`      账号主记录（owner_index / last_play_pack / position）
  - `section`      26 个分节 JSON：CharInfo(角色) / ItemInfo(道具) / CostumeInfo(服装) /
                   EquipInfo / DeckInfo / PackInGameInfo(任务+坐标+地图激活) /
                   TutorialInfo(已过教程) / progress(cleared_quests) / user(槽位+货币) …
  - `quest` / `pack_progress` / `map_active`  语义化表（当前未使用，进度在同名 section 里）
  - `user_flag`    一次性标记（`_dirty` = 哪些 section 被定制过，不是"未保存"）
  - `reward_log`   幂等发奖记录
- 写入时机：每次 `mark_dirty()` / `save()` 都立即 commit 到 SQLite，不是退出时才写。
- 重启继承已验证：任务 1→2、坐标 `MapId=211 (-8.6, 2.9, 9.0)`、`cleared_quests=[1]`
  在关游戏 + 停服务端 + checkpoint 后完整保留，重启后原地续玩。
- `player.seed()` 是**只补不改**的（`if ep in sections: continue`），重启不会覆盖已有进度。

### 备份（防丢档）
- 工具：`python server\tools\state_backup.py backup|list|verify|restore|check|checkpoint`
- 服务端**每次启动自动备份**一份到 `backups\state\<时间>-boot\`（保留最近 20 份），
  启动横幅会打印「存档已备份 + 账号/pack/角色/道具/服装」。
- 备份用 SQLite `backup()` API（会合并 WAL），**不是裸拷文件**；
  裸拷 `bd2.sqlite3` 会漏掉还在 `-wal` 里的进度（实测 WAL 曾达 262KB > 主库 120KB）。
- 退出时（atexit / SIGTERM / 最终 finally）自动 `wal_checkpoint(TRUNCATE)`。
  注意：`Stop-Process -Force` 属于硬杀，钩子跑不到，WAL 会残留 → 之后跑
  `python tools\state_backup.py checkpoint` 收一下即可（不跑也不丢数据，下次备份会合并）。
- 手动备份/恢复：
  `python tools\state_backup.py backup`、`... restore <目录名>`
  （restore 会先自动备份当前档，再覆盖，可逆）。
- `tools\reset_state.ps1` 已改为**清空前强制备份+校验**，失败就中止；不再指向废弃的 `player.json`。

### 资源缓存与官服的隔离
- 自建服专属缓存：`client\state\private\BundleCache`。
- 由插件 `BD2CacheRedirect` 在运行时把 `AppManager.TryChangeCaching(path)` 的参数改写过去。
  原因：`IntroUI::CheckPCInstallation` 优先用盘符级共享缓存 `D:\Gamfs_BrownDust II`，
  只要该目录存在就无视 PlayerPrefs 配置 —— 不拦截就会把自建服资源写进官服缓存。
- **不改名、不移动、不改权限**官服缓存目录；该插件只在自建服模式部署（官服只留 BD2Trace）。
- 实测：隔离后自建服运行期间，`D:\Gamfs_BrownDust II` 写入 0 个文件。