param(
  [string]$ExePath = 'D:\WeGaming 4\WE-Gaming\WE-Gaming-2.6.14.exe',
  [string]$Out = 'D:\WeGaming 4\release\room-detail.png',
  [int]$Width = 1750,
  [int]$Height = 1120,
  [string]$ClickName = 'تفاصيل',
  [string]$ClickPoint = '',
  [switch]$Back,
  [switch]$SkipLogin
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System;
using System.Collections;
using System.Runtime.InteropServices;
public class RoomCap {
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
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] public static extern void mouse_event(uint f, uint dx, uint dy, uint d, UIntPtr e);
  public static void MouseClick() {
    mouse_event(0x0002, 0, 0, 0, UIntPtr.Zero);
    mouse_event(0x0004, 0, 0, 0, UIntPtr.Zero);
  }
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
[RoomCap]::SetProcessDPIAware() | Out-Null

$procIds = @(Get-Process | Where-Object { $_.Path -eq $ExePath } | ForEach-Object { [uint32]$_.Id })
if ($procIds.Count -eq 0) { throw "process for $ExePath not found" }
$root = [System.Windows.Automation.AutomationElement]::RootElement

# --- main window (the one that owns the sidebar) -------------------------
function Find-Main {
  $best = 0
  $found = [IntPtr]::Zero
  $sideBest = 0
  $sideFound = [IntPtr]::Zero
  foreach ($pid_ in $procIds) {
    foreach ($h in [RoomCap]::Handles($pid_)) {
      $r = [RoomCap]::Rect($h)
      $area = ($r.Right - $r.Left) * ($r.Bottom - $r.Top)
      if ($area -gt $best) { $best = $area; $found = $h }
      try {
        $el = [System.Windows.Automation.AutomationElement]::FromHandle($h)
        $hit = $el.FindFirst([System.Windows.Automation.TreeScope]::Descendants,
          (New-Object System.Windows.Automation.PropertyCondition(
            [System.Windows.Automation.AutomationElement]::AutomationIdProperty,
            'QApplication.MainWindow.GlassHolder.GlassRoot.GlassCard.QWidget.Sidebar')))
        if ($hit -and $area -gt $sideBest) { $sideBest = $area; $sideFound = $h }
      } catch { }
    }
  }
  if ($sideFound -ne [IntPtr]::Zero) { return $sideFound }
  return $found
}

$main = [IntPtr]::Zero
for ($try = 0; $try -lt 30; $try++) {
  $main = Find-Main
  if ($main -ne [IntPtr]::Zero) {
    $r = [RoomCap]::Rect($main)
    # نافذة مصغّرة بتبان 199x34، فبنقبل أي حجم وبعدين بنرجّعها ونظبط المقاس.
    if ((($r.Right - $r.Left) * ($r.Bottom - $r.Top)) -gt 2000) { break }
  }
  $main = [IntPtr]::Zero
  Start-Sleep -Milliseconds 1000
}
if ($main -eq [IntPtr]::Zero) { throw 'app window not found' }
[RoomCap]::ShowWindow($main, 9) | Out-Null

# --- login (only on the login screen) ------------------------------------
function Find-By($root, $suffix) {
  $all = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants,
    [System.Windows.Automation.Condition]::TrueCondition)
  return ($all | Where-Object { $_.Current.AutomationId -like "*$suffix" } | Select-Object -First 1)
}
if (-not $SkipLogin) {
  $probe = [System.Windows.Automation.AutomationElement]::FromHandle($main)
  $user = Find-By $probe 'LoginUsername'
  if ($user) {
    $pass = Find-By $probe 'LoginPassword'
    $submit = Find-By $probe 'LoginSubmit'
    # فاضي الأول: الحقل بيفضل شايل اللي اتكتب قبل كده والسطر بيطلع «hossam0».
    $userVp = $user.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern)
    $userVp.SetValue('')
    Start-Sleep -Milliseconds 250
    $userVp.SetValue('hossam')
    $passVp = $pass.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern)
    $passVp.SetValue('')
    Start-Sleep -Milliseconds 150
    $passVp.SetValue('0000')
    Start-Sleep -Milliseconds 400
    Write-Output ("user field = '{0}'" -f $userVp.Current.Value)
    $inv = $null
    if ($submit.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$inv)) {
      $inv.Invoke()
    } else {
      $r = $submit.Current.BoundingRectangle
      [RoomCap]::SetForegroundWindow($main) | Out-Null
      [RoomCap]::SetCursorPos([int]($r.Left + $r.Width / 2), [int]($r.Top + $r.Height / 2)) | Out-Null
      [RoomCap]::MouseClick()
    }
    Write-Output 'login submitted'
    Start-Sleep -Milliseconds 3500
  }
}

# --- dismiss any leftover dialog («تم» / last button) --------------------
# النافذة الرئيسية بتتبدل بعد الدخول، فبنلاقيها من جديد بعده.
$main = Find-Main
for ($k = 0; $k -lt 4; $k++) {
  $done = $false
  foreach ($pid_ in $procIds) {
    foreach ($h in [RoomCap]::Handles($pid_)) {
      if ($h -eq $main) { continue }
      try {
        $win = [System.Windows.Automation.AutomationElement]::FromHandle($h)
        $cond = New-Object System.Windows.Automation.PropertyCondition(
          [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
          [System.Windows.Automation.ControlType]::Button)
        $btns = @($win.FindAll([System.Windows.Automation.TreeScope]::Descendants, $cond))
        if ($btns.Count -eq 0) { continue }
        # بس الأزرار المعروفة — أي زرار تاني ممكن يكون «تسجيل الخروج» أو «إغلاق».
        $pick = $btns | Where-Object { $_.Current.Name -eq 'تم' -or $_.Current.Name -eq 'ابدأ الاستخدام' } | Select-Object -First 1
        if (-not $pick) { continue }
        $inv = $null
        if ($pick.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$inv)) {
          $inv.Invoke()
          Write-Output ("dismissed dialog via '{0}'" -f $pick.Current.Name)
          $done = $true
        }
      } catch { }
      if ($done) { break }
    }
    if ($done) { break }
  }
  if (-not $done) { break }
  Start-Sleep -Milliseconds 1200
}
$main = Find-Main

# --- size the window, then click the requested control -------------------
[RoomCap]::SetWindowPos($main, [IntPtr](-1), 0, 0, $Width, $Height, 0x0040) | Out-Null
Start-Sleep -Milliseconds 1500
[RoomCap]::SetForegroundWindow($main) | Out-Null
Start-Sleep -Milliseconds 500

if ($Back) {
  $el = [System.Windows.Automation.AutomationElement]::FromHandle($main)
  $cond = New-Object System.Windows.Automation.PropertyCondition(
    [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
    [System.Windows.Automation.ControlType]::Button)
  $buttons = $el.FindAll([System.Windows.Automation.TreeScope]::Descendants, $cond)
  $backBtn = $buttons | Where-Object { $_.Current.Name -like '*الرجوع*' } | Select-Object -First 1
  if ($backBtn) {
    $inv = $null
    if ($backBtn.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$inv)) { $inv.Invoke() }
    Write-Output 'went back to the dashboard'
    Start-Sleep -Milliseconds 2000
  }
}

if ($ClickPoint) {
  $parts = $ClickPoint.Split(',')
  [RoomCap]::SetForegroundWindow($main) | Out-Null
  [RoomCap]::SetCursorPos([int]$parts[0], [int]$parts[1]) | Out-Null
  Start-Sleep -Milliseconds 200
  [RoomCap]::MouseClick()
  Write-Output ("clicked point {0}" -f $ClickPoint)
  Start-Sleep -Milliseconds 2500
}

if ($ClickName) {
  $el = [System.Windows.Automation.AutomationElement]::FromHandle($main)
  $cond = New-Object System.Windows.Automation.PropertyCondition(
    [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
    [System.Windows.Automation.ControlType]::Button)
  $buttons = $el.FindAll([System.Windows.Automation.TreeScope]::Descendants, $cond)
  $target = $buttons | Where-Object { $_.Current.Name -eq $ClickName } | Select-Object -First 1
  if (-not $target) {
    $names = @($buttons | ForEach-Object { $_.Current.Name }) -join ' / '
    throw "control '$ClickName' not found (have: $names)"
  }
  $inv = $null
  if ($target.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$inv)) {
    $inv.Invoke()
  } else {
    $r = $target.Current.BoundingRectangle
    [RoomCap]::SetForegroundWindow($main) | Out-Null
    [RoomCap]::SetCursorPos([int]($r.Left + $r.Width / 2), [int]($r.Top + $r.Height / 2)) | Out-Null
    [RoomCap]::MouseClick()
  }
  Write-Output ("clicked '{0}'" -f $ClickName)
  Start-Sleep -Milliseconds 2500
}

# --- capture -------------------------------------------------------------
# النافذة الرئيسية بتتبدل بعد الدخول، فبنلاقيها من جديد قبل التصوير.
for ($try = 0; $try -lt 10; $try++) {
  $candidate = Find-Main
  if ($candidate -ne [IntPtr]::Zero) {
    # مصغّرة أو مكبّرة، بنرجّعها عادي وبعدين بنشد مقاسها.
    [RoomCap]::ShowWindow($candidate, 9) | Out-Null
    [RoomCap]::SetWindowPos($candidate, [IntPtr](-1), 0, 0, $Width, $Height, 0x0040) | Out-Null
    Start-Sleep -Milliseconds 1200
    $r = [RoomCap]::Rect($candidate)
    if (($r.Right - $r.Left) -gt 200 -and ($r.Bottom - $r.Top) -gt 200) { $main = $candidate; break }
  }
  Start-Sleep -Milliseconds 800
}
[RoomCap]::SetForegroundWindow($main) | Out-Null
Start-Sleep -Milliseconds 600
$r = [RoomCap]::Rect($main)
$w = $r.Right - $r.Left
$hgt = $r.Bottom - $r.Top
$bmp = New-Object System.Drawing.Bitmap $w, $hgt
$g = [System.Drawing.Graphics]::FromImage($bmp)
$dc = $g.GetHdc()
[RoomCap]::PrintWindow($main, $dc, 2) | Out-Null
$g.ReleaseHdc($dc)
$g.Dispose()
$bmp.Save($Out, [System.Drawing.Imaging.ImageFormat]::Png)
$bmp.Dispose()
Write-Output ("saved {0} window {1}x{2}" -f $Out, $w, $hgt)
