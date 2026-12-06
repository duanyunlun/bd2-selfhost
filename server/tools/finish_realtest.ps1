# 实机测试一键还原（测试结束必须运行）
#   pwsh tools\finish_realtest.ps1
# 做：停游戏 -> 还原 5 个 DLL -> 关 hosts 重定向 -> 双重校验
param(
    [string]$GameDir = "D:\Neowiz\Browndust2\BrownDust2_10000002"
)
$ErrorActionPreference = "Stop"

Write-Host "== 1/4 结束游戏进程 =="
Get-Process -Name "BrownDust II" -ErrorAction SilentlyContinue | ForEach-Object {
    Write-Host "  kill PID $($_.Id)"; Stop-Process -Id $_.Id -Force
}
Start-Sleep -Seconds 2

Write-Host "== 2/4 还原游戏文件 =="
& pwsh -NoProfile -File (Join-Path $PSScriptRoot "restore_game.ps1") -GameRoot $GameDir

Write-Host "== 3/4 还原 hosts =="
& pwsh -NoProfile -File (Join-Path $PSScriptRoot "disable_hosts.ps1")

Write-Host "== 4/4 最终校验 =="
& pwsh -NoProfile -File (Join-Path $PSScriptRoot "restore_game.ps1") -VerifyOnly -GameRoot $GameDir
$h = & pwsh -NoProfile -File (Join-Path $PSScriptRoot "patch_only_neon.ps1") -Verify -GameDir $GameDir
Write-Host ""
Write-Host "还原完成。如仍需要官方服，确认 hosts 已恢复（上面 3/3 OK）即可。" -ForegroundColor Green
