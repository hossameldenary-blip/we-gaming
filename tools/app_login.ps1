param([string]$Proc = 'WE-Gaming-2.6.8', [string]$User = 'hossam', [string]$Pass = '0000')
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class LoginWin {
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
  [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr a, int x, int y, int cx, int cy, uint f);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] public static extern void mouse_event(uint f, uint dx, uint dy, uint d, UIntPtr e);
}
"@
[LoginWin]::SetProcessDPIAware() | Out-Null
$root = [System.Windows.Automation.AutomationElement]::RootElement
$procIds = @(Get-Process | Where-Object { $_.ProcessName -like "$Proc*" } | ForEach-Object { $_.Id })
$cond = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ProcessIdProperty, $procIds[0])
$win = $root.FindFirst([System.Windows.Automation.TreeScope]::Children, $cond)
if (-not $win) { throw 'app window not found' }
$h = [IntPtr]$win.Current.NativeWindowHandle
[LoginWin]::SetWindowPos($h, [IntPtr](-1), 0, 0, 0, 0, 0x0003) | Out-Null
[LoginWin]::SetForegroundWindow($h) | Out-Null
Start-Sleep -Milliseconds 500
$all = $win.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
function SetEdit($suffix, $value) {
  $e = $all | Where-Object { $_.Current.AutomationId -like "*$suffix" } | Select-Object -First 1
  if (-not $e) { throw "edit $suffix not found" }
  $vp = $e.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern)
  $vp.SetValue($value)
  Write-Output "set $suffix"
}
SetEdit 'LoginUsername' $User
SetEdit 'LoginPassword' $Pass
Start-Sleep -Milliseconds 300
$btn = $all | Where-Object { $_.Current.AutomationId -like '*LoginSubmit' } | Select-Object -First 1
if (-not $btn) { throw 'submit not found' }
$inv = $null
if ($btn.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$inv)) {
  $inv.Invoke()
  Write-Output 'invoked submit'
} else {
  $r = $btn.Current.BoundingRectangle
  $x = [int]($r.Left + $r.Width / 2); $y = [int]($r.Top + $r.Height / 2)
  [LoginWin]::SetCursorPos($x, $y) | Out-Null
  Start-Sleep -Milliseconds 150
  [LoginWin]::mouse_event(0x0002, 0, 0, 0, [UIntPtr]::Zero)
  [LoginWin]::mouse_event(0x0004, 0, 0, 0, [UIntPtr]::Zero)
  Write-Output "clicked submit $x,$y"
}
