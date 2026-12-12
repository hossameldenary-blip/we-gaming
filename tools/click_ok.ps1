Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class ClickOk {
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] public static extern void mouse_event(uint f, uint dx, uint dy, uint d, UIntPtr e);
}
"@
$root = [System.Windows.Automation.AutomationElement]::RootElement
$all = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
$ok = $all | Where-Object { $_.Current.Name -eq 'OK' -and $_.Current.ControlType.ProgrammaticName -eq 'ControlType.Button' } | Select-Object -First 1
if (-not $ok) { throw 'OK not found' }
$r = $ok.Current.BoundingRectangle
$x = [int]($r.Left + $r.Width / 2); $y = [int]($r.Top + $r.Height / 2)
[ClickOk]::SetCursorPos($x, $y) | Out-Null
[ClickOk]::mouse_event(0x0002, 0, 0, 0, [UIntPtr]::Zero)
[ClickOk]::mouse_event(0x0004, 0, 0, 0, [UIntPtr]::Zero)
Start-Sleep -Seconds 2
"clicked $x,$y"
Get-Process | Where-Object { $_.ProcessName -like 'WE-Gaming*' } | Select-Object Id,ProcessName,MainWindowTitle | Format-Table -AutoSize
