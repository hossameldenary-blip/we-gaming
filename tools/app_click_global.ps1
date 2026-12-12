param([string]$Proc = 'WE-Gaming-2.6.8', [string]$IdPart = '', [string]$Name = '')
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class GlobalClick {
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
  [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr a, int x, int y, int cx, int cy, uint f);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] public static extern void mouse_event(uint f, uint dx, uint dy, uint d, UIntPtr e);
  [DllImport("user32.dll")] public static extern IntPtr GetAncestor(IntPtr h, uint ga);
}
"@
[GlobalClick]::SetProcessDPIAware() | Out-Null
$root = [System.Windows.Automation.AutomationElement]::RootElement
$procIds = @(Get-Process | Where-Object { $_.ProcessName -like "$Proc*" } | ForEach-Object { $_.Id })
$condPid = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ProcessIdProperty, $procIds[0])
$all = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, $condPid)
$target = $null
foreach ($e in $all) {
  $id = $e.Current.AutomationId
  $nm = $e.Current.Name
  if ($IdPart -and $id -like "*$IdPart") { $target = $e; break }
  if ($Name -and $nm -eq $Name) { $target = $e; break }
}
if (-not $target) { throw "element not found (id=$IdPart name=$Name)" }
$h = [GlobalClick]::GetAncestor([IntPtr]$target.Current.NativeWindowHandle, 2)
if ($h -ne [IntPtr]::Zero) {
  [GlobalClick]::SetWindowPos($h, [IntPtr](-1), 0, 0, 0, 0, 0x0003) | Out-Null
  [GlobalClick]::SetForegroundWindow($h) | Out-Null
}
Start-Sleep -Milliseconds 300
$inv = $null
if ($target.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$inv)) {
  $inv.Invoke(); Write-Output "invoked id=$($target.Current.AutomationId)"
} else {
  $r = $target.Current.BoundingRectangle
  $x = [int]($r.Left + $r.Width / 2); $y = [int]($r.Top + $r.Height / 2)
  [GlobalClick]::SetCursorPos($x, $y) | Out-Null
  Start-Sleep -Milliseconds 150
  [GlobalClick]::mouse_event(0x0002, 0, 0, 0, [UIntPtr]::Zero)
  [GlobalClick]::mouse_event(0x0004, 0, 0, 0, [UIntPtr]::Zero)
  Write-Output "clicked id=$($target.Current.AutomationId) at $x,$y"
}
