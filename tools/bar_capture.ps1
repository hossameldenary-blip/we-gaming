param(
  [string]$Proc = 'WE-Gaming-2.6.14',
  [int]$Width = 1750,
  [int]$Height = 1050,
  [int]$CropTop = 190,
  [string]$Out = 'D:\WeGaming 4\release\topbar-1400.png'
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System;
using System.Collections;
using System.Runtime.InteropServices;
public class CapWin {
  public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumWindowsProc cb, IntPtr lp);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint pid);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr hWnd, IntPtr hdc, uint flags);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
  [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr a, int x, int y, int cx, int cy, uint f);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int cmd);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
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
[CapWin]::SetProcessDPIAware() | Out-Null

$procObj = Get-Process | Where-Object { $_.ProcessName -like "$Proc*" } | Select-Object -First 1
if (-not $procObj) { throw "process $Proc not found" }

$main = [IntPtr]::Zero
$root = [System.Windows.Automation.AutomationElement]::RootElement
$condPid = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ProcessIdProperty, $procObj.Id)
for ($k = 0; $k -lt 4; $k++) {
  $clicked = $false
  foreach ($w in $root.FindAll([System.Windows.Automation.TreeScope]::Children, $condPid)) {
    try {
      $desc = $w.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
      $btns = @($desc | Where-Object { $_.Current.ControlType.ProgrammaticName -eq 'ControlType.Button' })
      if ($btns.Count -eq 0) { continue }
      $inv = $null
      if ($btns[$btns.Count - 1].TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$inv)) {
        $inv.Invoke()
        Write-Output 'dismissed one dialog'
        $clicked = $true
        break
      }
    } catch { }
  }
  if (-not $clicked) { break }
  Start-Sleep -Milliseconds 1800
}
for ($try = 0; $try -lt 15; $try++) {
  foreach ($h in [CapWin]::Handles([uint32]$procObj.Id)) {
    try {
      $el = [System.Windows.Automation.AutomationElement]::FromHandle($h)
      $hit = $el.FindFirst([System.Windows.Automation.TreeScope]::Descendants,
        (New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::AutomationIdProperty, 'QApplication.MainWindow.GlassHolder.GlassRoot.GlassCard.QWidget.Sidebar')))
      if ($hit) { $main = $h; break }
    } catch { }
  }
  if ($main -ne [IntPtr]::Zero) { break }
  Start-Sleep -Milliseconds 1500
}
if ($main -eq [IntPtr]::Zero) { throw 'main window with sidebar not found' }

[CapWin]::ShowWindow($main, 9) | Out-Null
Start-Sleep -Milliseconds 500
[CapWin]::SetWindowPos($main, [IntPtr](-1), 0, 0, $Width, $Height, 0x0040) | Out-Null
Start-Sleep -Milliseconds 1600
[CapWin]::SetForegroundWindow($main) | Out-Null
Start-Sleep -Milliseconds 800

$r = [CapWin]::Rect($main)
$w = $r.Right - $r.Left
$hgt = $r.Bottom - $r.Top
$bmp = New-Object System.Drawing.Bitmap $w, $hgt
$g = [System.Drawing.Graphics]::FromImage($bmp)
$dc = $g.GetHdc()
[CapWin]::PrintWindow($main, $dc, 2) | Out-Null
$g.ReleaseHdc($dc)
$g.Dispose()

$ch = [Math]::Min($CropTop, $hgt)
$crop = New-Object System.Drawing.Bitmap $w, $ch
$gc = [System.Drawing.Graphics]::FromImage($crop)
$gc.DrawImage($bmp, (New-Object System.Drawing.Rectangle 0, 0, $w, $ch), (New-Object System.Drawing.Rectangle 0, 0, $w, $ch), [System.Drawing.GraphicsUnit]::Pixel)
$gc.Dispose()
$crop.Save($Out, [System.Drawing.Imaging.ImageFormat]::Png)
$crop.Dispose()
$bmp.Dispose()
Write-Output ("saved {0} window {1}x{2}" -f $Out, $w, $hgt)
