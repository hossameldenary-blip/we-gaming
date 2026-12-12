Add-Type @"
using System;
using System.Text;
using System.Runtime.InteropServices;
public class Diag {
  public struct POINT { public int X, Y; }
  public struct RECT { public int Left, Top, Right, Bottom; }
  [DllImport("user32.dll")] public static extern IntPtr WindowFromPoint(POINT p);
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, StringBuilder t, int n);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetClassName(IntPtr h, StringBuilder t, int n);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
}
"@
[Diag]::SetProcessDPIAware() | Out-Null
function Describe([IntPtr]$h) {
  $sb = New-Object System.Text.StringBuilder 512
  [Diag]::GetWindowText($h, $sb, 512) | Out-Null
  $cb = New-Object System.Text.StringBuilder 256
  [Diag]::GetClassName($h, $cb, 256) | Out-Null
  $pid = 0
  [Diag]::GetWindowThreadProcessId($h, [ref]$pid) | Out-Null
  $r = New-Object Diag+RECT
  [Diag]::GetWindowRect($h, [ref]$r) | Out-Null
  Write-Output ("hwnd=$h pid=$pid visible=$([Diag]::IsWindowVisible($h)) title=[$($sb.ToString())] class=[$($cb.ToString())] rect=$($r.Left),$($r.Top),$($r.Right),$($r.Bottom) size=$($r.Right-$r.Left)x$($r.Bottom-$r.Top)")
}
$fg = [Diag]::GetForegroundWindow()
Write-Output "FOREGROUND:"; Describe $fg
$p = New-Object Diag+POINT
$p.X = 1073; $p.Y = 577
$h = [Diag]::WindowFromPoint($p)
Write-Output "AT 1073,577:"; Describe $h
$p.X = 1291; $p.Y = 759
$h2 = [Diag]::WindowFromPoint($p)
Write-Output "AT 1291,759:"; Describe $h2
