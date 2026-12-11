# 按纯追加 + 去重模式更新 Windows 系统代理绕过列表（ProxyOverride）
# 绝不覆盖现有 ProxyOverride，绝不修改 ProxyEnable / ProxyServer；若目标域名均已存在则直接跳过。
param(
  [string[]]$Domains = @(
    'localhost',
    '127.*',
    '<local>',
    'mt.bd2.pmang.cloud',
    'api.bd2.pmang.cloud',
    'dl.bd2.pmang.cloud',
    '*.bd2.pmang.cloud'
  ),
  [string]$RegPath = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings',
  [switch]$Remove,
  [switch]$DryRun
)

$ErrorActionPreference = 'Stop'

function Invoke-WinInetRefresh {
  if ($RegPath -notmatch '(?i)Internet Settings$') { return }
  if (-not ('BD2WinInetProxyHelper' -as [type])) {
    $sig = @'
[DllImport("wininet.dll", SetLastError=true)]
public static extern bool InternetSetOption(IntPtr hInternet, int dwOption, IntPtr lpBuffer, int dwBufferLength);
'@
    Add-Type -MemberDefinition $sig -Name 'BD2WinInetProxyHelper' -Namespace 'BD2SelfHost' | Out-Null
  }
  $t = [BD2SelfHost.BD2WinInetProxyHelper]
  [void]$t::InternetSetOption([IntPtr]::Zero, 39, [IntPtr]::Zero, 0)
  [void]$t::InternetSetOption([IntPtr]::Zero, 37, [IntPtr]::Zero, 0)
}

$poRaw = ''
if (Test-Path -LiteralPath $RegPath) {
  $item = Get-ItemProperty -LiteralPath $RegPath -Name 'ProxyOverride' -ErrorAction SilentlyContinue
  if ($null -ne $item -and $null -ne $item.ProxyOverride) {
    $poRaw = [string]$item.ProxyOverride
  }
}

$seen = New-Object 'System.Collections.Generic.HashSet[string]' ([System.StringComparer]::OrdinalIgnoreCase)
$existingList = New-Object 'System.Collections.Generic.List[string]'
foreach ($part in ($poRaw -split ';')) {
  $t = $part.Trim()
  if ($t -and $seen.Add($t)) {
    [void]$existingList.Add($t)
  }
}

if ($Remove) {
  $rmSet = New-Object 'System.Collections.Generic.HashSet[string]' ([System.StringComparer]::OrdinalIgnoreCase)
  foreach ($d in $Domains) {
    $dt = ([string]$d).Trim()
    if ($dt) { [void]$rmSet.Add($dt) }
  }
  $kept = New-Object 'System.Collections.Generic.List[string]'
  $removed = New-Object 'System.Collections.Generic.List[string]'
  foreach ($e in $existingList) {
    if ($rmSet.Contains($e)) {
      [void]$removed.Add($e)
    } else {
      [void]$kept.Add($e)
    }
  }
  if ($removed.Count -eq 0) {
    Write-Host 'ProxyOverride 中未命中待移除域名，跳过写入。'
    exit 0
  }
  $newValue = ($kept.ToArray() -join ';')
  if ($DryRun) {
    Write-Host ("[DryRun] 将从 ProxyOverride 移除 ({0})；保留 {1} 项。" -f ($removed.ToArray() -join ', '), $kept.Count)
    exit 0
  }
  if (-not (Test-Path -LiteralPath $RegPath)) {
    New-Item -Path $RegPath -Force | Out-Null
  }
  Set-ItemProperty -LiteralPath $RegPath -Name 'ProxyOverride' -Value $newValue -Type String
  Invoke-WinInetRefresh
  Write-Host ("ProxyOverride 已移除 ({0})，其余 {1} 项规则保留不变。" -f ($removed.ToArray() -join ', '), $kept.Count)
  exit 0
}

$toAppend = New-Object 'System.Collections.Generic.List[string]'
foreach ($d in $Domains) {
  $dt = ([string]$d).Trim()
  if ($dt -and $seen.Add($dt)) {
    [void]$toAppend.Add($dt)
  }
}

if ($toAppend.Count -eq 0) {
  Write-Host ("ProxyOverride 已包含全部目标绕过域名（现有 {0} 项），跳过写入。" -f $existingList.Count)
  exit 0
}

$merged = New-Object 'System.Collections.Generic.List[string]'
foreach ($e in $existingList) { [void]$merged.Add($e) }
foreach ($a in $toAppend) { [void]$merged.Add($a) }
$newValue = ($merged.ToArray() -join ';')

if ($DryRun) {
  Write-Host ("[DryRun] 将向 ProxyOverride 追加 ({0})；总计 {1} 项。" -f ($toAppend.ToArray() -join ', '), $merged.Count)
  exit 0
}

if (-not (Test-Path -LiteralPath $RegPath)) {
  New-Item -Path $RegPath -Force | Out-Null
}
Set-ItemProperty -LiteralPath $RegPath -Name 'ProxyOverride' -Value $newValue -Type String
Invoke-WinInetRefresh
Write-Host ("ProxyOverride 已追加并去重 ({0})；未改动 ProxyEnable / ProxyServer。" -f ($toAppend.ToArray() -join ', '))
