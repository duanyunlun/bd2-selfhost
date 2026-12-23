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
  if ($RelNorm.Equals('server/config/server.json', [System.StringComparison]::OrdinalIgnoreCase)) {
    return $true
  }
  if ($RelNorm.StartsWith('server/cert/', [System.StringComparison]::OrdinalIgnoreCase)) {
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
  if ($RelNorm.StartsWith('mods/', [System.StringComparison]::OrdinalIgnoreCase) -and
      -not $RelNorm.Equals('mods/README.md', [System.StringComparison]::OrdinalIgnoreCase) -and
      -not $RelNorm.Equals('mods/README_EN.md', [System.StringComparison]::OrdinalIgnoreCase)) {
    return $true
  }
  if ($RelNorm.StartsWith('tools/work/', [System.StringComparison]::OrdinalIgnoreCase)) {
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

  # 3) 校验磁盘空间并构建事务型写入列表（VERSION / .payload_sha256 严格放在最后写入）
  $allFiles = @(Get-ChildItem -LiteralPath $stageFull -Recurse -File)
  $totalNeed = [int64]0
  foreach ($sf in $allFiles) { $totalNeed += [int64]$sf.Length }
  try {
    $rootDrive = [System.IO.Path]::GetPathRoot($targetFull)
    if ($rootDrive) {
      $di = New-Object System.IO.DriveInfo($rootDrive)
      if ($di.IsReady -and ($di.AvailableFreeSpace -lt ($totalNeed + 16MB))) {
        throw ("磁盘空间不足: 需要至少 {0:N1} MB，可用 {1:N1} MB" -f (($totalNeed + 16MB) / 1MB), ($di.AvailableFreeSpace / 1MB))
      }
    }
  } catch {
    if ($_.Exception.Message -like '磁盘空间不足*') { throw }
  }

  $normalFiles = New-Object System.Collections.Generic.List[object]
  $finalFiles  = New-Object System.Collections.Generic.List[object]
  foreach ($f in $allFiles) {
    $rel = $f.FullName.Substring($stageFull.Length + 1)
    $relNorm = $rel.Replace('\', '/').TrimStart('/')
    if ([string]::IsNullOrEmpty($relNorm)) { continue }
    if ($relNorm.Equals('VERSION', [System.StringComparison]::OrdinalIgnoreCase) -or
        $relNorm.Equals('.payload_sha256', [System.StringComparison]::OrdinalIgnoreCase)) {
      $finalFiles.Add(@($f, $rel, $relNorm))
    } else {
      $normalFiles.Add(@($f, $rel, $relNorm))
    }
  }

  $rollbackDir = Join-Path $env:TEMP ('bd2-upd-rollback-' + [guid]::NewGuid().ToString('n').Substring(0, 8))
  New-Item -ItemType Directory -Force -Path $rollbackDir | Out-Null
  $backedUp = New-Object System.Collections.Generic.List[object]
  $createdNew = New-Object System.Collections.Generic.List[string]
  $copied = 0
  $skipped = 0

  $ordered = @($normalFiles.ToArray()) + @($finalFiles.ToArray())
  try {
    foreach ($entry in $ordered) {
      $f = $entry[0]
      $rel = [string]$entry[1]
      $relNorm = [string]$entry[2]
      $dstPath = Join-Path $targetFull $rel
      if ((Test-ShouldPreserve -RelNorm $relNorm) -and (Test-Path -LiteralPath $dstPath)) {
        $skipped++
        continue
      }

      $dstParent = Split-Path -Parent $dstPath
      if ($dstParent -and (-not (Test-Path -LiteralPath $dstParent))) {
        New-Item -ItemType Directory -Force -Path $dstParent | Out-Null
      }

      if (Test-Path -LiteralPath $dstPath) {
        $bakPath = Join-Path $rollbackDir $rel
        $bakParent = Split-Path -Parent $bakPath
        if ($bakParent -and (-not (Test-Path -LiteralPath $bakParent))) {
          New-Item -ItemType Directory -Force -Path $bakParent | Out-Null
        }
        Copy-Item -LiteralPath $dstPath -Destination $bakPath -Force
        $backedUp.Add(@($bakPath, $dstPath))
      } else {
        $createdNew.Add($dstPath)
      }

      $done = $false
      $lastErr = $null
      for ($try = 0; $try -lt 6; $try++) {
        try {
          Copy-Item -LiteralPath $f.FullName -Destination $dstPath -Force -ErrorAction Stop
          $done = $true
          break
        } catch {
          $lastErr = $_
          Start-Sleep -Milliseconds 150
        }
      }
      if (-not $done) {
        throw ("覆盖文件失败 {0}: {1}" -f $relNorm, $lastErr.Exception.Message)
      }
      $copied++
    }
  } catch {
    Write-UpdateLog ("写入失败，正在回滚已变更的 {0} 个旧文件: {1}" -f $backedUp.Count, $_.Exception.Message)
    foreach ($pair in $backedUp) {
      try { Copy-Item -LiteralPath $pair[0] -Destination $pair[1] -Force -ErrorAction SilentlyContinue } catch { }
    }
    foreach ($nf in $createdNew) {
      try { if (Test-Path -LiteralPath $nf) { Remove-Item -LiteralPath $nf -Force -ErrorAction SilentlyContinue } } catch { }
    }
    Remove-Item -LiteralPath $rollbackDir -Recurse -Force -ErrorAction SilentlyContinue
    throw
  }
  Remove-Item -LiteralPath $rollbackDir -Recurse -Force -ErrorAction SilentlyContinue

  # 3.5) 保留用户 server.json，但若发行包声明了更高的适配 client_version 或 CDN 版本戳则仅同步这些字段
  try {
    $stageSrvJson = Join-Path $stageFull 'server\config\server.json'
    $targetSrvJson = Join-Path $targetFull 'server\config\server.json'
    if ((Test-Path -LiteralPath $stageSrvJson) -and (Test-Path -LiteralPath $targetSrvJson)) {
      $sObj = Get-Content -LiteralPath $stageSrvJson -Raw -Encoding UTF8 | ConvertFrom-Json
      $tObj = Get-Content -LiteralPath $targetSrvJson -Raw -Encoding UTF8 | ConvertFrom-Json
      $srvJsonDirty = $false
      $sVer = if ($sObj.market -and $sObj.market.client_version) { [string]$sObj.market.client_version } else { '' }
      $tVer = if ($tObj.market -and $tObj.market.client_version) { [string]$tObj.market.client_version } else { '' }
      if ($sVer) {
        $shouldBump = [string]::IsNullOrEmpty($tVer)
        if (-not $shouldBump) {
          try {
            $shouldBump = ([version]$sVer -gt [version]$tVer)
          } catch {
            $shouldBump = ($sVer -ne $tVer)
          }
        }
        if ($shouldBump) {
          if (-not $tObj.PSObject.Properties['market'] -or -not $tObj.market) {
            $tObj | Add-Member -NotePropertyName 'market' -NotePropertyValue ([pscustomobject]@{}) -Force
          }
          if ($tObj.market.PSObject.Properties['client_version']) {
            $tObj.market.client_version = $sVer
          } else {
            $tObj.market | Add-Member -NotePropertyName 'client_version' -NotePropertyValue $sVer -Force
          }
          $srvJsonDirty = $true
          Write-UpdateLog ("已同步 server.json 适配版本 market.client_version: {0} -> {1}" -f $tVer, $sVer)
        }
      }
      if ($sObj.PSObject.Properties['cdn'] -and $sObj.cdn -and $tObj.PSObject.Properties['cdn'] -and $tObj.cdn) {
        foreach ($ck in @('version', 'version_sd', 'mirror_version', 'gamedata_version')) {
          if (-not $sObj.cdn.PSObject.Properties[$ck]) { continue }
          $sv = [string]$sObj.cdn.$ck
          if ($sv -notmatch '^\d{14}$') { continue }
          $tv = if ($tObj.cdn.PSObject.Properties[$ck]) { [string]$tObj.cdn.$ck } else { '' }
          $bumpCdn = [string]::IsNullOrEmpty($tv) -or (($tv -match '^\d{14}$') -and ([string]::CompareOrdinal($sv, $tv) -gt 0))
          if ($bumpCdn) {
            if ($tObj.cdn.PSObject.Properties[$ck]) {
              $tObj.cdn.$ck = $sv
            } else {
              $tObj.cdn | Add-Member -NotePropertyName $ck -NotePropertyValue $sv -Force
            }
            $srvJsonDirty = $true
            Write-UpdateLog ("已同步 server.json CDN 版本 cdn.{0}: {1} -> {2}" -f $ck, $tv, $sv)
          }
        }
      }
      if ($srvJsonDirty) {
        [System.IO.File]::WriteAllText(
          $targetSrvJson,
          ($tObj | ConvertTo-Json -Depth 10),
          (New-Object System.Text.UTF8Encoding($false))
        )
      }
    }
  } catch {
    Write-UpdateLog ("同步 server.json 版本字段跳过: " + $_.Exception.Message)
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
