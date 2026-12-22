# BD2 自建服便携环境与路径解析公共模块（兼容 Windows PowerShell 5.1 与 PowerShell 7）
# 被 client\*.ps1 / server\server_ctrl.ps1 / launcher\setup_env.ps1 点引入使用。

$Script:BD2Root = Split-Path -Parent $PSScriptRoot
if (-not $Script:BD2Root -or -not (Test-Path $Script:BD2Root)) {
  $Script:BD2Root = 'D:\BD2SelfHost'
}

$Script:BD2LauncherConfigPath = Join-Path $Script:BD2Root 'launcher\config.json'

function Get-BD2Root {
  return $Script:BD2Root
}

function Get-BD2LauncherConfig {
  $cfg = @{
    game_dir = ''
    cache_dir = ''
    python_exe = ''
    skip_hotfix_sync = $false
    language = ''
  }
  if (Test-Path $Script:BD2LauncherConfigPath) {
    try {
      $raw = Get-Content $Script:BD2LauncherConfigPath -Raw -Encoding UTF8 | ConvertFrom-Json
      if ($raw.PSObject.Properties['game_dir'] -and $raw.game_dir) { $cfg.game_dir = [string]$raw.game_dir }
      if ($raw.PSObject.Properties['cache_dir'] -and $raw.cache_dir) { $cfg.cache_dir = [string]$raw.cache_dir }
      if ($raw.PSObject.Properties['python_exe'] -and $raw.python_exe) { $cfg.python_exe = [string]$raw.python_exe }
      if ($raw.PSObject.Properties['skip_hotfix_sync']) { $cfg.skip_hotfix_sync = [bool]$raw.skip_hotfix_sync }
      if ($raw.PSObject.Properties['language'] -and $raw.language) { $cfg.language = [string]$raw.language }
    } catch { }
  }
  return $cfg
}

function Save-BD2LauncherConfig {
  param(
    [hashtable]$Patch
  )
  $cfg = Get-BD2LauncherConfig
  if ($Patch) {
    foreach ($k in $Patch.Keys) {
      $cfg[$k] = $Patch[$k]
    }
  }
  $dir = Split-Path -Parent $Script:BD2LauncherConfigPath
  if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
  $json = $cfg | ConvertTo-Json -Depth 4
  $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
  [System.IO.File]::WriteAllText($Script:BD2LauncherConfigPath, $json, $utf8NoBom)
  return $cfg
}

function Get-BD2PsExe {
  try {
    $selfExe = [System.Diagnostics.Process]::GetCurrentProcess().MainModule.FileName
    if ($selfExe -and (Test-Path $selfExe) -and ($selfExe -match '(?i)\\(pwsh|powershell)\.exe$')) {
      return $selfExe
    }
  } catch {}
  $pwsh = Get-Command 'pwsh.exe' -ErrorAction SilentlyContinue
  if (-not $pwsh) { $pwsh = Get-Command 'pwsh' -ErrorAction SilentlyContinue }
  if ($pwsh -and $pwsh.Source) { return $pwsh.Source }
  $winPs = Get-Command 'powershell.exe' -ErrorAction SilentlyContinue
  if ($winPs -and $winPs.Source) { return $winPs.Source }
  return (Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe')
}

function Test-BD2GameDirValid {
  param([string]$Path)
  if (-not $Path) { return $false }
  return (Test-Path (Join-Path $Path 'BrownDust II.exe'))
}

function Find-BD2GameDir {
  param([string]$Explicit = '')
  if (Test-BD2GameDirValid $Explicit) { return $Explicit }
  if ($env:BD2_GAME_DIR -and (Test-BD2GameDirValid $env:BD2_GAME_DIR)) { return $env:BD2_GAME_DIR }

  $cfg = Get-BD2LauncherConfig
  if (Test-BD2GameDirValid $cfg.game_dir) { return $cfg.game_dir }

  $manifestPath = Join-Path $Script:BD2Root 'client\manifest.json'
  if (Test-Path $manifestPath) {
    try {
      $m = Get-Content $manifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
      if ($m.game_dir -and (Test-BD2GameDirValid ([string]$m.game_dir))) { return [string]$m.game_dir }
    } catch { }
  }

  # Check Windows Uninstall registry entries for Neowiz / BrownDust2 / Steam installs
  $regRoots = @(
    'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*',
    'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*',
    'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*'
  )
  foreach ($rp in $regRoots) {
    try {
      $hits = Get-ItemProperty -Path $rp -ErrorAction SilentlyContinue |
        Where-Object { ($_.DisplayName -match 'Brown\s*Dust|棕色尘埃|Neowiz') -or ($_.InstallLocation -match 'BrownDust') }
      foreach ($hit in $hits) {
        $loc = [string]$hit.InstallLocation
        if ($loc) {
          $loc = $loc.Trim().Trim('"')
          if (Test-BD2GameDirValid $loc) { return $loc }
          $sub1 = Join-Path $loc 'BrownDust2_10000002'
          if (Test-BD2GameDirValid $sub1) { return $sub1 }
        }
        $ico = [string]$hit.DisplayIcon
        if ($ico -and ($ico -match '^"?([^",]+BrownDust II\.exe)')) {
          $dirFromIco = Split-Path -Parent $Matches[1]
          if (Test-BD2GameDirValid $dirFromIco) { return $dirFromIco }
        }
      }
    } catch { }
  }

  $drives = @([System.IO.DriveInfo]::GetDrives() | Where-Object { $_.DriveType -eq 'Fixed' -and $_.IsReady })
  if ($drives.Count -eq 0) {
    $drives = @('C:\', 'D:\', 'E:\', 'F:\', 'G:\') | Where-Object { Test-Path $_ } | ForEach-Object { [pscustomobject]@{ Name = $_ } }
  }
  foreach ($drv in $drives) {
    $root = $drv.Name
    $candidates = @(
      (Join-Path $root 'Neowiz\Browndust2\BrownDust2_10000002'),
      (Join-Path $root 'Neowiz\Browndust2\BrownDust2'),
      (Join-Path $root 'Games\BrownDust2\BrownDust2_10000002'),
      (Join-Path $root 'Games\BrownDust II'),
      (Join-Path $root 'BrownDust2\BrownDust2_10000002'),
      (Join-Path $root 'Program Files\Neowiz\Browndust2\BrownDust2_10000002'),
      (Join-Path $root 'Program Files (x86)\Neowiz\Browndust2\BrownDust2_10000002'),
      (Join-Path $root 'Program Files (x86)\Steam\steamapps\common\BrownDust2'),
      (Join-Path $root 'SteamLibrary\steamapps\common\BrownDust2')
    )
    foreach ($c in $candidates) {
      if (Test-BD2GameDirValid $c) { return $c }
    }
  }

  if ($cfg.game_dir) { return $cfg.game_dir }
  if (Test-Path $manifestPath) {
    try {
      $m2 = Get-Content $manifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
      if ($m2.game_dir) { return [string]$m2.game_dir }
    } catch { }
  }
  return 'D:\Neowiz\Browndust2\BrownDust2_10000002'
}

function Get-BD2GameDir {
  param([string]$Explicit = '')
  return (Find-BD2GameDir -Explicit $Explicit)
}

function Test-BD2CacheDirValid {
  param([string]$Path)
  if (-not $Path) { return $false }
  return (Test-Path -LiteralPath $Path -PathType Container)
}

function Find-BD2CacheDir {
  param(
    [string]$Explicit = '',
    [string]$GameDir = ''
  )
  if (Test-BD2CacheDirValid $Explicit) { return $Explicit }
  if ($env:BD2_CACHE_DIR -and (Test-BD2CacheDirValid $env:BD2_CACHE_DIR)) { return $env:BD2_CACHE_DIR }

  $cfg = Get-BD2LauncherConfig
  if (Test-BD2CacheDirValid $cfg.cache_dir) { return $cfg.cache_dir }

  if (-not $GameDir) { $GameDir = Find-BD2GameDir }
  $gameDrive = ''
  if ($GameDir -match '^([A-Za-z]:)') {
    $gameDrive = $Matches[1] + '\'
    $candGameDrive = Join-Path $gameDrive 'Gamfs_BrownDust II'
    if (Test-BD2CacheDirValid $candGameDrive) { return $candGameDrive }
  }

  $drives = @([System.IO.DriveInfo]::GetDrives() | Where-Object { $_.DriveType -eq 'Fixed' -and $_.IsReady })
  if ($drives.Count -eq 0) {
    $drives = @('C:\', 'D:\', 'E:\', 'F:\', 'G:\') | Where-Object { Test-Path $_ } | ForEach-Object { [pscustomobject]@{ Name = $_ } }
  }
  foreach ($drv in $drives) {
    $cand = Join-Path $drv.Name 'Gamfs_BrownDust II'
    if (Test-BD2CacheDirValid $cand) { return $cand }
  }

  $llUnity = Join-Path $env:USERPROFILE 'AppData\LocalLow\Unity\Gamfs_BrownDust II'
  if (Test-BD2CacheDirValid $llUnity) { return $llUnity }

  if ($cfg.cache_dir) { return $cfg.cache_dir }
  if ($gameDrive) { return (Join-Path $gameDrive 'Gamfs_BrownDust II') }
  return 'D:\Gamfs_BrownDust II'
}

function Get-BD2CacheDir {
  param(
    [string]$Explicit = '',
    [string]$GameDir = ''
  )
  return (Find-BD2CacheDir -Explicit $Explicit -GameDir $GameDir)
}

function Get-BD2PythonExe {
  param([string]$Explicit = '')
  if ($Explicit -and (Test-Path $Explicit)) { return $Explicit }
  if ($env:BD2_PYTHON_EXE -and (Test-Path $env:BD2_PYTHON_EXE)) { return $env:BD2_PYTHON_EXE }

  $cfg = Get-BD2LauncherConfig
  if ($cfg.python_exe -and (Test-Path $cfg.python_exe)) { return $cfg.python_exe }

  $bundled = @(
    (Join-Path $Script:BD2Root 'runtime\python\python.exe'),
    (Join-Path $Script:BD2Root 'python\python.exe'),
    (Join-Path $env:USERPROFILE '.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe')
  )
  foreach ($b in $bundled) {
    if (Test-Path $b) { return $b }
  }

  $cmd = Get-Command 'python.exe' -ErrorAction SilentlyContinue
  if (-not $cmd) { $cmd = Get-Command 'python' -ErrorAction SilentlyContinue }
  if ($cmd -and $cmd.Source -and ($cmd.Source -notlike '*WindowsApps\python.exe')) {
    return $cmd.Source
  }
  $pyCmd = Get-Command 'py.exe' -ErrorAction SilentlyContinue
  if ($pyCmd -and $pyCmd.Source) {
    try {
      $resolved = (& $pyCmd.Source -3 -c "import sys; print(sys.executable)" 2>$null | Select-Object -First 1)
      if ($resolved -and (Test-Path $resolved.Trim())) { return $resolved.Trim() }
    } catch { }
  }
  return ''
}

function Get-BD2ManifestHashes {
  $res = @{
    official = 'A7041E00'
    patched  = '970CF012'
  }
  $manifestPath = Join-Path $Script:BD2Root 'client\manifest.json'
  if (Test-Path $manifestPath) {
    try {
      $m = Get-Content $manifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
      $off = $m.files | Where-Object { $_.path -like '*Assembly-CSharp.dll' } | Select-Object -First 1
      if ($off -and $off.sha256) { $res.official = ([string]$off.sha256).Substring(0, 8).ToUpper() }
      if ($m.current_patched) { $res.patched = ([string]$m.current_patched).ToUpper() }
    } catch { }
  }
  return $res
}

function Get-BD2FileSha256 {
  param([Parameter(Mandatory = $true)][string]$Path)
  if (-not (Test-Path -LiteralPath $Path)) { return '' }
  $sha = [System.Security.Cryptography.SHA256]::Create()
  $fs = [System.IO.File]::Open($Path, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read, [System.IO.FileShare]::ReadWrite)
  try {
    $bytes = $sha.ComputeHash($fs)
    return ([System.BitConverter]::ToString($bytes).Replace('-', '').ToUpperInvariant())
  } finally {
    $fs.Dispose()
    $sha.Dispose()
  }
}

function Resolve-BD2IntegrityFromText {
  param([string]$Text)
  if (-not $Text) { return 'Unknown' }
  if ($Text -match '\(ML;(?:[^;]*;){4}(LW|ME|HI|SI)\b') {
    switch ($Matches[1].ToUpperInvariant()) {
      'LW' { return 'Low' }
      'ME' { return 'Medium' }
      'HI' { return 'High' }
      'SI' { return 'System' }
    }
  }
  if ($Text -match 'Mandatory Label\\(Low|Medium|High|System)\s+Mandatory\s+Level') {
    return $Matches[1]
  }
  if ($Text -match '(?:Mandatory Label|强制标签)\\(?:(低|中|中等|高|系统)强制级别|(Low|Medium|High|System))') {
    $tok = if ($Matches[1]) { $Matches[1] } else { $Matches[2] }
    switch ($tok) {
      '低' { return 'Low' }
      '中' { return 'Medium' }
      '中等' { return 'Medium' }
      '高' { return 'High' }
      '系统' { return 'System' }
      default { return $tok }
    }
  }
  if ($Text -match '(低|中等|高|系统)强制级别') {
    switch ($Matches[1]) {
      '低' { return 'Low' }
      '中等' { return 'Medium' }
      '高' { return 'High' }
      '系统' { return 'System' }
    }
  }
  return 'Unknown'
}

function Get-BD2IntegrityLabel {
  param([Parameter(Mandatory = $true)][string]$Path)
  if (-not (Test-Path -LiteralPath $Path)) { return 'Missing' }
  try {
    $acl = Get-Acl -LiteralPath $Path -Audit -ErrorAction SilentlyContinue
    if ($acl -and $acl.Sddl) {
      $fromSddl = Resolve-BD2IntegrityFromText -Text $acl.Sddl
      if ($fromSddl -ne 'Unknown') { return $fromSddl }
    }
  } catch { }
  $prevEA = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  try {
    $out = (& icacls $Path 2>&1 | Out-String)
  } finally {
    $ErrorActionPreference = $prevEA
  }
  return (Resolve-BD2IntegrityFromText -Text $out)
}

function Invoke-BD2SubScript {
  param(
    [Parameter(Mandatory = $true)][string]$PsExe,
    [Parameter(Mandatory = $true)][string]$ScriptPath,
    [string[]]$ScriptArgs = @(),
    [int]$TailLines = 0
  )
  if (-not (Test-Path -LiteralPath $ScriptPath)) {
    throw ("缺少子脚本: {0}" -f $ScriptPath)
  }
  $global:LASTEXITCODE = 0
  $prevEA = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  $allOut = @()
  try {
    $allOut = @(& $PsExe -NoProfile -ExecutionPolicy Bypass -File $ScriptPath @ScriptArgs 2>&1)
    $code = $LASTEXITCODE
  } finally {
    $ErrorActionPreference = $prevEA
  }
  $show = $allOut
  if ($TailLines -gt 0 -and $allOut.Count -gt $TailLines) {
    $show = @($allOut | Select-Object -Last $TailLines)
  }
  foreach ($line in $show) {
    Write-Host ("  {0}" -f $line)
  }
  if ($code -ne 0) {
    throw ("子脚本执行失败 (exit={0}): {1}" -f $code, (Split-Path -Leaf $ScriptPath))
  }
}

function Write-BD2OriginalBackupManifest {
  param(
    [Parameter(Mandatory = $true)][string]$BackupDir,
    [string]$Source = 'auto',
    [string]$GameVersion = ''
  )
  if (-not (Test-Path -LiteralPath $BackupDir)) { return }
  $manifestPath = Join-Path $Script:BD2Root 'client\manifest.json'
  if (-not $GameVersion -and (Test-Path -LiteralPath $manifestPath)) {
    try {
      $m = Get-Content $manifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
      if ($m.version) { $GameVersion = [string]$m.version }
    } catch { }
  }
  $filesObj = @{}
  foreach ($item in @(Get-ChildItem -LiteralPath $BackupDir -File -ErrorAction SilentlyContinue)) {
    if ($item.Name -eq 'backup_manifest.json') { continue }
    $filesObj[$item.Name] = @{
      sha256 = (Get-BD2FileSha256 -Path $item.FullName)
      size   = [int64]$item.Length
      source = $Source
    }
  }
  $obj = [ordered]@{
    manifest_version = 1
    game_version     = $GameVersion
    created_at       = (Get-Date).ToString('o')
    source           = $Source
    files            = $filesObj
  }
  $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
  [System.IO.File]::WriteAllText((Join-Path $BackupDir 'backup_manifest.json'), ($obj | ConvertTo-Json -Depth 5), $utf8NoBom)
}
