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
  [string]$GameDir = 'D:\Neowiz\Browndust2\BrownDust2_10000002'
)
$ErrorActionPreference = 'Stop'
$Root = 'D:\BD2SelfHost'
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

Write-Host '=== 1.5) 完整性: 游戏目录提到 Medium（仅自建服需要）==='
& pwsh -NoProfile -File (Join-Path $Root 'client\fix_integrity.ps1') -Mode private 2>&1 |
  ForEach-Object { "  $_" }

Write-Host '=== 2) 应用自建服客户端补丁 ==='
& pwsh -NoProfile -File (Join-Path $Root 'client\apply_private.ps1') 2>&1 |
  Select-Object -Last 12 | ForEach-Object { "  $_" }

if ($crossing) {
  Write-Host '=== 3) 恢复自建服的 PlayerPrefs ==='
  Restore-Profile 'private'
} else {
  Write-Host '=== 3) 已经在自建服，保留当前存档 ==='
}

Write-Host '=== 4) 切换数据目录 ==='
Set-StateDir 'private'
# 资源缓存隔离由 BepInEx 插件 BD2CacheRedirect 在运行时完成（不碰官服缓存目录）

if (-not $NoServer) {
  Write-Host '=== 5) 启动服务端 443 ==='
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

Set-Content (Join-Path $Root 'client\profiles\mode.txt') 'private' -Encoding UTF8 -NoNewline

Write-Host ''
Write-Host '已切换到自建服状态。启动客户端即可游玩。'
Write-Host '切回官服: pwsh client\switch_official.ps1'
