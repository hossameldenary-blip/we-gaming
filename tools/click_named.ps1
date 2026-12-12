param([string]$Name = 'متابعة')
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class ClickNamed {
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr a, int x, int y, int cx, int cy, uint f);
  [DllImport("user32.dll")] public static extern void mouse_event(uint f, uint dx, uint dy, uint d, UIntPtr e);
}
"@
$root = [System.Windows.Automation.AutomationElement]::RootElement
$cond = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::NameProperty, 'Setup - WE Gaming 2.6.8')
$win = $root.FindFirst([System.Windows.Automation.TreeScope]::Children, $cond)
if (-not $win) { throw 'setup window not found' }
$all = $win.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
$target = $all | Where-Object { $_.Current.Name -eq $Name } | Select-Object -First 1
[ClickNamed]::SetWindowPos($win.Current.NativeWindowHandle, [IntPtr](-1), 0, 0, 0, 0, 0x0003) | Out-Null
Start-Sleep -Milliseconds 400
if (-not $target) { throw "control '$Name' not found" }
$r = $target.Current.BoundingRectangle
$x = [int]($r.Left + $r.Width / 2)
$y = [int]($r.Top + $r.Height / 2)
[ClickNamed]::SetCursorPos($x, $y) | Out-Null
[ClickNamed]::mouse_event(0x0002, 0, 0, 0, [UIntPtr]::Zero)
[ClickNamed]::mouse_event(0x0004, 0, 0, 0, [UIntPtr]::Zero)
"clicked '$Name' at $x,$y"
