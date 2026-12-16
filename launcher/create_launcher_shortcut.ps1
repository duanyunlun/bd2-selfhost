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
$s.Arguments        = ''
$s.WorkingDirectory = $RootDir
if (Test-Path $icoPath) { $s.IconLocation = "$icoPath,0" }
$s.Description      = '棕色尘埃2 官服/单机自建服一键启动与管理控制台'
$s.WindowStyle      = 1
$s.Save()

Write-Host ("已创建桌面快捷方式: {0}" -f $lnkPath)

$studioPy = Join-Path $RootDir 'tools\mod_studio.py'
$studioCtrl = Join-Path $RootDir 'tools\mod_studio_ctrl.ps1'
if ((Test-Path $studioPy) -and (Test-Path $studioCtrl)) {
  $startLnk = Join-Path $DesktopDir '启动 BD2 改图工作台.lnk'
  $sStart = $sh.CreateShortcut($startLnk)
  $sStart.TargetPath       = $exePath
  $sStart.Arguments        = '--mod-studio-start'
  $sStart.WorkingDirectory = $RootDir
  if (Test-Path $icoPath) { $sStart.IconLocation = "$icoPath,0" }
  $sStart.Description      = '一键启动 BD2 MOD 改图工作台 (127.0.0.1:8199) 并打开浏览器'
  $sStart.WindowStyle      = 1
  $sStart.Save()
  Write-Host ("已创建桌面快捷方式: {0}" -f $startLnk)

  $stopLnk = Join-Path $DesktopDir '停止 BD2 改图工作台.lnk'
  $sStop = $sh.CreateShortcut($stopLnk)
  $sStop.TargetPath       = $exePath
  $sStop.Arguments        = '--mod-studio-stop'
  $sStop.WorkingDirectory = $RootDir
  $sStop.IconLocation     = "$env:SystemRoot\System32\shell32.dll,27"
  $sStop.Description      = '一键停止 BD2 MOD 改图工作台 (8199) 与 ComfyUI (8188) 以释放内存'
  $sStop.WindowStyle      = 1
  $sStop.Save()
  Write-Host ("已创建桌面快捷方式: {0}" -f $stopLnk)
}
