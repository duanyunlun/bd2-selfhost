param(
  [string]$Dll = 'D:\Neowiz\Browndust2\BrownDust2_10000002\BrownDust II_Data\Managed\Assembly-CSharp.dll',
  [string]$Names = 'D:\BD2SelfHost\client\plugins\token_name.txt',
  [string]$Dnlib = 'D:\BD2SelfHost\tools\bin\dnlib\lib\net45\dnlib.dll'
)
$ErrorActionPreference = 'Stop'
Add-Type -Path $Dnlib

# 从源码提取的类名与属性名（避免手打代理对字符）
$cls  = 'ὩὣὦὮὡὬὦὮὦὭὢ'
$prop = (Get-Content $Names -Raw).Trim()
Write-Host "类: $cls"
Write-Host "属性: $prop"

$mod = [dnlib.DotNet.ModuleDefMD]::Load($Dll)
$t = $mod.Find($cls, $true)
if (-not $t) { throw "找不到类型 $cls" }

$pd = $null
foreach ($p in $t.Properties) { if ($p.Name -eq $prop) { $pd = $p; break } }
if (-not $pd) { throw "找不到属性 $prop" }
$getter = $pd.GetMethod
if (-not $getter) { throw "属性没有 getter" }

$token = '32000001|5063|WINDOWS|KR|0000000000000000000000000000000000000000|4102444800000'
$body = $getter.Body
$body.ExceptionHandlers.Clear()
$body.Variables.Clear()
$body.InitLocals = $false
$body.Instructions.Clear()
$body.Instructions.Add([dnlib.DotNet.Emit.Instruction]::Create(
  [dnlib.DotNet.Emit.OpCodes]::Ldstr, [dnlib.DotNet.UTF8String]::new($token)))
$body.Instructions.Add([dnlib.DotNet.Emit.Instruction]::Create([dnlib.DotNet.Emit.OpCodes]::Ret))
Write-Host ("  补丁 OK: {0}::get_{1} -> {2}" -f $cls, $prop, $token)

$tmp = Join-Path (Split-Path $Dll) 'Assembly-CSharp.token.dll'
$mod.Write($tmp)
$mod.Dispose()
Move-Item -LiteralPath $tmp -Destination $Dll -Force
Write-Host ("输出: {0} B / {1}" -f (Get-Item $Dll).Length, (Get-FileHash $Dll -Algorithm SHA256).Hash.Substring(0,8))

