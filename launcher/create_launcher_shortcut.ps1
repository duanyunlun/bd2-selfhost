# 在桌面创建统一的 GUI 启动器快捷方式「棕色尘埃2 启动器.lnk」
param(
  [string]$DesktopDir = [Environment]::GetFolderPath('Desktop')
)
$ErrorActionPreference = 'Stop'
$RootDir = Split-Path -Parent $PSScriptRoot
$exePath = Join-Path $RootDir 'BD2Launcher.exe'
$icoPath = Join-Path $RootDir 'client\assets\private.ico'

if (-not (Test-Path $exePath)) {
  throw "找不到 $exePath，请先运行 launcher\build.ps1"
}

$sh = New-Object -ComObject WScript.Shell
$lnkPath = Join-Path $DesktopDir '棕色尘埃2 启动器.lnk'
$s = $sh.CreateShortcut($lnkPath)
$s.TargetPath       = $exePath
$s.WorkingDirectory = $RootDir
if (Test-Path $icoPath) { $s.IconLocation = "$icoPath,0" }
$s.Description      = '棕色尘埃2 官服/单机自建服一键启动与管理控制台'
$s.WindowStyle      = 1
$s.Save()

Write-Host ("已创建桌面快捷方式: {0}" -f $lnkPath)
