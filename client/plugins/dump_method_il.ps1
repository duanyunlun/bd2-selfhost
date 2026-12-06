param(
  [string]$Dll = 'D:\Neowiz\Browndust2\BrownDust2_10000002\BrownDust II_Data\Managed\Assembly-CSharp.dll',
  [string]$TypeLike = 'NetworkManager',
  [string]$Method = 'ὠὤὤὥὬὥὥὧὫὡὬ',
  [string]$Dnlib = 'D:\BD2SelfHost\tools\bin\dnlib\lib\net45\dnlib.dll'
)
$ErrorActionPreference = 'Stop'
Add-Type -Path $Dnlib
$mod = [dnlib.DotNet.ModuleDefMD]::Load($Dll)

$target = $null
foreach ($t in $mod.GetTypes()) {
  if ($t.Name -ne $TypeLike) { continue }
  foreach ($m in $t.Methods) {
    if ($m.Name -eq $Method) { $target = $m; break }
  }
  if ($target) { break }
}
if (-not $target) { throw "没找到 $TypeLike::$Method" }

Write-Host ("方法: {0}::{1}  参数: {2}" -f $target.DeclaringType.Name, $target.Name,
  (($target.Parameters | ForEach-Object { $_.Type.TypeName }) -join ', '))
$i = 0
foreach ($ins in $target.Body.Instructions) {
  $op = $ins.Operand
  $txt = "$($ins.OpCode)"
  if ($op -ne $null) {
    if ($op -is [dnlib.DotNet.IMethod]) { $txt += "  " + $op.DeclaringType.Name + "::" + $op.Name }
    elseif ($op -is [dnlib.DotNet.IField]) { $txt += "  " + $op.DeclaringType.Name + "::" + $op.Name }
    elseif ($op -is [dnlib.DotNet.ITypeDefOrRef]) { $txt += "  " + $op.Name }
    else { $txt += "  " + $op.ToString() }
  }
  Write-Host ("  {0,4}: {1}" -f $i, $txt)
  $i++
}
$mod.Dispose()
