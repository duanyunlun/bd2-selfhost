# 编译 BepInEx 插件（用系统自带 .NET Framework csc，无需 SDK）
#
#   pwsh client\plugins\build.ps1            # 编译全部
#   pwsh client\plugins\build.ps1 BD2Trace   # 只编译一个
#
# 输出覆盖 client\plugins\<名字>.dll；部署到游戏目录用 client\deploy_plugins.ps1。
param(
  [string[]]$Name = @('BD2CefFix', 'BD2HostRewrite', 'BD2Trace', 'BD2CacheRedirect'),
  [string]$GameDir = 'D:\Neowiz\Browndust2\BrownDust2_10000002'
)
$ErrorActionPreference = 'Stop'

$csc = Join-Path $env:SystemRoot 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path $csc)) { throw "找不到 csc.exe: $csc" }

$m    = Join-Path $GameDir 'BrownDust II_Data\Managed'
$core = Join-Path $GameDir 'BepInEx\core'
foreach ($r in @("$m\netstandard.dll", "$core\BepInEx.dll", "$core\0Harmony.dll",
                 "$m\UnityEngine.dll", "$m\UnityEngine.CoreModule.dll",
                 "$m\UnityEngine.UnityWebRequestModule.dll")) {
  if (-not (Test-Path $r)) { throw "缺少引用: $r" }
}

foreach ($n in $Name) {
  $src = Join-Path $PSScriptRoot "$n.cs"
  $out = Join-Path $PSScriptRoot "$n.dll"
  if (-not (Test-Path $src)) { Write-Host "[!] 没有源码: $src"; continue }
  Write-Host "== $n"
  & $csc /nologo /target:library /optimize+ /nowarn:1701,1702 /out:$out `
      /r:"$m\netstandard.dll" /r:"$core\BepInEx.dll" /r:"$core\0Harmony.dll" `
      /r:"$m\UnityEngine.dll" /r:"$m\UnityEngine.CoreModule.dll" `
      /r:"$m\UnityEngine.UnityWebRequestModule.dll" $src
  if ($LASTEXITCODE -ne 0) { throw "编译失败: $n" }
  Write-Host ("   OK {0}  {1} bytes" -f $n, (Get-Item $out).Length)
}
