param([string]$Proc = 'WE-Gaming-2.6.8')
Add-Type @"
using System;
using System.Text;
using System.Runtime.InteropServices;
public class EnumWins {
  public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumWindowsProc cb, IntPtr lp);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint pid);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetClassName(IntPtr hWnd, StringBuilder text, int max);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowText(IntPtr hWnd, StringBuilder text, int max);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
  public struct RECT { public int Left, Top, Right, Bottom; }
}
"@
$targets = @(Get-Process | Where-Object { $_.ProcessName -like "$Proc*" } | ForEach-Object { $_.Id })
$list = New-Object System.Collections.ArrayList
[EnumWins]::EnumWindows({
  param($h, $l)
  $procId = 0
  [EnumWins]::GetWindowThreadProcessId($h, [ref]$procId) | Out-Null
  if ($targets -contains $procId -and [EnumWins]::IsWindowVisible($h)) {
    $cb = New-Object System.Text.StringBuilder 256
    [EnumWins]::GetClassName($h, $cb, 256) | Out-Null
    $tb = New-Object System.Text.StringBuilder 512
    [EnumWins]::GetWindowText($h, $tb, 512) | Out-Null
    $r = New-Object EnumWins+RECT
    [EnumWins]::GetWindowRect($h, [ref]$r) | Out-Null
    [void]$list.Add([pscustomobject]@{hwnd=$h; class=$cb.ToString(); title=$tb.ToString(); rect="$($r.Left),$($r.Top),$($r.Right-$r.Left)x$($r.Bottom-$r.Top)"})
  }
  return $true
}, [IntPtr]::Zero) | Out-Null
$list | Format-List
