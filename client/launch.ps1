# 启动客户端（先强制切到指定模式，再启动游戏）
#
#   pwsh client\launch.ps1 -Mode official    # 官服：原版 DLL + 只留 BD2Trace 抓包
#   pwsh client\launch.ps1 -Mode private     # 自建服：补丁 DLL + 全部插件 + 本地服务端
#   pwsh client\launch.ps1 -Mode private -NoPause   # 自动化/脚本用，出错不等回车
#
# 行为约定（这也是桌面快捷方式的行为）：
#   1) 不管当前开着哪个版本、当前是哪个模式，先强制结束游戏进程并等它真正退出；
#   2) 再切 DLL / 插件 / 存档隔离 / 服务端；
#   3) 校验切换结果（DLL 哈希、插件集合、443），任何一项不符就停下，不启动游戏；
#   4) 最后用 explorer 启动客户端。
param(
  [Parameter(Mandatory = $true)]
  [ValidateSet('official', 'private')]
  [string]$Mode,
  [string]$GameDir = '',
  [switch]$NoPause,
  [switch]$Clean
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'env_config.ps1')
$Root    = Get-BD2Root
$PsExe   = Get-BD2PsExe
$GameDir = Get-BD2GameDir -Explicit $GameDir
$dll     = Join-Path $GameDir 'BrownDust II_Data\Managed\Assembly-CSharp.dll'

$label   = if ($Mode -eq 'official') { '官服（原版 DLL）' } else { '自建服（本地服务端）' }

# 哈希基准从 manifest.json 读，补丁链一改只需要更新 manifest
$_hashes      = Get-BD2ManifestHashes
$OfficialHash = $_hashes.official
$PatchedHash  = $_hashes.patched
$expect       = if ($Mode -eq 'official') { $OfficialHash } else { $PatchedHash }

function Get-ModeOfDll {
  if (-not (Test-Path $dll)) { return '未知' }
  $fullH = Get-BD2FileSha256 -Path $dll
  $h8 = if ($fullH.Length -ge 8) { $fullH.Substring(0, 8).ToUpper() } else { '' }
  switch ($h8) {
    $OfficialHash { '官服' }
    $PatchedHash  { '自建服' }
    default       { '未知/其它补丁' }
  }
}

function Stop-GameHard {
  $procs = @(Get-Process -Name 'BrownDust*' -ErrorAction SilentlyContinue)
  if ($procs.Count -eq 0) { Write-Host '  当前没有游戏在运行'; return }
  Write-Host ("  关闭游戏 PID={0}（先正常关闭，让 PlayerPrefs 落盘）" -f ($procs.Id -join ','))

  # 先请求正常退出：Unity 会在退出时写 PlayerPrefs（自动登录、画质、语言等都在里面）
  $procs | ForEach-Object { try { [void]$_.CloseMainWindow() } catch { } }
  foreach ($p in $procs) { try { [void]$p.WaitForExit(8000) } catch { } }

  $left = @(Get-Process -Name 'BrownDust*' -ErrorAction SilentlyContinue)
  if ($left.Count -gt 0) {
    Write-Host '  正常关闭没退出，强制结束'
    $left | ForEach-Object { try { $_.Kill() } catch { } }
    foreach ($p in $left) { try { [void]$p.WaitForExit(15000) } catch { } }
  }

  $left = @(Get-Process -Name 'BrownDust*' -ErrorAction SilentlyContinue)
  if ($left.Count -gt 0) { throw ('游戏进程无法结束: ' + ($left.Id -join ',')) }
  Write-Host '  游戏已退出'
}

Write-Host ''
Write-Host '=================================================='
Write-Host ("   棕色尘埃2  ->  {0}" -f $label)
Write-Host ("   当前: {0}   ->   目标: {1}" -f (Get-ModeOfDll), $label)
Write-Host '=================================================='
Write-Host ''

# 完整性标签需要管理员：只有和当前模式不匹配时才提权（同模式重复启动不会弹 UAC）
& $PsExe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Root 'client\fix_integrity.ps1') -Mode $Mode -GameDir $GameDir -Check
if ($LASTEXITCODE -ne 0) {
  $isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
  if (-not $isAdmin) {
    Write-Host '  需要管理员权限调整完整性标签，正在提权...'
    $argv = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$PSCommandPath`"", '-Mode', $Mode, '-GameDir', "`"$GameDir`"")
    if ($NoPause) { $argv += '-NoPause' }
    if ($Clean) { $argv += '-Clean' }
    $elevProc = Start-Process -FilePath $PsExe -Verb RunAs -ArgumentList $argv -WorkingDirectory $Root -Wait -PassThru
    exit $elevProc.ExitCode
  }
}

try {
  Stop-GameHard

  if ($Mode -eq 'official') {
    $swArgs = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', (Join-Path $Root 'client\switch_official.ps1'), '-GameDir', $GameDir)
    if ($Clean) { $swArgs += '-Clean' }
    & $PsExe @swArgs
  } else {
    & $PsExe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Root 'client\switch_private.ps1') -GameDir $GameDir
  }
  if ($LASTEXITCODE -ne 0) { throw ('切换脚本返回失败码 ' + $LASTEXITCODE) }

  # ---- 校验切换结果 ----
  $fullH = Get-BD2FileSha256 -Path $dll
  $h = if ($fullH.Length -ge 8) { $fullH.Substring(0, 8) } else { '' }
  if ($h -ne $expect) {
    $keepNewOfficial = $false
    if ($Mode -eq 'official' -and $h -ne $PatchedHash -and (Test-Path -LiteralPath $dll)) {
      $origBakDll = Join-Path $Root 'backups\original-managed\Assembly-CSharp.dll'
      if (Test-Path -LiteralPath $origBakDll) {
        $dstInfo = Get-Item -LiteralPath $dll
        $srcInfo = Get-Item -LiteralPath $origBakDll
        if ($dstInfo.Length -gt 10MB -and $dstInfo.LastWriteTimeUtc -gt $srcInfo.LastWriteTimeUtc.AddHours(1)) {
          $keepNewOfficial = $true
        }
      }
    }
    if ($keepNewOfficial) {
      Write-Host ("  DLL = {0}  OK（保留新版官服原版）" -f $h)
    } elseif ($Mode -eq 'official') {
      throw ("DLL 哈希不符: 实际 {0}，期望 {1}（当前游戏目录 {2} 可能是旧版或第三方整合包残留；请确认启动器游戏目录指向纯净官服客户端，并删除 backups\original-managed 后重试）" -f $h, $expect, $GameDir)
    } else {
      throw ("DLL 哈希不符: 实际 {0}，期望 {1}" -f $h, $expect)
    }
  } else {
    Write-Host ("  DLL = {0}  OK" -f $h)
  }

  $bepDir = Join-Path $GameDir 'BepInEx'
  $pluginsDir = Join-Path $bepDir 'plugins'
  $pluginDirs = @(Get-ChildItem $pluginsDir -Directory -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Name)
  $pluginDlls = @(Get-ChildItem $pluginsDir -File -Filter 'BD2*.dll' -ErrorAction SilentlyContinue | Select-Object -ExpandProperty BaseName)
  $plugins = @($pluginDirs + $pluginDlls | Select-Object -Unique)
  if ($Mode -eq 'official') {
    if ($plugins -contains 'BD2HostRewrite') { throw '官服模式下 BD2HostRewrite 还在，会把官服流量劫持到本地' }
    if (Test-Path $bepDir) {
      if ($plugins -notcontains 'BD2Trace')    { throw '官服模式下缺少 BD2Trace，抓不到包' }
      Write-Host ("  插件 = {0}  OK" -f ($plugins -join ', '))
    } else {
      Write-Host '  插件 = 无（纯净官服客户端）  OK'
    }

    $hostsPath = "$env:SystemRoot\System32\drivers\etc\hosts"
    $leftover = @(Get-Content $hostsPath -ErrorAction SilentlyContinue |
                  Where-Object { $_ -match '^\s*127\.0\.0\.1\s+\S*bd2\.pmang\.cloud' })
    if ($leftover.Count -gt 0) { throw 'hosts 里还有 bd2 本机重定向，官服会被劫持' }
    Write-Host '  hosts = 干净  OK'
  }
  else {
    foreach ($need in 'BD2CefFix', 'BD2HostRewrite', 'BD2Trace', 'BD2AuthBridge') {
      if ($plugins -notcontains $need) { throw "自建服缺少插件 $need" }
    }
    Write-Host ("  插件 = {0}  OK" -f ($plugins -join ', '))

    $bepBase = Join-Path $Root 'client\bepinex-base'
    $bepBak  = Join-Path $Root 'backups\bepinex'
    $bepSrc  = ''
    if (Test-Path -LiteralPath (Join-Path $bepBase 'winhttp.dll')) { $bepSrc = $bepBase }
    elseif (Test-Path -LiteralPath (Join-Path $bepBak 'winhttp.dll')) { $bepSrc = $bepBak }
    if ($bepSrc) {
      foreach ($relCheck in @('winhttp.dll', 'doorstop_config.ini', 'BepInEx\core\BepInEx.Preloader.dll')) {
        $srcF = Join-Path $bepSrc $relCheck
        if (-not (Test-Path -LiteralPath $srcF)) { continue }
        $dstF = Join-Path $GameDir $relCheck
        if (-not (Test-Path -LiteralPath $dstF)) {
          throw ("Doorstop/BepInEx 文件缺失: {0}（请重新切换自建服或升级） / Missing Doorstop/BepInEx file: {0}" -f $relCheck)
        }
        $srcH = Get-BD2FileSha256 -Path $srcF
        $dstH = Get-BD2FileSha256 -Path $dstF
        if ($srcH -ne $dstH) {
          throw ("Doorstop/BepInEx 文件版本不匹配: {0}（期望 {1}，实际 {2}），阻止启动以免直连官服 / Doorstop/BepInEx mismatch: {0} (expected {1}, got {2})" -f $relCheck, $srcH.Substring(0, 8), $dstH.Substring(0, 8))
        }
      }
      Write-Host '  Doorstop/BepInEx = OK'
    }

    $up443 = $false
    try {
      foreach ($ep in [System.Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners()) {
        if ($ep.Port -eq 443) { $up443 = $true; break }
      }
    } catch { }
    if (-not $up443) {
      $tc = $null
      try {
        $tc = New-Object System.Net.Sockets.TcpClient
        $iar = $tc.BeginConnect('127.0.0.1', 443, $null, $null)
        if ($iar.AsyncWaitHandle.WaitOne(200, $false) -and $tc.Connected) {
          $tc.EndConnect($iar)
          $up443 = $true
        }
      } catch { } finally {
        if ($tc) { try { $tc.Close() } catch { } }
      }
    }
    if (-not $up443) { throw '自建服 443 没有监听，服务端没起来' }
    $pid443 = ''
    try {
      $listen = Get-NetTCPConnection -State Listen -LocalPort 443 -ErrorAction SilentlyContinue
      if ($listen) { $pid443 = "PID $($listen[0].OwningProcess)  " }
    } catch { }
    Write-Host ("  服务端 443 = {0}OK" -f $pid443)
  }

  Write-Host ''
  Write-Host '  启动客户端...'
  $launchUtc = [DateTime]::UtcNow
  Start-Process -FilePath 'explorer.exe' -ArgumentList "`"$GameDir\BrownDust II.exe`""
  Start-Sleep -Seconds 3

  $now = @(Get-Process -Name 'BrownDust*' -ErrorAction SilentlyContinue)
  if ($now.Count -eq 0) { throw '客户端没有起来（进程不存在）' }
  Write-Host ("  已启动 PID={0}" -f ($now.Id -join ','))
  if ($Mode -eq 'private') {
    $bepLog = Join-Path $GameDir 'BepInEx\LogOutput.log'
    $logFresh = $false
    for ($i = 0; $i -lt 5; $i++) {
      if (Test-Path -LiteralPath $bepLog) {
        try {
          if ((Get-Item -LiteralPath $bepLog).LastWriteTimeUtc -ge $launchUtc.AddSeconds(-2)) {
            $logFresh = $true
            break
          }
        } catch { }
      }
      if ($i -lt 4) { Start-Sleep -Milliseconds 500 }
    }
    if (-not $logFresh) {
      Write-Host '  [!] 警告：未检测到 BepInEx\LogOutput.log 生成/更新，插件可能被拦截未加载（请检查杀软或 winhttp.dll）。' -ForegroundColor Yellow
      Write-Host '  [!] Warning: BepInEx\LogOutput.log was not created/updated; plugins may not have loaded (check antivirus or winhttp.dll).' -ForegroundColor Yellow
    }
  }
  Write-Host ''
}
catch {
  Write-Host ''
  Write-Host ("  [失败] {0}" -f $_.Exception.Message) -ForegroundColor Red
  if (-not $NoPause -and -not [Console]::IsInputRedirected) {
    Write-Host '  按回车关闭。'
    [void](Read-Host)
  }
  exit 1
}

if (-not $NoPause -and -not [Console]::IsInputRedirected) {
  Write-Host '  本窗口 4 秒后自动关闭。'
  Start-Sleep -Seconds 4
}
