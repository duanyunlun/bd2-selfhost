param(
  [int]$FromX = 348, [int]$FromY = 1095,
  [int]$ToX = 420, [int]$ToY = 1000,
  [int]$HoldMs = 1500,
  [int]$Repeat = 1
)
Add-Type -Namespace W3 -Name M -MemberDefinition @'
[DllImport("user32.dll")] public static extern bool SetProcessDpiAwarenessContext(System.IntPtr c);
[DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
[DllImport("user32.dll")] public static extern void mouse_event(uint f, uint dx, uint dy, uint d, System.IntPtr e);
[DllImport("user32.dll")] public static extern bool SetForegroundWindow(System.IntPtr h);
'@
try { [W3.M]::SetProcessDpiAwarenessContext([System.IntPtr](-4)) | Out-Null } catch {}
Start-Sleep -Milliseconds 150
$p = Get-Process -Name 'BrownDust*' -ErrorAction SilentlyContinue | Select-Object -First 1
if ($p) { [W3.M]::SetForegroundWindow($p.MainWindowHandle) | Out-Null; Start-Sleep -Milliseconds 400 }

$DOWN=0x0002; $UP=0x0004
for ($i=0; $i -lt $Repeat; $i++) {
  [W3.M]::SetCursorPos($FromX,$FromY) | Out-Null
  Start-Sleep -Milliseconds 150
  [W3.M]::mouse_event($DOWN,0,0,0,[System.IntPtr]::Zero)
  Start-Sleep -Milliseconds 150
  [W3.M]::SetCursorPos($ToX,$ToY) | Out-Null
  Start-Sleep -Milliseconds $HoldMs
  [W3.M]::mouse_event($UP,0,0,0,[System.IntPtr]::Zero)
  Write-Output "drag $($i+1)/$Repeat ($FromX,$FromY) -> ($ToX,$ToY) hold ${HoldMs}ms"
  Start-Sleep -Milliseconds 500
}
