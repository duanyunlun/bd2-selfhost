# 一键切换到"自建服"客户端状态
#
#   pwsh client\apply_private.ps1              # 打补丁 + 确保 BepInEx + hosts 指向本机
#   pwsh client\apply_private.ps1 -NoHosts     # 只打补丁，不动 hosts
#
# 与 restore_original.ps1 互为反操作。
param(
  [switch]$NoHosts
)
$ErrorActionPreference = 'Stop'
$Root   = 'D:\BD2SelfHost'
$game   = 'D:\Neowiz\Browndust2\BrownDust2_10000002'
$dll    = Join-Path $game 'BrownDust II_Data\Managed\Assembly-CSharp.dll'
$orig   = Join-Path $Root 'backups\original-managed\Assembly-CSharp.dll'
$patch  = Join-Path $Root 'client\patches'
$bepBak = Join-Path $Root 'backups\bepinex'

$running = Get-Process -Name 'BrownDust II' -ErrorAction SilentlyContinue
if ($running) { Write-Host "  停止游戏 PID=$($running.Id)"; $running | ForEach-Object { $_.Kill() }; Start-Sleep -Seconds 4 }

Write-Host '=== 1) 从官方原版重建补丁链 ==='
Copy-Item $orig $dll -Force
Set-ItemProperty $dll -Name IsReadOnly -Value $false -ErrorAction SilentlyContinue
foreach ($p in 'patch_only_neon.ps1','patch_iap.ps1','patch_login_bypass.ps1') {
  $path = Join-Path $patch $p
  if (-not (Test-Path $path)) { throw "缺少补丁脚本: $path" }
  Write-Host "  -> $p"
  & pwsh -NoProfile -File $path | Select-Object -Last 1 | ForEach-Object { "     $_" }
}
$h = (Get-FileHash $dll -Algorithm SHA256).Hash.Substring(0,8)
Write-Host "  DLL = $h"

Write-Host '=== 2) 确保 BepInEx + BD2CefFix 就位 ==='
foreach ($n in 'winhttp.dll','doorstop_config.ini','.doorstop_version','changelog.txt','BepInEx') {
  $dstP = Join-Path $game $n
  $srcP = Join-Path $bepBak $n
  if (-not (Test-Path $dstP)) {
    if (Test-Path $srcP) {
      Copy-Item $srcP $dstP -Recurse -Force
      Write-Host "  恢复 $n"
    } else {
      Write-Host "  [!] 缺少备份 $n（请从 backups\bepinex 恢复）"
    }
  }
}

if (-not $NoHosts) {
  Write-Host '=== 3) hosts 指向本机 ==='
  & pwsh -NoProfile -File (Join-Path $Root 'server\tools\enable_hosts.ps1') | Select-Object -Last 4 | ForEach-Object { "  $_" }
}

Write-Host ''
Write-Host "完成。DLL=$h  （还原用: pwsh client\restore_original.ps1）"
