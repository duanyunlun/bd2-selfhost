# 切换到「官服」状态
#
#   pwsh client\switch_official.ps1
#
# 做的事：
#   1) 停游戏
#   2) 把当前（自建服）状态存入 client\profiles\private\
#   3) 还原官方原版 DLL + 只保留 BD2Trace 插件（其余插件移走）
#   4) 恢复 client\profiles\official\ 里的官方状态（PlayerPrefs + Neo 会话）
#   5) 检查 hosts 没有被写成本机重定向（官方域名必须走真实 DNS）
#
# 注意：完全不改系统代理设置（Hiddify 由你自己控制）
param(
  [string]$GameDir = 'D:\Neowiz\Browndust2\BrownDust2_10000002'
)
$ErrorActionPreference = 'Stop'
$Root     = 'D:\BD2SelfHost'
$profiles = Join-Path $Root 'client\profiles'
$official = Join-Path $profiles 'official'
$private  = Join-Path $profiles 'private'
$llGame   = Join-Path $env:USERPROFILE 'AppData\LocalLow\Gamfs\BrownDust II'
$regPath  = 'HKCU\Software\Gamfs\BrownDust II'

function Stop-Game {
  $p = @(Get-Process -Name 'BrownDust*' -ErrorAction SilentlyContinue)
  if ($p.Count -gt 0) {
    Write-Host ("  停止游戏 PID={0}" -f ($p.Id -join ','))
    $p | ForEach-Object { try { $_.Kill() } catch { } }
    foreach ($x in $p) { try { [void]$x.WaitForExit(15000) } catch { } }
    $left = @(Get-Process -Name 'BrownDust*' -ErrorAction SilentlyContinue)
    if ($left.Count -gt 0) {
      Write-Host '  仍有残留进程，再次强杀'
      $left | ForEach-Object { try { $_.Kill() } catch { } }
      Start-Sleep -Seconds 3
    }
    if (@(Get-Process -Name 'BrownDust*' -ErrorAction SilentlyContinue).Count -gt 0) {
      throw '游戏进程无法结束，DLL 会被占用'
    }
  }
}

function Save-Profile([string]$dir) {
  New-Item -ItemType Directory -Force -Path $dir | Out-Null
  & reg.exe export $regPath (Join-Path $dir 'playerprefs.reg') /y 2>&1 | Out-Null
  $neoDst = Join-Path $dir 'Neo'
  if (Test-Path $neoDst) { Remove-Item $neoDst -Recurse -Force -ErrorAction SilentlyContinue }
  if (Test-Path (Join-Path $llGame 'Neo')) {
    Copy-Item (Join-Path $llGame 'Neo') $neoDst -Recurse -Force
  }
  Write-Host "  已保存状态 -> $dir"
}

function Restore-Profile([string]$dir) {
  $reg = Join-Path $dir 'playerprefs.reg'
  if (Test-Path $reg) {
    & reg.exe import $reg 2>&1 | Out-Null
    Write-Host "  已恢复 PlayerPrefs"
  } else {
    Write-Host "  该档没有 PlayerPrefs 备份（首次使用属正常）"
  }
  $neoSrc = Join-Path $dir 'Neo'
  if (Test-Path $neoSrc) {
    $neoDst = Join-Path $llGame 'Neo'
    if (Test-Path $neoDst) { Remove-Item $neoDst -Recurse -Force -ErrorAction SilentlyContinue }
    Copy-Item $neoSrc $neoDst -Recurse -Force
    Write-Host "  已恢复 Neo 会话"
  }
}

Stop-Game

Write-Host '=== 1) 保存当前（自建服）状态 ==='
Save-Profile $private

Set-Content (Join-Path $Root 'client\profiles\mode.txt') 'official' -Encoding UTF8 -NoNewline

Write-Host '=== 2) 还原官方原版客户端 ==='
& pwsh -NoProfile -File (Join-Path $Root 'client\restore_original.ps1') -KeepTrace 2>&1 |
  Select-Object -Last 8 | ForEach-Object { "  $_" }

Write-Host '=== 2.5) 插件集合: 只留 BD2Trace（官服抓包，不劫持域名）==='
& pwsh -NoProfile -File (Join-Path $Root 'client\deploy_plugins.ps1') -Mode official 2>&1 |
  ForEach-Object { "  $_" }

Write-Host '=== 3) 恢复官方状态 ==='
Restore-Profile $official

Write-Host '=== 4) 检查 hosts 未被改写 ==='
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

Write-Host ''
Write-Host '已切换到官方状态。可以登录官服、更新游戏。'
Write-Host '切回自建服: pwsh client\switch_private.ps1'
