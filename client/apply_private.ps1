# 一键切换到"自建服"客户端状态
#
#   pwsh client\apply_private.ps1              # 打补丁 + 确保 BepInEx + 插件就位
#   pwsh client\apply_private.ps1 -WithHosts   # 额外写 hosts（默认不写，靠插件改写域名）
#
# 默认不动 hosts：自建服靠 BepInEx\plugins\BD2HostRewrite 在发送前把官服域名改写成 localhost，
# 不依赖 hosts/DNS/代理；写 hosts 只会掩盖插件漏改的问题，切官服时还得再清一次。
#
# 与 restore_original.ps1 互为反操作。
param(
  [switch]$WithHosts,
  [string]$GameDir = ''
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'env_config.ps1')
$Root   = Get-BD2Root
$PsExe  = Get-BD2PsExe
$game   = Get-BD2GameDir -Explicit $GameDir
$dll    = Join-Path $game 'BrownDust II_Data\Managed\Assembly-CSharp.dll'
$orig   = Join-Path $Root 'backups\original-managed\Assembly-CSharp.dll'
$patch  = Join-Path $Root 'client\patches'
$bepBak = Join-Path $Root 'backups\bepinex'

$running = Get-Process -Name 'BrownDust II' -ErrorAction SilentlyContinue
if ($running) { Write-Host "  停止游戏 PID=$($running.Id)"; $running | ForEach-Object { $_.Kill() }; Start-Sleep -Seconds 4 }

# 补丁链很贵（3 个 dnlib 脚本、各起一个 pwsh 进程，实测 ~44 秒）。所以分三级：
#   1) 当前 DLL 已是目标补丁版本        -> 什么都不做（最快）
#   2) 有"已打好的成品 DLL"且哈希匹配   -> 直接覆盖（不到 1 秒）
#   3) 成品缺失 / 版本不符（游戏更新过）-> 才从原版重建，并把成品存档供下次复用
$_hashes     = Get-BD2ManifestHashes
$expectPatch = $_hashes.patched
$officialH8  = $_hashes.official
$patchedBak  = Join-Path $Root 'backups\patched-managed\Assembly-CSharp.dll'
$dnlibNet45  = Join-Path $Root 'tools\bin\dnlib\lib\net45\dnlib.dll'

function Get-Hash8([string]$p) {
  if (-not (Test-Path $p)) { return '' }
  $h = Get-BD2FileSha256 -Path $p
  if ($h.Length -ge 8) { return $h.Substring(0, 8).ToUpper() }
  return ''
}

$curHash = Get-Hash8 $dll
$autoCreatedOrig = $false
if ($curHash -eq $officialH8 -and (Get-Hash8 $orig) -ne $officialH8) {
  New-Item -ItemType Directory -Force -Path (Split-Path $orig) | Out-Null
  Copy-Item $dll $orig -Force
  Write-BD2OriginalBackupManifest -BackupDir (Split-Path -Parent $orig) -Source 'apply_private_upgrade'
  Write-Host "  检测到新版官方原版 Assembly-CSharp.dll ($curHash)，已自动更新本地备份"
} elseif (-not (Test-Path $orig) -and $curHash -and ($curHash -ne $expectPatch)) {
  New-Item -ItemType Directory -Force -Path (Split-Path $orig) | Out-Null
  Copy-Item $dll $orig -Force
  Write-BD2OriginalBackupManifest -BackupDir (Split-Path -Parent $orig) -Source 'apply_private'
  $autoCreatedOrig = $true
  Write-Host "  已自动备份原版 Assembly-CSharp.dll -> $orig"
}

if ($curHash -eq $expectPatch) {
  Write-Host '=== 1) DLL 已是自建服补丁版本，无需改动 ==='
  Write-Host "  DLL = $curHash"
  $h = $curHash
} elseif ((Get-Hash8 $patchedBak) -eq $expectPatch) {
  Write-Host '=== 1) 用已打好的成品 DLL 覆盖（跳过重建）==='
  Set-ItemProperty $dll -Name IsReadOnly -Value $false -ErrorAction SilentlyContinue
  Copy-Item $patchedBak $dll -Force
  $h = Get-Hash8 $dll
  Write-Host "  DLL = $h"
  if ($h -ne $expectPatch) { throw "覆盖后哈希不符: $h（期望 $expectPatch）" }
} else {
  Write-Host '=== 1) 从官方原版重建补丁链（成品缺失或版本不符）==='
  if (-not (Test-Path $orig)) { throw "缺少原版 DLL 备份: $orig" }
  Copy-Item $orig $dll -Force
  Set-ItemProperty $dll -Name IsReadOnly -Value $false -ErrorAction SilentlyContinue
  foreach ($p in 'patch_only_neon.ps1','patch_iap.ps1','patch_login_bypass.ps1') {
    $path = Join-Path $patch $p
    if (-not (Test-Path $path)) { throw "缺少补丁脚本: $path" }
    Write-Host "  -> $p"
    $patchArgs = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $path)
    if ($p -eq 'patch_only_neon.ps1') {
      $patchArgs += @('-GameDir', $game, '-Original', $orig, '-Dnlib', $dnlibNet45)
    } else {
      $patchArgs += @('-Dll', $dll, '-Dnlib', $dnlibNet45)
    }
    $prevEA = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
      $out  = @(& $PsExe @patchArgs 2>&1)
      $code = $LASTEXITCODE
    } finally {
      $ErrorActionPreference = $prevEA
    }
    $out | Select-Object -Last 1 | ForEach-Object { "     $_" }
    if ($code -ne 0) {
      $out | Select-Object -Last 6 | ForEach-Object { "     !! $_" }
      # 立即回滚 DLL，避免在游戏目录残留半成品
      if (Test-Path $orig) {
        try {
          Set-ItemProperty $dll -Name IsReadOnly -Value $false -ErrorAction SilentlyContinue
          Copy-Item $orig $dll -Force
          Write-Host "  已从备份回滚 Assembly-CSharp.dll -> $(Get-Hash8 $dll)"
        } catch {
          Write-Host "  [!] 回滚 Assembly-CSharp.dll 失败: $($_.Exception.Message)"
        }
      }
      # 若原版备份本身并非受支持的官服基准，清理之以免污染备份导致后续死锁
      if (($autoCreatedOrig -or $p -eq 'patch_only_neon.ps1') -and (Get-Hash8 $orig) -ne $officialH8) {
        try {
          Remove-Item $orig -Force -ErrorAction SilentlyContinue
          foreach ($mfName in @('backup_manifest.json', 'manifest.json')) {
            $origManifest = Join-Path (Split-Path -Parent $orig) $mfName
            if (Test-Path $origManifest) { Remove-Item $origManifest -Force -ErrorAction SilentlyContinue }
          }
          Write-Host "  已移除无效的原版备份（哈希与官服基准 $officialH8 不符）"
        } catch { }
      }
      $afterRollback = Get-Hash8 $dll
      if ($afterRollback -ne $officialH8) {
        $targetVer = '2.41.13'
        try {
          $srvJson = Join-Path $Root 'server\config\server.json'
          if (Test-Path $srvJson) {
            $sj = Get-Content $srvJson -Raw -Encoding UTF8 | ConvertFrom-Json
            if ($sj.market -and $sj.market.client_version) { $targetVer = [string]$sj.market.client_version }
          }
        } catch { }
        Write-Host ""
        Write-Host "  [版本不匹配] 当前游戏目录 ($game) 的 Assembly-CSharp.dll 哈希 ($afterRollback) 与本版本支持的 PC $targetVer ($officialH8) 不符。"
        Write-Host "  可能是第三方整合包残留、启动器游戏目录仍指向旧目录，或官服客户端已更新至新版（如 2.41.x）。已自动回滚并清理无效备份。"
        Write-Host "  [Version Mismatch] Current Assembly-CSharp.dll ($afterRollback) at ($game) does not match supported PC $targetVer ($officialH8)."
        Write-Host "  This may be leftover from a third-party repack, an outdated game directory path, or a newer official client. DLL has been rolled back and invalid backup removed."
      }
      throw "补丁失败(exit=$code): $p（补丁链必须全部成功，否则会静默漏打）"
    }
  }
  $h = Get-Hash8 $dll
  Write-Host "  DLL = $h"
  if ($h -eq $expectPatch) {
    # 把成品存档，下次直接覆盖，不用再跑 44 秒
    New-Item -ItemType Directory -Force -Path (Split-Path $patchedBak) | Out-Null
    Copy-Item $dll $patchedBak -Force
    Write-Host "  已缓存成品: $patchedBak"
  } else {
    Write-Host "  [!] 重建结果 $h 与 manifest($expectPatch) 不符，不缓存"
  }
}

Write-Host '=== 2) 确保 BepInEx + 插件集合就位 ==='
$bepBase = Join-Path $Root 'client\bepinex-base'
$bepSrc  = ''
if (Test-Path -LiteralPath (Join-Path $bepBase 'winhttp.dll')) { $bepSrc = $bepBase }
elseif (Test-Path -LiteralPath (Join-Path $bepBak 'winhttp.dll')) { $bepSrc = $bepBak }

if (-not $bepSrc) {
  Write-Host '  [!] 缺少 BepInEx 运行时基准（client\bepinex-base 或 backups\bepinex）'
} else {
  $bepOldBak = Join-Path $Root ("backups\bepinex-old-" + (Get-Date -Format 'yyyyMMdd-HHmmss'))
  $bepOldCreated = $false
  $backupOldFile = {
    param([string]$FilePath, [string]$RelPath)
    if (-not $bepOldCreated) {
      New-Item -ItemType Directory -Force -Path $bepOldBak | Out-Null
      $script:bepOldCreated = $true
    }
    $bakTarget = Join-Path $bepOldBak $RelPath
    $bakParent = Split-Path -Parent $bakTarget
    if (-not (Test-Path -LiteralPath $bakParent)) {
      New-Item -ItemType Directory -Force -Path $bakParent | Out-Null
    }
    Copy-Item -LiteralPath $FilePath -Destination $bakTarget -Force
  }

  foreach ($n in 'winhttp.dll','doorstop_config.ini','.doorstop_version','changelog.txt') {
    $srcP = Join-Path $bepSrc $n
    if (-not (Test-Path -LiteralPath $srcP)) { continue }
    $dstP = Join-Path $game $n
    if (-not (Test-Path -LiteralPath $dstP)) {
      Copy-Item -LiteralPath $srcP -Destination $dstP -Force
      Write-Host "  安装 $n"
      continue
    }
    $srcHash = Get-BD2FileSha256 -Path $srcP
    $dstHash = Get-BD2FileSha256 -Path $dstP
    if ($srcHash -ne $dstHash) {
      & $backupOldFile $dstP $n
      Set-ItemProperty -LiteralPath $dstP -Name IsReadOnly -Value $false -ErrorAction SilentlyContinue
      Copy-Item -LiteralPath $srcP -Destination $dstP -Force
      Write-Host "  更新 $n（旧版已备份至 $bepOldBak）"
    }
  }

  $coreSrc = Join-Path $bepSrc 'BepInEx\core'
  $coreDst = Join-Path $game 'BepInEx\core'
  if (Test-Path -LiteralPath $coreSrc) {
    $coreSrcFull = (Resolve-Path -LiteralPath $coreSrc).Path.TrimEnd('\')
    $coreUpdated = 0
    Get-ChildItem -LiteralPath $coreSrcFull -Recurse -File | ForEach-Object {
      $rel = $_.FullName.Substring($coreSrcFull.Length + 1)
      $target = Join-Path $coreDst $rel
      if (-not (Test-Path -LiteralPath $target)) {
        $tp = Split-Path -Parent $target
        if (-not (Test-Path -LiteralPath $tp)) { New-Item -ItemType Directory -Force -Path $tp | Out-Null }
        Copy-Item -LiteralPath $_.FullName -Destination $target -Force
        $coreUpdated++
      } else {
        $srcHash = Get-BD2FileSha256 -Path $_.FullName
        $dstHash = Get-BD2FileSha256 -Path $target
        if ($srcHash -ne $dstHash) {
          & $backupOldFile $target (Join-Path 'BepInEx\core' $rel)
          Set-ItemProperty -LiteralPath $target -Name IsReadOnly -Value $false -ErrorAction SilentlyContinue
          Copy-Item -LiteralPath $_.FullName -Destination $target -Force
          $coreUpdated++
        }
      }
    }
    if ($coreUpdated -gt 0) {
      Write-Host "  更新 BepInEx\core ($coreUpdated 个文件)"
    }
  }

  $pluginsDst = Join-Path $game 'BepInEx\plugins'
  if (-not (Test-Path -LiteralPath $pluginsDst)) {
    New-Item -ItemType Directory -Force -Path $pluginsDst | Out-Null
  }
}
# 自建服需要 HostRewrite（官服模式下它会被移走，这里补回来）
Invoke-BD2SubScript -PsExe $PsExe -ScriptPath (Join-Path $Root 'client\deploy_plugins.ps1') -ScriptArgs @('-Mode', 'private', '-GameDir', $game)

if ($WithHosts) {
  Write-Host '=== 3) 额外写入 hosts（-WithHosts）==='
  Invoke-BD2SubScript -PsExe $PsExe -ScriptPath (Join-Path $Root 'server\tools\enable_hosts.ps1') -TailLines 4
} else {
  Write-Host '=== 3) hosts：不动（域名改写由 BD2HostRewrite 插件负责）==='
}

Write-Host ''
Write-Host "完成。DLL=$h  （还原用: pwsh client\restore_original.ps1）"
