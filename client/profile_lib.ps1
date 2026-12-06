# 官服/自建服 状态隔离的公共实现
# 被 client\switch_official.ps1 / switch_private.ps1 点引入（. 调用）
#
# 隔离边界：
#   PlayerPrefs   HKCU\Software\Gamfs\BrownDust II
#                 └ 快照隔离：切走时导出到 client\profiles\<模式>\playerprefs.reg，
#                   切回时「先删键再导入」，避免 reg import 的合并语义串档。
#   LocalLow 数据 %USERPROFILE%\AppData\LocalLow\Gamfs\BrownDust II
#                 └ 物理隔离：这个路径是 junction，按模式指向 client\state\<模式>。
#                   自建服的缓存/日志/Neo 会话全写在自己的目录，官服目录一个字节都不碰。
#   游戏 DLL      唯一的破坏性修改，由 restore_original.ps1 / apply_private.ps1 负责。

$Root      = 'D:\BD2SelfHost'
$GameDir   = 'D:\Neowiz\Browndust2\BrownDust2_10000002'
$LlGame    = Join-Path $env:USERPROFILE 'AppData\LocalLow\Gamfs\BrownDust II'
$RegPath   = 'HKCU\Software\Gamfs\BrownDust II'
$Profiles  = Join-Path $Root 'client\profiles'
$StateRoot = Join-Path $Root 'client\state'

# 哈希基准从 manifest.json 读，避免脚本里写死导致补丁链一改就漂移
$Manifest     = Get-Content (Join-Path $Root 'client\manifest.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$OfficialHash = (($Manifest.files | Where-Object { $_.path -like '*Assembly-CSharp.dll' }).sha256).Substring(0, 8).ToUpper()
$PatchedHash  = ([string]$Manifest.current_patched).ToUpper()

function Stop-Game {
  $p = @(Get-Process -Name 'BrownDust*' -ErrorAction SilentlyContinue)
  if ($p.Count -eq 0) { return }
  Write-Host ("  停止游戏 PID={0}（先正常关闭，让 PlayerPrefs 落盘）" -f ($p.Id -join ','))
  $p | ForEach-Object { try { [void]$_.CloseMainWindow() } catch { } }
  foreach ($x in $p) { try { [void]$x.WaitForExit(8000) } catch { } }
  $alive = @(Get-Process -Name 'BrownDust*' -ErrorAction SilentlyContinue)
  if ($alive.Count -gt 0) {
    Write-Host '  正常关闭没退出，强制结束'
    $alive | ForEach-Object { try { $_.Kill() } catch { } }
    foreach ($x in $alive) { try { [void]$x.WaitForExit(15000) } catch { } }
  }
  if (@(Get-Process -Name 'BrownDust*' -ErrorAction SilentlyContinue).Count -gt 0) {
    throw '游戏进程无法结束，DLL 会被占用'
  }
}

# 当前实际是哪个模式：优先看 DLL 哈希（不会被陈旧的 mode.txt 骗），哈希不认识再退回 mode.txt
function Get-CurrentMode {
  $dll = Join-Path $GameDir 'BrownDust II_Data\Managed\Assembly-CSharp.dll'
  if (Test-Path $dll) {
    $h = (Get-FileHash $dll -Algorithm SHA256).Hash.Substring(0, 8).ToUpper()
    if ($h -eq $OfficialHash) { return 'official' }
    if ($h -eq $PatchedHash) { return 'private' }
  }
  $m = Join-Path $Profiles 'mode.txt'
  if (Test-Path $m) { $s = (Get-Content $m -Raw).Trim(); if ($s) { return $s } }
  return 'unknown'
}

function Get-StateTarget([string]$mode) { Join-Path $StateRoot $mode }

# 把 LocalLow 数据目录切到指定模式（junction 重新指向）
function Set-StateDir([string]$mode) {
  $target = Get-StateTarget $mode
  if (-not (Test-Path $target)) {
    New-Item -ItemType Directory -Force -Path $target | Out-Null
    Write-Host "  新建数据目录 $target（空档，游戏会自己生成）"
  }
  $item = Get-Item -LiteralPath $LlGame -Force -ErrorAction SilentlyContinue
  if ($item) {
    if ($item.LinkType -ne 'Junction') {
      throw "LocalLow 数据目录还不是 junction，先跑一次 client\migrate_state.ps1"
    }
    $cur = @($item.Target)[0]
    if ($cur -and ($cur.TrimEnd('\') -ieq $target.TrimEnd('\'))) {
      Write-Host ("  数据目录已指向 {0}" -f $mode)
      return
    }
    Write-Host ("  数据目录: {0} -> {1}" -f $cur, $target)
    & cmd.exe /c rmdir "$LlGame" | Out-Null
  }
  New-Item -ItemType Junction -Path $LlGame -Target $target | Out-Null
  Write-Host ("  数据目录已切换到 {0}" -f $mode)
}

function Save-Profile([string]$mode) {
  $dir = Join-Path $Profiles $mode
  New-Item -ItemType Directory -Force -Path $dir | Out-Null
  & reg.exe export $RegPath (Join-Path $dir 'playerprefs.reg') /y 2>&1 | Out-Null
  if ($LASTEXITCODE -ne 0) { throw "导出 PlayerPrefs 失败: $mode" }
  Write-Host ("  已保存 {0} 的 PlayerPrefs -> {1}" -f $mode, $dir)
}

function Restore-Profile([string]$mode) {
  $reg = Join-Path (Join-Path $Profiles $mode) 'playerprefs.reg'
  if (-not (Test-Path $reg)) {
    Write-Host ("  [!] {0} 没有 PlayerPrefs 快照，保持当前设置" -f $mode)
    return
  }
  $tmp = Join-Path $env:TEMP ('bd2-prefs-before-' + [guid]::NewGuid().ToString('n') + '.reg')
  & reg.exe export $RegPath $tmp /y 2>&1 | Out-Null
  & reg.exe delete $RegPath /f 2>&1 | Out-Null
  & reg.exe import $reg 2>&1 | Out-Null
  if ($LASTEXITCODE -ne 0 -and (Test-Path $tmp)) {
    & reg.exe import $tmp 2>&1 | Out-Null
    Write-Host '  [!] 导入失败，已回滚到导入前'
  } else {
    Write-Host ("  已恢复 {0} 的 PlayerPrefs（先清空再导入）" -f $mode)
  }
  Remove-Item $tmp -Force -ErrorAction SilentlyContinue
}
