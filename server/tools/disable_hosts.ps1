# 关闭 BD2 本地重定向（实机测试结束后运行，恢复官方连接）
#   pwsh tools\disable_hosts.ps1
# 做的事：备份 hosts -> 删掉 3 条 127.0.0.1 映射 -> 刷新 DNS -> 校验回到真实 IP
$ErrorActionPreference = "Stop"

$hosts = "C:\Windows\System32\drivers\etc\hosts"
$backupDir = Join-Path $PSScriptRoot "..\_snapshots"
$names = @("mt.bd2.pmang.cloud", "api.bd2.pmang.cloud", "dl.bd2.pmang.cloud")

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) { throw "需要管理员权限（改 hosts）" }

New-Item -ItemType Directory -Force -Path $backupDir | Out-Null
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$bak = Join-Path $backupDir "hosts.before-disable-$stamp.bak"
Copy-Item $hosts $bak -Force
Write-Host "已备份 hosts -> $bak"

$lines = Get-Content $hosts
$kept = foreach ($line in $lines) {
    $isOurs = $false
    foreach ($n in $names) {
        if ($line -match "^\s*127\.0\.0\.1\s+$([regex]::Escape($n))\s*$") { $isOurs = $true; break }
    }
    if (-not $isOurs) { $line } else { Write-Host "已移除：$($line.Trim())" }
}
Set-Content -Path $hosts -Value $kept -Encoding utf8

Clear-DnsClientCache
Start-Sleep -Milliseconds 500
$bad = 0
foreach ($n in $names) {
    $ips = @(Resolve-DnsName $n -ErrorAction SilentlyContinue |
             Where-Object { $_.Type -eq "A" } | Select-Object -ExpandProperty IPAddress)
    if ($ips.Count -gt 0 -and ($ips -notcontains "127.0.0.1")) {
        Write-Host ("  OK   {0,-24} -> {1}" -f $n, ($ips -join ", "))
    } else {
        $bad++
        Write-Host ("  FAIL {0,-24} -> {1}" -f $n, ($ips -join ", "))
    }
}
if ($bad -eq 0) { Write-Host "`n已恢复官方解析（3/3）" } else { Write-Host "`n有 $bad 个域名仍指向本地"; exit 1 }
