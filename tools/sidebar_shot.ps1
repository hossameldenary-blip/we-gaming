param(
  [string]$Proc = 'WE-Gaming-2.6.13',
  [string]$Full = 'D:\WeGaming 4\release\app-main.png',
  [string]$Out = 'D:\WeGaming 4\release\sidebar.png'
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
public class ShotWin {
  public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumWindowsProc cb, IntPtr lp);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint pid);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowText(IntPtr hWnd, StringBuilder text, int max);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr hWnd, IntPtr hdc, uint flags);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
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
[ShotWin]::SetProcessDPIAware() | Out-Null

$procObj = Get-Process | Where-Object { $_.ProcessName -like "$Proc*" } | Select-Object -First 1
if (-not $procObj) { throw "process $Proc not found" }
$pidValue = [uint32]$procObj.Id
$handles = [ShotWin]::Handles($pidValue)
if ($handles.Count -eq 0) { throw 'no visible windows' }

function Find-Main {
  $best = [IntPtr]::Zero
  $bestArea = 0
  foreach ($h in $handles) {
    $r = [ShotWin]::Rect($h)
    $area = ($r.Right - $r.Left) * ($r.Bottom - $r.Top)
    if ($area -gt $bestArea) { $bestArea = $area; $best = $h }
  }
  return @($best, $bestArea)
}

function Has-Sidebar($h) {
  try {
    $el = [System.Windows.Automation.AutomationElement]::FromHandle($h)
    $desc = $el.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
    return [bool]($desc | Where-Object { $_.Current.AutomationId -like '*Sidebar*' -and $_.Current.AutomationId -notlike '*Nav*' } | Select-Object -First 1)
  } catch {
    return $false
  }
}

for ($i = 0; $i -lt 12; $i++) {
  $handles = [ShotWin]::Handles($pidValue)
  $mainInfo = Find-Main
  $main = $mainInfo[0]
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
    } catch {
      Write-Output "dialog skip: $($_.Exception.Message)"
    }
  }
  if (-not $clicked) { Start-Sleep -Milliseconds 1500 }
}

$handles = [ShotWin]::Handles($pidValue)
$mainInfo = Find-Main
$main = $mainInfo[0]
[ShotWin]::SetForegroundWindow($main) | Out-Null
Start-Sleep -Milliseconds 1000

$r = [ShotWin]::Rect($main)
$w = $r.Right - $r.Left
$hgt = $r.Bottom - $r.Top
$bmp = New-Object System.Drawing.Bitmap $w, $hgt
$g = [System.Drawing.Graphics]::FromImage($bmp)
$dc = $g.GetHdc()
[ShotWin]::PrintWindow($main, $dc, 2) | Out-Null
$g.ReleaseHdc($dc)
$g.Dispose()
$bmp.Save($Full, [System.Drawing.Imaging.ImageFormat]::Png)

$left = 0; $top = 0; $cw = 320; $ch = $hgt
try {
  $winEl = [System.Windows.Automation.AutomationElement]::FromHandle($main)
  $desc = $winEl.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
  $side = $desc | Where-Object { $_.Current.AutomationId -eq 'Sidebar' } | Select-Object -First 1
  if (-not $side) {
    $side = $desc | Where-Object { $_.Current.AutomationId -like '*Sidebar*' -and $_.Current.AutomationId -notlike '*Nav*' } | Select-Object -First 1
  }
  if ($side) {
    $sr = $side.Current.BoundingRectangle
    $left = [int]($sr.Left - $r.Left)
    $top = [int]($sr.Top - $r.Top)
    $cw = [int]$sr.Width
    $ch = [int]$sr.Height
    Write-Output ("sidebar rect {0},{1} {2}x{3}" -f $left, $top, $cw, $ch)
  } else {
    Write-Output 'sidebar element not found, cropping the right edge'
    $left = $w - 400; $cw = 400
  }
} catch {
  Write-Output "uia failed: $($_.Exception.Message)"
  $left = $w - 400; $cw = 400
}
if ($cw -le 0 -or $ch -le 0 -or $left -lt 0 -or $top -lt 0 -or ($left + $cw) -gt $w -or ($top + $ch) -gt $hgt) {
  $left = [Math]::Max(0, $w - 400); $top = 0; $cw = [Math]::Min(400, $w); $ch = $hgt
}
$crop = New-Object System.Drawing.Bitmap $cw, $ch
$gc = [System.Drawing.Graphics]::FromImage($crop)
$gc.DrawImage($bmp, (New-Object System.Drawing.Rectangle 0, 0, $cw, $ch), (New-Object System.Drawing.Rectangle $left, $top, $cw, $ch), [System.Drawing.GraphicsUnit]::Pixel)
$gc.Dispose()
$crop.Save($Out, [System.Drawing.Imaging.ImageFormat]::Png)
$crop.Dispose()
$bmp.Dispose()
Write-Output ("saved {0} {1}x{2} and {3}" -f $Full, $w, $hgt, $Out)
