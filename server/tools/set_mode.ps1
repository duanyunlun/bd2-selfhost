# 一键切换三档模式（改配置 + 按模式准备状态）
#   pwsh tools\set_mode.ps1 -Mode hybrid    # 默认：已实现动态，未实现回模板
#   pwsh tools\set_mode.ps1 -Mode fresh     # 全新账号 + 动态生成（缺口记进覆盖率）
#   pwsh tools\set_mode.ps1 -Mode template  # 保底：回官方字节（状态按官方模板重新播种）
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("template", "hybrid", "fresh")]
    [string]$Mode
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$py = "C:\Users\liekong1991\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"

# 1) 改配置
$cfgPath = Join-Path $root "config\server.json"
$cfg = Get-Content $cfgPath -Raw | ConvertFrom-Json
$cfg.state.mode = $Mode
$cfg | ConvertTo-Json -Depth 12 | Set-Content $cfgPath -Encoding utf8
Write-Host "state.mode = $Mode"

# 2) 按模式准备状态
switch ($Mode) {
    "fresh" {
        & $py (Join-Path $root "tools\seed_fresh.py") | Select-Object -Last 3
    }
    "template" {
        & pwsh -NoProfile -File (Join-Path $PSScriptRoot "reset_state.ps1") | Select-Object -Last 3
    }
    "hybrid" {
        Write-Host "状态保持不变（当前 state/player.json）"
    }
}

Write-Host ""
Write-Host "下一步：重启服务端（python -u app.py --port 8443 / --tls --port 443）" -ForegroundColor Green
Write-Host "验证："
Write-Host "  python tools\golden_test.py         # template 模式才是严格比对"
Write-Host "  python tools\fresh_boot_check.py    # fresh 模式看缺口"
Write-Host "  python tools\report_coverage.py     # 重新生成 docs/DYNAMIC_COVERAGE.md"
