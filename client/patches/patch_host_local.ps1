# 把客户端里写死的官服地址改成 https://localhost/
#
#   pwsh client\patches\patch_host_local.ps1
#
# 目的：自建服在"Hiddify 系统代理开启"的情况下也能连上（不依赖 hosts / DNS / bypass）。
# 影响：只改 Assembly-CSharp 里的字符串常量，节点名不变（幂等）。
# 反操作：pwsh client\restore_original.ps1
param(
  [string]$GameDir = 'D:\Neowiz\Browndust2\BrownDust2_10000002',
  [string]$Dnlib   = 'D:\BD2SelfHost\tools\bin\dnlib\lib\net45\dnlib.dll'
)
$ErrorActionPreference = 'Stop'
Add-Type -Path $Dnlib

$dll = Join-Path $GameDir 'BrownDust II_Data\Managed\Assembly-CSharp.dll'
if (-not (Test-Path $dll)) { throw "找不到 DLL: $dll" }

$running = Get-Process -Name 'BrownDust II' -ErrorAction SilentlyContinue
if ($running) { throw "游戏正在运行（PID $($running.Id)），请先关闭" }

$mod = [dnlib.DotNet.ModuleDefMD]::Load($dll)
$hosts = @('mt.bd2.pmang.cloud', 'api.bd2.pmang.cloud', 'dl.bd2.pmang.cloud')
$changed = 0

foreach ($t in $mod.GetTypes()) {
  foreach ($m in $t.Methods) {
    if (-not $m.HasBody) { continue }
    foreach ($ins in $m.Body.Instructions) {
      if ($ins.OpCode.Code.ToString() -ne 'Ldstr') { continue }
      $s = [string]$ins.Operand
      $new = $s
      foreach ($h in $hosts) {
        if ($new.Contains($h)) { $new = $new.Replace($h, 'localhost') }
      }
      if ($new -ne $s) {
        $ins.Operand = [dnlib.DotNet.UTF8String]::new($new)
        Write-Host ("  {0}::{1}" -f $t.Name, $m.Name)
        Write-Host ("      `"{0}`"  ->  `"{1}`"" -f $s, $new)
        $changed++
      }
    }
  }
}

if ($changed -eq 0) {
  Write-Host '  已经是 localhost（或没有匹配项），无需改动'
  $mod.Dispose()
  return
}

$tmp = "$dll.host.tmp"
if (Test-Path $tmp) { Remove-Item $tmp -Force }
$mod.Write($tmp)
$mod.Dispose()
Set-ItemProperty $dll -Name IsReadOnly -Value $false -ErrorAction SilentlyContinue
Move-Item -Force $tmp $dll
Write-Host ("  已写入 {0}  ({1} 处改动)" -f $dll, $changed)
Write-Host ("  新哈希: {0}" -f (Get-FileHash $dll -Algorithm SHA256).Hash.Substring(0,8))
