# 按「模式」部署 BepInEx 插件集合
#
#   pwsh client\deploy_plugins.ps1 -Mode private     # 自建服：CefFix + HostRewrite + Trace
#   pwsh client\deploy_plugins.ps1 -Mode official    # 官服抓包：只留 Trace
#   pwsh client\deploy_plugins.ps1 -Mode private -DryRun
#
# 为什么需要这个脚本：
#   BepInEx 注入（winhttp.dll + doorstop_config.ini）与 Assembly-CSharp.dll 内容无关，
#   所以官服模式把 DLL 还原成原版后，BD2Trace 依然能加载、能抓包 —— 不需要改官方 DLL。
#   但 BD2HostRewrite 会把官服域名改写成 https://localhost/，
#   官服模式下必须把它从 plugins 里移走，否则官服流量会被劫持到本地服务端。
#
# 移走的插件不删除，进 backups\plugins-off\<mode>-<时间>\，随时可回滚。
param(
  [Parameter(Mandatory = $true)]
  [ValidateSet('private', 'official')]
  [string]$Mode,
  [string]$GameDir = 'D:\Neowiz\Browndust2\BrownDust2_10000002',
  [switch]$DryRun
)
$ErrorActionPreference = 'Stop'

$Root = 'D:\BD2SelfHost'
$src  = Join-Path $Root 'client\plugins'
$dst  = Join-Path $GameDir 'BepInEx\plugins'
$off  = Join-Path $Root "backups\plugins-off\$Mode-$(Get-Date -Format 'yyyyMMdd-HHmmss')"

# 每个模式允许存在的插件
$sets = @{
  private  = @('BD2CefFix', 'BD2HostRewrite', 'BD2Trace', 'BD2CacheRedirect', 'BD2UiBridge')
  official = @('BD2Trace')
}
$want = $sets[$Mode]

if (-not (Test-Path $dst)) {
  throw "BepInEx 插件目录不存在: $dst（先用 client\apply_private.ps1 安装 BepInEx）"
}
if (-not (Test-Path $src)) { throw "插件源目录不存在: $src" }

Write-Host "=== 模式: $Mode  (允许: $($want -join ', ')) ==="
if ($DryRun) { Write-Host '  [DryRun] 只演示，不改动' }

# ---------- 1) 移走不该存在的插件 ----------
Write-Host "`n--- 停用多余插件 ---"
$moved = 0
Get-ChildItem $dst -Directory | ForEach-Object {
  if ($want -notcontains $_.Name) {
    Write-Host ("  移走 {0}" -f $_.Name)
    if (-not $DryRun) {
      New-Item -ItemType Directory -Force -Path $off | Out-Null
      Move-Item -LiteralPath $_.FullName -Destination (Join-Path $off $_.Name) -Force
    }
    $moved++
  }
}
# 兜底：裸放在 plugins 根下的 BD2*.dll
Get-ChildItem $dst -File -Filter 'BD2*.dll' | ForEach-Object {
  $n = $_.BaseName
  if ($want -notcontains $n) {
    Write-Host ("  移走 {0}" -f $_.Name)
    if (-not $DryRun) {
      New-Item -ItemType Directory -Force -Path $off | Out-Null
      Move-Item -LiteralPath $_.FullName -Destination (Join-Path $off $_.Name) -Force
    }
    $moved++
  }
}
if ($moved -eq 0) { Write-Host '  （没有需要移走的）' }

# ---------- 2) 确保该存在的插件就位 ----------
Write-Host "`n--- 部署需要的插件 ---"
foreach ($n in $want) {
  $dllSrc = Join-Path $src "$n.dll"
  if (-not (Test-Path $dllSrc)) { Write-Host ("  [!] 缺少源文件 {0}" -f $dllSrc); continue }
  $dllDst = Join-Path $dst "$n\$n.dll"
  $same = (Test-Path $dllDst) -and ((Get-FileHash $dllDst).Hash -eq (Get-FileHash $dllSrc).Hash)
  if ($same) {
    Write-Host ("  = {0}" -f $n)
  } else {
    Write-Host ("  + {0}" -f $n)
    if (-not $DryRun) {
      New-Item -ItemType Directory -Force -Path (Split-Path $dllDst -Parent) | Out-Null
      Copy-Item $dllSrc $dllDst -Force
    }
  }
}

# ---------- 3) 结果 ----------
Write-Host "`n--- 当前 plugins ---"
Get-ChildItem $dst -Directory | ForEach-Object {
  $mark = if ($want -contains $_.Name) { 'OK ' } else { '!! ' }
  Write-Host ("  {0}{1}" -f $mark, $_.Name)
}
if (-not $DryRun -and $moved -gt 0) { Write-Host "`n已停用的插件 -> $off" }
