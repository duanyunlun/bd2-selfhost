# 打包朋友即玩版发行物（含内置便携 Python 3.12 + 服务端 + GUI 启动器）
# 生成：
#   dist\BD2SelfHost-单文件版.exe    （双击自动解压运行）
#   dist\BD2SelfHost-绿色免安装版.zip （解压后双击 BD2Launcher.exe）
param(
  [string]$OutDir = '',
  [string]$PythonSourceDir = ''
)
$ErrorActionPreference = 'Stop'

$RootDir = Split-Path -Parent $PSScriptRoot
. (Join-Path $RootDir 'client\env_config.ps1')

if (-not $OutDir) { $OutDir = Join-Path $RootDir 'dist' }
$StageParent = Join-Path $OutDir '_stage'
$StageRoot   = Join-Path $StageParent 'BD2SelfHost'
$WorkDir     = Join-Path $OutDir '_work'

# ---------- 0) 检查编译器与依赖 ----------
$csc = 'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path $csc)) { $csc = 'C:\Windows\Microsoft.NET\Framework\v4.0.30319\csc.exe' }
if (-not (Test-Path $csc)) { throw '找不到 .NET Framework csc.exe' }
$fxRoot = Split-Path -Parent $csc
$wpfDir = Join-Path $fxRoot 'WPF'

if (-not $PythonSourceDir) {
  $pyExe = Get-BD2PythonExe
  if (-not $pyExe) { throw '未找到可用 Python 3.10+ 运行时，请通过 -PythonSourceDir 指定目录' }
  $PythonSourceDir = Split-Path -Parent $pyExe
}
if (-not (Test-Path (Join-Path $PythonSourceDir 'python.exe'))) {
  throw "Python 源目录无效: $PythonSourceDir"
}

$dnlibNet45 = Join-Path $RootDir 'tools\bin\dnlib\lib\net45\dnlib.dll'
if (-not (Test-Path $dnlibNet45)) { throw "缺少 dnlib.dll: $dnlibNet45" }

# 定位 BepInEx 基础运行时（优先 backups\bepinex，其次当前游戏目录）
$bepSrc = Join-Path $RootDir 'backups\bepinex'
if (-not (Test-Path (Join-Path $bepSrc 'winhttp.dll'))) {
  $gd = Get-BD2GameDir
  if (Test-Path (Join-Path $gd 'winhttp.dll')) { $bepSrc = $gd }
}
if (-not (Test-Path (Join-Path $bepSrc 'winhttp.dll'))) {
  throw '未找到 BepInEx 运行时（winhttp.dll），请先确保 backups\bepinex 或游戏目录中已安装 BepInEx'
}

# ---------- 1) 重编最新 BD2Launcher.exe 与 SFX Stub ----------
Write-Host '=== 1) 编译启动器与单文件自解压壳 ==='
foreach ($d in @($StageParent, $WorkDir)) {
  if (Test-Path $d) { Remove-Item $d -Recurse -Force }
  New-Item -ItemType Directory -Force -Path $d | Out-Null
}
New-Item -ItemType Directory -Force -Path $StageRoot | Out-Null

$builtLauncher = Join-Path $WorkDir 'BD2Launcher.exe'
& (Join-Path $PSScriptRoot 'build.ps1') -OutExe $builtLauncher | Out-Null
try {
  Copy-Item $builtLauncher (Join-Path $RootDir 'BD2Launcher.exe') -Force -ErrorAction Stop
} catch {
  Write-Host '  [!] 根目录 BD2Launcher.exe 正在运行中被占用，跳过覆盖，发布包内已使用最新编译版本'
}

$stubExe = Join-Path $WorkDir 'BD2SelfHostPackStub.exe'
$stubSrc = Join-Path $PSScriptRoot 'BD2SelfHostPackStub.cs'
$ico     = Join-Path $RootDir 'client\assets\private.ico'
$man     = Join-Path $PSScriptRoot 'app.manifest'

$cscArgs = @(
  '/nologo',
  '/target:winexe',
  '/optimize+',
  '/utf8output',
  "/win32manifest:$man",
  "/out:$stubExe"
)
if (Test-Path $ico) { $cscArgs += "/win32icon:$ico" }
$cscArgs += @(
  "/r:$fxRoot\System.dll",
  "/r:$fxRoot\System.Core.dll",
  "/r:$fxRoot\System.IO.Compression.dll",
  "/r:$fxRoot\System.IO.Compression.FileSystem.dll",
  "/r:$fxRoot\System.Xaml.dll",
  "/r:$wpfDir\WindowsBase.dll",
  "/r:$wpfDir\PresentationCore.dll",
  "/r:$wpfDir\PresentationFramework.dll",
  $stubSrc
)
& $csc @cscArgs
if ($LASTEXITCODE -ne 0) { throw "编译自解压壳失败 (exit=$LASTEXITCODE)" }
Write-Host ("  SFX Stub 就绪: {0:N1} KB" -f ((Get-Item $stubExe).Length / 1KB))

# ---------- 2) 组装纯净发行目录 ----------
Write-Host '=== 2) 组装纯净运行环境（零个人存档 / 零缓存）==='

function Copy-FilteredTree {
  param(
    [string]$Src,
    [string]$Dst,
    [string[]]$ExcludeDirNames = @('__pycache__'),
    [string[]]$ExcludeFilePatterns = @('*.pyc', '*.pyo', '*.pdb', '*.log')
  )
  if (-not (Test-Path $Src)) { return }
  $srcFull = (Resolve-Path $Src).Path.TrimEnd('\')
  New-Item -ItemType Directory -Force -Path $Dst | Out-Null
  Get-ChildItem $srcFull -Recurse -File | ForEach-Object {
    $rel = $_.FullName.Substring($srcFull.Length + 1)
    $parts = $rel.Split('\')
    $skip = $false
    for ($i = 0; $i -lt ($parts.Length - 1); $i++) {
      if ($ExcludeDirNames -contains $parts[$i]) { $skip = $true; break }
    }
    if ($skip) { return }
    foreach ($pat in $ExcludeFilePatterns) {
      if ($_.Name -like $pat) { $skip = $true; break }
    }
    if ($skip) { return }
    $target = Join-Path $Dst $rel
    $p = Split-Path -Parent $target
    if (-not (Test-Path $p)) { New-Item -ItemType Directory -Force -Path $p | Out-Null }
    Copy-Item -LiteralPath $_.FullName -Destination $target -Force
  }
}

# 2a) 根目录与 launcher
Copy-Item $builtLauncher (Join-Path $StageRoot 'BD2Launcher.exe') -Force
foreach ($rf in @('README.md', 'README_EN.md', 'LICENSE', 'THIRD_PARTY_NOTICES.md', 'VERSION')) {
  $rfPath = Join-Path $RootDir $rf
  if (Test-Path $rfPath) { Copy-Item $rfPath (Join-Path $StageRoot $rf) -Force }
}
New-Item -ItemType Directory -Force -Path (Join-Path $StageRoot 'launcher') | Out-Null
foreach ($lf in @('setup_env.ps1', 'create_launcher_shortcut.ps1', 'apply_update.ps1', 'README.md')) {
  Copy-Item (Join-Path $RootDir "launcher\$lf") (Join-Path $StageRoot "launcher\$lf") -Force
}

# 2b) 精简便携 Python 3.12 + pycryptodome
Write-Host "  拷贝精简 Python 运行时 ($PythonSourceDir)..."
$pyDst = Join-Path $StageRoot 'runtime\python'
New-Item -ItemType Directory -Force -Path $pyDst | Out-Null
foreach ($pf in @('python.exe', 'pythonw.exe', 'python3.dll', 'python312.dll', 'vcruntime140.dll', 'vcruntime140_1.dll', 'LICENSE.txt')) {
  $srcF = Join-Path $PythonSourceDir $pf
  if (Test-Path $srcF) { Copy-Item $srcF (Join-Path $pyDst $pf) -Force }
}
Copy-FilteredTree `
  -Src (Join-Path $PythonSourceDir 'DLLs') `
  -Dst (Join-Path $pyDst 'DLLs') `
  -ExcludeDirNames @('__pycache__') `
  -ExcludeFilePatterns @('_tkinter.pyd', 'tcl*.dll', 'tk*.dll', 'zlib*.pdb', '*.pdb')
Copy-FilteredTree `
  -Src (Join-Path $PythonSourceDir 'Lib') `
  -Dst (Join-Path $pyDst 'Lib') `
  -ExcludeDirNames @('site-packages', 'test', 'tkinter', 'idlelib', 'ensurepip', 'turtledemo', '__pycache__') `
  -ExcludeFilePatterns @('*.pyc', '*.pyo', '*.pdb')

$spSrc = Join-Path $PythonSourceDir 'Lib\site-packages'
$spDst = Join-Path $pyDst 'Lib\site-packages'
Copy-FilteredTree -Src (Join-Path $spSrc 'Crypto') -Dst (Join-Path $spDst 'Crypto')
Get-ChildItem $spSrc -Directory -Filter 'pycryptodome*' | ForEach-Object {
  Copy-FilteredTree -Src $_.FullName -Dst (Join-Path $spDst $_.Name)
}

# 2c) server 精简文件
Write-Host '  拷贝服务端代码、证书、协议与静态数据...'
$srvSrc = Join-Path $RootDir 'server'
$srvDst = Join-Path $StageRoot 'server'
New-Item -ItemType Directory -Force -Path $srvDst | Out-Null
Get-ChildItem $srvSrc -File -Filter '*.py' | ForEach-Object {
  Copy-Item $_.FullName (Join-Path $srvDst $_.Name) -Force
}
foreach ($sf in @('admin_ui.html', 'auth_ui.html', 'server_ctrl.ps1')) {
  Copy-Item (Join-Path $srvSrc $sf) (Join-Path $srvDst $sf) -Force
}
foreach ($sd in @('admin_assets', 'data', 'domain', 'projectors', 'routes', 'store')) {
  Copy-FilteredTree -Src (Join-Path $srvSrc $sd) -Dst (Join-Path $srvDst $sd)
}
New-Item -ItemType Directory -Force -Path (Join-Path $srvDst 'gamedata') | Out-Null
Get-ChildItem (Join-Path $srvSrc 'gamedata') -File -Filter '*.py' | ForEach-Object {
  Copy-Item $_.FullName (Join-Path $srvDst "gamedata\$($_.Name)") -Force
}
New-Item -ItemType Directory -Force -Path (Join-Path $srvDst 'state') | Out-Null
Get-ChildItem (Join-Path $srvSrc 'state') -File -Filter '*.py' | ForEach-Object {
  Copy-Item $_.FullName (Join-Path $srvDst "state\$($_.Name)") -Force
}
New-Item -ItemType Directory -Force -Path (Join-Path $srvDst 'cert') | Out-Null
[System.IO.File]::WriteAllText(
  (Join-Path $srvDst 'cert\README.txt'),
  "本目录不随发行包分发私钥，首次初始化或运行 client\patches\make_cert.ps1 时会在本机生成 CA:FALSE 自签证书。`r`n",
  (New-Object System.Text.UTF8Encoding($false))
)
New-Item -ItemType Directory -Force -Path (Join-Path $srvDst 'config') | Out-Null
$srvCfgRaw = Get-Content (Join-Path $srvSrc 'config\server.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$srvCfgRaw.cdn.root_dir = 'cdn'
$srvCfgRaw.cdn.gamedata_root_dir = 'gamedata'
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllText((Join-Path $srvDst 'config\server.json'), ($srvCfgRaw | ConvertTo-Json -Depth 10), $utf8NoBom)

New-Item -ItemType Directory -Force -Path (Join-Path $srvDst 'tools') | Out-Null
foreach ($tf in @('sync_official_hotfix.py', 'sync_official_templates.py', 'disable_hosts.ps1', 'enable_hosts.ps1', 'ensure_proxy_bypass.ps1', 'slot_ctl.py')) {
  $tp = Join-Path $srvSrc "tools\$tf"
  if (Test-Path $tp) { Copy-Item $tp (Join-Path $srvDst "tools\$tf") -Force }
}

# 2d) client 脚本、插件与 BepInEx 基础运行时
Write-Host '  拷贝客户端脚本、自建服插件与 BepInEx 基础运行时...'
$cliSrc = Join-Path $RootDir 'client'
$cliDst = Join-Path $StageRoot 'client'
New-Item -ItemType Directory -Force -Path $cliDst | Out-Null
Get-ChildItem $cliSrc -File -Filter '*.ps1' | ForEach-Object {
  Copy-Item $_.FullName (Join-Path $cliDst $_.Name) -Force
}
Copy-Item (Join-Path $cliSrc 'manifest.json') (Join-Path $cliDst 'manifest.json') -Force
Copy-FilteredTree -Src (Join-Path $cliSrc 'assets') -Dst (Join-Path $cliDst 'assets')
Copy-FilteredTree -Src (Join-Path $cliSrc 'patches') -Dst (Join-Path $cliDst 'patches')
New-Item -ItemType Directory -Force -Path (Join-Path $cliDst 'plugins') | Out-Null
Get-ChildItem (Join-Path $cliSrc 'plugins') -File -Filter '*.dll' | ForEach-Object {
  Copy-Item $_.FullName (Join-Path $cliDst "plugins\$($_.Name)") -Force
}

$bepDst = Join-Path $cliDst 'bepinex-base'
New-Item -ItemType Directory -Force -Path $bepDst | Out-Null
foreach ($bf in @('winhttp.dll', 'doorstop_config.ini', '.doorstop_version', 'changelog.txt')) {
  $srcBf = Join-Path $bepSrc $bf
  if (Test-Path $srcBf) { Copy-Item $srcBf (Join-Path $bepDst $bf) -Force }
}
Copy-FilteredTree -Src (Join-Path $bepSrc 'BepInEx\core') -Dst (Join-Path $bepDst 'BepInEx\core')
New-Item -ItemType Directory -Force -Path (Join-Path $bepDst 'BepInEx\plugins') | Out-Null

# 2e) analysis\export 静态表、db-index.csv、协议清单 与 dnlib.dll
Write-Host '  拷贝静态配表 (analysis\export)、协议清单与 dnlib.dll...'
Copy-FilteredTree -Src (Join-Path $RootDir 'analysis\export') -Dst (Join-Path $StageRoot 'analysis\export')
$dbIdxSrc = Join-Path $RootDir 'analysis\db-index.csv'
if (Test-Path $dbIdxSrc) { Copy-Item $dbIdxSrc (Join-Path $StageRoot 'analysis\db-index.csv') -Force }
$protoSrc = Join-Path $RootDir 'data\protocol\协议清单.json'
if (Test-Path $protoSrc) {
  $protoDstDir = Join-Path $StageRoot 'data\protocol'
  New-Item -ItemType Directory -Force -Path $protoDstDir | Out-Null
  Copy-Item $protoSrc (Join-Path $protoDstDir '协议清单.json') -Force
}
$dnDst = Join-Path $StageRoot 'tools\bin\dnlib\lib\net45'
New-Item -ItemType Directory -Force -Path $dnDst | Out-Null
Copy-Item $dnlibNet45 (Join-Path $dnDst 'dnlib.dll') -Force

# 2f) Mod Studio 改图工作台骨架与空 mods 目录说明（严禁携带任何模型/权重/成品 MOD 图）
Write-Host '  拷贝 Mod Studio 工作台骨架与 mods\README.md（零模型/零权重/零成品图）...'
$modsDst = Join-Path $StageRoot 'mods'
New-Item -ItemType Directory -Force -Path $modsDst | Out-Null
$modsReadme = Join-Path $RootDir 'mods\README.md'
if (Test-Path $modsReadme) { Copy-Item $modsReadme (Join-Path $modsDst 'README.md') -Force }
$modsReadmeEn = Join-Path $RootDir 'mods\README_EN.md'
if (Test-Path $modsReadmeEn) { Copy-Item $modsReadmeEn (Join-Path $modsDst 'README_EN.md') -Force }
foreach ($toolSkel in @(
  'mod_studio.py',
  'mod_studio_ui.html',
  'mod_studio_ctrl.ps1',
  'spine_atlas_tool.py',
  'export_all_atlases.py',
  'dump_spine_polygons.cs'
)) {
  $tsPath = Join-Path $RootDir "tools\$toolSkel"
  if (Test-Path $tsPath) {
    Copy-Item $tsPath (Join-Path $StageRoot "tools\$toolSkel") -Force
  }
}

# ---------- 2.9) 合规门禁：严禁携带任何官服游戏本体 EXE / DLL、AI 模型权重或成品 MOD 图 ----------
Write-Host '=== 2.9) 校验合规性（确认无官服 EXE/DLL、无 AI 权重、无实际 MOD 成品）==='
$stageFull = (Resolve-Path $StageRoot).Path.TrimEnd('\')
$forbiddenNames = @(
  'BrownDust II.exe', 'UnityPlayer.dll', 'GameAssembly.dll',
  'Assembly-CSharp.dll', 'Assembly-CSharp-firstpass.dll'
)
$forbiddenWeightExts = @(
  '.safetensors', '.ckpt', '.pt', '.pth', '.patch', '.onnx', '.gguf',
  '.sft', '.weights', '.h5', '.hdf5', '.pb'
)
$allStageFiles = Get-ChildItem $StageRoot -Recurse -File
foreach ($sf in $allStageFiles) {
  $relSf = $sf.FullName.Substring($stageFull.Length + 1)
  $extLow = $sf.Extension.ToLowerInvariant()
  if (($forbiddenWeightExts -contains $extLow) -or
      (($extLow -eq '.bin') -and ($relSf -notlike 'server\data\templates\*'))) {
    throw "合规拦截：检测到模型/权重文件 $relSf，发行包严禁包含任何 AI 权重，已中止打包"
  }
  if (($relSf -like 'mods\*') -and ($relSf -notin @('mods\README.md', 'mods\README_EN.md'))) {
    throw "合规拦截：检测到非说明文档文件 $relSf 位于 mods 目录，发行包严禁包含实际 MOD 成品或导出图集，已中止打包"
  }
}
$binaries = $allStageFiles | Where-Object { $_.Extension -in '.dll', '.exe' }
foreach ($bin in $binaries) {
  $rel = $bin.FullName.Substring($stageFull.Length + 1)
  $leaf = $bin.Name
  if (($forbiddenNames -contains $leaf) -or ($leaf -like 'Neo.Unity*.dll') -or ($leaf -like 'mono-2.0-*.dll')) {
    throw "合规拦截：检测到疑似官服二进制文件 $rel，已中止打包"
  }
  $allowed = ($rel -eq 'BD2Launcher.exe') -or
    ($rel -like 'runtime\python\*') -or
    ($rel -like 'client\bepinex-base\*') -or
    ($rel -like 'client\plugins\BD2*.dll') -or
    ($rel -like 'tools\bin\dnlib\*')
  if (-not $allowed) {
    throw "合规拦截：发现未列入白名单的二进制文件 $rel，已中止打包"
  }
}
Write-Host ("  合规校验通过（仅含自研启动器/插件与开源运行时，共 {0} 个受控文件）" -f $binaries.Count)

# ---------- 2.95) 校验 PowerShell 脚本编码与 PS 5.1 语法门禁 ----------
Write-Host '=== 2.95) 校验 PowerShell 脚本 UTF-8 BOM 与 PS 5.1 语法 ==='
$psScripts = @(
  Get-ChildItem $StageRoot -Recurse -File -Include '*.ps1','*.psm1','*.psd1' |
    Where-Object { $_.FullName.Substring($stageFull.Length + 1) -notlike 'runtime\*' }
)
foreach ($psFile in $psScripts) {
  $relPs = $psFile.FullName.Substring($stageFull.Length + 1)
  $rawBytes = [System.IO.File]::ReadAllBytes($psFile.FullName)
  $hasBom = ($rawBytes.Length -ge 3 -and $rawBytes[0] -eq 0xEF -and $rawBytes[1] -eq 0xBB -and $rawBytes[2] -eq 0xBF)
  if (-not $hasBom) {
    throw "编码拦截：$relPs 缺少 UTF-8 BOM，中文系统 PowerShell 5.1 运行会报错，已中止打包"
  }
  $parseErrs = $null
  [System.Management.Automation.Language.Parser]::ParseFile($psFile.FullName, [ref]$null, [ref]$parseErrs) | Out-Null
  if ($parseErrs -and $parseErrs.Count -gt 0) {
    throw "语法拦截：$relPs 存在 $($parseErrs.Count) 处 PowerShell 解析错误（首错 L$($parseErrs[0].Extent.StartLineNumber): $($parseErrs[0].Message)），已中止打包"
  }
}
Write-Host ("  PS 5.1 编码与语法校验通过（共 {0} 个脚本均含 UTF-8 BOM 且零错误）" -f $psScripts.Count)

# ---------- 3) 打绿色免安装版 ZIP 与单文件版 EXE ----------
Write-Host '=== 3) 生成 ZIP 与单文件 EXE ==='
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem

$zipOut = Join-Path $OutDir 'BD2SelfHost-绿色免安装版.zip'
if (Test-Path $zipOut) { Remove-Item $zipOut -Force }
[System.IO.Compression.ZipFile]::CreateFromDirectory($StageParent, $zipOut, [System.IO.Compression.CompressionLevel]::Optimal, $false)

$payloadZip = Join-Path $WorkDir 'payload.zip'
if (Test-Path $payloadZip) { Remove-Item $payloadZip -Force }
[System.IO.Compression.ZipFile]::CreateFromDirectory($StageRoot, $payloadZip, [System.IO.Compression.CompressionLevel]::Optimal, $false)

$exeOut = Join-Path $OutDir 'BD2SelfHost-单文件版.exe'
if (Test-Path $exeOut) { Remove-Item $exeOut -Force }

$stubBytes = [System.IO.File]::ReadAllBytes($stubExe)
$shaObj = [System.Security.Cryptography.SHA256]::Create()
$zipFs = [System.IO.File]::OpenRead($payloadZip)
try {
  $payloadShaBytes = $shaObj.ComputeHash($zipFs)
  $zipLength = $zipFs.Length
} finally {
  $zipFs.Dispose()
  $shaObj.Dispose()
}

$outFs = [System.IO.File]::Create($exeOut)
try {
  $outFs.Write($stubBytes, 0, $stubBytes.Length)
  $zipFs2 = [System.IO.File]::OpenRead($payloadZip)
  try {
    $zipFs2.CopyTo($outFs)
  } finally {
    $zipFs2.Dispose()
  }
  $magicBytes = [System.Text.Encoding]::ASCII.GetBytes('BD2SFX01')
  $offBytes = [System.BitConverter]::GetBytes([int64]$stubBytes.Length)
  $lenBytes = [System.BitConverter]::GetBytes([int64]$zipLength)
  $outFs.Write($magicBytes, 0, 8)
  $outFs.Write($offBytes, 0, 8)
  $outFs.Write($lenBytes, 0, 8)
  $outFs.Write($payloadShaBytes, 0, 32)
} finally {
  $outFs.Dispose()
}

# 生成轻量热更新补丁 ZIP（仅含脚本/代码/启动器/插件/协议清单，排除 42MB analysis 与 12MB runtime）
$updateStage = Join-Path $WorkDir 'update_stage'
New-Item -ItemType Directory -Force -Path $updateStage | Out-Null
Get-ChildItem $StageRoot -Recurse -File | ForEach-Object {
  $rel = $_.FullName.Substring($stageFull.Length + 1)
  if (($rel -like 'analysis\*') -or
      ($rel -like 'runtime\*') -or
      ($rel -like 'tools\bin\*')) {
    return
  }
  $dst = Join-Path $updateStage $rel
  $dp = Split-Path -Parent $dst
  if (-not (Test-Path $dp)) { New-Item -ItemType Directory -Force -Path $dp | Out-Null }
  Copy-Item -LiteralPath $_.FullName -Destination $dst -Force
}
$updateOut = Join-Path $OutDir 'BD2SelfHost-热更新补丁.zip'
if (Test-Path $updateOut) { Remove-Item $updateOut -Force }
[System.IO.Compression.ZipFile]::CreateFromDirectory($updateStage, $updateOut, [System.IO.Compression.CompressionLevel]::Optimal, $false)

# 清理临时构建目录
Remove-Item $StageParent -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item $WorkDir -Recurse -Force -ErrorAction SilentlyContinue

function Get-Sha256Hex([string]$FilePath) {
  $sha = [System.Security.Cryptography.SHA256]::Create()
  $fs = [System.IO.File]::OpenRead($FilePath)
  try {
    $bytes = $sha.ComputeHash($fs)
    return ([System.BitConverter]::ToString($bytes).Replace('-', '').ToUpper())
  } finally {
    $fs.Dispose()
    $sha.Dispose()
  }
}

$exeInfo = Get-Item $exeOut
$zipInfo = Get-Item $zipOut
$updInfo = Get-Item $updateOut
$exeHash = Get-Sha256Hex $exeOut
$zipHash = Get-Sha256Hex $zipOut
$updHash = Get-Sha256Hex $updateOut

Write-Host ''
Write-Host '=== 打包完成 ==='
Write-Host ("  [1] 单文件版 EXE : {0} ({1:N2} MB) SHA256={2}" -f $exeInfo.FullName, ($exeInfo.Length / 1MB), $exeHash)
Write-Host ("  [2] 绿色免安装 ZIP: {0} ({1:N2} MB) SHA256={2}" -f $zipInfo.FullName, ($zipInfo.Length / 1MB), $zipHash)
Write-Host ("  [3] 热更新补丁 ZIP: {0} ({1:N2} MB) SHA256={2}" -f $updInfo.FullName, ($updInfo.Length / 1MB), $updHash)
