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
$crossing = ($current -ne 'official')
Write-Host ("=== 当前模式: {0} ===" -f $current)

if ($crossing) {
  Write-Host '=== 1) 保存当前模式的 PlayerPrefs ==='
  if ($current -in @('official', 'private')) { Save-Profile $current }
  else { Write-Host ("  [!] 当前模式未知（{0}），跳过保存" -f $current) }
} else {
  Write-Host '=== 1) 已经是官服，跳过保存（不覆盖自建服档）==='
}

Write-Host '=== 1.5) 完整性: 确保游戏目录为 Medium（避免低完整性写不进官服缓存卡黑屏）==='
& $PsExe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Root 'client\fix_integrity.ps1') -Mode official -GameDir $GameDir 2>&1 |
  ForEach-Object { "  $_" }

Write-Host '=== 2) 还原官方原版客户端 ==='
& $PsExe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Root 'client\restore_original.ps1') -KeepTrace -GameDir $GameDir 2>&1 |
  Select-Object -Last 8 | ForEach-Object { "  $_" }

Write-Host '=== 2.5) 插件集合: 只留 BD2Trace（官服抓包，不劫持域名）==='
& $PsExe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Root 'client\deploy_plugins.ps1') -Mode official -GameDir $GameDir 2>&1 |
  ForEach-Object { "  $_" }

if ($crossing) {
  Write-Host '=== 3) 恢复官服的 PlayerPrefs ==='
  Restore-Profile 'official'
} else {
  Write-Host '=== 3) 已经是官服，保留当前存档（含自动登录设置）==='
}

Write-Host '=== 4) 切换数据目录 ==='
Set-StateDir 'official'
# 官服模式下 BD2CacheRedirect 插件不部署，缓存行为与原版一致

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

Set-Content (Join-Path $Root 'client\profiles\mode.txt') 'official' -Encoding UTF8 -NoNewline

Write-Host ''
Write-Host '已切换到官方状态。可以登录官服、更新游戏。'
Write-Host '切回自建服: pwsh client\switch_private.ps1'
