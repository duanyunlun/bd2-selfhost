# 重置玩家状态（谨慎：会清空当前存档进度）
#
#   pwsh tools\reset_state.ps1              # 先自动备份，再清空
#   pwsh tools\reset_state.ps1 -DryRun      # 只看会做什么
#   pwsh tools\reset_state.ps1 -List        # 列出已有备份
#   pwsh tools\reset_state.ps1 -Restore <名字>   # 从备份恢复
#
# 存档现状：state\bd2.sqlite3（WAL 模式）。旧的 player.json 已废弃，本脚本不再碰它。
#
# 安全设计：
#   1) 任何破坏性操作前，强制先跑 tools\state_backup.py backup；
#   2) 备份用 SQLite backup API（会合并 WAL），不是裸拷文件；
#   3) 备份校验不通过就中止。
param(
  [switch]$DryRun,
  [switch]$List,
  [string]$Restore
)
$ErrorActionPreference = 'Stop'
$server = Split-Path -Parent $PSScriptRoot
$py = 'python'
$cand = Join-Path $env:USERPROFILE '.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe'
if (Test-Path $cand) { $py = $cand }
$bk = Join-Path $server 'tools\state_backup.py'

if (-not (Test-Path $bk)) { throw "缺少备份工具: $bk" }

if ($List) {
  & $py $bk list
  return
}

if ($Restore) {
  Write-Host "=== 恢复存档: $Restore ==="
  $listen = Get-NetTCPConnection -State Listen -LocalPort 443 -ErrorAction SilentlyContinue
  if ($listen) {
    Write-Host "  停止占用 443 的服务端 PID=$($listen[0].OwningProcess)"
    if (-not $DryRun) { Stop-Process -Id $listen[0].OwningProcess -Force -ErrorAction SilentlyContinue; Start-Sleep 2 }
  }
  if ($DryRun) { Write-Host '  [DryRun] 将执行 state_backup.py restore'; return }
  & $py $bk restore $Restore
  return
}

Write-Host '=== 1) 停服务端（避免内存状态盖回去）==='
foreach ($port in 443, 8899) {
  $l = Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue
  if ($l) {
    Write-Host "  停止端口 $port 的进程 PID=$($l[0].OwningProcess)"
    if (-not $DryRun) { Stop-Process -Id $l[0].OwningProcess -Force -ErrorAction SilentlyContinue }
  }
}
if (-not $DryRun) { Start-Sleep -Milliseconds 800 }

Write-Host '=== 2) 清空前强制备份 ==='
if ($DryRun) {
  Write-Host '  [DryRun] 将执行 state_backup.py backup --tag before-reset'
} else {
  & $py $bk backup --tag before-reset
  if ($LASTEXITCODE -ne 0) { throw '备份失败，已中止（未清空存档）' }
  & $py $bk verify
  if ($LASTEXITCODE -ne 0) { throw '备份校验失败，已中止（未清空存档）' }
}

Write-Host '=== 3) 清空存档 ==='
$db = Join-Path $server 'state\bd2.sqlite3'
if ($DryRun) {
  Write-Host "  [DryRun] 将删除 $db 及其 -wal/-shm"
  return
}
foreach ($f in @($db, "$db-wal", "$db-shm")) {
  if (Test-Path $f) { Remove-Item $f -Force; Write-Host "  已删除 $(Split-Path $f -Leaf)" }
}

Write-Host ''
Write-Host '存档已清空。下次启动服务端会按模板重新播种（新号）。'
Write-Host '要回到清空前：pwsh tools\reset_state.ps1 -List  ->  pwsh tools\reset_state.ps1 -Restore <名字>'
