param([string]$Out = 'D:\WeGaming 4\release\dialog.png', [string]$Proc = 'WE-Gaming-2.6.8', [string]$Class = 'WhatsNewDialog')
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System;
using System.Text;
using System.Runtime.InteropServices;
public class DlgCap {
  public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumWindowsProc cb, IntPtr lp);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint pid);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetClassName(IntPtr hWnd, StringBuilder text, int max);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr hWnd, IntPtr hdc, uint flags);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
}
"@
[DlgCap]::SetProcessDPIAware() | Out-Null
$targets = @(Get-Process | Where-Object { $_.ProcessName -like "$Proc*" } | ForEach-Object { $_.Id })
$found = [IntPtr]::Zero
[DlgCap]::EnumWindows({
  param($h, $l)
  $procId = 0
  [DlgCap]::GetWindowThreadProcessId($h, [ref]$procId) | Out-Null
  if ($targets -contains $procId -and [DlgCap]::IsWindowVisible($h)) {
    $cb = New-Object System.Text.StringBuilder 256
    [DlgCap]::GetClassName($h, $cb, 256) | Out-Null
    if ($cb.ToString() -eq $Class) { $script:found = $h }
  }
  return $true
}, [IntPtr]::Zero) | Out-Null
if ($found -eq [IntPtr]::Zero) { throw "window class $Class not found" }
$r = New-Object DlgCap+RECT
[DlgCap]::GetWindowRect($found, [ref]$r) | Out-Null
$w = $r.Right - $r.Left; $h = $r.Bottom - $r.Top
$bmp = New-Object System.Drawing.Bitmap $w, $h
$g = [System.Drawing.Graphics]::FromImage($bmp)
$dc = $g.GetHdc()
[DlgCap]::PrintWindow($found, $dc, 2) | Out-Null
$g.ReleaseHdc($dc); $g.Dispose()
$bmp.Save($Out, [System.Drawing.Imaging.ImageFormat]::Png)
$bmp.Dispose()
Write-Output "$Class rect=${w}x${h} saved"
