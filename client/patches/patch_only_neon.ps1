# 只打 [4b]：跳过 Neon 平台登录，IntroUI 直接 SendMaintenanceInfo(true)
#
#   pwsh tools\patch_only_neon.ps1            # 打补丁（从 BD2_original_managed 读原始 DLL）
#   pwsh tools\patch_only_neon.ps1 -Restore   # 还原
#   pwsh tools\patch_only_neon.ps1 -Verify    # 只校验当前 DLL 是否原始态
#
# 只改 1 个文件：BrownDust II_Data\Managed\Assembly-CSharp.dll
# 其余 4 个文件一律不动（Neon DLL 都不需要改）。
param(
    [string]$GameDir = "D:\Neowiz\Browndust2\BrownDust2_10000002",
    [string]$Original = "",
    [string]$Dnlib = "",
    [switch]$Restore,
    [switch]$Verify
)
$ErrorActionPreference = "Stop"

$_repoRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
if (-not $Original) { $Original = Join-Path $_repoRoot "backups\original-managed\Assembly-CSharp.dll" }
if (-not $Dnlib) {
    $Dnlib = Join-Path $_repoRoot "tools\bin\dnlib\lib\net45\dnlib.dll"
    if (-not (Test-Path $Dnlib)) { $Dnlib = Join-Path $_repoRoot "tools\bin\dnlib\lib\net6.0\dnlib.dll" }
}
$dll = Join-Path $GameDir "BrownDust II_Data\Managed\Assembly-CSharp.dll"
$dnlib = $Dnlib

if (-not (Test-Path $Original)) { throw "找不到原始 DLL: $Original" }
if (-not (Test-Path $dnlib)) { throw "找不到 dnlib: $dnlib" }
$origHash = (Get-FileHash $Original -Algorithm SHA256).Hash

if ($Verify) {
    $h = (Get-FileHash $dll -Algorithm SHA256).Hash
    if ($h -eq $origHash) { Write-Host "当前是原始态: $h"; exit 0 }
    Write-Host "当前已打补丁: $h （原始 $origHash）"; exit 1
}

$running = Get-Process -Name "BrownDust II" -ErrorAction SilentlyContinue
if ($running) { throw "游戏正在运行（PID $($running.Id)），请先关闭" }

if ($Restore) {
    if (Test-Path $dll) { Set-ItemProperty $dll -Name IsReadOnly -Value $false -ErrorAction SilentlyContinue }
    Copy-Item $Original $dll -Force
    Set-ItemProperty $dll -Name IsReadOnly -Value $false -ErrorAction SilentlyContinue
    $h = (Get-FileHash $dll -Algorithm SHA256).Hash
    Write-Host "已还原 Assembly-CSharp.dll: $h"
    if ($h -eq $origHash) { Write-Host "校验 OK（与原始一致）" } else { Write-Host "校验失败!"; exit 1 }
    exit 0
}

if (-not ([System.Management.Automation.PSTypeName]'dnlib.DotNet.ModuleDefMD').Type) {
    [void][System.Reflection.Assembly]::Load([System.IO.File]::ReadAllBytes($dnlib))
}
$asm = [dnlib.DotNet.ModuleDefMD]::Load($Original)
$OP = [dnlib.DotNet.Emit.OpCodes]

# ---- 找 IntroUI 的"平台登录门"：参数 1 个、返回 void、同时调用 SendMaintenanceInfo 与 StartCoroutine
$intro = $null
foreach ($ty in $asm.GetTypes()) { if ($ty.Name -eq "IntroUI") { $intro = $ty; break } }
if (-not $intro) { throw "找不到 IntroUI" }

$sendMaint = $null
foreach ($md in $intro.Methods) {
    if ($md.Name -eq "SendMaintenanceInfo" -and $md.HasBody) { $sendMaint = $md; break }
}
if (-not $sendMaint) { throw "找不到 IntroUI.SendMaintenanceInfo" }

$gate = $null
foreach ($md in $intro.Methods) {
    if (-not $md.HasBody) { continue }
    if ($md.ReturnType.FullName -ne "System.Void" -or $md.Parameters.Count -ne 1) { continue }
    $hasSend = $false; $hasCo = $false
    foreach ($ins in $md.Body.Instructions) {
        $op = $ins.Operand
        if ($op -is [dnlib.DotNet.IMethod]) {
            if ($op.Name -eq "SendMaintenanceInfo") { $hasSend = $true }
            if ($op.Name -eq "StartCoroutine") { $hasCo = $true }
        }
    }
    if ($hasSend -and $hasCo) { $gate = $md; break }
}
if (-not $gate) { throw "找不到平台登录门方法（IntroUI 结构可能变了）" }

Write-Host ("目标方法: IntroUI::{0}({1})" -f $gate.Name, ($gate.Parameters | ForEach-Object { $_.Type.TypeName }))

# ---- 重写方法体：SendMaintenanceInfo(true); return;
$gate.Body.ExceptionHandlers.Clear()
$gate.Body.Instructions.Clear()
$gate.Body.Variables.Clear()
[void]$gate.Body.Instructions.Add([dnlib.DotNet.Emit.Instruction]::Create([dnlib.DotNet.Emit.OpCodes]::Ldarg_0))
[void]$gate.Body.Instructions.Add([dnlib.DotNet.Emit.Instruction]::Create([dnlib.DotNet.Emit.OpCodes]::Ldc_I4, [int]1))
[void]$gate.Body.Instructions.Add([dnlib.DotNet.Emit.Instruction]::Create([dnlib.DotNet.Emit.OpCodes]::Call, $sendMaint))
[void]$gate.Body.Instructions.Add([dnlib.DotNet.Emit.Instruction]::Create([dnlib.DotNet.Emit.OpCodes]::Ret))

$tmp = "$dll.patched.tmp"
if (Test-Path $tmp) { Remove-Item $tmp -Force }
$asm.Write($tmp)
$asm.Dispose()

if (Test-Path $dll) { Set-ItemProperty $dll -Name IsReadOnly -Value $false -ErrorAction SilentlyContinue }
Move-Item -Force $tmp $dll
Set-ItemProperty $dll -Name IsReadOnly -Value $false -ErrorAction SilentlyContinue

$newHash = (Get-FileHash $dll -Algorithm SHA256).Hash
Write-Host ""
Write-Host "原始: $origHash"
Write-Host "补丁: $newHash"
Write-Host "已写入 $dll"
