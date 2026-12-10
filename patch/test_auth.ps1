$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class Win32 {
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
}
"@

function Grab($name) {
  $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
  $bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)
  $out = "D:\WE-Gaming-Setup\patch\$name.png"
  $bmp.Save($out, [System.Drawing.Imaging.ImageFormat]::Png)
  $g.Dispose(); $bmp.Dispose()
  Write-Output "saved $out"
}

$exe = 'D:\WE-Gaming-Setup\app\WE-Gaming\WE-Gaming-patched.exe'
$work = 'D:\WE-Gaming-Setup\app\WE-Gaming'
$proc = Start-Process -FilePath $exe -WorkingDirectory $work -PassThru
Start-Sleep -Seconds 7
$proc.Refresh()
Write-Output ("PID={0} exited={1}" -f $proc.Id, $proc.HasExited)

[Win32]::ShowWindow($proc.MainWindowHandle, 9) | Out-Null
[Win32]::SetForegroundWindow($proc.MainWindowHandle) | Out-Null
Start-Sleep -Milliseconds 800

[System.Windows.Forms.SendKeys]::SendWait('wronguser')
Start-Sleep -Milliseconds 250
[System.Windows.Forms.SendKeys]::SendWait('{TAB}wrongpass')
Start-Sleep -Milliseconds 350
[System.Windows.Forms.SendKeys]::SendWait('{ENTER}')
Start-Sleep -Seconds 2
Grab '_auth_fail'

# The error box is a separate top-level window of the same process.
$all = Get-Process -Id $proc.Id -ErrorAction SilentlyContinue
if ($all) {
  [Win32]::SetForegroundWindow($all.MainWindowHandle) | Out-Null
  Start-Sleep -Milliseconds 300
  [System.Windows.Forms.SendKeys]::SendWait('{ENTER}')
  Start-Sleep -Milliseconds 600
}
Grab '_after_dismiss'

[System.Windows.Forms.SendKeys]::SendWait('{ESC}')
Start-Sleep -Seconds 2
$proc.Refresh()
Write-Output ("after-esc exited={0}" -f $proc.HasExited)
if (-not $proc.HasExited) { Stop-Process -Id $proc.Id -Force }
Write-Output 'done'
