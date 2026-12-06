# 重置玩家状态（跑 golden 回归前用）
#   pwsh tools/reset_state.ps1
# 会先停掉占用 8443/8899 的进程（避免旧内存状态覆盖），删掉 state/player.json，
# 下次启动服务端时按官方模板重新播种（39 角色 / 76 道具 / 43 服装）。
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

foreach ($port in 8443, 8899) {
    Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
        ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }
}
Start-Sleep -Milliseconds 800

$state = Join-Path $root "state\player.json"
if (Test-Path $state) {
    $bak = Join-Path $root ("state\player.before-reset-" + (Get-Date -Format "yyyyMMdd-HHmmss") + ".json")
    Copy-Item $state $bak -Force
    Remove-Item $state -Force
    Write-Host "已备份并删除状态：$bak"
} else {
    Write-Host "状态文件本来就不存在：$state"
}

Write-Host ""
Write-Host "下一步：重启服务端（python app.py --port 8443）会重新播种官方模板状态。"
