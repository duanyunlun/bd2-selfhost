# 编译零依赖原生 Windows WPF 启动器：D:\BD2SelfHost\BD2Launcher.exe
# 仅使用 Windows 自带 .NET Framework 4.x csc.exe，无需安装额外 SDK。
param(
  [string]$OutExe = ''
)
$ErrorActionPreference = 'Stop'

$RootDir = Split-Path -Parent $PSScriptRoot
if (-not $OutExe) { $OutExe = Join-Path $RootDir 'BD2Launcher.exe' }

$csc = 'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path $csc)) {
  $csc = 'C:\Windows\Microsoft.NET\Framework\v4.0.30319\csc.exe'
}
if (-not (Test-Path $csc)) {
  throw '找不到 .NET Framework csc.exe 编译器'
}

$fxRoot = Split-Path -Parent $csc
$wpfDir = Join-Path $fxRoot 'WPF'
$srcDir = Join-Path $PSScriptRoot 'src'
$srcs   = @(Get-ChildItem $srcDir -File -Filter '*.cs' | Sort-Object Name | ForEach-Object { $_.FullName })
if ($srcs.Count -eq 0) { throw "缺少启动器 C# 源码目录: $srcDir" }
$ico    = Join-Path $RootDir 'client\assets\private.ico'
$manifest = Join-Path $PSScriptRoot 'app.manifest'

# High-DPI aware manifest for crisp rendering on 1080p/2K/4K Windows displays
$manifestXml = @'
<?xml version="1.0" encoding="utf-8"?>
<assembly manifestVersion="1.0" xmlns="urn:schemas-microsoft-com:asm.v1" xmlns:asmv3="urn:schemas-microsoft-com:asm.v3">
  <asmv3:application>
    <asmv3:windowsSettings>
      <dpiAwareness xmlns="http://schemas.microsoft.com/SMI/2016/WindowsSettings">PerMonitorV2</dpiAwareness>
      <dpiAware xmlns="http://schemas.microsoft.com/SMI/2005/WindowsSettings">true</dpiAware>
    </asmv3:windowsSettings>
  </asmv3:application>
</assembly>
'@
[System.IO.File]::WriteAllText($manifest, $manifestXml, (New-Object System.Text.UTF8Encoding($false)))

$refs = @(
  "/r:$fxRoot\System.dll",
  "/r:$fxRoot\System.Core.dll",
  "/r:$fxRoot\System.Drawing.dll",
  "/r:$fxRoot\System.IO.Compression.dll",
  "/r:$fxRoot\System.IO.Compression.FileSystem.dll",
  "/r:$fxRoot\System.Windows.Forms.dll",
  "/r:$fxRoot\System.Web.Extensions.dll",
  "/r:$fxRoot\System.Xaml.dll",
  "/r:$wpfDir\WindowsBase.dll",
  "/r:$wpfDir\PresentationCore.dll",
  "/r:$wpfDir\PresentationFramework.dll",
  "/r:$wpfDir\UIAutomationTypes.dll",
  "/r:$wpfDir\UIAutomationProvider.dll"
)

$args = @(
  '/nologo',
  '/target:winexe',
  '/optimize+',
  '/utf8output',
  "/win32manifest:$manifest",
  "/out:$OutExe"
)
if (Test-Path $ico) { $args += "/win32icon:$ico" }
$args += $refs
$args += $srcs

Write-Host "编译 BD2Launcher.exe..."
& $csc @args
if ($LASTEXITCODE -ne 0) {
  throw "csc.exe 编译失败 (exit=$LASTEXITCODE)"
}
$info = Get-Item $OutExe
Write-Host ("编译成功: {0} ({1:N1} KB)" -f $info.FullName, ($info.Length / 1KB))
