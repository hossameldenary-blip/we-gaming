param([string]$Out = 'D:\WeGaming 4\release\win.png', [string]$Proc = 'WE-Gaming-2.6.8', [string]$TitleLike = '2.6.8')
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System;
using System.Text;
using System.Runtime.InteropServices;
public class WinCap {
  public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumWindowsProc cb, IntPtr lp);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint pid);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowText(IntPtr hWnd, StringBuilder text, int max);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
  [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr a, int x, int y, int cx, int cy, uint f);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
}
"@
[WinCap]::SetProcessDPIAware() | Out-Null
$targets = @(Get-Process | Where-Object { $_.ProcessName -like "$Proc*" } | ForEach-Object { $_.Id })
$found = [IntPtr]::Zero
[WinCap]::EnumWindows({
  param($h, $l)
  $procId = 0
  [WinCap]::GetWindowThreadProcessId($h, [ref]$procId) | Out-Null
  if ($targets -contains $procId -and [WinCap]::IsWindowVisible($h)) {
    $tb = New-Object System.Text.StringBuilder 512
    [WinCap]::GetWindowText($h, $tb, 512) | Out-Null
    if ($tb.ToString().Contains($TitleLike)) { $script:found = $h }
  }
  return $true
}, [IntPtr]::Zero) | Out-Null
if ($found -eq [IntPtr]::Zero) { throw "window with title containing $TitleLike not found" }
[WinCap]::SetWindowPos($found, [IntPtr](-1), 0, 0, 0, 0, 0x0003) | Out-Null
[WinCap]::SetForegroundWindow($found) | Out-Null
Start-Sleep -Milliseconds 700
$r = New-Object WinCap+RECT
[WinCap]::GetWindowRect($found, [ref]$r) | Out-Null
$w = $r.Right - $r.Left; $h2 = $r.Bottom - $r.Top
$bmp = New-Object System.Drawing.Bitmap $w, $h2
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen($r.Left, $r.Top, 0, 0, $bmp.Size)
$g.Dispose()
$bmp.Save($Out, [System.Drawing.Imaging.ImageFormat]::Png)
$bmp.Dispose()
Write-Output ("rect={0},{1} {2}x{3} saved" -f $r.Left, $r.Top, $w, $h2)
