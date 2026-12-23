# BD2 环境自检与一键初始化（给非技术朋友使用，兼容 Windows PowerShell 5.1 与 PowerShell 7）
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File launcher\setup_env.ps1 -Action check
#   powershell -NoProfile -ExecutionPolicy Bypass -File launcher\setup_env.ps1 -Action init
param(
  [ValidateSet('check', 'init')]
  [string]$Action = 'check',
  [string]$GameDir = '',
  [string]$CacheDir = '',
  [string]$PythonExe = '',
  [string]$UserProfile = ''
)

$ErrorActionPreference = 'Stop'
$RootDir = Split-Path -Parent $PSScriptRoot
. (Join-Path $RootDir 'client\env_config.ps1')

$ActualProfile = if ($UserProfile) { $UserProfile } else { $env:USERPROFILE }
$PsExe     = Get-BD2PsExe
$GameDir   = Get-BD2GameDir -Explicit $GameDir
$CacheDir  = Get-BD2CacheDir -Explicit $CacheDir -GameDir $GameDir
$PythonExe = Get-BD2PythonExe -Explicit $PythonExe
$CertPem   = Join-Path $RootDir 'server\cert\server.pem'
$LlGame    = Join-Path $ActualProfile 'AppData\LocalLow\Gamfs\BrownDust II'
$StateRoot = Join-Path $RootDir 'client\state'
$OrigBak   = Join-Path $RootDir 'backups\original-managed\Assembly-CSharp.dll'
$HostsPath = Join-Path $env:SystemRoot 'System32\drivers\etc\hosts'
$Hashes    = Get-BD2ManifestHashes

function Get-IntegrityLabel([string]$path) {
  return (Get-BD2IntegrityLabel -Path $path)
}

function Get-EnvironmentReport {
  $dllPath = Join-Path $GameDir 'BrownDust II_Data\Managed\Assembly-CSharp.dll'
  $gameExists = (Test-Path (Join-Path $GameDir 'BrownDust II.exe'))
  $dllHash = ''
  $mode = 'unknown'
  if (Test-Path $dllPath) {
    $fullDllHash = Get-BD2FileSha256 -Path $dllPath
    if ($fullDllHash.Length -ge 8) { $dllHash = $fullDllHash.Substring(0, 8).ToUpper() }
    if ($dllHash -eq $Hashes.patched) { $mode = 'private' }
    elseif ($dllHash -eq $Hashes.official) { $mode = 'official' }
  }
  if ($mode -eq 'unknown') {
    $mFile = Join-Path $RootDir 'client\profiles\mode.txt'
    if (Test-Path $mFile) {
      $mTxt = (Get-Content $mFile -Raw -ErrorAction SilentlyContinue).Trim()
      if ($mTxt) { $mode = $mTxt }
    }
  }

  $pyVersion = ''
  $pyOk = $false
  if ($PythonExe -and (Test-Path $PythonExe)) {
    try {
      $verOut = (& $PythonExe -c "import sys; print('%d.%d.%d' % sys.version_info[:3]); import Crypto.Cipher.AES; print(int(sys.version_info >= (3,10)))" 2>$null)
      if ($verOut) {
        $lines = @($verOut)
        if ($lines.Count -ge 1) { $pyVersion = $lines[0].Trim() }
        if ($lines.Count -ge 2 -and $lines[1].Trim() -eq '1') { $pyOk = $true }
      }
    } catch { }
  }

  $certPemExists = Test-Path $CertPem
  $certThumb = ''
  $certTrusted = $false
  if ($certPemExists) {
    try {
      $certObj = New-Object System.Security.Cryptography.X509Certificates.X509Certificate2($CertPem)
      $certThumb = $certObj.Thumbprint.ToUpper()
      $lm = @(Get-ChildItem 'Cert:\LocalMachine\Root' -ErrorAction SilentlyContinue | Where-Object { $_.Thumbprint -eq $certThumb })
      $cu = @(Get-ChildItem 'Cert:\CurrentUser\Root' -ErrorAction SilentlyContinue | Where-Object { $_.Thumbprint -eq $certThumb })
      if ($lm.Count -gt 0 -or $cu.Count -gt 0) { $certTrusted = $true }
    } catch { }
  }

  $llItem = Get-Item -LiteralPath $LlGame -Force -ErrorAction SilentlyContinue
  $llExists = ($null -ne $llItem)
  $llIsJunction = ($llItem -and ($llItem.LinkType -eq 'Junction'))
  $llTarget = ''
  if ($llIsJunction -and $llItem.Target) { $llTarget = (@($llItem.Target)[0]) }

  $integTarget = $GameDir
  if ($GameDir -match '(?i)^(.+\\Neowiz)(?:\\|$)') { $integTarget = $Matches[1] }
  $integLevel = Get-IntegrityLabel $integTarget
  $exePath = Join-Path $GameDir 'BrownDust II.exe'
  $exeLevel = if (Test-Path -LiteralPath $exePath) { Get-IntegrityLabel $exePath } else { 'Medium' }
  $integOk = ($integLevel -eq 'Medium') -and ($exeLevel -eq 'Medium')
  if (($integLevel -eq 'Medium') -and ($exeLevel -ne 'Medium')) { $integLevel = $exeLevel }

  $leftover = @(Get-Content $HostsPath -ErrorAction SilentlyContinue |
    Where-Object { $_ -match '^\s*127\.0\.0\.1\s+\S*bd2\.pmang\.cloud' })
  $hostsClean = ($leftover.Count -eq 0)

  $l443 = @(Get-NetTCPConnection -State Listen -LocalPort 443 -ErrorAction SilentlyContinue)
  $l8899 = @(Get-NetTCPConnection -State Listen -LocalPort 8899 -ErrorAction SilentlyContinue)
  $srvRunning = ($l443.Count -gt 0 -and $l8899.Count -gt 0)
  $srvPid = 0
  if ($l443.Count -gt 0) { $srvPid = [int]$l443[0].OwningProcess }

  $gameProcs = @(Get-Process -Name 'BrownDust*' -ErrorAction SilentlyContinue)
  $gameRunning = ($gameProcs.Count -gt 0)

  $allReady = ($gameExists -and $pyOk -and $certTrusted -and $llIsJunction -and $integOk -and $hostsClean)

  return [pscustomobject]@{
    root = $RootDir
    ps_exe = $PsExe
    all_ready = $allReady
    mode = $mode
    game_dir = [pscustomobject]@{
      path = $GameDir
      ok = $gameExists
      dll_hash = $dllHash
      orig_backup_exists = (Test-Path $OrigBak)
    }
    cache_dir = [pscustomobject]@{
      path = $CacheDir
      ok = (Test-BD2CacheDirValid $CacheDir)
    }
    python = [pscustomobject]@{
      path = $PythonExe
      ok = $pyOk
      version = $pyVersion
    }
    cert = [pscustomobject]@{
      pem_exists = $certPemExists
      thumbprint = $certThumb
      ok = $certTrusted
    }
    state_junction = [pscustomobject]@{
      ll_path = $LlGame
      exists = $llExists
      ok = $llIsJunction
      target = $llTarget
    }
    integrity = [pscustomobject]@{
      target = $integTarget
      level = $integLevel
      ok = $integOk
    }
    hosts = [pscustomobject]@{
      ok = $hostsClean
      leftover_count = $leftover.Count
    }
    server = [pscustomobject]@{
      running = $srvRunning
      port_443 = ($l443.Count -gt 0)
      port_8899 = ($l8899.Count -gt 0)
      pid = $srvPid
    }
    game = [pscustomobject]@{
      running = $gameRunning
      pids = @($gameProcs | ForEach-Object { [int]$_.Id })
    }
  }
}

if ($Action -eq 'check') {
  $rep = Get-EnvironmentReport
  $json = $rep | ConvertTo-Json -Depth 6
  Write-Output $json
  exit 0
}

# ---- Action: init ----
$rep = Get-EnvironmentReport
if (-not $rep.game_dir.ok) {
  throw ("未找到 BrownDust II.exe：{0}`n请在设置中先选择正确的游戏安装目录。" -f $GameDir)
}

$needAdmin = (-not $rep.cert.ok) -or (-not $rep.integrity.ok) -or (-not $rep.hosts.ok)
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
  [Security.Principal.WindowsBuiltInRole]::Administrator)

if ($needAdmin -and -not $isAdmin) {
  Write-Host '需要管理员权限完成环境初始化（安装本地证书 / 调整目录完整性），正在提权...'
  $argv = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$PSCommandPath`"", '-Action', 'init', '-GameDir', "`"$GameDir`"", '-UserProfile', "`"$ActualProfile`"")
  if ($CacheDir) { $argv += @('-CacheDir', "`"$CacheDir`"") }
  if ($PythonExe) { $argv += @('-PythonExe', "`"$PythonExe`"") }
  $proc = Start-Process -FilePath $PsExe -Verb RunAs -ArgumentList $argv -WorkingDirectory $RootDir -Wait -PassThru
  if ($proc.ExitCode -ne 0) {
    throw ("管理员初始化失败，退出码: {0}" -f $proc.ExitCode)
  }
  Write-Host '管理员阶段初始化完成。'
  exit 0
}

# 1) 备份原版 DLL（如果尚未备份且当前并非自建服补丁态）
$dllPath = Join-Path $GameDir 'BrownDust II_Data\Managed\Assembly-CSharp.dll'
if (-not (Test-Path $OrigBak) -and $rep.game_dir.dll_hash -and ($rep.game_dir.dll_hash -ne $Hashes.patched)) {
  New-Item -ItemType Directory -Force -Path (Split-Path -Parent $OrigBak) | Out-Null
  Copy-Item $dllPath $OrigBak -Force
  Write-BD2OriginalBackupManifest -BackupDir (Split-Path -Parent $OrigBak) -Source 'setup_env'
  Write-Host ("[OK] 已自动备份官方原版 DLL -> {0}" -f $OrigBak)
} else {
  Write-Host '[OK] 原版 DLL 备份检查通过'
}

# 2) 安装本地 HTTPS 自签证书到受信任的根证书颁发机构
if (-not $rep.cert.ok) {
  if (-not (Test-Path $CertPem)) {
    $makeCert = Join-Path $RootDir 'client\patches\make_cert.ps1'
    if (Test-Path $makeCert) {
      Write-Host '正在生成本地 HTTPS 证书...'
      & $PsExe -NoProfile -ExecutionPolicy Bypass -File $makeCert -OutDir (Join-Path $RootDir 'server\cert')
      if ($LASTEXITCODE -ne 0) { throw "生成本地证书失败 (exit=$LASTEXITCODE)" }
    } else {
      throw "缺少证书文件: $CertPem"
    }
  }
  Write-Host '正在导入本地 HTTPS 证书到受信任的根证书...'
  & certutil.exe -addstore -f Root $CertPem | Out-Host
  if ($LASTEXITCODE -ne 0) { throw '导入证书失败' }
  Write-Host '[OK] 本地 HTTPS 证书已信任'
} else {
  Write-Host '[OK] 本地 HTTPS 证书已信任'
}

# 3) 迁移/建立双模式 LocalLow 数据目录 junction
foreach ($m in @('official', 'private')) {
  $p = Join-Path $StateRoot $m
  if (-not (Test-Path $p)) { New-Item -ItemType Directory -Force -Path $p | Out-Null }
}
if (-not $rep.state_junction.ok) {
  $llItem = Get-Item -LiteralPath $LlGame -Force -ErrorAction SilentlyContinue
  if ($llItem) {
    Write-Host '正在迁移 LocalLow 游戏数据为双模式隔离目录...'
    & $PsExe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $RootDir 'client\migrate_state.ps1') -GameDir $GameDir
    if ($LASTEXITCODE -ne 0) { throw "LocalLow 数据目录迁移失败 (exit=$LASTEXITCODE)" }
  } else {
    $parentLl = Split-Path -Parent $LlGame
    if (-not (Test-Path $parentLl)) { New-Item -ItemType Directory -Force -Path $parentLl | Out-Null }
    $privDir = Join-Path $StateRoot 'private'
    New-Item -ItemType Junction -Path $LlGame -Target $privDir | Out-Null
    Write-Host ("[OK] 已创建存档隔离目录映射: {0} -> {1}" -f $LlGame, $privDir)
  }
} else {
  Write-Host '[OK] 双模式存档隔离 junction 已就绪'
}

# 4) 调整游戏目录完整性级别为 Medium
if (-not $rep.integrity.ok) {
  Write-Host '正在修正游戏目录完整性权限为 Medium...'
  & $PsExe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $RootDir 'client\fix_integrity.ps1') -Mode private -GameDir $GameDir
  if ($LASTEXITCODE -ne 0) { throw "修改目录完整性失败 (exit=$LASTEXITCODE)" }
} else {
  Write-Host '[OK] 游戏目录完整性权限已是 Medium'
}

# 5) 清理遗留 hosts（如果有）
if (-not $rep.hosts.ok) {
  Write-Host '正在清理残留的 bd2 hosts 记录...'
  $disHosts = Join-Path $RootDir 'server\tools\disable_hosts.ps1'
  if (Test-Path $disHosts) {
    & $PsExe -NoProfile -ExecutionPolicy Bypass -File $disHosts
    if ($LASTEXITCODE -ne 0) { throw "清理 hosts 失败 (exit=$LASTEXITCODE)" }
  }
} else {
  Write-Host '[OK] hosts 文件干净'
}

# 6) 持久化用户配置（如果未保存过）
Save-BD2LauncherConfig -Patch @{ game_dir = $GameDir; cache_dir = $CacheDir; python_exe = $PythonExe } | Out-Null
Write-Host ''
Write-Host '环境初始化全部完成！'
