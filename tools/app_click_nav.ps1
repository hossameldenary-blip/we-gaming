param([string]$Proc = 'WE-Gaming-2.6.8', [int]$Index = 1, [string]$IdPart = 'Sidebar.NavButton')
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class NavClick {
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
  [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr a, int x, int y, int cx, int cy, uint f);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] public static extern void mouse_event(uint f, uint dx, uint dy, uint d, UIntPtr e);
}
"@
[NavClick]::SetProcessDPIAware() | Out-Null
$root = [System.Windows.Automation.AutomationElement]::RootElement
$procIds = @(Get-Process | Where-Object { $_.ProcessName -like "$Proc*" } | ForEach-Object { $_.Id })
if (-not $procIds) { throw "process $Proc not found" }
$cond = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ProcessIdProperty, $procIds[0])
$win = $root.FindFirst([System.Windows.Automation.TreeScope]::Children, $cond)
if (-not $win) { throw 'main window not found' }
$h = [IntPtr]$win.Current.NativeWindowHandle
[NavClick]::SetWindowPos($h, [IntPtr](-1), 0, 0, 0, 0, 0x0003) | Out-Null
[NavClick]::SetForegroundWindow($h) | Out-Null
Start-Sleep -Milliseconds 300
$all = $win.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
$navs = @($all | Where-Object { $_.Current.AutomationId -like "*$IdPart" })
if ($navs.Count -le $Index) { throw "nav count $($navs.Count) <= $Index" }
$target = $navs[$Index]
$sel = $null
if ($target.TryGetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern, [ref]$sel)) {
  $sel.Select(); Write-Output "selected nav index $Index"
} elseif ($target.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$sel2)) {
  $sel2.Invoke(); Write-Output "invoked nav index $Index"
} else {
  $r = $target.Current.BoundingRectangle
  $x = [int]($r.Left + $r.Width / 2); $y = [int]($r.Top + $r.Height / 2)
  [NavClick]::SetCursorPos($x, $y) | Out-Null
  Start-Sleep -Milliseconds 150
  [NavClick]::mouse_event(0x0002, 0, 0, 0, [UIntPtr]::Zero)
  [NavClick]::mouse_event(0x0004, 0, 0, 0, [UIntPtr]::Zero)
  Write-Output "clicked nav index $Index at $x,$y"
}
