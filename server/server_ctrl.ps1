# BD2 本地服务端（443 游戏服 + 8899 /admin）独立后台进程控制脚本
#
#   pwsh D:\BD2SelfHost\server\server_ctrl.ps1 -Action start
#   pwsh D:\BD2SelfHost\server\server_ctrl.ps1 -Action stop
#   pwsh D:\BD2SelfHost\server\server_ctrl.ps1 -Action restart
#   pwsh D:\BD2SelfHost\server\server_ctrl.ps1 -Action status
#
# 通过 WMI (Win32_Process.Create) 启动，父进程归属 WmiPrvSE.exe，
# 与当前终端 / Antigravity 进程树完全隔离，任何一方退出互不影响。
param(
  [ValidateSet('start', 'stop', 'restart', 'status')]
  [string]$Action = 'status'
)

$ErrorActionPreference = 'Stop'
$ServerDir = $PSScriptRoot
$RootDir = [System.IO.Path]::GetFullPath((Split-Path -Parent $ServerDir)).TrimEnd('\', '/')
$LogDir = Join-Path $ServerDir 'logs'
$StdOut = Join-Path $LogDir 'stdout443.log'
$StdErr = Join-Path $LogDir 'stderr443.log'

function Get-PythonPath {
  $envCfg = Join-Path (Split-Path -Parent $ServerDir) 'client\env_config.ps1'
  if (Test-Path $envCfg) {
    try {
      . $envCfg
      $resolved = Get-BD2PythonExe
      if ($resolved) { return $resolved }
    } catch { }
  }
  $cand = Join-Path $env:USERPROFILE '.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe'
  if (Test-Path $cand) { return $cand }
  return 'python'
}

function Test-IsWorkspaceServerProc {
  param(
    $Proc,
    [int[]]$ListenPids = @()
  )
  if (-not $Proc) { return $false }
  $cmd = [string]$Proc.CommandLine
  if (-not ($cmd -like '*app.py*')) { return $false }
  $exe = [string]$Proc.ExecutablePath
  if ($exe -and $exe.StartsWith($RootDir, [System.StringComparison]::OrdinalIgnoreCase)) {
    return $true
  }
  if ($cmd.IndexOf($ServerDir, [System.StringComparison]::OrdinalIgnoreCase) -ge 0 -or
      $cmd.IndexOf($RootDir, [System.StringComparison]::OrdinalIgnoreCase) -ge 0) {
    return $true
  }
  if ($cmd -match '(?i)([A-Za-z]:\\[^\s"]*app\.py)') {
    $otherPath = [System.IO.Path]::GetFullPath($Matches[1])
    return $otherPath.StartsWith($RootDir, [System.StringComparison]::OrdinalIgnoreCase)
  }
  if ($ListenPids -contains ([int]$Proc.ProcessId)) {
    return $true
  }
  return $false
}

function Test-PortListening {
  param([Parameter(Mandatory = $true)][int]$Port)
  try {
    $listeners = [System.Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners()
    foreach ($ep in $listeners) {
      if ($ep.Port -eq $Port) { return $true }
    }
  } catch { }
  # 兜底：短超时 loopback TCP 探活，避免 WMI / 监听器列表异常导致误报
  $client = $null
  try {
    $client = New-Object System.Net.Sockets.TcpClient
    $iar = $client.BeginConnect('127.0.0.1', $Port, $null, $null)
    if ($iar.AsyncWaitHandle.WaitOne(200, $false) -and $client.Connected) {
      $client.EndConnect($iar)
      return $true
    }
  } catch { } finally {
    if ($client) { try { $client.Close() } catch { } }
  }
  return $false
}

function Get-PortOwnerPids {
  param([Parameter(Mandatory = $true)][int]$Port)
  $pids = @()
  try {
    foreach ($c in @(Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue)) {
      if ([int]$c.OwningProcess -gt 0) { $pids += [int]$c.OwningProcess }
    }
  } catch { }
  if ($pids.Count -eq 0 -and (Test-PortListening -Port $Port)) {
    try {
      $ns = & netstat.exe -ano -p tcp 2>$null
      foreach ($line in $ns) {
        if ($line -match "^\s*TCP\s+\S+:$Port\s+\S+\s+LISTENING\s+(\d+)\s*$") {
          $owner = [int]$Matches[1]
          if ($owner -gt 0) { $pids += $owner }
        }
      }
    } catch { }
  }
  @($pids | Sort-Object -Unique)
}

function Get-ServerProcs {
  $listenPids = @()
  foreach ($port in @(443, 8899)) {
    $listenPids += @(Get-PortOwnerPids -Port $port)
  }
  $listenPids = @($listenPids | Sort-Object -Unique)
  @(Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
    Where-Object { Test-IsWorkspaceServerProc -Proc $_ -ListenPids $listenPids })
}

function Stop-Bd2Server {
  $targetPids = @()
  foreach ($p in (Get-ServerProcs)) {
    $targetPids += [int]$p.ProcessId
  }
  foreach ($port in @(443, 8899)) {
    foreach ($owner in (Get-PortOwnerPids -Port $port)) {
      if ($owner -gt 0 -and ($targetPids -notcontains $owner)) {
        $cim = Get-CimInstance Win32_Process -Filter "ProcessId=$owner" -ErrorAction SilentlyContinue
        if ($cim -and (Test-IsWorkspaceServerProc -Proc $cim -ListenPids @($owner))) {
          $targetPids += $owner
        } elseif ($cim) {
          Write-Host ("  [!] 端口 {0} 被非本工作区进程占用 (PID={1}, Name={2})，已跳过强杀" -f $port, $owner, $cim.Name) -ForegroundColor Yellow
        }
      }
    }
  }
  $targetPids = @($targetPids | Sort-Object -Unique)

  if ($targetPids.Count -eq 0) {
    Write-Host '当前没有运行中的 app.py 服务端进程。'
  } else {
    foreach ($tpid in $targetPids) {
      Write-Host ("正在停止服务端 PID={0}..." -f $tpid)
      Stop-Process -Id $tpid -Force -ErrorAction SilentlyContinue
    }
    for ($i = 0; $i -lt 25; $i++) {
      $up443 = Test-PortListening -Port 443
      $up8899 = Test-PortListening -Port 8899
      if (-not $up443 -and -not $up8899 -and (Get-ServerProcs).Count -eq 0) { break }
      Start-Sleep -Milliseconds 300
    }
  }
}

function Get-DiskVersion {
  $verFile = Join-Path (Split-Path -Parent $ServerDir) 'VERSION'
  if (Test-Path $verFile) {
    try {
      $raw = (Get-Content -Path $verFile -Raw -Encoding UTF8 -ErrorAction Stop).Trim()
      $norm = $raw -replace '^[vV]+', ''
      if ($norm) { return $norm }
    } catch { }
  }
  return ''
}

function Test-ServerStale {
  param([int]$ListenPid)
  $diskVer = Get-DiskVersion
  $runningVer = ''
  try {
    $resp = Invoke-RestMethod -Uri 'http://127.0.0.1:8899/auth/update_check' -TimeoutSec 2 -ErrorAction Stop
    if ($resp -and $resp.PSObject.Properties['current_version']) {
      $runningVer = ([string]$resp.current_version).Trim() -replace '^[vV]+', ''
    } else {
      return @{ Stale = $true; Reason = '运行中服务端未返回 current_version（旧版本）'; RunningVer = '' }
    }
  } catch {
    $webResp = $null
    if ($_.Exception -and $_.Exception.PSObject.Properties['Response']) {
      $webResp = $_.Exception.Response
    }
    if ($webResp) {
      $code = [int]$webResp.StatusCode
      return @{ Stale = $true; Reason = ("/auth/update_check 返回 HTTP {0}（旧版本服务端）" -f $code); RunningVer = '' }
    }
    # 超时或网络未就绪时不单凭此判定版本过期，继续检查源码修改时间
  }

  if ($diskVer -and $runningVer -and ($runningVer -ne $diskVer)) {
    return @{
      Stale = $true
      Reason = ("运行中版本 v{0} 与本地代码版本 v{1} 不一致" -f $runningVer, $diskVer)
      RunningVer = $runningVer
    }
  }

  if ($ListenPid -gt 0) {
    $proc = Get-CimInstance Win32_Process -Filter ("ProcessId={0}" -f $ListenPid) -ErrorAction SilentlyContinue
    if ($proc -and $proc.CreationDate) {
      $startTime = [datetime]$proc.CreationDate
      $newestPy = Get-ChildItem -Path $ServerDir -Filter '*.py' -Recurse -File -ErrorAction SilentlyContinue |
        Where-Object { $_.FullName -notmatch '\\(__pycache__|logs|state)\\' } |
        Sort-Object LastWriteTime -Descending |
        Select-Object -First 1
      if ($newestPy -and $newestPy.LastWriteTime -gt $startTime.AddSeconds(1)) {
        return @{
          Stale = $true
          Reason = ("源码文件 {0} ({1:HH:mm:ss}) 晚于进程启动时间 ({2:HH:mm:ss})" -f $newestPy.Name, $newestPy.LastWriteTime, $startTime)
          RunningVer = $runningVer
        }
      }
    }
  }

  return @{ Stale = $false; Reason = ''; RunningVer = $runningVer }
}

function Get-StdErrTail {
  if (Test-Path -LiteralPath $StdErr) {
    try {
      $lines = @(Get-Content -LiteralPath $StdErr -Tail 15 -Encoding UTF8 -ErrorAction SilentlyContinue)
      if ($lines.Count -gt 0) {
        return ($lines -join "`n")
      }
    } catch { }
  }
  return ''
}

function Start-Bd2Server {
  $up443 = Test-PortListening -Port 443
  $up8899 = Test-PortListening -Port 8899
  if ($up443 -and $up8899) {
    $pids443 = @(Get-PortOwnerPids -Port 443)
    $listenPid = if ($pids443.Count -gt 0) { [int]$pids443[0] } else { 0 }
    $staleInfo = Test-ServerStale -ListenPid $listenPid
    if ($staleInfo.Stale) {
      Write-Host ("检测到运行中的服务端 PID={0} 已过期（{1}），正在自动重启加载最新代码..." -f $listenPid, $staleInfo.Reason)
      Stop-Bd2Server
    } else {
      $verTag = if ($staleInfo.RunningVer) { " v$($staleInfo.RunningVer)" } else { '' }
      $pidTag = if ($listenPid -gt 0) { "PID=$listenPid" } else { 'PID=unknown' }
      Write-Host ("服务端已在运行：443/8899 监听 {0}{1}" -f $pidTag, $verTag)
      return
    }
  }

  New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
  $py = Get-PythonPath
  $appPy = Join-Path $ServerDir 'app.py'
  $cmdLine = "cmd.exe /c `"`"$py`" -X utf8 -u `"$appPy`" --tls --port 443 > `"$StdOut`" 2> `"$StdErr`"`""

  $startup = New-CimInstance -ClassName Win32_ProcessStartup -ClientOnly -Property @{ ShowWindow = [uint16]0 }
  $res = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{
    CommandLine = $cmdLine
    CurrentDirectory = $ServerDir
    ProcessStartupInformation = $startup
  }
  if ($res.ReturnValue -ne 0) {
    throw ("Win32_Process.Create 启动失败，ReturnValue={0}" -f $res.ReturnValue)
  }
  $launcherPid = [int]$res.ProcessId

  $up443 = $false
  $up8899 = $false
  for ($i = 0; $i -lt 100; $i++) {
    Start-Sleep -Milliseconds 300
    $up443 = Test-PortListening -Port 443
    $up8899 = Test-PortListening -Port 8899
    if ($up443 -and $up8899) { break }
    # 等待满 2.1s 后检查子进程是否已提前崩溃退出，避免白等满 30s
    if ($i -ge 6) {
      $cmdAlive = [bool](Get-Process -Id $launcherPid -ErrorAction SilentlyContinue)
      if (-not $cmdAlive -and (Get-ServerProcs).Count -eq 0) {
        $tail = Get-StdErrTail
        $msg = "服务端进程已提前退出（443=$up443, 8899=$up8899），请检查 $StdErr"
        if ($tail) { $msg += "`n$tail" }
        throw $msg
      }
    }
  }

  if (-not $up443 -or -not $up8899) {
    $tail = Get-StdErrTail
    $msg = "服务端启动超时（30s，443=$up443, 8899=$up8899），请检查 $StdErr"
    if ($tail) { $msg += "`n$tail" }
    throw $msg
  }
  $pids443 = @(Get-PortOwnerPids -Port 443)
  $pidLabel = if ($pids443.Count -gt 0) { "PID=$($pids443[0])" } else { "LauncherPID=$launcherPid" }
  Write-Host ("服务端已作为独立后台进程启动：{0}（443 + 8899）" -f $pidLabel)
}

function Show-Status {
  $anyListening = $false
  $allPids = @()
  foreach ($port in @(443, 8899)) {
    if (Test-PortListening -Port $port) {
      $anyListening = $true
      $owners = @(Get-PortOwnerPids -Port $port)
      if ($owners.Count -gt 0) {
        foreach ($owner in $owners) {
          Write-Host ("端口 {0} -> PID={1}" -f $port, $owner)
          $allPids += $owner
        }
      } else {
        Write-Host ("端口 {0} -> 正在监听 (PID 未解析)" -f $port)
      }
    }
  }
  if (-not $anyListening) {
    Write-Host '服务端未运行（443 / 8899 均未监听）。'
    return
  }
  $pids = @($allPids | Sort-Object -Unique)
  foreach ($serverPid in $pids) {
    $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$serverPid" -ErrorAction SilentlyContinue
    if ($proc) {
      $parent = Get-CimInstance Win32_Process -Filter "ProcessId=$($proc.ParentProcessId)" -ErrorAction SilentlyContinue
      $parentName = if ($parent) { $parent.Name } else { '(已退出)' }
      Write-Host ("进程 PID={0} Name={1} ParentPID={2} ({3}) StartTime={4}" -f `
        $proc.ProcessId, $proc.Name, $proc.ParentProcessId, $parentName, $proc.CreationDate)
    }
  }
}

switch ($Action) {
  'stop' {
    Stop-Bd2Server
    Show-Status
  }
  'start' {
    Start-Bd2Server
    Show-Status
  }
  'restart' {
    Stop-Bd2Server
    Start-Bd2Server
    Show-Status
  }
  'status' {
    Show-Status
  }
}
