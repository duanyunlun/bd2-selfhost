param(
  [string]$Dll = 'D:\Neowiz\Browndust2\BrownDust2_10000002\BrownDust II_Data\Managed\Assembly-CSharp.dll',
  [string]$Dnlib = 'D:\BD2SelfHost\tools\bin\dnlib\lib\net45\dnlib.dll'
)
$ErrorActionPreference = 'Stop'
Add-Type -Path $Dnlib

# 从源码定位 AccessToken getter 里读取的那个 UseSdk 标志属性
$src = 'D:\Work\Unity\UnitySandbox2022\Assets\Scripts\ILSpy\ὩὣὦὮὡὬὦὮὦὭὢ.cs'
$lines = Get-Content $src -Encoding UTF8
$line4428 = $lines[4427]
Write-Host "源码行 4428: $line4428"
if ($line4428 -notmatch '(\S+)\s*\)\s*$' -and $line4428 -notmatch '\.([^\.\)]+)\s*\)') {
    # 兜底：取最后一个点号后的标识符
}
$flagName = ($line4428 -split '\.')[-1].Trim().TrimEnd(')').Trim()
Write-Host "标志属性: $flagName"

$mod = [dnlib.DotNet.ModuleDefMD]::Load($Dll)
$patched = 0
foreach ($t in $mod.GetTypes()) {
    foreach ($p in $t.Properties) {
        if ($p.Name -ne $flagName) { continue }
        $getter = $p.GetMethod
        if (-not $getter) { continue }
        if ($getter.ReturnType.FullName -ne 'System.Boolean') { continue }
        $b = $getter.Body
        $b.ExceptionHandlers.Clear(); $b.Variables.Clear(); $b.InitLocals = $false; $b.Instructions.Clear()
        $b.Instructions.Add([dnlib.DotNet.Emit.Instruction]::Create([dnlib.DotNet.Emit.OpCodes]::Ldc_I4_0))
        $b.Instructions.Add([dnlib.DotNet.Emit.Instruction]::Create([dnlib.DotNet.Emit.OpCodes]::Ret))
        Write-Host ("  补丁: {0}::get_{1} -> false" -f $t.FullName, $p.Name)
        $patched++
    }
}
if ($patched -eq 0) { throw "没找到布尔属性 $flagName" }

$tmp = Join-Path (Split-Path $Dll) 'Assembly-CSharp.sdk.dll'
$mod.Write($tmp)
$mod.Dispose()
Move-Item -LiteralPath $tmp -Destination $Dll -Force
Write-Host ("  输出: {0} B / {1}" -f (Get-Item $Dll).Length, (Get-FileHash $Dll -Algorithm SHA256).Hash.Substring(0,8))
