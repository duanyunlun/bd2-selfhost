# BD2 自建服热更新离线应用器（由 BD2Launcher.exe 在退出前拉起，兼容 PowerShell 5.1 / 7）
param(
  [int]$ParentPid = 0,
  [Parameter(Mandatory = $true)]
  [string]$StageDir,
  [Parameter(Mandatory = $true)]
  [string]$TargetDir,
  [string]$LauncherExe = '',
  [string]$CleanupDir = '',
  [switch]$NoRelaunch
)

$ErrorActionPreference = 'Stop'

function Write-UpdateLog {
  param([string]$Message)
  try {
    $logDir = Join-Path $TargetDir 'launcher'
    if (-not (Test-Path -LiteralPath $logDir)) {
      New-Item -ItemType Directory -Force -Path $logDir | Out-Null
    }
    $logPath = Join-Path $logDir 'update.log'
    $line = ("[{0:yyyy-MM-dd HH:mm:ss}] {1}`r`n" -f (Get-Date), $Message)
    [System.IO.File]::AppendAllText($logPath, $line, (New-Object System.Text.UTF8Encoding($false)))
  } catch { }
}

function Test-ShouldPreserve {
  param([string]$RelNorm)
  if ($RelNorm.StartsWith('server/state/', [System.StringComparison]::OrdinalIgnoreCase) -and
      -not $RelNorm.EndsWith('.py', [System.StringComparison]::OrdinalIgnoreCase)) {
    return $true
  }
  if ($RelNorm.Equals('server/config/live_ops.json', [System.StringComparison]::OrdinalIgnoreCase)) {
    return $true
  }
  if ($RelNorm.StartsWith('client/state/', [System.StringComparison]::OrdinalIgnoreCase)) {
    return $true
  }
  if ($RelNorm.StartsWith('client/profiles/', [System.StringComparison]::OrdinalIgnoreCase)) {
    return $true
  }
  if ($RelNorm.StartsWith('backups/', [System.StringComparison]::OrdinalIgnoreCase)) {
    return $true
  }
  if ($RelNorm.Equals('launcher/config.json', [System.StringComparison]::OrdinalIgnoreCase)) {
    return $true
  }
  if ($RelNorm.Equals('.payload_sha256', [System.StringComparison]::OrdinalIgnoreCase)) {
    return $true
  }
  return $false
}

try {
  $targetFull = [System.IO.Path]::GetFullPath($TargetDir).TrimEnd('\', '/')
  $stageFull = [System.IO.Path]::GetFullPath($StageDir).TrimEnd('\', '/')
  if (-not (Test-Path -LiteralPath $stageFull)) {
    throw "解压临时目录不存在: $stageFull"
  }

  $nested = Join-Path $stageFull 'BD2SelfHost'
  if ((-not (Test-Path -LiteralPath (Join-Path $stageFull 'VERSION'))) -and
      (Test-Path -LiteralPath (Join-Path $nested 'VERSION'))) {
    $stageFull = $nested
  }

  # 1) 等待父启动器进程退出，释放 BD2Launcher.exe 文件句柄
  if ($ParentPid -gt 0) {
    for ($i = 0; $i -lt 60; $i++) {
      $p = Get-Process -Id $ParentPid -ErrorAction SilentlyContinue
      if (-not $p) { break }
      Start-Sleep -Milliseconds 250
    }
  }

  # 2) 若目标目录内还有自身运行时 python.exe (app.py)，安全结束它
  try {
    $pyProcs = @(Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
      Where-Object {
        ($_.CommandLine -like '*app.py*') -and (
          ($_.ExecutablePath -and $_.ExecutablePath.StartsWith($targetFull, [System.StringComparison]::OrdinalIgnoreCase)) -or
          ($_.CommandLine -and ($_.CommandLine.IndexOf($targetFull, [System.StringComparison]::OrdinalIgnoreCase) -ge 0))
        )
      })
    foreach ($pp in $pyProcs) {
      Stop-Process -Id ([int]$pp.ProcessId) -Force -ErrorAction SilentlyContinue
    }
    if ($pyProcs.Count -gt 0) {
      Start-Sleep -Milliseconds 400
    }
  } catch { }

  if (-not (Test-Path -LiteralPath $targetFull)) {
    New-Item -ItemType Directory -Force -Path $targetFull | Out-Null
  }

  # 3) 原子复制补丁文件（严格跳过存档/配置/.payload_sha256）
  $copied = 0
  $skipped = 0
  $srcFiles = @(Get-ChildItem -LiteralPath $stageFull -Recurse -File)
  foreach ($f in $srcFiles) {
    $rel = $f.FullName.Substring($stageFull.Length + 1)
    $relNorm = $rel.Replace('\', '/').TrimStart('/')
    if ([string]::IsNullOrEmpty($relNorm)) { continue }

    $dstPath = Join-Path $targetFull $rel
    if ((Test-ShouldPreserve -RelNorm $relNorm) -and (Test-Path -LiteralPath $dstPath)) {
      $skipped++
      continue
    }

    $dstParent = Split-Path -Parent $dstPath
    if ($dstParent -and (-not (Test-Path -LiteralPath $dstParent))) {
      New-Item -ItemType Directory -Force -Path $dstParent | Out-Null
    }

    $done = $false
    $lastErr = $null
    for ($try = 0; $try -lt 15; $try++) {
      try {
        Copy-Item -LiteralPath $f.FullName -Destination $dstPath -Force -ErrorAction Stop
        $done = $true
        break
      } catch {
        $lastErr = $_
        Start-Sleep -Milliseconds 300
      }
    }
    if (-not $done) {
      throw ("覆盖文件失败 {0}: {1}" -f $relNorm, $lastErr.Exception.Message)
    }
    $copied++
  }

  $newVer = ''
  $verFile = Join-Path $targetFull 'VERSION'
  if (Test-Path -LiteralPath $verFile) {
    $newVer = ([System.IO.File]::ReadAllText($verFile, [System.Text.Encoding]::UTF8)).Trim()
  }
  Write-UpdateLog ("热更新完成: v{0}, 写入 {1} 个文件, 保留现有配置/存档 {2} 项" -f $newVer, $copied, $skipped)

  # 4) 清理解压与下载临时文件（仅清理暂存子目录与压缩包）
  try {
    if ($CleanupDir -and (Test-Path -LiteralPath $CleanupDir)) {
      Get-ChildItem -LiteralPath $CleanupDir -Force -ErrorAction SilentlyContinue | ForEach-Object {
        if ($_.Name -ne 'run_apply.ps1') {
          Remove-Item -LiteralPath $_.FullName -Recurse -Force -ErrorAction SilentlyContinue
        }
      }
    } else {
      Remove-Item -LiteralPath $StageDir -Recurse -Force -ErrorAction SilentlyContinue
    }
  } catch { }

  # 5) 重新拉起新版 BD2Launcher.exe
  if (-not $NoRelaunch) {
    $exeToRun = if ($LauncherExe) { $LauncherExe } else { Join-Path $targetFull 'BD2Launcher.exe' }
    if (Test-Path -LiteralPath $exeToRun) {
      Start-Process -FilePath $exeToRun -WorkingDirectory $targetFull | Out-Null
    }
  }
} catch {
  Write-UpdateLog ("热更新异常: " + $_.Exception.Message)
  if (-not $NoRelaunch) {
    try {
      Add-Type -AssemblyName PresentationFramework -ErrorAction SilentlyContinue
      [System.Windows.MessageBox]::Show(
        ("热更新应用失败，请关闭占用程序后重试或前往发布页手动覆盖：`n" + $_.Exception.Message),
        'BD2SelfHost 热更新失败',
        [System.Windows.MessageBoxButton]::OK,
        [System.Windows.MessageBoxImage]::Error
      ) | Out-Null
    } catch { }
  }
  exit 1
}
