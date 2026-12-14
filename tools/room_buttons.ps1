param(
  [string]$ExePath = 'D:\WeGaming 4\WE-Gaming\WE-Gaming-2.6.14.exe',
  [string]$Out = 'D:\WeGaming 4\release\room-buttons.txt'
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type @"
using System;
using System.Collections;
using System.Runtime.InteropServices;
public class BtnDump {
  public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumWindowsProc cb, IntPtr lp);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint pid);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
  public static ArrayList Handles(uint pid) {
    ArrayList list = new ArrayList();
    EnumWindows(new EnumWindowsProc((h, l) => {
      uint owner = 0;
      GetWindowThreadProcessId(h, out owner);
      if (owner == pid && IsWindowVisible(h)) { list.Add(h); }
      return true;
    }), IntPtr.Zero);
    return list;
  }
  public static RECT Rect(IntPtr h) { RECT r; GetWindowRect(h, out r); return r; }
}
"@
$procIds = @(Get-Process | Where-Object { $_.Path -eq $ExePath } | ForEach-Object { [uint32]$_.Id })
if ($procIds.Count -eq 0) { throw "process for $ExePath not found" }
$main = [IntPtr]::Zero
$best = 0
foreach ($pid_ in $procIds) {
  foreach ($h in [BtnDump]::Handles($pid_)) {
    $r = [BtnDump]::Rect($h)
    $area = ($r.Right - $r.Left) * ($r.Bottom - $r.Top)
    if ($area -gt $best) { $best = $area; $main = $h }
  }
}
if ($main -eq [IntPtr]::Zero) { throw 'app window not found' }
$el = [System.Windows.Automation.AutomationElement]::FromHandle($main)
$cond = New-Object System.Windows.Automation.PropertyCondition(
  [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
  [System.Windows.Automation.ControlType]::Button)
$btns = $el.FindAll([System.Windows.Automation.TreeScope]::Descendants, $cond)
$lines = @()
foreach ($b in $btns) {
  $r = $b.Current.BoundingRectangle
  $lines += ("{0} | id='{1}' | {2},{3} {4}x{5}" -f $b.Current.Name, $b.Current.AutomationId, [int]$r.Left, [int]$r.Top, [int]$r.Width, [int]$r.Height)
}
[System.IO.File]::WriteAllLines($Out, $lines, (New-Object System.Text.UTF8Encoding $false))
Write-Output ("wrote {0} buttons to {1}" -f $btns.Count, $Out)
