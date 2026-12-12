Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class ClickUia {
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int cx, int cy, uint flags);
  [DllImport("user32.dll")] public static extern void mouse_event(uint f, uint dx, uint dy, uint d, UIntPtr e);
}
"@
$root = [System.Windows.Automation.AutomationElement]::RootElement
$cond = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::NameProperty, 'Setup - WE Gaming 2.6.7')
$win = $root.FindFirst([System.Windows.Automation.TreeScope]::Children, $cond)
if (-not $win) { throw 'setup window not found' }
$all = $win.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
$btn = $all | Where-Object { $_.Current.Name -eq 'X' } | Select-Object -First 1
if (-not $btn) { throw 'X not found' }
[ClickUia]::SetWindowPos($win.Current.NativeWindowHandle, [IntPtr](-1), 0, 0, 0, 0, 0x0003) | Out-Null
Start-Sleep -Milliseconds 500
$r = $btn.Current.BoundingRectangle
$x = [int]($r.Left + $r.Width / 2)
$y = [int]($r.Top + $r.Height / 2)
[ClickUia]::SetCursorPos($x, $y) | Out-Null
[ClickUia]::mouse_event(0x0002, 0, 0, 0, [UIntPtr]::Zero)
[ClickUia]::mouse_event(0x0004, 0, 0, 0, [UIntPtr]::Zero)
Start-Sleep -Seconds 2
$still = Get-Process | Where-Object { $_.ProcessName -like 'WE-Gaming-Setup-TEST*' }
if ($still) { "STILL RUNNING clicked $x,$y" } else { "CLOSED clicked $x,$y" }
