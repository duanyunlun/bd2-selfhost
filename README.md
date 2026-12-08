# BD2 自建服研究仓（BrownDust II Self-Host）

棕色尘埃2（Brown Dust II，PC 2.40.16）**单机自建服务端**与**GUI 一键启动器**仓库。

## 极简上手（推荐给不懂代码的朋友）

### 方式一：单文件即玩包 / 绿色免安装包（内置 Python，零环境依赖）
直接把打包好的 **`dist\BD2SelfHost-单文件版.exe`** 或 **`dist\BD2SelfHost-绿色免安装版.zip`** 发给朋友，无需安装 Python 或任何运行库：
1. **单文件版**：双击 `BD2SelfHost-单文件版.exe`，首次运行会自动释放独立环境到 `%LocalAppData%\BD2SelfHost\app` 并弹出启动器。
2. **绿色免安装版**：解压任意目录后双击 `BD2Launcher.exe`。
3. 如未自动识别到游戏目录，点一次「打开自建服客户端」时会自动弹窗选择包含 `BrownDust II.exe` 的文件夹，随后一键完成证书信任与双模式存档隔离（弹出管理员授权请点「是」）并进入游戏。

### 方式二：在本仓库直接运行
直接运行根目录下的图形化启动器 **`BD2Launcher.exe`**（或点击界面内「创建桌面快捷方式」），即可完成全部操作：

1. **环境自检与一键初始化**（首次换新电脑时执行一次）：在启动器点 **「环境自检与设置」->「一键初始化 / 修复环境」**，自动识别游戏路径、导入本地证书、建立双模式存档隔离、修正目录权限。
2. **三大核心按钮**：
   - **打开自建服客户端**：自动切换自建服补丁与独立存档、启动本地服务端 `443/8899` 并打开游戏。
   - **打开官服客户端**：自动还原原版官方 DLL 并切回官服存档，不影响官服更新与登录。
   - **服务端管理后台**：自动启动服务端并在浏览器打开 `http://127.0.0.1:8899/admin`（改存档/发邮件/调抽卡/开活动/解锁全卡带）。

如需重新编译启动器或重新生成朋友发行包：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File launcher\build.ps1          # 仅编译 BD2Launcher.exe
powershell -NoProfile -ExecutionPolicy Bypass -File launcher\build_release.ps1  # 生成单文件 EXE 与免安装 ZIP
```

---

## 目录结构

```
D:\BD2SelfHost\
├─ server\              自建服务端（Python，HTTPS 443，调试台 8899）
│   ├─ app.py           入口（ThreadingHTTPServer）
│   ├─ routes\          按业务域拆分的接口实现
│   ├─ store\           SQLite 存储层（schema/repo/migrate）
│   ├─ data\templates\  官方响应字节模板（161 个）
│   ├─ data\profile\    官方响应解码样本
│   ├─ state\           运行状态 bd2.sqlite3（不进 git）
│   ├─ docs\            PROGRESS / LOGIN_CHAIN / DYNAMIC_COVERAGE / RUNBOOK
│   └─ tools\           自测与运维脚本（golden/fresh_boot/scan_templates…）
│
├─ client\              客户端侧全部改动（可回滚）
│   ├─ patches\         IL 补丁脚本（dnlib）：Neon 短路 / IAP / 登录兜底 / 令牌
│   ├─ plugins\         BepInEx 插件源码与编译产物（BD2CefFix、抓包插件）
│   ├─ tools\           启动、点击、DPI 辅助脚本
│   ├─ env\             hosts / 代理 备份
│   └─ scratch\         临时分析脚本
│
├─ docs\                项目文档（协议、交接、评估结论）
│   └─ eval\            早期评估阶段文档
│
├─ data\
│   ├─ fixtures\        每接口官方 JSON 样本（169 个，不进 git）
│   └─ protocol\        协议清单 / 资源清单
│
├─ analysis\            导出的游戏数据表 QuestTable/CharTable 等（不进 git）
├─ decompiled\          ILSpy 反编译源码（不进 git，参考用副本在 D:\Work\Unity\...）
├─ cdn\
│   ├─ official\        官方资源镜像（16 GB，客户端 CDN 根目录，不进 git）
│   ├─ local-flat\      旧版扁平命名镜像（备用，不进 git）
│   └─ offline_cdn\     早期离线模式资源（不进 git）
├─ backups\             DLL / 客户端 / 账号存档备份（不进 git）
├─ legacy\              历史方案归档（offline / webfix / server-v1）
├─ tools\bin\           dnlib 等第三方工具
└─ _trash\              待删（社区服遗留）
```

**游戏本体不在本仓**：`D:\Neowiz\Browndust2\BrownDust2_10000002`（移动会破坏缓存路径，故保持原位）。

---

## 运行自建服

```powershell
# 1) 服务端（HTTPS 443；调试台 http://127.0.0.1:8899/admin）
cd D:\BD2SelfHost\server
python -u app.py --tls --port 443

# 2) 客户端前置（每次切换客户端状态后执行）
pwsh D:\BD2SelfHost\client\patches\patch_only_neon.ps1   # Neon 登录短路
pwsh D:\BD2SelfHost\client\patches\patch_iap.ps1         # 内购接口立即成功
pwsh D:\BD2SelfHost\client\patches\patch_login_bypass.ps1 # AES key 兜底（登录前置）

# 3) 网络：hosts 指向本机
pwsh D:\BD2SelfHost\server\tools\enable_hosts.ps1
#    系统代理必须关闭（否则 Hiddify 远端解析会绕过 hosts）

# 4) 启动客户端
explorer.exe "D:\Neowiz\Browndust2\BrownDust2_10000002\BrownDust II.exe"
```

一键自检：

```powershell
python D:\BD2SelfHost\server\tools\golden_test.py          # 模板比对
python D:\BD2SelfHost\server\tools\fresh_boot_check.py     # 新号引导链路
python D:\BD2SelfHost\server\tools\scan_templates.py       # 跨包模板污染扫描
```

---

## 关键结论（踩过的坑）

| 主题 | 结论 |
|---|---|
| 线路格式 | `PUT /<Endpoint>`，body = Base64(protobuf)；响应 `data = Base64(AES-256-CBC(Base64(protobuf)))`，IV 全 0 |
| 固定密钥 | `LoginUser` / `JoinUser` 用 `abcdefghijkrstuv024680wxyzlmnopq`，其余用 `UserKey` |
| 空消息陷阱 | proto3 空消息序列化为 0 字节 → 客户端解析为 null → NRE。**必须填内容** |
| 新号初始 | `CharInfo` = 官方 5 角色（卡森/黎迪雅/莉兹内/比阿特丽丝/威格）；`DeckInfo` 初始为空，客户端自己补 5 人并 `DeckSave` |
| 引导主控 | 场上"小人"由**引导/演出**决定，与 `DeckInfo` 无关；塞拉德尔/店长都会错 |
| 150 钻石 | 来自 `PackInGameInfo.RewardInfoBundle`（不是 PackPreviewInfo），需幂等 |
| 地图激活 | `ActiveMap` 是**写接口**，要 upsert 到 `MapActiveInfo` |
| 代理 | 系统代理开启时浏览器/游戏走 Hiltify，**远端 DNS 解析会绕过 hosts** → 必须关闭系统代理 |
| 登录 -8 | `NetworkManager` 发送状态机里 `AESEncrypt256(key="")` 抛异常被 catch 成 `-8`；`patch_login_bypass.ps1` 兜底固定密钥 |

---

## 状态

- 服务端：110 个接口，动态 54 / 模板 56（见 `server\docs\DYNAMIC_COVERAGE.md`）
- 客户端：官方原版 + 3 个 IL 补丁（哈希见 `client\patches` 各脚本输出），BepInEx 仅保留 `BD2CefFix`
- 已知未解：引导期「卡幕布」（`willPlayProlog` 剧情演出）、战斗流程未在真机验证

---

## 回滚

```powershell
# 客户端还原官方原版
pwsh D:\BD2SelfHost\server\tools\restore_game.ps1
# 或
Copy-Item D:\BD2SelfHost\backups\original-managed\Assembly-CSharp.dll `
          "D:\Neowiz\Browndust2\BrownDust2_10000002\BrownDust II_Data\Managed\" -Force
```
