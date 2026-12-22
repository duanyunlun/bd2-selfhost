# 切换到「自建服」状态
#
#   pwsh client\switch_private.ps1
#
# 做的事：
#   1) 停游戏（先正常关闭，让 PlayerPrefs 落盘）
#   2) 跨模式时：把当前模式的 PlayerPrefs 存进 client\profiles\<当前模式>\
#   3) 打客户端补丁（Neon 短路 / IAP / 登录兜底）+ 部署自建服插件
#   4) 跨模式时：恢复自建服的 PlayerPrefs（先删键再导入）
#   5) 把 LocalLow 数据目录 junction 指向 client\state\private（官服的数据一个字节都不碰）
#   6) 启动服务端 443（域名改写由 BD2HostRewrite 插件负责，不动 hosts）
#
# 注意：完全不改系统代理设置（Hiddify 由你自己控制）
param(
  [switch]$NoServer,
  [switch]$SkipSync,
  [string]$GameDir = ''
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'env_config.ps1')
$Root    = Get-BD2Root
$PsExe   = Get-BD2PsExe
$GameDir = Get-BD2GameDir -Explicit $GameDir
. (Join-Path $Root 'client\profile_lib.ps1')

Stop-Game

$current  = Get-CurrentMode
$crossing = ($current -ne 'private')
Write-Host ("=== 当前模式: {0} ===" -f $current)

if ($crossing) {
  Write-Host '=== 1) 保存当前模式的 PlayerPrefs ==='
  if ($current -in @('official', 'private')) { Save-Profile $current }
  else { Write-Host ("  [!] 当前模式未知（{0}），跳过保存" -f $current) }
} else {
  Write-Host '=== 1) 已经在自建服，跳过保存（不覆盖官服档）==='
}

Begin-ModeSwitch -FromMode $current -ToMode 'private'

Write-Host '=== 1.5) 完整性: 游戏目录提到 Medium（仅自建服需要）==='
Invoke-BD2SubScript -PsExe $PsExe -ScriptPath (Join-Path $Root 'client\fix_integrity.ps1') -ScriptArgs @('-Mode', 'private', '-GameDir', $GameDir)

Write-Host '=== 2) 应用自建服客户端补丁 ==='
Invoke-BD2SubScript -PsExe $PsExe -ScriptPath (Join-Path $Root 'client\apply_private.ps1') -ScriptArgs @('-GameDir', $GameDir) -TailLines 12

if ($crossing) {
  Write-Host '=== 3) 恢复自建服的 PlayerPrefs ==='
  Restore-Profile 'private'
} else {
  Write-Host '=== 3) 已经在自建服，保留当前存档 ==='
}

Write-Host '=== 4) 切换数据目录 ==='
Set-StateDir 'private'
# 资源缓存隔离由 BepInEx 插件 BD2CacheRedirect 在运行时完成（不碰官服缓存目录）

if (-not $SkipSync) {
  $cfg = Get-BD2LauncherConfig
  if ($cfg.skip_hotfix_sync) {
    Write-Host '=== 4.5) 已配置跳过热更同步 (skip_hotfix_sync=true) ==='
  } else {
    Write-Host '=== 4.5) 增量同步官服非 DLL 热更内容（配置表/资源/音频）==='
    $pySync = Get-BD2PythonExe
    $syncScript = Join-Path $Root 'server\tools\sync_official_hotfix.py'
    if ($pySync -and (Test-Path $syncScript)) {
      $prevEA = $ErrorActionPreference
      $ErrorActionPreference = 'Continue'
      $env:BD2_GAME_DIR = $GameDir
      $CacheDir = Get-BD2CacheDir -GameDir $GameDir
      if ($CacheDir) { $env:BD2_CACHE_DIR = $CacheDir }
      $env:PYTHONUTF8 = '1'
      $env:PYTHONIOENCODING = 'utf-8'
      & $pySync -X utf8 $syncScript --restart-server 2>&1 | ForEach-Object { "  $_" }
      $syncExit = $LASTEXITCODE
      $ErrorActionPreference = $prevEA
      if ($syncExit -eq 3) {
        Write-Host '  [!] 检测到官服已更新客户端本体/DLL，跳过自动热更同步（保留当前自建服快照）' -ForegroundColor Yellow
      } elseif ($syncExit -ne 0) {
        Write-Host ("  [!] 自动热更同步返回退出码 {0}，继续使用现有自建服配置表与资源" -f $syncExit) -ForegroundColor Yellow
      }
    }
  }
}

if (-not $NoServer) {
  Write-Host '=== 5) 启动服务端 443 ==='
  $prevEA = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  try {
    & $PsExe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Root 'server\server_ctrl.ps1') -Action start 2>&1 |
      ForEach-Object { "  $_" }
    $srvExit = $LASTEXITCODE
  } finally {
    $ErrorActionPreference = $prevEA
  }
  if ($srvExit -ne 0) {
    Write-Host ("  [!] 服务端启动检查未通过 (exit={0})，请查看 server\logs\stderr443.log" -f $srvExit) -ForegroundColor Yellow
  }
}

try {
  $inetKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings'
  if (Test-Path -LiteralPath $inetKey) {
    $inetProp = Get-ItemProperty -LiteralPath $inetKey -ErrorAction SilentlyContinue
    if ($inetProp -and ([int]($inetProp.ProxyEnable) -eq 1)) {
      $poText = if ($null -ne $inetProp.ProxyOverride) { [string]$inetProp.ProxyOverride } else { '' }
      $poTokens = @($poText -split ';' | ForEach-Object { $_.Trim().ToLowerInvariant() } | Where-Object { $_ })
      if (($poTokens -notcontains 'localhost') -and ($poTokens -notcontains '<local>')) {
        $psvr = if ($null -ne $inetProp.ProxyServer) { [string]$inetProp.ProxyServer } else { '' }
        Write-Host ("  [!] 检测到系统代理已开启 ({0})，且 ProxyOverride 缺少 localhost / <local>。" -f $psvr) -ForegroundColor Yellow
        Write-Host '      若登录超时，可按需运行：pwsh server\tools\ensure_proxy_bypass.ps1 -Domains localhost,127.*,<local>' -ForegroundColor Yellow
        Write-Host '  [!] System proxy is enabled without localhost/<local> in ProxyOverride.' -ForegroundColor Yellow
        Write-Host '      If login times out, run: pwsh server\tools\ensure_proxy_bypass.ps1 -Domains localhost,127.*,<local>' -ForegroundColor Yellow
      }
    }
  }
} catch { }

Complete-ModeSwitch -FromMode $current -ToMode 'private'

Write-Host ''
Write-Host '已切换到自建服状态。启动客户端即可游玩。'
Write-Host '切回官服: pwsh client\switch_official.ps1'
