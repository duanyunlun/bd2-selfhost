# 按模式修正完整性级别（Integrity Level）
#
#   pwsh client\fix_integrity.ps1 -Mode private    # 自建服：D:\Neowiz -> Medium
#   pwsh client\fix_integrity.ps1 -Mode official   # 官服：D:\Neowiz -> Low（发行方默认，防检测）
#   pwsh client\fix_integrity.ps1 -Mode private -Check   # 只检查，已符合返回 0，不符合返回 1
#
# 背景：
#   发行方把整个 D:\Neowiz 打上了 Low Mandatory Level。
#   Windows 规则：进程完整性 = min(父进程, 可执行文件标签)，所以 BrownDust II.exe
#   默认永远以「低完整性」运行，写不进 Medium 完整性的目录。
#   自建服需要它写 bundle 缓存（D:\Gamfs_BrownDust II，Medium），所以必须临时提到 Medium；
#   但官服要保持发行方原样的 Low，避免完整性被抬高后被反作弊侧检测。
#
#   client\state\{official,private} 始终设为 Low：Medium 进程可以向下写，Low 进程也能写，
#   两种模式都安全。
#
# 需要管理员权限（改 OBJ 的完整性标签要 WRITE_OWNER）。
param(
  [ValidateSet('private', 'official')]
  [string]$Mode = 'private',
  [switch]$Check,
  [switch]$Revert          # 等价于 -Mode official
)
$ErrorActionPreference = 'Stop'

if ($Revert) { $Mode = 'official' }

$gameRoot  = 'D:\Neowiz'
$stateRoot = 'D:\BD2SelfHost\client\state'
$want      = if ($Mode -eq 'private') { 'Medium' } else { 'Low' }

function Get-IntegrityLabel([string]$path) {
  $out = (icacls $path 2>&1 | Out-String)
  if ($out -match 'Mandatory Label\\(\w+) Mandatory Level') { return $Matches[1] }
  return 'Unknown'
}

$cur = if (Test-Path $gameRoot) { Get-IntegrityLabel $gameRoot } else { 'Missing' }

if ($Check) {
  if ($cur -eq $want) { exit 0 } else { exit 1 }
}

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
  [Security.Principal.WindowsBuiltInRole]::Administrator)

# 只有"确实需要改"时才要求管理员。级别已经正确时重复启动不该报错、也不该弹 UAC。
$needChange = ($cur -ne $want)
if ($needChange -and -not $isAdmin) {
  throw "需要管理员权限（当前 $gameRoot 是 $cur，需要 $want）"
}

if ($needChange) {
  Write-Host ("  完整性: {0}  {1} -> {2}" -f $gameRoot, $cur, $want)
  icacls $gameRoot /setintegritylevel "(OI)(CI)$want" /T /C | Out-Null
} else {
  Write-Host ("  完整性: {0} 已是 {1}" -f $gameRoot, $want)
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
