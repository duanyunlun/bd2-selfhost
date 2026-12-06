# 切换到「自建服」状态
#
#   pwsh client\switch_private.ps1
#
# 做的事：
#   1) 停游戏
#   2) 把当前（官服）状态存入 client\profiles\official\
#   3) 打客户端补丁（Neon 短路 / IAP / 登录兜底）+ 确保 BepInEx 插件就位
#   4) 恢复 client\profiles\private\ 里的自建服状态（PlayerPrefs + Neo 会话）
#   5) 启动服务端 443（域名改写由 BD2HostRewrite 插件负责，不动 hosts）
#
# 注意：完全不改系统代理设置（Hiddify 由你自己控制）
param(
  [switch]$NoServer,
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
  if (Test-Path (Join-Path $llGame 'Neo')) { Copy-Item (Join-Path $llGame 'Neo') $neoDst -Recurse -Force }
  Write-Host "  已保存状态 -> $dir"
}

function Restore-Profile([string]$dir) {
  $reg = Join-Path $dir 'playerprefs.reg'
  if (Test-Path $reg) { & reg.exe import $reg 2>&1 | Out-Null; Write-Host '  已恢复 PlayerPrefs' }
  else { Write-Host '  该档没有 PlayerPrefs 备份（首次使用属正常）' }
  $neoSrc = Join-Path $dir 'Neo'
  if (Test-Path $neoSrc) {
    $neoDst = Join-Path $llGame 'Neo'
    if (Test-Path $neoDst) { Remove-Item $neoDst -Recurse -Force -ErrorAction SilentlyContinue }
    Copy-Item $neoSrc $neoDst -Recurse -Force
    Write-Host '  已恢复 Neo 会话'
  }
}

Stop-Game

Write-Host '=== 1) 保存当前（官服）状态 ==='
Save-Profile $official

Set-Content (Join-Path $Root 'client\profiles\mode.txt') 'private' -Encoding UTF8 -NoNewline

Write-Host '=== 2) 应用自建服客户端补丁 ==='
& pwsh -NoProfile -File (Join-Path $Root 'client\apply_private.ps1') 2>&1 |
  Select-Object -Last 10 | ForEach-Object { "  $_" }

Write-Host '=== 3) 恢复自建服状态 ==='
Restore-Profile $private

if (-not $NoServer) {
  Write-Host '=== 4) 启动服务端 443 ==='
  $listen = Get-NetTCPConnection -State Listen -LocalPort 443 -ErrorAction SilentlyContinue
  if ($listen) {
    Write-Host "  443 已在监听 (PID=$($listen[0].OwningProcess))"
  } else {
    $py = 'python'
    $cand = Join-Path $env:USERPROFILE '.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe'
    if (Test-Path $cand) { $py = $cand }
    $so = Join-Path $Root 'server\logs\stdout443.log'
    $p = Start-Process -FilePath $py -ArgumentList '-u','app.py','--tls','--port','443' `
        -WorkingDirectory (Join-Path $Root 'server') `
        -RedirectStandardOutput $so `
        -RedirectStandardError (Join-Path $Root 'server\logs\stderr443.log') `
        -WindowStyle Hidden -PassThru
    Start-Sleep -Seconds 8
    if (Get-NetTCPConnection -State Listen -LocalPort 443 -ErrorAction SilentlyContinue) {
      Write-Host "  服务端已启动 PID=$($p.Id)"
    } else {
      Write-Host '  [!] 服务端未能启动，检查 server\logs\stderr443.log'
    }
  }
}

Write-Host ''
Write-Host '已切换到自建服状态。启动客户端即可游玩。'
Write-Host '切回官服: pwsh client\switch_official.ps1'
