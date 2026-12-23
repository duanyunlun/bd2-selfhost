# 按模式修正完整性级别（Integrity Level）
#
#   pwsh client\fix_integrity.ps1 -Mode private    # D:\Neowiz -> Medium（写入自建服缓存 & state）
#   pwsh client\fix_integrity.ps1 -Mode official   # D:\Neowiz -> Medium（官服同样需要写入 Medium 的 D:\Gamfs_BrownDust II 缓存）
#   pwsh client\fix_integrity.ps1 -Revert          # 仅手动排障需要还原为 Low 时显式传入
#   pwsh client\fix_integrity.ps1 -Mode private -Check   # 只检查，已符合返回 0，不符合返回 1
#
# 背景：
#   发行方把整个 D:\Neowiz 打上了 Low Mandatory Level。
#   Windows 规则：进程完整性 = min(父进程, 可执行文件标签)，所以 BrownDust II.exe
#   若保留 Low，便写不进 Medium 完整性的官服缓存目录 D:\Gamfs_BrownDust II，导致 Unity
#   报错 `Web request failed to load from cache` 并在黑底加载界面卡死。
#   两种模式都将 D:\Neowiz 设为普通程序标准的 Medium：
#     - 可正常写入 Medium 的 D:\Gamfs_BrownDust II（官服）和 Low 的 client\state\{official,private}；
#     - 官服与自建服之间来回切换也不再反复改动完整性标签或弹 UAC。
#
# 需要管理员权限（改 OBJ 的完整性标签要 WRITE_OWNER）。
param(
  [ValidateSet('private', 'official')]
  [string]$Mode = 'private',
  [string]$GameDir = '',
  [switch]$Check,
  [switch]$Revert          # 手动还原发行方默认 Low（仅排障显式传入）
)
$ErrorActionPreference = 'Stop'

. (Join-Path $PSScriptRoot 'env_config.ps1')
$Root      = Get-BD2Root
$GameDir   = Get-BD2GameDir -Explicit $GameDir
if ($GameDir -match '(?i)^(.+\\Neowiz)(?:\\|$)') {
  $gameRoot = $Matches[1]
} else {
  $gameRoot = $GameDir
}
$stateRoot = Join-Path $Root 'client\state'
$want      = if ($Revert) { 'Low' } else { 'Medium' }

function Get-IntegrityLabel([string]$path) {
  return (Get-BD2IntegrityLabel -Path $path)
}

$checkPaths = New-Object System.Collections.Generic.List[string]
[void]$checkPaths.Add($gameRoot)
if (($GameDir -ne $gameRoot) -and (Test-Path -LiteralPath $GameDir)) {
  [void]$checkPaths.Add($GameDir)
}
$exePath = Join-Path $GameDir 'BrownDust II.exe'
if (Test-Path -LiteralPath $exePath) {
  [void]$checkPaths.Add($exePath)
}

$mismatched = New-Object System.Collections.Generic.List[string]
foreach ($cp in $checkPaths) {
  $lbl = if (Test-Path -LiteralPath $cp) { Get-IntegrityLabel $cp } else { 'Missing' }
  if ($lbl -ne $want) {
    [void]$mismatched.Add(("{0}={1}" -f $cp, $lbl))
  }
}

if ($Check) {
  if ($mismatched.Count -eq 0) { exit 0 } else { exit 1 }
}

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
  [Security.Principal.WindowsBuiltInRole]::Administrator)

# 只有"确实需要改"时才要求管理员。级别已经正确时重复启动不该报错、也不该弹 UAC。
$needChange = ($mismatched.Count -gt 0)
if ($needChange -and -not $isAdmin) {
  throw ("需要管理员权限（以下路径不是 {0}: {1}）" -f $want, ($mismatched -join ', '))
}

if ($needChange) {
  Write-Host ("  完整性: {0} -> {1}" -f ($mismatched -join ', '), $want)
  icacls $gameRoot /setintegritylevel "(OI)(CI)$want" /T /C | Out-Null
  if ((Test-Path -LiteralPath $exePath) -and ((Get-IntegrityLabel $exePath) -ne $want)) {
    icacls $exePath /setintegritylevel $want /C | Out-Null
  }
} else {
  Write-Host ("  完整性: {0}（含主程序）已是 {1}" -f $gameRoot, $want)
}

# state 目录始终 Low
foreach ($d in @('official', 'private')) {
  $p = Join-Path $stateRoot $d
  if (Test-Path $p) {
    if ((Get-IntegrityLabel $p) -ne 'Low') {
      if ($isAdmin) {
        icacls $p /setintegritylevel "(OI)(CI)Low" /T /C | Out-Null
      } else {
        Write-Host "  [!] $p 需要改为 Low，但当前不是管理员，跳过"
      }
    }
  }
}

Write-Host ("  {0} = {1}" -f $gameRoot, (Get-IntegrityLabel $gameRoot))
