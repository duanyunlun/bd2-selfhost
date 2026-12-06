# 在桌面创建两个启动快捷方式（官服 / 自建服）
#
#   pwsh client\create_shortcuts.ps1
#
# 快捷方式做的事：先切好客户端状态（DLL + 插件 + 存档隔离 + 服务端），再启动游戏。
# 这样"我到底启动的是哪个版本"由快捷方式决定，不会手动搞错。
param(
  [string]$DesktopDir = [Environment]::GetFolderPath('Desktop')
)
$ErrorActionPreference = 'Stop'
$Root = 'D:\BD2SelfHost'

$pwshExe = (Get-Command pwsh -ErrorAction Stop).Source
$assets  = Join-Path $Root 'client\assets'

$defs = @(
  [pscustomobject]@{ Mode = 'official'; Name = '棕色尘埃2 官服';   Icon = Join-Path $assets 'official.ico'
                     Desc = '启动官服：原版 DLL（1F4C8DDE）+ 仅 BD2Trace 抓包' }
  [pscustomobject]@{ Mode = 'private';  Name = '棕色尘埃2 自建服'; Icon = Join-Path $assets 'private.ico'
                     Desc = '启动自建服：补丁 DLL（98209821）+ 本地服务端 443' }
)

$sh = New-Object -ComObject WScript.Shell
foreach ($d in $defs) {
  if (-not (Test-Path $d.Icon)) { throw "缺少图标: $($d.Icon)（先跑 client\make_icons.ps1）" }
  $lnkPath = Join-Path $DesktopDir ($d.Name + '.lnk')

  $s = $sh.CreateShortcut($lnkPath)
  $s.TargetPath       = $pwshExe
  $s.Arguments        = "-NoProfile -ExecutionPolicy Bypass -File `"$Root\client\launch.ps1`" -Mode $($d.Mode)"
  $s.WorkingDirectory = $Root
  $s.IconLocation     = "$($d.Icon),0"
  $s.Description      = $d.Desc
  $s.WindowStyle      = 1
  $s.Save()

  # 回读校验
  $v = $sh.CreateShortcut($lnkPath)
  Write-Host ("  {0}" -f $lnkPath)
  Write-Host ("     -Mode {0}  ->  {1}" -f $d.Mode, $v.Arguments)
}
Write-Host ''
Write-Host '桌面快捷方式已就绪。'
