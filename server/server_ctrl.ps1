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

function Get-ServerProcs {
  $listenPids = @()
  foreach ($port in @(443, 8899)) {
    foreach ($c in @(Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue)) {
      if ([int]$c.OwningProcess -gt 0) { $listenPids += [int]$c.OwningProcess }
    }
  }
  @(Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
    Where-Object { Test-IsWorkspaceServerProc -Proc $_ -ListenPids $listenPids })
}

function Stop-Bd2Server {
  $targetPids = @()
  foreach ($p in (Get-ServerProcs)) {
    $targetPids += [int]$p.ProcessId
  }
  foreach ($port in @(443, 8899)) {
    $conns = Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue
    foreach ($c in $conns) {
      $owner = [int]$c.OwningProcess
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
    for ($i = 0; $i -lt 20; $i++) {
      $l443 = Get-NetTCPConnection -State Listen -LocalPort 443 -ErrorAction SilentlyContinue
      $l8899 = Get-NetTCPConnection -State Listen -LocalPort 8899 -ErrorAction SilentlyContinue
      if (-not $l443 -and -not $l8899 -and (Get-ServerProcs).Count -eq 0) { break }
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

function Start-Bd2Server {
  $l443 = @(Get-NetTCPConnection -State Listen -LocalPort 443 -ErrorAction SilentlyContinue)
  $l8899 = @(Get-NetTCPConnection -State Listen -LocalPort 8899 -ErrorAction SilentlyContinue)
  if ($l443.Count -gt 0 -and $l8899.Count -gt 0) {
    $listenPid = [int]$l443[0].OwningProcess
    $staleInfo = Test-ServerStale -ListenPid $listenPid
    if ($staleInfo.Stale) {
      Write-Host ("检测到运行中的服务端 PID={0} 已过期（{1}），正在自动重启加载最新代码..." -f $listenPid, $staleInfo.Reason)
      Stop-Bd2Server
    } else {
      $verTag = if ($staleInfo.RunningVer) { " v$($staleInfo.RunningVer)" } else { '' }
      Write-Host ("服务端已在运行：443/8899 监听 PID={0}{1}" -f $listenPid, $verTag)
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

  for ($i = 0; $i -lt 25; $i++) {
    Start-Sleep -Milliseconds 400
    $l443 = Get-NetTCPConnection -State Listen -LocalPort 443 -ErrorAction SilentlyContinue
    $l8899 = Get-NetTCPConnection -State Listen -LocalPort 8899 -ErrorAction SilentlyContinue
    if ($l443 -and $l8899) { break }
  }

  if (-not $l443 -or -not $l8899) {
    throw "服务端启动超时，请检查 $StdErr"
  }
  Write-Host ("服务端已作为独立后台进程启动：PID={0}（443 + 8899）" -f $l443[0].OwningProcess)
}

function Show-Status {
  $ports = Get-NetTCPConnection -State Listen -LocalPort 443, 8899 -ErrorAction SilentlyContinue |
    Sort-Object LocalPort
  if (-not $ports) {
    Write-Host '服务端未运行（443 / 8899 均未监听）。'
    return
  }
  $pids = $ports | Select-Object -ExpandProperty OwningProcess -Unique
  foreach ($portRow in $ports) {
    Write-Host ("端口 {0} -> PID={1}" -f $portRow.LocalPort, $portRow.OwningProcess)
  }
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
