param(
  [string]$Dll = 'D:\Neowiz\Browndust2\BrownDust2_10000002\BrownDust II_Data\Managed\Assembly-CSharp.dll',
  [string]$Dnlib = 'D:\BD2SelfHost\tools\bin\dnlib\lib\net45\dnlib.dll'
)
$ErrorActionPreference = 'Stop'
Add-Type -Path $Dnlib
$mod = [dnlib.DotNet.ModuleDefMD]::Load($Dll)

Write-Host "=== 含 bd2.pmang.cloud 的字符串常量 ==="
$seen = @{}
foreach ($t in $mod.GetTypes()) {
  foreach ($m in $t.Methods) {
    if (-not $m.HasBody) { continue }
    foreach ($ins in $m.Body.Instructions) {
      if ($ins.OpCode.Code.ToString() -ne 'Ldstr') { continue }
      $s = [string]$ins.Operand
      if ($s -notmatch 'bd2\.pmang\.cloud') { continue }
      $key = "$($t.FullName)::$($m.Name)  ->  $s"
      if (-not $seen.ContainsKey($key)) {
        $seen[$key] = 1
        Write-Host ("  {0}::{1}" -f $t.FullName, $m.Name)
        Write-Host ("      `"{0}`"" -f $s)
      }
    }
  }
}
if ($seen.Count -eq 0) { Write-Host '  （未找到）' }
$mod.Dispose()
