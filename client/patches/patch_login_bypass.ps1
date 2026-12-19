# patch_login_bypass.ps1
# 目的：修 `Recv(RPE_REQUEST_MISSING_PARAM) : LoginUser`（-8）。
#
# 根因（IL 定位）：
#   BDNetwork.NetworkManager/<async>MoveNext 里，请求加密前的 try 只包住
#     requestData = AESEncrypt256(requestData, key)
#   一旦它抛异常，catch 统一报 -8（RPE_REQUEST_MISSING_PARAM）。
#   LoginUser/JoinUser 依赖 `_encryptFixPacketList` 把 key 设成固定密钥；
#   只要 key 走到空字符串，`SymmetricAlgorithm.set_Key(byte[0])` 必然抛
#   CryptographicException → 被 catch 成 -8，请求根本发不出去。
#
# 补丁（幂等）：
#   在 NetworkManager::AESEncrypt256 开头加两段保护：
#     1) data 为 null -> 当作空串
#     2) key 为 null/空 -> 退回固定密钥 abcdefghijkrstuv024680wxyzlmnopq
#   这样 LoginUser/JoinUser 永远用固定密钥（服务端也是固定密钥），
#   其它请求 key 非空，行为不变。
#
# 用法：pwsh -File tools\patch_login_bypass.ps1
# 还原：pwsh -File tools\restore_game.ps1（本脚本会自动留 .bak-login 备份）

param(
    [string]$Dll = 'D:\Neowiz\Browndust2\BrownDust2_10000002\BrownDust II_Data\Managed\Assembly-CSharp.dll',
    [string]$Dnlib = 'D:\BD2SelfHost\tools\bin\dnlib\lib\net6.0\dnlib.dll'
)

$ErrorActionPreference = 'Stop'
$fixedKey = 'abcdefghijkrstuv024680wxyzlmnopq'

if (-not (Test-Path $Dll)) { throw "找不到 DLL: $Dll" }
if (-not (Test-Path $Dnlib)) { throw "找不到 dnlib: $Dnlib" }

$before = (Get-FileHash $Dll -Algorithm SHA256).Hash
Write-Host "DLL: $Dll"
Write-Host "原哈希: $($before.Substring(0,8))"

if (-not ([System.Management.Automation.PSTypeName]'dnlib.DotNet.ModuleDefMD').Type) {
    [void][System.Reflection.Assembly]::Load([System.IO.File]::ReadAllBytes($Dnlib))
}
$mod = [dnlib.DotNet.ModuleDefMD]::Load($Dll)
$nm = $mod.GetTypes() | Where-Object { $_.FullName -eq 'BDNetwork.NetworkManager' }
if (-not $nm) { throw "找不到 BDNetwork.NetworkManager" }

$m = $nm.Methods | Where-Object { $_.Name -eq 'AESEncrypt256' }
if (-not $m) { throw "找不到 NetworkManager::AESEncrypt256" }
if (-not $m.HasBody) { throw "AESEncrypt256 没有方法体（可能被裁剪）" }

$already = $false
foreach ($ins in $m.Body.Instructions) {
    if ($ins.OpCode.Code.ToString() -eq 'Ldstr' -and $ins.Operand -eq $fixedKey) { $already = $true; break }
}
if ($already) {
    Write-Host "已打过补丁（AESEncrypt256 里已含固定密钥），跳过写入。"
    exit 0
}

# String.IsNullOrEmpty 的 MemberRef（复用模块里已有的引用）
$isNull = $null
foreach ($r in $mod.GetMemberRefs()) {
    if ($r.Name -eq 'IsNullOrEmpty' -and $r.DeclaringType -and $r.DeclaringType.Name -eq 'String') {
        $isNull = $r; break
    }
}
if (-not $isNull) { throw "找不到 System.String::IsNullOrEmpty 引用" }

$I = [dnlib.DotNet.Emit.Instruction]
$O = [dnlib.DotNet.Emit.OpCodes]

$lblData = $I::Create($O::Nop)
$lblKey = $I::Create($O::Nop)

# data == null -> ""
$guardData = @(
    $I::Create($O::Ldarg_1),
    $I::Create($O::Brtrue_S, $lblData),
    $I::Create($O::Ldstr, ''),
    $I::Create($O::Starg, $m.Parameters[1]),
    $lblData
)
# key 为空 -> 固定密钥
$guardKey = @(
    $I::Create($O::Ldarg_2),
    $I::Create($O::Call, $isNull),
    $I::Create($O::Brfalse_S, $lblKey),
    $I::Create($O::Ldstr, $fixedKey),
    $I::Create($O::Starg, $m.Parameters[2]),
    $lblKey
)

$all = @($guardData + $guardKey)
for ($i = $all.Count - 1; $i -ge 0; $i--) {
    $m.Body.Instructions.Insert(0, $all[$i])
}
$m.Body.OptimizeMacros()

# 留备份（只留一份）
$bak = "$Dll.bak-login"
if (-not (Test-Path $bak)) { Copy-Item $Dll $bak -Force; Write-Host "备份: $bak" }

$tmp = Join-Path (Split-Path $Dll) 'Assembly-CSharp.login.dll'
if (Test-Path $tmp) { Remove-Item $tmp -Force }
$mod.Write($tmp)
$mod.Dispose()
Move-Item $tmp $Dll -Force

$after = (Get-FileHash $Dll -Algorithm SHA256).Hash
Write-Host "新哈希: $($after.Substring(0,8))"
Write-Host "补丁完成：AESEncrypt256 在 key 为空时回退固定密钥（修 -8）"
