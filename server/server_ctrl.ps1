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

function Get-ServerProcs {
  @(Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -like '*app.py*' })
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
        $proc = Get-Process -Id $owner -ErrorAction SilentlyContinue
        if ($proc -and $proc.ProcessName -like 'python*') {
          $targetPids += $owner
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

function Start-Bd2Server {
  $l443 = Get-NetTCPConnection -State Listen -LocalPort 443 -ErrorAction SilentlyContinue
  $l8899 = Get-NetTCPConnection -State Listen -LocalPort 8899 -ErrorAction SilentlyContinue
  if ($l443 -and $l8899) {
    Write-Host ("服务端已在运行：443/8899 监听 PID={0}" -f $l443[0].OwningProcess)
    return
  }

  New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
  $py = Get-PythonPath
  $cmdLine = "cmd.exe /c `"`"$py`" -u app.py --tls --port 443 > `"$StdOut`" 2> `"$StdErr`"`""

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
