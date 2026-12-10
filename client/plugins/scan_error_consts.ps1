param(
  [string]$Dnlib = 'D:\BD2SelfHost\tools\bin\dnlib\lib\net45\dnlib.dll'
)
$ErrorActionPreference = 'Stop'
Add-Type -Path $Dnlib

$dlls = @(
  'D:\Neowiz\Browndust2\BrownDust2_10000002\BrownDust II_Data\Managed\Assembly-CSharp.dll',
  'D:\Neowiz\Browndust2\BrownDust2_10000002\BrownDust II_Data\Managed\Neo.Unity.Neon.dll'
)
$targets = @(-8, -13, -15)

foreach ($dll in $dlls) {
  if (-not (Test-Path $dll)) { continue }
  Write-Host "=== $(Split-Path $dll -Leaf) ==="
  $mod = [dnlib.DotNet.ModuleDefMD]::Load($dll)
  $hits = 0
  foreach ($t in $mod.GetTypes()) {
    foreach ($m in $t.Methods) {
      if (-not $m.HasBody) { continue }
      $found = @()
      foreach ($ins in $m.Body.Instructions) {
        if ($ins.Operand -is [int] -and $targets -contains [int]$ins.Operand) {
          $found += ("{0}:{1}" -f $ins.OpCode, $ins.Operand)
        }
        elseif ($ins.OpCode.Code.ToString() -match 'Ldc_I4_S|Ldc_I4' -and $ins.Operand -is [sbyte]) {
          if ($targets -contains [int]$ins.Operand) { $found += ("{0}:{1}" -f $ins.OpCode, $ins.Operand) }
        }
      }
      if ($found.Count -gt 0) {
        Write-Host ("  {0}::{1}  [{2}]" -f $t.Name, $m.Name, (($found | Select-Object -Unique) -join ', '))
        $hits++
        if ($hits -ge 40) { break }
      }
    }
    if ($hits -ge 40) { break }
  }
  if ($hits -eq 0) { Write-Host "  （没有直接常量命中）" }
  $mod.Dispose()
}
