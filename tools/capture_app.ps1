param([string]$Out = 'D:\WeGaming 4\release\app-now.png', [string]$Proc = 'WE-Gaming-2.6.8')
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System;
using System.Text;
using System.Runtime.InteropServices;
public class AppCap {
  public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumWindowsProc cb, IntPtr lp);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint pid);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowText(IntPtr hWnd, StringBuilder text, int max);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr hWnd, IntPtr hdc, uint flags);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
}
"@
[AppCap]::SetProcessDPIAware() | Out-Null
$targets = @(Get-Process | Where-Object { $_.ProcessName -like "$Proc*" } | ForEach-Object { $_.Id })
$found = [IntPtr]::Zero
$foundTitle = ''
[AppCap]::EnumWindows({
  param($h, $l)
  $procId = 0
  [AppCap]::GetWindowThreadProcessId($h, [ref]$procId) | Out-Null
  if ($targets -contains $procId -and [AppCap]::IsWindowVisible($h)) {
    $sb = New-Object System.Text.StringBuilder 512
    [AppCap]::GetWindowText($h, $sb, 512) | Out-Null
    if ($sb.ToString().Length -gt 0) {
      $script:found = $h
      $script:foundTitle = $sb.ToString()
    }
  }
  return $true
}, [IntPtr]::Zero) | Out-Null
if ($found -eq [IntPtr]::Zero) { throw 'app window not found' }
$r = New-Object AppCap+RECT
[AppCap]::GetWindowRect($found, [ref]$r) | Out-Null
$w = $r.Right - $r.Left
$hgt = $r.Bottom - $r.Top
$bmp = New-Object System.Drawing.Bitmap $w, $hgt
$g = [System.Drawing.Graphics]::FromImage($bmp)
$dc = $g.GetHdc()
[AppCap]::PrintWindow($found, $dc, 2) | Out-Null
$g.ReleaseHdc($dc)
$g.Dispose()
$bmp.Save($Out, [System.Drawing.Imaging.ImageFormat]::Png)
$bmp.Dispose()
Write-Output ("title='{0}' rect={1}x{2} saved" -f $foundTitle, $w, $hgt)
