# BD2 Mod Studio (8199) 与 ComfyUI (8188) 独立后台进程控制脚本
#
#   pwsh tools\mod_studio_ctrl.ps1 -Action start
#   pwsh tools\mod_studio_ctrl.ps1 -Action stop
#   pwsh tools\mod_studio_ctrl.ps1 -Action restart
#   pwsh tools\mod_studio_ctrl.ps1 -Action status
#
# 通过 WMI (Win32_Process.Create) 启动，与启动器窗口进程树完全隔离，互不影响。
param(
  [ValidateSet('start', 'stop', 'restart', 'status')]
  [string]$Action = 'status',
  [int]$Port = 8199,
  [int]$ComfyPort = 8188,
  [switch]$KeepComfyUI
)

$ErrorActionPreference = 'Stop'
$ToolsDir = $PSScriptRoot
$RootDir = [System.IO.Path]::GetFullPath((Split-Path -Parent $ToolsDir)).TrimEnd('\', '/')
$StudioPy = Join-Path $ToolsDir 'mod_studio.py'
$ToolPy = Join-Path $ToolsDir 'spine_atlas_tool.py'
$LogDir = Join-Path $ToolsDir 'logs'
$StdOut = Join-Path $LogDir 'mod_studio_stdout.log'
$StdErr = Join-Path $LogDir 'mod_studio_stderr.log'

function Test-PythonHasPil {
  param([string]$PyExe)
  if (-not $PyExe) { return $false }
  if (($PyExe -ne 'python') -and ($PyExe -ne 'python.exe') -and (-not (Test-Path -LiteralPath $PyExe))) { return $false }
  try {
    & $PyExe -c "import PIL" 2>$null | Out-Null
    return ($LASTEXITCODE -eq 0)
  } catch {
    return $false
  }
}

function Get-PythonPath {
  $candidates = New-Object System.Collections.Generic.List[string]
  if ($env:BD2_MOD_STUDIO_PYTHON) { $candidates.Add($env:BD2_MOD_STUDIO_PYTHON) }
  if ($env:BD2_PYTHON_EXE) { $candidates.Add($env:BD2_PYTHON_EXE) }

  $envCfg = Join-Path $RootDir 'client\env_config.ps1'
  if (Test-Path $envCfg) {
    try {
      . $envCfg
      $resolved = Get-BD2PythonExe
      if ($resolved) { $candidates.Add($resolved) }
    } catch { }
  }

  # 系统 Python（如已安装 pip install pillow）
  $sysCmd = Get-Command 'python.exe' -ErrorAction SilentlyContinue
  if (-not $sysCmd) { $sysCmd = Get-Command 'python' -ErrorAction SilentlyContinue }
  if ($sysCmd -and $sysCmd.Source -and ($sysCmd.Source -notlike '*WindowsApps\python.exe')) {
    $candidates.Add($sysCmd.Source)
  }
  $pyLauncher = Get-Command 'py.exe' -ErrorAction SilentlyContinue
  if ($pyLauncher -and $pyLauncher.Source) {
    try {
      $py3 = (& $pyLauncher.Source -3 -c "import sys; print(sys.executable)" 2>$null | Select-Object -First 1)
      if ($py3) { $candidates.Add($py3.Trim()) }
    } catch { }
  }

  # ComfyUI Portable 内置 python_embeded（通常已预装 Pillow）
  if ($env:BD2_MOD_STUDIO_COMFY_ROOT) {
    $candidates.Add((Join-Path (Split-Path -Parent $env:BD2_MOD_STUDIO_COMFY_ROOT) 'python_embeded\python.exe'))
  }
  $candidates.Add('D:\AI\ComfyUI_windows_portable\python_embeded\python.exe')
  $candidates.Add((Join-Path $RootDir 'python_embeded\python.exe'))
  $candidates.Add((Join-Path $env:USERPROFILE '.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe'))

  $seen = New-Object 'System.Collections.Generic.HashSet[string]' ([System.StringComparer]::OrdinalIgnoreCase)
  foreach ($cand in $candidates) {
    if ([string]::IsNullOrWhiteSpace($cand)) { continue }
    $c = $cand.Trim()
    if (-not $seen.Add($c)) { continue }
    if (Test-PythonHasPil -PyExe $c) { return $c }
  }

  throw '未检测到包含 Pillow (PIL) 的 Python 运行时（发行包内置精简 Python 不含 Pillow）；请在系统 Python 执行 pip install pillow，或设置 BD2_MOD_STUDIO_PYTHON 指向含 Pillow 的 python.exe。 / Python runtime with Pillow (PIL) not found (the bundled portable Python does not include Pillow). Install Python 3.10+ and run "pip install pillow", or set BD2_MOD_STUDIO_PYTHON to a python.exe with Pillow (e.g. ComfyUI python_embeded\python.exe).'
}

function Test-IsWorkspaceModStudioProc {
  param(
    $Proc,
    [int[]]$ListenPids = @()
  )
  if (-not $Proc) { return $false }
  $cmd = [string]$Proc.CommandLine
  if (-not $cmd) { return $false }
  if ($cmd -match '(?i)(?:^|[\\/\s"])app\.py(?:\s|"|$)') { return $false }
  if ($cmd -notmatch '(?i)(?:^|[\\/\s"])mod_studio\.py(?:\s|"|$)') { return $false }

  if ($cmd.IndexOf($ToolsDir, [System.StringComparison]::OrdinalIgnoreCase) -ge 0 -or
      $cmd.IndexOf($RootDir, [System.StringComparison]::OrdinalIgnoreCase) -ge 0) {
    return $true
  }
  if ($cmd -match '(?i)([A-Za-z]:\\[^\s"]*?[\\/]mod_studio\.py)(?:\s|"|$)') {
    try {
      $otherPath = [System.IO.Path]::GetFullPath($Matches[1])
      if ($otherPath.StartsWith($RootDir, [System.StringComparison]::OrdinalIgnoreCase)) {
        return $true
      }
    } catch { }
  }
  if ($ListenPids -contains ([int]$Proc.ProcessId)) {
    return $true
  }
  return $false
}

function Test-IsLocalComfyUIProc {
  param(
    $Proc,
    [int[]]$ListenPids = @()
  )
  if (-not $Proc) { return $false }
  $cmd = [string]$Proc.CommandLine
  if (-not $cmd) { return $false }
  if ($cmd -notmatch '(?i)ComfyUI[\\/]main\.py(?:\s|"|$)') { return $false }
  if ($cmd -match '(?:^|\s)--port(?:=|\s+)(\d+)(?:\s|$)') {
    if ([int]$Matches[1] -ne $ComfyPort) { return $false }
    return $true
  }
  if ($ListenPids -contains ([int]$Proc.ProcessId)) { return $true }
  $exe = [string]$Proc.ExecutablePath
  if ($ComfyPort -eq 8188 -and $exe -and ($exe -match '(?i)ComfyUI_windows_portable')) { return $true }
  return $false
}

function Get-ListenPidsForPort {
  param([int]$TargetPort)
  $pids = @()
  foreach ($c in @(Get-NetTCPConnection -State Listen -LocalPort $TargetPort -ErrorAction SilentlyContinue)) {
    if ([int]$c.OwningProcess -gt 0) {
      $pids += [int]$c.OwningProcess
    }
  }
  return @($pids | Sort-Object -Unique)
}

function Get-ModStudioProcs {
  $listenPids = Get-ListenPidsForPort -TargetPort $Port
  $procs = @(Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" -ErrorAction SilentlyContinue |
    Where-Object { Test-IsWorkspaceModStudioProc -Proc $_ -ListenPids $listenPids })
  return $procs
}

function Get-ComfyUIProcs {
  $listenPids = Get-ListenPidsForPort -TargetPort $ComfyPort
  $procs = @(Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" -ErrorAction SilentlyContinue |
    Where-Object { Test-IsLocalComfyUIProc -Proc $_ -ListenPids $listenPids })
  return $procs
}

function Stop-ProcTreeSafe {
  param([int[]]$PidList)
  $cleanPids = @($PidList | Where-Object { $_ -gt 0 } | Sort-Object -Unique)
  foreach ($tpid in $cleanPids) {
    $children = @(Get-CimInstance Win32_Process -Filter ("ParentProcessId={0}" -f $tpid) -ErrorAction SilentlyContinue)
    foreach ($ch in $children) {
      $cpid = [int]$ch.ProcessId
      if ($cpid -gt 0 -and ($cleanPids -notcontains $cpid)) {
        Stop-Process -Id $cpid -Force -ErrorAction SilentlyContinue
      }
    }
    Stop-Process -Id $tpid -Force -ErrorAction SilentlyContinue
  }
}

function Test-ModStudioStale {
  param([int]$ListenPid)
  if ($ListenPid -le 0) { return @{ Stale = $false; Reason = '' } }
  $proc = Get-CimInstance Win32_Process -Filter ("ProcessId={0}" -f $ListenPid) -ErrorAction SilentlyContinue
  if (-not $proc -or -not $proc.CreationDate) {
    return @{ Stale = $false; Reason = '' }
  }
  $startTime = [datetime]$proc.CreationDate
  foreach ($f in @($StudioPy, $ToolPy)) {
    if (Test-Path $f) {
      $item = Get-Item -LiteralPath $f -ErrorAction SilentlyContinue
      if ($item -and $item.LastWriteTime -gt $startTime.AddSeconds(1)) {
        return @{
          Stale = $true
          Reason = ("源码文件 {0} ({1:HH:mm:ss}) 晚于进程启动时间 ({2:HH:mm:ss})" -f $item.Name, $item.LastWriteTime, $startTime)
        }
      }
    }
  }
  return @{ Stale = $false; Reason = '' }
}

function Stop-ModStudio {
  param([switch]$OnlyStudio)

  $studioListenPids = Get-ListenPidsForPort -TargetPort $Port
  $comfyListenPids = if (-not $OnlyStudio -and -not $KeepComfyUI) { Get-ListenPidsForPort -TargetPort $ComfyPort } else { @() }

  # 1) 尽最大努力先发优雅中止请求，避免生图任务或显存处于半写入状态
  if ($studioListenPids.Count -gt 0) {
    try {
      Invoke-RestMethod -Method Post -Uri ("http://127.0.0.1:{0}/api/generate/cancel" -f $Port) -Body '{}' -ContentType 'application/json' -TimeoutSec 2 | Out-Null
    } catch { }
  }
  if (-not $OnlyStudio -and -not $KeepComfyUI -and $comfyListenPids.Count -gt 0) {
    try {
      Invoke-RestMethod -Method Post -Uri ("http://127.0.0.1:{0}/interrupt" -f $ComfyPort) -TimeoutSec 2 | Out-Null
    } catch { }
  }

  # 2) 收集工作区 Mod Studio PIDs（严格匹配，绝不误杀 app.py）
  $studioPids = @()
  foreach ($p in (Get-ModStudioProcs)) {
    $studioPids += [int]$p.ProcessId
  }
  foreach ($owner in $studioListenPids) {
    if ($studioPids -notcontains $owner) {
      $cim = Get-CimInstance Win32_Process -Filter ("ProcessId={0}" -f $owner) -ErrorAction SilentlyContinue
      if ($cim -and (Test-IsWorkspaceModStudioProc -Proc $cim -ListenPids @($owner))) {
        $studioPids += $owner
      } elseif ($cim) {
        Write-Host ("  [!] 端口 {0} 被非 Mod Studio 进程占用 (PID={1}, Name={2})，已跳过强杀" -f $Port, $owner, $cim.Name) -ForegroundColor Yellow
      }
    }
  }
  $studioPids = @($studioPids | Sort-Object -Unique)

  if ($studioPids.Count -gt 0) {
    foreach ($spid in $studioPids) {
      Write-Host ("正在停止改图工作台 PID={0}..." -f $spid)
      # 仅终止 mod_studio.py 自身，不连带强杀子进程（避免 -OnlyStudio/-KeepComfyUI 时误杀其拉起的 ComfyUI）
      Stop-Process -Id $spid -Force -ErrorAction SilentlyContinue
    }
  } else {
    Write-Host '当前没有运行中的 BD2 改图工作台进程。'
  }

  # 3) 收集并停止本地 ComfyUI PIDs
  $comfyPids = @()
  if (-not $OnlyStudio -and -not $KeepComfyUI) {
    foreach ($p in (Get-ComfyUIProcs)) {
      $comfyPids += [int]$p.ProcessId
    }
    foreach ($owner in $comfyListenPids) {
      if ($comfyPids -notcontains $owner) {
        $cim = Get-CimInstance Win32_Process -Filter ("ProcessId={0}" -f $owner) -ErrorAction SilentlyContinue
        if ($cim -and (Test-IsLocalComfyUIProc -Proc $cim -ListenPids @($owner))) {
          $comfyPids += $owner
        } elseif ($cim) {
          Write-Host ("  [!] 端口 {0} 被非 ComfyUI 进程占用 (PID={1}, Name={2})，已跳过强杀" -f $ComfyPort, $owner, $cim.Name) -ForegroundColor Yellow
        }
      }
    }
    $comfyPids = @($comfyPids | Sort-Object -Unique)
    if ($comfyPids.Count -gt 0) {
      foreach ($cpid in $comfyPids) {
        Write-Host ("正在停止 ComfyUI PID={0}..." -f $cpid)
      }
      Stop-ProcTreeSafe -PidList $comfyPids
    }
  }

  # 4) 等待端口和进程完全退出
  for ($i = 0; $i -lt 20; $i++) {
    $lStudio = Get-ListenPidsForPort -TargetPort $Port
    $pStudio = Get-ModStudioProcs
    $comfyAlive = $false
    if (-not $OnlyStudio -and -not $KeepComfyUI) {
      $lComfy = Get-ListenPidsForPort -TargetPort $ComfyPort
      $pComfy = Get-ComfyUIProcs
      if ($lComfy.Count -gt 0 -or $pComfy.Count -gt 0) { $comfyAlive = $true }
    }
    if ($lStudio.Count -eq 0 -and $pStudio.Count -eq 0 -and -not $comfyAlive) { break }
    Start-Sleep -Milliseconds 300
  }

  if (-not $OnlyStudio) {
    $stoppedStudio = ($studioPids.Count -gt 0)
    $stoppedComfy = ($comfyPids.Count -gt 0)
    if ($stoppedStudio -and $stoppedComfy) {
      Write-Host ("SUMMARY:已停止改图工作台 ({0}) 与 ComfyUI ({1})" -f $Port, $ComfyPort)
    } elseif ($stoppedStudio) {
      Write-Host ("SUMMARY:已停止改图工作台 ({0})" -f $Port)
    } elseif ($stoppedComfy) {
      Write-Host ("SUMMARY:已停止 ComfyUI ({0})" -f $ComfyPort)
    } else {
      Write-Host 'SUMMARY:改图工作台与 ComfyUI 均未在运行'
    }
  }
}

function Start-ModStudio {
  if (-not (Test-Path $StudioPy)) {
    throw ("未找到改图工作台入口脚本: {0}" -f $StudioPy)
  }

  $listenPids = Get-ListenPidsForPort -TargetPort $Port
  if ($listenPids.Count -gt 0) {
    $ownerPid = [int]$listenPids[0]
    $ownerProc = Get-CimInstance Win32_Process -Filter ("ProcessId={0}" -f $ownerPid) -ErrorAction SilentlyContinue
    if (-not (Test-IsWorkspaceModStudioProc -Proc $ownerProc -ListenPids @($ownerPid))) {
      $procName = if ($ownerProc) { $ownerProc.Name } else { 'unknown' }
      throw ("端口 {0} 已被其他进程占用 (PID={1}, Name={2})" -f $Port, $ownerPid, $procName)
    }
    $staleInfo = Test-ModStudioStale -ListenPid $ownerPid
    if ($staleInfo.Stale) {
      Write-Host ("检测到改图工作台 PID={0} 已过期（{1}），正在自动重启加载最新代码..." -f $ownerPid, $staleInfo.Reason)
      Stop-ModStudio -OnlyStudio
    } else {
      Write-Host ("改图工作台已在运行：http://127.0.0.1:{0} (PID={1})" -f $Port, $ownerPid)
      Write-Host ("SUMMARY:改图工作台已在运行 (http://127.0.0.1:{0})" -f $Port)
      return
    }
  }

  New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
  $py = Get-PythonPath
  $cmdLine = "cmd.exe /c `"set `"PYTHONIOENCODING=utf-8`" && set `"PYTHONUTF8=1`" && `"$py`" -u `"$StudioPy`" --host 127.0.0.1 --port $Port > `"$StdOut`" 2> `"$StdErr`"`""

  $startup = New-CimInstance -ClassName Win32_ProcessStartup -ClientOnly -Property @{ ShowWindow = [uint16]0 }
  $res = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{
    CommandLine = $cmdLine
    CurrentDirectory = $RootDir
    ProcessStartupInformation = $startup
  }
  if ($res.ReturnValue -ne 0) {
    throw ("Win32_Process.Create 启动改图工作台失败，ReturnValue={0}" -f $res.ReturnValue)
  }

  $startedPids = @()
  for ($i = 0; $i -lt 40; $i++) {
    Start-Sleep -Milliseconds 300
    $startedPids = Get-ListenPidsForPort -TargetPort $Port
    if ($startedPids.Count -gt 0) { break }
  }

  if ($startedPids.Count -eq 0) {
    $errTail = ''
    if (Test-Path $StdErr) {
      try {
        $tailLines = @(Get-Content -LiteralPath $StdErr -Tail 12 -ErrorAction SilentlyContinue)
        if ($tailLines.Count -gt 0) {
          $errTail = "`n" + ($tailLines -join "`n")
        }
      } catch { }
    }
    throw ("改图工作台启动超时（端口 {0} 未监听），日志: {1}{2}" -f $Port, $StdErr, $errTail)
  }

  Write-Host ("改图工作台已作为独立后台进程启动：PID={0} (http://127.0.0.1:{1})" -f $startedPids[0], $Port)
  Write-Host ("SUMMARY:已启动改图工作台 (http://127.0.0.1:{0})" -f $Port)
}

function Show-Status {
  $lStudio = Get-ListenPidsForPort -TargetPort $Port
  if ($lStudio.Count -gt 0) {
    Write-Host ("改图工作台：运行中 (端口 {0}, PID={1})" -f $Port, ($lStudio -join ','))
  } else {
    Write-Host ("改图工作台：未运行 (端口 {0} 未监听)" -f $Port)
  }
  $lComfy = Get-ListenPidsForPort -TargetPort $ComfyPort
  if ($lComfy.Count -gt 0) {
    Write-Host ("ComfyUI：运行中 (端口 {0}, PID={1})" -f $ComfyPort, ($lComfy -join ','))
  } else {
    Write-Host ("ComfyUI：未运行 (端口 {0} 未监听)" -f $ComfyPort)
  }
}

switch ($Action) {
  'stop' {
    Stop-ModStudio
    Show-Status
  }
  'start' {
    Start-ModStudio
    Show-Status
  }
  'restart' {
    Stop-ModStudio
    Start-ModStudio
    Show-Status
  }
  'status' {
    Show-Status
  }
}
