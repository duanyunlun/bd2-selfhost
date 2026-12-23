# 官服/自建服 状态隔离的公共实现
# 被 client\switch_official.ps1 / switch_private.ps1 点引入（. 调用）
#
# 隔离边界：
#   PlayerPrefs   HKCU\Software\Gamfs\BrownDust II
#                 └ 快照隔离：切走时导出到 client\profiles\<模式>\playerprefs.reg，
#                   切回时「先删键再导入」，避免 reg import 的合并语义串档。
#   LocalLow 数据 %USERPROFILE%\AppData\LocalLow\Gamfs\BrownDust II
#                 └ 物理隔离：这个路径是 junction，按模式指向 client\state\<模式>。
#                   自建服的缓存/日志/Neo 会话全写在自己的目录，官服目录一个字节都不碰。
#   游戏 DLL      唯一的破坏性修改，由 restore_original.ps1 / apply_private.ps1 负责。

. (Join-Path $PSScriptRoot 'env_config.ps1')

$Root      = Get-BD2Root
if (-not $GameDir) { $GameDir = Get-BD2GameDir }
$LlGame    = Join-Path $env:USERPROFILE 'AppData\LocalLow\Gamfs\BrownDust II'
$RegPath   = 'HKCU\Software\Gamfs\BrownDust II'
$Profiles  = Join-Path $Root 'client\profiles'
$StateRoot = Join-Path $Root 'client\state'

# 哈希基准从 manifest.json 读，避免脚本里写死导致补丁链一改就漂移
$_hashes      = Get-BD2ManifestHashes
$OfficialHash = $_hashes.official
$PatchedHash  = $_hashes.patched

function Stop-Game {
  $p = @(Get-Process -Name 'BrownDust*' -ErrorAction SilentlyContinue)
  if ($p.Count -eq 0) { return }
  Write-Host ("  停止游戏 PID={0}（先正常关闭，让 PlayerPrefs 落盘）" -f ($p.Id -join ','))
  $p | ForEach-Object { try { [void]$_.CloseMainWindow() } catch { } }
  foreach ($x in $p) { try { [void]$x.WaitForExit(8000) } catch { } }
  $alive = @(Get-Process -Name 'BrownDust*' -ErrorAction SilentlyContinue)
  if ($alive.Count -gt 0) {
    Write-Host '  正常关闭没退出，强制结束'
    $alive | ForEach-Object { try { $_.Kill() } catch { } }
    foreach ($x in $alive) { try { [void]$x.WaitForExit(15000) } catch { } }
  }
  if (@(Get-Process -Name 'BrownDust*' -ErrorAction SilentlyContinue).Count -gt 0) {
    throw '游戏进程无法结束，DLL 会被占用'
  }
}

# 当前实际是哪个模式：优先看 DLL 哈希（不会被陈旧的 mode.txt 骗），哈希不认识再退回 switch_state/mode.txt
function Get-CurrentMode {
  $dll = Join-Path $GameDir 'BrownDust II_Data\Managed\Assembly-CSharp.dll'
  if (Test-Path $dll) {
    $fullHash = Get-BD2FileSha256 -Path $dll
    $h = if ($fullHash.Length -ge 8) { $fullHash.Substring(0, 8).ToUpper() } else { '' }
    if ($h -eq $OfficialHash) { return 'official' }
    if ($h -eq $PatchedHash) { return 'private' }
  }
  $stFile = Join-Path $Profiles 'switch_state.json'
  if (Test-Path $stFile) {
    try {
      $st = Get-Content $stFile -Raw -Encoding UTF8 | ConvertFrom-Json
      if ($st -and $st.in_progress -and $st.from_mode) { return [string]$st.from_mode }
    } catch { }
  }
  $m = Join-Path $Profiles 'mode.txt'
  if (Test-Path $m) { $s = (Get-Content $m -Raw).Trim(); if ($s) { return $s } }
  return 'unknown'
}

function Begin-ModeSwitch([string]$FromMode, [string]$ToMode) {
  New-Item -ItemType Directory -Force -Path $Profiles | Out-Null
  $state = [ordered]@{
    in_progress  = $true
    from_mode    = $FromMode
    target_mode  = $ToMode
    started_at   = (Get-Date).ToString('o')
    completed_at = ''
  }
  $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
  [System.IO.File]::WriteAllText((Join-Path $Profiles 'switch_state.json'), ($state | ConvertTo-Json -Depth 4), $utf8NoBom)
}

function Complete-ModeSwitch([string]$FromMode, [string]$ToMode) {
  New-Item -ItemType Directory -Force -Path $Profiles | Out-Null
  $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
  [System.IO.File]::WriteAllText((Join-Path $Profiles 'mode.txt'), $ToMode, $utf8NoBom)
  $state = [ordered]@{
    in_progress  = $false
    from_mode    = $FromMode
    target_mode  = $ToMode
    completed_at = (Get-Date).ToString('o')
  }
  [System.IO.File]::WriteAllText((Join-Path $Profiles 'switch_state.json'), ($state | ConvertTo-Json -Depth 4), $utf8NoBom)
}

function Get-StateTarget([string]$mode) { Join-Path $StateRoot $mode }

function Seed-StateDirFromExternal {
  param(
    [Parameter(Mandatory = $true)][string]$SrcDir,
    [Parameter(Mandatory = $true)][string]$DstDir
  )
  if (-not (Test-Path -LiteralPath $SrcDir -PathType Container)) { return }
  try {
    $srcNorm = [System.IO.Path]::GetFullPath($SrcDir).TrimEnd('\', '/')
    $dstNorm = [System.IO.Path]::GetFullPath($DstDir).TrimEnd('\', '/')
    if ($srcNorm -ieq $dstNorm) { return }
  } catch { return }

  foreach ($sub in @('com.unity.addressables', 'Data', 'SoundData')) {
    try {
      $sSub = Join-Path $SrcDir $sub
      $dSub = Join-Path $DstDir $sub
      if (-not (Test-Path -LiteralPath $sSub -PathType Container)) { continue }
      $hasDestData = $false
      if (Test-Path -LiteralPath $dSub -PathType Container) {
        $existing = @(Get-ChildItem -LiteralPath $dSub -Force -ErrorAction SilentlyContinue | Select-Object -First 1)
        $hasDestData = ($existing.Count -gt 0)
      }
      if ($hasDestData) { continue }
      New-Item -ItemType Directory -Force -Path $dSub | Out-Null
      & robocopy $sSub $dSub /E /NFL /NDL /NJH /NJS /R:1 /W:1 /XD 'Neo' 'Data_backup' /XF '*.log' 'profile.txt' | Out-Null
      if ($LASTEXITCODE -ge 8) {
        Write-Host ("  [!] 从旧目录迁移 {0} 失败 (robocopy exit={1})，已跳过" -f $sub, $LASTEXITCODE)
      } else {
        Write-Host ("  已从旧目录继承 {0} -> {1}" -f $sub, $dSub)
      }
    } catch {
      Write-Host ("  [!] 从旧目录迁移 {0} 异常，已跳过: {1}" -f $sub, $_.Exception.Message)
    }
  }
}

# 把 LocalLow 数据目录切到指定模式（junction 重新指向）
function Set-StateDir([string]$mode) {
  $target = Get-StateTarget $mode
  if (-not (Test-Path $target)) {
    New-Item -ItemType Directory -Force -Path $target | Out-Null
    Write-Host "  新建数据目录 $target（空档，游戏会自己生成）"
  }
  $item = Get-Item -LiteralPath $LlGame -Force -ErrorAction SilentlyContinue
  if ($item) {
    if ($item.LinkType -ne 'Junction') {
      throw "LocalLow 数据目录还不是 junction，先跑一次 client\migrate_state.ps1"
    }
    $cur = @($item.Target)[0]
    if ($cur -and ($cur.TrimEnd('\') -ieq $target.TrimEnd('\'))) {
      Write-Host ("  数据目录已指向 {0}" -f $mode)
      return
    }
    if ($cur -and (Test-Path -LiteralPath $cur -PathType Container)) {
      $isExternal = $false
      try {
        $curFull = [System.IO.Path]::GetFullPath($cur).TrimEnd('\', '/')
        $stateFull = [System.IO.Path]::GetFullPath($StateRoot).TrimEnd('\', '/') + '\'
        $isExternal = (-not ($curFull + '\').StartsWith($stateFull, [System.StringComparison]::OrdinalIgnoreCase))
      } catch { }
      if ($isExternal) {
        $oldParent = Split-Path -Parent $cur
        $oldOfficial = Join-Path $oldParent 'official'
        $newOfficial = Get-StateTarget 'official'
        if (Test-Path -LiteralPath $oldOfficial -PathType Container) {
          Seed-StateDirFromExternal -SrcDir $oldOfficial -DstDir $newOfficial
        } else {
          Seed-StateDirFromExternal -SrcDir $cur -DstDir $newOfficial
        }
        if ($mode -ne 'official') {
          Seed-StateDirFromExternal -SrcDir $cur -DstDir $target
          Seed-StateDirFromExternal -SrcDir $newOfficial -DstDir $target
        }
      }
    }
    Write-Host ("  数据目录: {0} -> {1}" -f $cur, $target)
    & cmd.exe /c rmdir "$LlGame" | Out-Null
    if ($LASTEXITCODE -ne 0 -or (Test-Path -LiteralPath $LlGame)) {
      throw ("卸载旧数据目录映射失败: {0}" -f $LlGame)
    }
  }
  New-Item -ItemType Junction -Path $LlGame -Target $target | Out-Null
  Write-Host ("  数据目录已切换到 {0}" -f $mode)
}

function Invoke-RegQuiet([string[]]$RegArgs) {
  $prevEA = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  try {
    & reg.exe @RegArgs 2>&1 | Out-Null
    return $LASTEXITCODE
  } finally {
    $ErrorActionPreference = $prevEA
  }
}

function Save-Profile([string]$mode) {
  $dir = Join-Path $Profiles $mode
  New-Item -ItemType Directory -Force -Path $dir | Out-Null
  if ($env:BD2_SKIP_REG_PROFILE -eq '1') {
    Write-Host ("  [沙箱] 跳过注册表导出 PlayerPrefs: {0}" -f $mode)
    return
  }
  if (-not (Test-Path -LiteralPath "Registry::$RegPath")) {
    Write-Host ("  [!] 注册表尚无 PlayerPrefs 键，跳过保存: {0}" -f $mode)
    return
  }
  $code = Invoke-RegQuiet @('export', $RegPath, (Join-Path $dir 'playerprefs.reg'), '/y')
  if ($code -ne 0) { throw ("导出 PlayerPrefs 失败: {0} (exit={1})" -f $mode, $code) }
  Write-Host ("  已保存 {0} 的 PlayerPrefs -> {1}" -f $mode, $dir)
}

function Clear-PrivatePlayerPrefsLeak {
  param(
    [Parameter(Mandatory = $true)][string]$RegistryPsPath,
    [switch]$StripSessionAndVersionKeys
  )
  $cleaned = New-Object System.Collections.Generic.List[string]
  if (-not (Test-Path -LiteralPath $RegistryPsPath)) { return @() }
  $keyObj = Get-Item -LiteralPath $RegistryPsPath -ErrorAction SilentlyContinue
  if (-not $keyObj) { return @() }
  $valueNames = @($keyObj.GetValueNames())
  foreach ($valName in $valueNames) {
    if (-not $valName) { continue }
    $remove = $false
    if ($valName -match '^BD2SelfHost_') {
      $remove = $true
    } elseif ($valName -match '^AccessToken_h\d+$') {
      if ($StripSessionAndVersionKeys) {
        $remove = $true
      } else {
        try {
          $raw = $keyObj.GetValue($valName)
          $decoded = ''
          if ($raw -is [byte[]]) {
            $decoded = [System.Text.Encoding]::UTF8.GetString($raw).TrimEnd([char]0)
          } elseif ($null -ne $raw) {
            $decoded = ([string]$raw).TrimEnd([char]0)
          }
          if ($decoded -match '(?i)^bd2u_') { $remove = $true }
        } catch { }
      }
    } elseif ($StripSessionAndVersionKeys -and ($valName -match '^(game_data_version|bundle_catalog_version|bundle_version|BuildPlayerVersion|IsAutoLogin|StandaloneAutoLogin)_h\d+$')) {
      $remove = $true
    }

    if ($remove) {
      Remove-ItemProperty -LiteralPath $RegistryPsPath -Name $valName -ErrorAction SilentlyContinue
      [void]$cleaned.Add($valName)
      continue
    }

    if ($valName -match '^StandaloneCachingPathList_h\d+$') {
      try {
        $raw = $keyObj.GetValue($valName)
        $decoded = ''
        if ($raw -is [byte[]]) {
          $decoded = [System.Text.Encoding]::UTF8.GetString($raw).TrimEnd([char]0)
        } elseif ($null -ne $raw) {
          $decoded = ([string]$raw).TrimEnd([char]0)
        }
        if ($decoded) {
          $parsed = ConvertFrom-Json -InputObject $decoded
          $items = @($parsed)
          $kept = New-Object System.Collections.Generic.List[string]
          $removedAny = $false
          foreach ($entry in $items) {
            $s = [string]$entry
            if ($s -match '(?i)[\\/]client[\\/]state[\\/]private(?:[\\/]|$)') {
              $removedAny = $true
            } else {
              [void]$kept.Add($s)
            }
          }
          if ($removedAny) {
            if ($kept.Count -eq 0) {
              Remove-ItemProperty -LiteralPath $RegistryPsPath -Name $valName -ErrorAction SilentlyContinue
            } else {
              $jsonOut = '[' + (($kept | ForEach-Object { ConvertTo-Json -InputObject ([string]$_) -Compress }) -join ',') + ']'
              $strBytes = [System.Text.Encoding]::UTF8.GetBytes($jsonOut)
              $outBytes = New-Object byte[] ($strBytes.Length + 1)
              [System.Buffer]::BlockCopy($strBytes, 0, $outBytes, 0, $strBytes.Length)
              $outBytes[$strBytes.Length] = 0
              Set-ItemProperty -LiteralPath $RegistryPsPath -Name $valName -Value $outBytes -Type Binary -ErrorAction SilentlyContinue
            }
            [void]$cleaned.Add($valName)
          }
        }
      } catch { }
    }
  }
  return $cleaned.ToArray()
}

function Restore-Profile([string]$mode) {
  if ($env:BD2_SKIP_REG_PROFILE -eq '1') {
    Write-Host ("  [沙箱] 跳过注册表导入 PlayerPrefs: {0}" -f $mode)
    return
  }
  $reg = Join-Path (Join-Path $Profiles $mode) 'playerprefs.reg'
  if (-not (Test-Path -LiteralPath $reg)) {
    if ($mode -eq 'official') {
      $cleaned = @(Clear-PrivatePlayerPrefsLeak -RegistryPsPath "Registry::$RegPath" -StripSessionAndVersionKeys)
      Write-Host ("  [!] official 没有 PlayerPrefs 快照，已清理自建服私有键（共 {0} 项），保留显示与语言设置" -f $cleaned.Count)
    } else {
      Write-Host ("  [!] {0} 没有 PlayerPrefs 快照，保持当前设置" -f $mode)
    }
    return
  }
  $tmp = Join-Path $env:TEMP ('bd2-prefs-before-' + [guid]::NewGuid().ToString('n') + '.reg')
  $hadKey = Test-Path -LiteralPath "Registry::$RegPath"
  if ($hadKey) {
    Invoke-RegQuiet @('export', $RegPath, $tmp, '/y') | Out-Null
    Invoke-RegQuiet @('delete', $RegPath, '/f') | Out-Null
  }
  $code = Invoke-RegQuiet @('import', $reg)
  if ($code -ne 0) {
    if (Test-Path -LiteralPath $tmp) {
      Invoke-RegQuiet @('import', $tmp) | Out-Null
      Write-Host '  [!] 导入失败，已回滚到导入前'
    } else {
      Write-Host ("  [!] 导入 PlayerPrefs 失败 (exit={0})" -f $code)
    }
  } else {
    Write-Host ("  已恢复 {0} 的 PlayerPrefs（先清空再导入）" -f $mode)
    if ($mode -eq 'official') {
      $cleaned = @(Clear-PrivatePlayerPrefsLeak -RegistryPsPath "Registry::$RegPath")
      if ($cleaned.Count -gt 0) {
        Write-Host ("  已从官服快照中清除串档的自建服键（共 {0} 项）: {1}" -f $cleaned.Count, ($cleaned -join ', '))
      }
    }
  }
  Remove-Item $tmp -Force -ErrorAction SilentlyContinue
}
