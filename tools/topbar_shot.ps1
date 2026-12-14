param(
  [string]$Proc = 'WE-Gaming-2.6.14',
  [int]$Width = 1400,
  [string]$Out = 'D:\WeGaming 4\release\topbar-1400.png',
  [int]$CropTop = 0,
  [switch]$NoResize
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System;
using System.Text;
using System.Collections;
using System.Runtime.InteropServices;
public class BarWin {
  public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumWindowsProc cb, IntPtr lp);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint pid);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr hWnd, IntPtr hdc, uint flags);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
  [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr a, int x, int y, int cx, int cy, uint f);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int cmd);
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
[BarWin]::SetProcessDPIAware() | Out-Null

$procObj = Get-Process | Where-Object { $_.ProcessName -like "$Proc*" } | Select-Object -First 1
if (-not $procObj) { throw "process $Proc not found" }
$handles = [BarWin]::Handles([uint32]$procObj.Id)
if ($handles.Count -eq 0) { throw 'no visible windows' }

$main = [IntPtr]::Zero

function Has-Sidebar($h) {
  try {
    $el = [System.Windows.Automation.AutomationElement]::FromHandle($h)
    $desc = $el.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
    return [bool]($desc | Where-Object { $_.Current.AutomationId -eq 'Sidebar' } | Select-Object -First 1)
  } catch { return $false }
}

for ($i = 0; $i -lt 12; $i++) {
  $handles = [BarWin]::Handles([uint32]$procObj.Id)
  $bestArea = 0
  $main = [IntPtr]::Zero
  foreach ($h in $handles) {
    $r = [BarWin]::Rect($h)
    $area = ($r.Right - $r.Left) * ($r.Bottom - $r.Top)
    if ($area -gt $bestArea) { $bestArea = $area; $main = $h }
  }
  foreach ($h in $handles) { if (Has-Sidebar $h) { $main = $h; break } }
  if ($main -ne [IntPtr]::Zero -and (Has-Sidebar $main)) { break }
  $clicked = $false
  foreach ($h in $handles) {
    try {
      $el = [System.Windows.Automation.AutomationElement]::FromHandle($h)
      $desc = $el.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
      $buttons = @($desc | Where-Object { $_.Current.ControlType.ProgrammaticName -eq 'ControlType.Button' })
      if ($buttons.Count -eq 0) { continue }
      $btn = $buttons[$buttons.Count - 1]
      $inv = $null
      if ($btn.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$inv)) {
        $inv.Invoke()
        Write-Output 'dismissed one dialog'
        $clicked = $true
        Start-Sleep -Milliseconds 2000
        break
      }
    } catch { }
  }
  if (-not $clicked) { Start-Sleep -Milliseconds 1500 }
}
$handles = [BarWin]::Handles([uint32]$procObj.Id)
foreach ($h in $handles) { if (Has-Sidebar $h) { $main = $h; break } }
if ($main -eq [IntPtr]::Zero) { throw 'main window not found' }
Write-Output ('main window {0}' -f $main)

if (-not $NoResize) {
  [BarWin]::ShowWindow($main, 9) | Out-Null   # SW_RESTORE
  Start-Sleep -Milliseconds 400
  $r = [BarWin]::Rect($main)
  $height = $r.Bottom - $r.Top
  if ($height -lt 600) { $height = 1050 }
  [BarWin]::SetWindowPos($main, [IntPtr]::Zero, 0, 0, $Width, $height, 0x0004) | Out-Null
  Start-Sleep -Milliseconds 1200
}
[BarWin]::SetForegroundWindow($main) | Out-Null
Start-Sleep -Milliseconds 600

$r = [BarWin]::Rect($main)
$w = $r.Right - $r.Left
$hgt = $r.Bottom - $r.Top
$bmp = New-Object System.Drawing.Bitmap $w, $hgt
$g = [System.Drawing.Graphics]::FromImage($bmp)
$dc = $g.GetHdc()
[BarWin]::PrintWindow($main, $dc, 2) | Out-Null
$g.ReleaseHdc($dc)
$g.Dispose()

if ($CropTop -gt 0) {
  $ch = [Math]::Min($CropTop, $hgt)
  $crop = New-Object System.Drawing.Bitmap $w, $ch
  $gc = [System.Drawing.Graphics]::FromImage($crop)
  $gc.DrawImage($bmp, (New-Object System.Drawing.Rectangle 0, 0, $w, $ch), (New-Object System.Drawing.Rectangle 0, 0, $w, $ch), [System.Drawing.GraphicsUnit]::Pixel)
  $gc.Dispose()
  $crop.Save($Out, [System.Drawing.Imaging.ImageFormat]::Png)
  $crop.Dispose()
} else {
  $bmp.Save($Out, [System.Drawing.Imaging.ImageFormat]::Png)
}
$bmp.Dispose()
Write-Output ("saved {0} window {1}x{2}" -f $Out, $w, $hgt)
