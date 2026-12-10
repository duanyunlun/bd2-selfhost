# 开启 BD2 本地重定向（实机测试前运行）
#   pwsh tools\enable_hosts.ps1
# 做的事：备份 hosts -> 追加 3 条 127.0.0.1 映射 -> 刷新 DNS -> 校验
$ErrorActionPreference = "Stop"

$hosts = "C:\Windows\System32\drivers\etc\hosts"
$backupDir = Join-Path $PSScriptRoot "..\_snapshots"
$names = @("mt.bd2.pmang.cloud", "api.bd2.pmang.cloud", "dl.bd2.pmang.cloud")

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) { throw "需要管理员权限（改 hosts）" }

New-Item -ItemType Directory -Force -Path $backupDir | Out-Null
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$bak = Join-Path $backupDir "hosts.before-enable-$stamp.bak"
Copy-Item $hosts $bak -Force
Write-Host "已备份 hosts -> $bak"

$content = Get-Content $hosts -Raw
foreach ($n in $names) {
    if ($content -match "(?m)^\s*127\.0\.0\.1\s+$([regex]::Escape($n))\s*$") {
        Write-Host "已存在：$n"
        continue
    }
    Add-Content $hosts "`r`n127.0.0.1  $n"
    Write-Host "已添加：127.0.0.1  $n"
}

Clear-DnsClientCache
Start-Sleep -Milliseconds 500
$bad = 0
foreach ($n in $names) {
    $ips = @(Resolve-DnsName $n -ErrorAction SilentlyContinue |
             Where-Object { $_.Type -eq "A" } | Select-Object -ExpandProperty IPAddress)
    if ($ips -contains "127.0.0.1") {
        Write-Host ("  OK   {0,-24} -> {1}" -f $n, ($ips -join ", "))
    } else {
        $bad++
        Write-Host ("  FAIL {0,-24} -> {1}" -f $n, ($ips -join ", "))
    }
}
if ($bad -eq 0) { Write-Host "`n本地重定向已生效（3/3）" } else { Write-Host "`n有 $bad 个域名没生效"; exit 1 }
