# 一键还原到官方原版客户端
#
#   pwsh client\restore_original.ps1            # 校验 + 还原
#   pwsh client\restore_original.ps1 -Verify    # 只校验，不改动
#
# 还原内容：
#   1) 按 manifest.json 从 backups\original-managed 覆盖被改的 DLL/settings，并校验 SHA256
#   2) 把 BepInEx 注入产物（winhttp.dll / doorstop_config.ini / .doorstop_version /
#      changelog.txt / BepInEx\）移到 backups\quarantine-<时间戳>\，不直接删除
#   3) 结束时打印每个文件的校验结果
#
# -KeepTrace：保留 BepInEx 注入 + 仅保留 BD2Trace 插件（官服也要抓包时用）。
#   注意：BD2HostRewrite 会被移走 —— 否则官服域名被改写成本地，官服流量会被劫持。
#   DLL 还原成原版不影响 BD2Trace：BepInEx 是进程级注入，插件在运行时 patch。
param(
  [switch]$Verify,
  [switch]$KeepTrace,      # 保留 BepInEx 注入 + 仅 BD2Trace（官服抓包用）
  [string]$GameDir = ''
)
$ErrorActionPreference = 'Stop'

. (Join-Path $PSScriptRoot 'env_config.ps1')
$Root       = Get-BD2Root
$Manifest   = Join-Path $Root 'client\manifest.json'
$m          = Get-Content $Manifest -Raw -Encoding UTF8 | ConvertFrom-Json
$game       = Get-BD2GameDir -Explicit $GameDir
$backup     = Join-Path $Root 'backups\original-managed'
$stamp      = Get-Date -Format 'yyyyMMdd-HHmmss'
$quarantine = Join-Path $Root "backups\quarantine-$stamp"

function HashOf($p) { (Get-FileHash $p -Algorithm SHA256).Hash.ToUpper() }

Write-Host "=== 游戏目录: $game"
if (-not (Test-Path $game)) { throw "游戏目录不存在: $game" }

$running = Get-Process -Name 'BrownDust II' -ErrorAction SilentlyContinue
if ($running -and -not $Verify) {
  Write-Host "  停止游戏 PID=$($running.Id)"
  $running | ForEach-Object { $_.Kill() }
  Start-Sleep -Seconds 4
}

# ---------- 1) 文件校验 / 还原 ----------
Write-Host "`n=== 文件校验 ==="
$needRestore = @()
foreach ($f in $m.files) {
  $dst = Join-Path $game $f.path
  $src = Join-Path $backup (Split-Path $f.path -Leaf)
  $expectHash = if (Test-Path $src) { HashOf $src } else { $f.sha256.ToUpper() }
  if (-not (Test-Path $dst)) {
    Write-Host ("  [缺失] {0}" -f $f.path)
    $needRestore += $f
    continue
  }
  $h = HashOf $dst
  if ($h -eq $expectHash) {
    Write-Host ("  [原版] {0}" -f $f.path)
  } else {
    Write-Host ("  [已改] {0}  ({1})" -f $f.path, $h.Substring(0,8))
    $needRestore += $f
  }
}

# ---------- 2) 注入产物 ----------
Write-Host "`n=== 注入产物 ==="
$toQuarantine = @()
$toPrune = @()
if ($KeepTrace) { Write-Host '  （-KeepTrace：保留 BepInEx 注入，仅保留 BD2Trace 插件）' }
foreach ($a in $m.injected_artifacts) {
  $p = Join-Path $game $a.path
  if ((Test-Path $p) -and (-not $KeepTrace)) {
    Write-Host ("  [存在] {0}  ({1})" -f $a.path, $a.note)
    $toQuarantine += $p
  } else {
    Write-Host ("  [干净] {0}" -f $a.path)
  }
}

if ($KeepTrace) {
  $pluginDir = Join-Path $game 'BepInEx\plugins'
  $keepPlugins = @('BD2Trace')
  if (Test-Path $pluginDir) {
    foreach ($d in Get-ChildItem $pluginDir -Directory) {
      if ($keepPlugins -notcontains $d.Name) { $toPrune += $d.FullName }
    }
    foreach ($f in Get-ChildItem $pluginDir -File -Filter 'BD2*.dll') {
      if ($keepPlugins -notcontains $f.BaseName) { $toPrune += $f.FullName }
    }
  }
  foreach ($p in $toPrune) { Write-Host ("  [停用] plugins\{0}" -f (Split-Path $p -Leaf)) }
}

if ($Verify) {
  Write-Host "`n=== 仅校验模式，未做任何改动 ==="
  Write-Host ("  需要还原的文件: {0} 个；需要移走的注入产物: {1} 个；需要停用的插件: {2} 个" -f `
    $needRestore.Count, $toQuarantine.Count, $toPrune.Count)
  return
}

# ---------- 3) 执行还原 ----------
if ($needRestore.Count -gt 0) {
  Write-Host "`n=== 还原文件 ==="
  foreach ($f in $needRestore) {
    $dst = Join-Path $game $f.path
    $leaf = Split-Path $f.path -Leaf
    $src = Join-Path $backup $leaf
    $expectHash = if (Test-Path $src) { HashOf $src } else { $f.sha256.ToUpper() }
    if (-not (Test-Path $src)) {
      if ($leaf -ne 'Assembly-CSharp.dll') {
        Write-Host ("  [跳过] {0} 无备份（未曾修改，保留当前官服文件）" -f $f.path)
        continue
      }
      throw "备份缺失: $src"
    }
    $dir = Split-Path $dst -Parent
    if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
    if (Test-Path $dst) { Set-ItemProperty $dst -Name IsReadOnly -Value $false -ErrorAction SilentlyContinue }
    Copy-Item $src $dst -Force
    Set-ItemProperty $dst -Name IsReadOnly -Value $false -ErrorAction SilentlyContinue
    $h = HashOf $dst
    $ok = $h -eq $expectHash
    Write-Host ("  {0} {1}  -> {2}" -f $(if($ok){'OK'}else{'!!'}), $f.path, $h.Substring(0,8))
    if (-not $ok) { throw "还原后哈希不符: $dst" }
  }
}

if ($toQuarantine.Count -gt 0) {
  Write-Host "`n=== 移走注入产物 -> $quarantine"
  New-Item -ItemType Directory -Force -Path $quarantine | Out-Null
  foreach ($p in $toQuarantine) {
    $name = Split-Path $p -Leaf
    try {
      Move-Item -LiteralPath $p -Destination (Join-Path $quarantine $name) -Force
      Write-Host ("  OK {0}" -f $name)
    } catch {
      Write-Host ("  !! {0}: {1}" -f $name, $_.Exception.Message)
    }
  }
}

if ($toPrune.Count -gt 0) {
  Write-Host "`n=== 停用非抓包插件 -> $quarantine"
  New-Item -ItemType Directory -Force -Path $quarantine | Out-Null
  foreach ($p in $toPrune) {
    $name = Split-Path $p -Leaf
    try {
      Move-Item -LiteralPath $p -Destination (Join-Path $quarantine $name) -Force
      Write-Host ("  OK {0}" -f $name)
    } catch {
      Write-Host ("  !! {0}: {1}" -f $name, $_.Exception.Message)
    }
  }
}

# ---------- 4) 复验 ----------
Write-Host "`n=== 复验 ==="
$allOk = $true
foreach ($f in $m.files) {
  $dst = Join-Path $game $f.path
  $leaf = Split-Path $f.path -Leaf
  $src = Join-Path $backup $leaf
  if (-not (Test-Path $src) -and ($leaf -ne 'Assembly-CSharp.dll')) { continue }
  $expectHash = if (Test-Path $src) { HashOf $src } else { $f.sha256.ToUpper() }
  if (-not (Test-Path $dst)) { Write-Host ("  [缺失] {0}" -f $f.path); $allOk = $false; continue }
  $h = HashOf $dst
  if ($h -ne $expectHash) { Write-Host ("  [!!] {0} {1}" -f $f.path, $h.Substring(0,8)); $allOk = $false }
}
foreach ($a in $m.injected_artifacts) {
  $p = Join-Path $game $a.path
  if ((Test-Path $p) -and (-not $KeepTrace)) { Write-Host ("  [!!] 注入产物仍在: {0}" -f $a.path); $allOk = $false }
}
if ($allOk) {
  Write-Host "`n  客户端已完全还原为官方原版 ✅"
} else {
  Write-Host "`n  还原不完整，请检查上面的 [!!] 行 ⚠️"
  exit 1
}
