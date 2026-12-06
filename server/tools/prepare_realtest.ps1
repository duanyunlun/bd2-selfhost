# 实机测试一键准备（可逆）
#   pwsh tools\prepare_realtest.ps1
# 做：检查代理关闭 -> 校验原始态 -> 打 [4b] 补丁 -> 开 hosts -> 校验 443 服务
param(
    [string]$GameDir = "D:\Neowiz\Browndust2\BrownDust2_10000002"
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

Write-Host "== 1/5 检查系统代理 =="
$k = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings"
$proxy = (Get-ItemProperty $k).ProxyEnable
if ($proxy -ne 0) {
    Write-Host "  [警告] ProxyEnable=$proxy，Hiddify 等代理会绕过 hosts！建议先设 0：" -ForegroundColor Yellow
    Write-Host "         Set-ItemProperty '$k' -Name ProxyEnable -Value 0"
} else { Write-Host "  OK ProxyEnable=0" }

Write-Host "== 2/5 校验游戏目录原始态 =="
& pwsh -NoProfile -File (Join-Path $PSScriptRoot "restore_game.ps1") -VerifyOnly -GameRoot $GameDir
if ($LASTEXITCODE -ne 0) { throw "游戏目录不是原始态，先跑 restore_game.ps1" }

Write-Host "== 3/5 打 [4b] Neon 短路补丁 =="
& pwsh -NoProfile -File (Join-Path $PSScriptRoot "patch_only_neon.ps1") -GameDir $GameDir

Write-Host "== 4/5 开启 hosts 重定向 =="
& pwsh -NoProfile -File (Join-Path $PSScriptRoot "enable_hosts.ps1")

Write-Host "== 5/5 校验 443 服务 =="
$code = & curl.exe -s -o NUL -w "%{http_code}" https://mt.bd2.pmang.cloud/ServerNowTime
if ($code -eq "200") { Write-Host "  OK https://mt.bd2.pmang.cloud/ServerNowTime -> 200" }
else { Write-Host "  [失败] 443 未就绪（$code），先启动：python app.py --tls --port 443" -ForegroundColor Red }

Write-Host ""
Write-Host "准备完成。启动客户端请用：" -ForegroundColor Green
Write-Host "  Start-Process explorer.exe -ArgumentList '\"$GameDir\\BrownDust II.exe\"'"
Write-Host "测试结束务必运行：pwsh tools\finish_realtest.ps1"
