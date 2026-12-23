# 切换到「官服」状态
#
#   pwsh client\switch_official.ps1
#
# 做的事：
#   1) 停游戏（先正常关闭，让 PlayerPrefs 落盘）
#   2) 跨模式时：把当前模式的 PlayerPrefs 存进 client\profiles\<当前模式>\
#   3) 还原官方原版 DLL + 只保留 BD2Trace 插件（其余插件移走）
#   4) 跨模式时：恢复官服的 PlayerPrefs（先删键再导入）
#   5) 把 LocalLow 数据目录 junction 指向 client\state\official（自建服的数据一个字节都不碰）
#   6) 检查 hosts 没有被写成本机重定向
#
# 注意：完全不改系统代理设置（Hiddify 由你自己控制）
param(
  [string]$GameDir = '',
  [switch]$Clean
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'env_config.ps1')
$Root    = Get-BD2Root
$PsExe   = Get-BD2PsExe
$GameDir = Get-BD2GameDir -Explicit $GameDir
. (Join-Path $Root 'client\profile_lib.ps1')

Stop-Game

$current  = Get-CurrentMode
$crossing = ($current -ne 'official')
Write-Host ("=== 当前模式: {0} ===" -f $current)

if ($crossing) {
  Write-Host '=== 1) 保存当前模式的 PlayerPrefs ==='
  if ($current -in @('official', 'private')) { Save-Profile $current }
  else { Write-Host ("  [!] 当前模式未知（{0}），跳过保存" -f $current) }
} else {
  Write-Host '=== 1) 已经是官服，跳过保存（不覆盖自建服档）==='
}

Begin-ModeSwitch -FromMode $current -ToMode 'official'

Write-Host '=== 1.5) 完整性: 确保游戏目录为 Medium（避免低完整性写不进官服缓存卡黑屏）==='
Invoke-BD2SubScript -PsExe $PsExe -ScriptPath (Join-Path $Root 'client\fix_integrity.ps1') -ScriptArgs @('-Mode', 'official', '-GameDir', $GameDir)

Write-Host '=== 2) 还原官方原版客户端 ==='
if ($Clean) {
  Invoke-BD2SubScript -PsExe $PsExe -ScriptPath (Join-Path $Root 'client\restore_original.ps1') -ScriptArgs @('-GameDir', $GameDir) -TailLines 8
  Write-Host '=== 2.5) 纯净模式 (-Clean)：已移走 BepInEx 注入产物 ==='
} else {
  Invoke-BD2SubScript -PsExe $PsExe -ScriptPath (Join-Path $Root 'client\restore_original.ps1') -ScriptArgs @('-KeepTrace', '-GameDir', $GameDir) -TailLines 8
  Write-Host '=== 2.5) 插件集合: 只留 BD2Trace（官服抓包，不劫持域名）==='
  Invoke-BD2SubScript -PsExe $PsExe -ScriptPath (Join-Path $Root 'client\deploy_plugins.ps1') -ScriptArgs @('-Mode', 'official', '-GameDir', $GameDir)
}

if ($crossing) {
  Write-Host '=== 3) 恢复官服的 PlayerPrefs ==='
  Restore-Profile 'official'
} else {
  Write-Host '=== 3) 已经是官服，保留当前存档（含自动登录设置）==='
}

Write-Host '=== 4) 切换数据目录 ==='
Set-StateDir 'official'
# 官服模式下 BD2CacheRedirect 插件不部署，缓存行为与原版一致

Write-Host '=== 4.5) 检查官服 Addressables 目录是否陈旧 ==='
$offAddrDir = Join-Path (Get-StateTarget 'official') 'com.unity.addressables'
$offCat = Join-Path $offAddrDir 'catalog_alpha.json'
$saCat = Join-Path $GameDir 'BrownDust II_Data\StreamingAssets\aa\catalog.json'
if ((Test-Path -LiteralPath $offCat) -and (Test-Path -LiteralPath $saCat)) {
  try {
    $offInfo = Get-Item -LiteralPath $offCat
    $saInfo = Get-Item -LiteralPath $saCat
    if (($offInfo.Length -lt $saInfo.Length) -and (($saInfo.LastWriteTimeUtc - $offInfo.LastWriteTimeUtc).TotalHours -gt 24)) {
      $staleDir = Join-Path $offAddrDir ('_stale_backup_' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
      New-Item -ItemType Directory -Force -Path $staleDir | Out-Null
      foreach ($catName in @('catalog_alpha.json', 'catalog_alpha.hash', 'file.json')) {
        $srcCat = Join-Path $offAddrDir $catName
        if (Test-Path -LiteralPath $srcCat) {
          Move-Item -LiteralPath $srcCat -Destination (Join-Path $staleDir $catName) -Force
        }
      }
      Write-Host ("  [!] 检测到旧版 Addressables 缓存目录，已归档至 {0}（启动官服将使用新版内置目录并重新拉取热更）" -f $staleDir) -ForegroundColor Yellow
      Write-Host ("  [!] Archived stale Addressables catalog to {0} so Official mode uses the updated built-in catalog and pulls fresh hotfixes." -f $staleDir) -ForegroundColor Yellow
    }
  } catch {
    Write-Host ("  [!] 检查官服 Addressables 目录失败（忽略）: {0}" -f $_.Exception.Message)
  }
}

Write-Host '=== 5) 检查 hosts 未被改写 ==='
$hostsPath = "$env:SystemRoot\System32\drivers\etc\hosts"
$leftover = @(Get-Content $hostsPath -ErrorAction SilentlyContinue |
  Where-Object { $_ -match '^\s*127\.0\.0\.1\s+\S*bd2\.pmang\.cloud' })
if ($leftover.Count -eq 0) {
  Write-Host '  OK  hosts 干净（官服域名走真实 DNS）'
} else {
  Write-Host ('  [!] hosts 里还有 {0} 条本机重定向，官服会被劫持：' -f $leftover.Count)
  $leftover | ForEach-Object { Write-Host ("      " + $_.Trim()) }
  Write-Host '      用管理员运行: pwsh server\tools\disable_hosts.ps1'
}

try {
  $inetKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings'
  if (Test-Path -LiteralPath $inetKey) {
    $inetProp = Get-ItemProperty -LiteralPath $inetKey -ErrorAction SilentlyContinue
    if ($inetProp -and ([int]($inetProp.ProxyEnable) -eq 1)) {
      $poText = if ($null -ne $inetProp.ProxyOverride) { [string]$inetProp.ProxyOverride } else { '' }
      $bypassedOfficial = @($poText -split ';' | ForEach-Object { $_.Trim() } | Where-Object { $_ -match '(?i)(bd2\.pmang\.cloud|neonapi)' })
      if ($bypassedOfficial.Count -gt 0) {
        Write-Host ("  [!] 检测到系统代理 ProxyOverride 绕过了官服/Neon 域名: {0}" -f ($bypassedOfficial -join ', ')) -ForegroundColor Yellow
        Write-Host '      如果官服卡在黑屏加载或无法连接，可执行以下命令移除绕过：' -ForegroundColor Yellow
        Write-Host '      powershell -NoProfile -ExecutionPolicy Bypass -File server\tools\ensure_proxy_bypass.ps1 -Remove -Domains mt.bd2.pmang.cloud,api.bd2.pmang.cloud,dl.bd2.pmang.cloud,cdn.bd2.pmang.cloud' -ForegroundColor Yellow
        Write-Host ("  [!] System ProxyOverride is bypassing official BD2/Neon domains: {0}" -f ($bypassedOfficial -join ', ')) -ForegroundColor Yellow
        Write-Host '      If Official mode hangs on the black screen, run:' -ForegroundColor Yellow
        Write-Host '      powershell -NoProfile -ExecutionPolicy Bypass -File server\tools\ensure_proxy_bypass.ps1 -Remove -Domains mt.bd2.pmang.cloud,api.bd2.pmang.cloud,dl.bd2.pmang.cloud,cdn.bd2.pmang.cloud' -ForegroundColor Yellow
      }
    }
  }
} catch { }

Complete-ModeSwitch -FromMode $current -ToMode 'official'

Write-Host ''
Write-Host '已切换到官方状态。可以登录官服、更新游戏。'
Write-Host '切回自建服: pwsh client\switch_private.ps1'
