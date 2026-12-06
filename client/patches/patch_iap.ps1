param(
  [string]$Dll = 'D:\Neowiz\Browndust2\BrownDust2_10000002\BrownDust II_Data\Managed\Assembly-CSharp.dll',
  [string]$Dnlib = 'D:\BD2SelfHost\tools\bin\dnlib\lib\net45\dnlib.dll'
)
$ErrorActionPreference = 'Stop'
Add-Type -Path $Dnlib

$before = (Get-FileHash $Dll -Algorithm SHA256).Hash.Substring(0,8)
Write-Host "输入: $Dll  ($((Get-Item $Dll).Length) B / $before)"

$mod = [dnlib.DotNet.ModuleDefMD]::Load($Dll)
$t = $mod.Find('ὯὡὭὦὥὩὧὡὬὪὤ', $true)
if (-not $t) { throw '找不到目标类型 ὯὡὭὦὥὩὧὡὬὪὤ' }

# ---------- 补丁 A: GetProductAsync -> 立即调用成功回调 ----------
$mA = $t.FindMethod('ὦὬὡὨὥὫὧὯὥὢὨ')
if (-not $mA) { throw '找不到 GetProductAsync 方法' }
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
$mB = $t.FindMethod('ὭὣὮὫὬὯὭὢὢὫὢ')
if (-not $mB) { throw '找不到 RetryUnfinishedPurchaseAsync 方法' }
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
