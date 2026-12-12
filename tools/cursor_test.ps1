Add-Type @"
using System;
using System.Runtime.InteropServices;
public class CurTest {
  public struct POINT { public int X, Y; }
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] public static extern bool GetCursorPos(out POINT p);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
  [DllImport("user32.dll")] public static extern uint GetDpiForSystem();
}
"@
[CurTest]::SetProcessDPIAware() | Out-Null
Write-Output ("dpi=" + [CurTest]::GetDpiForSystem())
[CurTest]::SetCursorPos(1291, 759) | Out-Null
$p = New-Object CurTest+POINT
[CurTest]::GetCursorPos([ref]$p) | Out-Null
Write-Output ("cursor=" + $p.X + "," + $p.Y)
