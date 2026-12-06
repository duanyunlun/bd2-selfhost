param(
  [int]$X = 1280,
  [int]$Y = 720,
  [int]$Times = 1,
  [int]$DelayMs = 500
)
Add-Type -Namespace Win32 -Name Mouse2 -MemberDefinition @'
[DllImport("user32.dll")] public static extern bool SetProcessDpiAwarenessContext(System.IntPtr ctx);
[DllImport("user32.dll")] public static extern bool SetCursorPos(int X, int Y);
[DllImport("user32.dll")] public static extern void mouse_event(uint f, uint dx, uint dy, uint d, System.IntPtr e);
[DllImport("user32.dll")] public static extern System.IntPtr GetForegroundWindow();
[DllImport("user32.dll")] public static extern bool SetForegroundWindow(System.IntPtr h);
[DllImport("user32.dll")] public static extern bool ShowWindow(System.IntPtr h, int c);
'@
# 先声明 DPI 感知，这样坐标就是物理像素
try { [Win32.Mouse2]::SetProcessDpiAwarenessContext([System.IntPtr](-4)) | Out-Null } catch {}
Start-Sleep -Milliseconds 150

$DOWN=0x0002; $UP=0x0004
$proc = Get-Process -Name 'BrownDust*' -ErrorAction SilentlyContinue | Select-Object -First 1
if ($proc -and $proc.MainWindowHandle -ne 0) {
  [Win32.Mouse2]::ShowWindow($proc.MainWindowHandle, 9) | Out-Null
  [Win32.Mouse2]::SetForegroundWindow($proc.MainWindowHandle) | Out-Null
  Start-Sleep -Milliseconds 600
}
$fg=[Win32.Mouse2]::GetForegroundWindow()
Write-Output ("foreground=" + $fg + " game=" + $(if($proc){$proc.MainWindowHandle}else{'none'}))

for ($i=0; $i -lt $Times; $i++) {
  [Win32.Mouse2]::SetCursorPos($X, $Y) | Out-Null
  Start-Sleep -Milliseconds 150
  [Win32.Mouse2]::mouse_event($DOWN,0,0,0,[System.IntPtr]::Zero)
  Start-Sleep -Milliseconds 100
  [Win32.Mouse2]::mouse_event($UP,0,0,0,[System.IntPtr]::Zero)
  Write-Output "click $($i+1)/$Times at ($X,$Y)"
  Start-Sleep -Milliseconds $DelayMs
}
