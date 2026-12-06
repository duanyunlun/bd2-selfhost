# 官服更新后：重新反编译客户端源码（只做"源代码"，不碰资源）
#
#   pwsh tools\decompile_client.ps1 -Version 2.40.16
#   pwsh tools\decompile_client.ps1 -Version 2.41.0 -Force   # 覆盖已有
#
# 产物: D:\BD2SelfHost\decompiled\src\<Version>\
#   ├─ Assembly-CSharp\        ← 游戏逻辑（我们打补丁的目标）
#   ├─ Neo.Unity.Neon\         ← Neon SDK
#   └─ ...（其余 Managed 程序集按需）
#
# 说明:
#   * 只反编译代码，不导出资源（贴图/模型/音频一律不碰）
#   * 每次官服更新后跑一次，产物按版本分目录，便于 diff 找出协议/逻辑变化
param(
  [Parameter(Mandatory = $true)][string]$Version,
  [switch]$Force,
  [string]$GameDir = 'D:\Neowiz\Browndust2\BrownDust2_10000002',
  [string]$OutRoot = 'D:\BD2SelfHost\decompiled\src',
  [string]$DnSpy   = 'D:\BD2SelfHost\tools\bin\dnspy\dnSpy.Console.exe'
)
$ErrorActionPreference = 'Stop'

if (-not (Test-Path $DnSpy)) { throw "找不到 dnSpy.Console: $DnSpy" }
$managed = Join-Path $GameDir 'BrownDust II_Data\Managed'
if (-not (Test-Path $managed)) { throw "找不到 Managed 目录: $managed" }

$out = Join-Path $OutRoot $Version
if ((Test-Path $out) -and (-not $Force)) {
  Write-Host "已存在: $out（加 -Force 覆盖）"
  exit 0
}
New-Item -ItemType Directory -Force -Path $out | Out-Null

$targets = @(
  'Assembly-CSharp.dll',
  'Neo.Unity.Neon.dll'
)

foreach ($t in $targets) {
  $src = Join-Path $managed $t
  if (-not (Test-Path $src)) { Write-Host "  跳过（不存在）: $t"; continue }
  $name = [System.IO.Path]::GetFileNameWithoutExtension($t)
  $dst  = Join-Path $out $name
  if (Test-Path $dst) { Remove-Item $dst -Recurse -Force }
  Write-Host "=== 反编译 $t -> $dst"
  $sw = [System.Diagnostics.Stopwatch]::StartNew()
  & $DnSpy -o $dst --no-resources --no-resx --no-baml --no-color $src 2>&1 |
    Select-Object -Last 3 | ForEach-Object { "    $_" }
  $sw.Stop()
  $n = (Get-ChildItem $dst -Recurse -File -ErrorAction SilentlyContinue | Measure-Object).Count
  Write-Host ("    完成: {0} 个文件, {1:N1} 秒" -f $n, $sw.Elapsed.TotalSeconds)
}

# 记录版本与来源
$meta = @{
  version    = $Version
  decompiled = (Get-Date).ToString('s')
  source_dll = (Join-Path $managed 'Assembly-CSharp.dll')
  sha256     = (Get-FileHash (Join-Path $managed 'Assembly-CSharp.dll') -Algorithm SHA256).Hash
  note       = '仅源代码反编译；资源不导出'
} | ConvertTo-Json
Set-Content (Join-Path $out '_meta.json') -Value $meta -Encoding UTF8

Write-Host "`n完成: $out"
Write-Host "提示: 与上一版对比可用  git diff --no-index <旧版本>\\ <新版本>\\"
