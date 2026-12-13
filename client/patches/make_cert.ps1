# 生成自签证书（给 hosts + 443 的本地化部署用）
# 用法：pwsh tools/make_cert.ps1 [-OutDir cert] [-Days 3650]
param(
    [string]$OutDir = "cert",
    [int]$Days = 3650
)

$ErrorActionPreference = "Stop"
$openssl = "C:\Program Files\Git\usr\bin\openssl.exe"
if (-not (Test-Path $openssl)) {
    $openssl = (Get-Command openssl -ErrorAction SilentlyContinue).Source
}
if (-not $openssl) {
    throw "找不到 openssl.exe（装了 Git for Windows 就有：C:\Program Files\Git\usr\bin\openssl.exe）"
}

$root = Split-Path -Parent $PSScriptRoot
$dir = if ([System.IO.Path]::IsPathRooted($OutDir)) { $OutDir } else { Join-Path $root $OutDir }
New-Item -ItemType Directory -Force -Path $dir | Out-Null

$key = Join-Path $dir "server.key"
$pem = Join-Path $dir "server.pem"

& $openssl req -x509 -newkey rsa:2048 -nodes `
    -keyout $key -out $pem -days $Days `
    -subj "/CN=mt.bd2.pmang.cloud/O=BD2 Local" `
    -addext "subjectAltName=DNS:mt.bd2.pmang.cloud,DNS:api.bd2.pmang.cloud,DNS:dl.bd2.pmang.cloud,DNS:localhost,IP:127.0.0.1" `
    -addext "basicConstraints=CA:FALSE" `
    -addext "keyUsage=digitalSignature,keyEncipherment" `
    -addext "extendedKeyUsage=serverAuth"

Write-Host ""
Write-Host "SAN: mt.bd2.pmang.cloud / api.bd2.pmang.cloud / dl.bd2.pmang.cloud / localhost / 127.0.0.1"

Write-Host ""
Write-Host "已生成："
Write-Host "  私钥 $key"
Write-Host "  证书 $pem"
Write-Host ""
Write-Host "客户端机器上需要（管理员 PowerShell）："
Write-Host "  Import-Certificate -FilePath `"$pem`" -CertStoreLocation Cert:\LocalMachine\Root"
Write-Host "  # hosts: 127.0.0.1  mt.bd2.pmang.cloud"
Write-Host "  # 然后 python app.py --tls --port 443 --cert `"$pem`" --key `"$key`""
