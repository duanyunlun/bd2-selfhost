# 登录链路取证：从 Neon 到 `LoginUser`

> 目的：把"打一个登录补丁"这件事拆到每一跳，说明**它改了什么、没改什么、为什么不会牵扯官服账号**。
> 所有结论都给出 `文件:行号`；反编译产物在 `Assets\Scripts\ILSpy\`，路径相对该目录。
> 标注「未复核」的条目是抓包/README 结论，未在闭源 DLL 里逐行确认。

---

## 0. 一句话结论

**登录 = 平台令牌（Neon）→ 游戏服换票（LoginUser）两步。**
补丁只短路**第一步**（让客户端以为平台登录成功、拿不到真令牌），
第二步照常发到我们自己的服务器，我们只认本地固定账号，**不校验、不转发任何令牌**。
因此不存在"用官服账号登录私服"或"把官服凭据发给第三方"的路径。

---

## 1. 全链路五跳

```
[0] IntroUI 启动
      └─ PlatformManager.AutoLogin / LogIn            ← 平台登录（Neon SDK）
[1] NeonSdk.Auth.AutoLoginAsync / GpgAutoLoginAsync   ← 闭源 SDK，HTTPS 到 global.neonapi.com
      └─ 返回 NeonAuthLoginResult.AccessToken         ← 平台令牌
[2] PlatformRuler.OnLoginSuccess：_accessToken = result.AccessToken
      └─ PlatformManager.AccessToken getter 暴露给业务层
[3] CommonPacket 组装 LoginUserRequest{ AccessToken = 上面那个令牌 }
      └─ PUT https://mt.bd2.pmang.cloud/LoginUser   ← 固定 Key 加密
[4] 服务端返回 LoginUserResponse.UserInfo.UserKey（32 字符）→ 之后所有业务包用它做 AES key
```

---

## 2. 逐跳证据

### 2.1 客户端入口

| 环节 | 位置 | 说明 |
|---|---|---|
| `PlatformManager.LogIn` | `gamfs/Platform/PlatformManager.cs:1041` | 参数 `(platform, onSuccess, onFail)`；内部调平台层 `ὥὫὭὠὢὮὨὪὦὧὣ.ὥὣὭὯὭὭὣὠὮὡὩ(...)` |
| `PlatformManager.AutoLogin` | `gamfs/Platform/PlatformManager.cs:1129` | 参数 `(onSuccess, onFail)`；内部调 `ὥὫὭὠὢὮὨὪὦὧὣ.ὩὪὫὡὫὮὥὭὪὥὫ(...)` |
| 平台层实现 | `ὯὡὭὦὥὩὧὡὬὪὤ.cs:1833` | `PlatformRuler.AutoLogin`，真正决定走哪条 Neon 登录分支 |
| 登录成功回调 | `ὯὡὭὦὥὩὧὡὬὪὤ.cs:1768-1795` | `OnLoginSuccess`：把 `result.AccessToken` 写进 `_accessToken`，同时记 `_memberId / _registNation / _isGuest / _platform` |
| 令牌读取口 | `gamfs/Platform/PlatformManager.cs:729-739` | `AccessToken` getter，返回 `_accessToken`，为空则 `string.Empty` |

### 2.2 调用的 SDK

`NeonSdk` 来自闭源 `Neo.Unity.Neon.dll`（91,648 B，反编译产物不在 ILSpy 里）。可确认的调用点：

| 分支 | 位置 | 调用 |
|---|---|---|
| GPG 自动登录（Windows 商店版） | `ὯὡὭὦὥὩὧὡὬὪὤ.cs:1845` / `:1851` | `NeonSdk.Auth.GpgAutoLoginAsync(accessToken)` |
| 普通自动登录 | `:1857` | `NeonSdk.Auth.AutoLoginAsync(failLogout)` |
| Firebase 自动登录 | `:1861` | `NeonSdk.Auth.AutoLoginByFirebaseAsync(failLogout)` |
| 邮箱登录 | `:323` | `NeonSdk.Auth.LoginByEmailAsync(...)` |
| Google/Apple Web | `:1593` / `:1599` | `NeonSdk.Auth.LoginByFirebaseGoogleWebAsync / AppleWebAsync` |
| 游客 | `:1605` | `NeonSdk.Auth.LoginByFirebaseGuestAsync` |

### 2.3 发起的 HTTP 请求

Neon SDK 的网络端点**不在** `Neo.Unity.Neon.dll` 的明文字符串里（只找到 `NeonHttp` / `NeonNetworkService` 等类名）。
抓包/README 结论（**未复核**）：

| 用途 | URL |
|---|---|
| Neon API 根 | `https://global.neonapi.com/api` |
| 自动登录 | `/accounts/v3/weblogin/autologin/gpg` |
| 换 token | `/message/token` |
| 埋点 | `/members/analytics` |
| 支付 | `/billing/v2/xsolla/auth` |

> 对我们来说这些 URL **不需要实现**：补丁短路后客户端根本不会发起这些请求。

### 2.4 令牌长什么样

真实令牌是**管道分隔的 6 段**（来自 fixtures 的 `MaintenanceInfo` 请求 `decoded.AccessToken`）：

```
455101960|5063|WEB|KR|8dc4abfacdfb1c567cd287caadb605319647a535|1796433306588
   ↑        ↑    ↑   ↑              ↑                              ↑
 memberId  appId 平台 国家         hex 串                      时间戳(ms)
```

客户端对它**零校验**：不验签、不解析、不判长度，只是原样塞进 `LoginUserRequest.AccessToken`
（`ὩὣὦὮὡὬὦὮὦὭὢ.cs:5374`）。所以服务端拿到空串也不影响流程。

### 2.5 令牌存储

| 存储点 | 位置 | 说明 |
|---|---|---|
| 内存 `_accessToken` | `ὯὡὭὦὥὩὧὡὬὪὤ.cs:1775` | 登录成功后赋值；进程退出即失效 |
| PlayerPrefs `StandaloneMemberAccessToken` | `ὯὡὭὦὥὩὧὡὬὪὤ.cs:1800-1831` | 仅给 **GPG 自动登录**用；读一次就 `DeleteKey`；内容用 `encryptionkey_standaloneforlogin` 加密，解出来是 `UserData{_memberId,_accessToken,...}` |
| PlayerPrefs `AccessToken` | `ὩὣὦὮὡὬὦὮὦὭὢ.cs:4434` / `DevEnvironment.cs:327` | 游戏侧调试入口读写；不是 Neon SDK 的存储 |

> 注意：这些键都只用于**本机客户端自己**，没有任何"回传官服"的逻辑。

### 2.6 游戏服登录（`LoginUser`）

| 环节 | 位置 | 说明 |
|---|---|---|
| 组装请求 | `ὩὣὦὮὡὬὦὮὦὭὢ.cs:5371-5389` | `Seq / AccessToken / MarketType / Version / LanguageType / LanguageSoundType / ScreenFixType / BundleOptionType / CountryCode / ResourceDownloadType / EnvInfo` |
| 令牌字段 | 同上 `:5374` | `AccessToken = PlatformManager.AccessToken`（protobuf **字段 2**，`Proto/Net/LoginUserRequest.cs`） |
| `EnvInfo` | `:5385-5388` | `IsLive = (TargetServer==LIVE)`、`UseSdk = true` |
| 加密 | `BDNetwork/NetworkManager.cs:1169-1175` | `LoginUser/JoinUser` 用固定 key `abcdefghijkrstuv024680wxyzlmnopq`（此时还没有 UserKey） |
| 响应 | `Proto/Net/LoginUserResponse.cs` | `UserInfo.UserKey`（`UserDBInfo` 字段 3，**必须 32 字节 ASCII**） |

> 服务端（我们）**完全不校验 AccessToken**，只按本地账号回 `UserInfo`。见 `routes/auth.py:login_user`。

---

## 3. `[4b]` 补丁到底改了什么

`offline/tools/patch_offline.ps1` 的 `[4b]` 是 IL 补丁：把 `PlatformManager.LogIn` / `AutoLogin`
的方法体替换成"直接调用 `onSuccess`"，然后让 `IntroUI` 继续走 `SendMaintenanceInfo(true)`。

### 3.1 被短路掉的

| 被跳过 | 后果 |
|---|---|
| `NeonSdk.InitAsync` / `NeonSdk.Auth.*` | 不初始化 Neon、不打开 WebView 登录页、**不发任何 `global.neonapi.com` 请求** |
| 平台令牌获取 | `_accessToken` 保持 `null` → `PlatformManager.AccessToken` 返回 `""` |
| GPG / Firebase 自动登录 | 不读 `StandaloneMemberAccessToken`，不向平台校验 |

### 3.2 没有被改的

| 保持不变 | 说明 |
|---|---|
| `IntroUI` 状态机 | 仍然按 `MaintenanceInfo → ServerInfo → LoginUser → Batch` 走 |
| 网络层 | 仍是 `NetworkManager.Send`，仍是 PUT + 双层 base64 + AES（`UserKey` 从我们服务器拿） |
| `LoginUserRequest` 结构 | `AccessToken` 字段照样存在，只是值为空串 |
| 其他所有业务接口 | 不受影响 |

### 3.3 为什么空令牌也能过

- 客户端侧：`AccessToken` 只是字符串透传，不校验（§2.4）。
- 服务端侧：我们的 `LoginUser` 不读 `AccessToken`，直接发本地账号。
- 因此**不需要**再打"AccessToken 返回常量"的补丁（那是备用方案 B）。

---

## 4. 官服隔离保证

> 结论：**打了补丁 + hosts 指向本地 + 用我们的服务端，客户端没有任何路径能连到官服，也不会把官服凭据发出去。**

| 层 | 机制 | 断在哪 |
|---|---|---|
| 1 | `[4b]` 短路 Neon | 平台登录请求（`global.neonapi.com`）根本不发 |
| 2 | hosts：`mt/api/dl.bd2.pmang.cloud → 127.0.0.1` | 游戏 HTTP 请求全部打到本机 |
| 3 | 我们的 `ServerInfo.GameServerInfo` 指向 `https://mt.bd2.pmang.cloud/` | 后续请求仍在本机 |
| 4 | 服务端不实现任何"转发到官服"的逻辑 | 即使收到令牌也无处可发 |

**操作规范（实机测试必须遵守）**

1. 测试前 `pwsh tools/enable_hosts.ps1`，确认三条域名解析到 `127.0.0.1`。
2. 只用**本地账号**（`OwnerIndex=32000001`，`Guest_32000001`）；**不要**在客户端里用官服账号登录 Neon
   ——补丁已经跳过 Neon，正常也登不进去。
3. 测试结束：`pwsh tools/disable_hosts.ps1` 恢复官方解析；`pwsh tools/restore_game.ps1` 还原 5 个 DLL。
4. 任何时候不要用官服账号的令牌手工填进 `LoginUser` 请求——虽然服务端不校验，但没必要把真实凭据写进日志。

**对官服账号的影响**：无。补丁只改本地客户端 DLL，不改账号数据；测试全程不向官服发请求；
还原 DLL + hosts 后，官方客户端行为与原来完全一致。

---

## 5. 未复核 / 风险

| # | 项 | 现状 | 影响 |
|---|---|---|---|
| 1 | Neon SDK 内部端点与签名算法 | 闭源 DLL，未反编译验证 | 补丁跳过，无影响 |
| 2 | `NeonConstants.Domain.Api` 真实值 | 只在闭源 DLL 内 | 同上 |
| 3 | 补丁后 `IntroUI` 是否还需要 `PlatformManager.IsLogin == true` | 未实机验证 | 若需要，补丁应同时把该属性置 true（方案 A'） |
| 4 | CEF WebView 白屏 | 社区服经验：若补丁没生效，客户端停在 WebView 等登录 | 看到白屏 = 短路没打上 |
| 5 | 空 `AccessToken` 是否触发客户端其他分支 | 未实机验证 | 若触发，退回方案 B（getter 返回常量） |

---

## 6. 怎么自己验证这份文档

```powershell
# 1) 确认补丁前是原始文件
pwsh tools/restore_game.ps1 -VerifyOnly

# 2) 看客户端有没有发 Neon 请求（测试时开着）
#    正常应只有 127.0.0.1 的连接，没有 global.neonapi.com

# 3) 看服务端日志里 LoginUser 的 Seq / errorType
#    [PUT] LoginUser  seq=    4   216B ->   xxxB   x.xms err=0 (session)

# 4) 确认 hosts 状态
Resolve-DnsName mt.bd2.pmang.cloud      # 实机测试时应为 127.0.0.1
```
