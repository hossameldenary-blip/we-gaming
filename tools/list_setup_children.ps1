Add-Type @"
using System;
using System.Text;
using System.Runtime.InteropServices;
public class WinTree {
  public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumWindowsProc cb, IntPtr lp);
  [DllImport("user32.dll")] public static extern bool EnumChildWindows(IntPtr parent, EnumWindowsProc cb, IntPtr lp);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint pid);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowText(IntPtr hWnd, StringBuilder text, int max);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetClassName(IntPtr hWnd, StringBuilder text, int max);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
}
"@
$targets = Get-Process | Where-Object { $_.ProcessName -like 'WE-Gaming-Setup-TEST*' } | ForEach-Object { $_.Id }
$main = [IntPtr]::Zero
[WinTree]::EnumWindows({
  param($h, $l)
  $procId = 0
  [WinTree]::GetWindowThreadProcessId($h, [ref]$procId) | Out-Null
  if ($targets -contains $procId -and [WinTree]::IsWindowVisible($h)) {
    $sb = New-Object System.Text.StringBuilder 512
    [WinTree]::GetWindowText($h, $sb, 512) | Out-Null
    if ($sb.ToString() -like 'Setup - *') { $script:main = $h }
  }
  return $true
}, [IntPtr]::Zero) | Out-Null
"main=$main"
[WinTree]::EnumChildWindows($main, {
  param($h, $l)
  if ([WinTree]::IsWindowVisible($h)) {
    $t = New-Object System.Text.StringBuilder 512
    $c = New-Object System.Text.StringBuilder 256
    [WinTree]::GetWindowText($h, $t, 512) | Out-Null
    [WinTree]::GetClassName($h, $c, 256) | Out-Null
    $r = New-Object WinTree+RECT
    [WinTree]::GetWindowRect($h, [ref]$r) | Out-Null
    "hwnd=$h class=$c text=[$($t.ToString())] rect=$($r.Left),$($r.Top),$($r.Right),$($r.Bottom)"
  }
  return $true
}, [IntPtr]::Zero) | Out-Null
