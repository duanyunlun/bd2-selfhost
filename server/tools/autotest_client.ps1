param(
  [int]$WaitLaunch = 55,
  [int]$MaxRounds = 8,
  [switch]$SkipClick
)
$ErrorActionPreference = 'Continue'
$s2 = 'D:\BD2SelfHost\server'
$g  = 'D:\Neowiz\Browndust2\BrownDust2_10000002'
$ll = "$env:USERPROFILE\AppData\LocalLow\Gamfs\BrownDust II"
$shotDir = 'D:\BD2SelfHost\client\scratch\autotest'
New-Item -ItemType Directory -Force -Path $shotDir | Out-Null

function Shot([string]$name) {
  Add-Type -AssemblyName System.Drawing
  $bmp = New-Object System.Drawing.Bitmap 2560,1440
  $gr = [System.Drawing.Graphics]::FromImage($bmp)
  $gr.CopyFromScreen(0,0,0,0,(New-Object System.Drawing.Size 2560,1440))
  $p = Join-Path $shotDir "$name.png"
  $bmp.Save($p, [System.Drawing.Imaging.ImageFormat]::Png)
  $gr.Dispose(); $bmp.Dispose()
  return $p
}
function Click([int]$x, [int]$y, [int]$times = 1, [int]$delay = 600) {
  & pwsh -NoProfile -File (Join-Path $s2 'tools\click.ps1') -X $x -Y $y -Times $times -DelayMs $delay 2>&1 | Out-Null
}
function LogLines {
  return @(Get-Content "$ll\Player.log" -ErrorAction SilentlyContinue)
}

Write-Host '==== 1) 前置检查 ===='
$proxy = (Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings').ProxyEnable
Write-Host "  ProxyEnable = $proxy"
if ($proxy -ne 0) {
  Set-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings' -Name ProxyEnable -Value 0 -Type DWord
  Write-Host '  已关闭系统代理'
}
$hostsOk = (Select-String -Path 'C:\Windows\System32\drivers\etc\hosts' -Pattern 'mt\.bd2\.pmang\.cloud' -ErrorAction SilentlyContinue).Count -gt 0
Write-Host "  hosts 映射 = $hostsOk"
if (-not (Get-NetTCPConnection -State Listen -LocalPort 443 -ErrorAction SilentlyContinue)) {
  Write-Host '  服务端未监听 443，尝试启动...'
  Start-Process -FilePath "$env:USERPROFILE\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe" `
    -ArgumentList '-u','app.py','--tls','--port','443' -WorkingDirectory $s2 -WindowStyle Hidden
  Start-Sleep -Seconds 7
}
Write-Host ('  443 = ' + $(if (Get-NetTCPConnection -State Listen -LocalPort 443 -ErrorAction SilentlyContinue) {'OK'} else {'FAIL'}))

Write-Host '==== 2) 启动客户端 ===='
Get-Process -Name 'BrownDust*' -ErrorAction SilentlyContinue | ForEach-Object { $_.Kill() }
Start-Sleep -Seconds 4
Remove-Item "$ll\Player.log" -Force -ErrorAction SilentlyContinue
$cdnLog = Join-Path $s2 'logs\cdn.log'
$cdnBefore = @(Get-Content $cdnLog -ErrorAction SilentlyContinue).Count
Start-Process -FilePath 'explorer.exe' -ArgumentList "`"$g\BrownDust II.exe`""
Write-Host "  等待 $WaitLaunch 秒..."
Start-Sleep -Seconds $WaitLaunch

Write-Host '==== 3) 交互推进 ===='
for ($r = 1; $r -le $MaxRounds; $r++) {
  $lines = LogLines
  $joined = $lines -join "`n"
  $ready = $lines | Where-Object { $_ -match 'SetIntroStateIntroWorkFinished|CheckIntroUIButtons' } | Select-Object -Last 1
  $entered = $joined -match 'fb_068_pack_enter_complete'
  $popup   = $lines | Where-Object { $_ -match 'ErrorMessagePopupUI.*is Enable' } | Select-Object -Last 1
  $proc    = Get-Process -Name 'BrownDust*' -ErrorAction SilentlyContinue

  Write-Host ("  [round {0}] lines={1} entered={2} alive={3}" -f $r, $lines.Count, $entered, ($null -ne $proc))
  if (-not $proc) { Write-Host '  !! 客户端已退出'; break }
  if ($entered -and $r -ge 3) { Write-Host '  已进入游戏内容'; break }
  if ($SkipClick) { Start-Sleep -Seconds 8; continue }

  if ($popup) {
    # 弹窗一般是「确认」在屏幕下方中间偏右；先点一次
    Write-Host '  发现弹窗，点击确认位置'
    Click 1401 890 1 800
  } elseif ($ready -and -not $entered) {
    # Touch to Start
    Click 1850 945 1 800
  } else {
    # 推进对话/剧情
    Click 1280 700 1 800
  }
  Start-Sleep -Seconds 6
}

Write-Host '==== 4) 采集结果 ===='
$p = Shot 'final'
$lines = LogLines
$cdn = @(Get-Content $cdnLog -ErrorAction SilentlyContinue)
$cdnNew = $cdn.Count - $cdnBefore
$cdn404 = @($cdn | Where-Object { $_ -match ' 404 ' }).Count
$dl = 0
foreach ($l in $cdn) { if ($l -match ' (\d+)B ') { $dl += [int64]$matches[1] } }

Write-Host ("  日志行数        : {0}" -f $lines.Count)
Write-Host ("  fb_068 进游戏    : {0}" -f ($lines -join "`n" -match 'fb_068_pack_enter_complete'))
Write-Host ("  SetServerData完成: {0}" -f @($lines | Where-Object { $_ -match 'SetServerDataComplete 5' }).Count)
Write-Host ("  ErrorMessagePopup: {0}" -f @($lines | Where-Object { $_ -match 'ErrorMessagePopupUI.*is Enable' }).Count)
Write-Host ("  ConnectionError  : {0}" -f @($lines | Where-Object { $_ -match 'ConnectionError' }).Count)
Write-Host ("  Exception        : {0}" -f @($lines | Where-Object { $_ -match 'Exception' }).Count)
Write-Host ("  CDN 新增请求     : {0}  (404: {1}, 累计下载 {2:N1} MB)" -f $cdnNew, $cdn404, ($dl/1MB))
Write-Host ("  截图             : {0}" -f $p)

Write-Host '  最近异常:'
$lines | Where-Object { $_ -match 'Exception|Missing|error CS' } | Select-Object -Last 5 | ForEach-Object { Write-Host "    $_" }
Write-Host '  最近日志:'
$lines | Where-Object { $_ -ne '' -and $_ -notmatch '^\s*(at |Block|Peak|ALLOC_|Requested|Large|usage|\d+B:|Used Block|Overflow|Subsections|Failed|Initial Block|Current Block)' } | Select-Object -Last 8 | ForEach-Object { Write-Host "    $_" }
