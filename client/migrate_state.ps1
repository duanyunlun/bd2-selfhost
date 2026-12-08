# 一次性迁移：把 LocalLow 的游戏数据改成「按模式切换的 junction」
#
#   pwsh client\migrate_state.ps1            # 执行迁移
#   pwsh client\migrate_state.ps1 -DryRun    # 只看会做什么
#
# 迁移后：
#   %USERPROFILE%\AppData\LocalLow\Gamfs\BrownDust II  ->  junction
#       ├─ 官服模式指向  D:\BD2SelfHost\client\state\official
#       └─ 自建服模式指向 D:\BD2SelfHost\client\state\private
#   这样自建服的缓存/日志/Neo 会话全部写在自己的目录，官服目录一个字节都不会被写。
#
# 只搬一次，可逆：删掉 junction 再把 client\state\<模式> 搬回去即可。
param(
  [switch]$DryRun,
  [string]$GameDir = ''
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'env_config.ps1')
$Root      = Get-BD2Root
$LlGame    = Join-Path $env:USERPROFILE 'AppData\LocalLow\Gamfs\BrownDust II'
$StateRoot = Join-Path $Root 'client\state'
$GameDir   = Get-BD2GameDir -Explicit $GameDir
$_hashes   = Get-BD2ManifestHashes

function Get-Mode {
  $dll = Join-Path $GameDir 'BrownDust II_Data\Managed\Assembly-CSharp.dll'
  if (Test-Path $dll) {
    $h = (Get-FileHash $dll -Algorithm SHA256).Hash.Substring(0, 8).ToUpper()
    if ($h -eq $_hashes.official) { return 'official' }
    if ($h -eq $_hashes.patched)  { return 'private' }
  }
  return 'unknown'
}

function Get-TreeStat([string]$p) {
  $f = @(Get-ChildItem $p -Recurse -File -Force -ErrorAction SilentlyContinue)
  [pscustomobject]@{ Count = $f.Count; Bytes = ($f | Measure-Object Length -Sum).Sum }
}

if (@(Get-Process -Name 'BrownDust*' -ErrorAction SilentlyContinue).Count -gt 0) {
  throw '游戏正在运行，请先关闭'
}

$item = Get-Item -LiteralPath $LlGame -Force -ErrorAction SilentlyContinue
if (-not $item) { throw "数据目录不存在: $LlGame" }

if ($item.LinkType -eq 'Junction') {
  Write-Host "已经迁移过了：$LlGame"
  Write-Host ("  当前指向: {0}" -f (@($item.Target)[0]))
  return
}

$mode = Get-Mode
if ($mode -eq 'unknown') { throw '无法判断当前模式（DLL 哈希不认识），先确认客户端状态' }
$target = Join-Path $StateRoot $mode
$other  = Join-Path $StateRoot $(if ($mode -eq 'official') { 'private' } else { 'official' })

Write-Host "=== 迁移 LocalLow -> junction ==="
Write-Host "  当前模式 : $mode"
Write-Host "  源目录   : $LlGame"
Write-Host "  目标目录 : $target"

$before = Get-TreeStat $LlGame
Write-Host ("  源: {0} 文件, {1:N1} MB" -f $before.Count, ($before.Bytes / 1MB))

if ($DryRun) {
  Write-Host '  [DryRun] 将执行：新建目标目录 -> robocopy /E 复制 -> 校验 -> 删除源 -> 建 junction -> 给另一模式播种'
  return
}

New-Item -ItemType Directory -Force -Path $target | Out-Null
& robocopy $LlGame $target /E /NFL /NDL /NJH /NJS /R:2 /W:2 | Out-Null
if ($LASTEXITCODE -ge 8) { throw "robocopy 复制失败 (exit=$LASTEXITCODE)" }

$after = Get-TreeStat $target
Write-Host ("  复制后: {0} 文件, {1:N1} MB" -f $after.Count, ($after.Bytes / 1MB))
if ($after.Count -lt $before.Count) {
  throw ("复制不完整: 源 {0} 文件 -> 目标 {1} 文件，已中止，源目录未删除" -f $before.Count, $after.Count)
}

Write-Host '  删除源目录...'
Remove-Item -LiteralPath $LlGame -Recurse -Force

Write-Host '  建立 junction...'
New-Item -ItemType Junction -Path $LlGame -Target $target | Out-Null
$j = Get-Item -LiteralPath $LlGame -Force
if ($j.LinkType -ne 'Junction') { throw 'junction 创建失败' }
Write-Host ("  OK {0} -> {1}" -f $LlGame, (@($j.Target)[0]))

# 给另一个模式播种：只复制缓存类数据，不带 Neo 会话/日志/历史残留
if (-not (Test-Path (Join-Path $other 'Data'))) {
  Write-Host ("=== 给 {0} 播种（排除 Neo / 日志 / _official_leftover_*）===" -f (Split-Path $other -Leaf))
  New-Item -ItemType Directory -Force -Path $other | Out-Null
  & robocopy $target $other /E /NFL /NDL /NJH /NJS /R:2 /W:2 `
      /XD 'Neo' '_official_leftover_20261206' 'Data_backup' `
      /XF '*.log' 'profile.txt' | Out-Null
  if ($LASTEXITCODE -ge 8) { throw "robocopy 播种失败 (exit=$LASTEXITCODE)" }
}

Write-Host ''
Write-Host '迁移完成。'
Write-Host ("  官服数据: {0}" -f (Join-Path $StateRoot 'official'))
Write-Host ("  自建服数据: {0}" -f (Join-Path $StateRoot 'private'))
Write-Host '  切换模式请用 client\switch_official.ps1 / switch_private.ps1（会自动重指 junction）'
