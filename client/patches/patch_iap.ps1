param(
  [string]$Dll = 'D:\Neowiz\Browndust2\BrownDust2_10000002\BrownDust II_Data\Managed\Assembly-CSharp.dll',
  [string]$Dnlib = 'D:\BD2SelfHost\tools\bin\dnlib\lib\net45\dnlib.dll'
)
$ErrorActionPreference = 'Stop'
if (-not ([System.Management.Automation.PSTypeName]'dnlib.DotNet.ModuleDefMD').Type) {
  [void][System.Reflection.Assembly]::Load([System.IO.File]::ReadAllBytes($Dnlib))
}

$before = (Get-FileHash $Dll -Algorithm SHA256).Hash.Substring(0,8)
Write-Host "输入: $Dll  ($((Get-Item $Dll).Length) B / $before)"

$mod = [dnlib.DotNet.ModuleDefMD]::Load($Dll)

# ---------- 结构化定位 IAP 管理器（不依赖混淆类名）----------
$t = $null
foreach ($ty in $mod.GetTypes()) {
  if ($null -eq $ty.DeclaringType) { continue }
  $hasGetProd = $false
  $hasRetry = $false
  foreach ($md in $ty.Methods) {
    if (-not $md.HasBody) { continue }
    foreach ($ins in $md.Body.Instructions) {
      if ($ins.Operand -is [string]) {
        if ($ins.Operand -eq 'GetProductAsync Failed. (Initialization)') { $hasGetProd = $true }
        if ($ins.Operand -eq 'RetryUnfinishedPurchase Failed. (Initialization)') { $hasRetry = $true }
      }
    }
  }
  if ($hasGetProd -and $hasRetry) {
    $t = $ty.DeclaringType
    break
  }
}
if (-not $t) { throw '找不到 IAP 管理器类型（未匹配到 GetProductAsync/RetryUnfinishedPurchase 初始化错误日志）' }
Write-Host ("  定位 IAP 管理器: {0}" -f $t.FullName)

function Find-AsyncMethodByString($typeDef, [string]$needle) {
  foreach ($md in $typeDef.Methods) {
    $asmAttr = $null
    foreach ($ca in $md.CustomAttributes) {
      if ($ca.TypeFullName -like '*AsyncStateMachineAttribute') { $asmAttr = $ca; break }
    }
    if (-not $asmAttr -or $asmAttr.ConstructorArguments.Count -eq 0) { continue }
    $smName = [string]$asmAttr.ConstructorArguments[0].Value
    if (-not $smName) { continue }
    $smType = $null
    foreach ($nt in $typeDef.NestedTypes) {
      if ($nt.FullName -eq $smName -or $smName.EndsWith($nt.Name)) { $smType = $nt; break }
    }
    if (-not $smType) { continue }
    foreach ($smM in $smType.Methods) {
      if (-not $smM.HasBody) { continue }
      foreach ($ins in $smM.Body.Instructions) {
        if ($ins.Operand -is [string] -and $ins.Operand -like "*$needle*") {
          return $md
        }
      }
    }
  }
  return $null
}

# ---------- 补丁 A: GetProductAsync -> 立即调用成功回调 ----------
$mA = Find-AsyncMethodByString $t 'PlatformRuler - GetProductAsync'
if (-not $mA) { throw '找不到 GetProductAsync 方法（未匹配到 PlatformRuler - GetProductAsync）' }
if ($mA.MethodSig.Params.Count -lt 4 -or $mA.MethodSig.Params[3].FullName -ne 'System.Action') {
  throw ("GetProductAsync 签名异常: paramCount={0}" -f $mA.MethodSig.Params.Count)
}
Write-Host ("  定位 GetProductAsync: {0}" -f $mA.Name)
$cbA = $mA.MethodSig.Params[3]
$invA = [dnlib.DotNet.MemberRefUser]::new(
  $mod,
  [dnlib.DotNet.UTF8String]::new('Invoke'),
  [dnlib.DotNet.MethodSig]::CreateInstance($mod.CorLibTypes.Void),
  [dnlib.DotNet.ITypeDefOrRef]$cbA.TypeDefOrRef)
$pA = $mA.Parameters[4]
$bA = $mA.Body
$bA.ExceptionHandlers.Clear(); $bA.Variables.Clear(); $bA.InitLocals = $false; $bA.Instructions.Clear()
$retA = [dnlib.DotNet.Emit.Instruction]::Create([dnlib.DotNet.Emit.OpCodes]::Ret)
$bA.Instructions.Add([dnlib.DotNet.Emit.Instruction]::Create([dnlib.DotNet.Emit.OpCodes]::Ldarg, $pA))
$bA.Instructions.Add([dnlib.DotNet.Emit.Instruction]::Create([dnlib.DotNet.Emit.OpCodes]::Brfalse, $retA))
$bA.Instructions.Add([dnlib.DotNet.Emit.Instruction]::Create([dnlib.DotNet.Emit.OpCodes]::Ldarg, $pA))
$bA.Instructions.Add([dnlib.DotNet.Emit.Instruction]::Create([dnlib.DotNet.Emit.OpCodes]::Callvirt, $invA))
$bA.Instructions.Add($retA)
Write-Host '  补丁A OK: GetProductAsync -> 立即 onSuccess'

# ---------- 补丁 B: RetryUnfinishedPurchaseAsync -> 直接 return ----------
$mB = Find-AsyncMethodByString $t 'PlatformRuler - RetryUnfinishedPurchaseAsync'
if (-not $mB) { throw '找不到 RetryUnfinishedPurchaseAsync 方法（未匹配到 PlatformRuler - RetryUnfinishedPurchaseAsync）' }
Write-Host ("  定位 RetryUnfinishedPurchaseAsync: {0}" -f $mB.Name)
$bB = $mB.Body
$bB.ExceptionHandlers.Clear(); $bB.Variables.Clear(); $bB.InitLocals = $false; $bB.Instructions.Clear()
$bB.Instructions.Add([dnlib.DotNet.Emit.Instruction]::Create([dnlib.DotNet.Emit.OpCodes]::Ret))
Write-Host '  补丁B OK: RetryUnfinishedPurchaseAsync -> ret'

foreach ($m in @($mA, $mB)) {
  $ca = $m.CustomAttributes
  for ($i = $ca.Count - 1; $i -ge 0; $i--) {
    if ($ca[$i].TypeFullName -like '*AsyncStateMachineAttribute') { $ca.RemoveAt($i) }
  }
}

$tmp = Join-Path (Split-Path $Dll) 'Assembly-CSharp.iap.dll'
$mod.Write($tmp)
$mod.Dispose()
Move-Item -LiteralPath $tmp -Destination $Dll -Force
$after = (Get-FileHash $Dll -Algorithm SHA256).Hash.Substring(0,8)
Write-Host "输出: $((Get-Item $Dll).Length) B / $after"
