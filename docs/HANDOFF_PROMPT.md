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
D:\Work\Unity\UnitySandbox2022\Assets\Scripts\ILSpy\   客户端源码反编译（参考用）

## 客户端当前状态
- DLL = 98209821（官方原版 1F4C8DDE → Neon 短路 → IAP → 登录 AES key 兜底）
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
1. 【本轮未验证】BD2Trace 刚做好：会话目录名 official-/private-<时间>，
   traffic.jsonl 记录 req/resp/send/recv。实测只抓到 StateCheckInfoJson 两条就停止，
   客户端没继续请求，15:52:27 系统事件日志是 Application Hang（主线程卡死被关）。
   已确认服务端 443 正常（curl 返回 53B），客户端也确实把 StateCheckInfoJson 发到了服务端。
   下一步：BD2Trace 的 DownloadHandler.text 钩子没挂上（hooks=6，应为 7），
   所以没有 resp 记录，无法判断客户端是否读到了响应；先把这个钩子修好再复现。
2. ~~session.json 末尾有多余逗号~~ 已修（BD2Trace.cs，2026-12-06）。
3. 待做：CDN 缓存直读（按 bundle 文件名里的 32 位哈希去 D:\Gamfs_BrownDust II\<h1>\<hash>\__data 取，
   这样官服更新后自建服自动用新资源，无需重建镜像）。
4. 待做：引导期「卡幕布」（willPlayProlog 剧情演出）、战斗流程真机验证。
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
