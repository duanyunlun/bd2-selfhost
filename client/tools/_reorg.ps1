$ErrorActionPreference = 'Continue'
$Root = 'D:\BD2SelfHost'
$Eval = 'D:\Neowiz\BD2离线化评估'

function Say($m) { Write-Host $m }

# ---------- 0. 停进程 ----------
Say '=== 0) 停止游戏与服务端 ==='
Get-Process -Name 'BrownDust*' -ErrorAction SilentlyContinue | ForEach-Object { $_.Kill(); Say "  游戏 PID=$($_.Id) 结束" }
Get-NetTCPConnection -State Listen -LocalPort 443 -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue; Say "  停 443 PID=$($_.OwningProcess)" }
Start-Sleep -Seconds 4

# ---------- 1. 建目录 ----------
Say '=== 1) 建立新根目录结构 ==='
$dirs = @(
  "$Root", "$Root\server", "$Root\client\patches", "$Root\client\plugins", "$Root\client\scratch",
  "$Root\client\tools", "$Root\client\env", "$Root\docs", "$Root\data\fixtures", "$Root\data\protocol",
  "$Root\analysis", "$Root\decompiled", "$Root\legacy", "$Root\cdn", "$Root\backups", "$Root\tools\bin", "$Root\_trash"
)
foreach ($d in $dirs) { if (-not (Test-Path $d)) { New-Item -ItemType Directory -Force -Path $d | Out-Null } }
Say ("  已建: {0} 个目录" -f $dirs.Count)

# ---------- 2. 移动 ----------
function Move-ItemSafe($src, $dst) {
  if (-not (Test-Path $src)) { Say "  -- 跳过（不存在）: $src"; return $false }
  $parent = Split-Path $dst -Parent
  if (-not (Test-Path $parent)) { New-Item -ItemType Directory -Force -Path $parent | Out-Null }
  if (Test-Path $dst) {
    Say "  !! 目标已存在，跳过: $dst"
    return $false
  }
  try {
    Move-Item -LiteralPath $src -Destination $dst -Force -ErrorAction Stop
    Say "  OK  $src  ->  $dst"
    return $true
  } catch {
    Say "  !! 失败: $src -> $dst  ($($_.Exception.Message))"
    return $false
  }
}

Say '=== 2) 搬运（同盘 rename，瞬间完成）==='
# 服务端代码（保留 .git 历史：先整体搬，再把 .git 备份出来）
Move-ItemSafe "$Eval\server2"                    "$Root\server"                | Out-Null
if (Test-Path "$Root\server\.git") {
  if (-not (Test-Path "$Root\backups\server2-git-history")) {
    Move-Item "$Root\server\.git" "$Root\backups\server2-git-history" -Force -ErrorAction SilentlyContinue
    Say '  服务端旧 git 历史已备份到 backups\server2-git-history'
  }
}

Move-ItemSafe "$Eval\analysis"                   "$Root\analysis"              | Out-Null
Move-ItemSafe "$Eval\fixtures"                   "$Root\data\fixtures"         | Out-Null
Move-ItemSafe "$Eval\decompiled"                 "$Root\decompiled"            | Out-Null
Move-ItemSafe "$Eval\offline"                    "$Root\legacy\offline"        | Out-Null
Move-ItemSafe "$Eval\webfix"                     "$Root\legacy\webfix"         | Out-Null
Move-ItemSafe "$Eval\server"                     "$Root\legacy\server-v1"      | Out-Null
Move-ItemSafe "$Eval\reconstruct"                "$Root\legacy\reconstruct"    | Out-Null
Move-ItemSafe "$Eval\tools"                      "$Root\legacy\tools-eval"     | Out-Null
Move-ItemSafe "$Eval\docs"                       "$Root\docs\eval"             | Out-Null
foreach ($f in '单机模式-交接提示词.md','README.md','协议清单.csv','协议清单.json','资源清单-635bundle.csv') {
  $p = Join-Path $Eval $f
  if (Test-Path $p) {
    $dest = if ($f -like '协议*' -or $f -like '资源清单*') { "$Root\data\protocol\$f" } else { "$Root\docs\$f" }
    Move-ItemSafe $p $dest | Out-Null
  }
}

Move-ItemSafe 'D:\Neowiz\_tools'                 "$Root\tools\bin"             | Out-Null
Move-ItemSafe 'D:\Neowiz\_tmp_bepinex'           "$Root\client\plugins"        | Out-Null
Move-ItemSafe 'D:\Neowiz\_tmp_patch'             "$Root\client\scratch"        | Out-Null
Move-ItemSafe 'D:\Neowiz\BD2_original_managed'   "$Root\backups\original-managed" | Out-Null
Move-ItemSafe 'D:\Neowiz\BD2_gamedir_backup_20261206-095102' "$Root\backups\gamedir-20261206-095102" | Out-Null
Move-ItemSafe 'D:\Neowiz\BD2_bepinex_backup'     "$Root\backups\bepinex"       | Out-Null
Move-ItemSafe 'D:\Neowiz\BD2_account_backup'     "$Root\backups\account"       | Out-Null
Move-ItemSafe 'D:\Neowiz\_trash_community'       "$Root\_trash\community"      | Out-Null
Move-ItemSafe 'D:\Neowiz\BD2offline_cdn'         "$Root\cdn\offline_cdn"       | Out-Null
Move-ItemSafe 'D:\Neowiz\单机启动.cmd'             "$Root\client\tools\单机启动.cmd" | Out-Null
foreach ($f in 'env_proxy_backup.txt','hosts.bak','proxyoverride.bak') {
  Move-ItemSafe "D:\Neowiz\$f" "$Root\client\env\$f" | Out-Null
}
Move-ItemSafe 'D:\BD2CDN'                        "$Root\cdn\official"          | Out-Null
Move-ItemSafe 'D:\BD2Local'                      "$Root\cdn\local-flat"        | Out-Null

# 客户端补丁脚本从 server\tools 提到 client\patches
Say '=== 3) 客户端补丁脚本独立归档 ==='
foreach ($p in 'patch_only_neon.ps1','patch_iap.ps1','patch_token.ps1','patch_sdk_flag.ps1','patch_login_bypass.ps1','make_cert.ps1') {
  $src = Join-Path "$Root\server\tools" $p
  if (Test-Path $src) { Move-ItemSafe $src (Join-Path "$Root\client\patches" $p) | Out-Null }
}

Say '=== 完成 ==='
