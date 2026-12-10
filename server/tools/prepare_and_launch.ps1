param(
  [ValidateSet('fresh','hybrid','template')]
  [string]$Mode = 'fresh',
  [int]$WaitReady = 60,
  [switch]$NoLaunch
)
$ErrorActionPreference = 'Continue'
$s2 = 'D:\BD2SelfHost\server'
$py = "$env:USERPROFILE\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
$g  = 'D:\Neowiz\Browndust2\BrownDust2_10000002'
$ll = "$env:USERPROFILE\AppData\LocalLow\Gamfs\BrownDust II"

Write-Host '=================================================================='
Write-Host "  BD2 单机版 - 启动准备 (mode=$Mode)"
Write-Host '=================================================================='

# ---------- 1) 停掉旧实例 ----------
Write-Host '[1/6] 停止旧进程'
Get-Process -Name 'BrownDust*' -ErrorAction SilentlyContinue | ForEach-Object { $_.Kill(); Write-Host "      游戏 PID=$($_.Id) 已结束" }
Get-Process -Name 'python' -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue }
Start-Sleep -Seconds 3

# ---------- 2) 系统代理 ----------
Write-Host '[2/6] 检查系统代理'
$k = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings'
$proxy = (Get-ItemProperty $k).ProxyEnable
if ($proxy -ne 0) {
  Set-ItemProperty $k -Name ProxyEnable -Value 0 -Type DWord
  Write-Host '      ProxyEnable 1 -> 0 （Unity 走代理会连不到本机服务器）'
} else {
  Write-Host '      ProxyEnable = 0 OK'
}

# ---------- 3) hosts ----------
Write-Host '[3/6] 检查 hosts'
$hostsTxt = Get-Content "$env:SystemRoot\System32\drivers\etc\hosts" -Raw -ErrorAction SilentlyContinue
$need = @('mt.bd2.pmang.cloud','api.bd2.pmang.cloud','dl.bd2.pmang.cloud')
$missing = $need | Where-Object { $hostsTxt -notmatch [regex]::Escape($_) }
if ($missing) {
  Write-Host "      [!] hosts 缺少: $($missing -join ', ')"
  Write-Host "          需要管理员运行: pwsh `"$s2\tools\enable_hosts.ps1`""
} else {
  Write-Host '      3 条映射都在 OK'
}

# ---------- 4) 切换模式并播种 ----------
Write-Host "[4/6] 切换模式 -> $Mode 并重新播种"
& pwsh -NoProfile -File (Join-Path $s2 'tools\set_mode.ps1') -Mode $Mode 2>&1 | Select-Object -Last 3 | ForEach-Object { Write-Host "      $_" }

# ---------- 5) 启动服务端 ----------
Write-Host '[5/6] 启动服务端 (443 TLS)'
$stdout = Join-Path $s2 'logs\stdout.log'
$stderr = Join-Path $s2 'logs\stderr.log'
Remove-Item $stdout, $stderr -Force -ErrorAction SilentlyContinue
Start-Process -FilePath $py -ArgumentList '-u','app.py','--tls','--port','443' -WorkingDirectory $s2 `
  -RedirectStandardOutput $stdout -RedirectStandardError $stderr -WindowStyle Hidden
Start-Sleep -Seconds 7
$ok = Get-NetTCPConnection -State Listen -LocalPort 443 -ErrorAction SilentlyContinue
if (-not $ok) {
  Write-Host '      [!] 443 没起来，看 logs\stderr.log'
  Get-Content $stderr -ErrorAction SilentlyContinue | Select-Object -Last 10 | ForEach-Object { Write-Host "      $_" }
  exit 1
}
$adm = if (Get-NetTCPConnection -State Listen -LocalPort 8899 -ErrorAction SilentlyContinue) { 'OK' } else { '无' }
Write-Host "      443 监听 OK / 调试台 8899 $adm"

# ---------- 6) 启动客户端 ----------
if ($NoLaunch) {
  Write-Host '[6/6] 跳过启动客户端 (-NoLaunch)'
} else {
  Write-Host '[6/6] 启动客户端'
  Remove-Item "$ll\Player.log" -Force -ErrorAction SilentlyContinue
  Start-Process -FilePath 'explorer.exe' -ArgumentList "`"$g\BrownDust II.exe`""
  Write-Host "      已拉起，等待 $WaitReady 秒到标题页..."
  Start-Sleep -Seconds $WaitReady
  $p = Get-Process -Name 'BrownDust*' -ErrorAction SilentlyContinue | Select-Object -First 1
  if (-not $p) {
    Write-Host '      [!] 客户端没起来或已退出'
  } else {
    $c = Get-Content "$ll\Player.log" -ErrorAction SilentlyContinue
    $stage = '启动中'
    if ($c -match 'CheckIntroUIButtons') { $stage = '标题页 / 可点 Touch to Start' }
    if ($c -match 'fb_068_pack_enter_complete') { $stage = '已进入场景' }
    Write-Host "      PID=$($p.Id) 日志 $($c.Count) 行  阶段: $stage"
    Write-Host ("      NRE={0} ConnectionError={1}" -f @($c | Where-Object { $_ -match 'NullReference' }).Count, @($c | Where-Object { $_ -match 'ConnectionError' }).Count)
  }
}

Write-Host ''
Write-Host '------------------------------------------------------------------'
Write-Host " 模式: $Mode   服务端日志: $s2\logs\stdout.log"
Write-Host " 调试台: http://127.0.0.1:8899/admin"
Write-Host ' 游戏操作交给你，出问题把画面对照日志贴给我。'
Write-Host '=================================================================='
