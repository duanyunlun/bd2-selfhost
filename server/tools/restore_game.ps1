# 一键还原游戏目录（只碰被授权的 5 个文件）
#
# 用法：
#   pwsh tools\restore_game.ps1                 # 从 BD2_original_managed 还原
#   pwsh tools\restore_game.ps1 -FromBackup     # 从最近一次 BD2_gamedir_backup_* 还原
#   pwsh tools\restore_game.ps1 -VerifyOnly     # 只校验游戏目录是否与原始一致
param(
    [string]$GameRoot = "D:\Neowiz\Browndust2\BrownDust2_10000002",
    [string]$Original = "D:\Neowiz\BD2_original_managed",
    [switch]$FromBackup,
    [switch]$VerifyOnly
)

$ErrorActionPreference = "Stop"

$managedRel = "BrownDust II_Data\Managed"
$targets = @(
    @{ Name = "Assembly-CSharp.dll";                         Dir = $managedRel },
    @{ Name = "Neo.Unity.Neon.dll";                          Dir = $managedRel },
    @{ Name = "Neo.Unity.Neon.Auth.Firebase.Apple.dll";      Dir = $managedRel },
    @{ Name = "Neo.Unity.Neon.Auth.Firebase.Google.dll";     Dir = $managedRel },
    @{ Name = "launcher.settings";                           Dir = "."          }
)

function Resolve-Src {
    param([string]$Root, [string]$Dir, [string]$Name)
    $a = Join-Path (Join-Path $Root $Dir) $Name
    if (Test-Path $a) { return $a }
    $b = Join-Path $Root $Name          # 原始备份是扁平结构
    if (Test-Path $b) { return $b }
    $c = Join-Path (Join-Path $Root "Managed") $Name   # 时间戳备份是 Managed\ 结构
    if (Test-Path $c) { return $c }
    return $null
}

function Get-ExpectedHashes {
    param([string]$Root)
    $map = @{}
    foreach ($t in $targets) {
        $p = Resolve-Src -Root $Root -Dir $t.Dir -Name $t.Name
        if ($p) { $map[$t.Name] = (Get-FileHash $p -Algorithm SHA256).Hash }
    }
    return $map
}

# 选源目录
$source = $Original
if ($FromBackup) {
    $source = Get-ChildItem "D:\Neowiz" -Directory -Filter "BD2_gamedir_backup_*" |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1 -ExpandProperty FullName
    if (-not $source) { throw "找不到 BD2_gamedir_backup_* 备份目录" }
}
if (-not (Test-Path (Join-Path $source "Assembly-CSharp.dll")) -and
    -not (Test-Path (Join-Path $source "Managed\Assembly-CSharp.dll"))) {
    throw "源目录缺少 Assembly-CSharp.dll：$source"
}

$expected = Get-ExpectedHashes -Root $source
Write-Host "源目录：$source"

# 停游戏进程（只在真正写入前做；-VerifyOnly 不动进程）
if (-not $VerifyOnly) {
    $procs = Get-Process -Name "BrownDust II","UnityCrashHandler64" -ErrorAction SilentlyContinue
    if ($procs) {
        Write-Host "发现游戏进程，先结束：$($procs.Id -join ',')"
        $procs | Stop-Process -Force
        Start-Sleep -Seconds 2
    }
}

$bad = 0
foreach ($t in $targets) {
    $dst = Join-Path (Join-Path $GameRoot $t.Dir) $t.Name
    $dir = Split-Path $dst -Parent
    if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }

    if (-not $VerifyOnly) {
        if (Test-Path $dst) { Set-ItemProperty -Path $dst -Name IsReadOnly -Value $false -ErrorAction SilentlyContinue }
        Copy-Item -Force (Resolve-Src -Root $source -Dir $t.Dir -Name $t.Name) $dst
        Set-ItemProperty -Path $dst -Name IsReadOnly -Value $false -ErrorAction SilentlyContinue
    }

    $h = if (Test-Path $dst) { (Get-FileHash $dst -Algorithm SHA256).Hash } else { "" }
    $want = $expected[$t.Name]
    if ($h -eq $want) {
        Write-Host ("  OK   {0,-45} {1}" -f $t.Name, $h.Substring(0, 16))
    } else {
        $bad++
        Write-Host ("  FAIL {0,-45} got={1} want={2}" -f $t.Name, $h, $want)
    }
}

if ($bad -eq 0) {
    Write-Host "`n全部 5 个文件与源一致（$($targets.Count)/$($targets.Count)）"
    exit 0
} else {
    Write-Host "`n有 $bad 个文件不一致"
    exit 1
}
