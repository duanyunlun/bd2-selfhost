# 修正完整性级别（Integrity Level）——自建服能正常运行的前提之一
#
#   pwsh client\fix_integrity.ps1            # 应用到推荐状态
#   pwsh client\fix_integrity.ps1 -Revert    # 还原成发行方默认
#
# 背景：
#   发行方把整个 D:\Neowiz 安装目录打上了 Low Mandatory Level。
#   Windows 规则：进程完整性 = min(父进程, 可执行文件标签)，所以 BrownDust II.exe
#   永远以「低完整性」运行，写不进任何 Medium 完整性的目录。
#   典型症状：Player.log 建不出来、bundle 缓存(D:\Gamfs_BrownDust II)写不进去、
#   资源加载永远 "Request timeout"，看起来像网络问题，其实是权限。
#
# 本脚本做两件事：
#   1) 把 D:\Neowiz 整棵树改成 Medium -> 游戏进程变成 Medium，可正常写缓存/日志；
#   2) 把 client\state\{official,private} 设成 Low -> 无论游戏是 Medium 还是 Low 都写得进
#      （Windows 允许向下写）。
#
# 需要管理员权限。只改标签，不改任何文件内容，-Revert 可完全还原。
param(
  [switch]$Revert
)
$ErrorActionPreference = 'Stop'

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
  [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) { throw '需要管理员权限（改完整性标签）' }

$gameRoot  = 'D:\Neowiz'
$stateRoot = 'D:\BD2SelfHost\client\state'

if ($Revert) {
  Write-Host "=== 还原 $gameRoot -> Low（发行方默认）==="
  icacls $gameRoot /setintegritylevel "(OI)(CI)Low" /T /C | Out-Null
  foreach ($d in @('official', 'private')) {
    $p = Join-Path $stateRoot $d
    if (Test-Path $p) {
      Write-Host "=== 还原 $p -> Medium ==="
      icacls $p /setintegritylevel "(OI)(CI)Medium" /T /C | Out-Null
    }
  }
} else {
  Write-Host "=== $gameRoot -> Medium（让游戏进程不再低完整性）==="
  icacls $gameRoot /setintegritylevel "(OI)(CI)Medium" /T /C | Out-Null
  foreach ($d in @('official', 'private')) {
    $p = Join-Path $stateRoot $d
    if (Test-Path $p) {
      Write-Host "=== $p -> Low（保证低完整性进程也写得了）==="
      icacls $p /setintegritylevel "(OI)(CI)Low" /T /C | Out-Null
    }
  }
}

Write-Host ''
Write-Host '=== 复核 ==='
icacls $gameRoot | Select-String 'Mandatory Label' | ForEach-Object { "  $gameRoot : " + $_.Line.Trim() }
$exe = Join-Path $gameRoot 'Browndust2\BrownDust2_10000002\BrownDust II.exe'
if (Test-Path $exe) {
  icacls $exe | Select-String 'Mandatory Label' | ForEach-Object { "  exe        : " + $_.Line.Trim() }
}
foreach ($d in @('official', 'private')) {
  $p = Join-Path $stateRoot $d
  if (Test-Path $p) { icacls $p | Select-String 'Mandatory Label' | ForEach-Object { "  $p : " + $_.Line.Trim() } }
}
