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
  [string]$GameDir = '',
  [switch]$DryRun
)
$ErrorActionPreference = 'Stop'

. (Join-Path $PSScriptRoot 'env_config.ps1')
$Root    = Get-BD2Root
$GameDir = Get-BD2GameDir -Explicit $GameDir
$src     = Join-Path $Root 'client\plugins'
$dst     = Join-Path $GameDir 'BepInEx\plugins'
$off     = Join-Path $Root "backups\plugins-off\$Mode-$(Get-Date -Format 'yyyyMMdd-HHmmss')"

# 每个模式允许存在的插件
$sets = @{
  private  = @('BD2CefFix', 'BD2HostRewrite', 'BD2Trace', 'BD2CacheRedirect', 'BD2UiBridge', 'BD2AuthBridge', 'BD2ModLoader')
  official = @('BD2Trace')
}
$want = $sets[$Mode]

if (-not (Test-Path $dst)) {
  $bepRoot = Split-Path -Parent $dst
  if (Test-Path $bepRoot) {
    New-Item -ItemType Directory -Force -Path $dst | Out-Null
  } elseif ($Mode -eq 'official') {
    Write-Host '=== 模式: official（游戏目录尚未安装 BepInEx，当前为纯净官服客户端，跳过插件部署）==='
    exit 0
  } else {
    throw "BepInEx 插件目录不存在: $dst（先用 client\apply_private.ps1 安装 BepInEx）"
  }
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
  $same = (Test-Path $dllDst) -and ((Get-BD2FileSha256 -Path $dllDst) -eq (Get-BD2FileSha256 -Path $dllSrc))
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

# ---------- 2.5) 确保自建服 CacheRedirect 与 ModLoader 指向当前根目录 ----------
if (($Mode -eq 'private') -and (-not $DryRun)) {
  $cfgDir = Join-Path $GameDir 'BepInEx\config'
  $cfgFile = Join-Path $cfgDir 'bd2.cacheredirect.cfg'
  $cacheTarget = Join-Path $Root 'client\state\private\BundleCache'
  if (-not (Test-Path $cfgDir)) { New-Item -ItemType Directory -Force -Path $cfgDir | Out-Null }

  # 确保 BepInEx.cfg 的 HideManagerGameObject = true，防止 Unity 切换场景时销毁 BepInEx_Manager 导致 ModLoader 热键与监听失效
  $bepCfgFile = Join-Path $cfgDir 'BepInEx.cfg'
  $utf8NoBomBep = New-Object System.Text.UTF8Encoding($false)
  if (-not (Test-Path -LiteralPath $bepCfgFile)) {
    [System.IO.File]::WriteAllText($bepCfgFile, "[Chainloader]`r`nHideManagerGameObject = true`r`n", $utf8NoBomBep)
    Write-Host '  ~ BepInEx.cfg: HideManagerGameObject = true'
  } else {
    $bLines = New-Object System.Collections.Generic.List[string]
    foreach ($bl in @(Get-Content -LiteralPath $bepCfgFile -Encoding UTF8)) {
      $bLines.Add([string]$bl)
    }
    $foundHideKey = $false
    $chainIdx = -1
    $bUpdated = $false
    for ($i = 0; $i -lt $bLines.Count; $i++) {
      if ($bLines[$i] -match '^\s*\[Chainloader\]\s*$') {
        $chainIdx = $i
      }
      if ($bLines[$i] -match '^\s*HideManagerGameObject\s*=') {
        $foundHideKey = $true
        if ($bLines[$i] -notmatch '^\s*HideManagerGameObject\s*=\s*true\s*$') {
          $bLines[$i] = 'HideManagerGameObject = true'
          $bUpdated = $true
        }
      }
    }
    if (-not $foundHideKey) {
      if ($chainIdx -ge 0) {
        $bLines.Insert($chainIdx + 1, 'HideManagerGameObject = true')
      } else {
        if ($bLines.Count -gt 0 -and $bLines[$bLines.Count - 1] -ne '') { $bLines.Add('') }
        $bLines.Add('[Chainloader]')
        $bLines.Add('HideManagerGameObject = true')
      }
      $bUpdated = $true
    }
    if ($bUpdated) {
      [System.IO.File]::WriteAllText($bepCfgFile, ($bLines -join "`r`n") + "`r`n", $utf8NoBomBep)
      Write-Host '  ~ BepInEx.cfg: HideManagerGameObject = true'
    }
  }
  if (-not (Test-Path $cfgFile)) {
    $cfgText = "[General]`r`nEnabled = true`r`nCacheDir = $cacheTarget`r`n"
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($cfgFile, $cfgText, $utf8NoBom)
  } else {
    $lines = @(Get-Content $cfgFile -Encoding UTF8)
    $updated = $false
    for ($i = 0; $i -lt $lines.Count; $i++) {
      if ($lines[$i] -match '^\s*CacheDir\s*=') {
        $lines[$i] = "CacheDir = $cacheTarget"
        $updated = $true
      }
    }
    if ($updated) {
      $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
      [System.IO.File]::WriteAllText($cfgFile, ($lines -join "`r`n") + "`r`n", $utf8NoBom)
    }
  }

  $modCfgFile = Join-Path $cfgDir 'bd2.modloader.cfg'
  $modsTarget = Join-Path $Root 'mods'
  if (-not (Test-Path $modsTarget)) { New-Item -ItemType Directory -Force -Path $modsTarget | Out-Null }
  if (-not (Test-Path $modCfgFile)) {
    $modCfgText = "[General]`r`nEnabled = true`r`nModsDir = $modsTarget`r`n"
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($modCfgFile, $modCfgText, $utf8NoBom)
  } else {
    $mLines = @(Get-Content $modCfgFile -Encoding UTF8)
    $mUpdated = $false
    for ($i = 0; $i -lt $mLines.Count; $i++) {
      if ($mLines[$i] -match '^\s*ModsDir\s*=') {
        $mLines[$i] = "ModsDir = $modsTarget"
        $mUpdated = $true
      }
    }
    if ($mUpdated) {
      $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
      [System.IO.File]::WriteAllText($modCfgFile, ($mLines -join "`r`n") + "`r`n", $utf8NoBom)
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
