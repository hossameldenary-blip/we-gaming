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

$test = 'D:\WE-Gaming-Setup\_install-check'
if (Test-Path $test) { Remove-Item $test -Recurse -Force }

Start-Process -FilePath 'D:\WE-Gaming-Setup\release\WE-Gaming-5-Setup.exe' `
  -ArgumentList '/PORTABLE=1', '/SILENT', "/DIR=$test\app", '/TASKS=shopdata' -Wait

$exe = "$test\app\WE-Gaming.exe"
Write-Output ("installed exe: " + (Test-Path $exe) + "  size=" + (Get-Item $exe).Length)

$proc = Start-Process -FilePath $exe -WorkingDirectory "$test\app" -PassThru
Start-Sleep -Seconds 8
$proc.Refresh()
Write-Output ("PID={0} exited={1} title='{2}'" -f $proc.Id, $proc.HasExited, $proc.MainWindowTitle)

[Win32]::ShowWindow($proc.MainWindowHandle, 9) | Out-Null
[Win32]::SetForegroundWindow($proc.MainWindowHandle) | Out-Null
Start-Sleep -Milliseconds 800

$b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
$bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)
$bmp.Save('D:\WE-Gaming-Setup\patch\_installed_login.png', [System.Drawing.Imaging.ImageFormat]::Png)
$g.Dispose(); $bmp.Dispose()
Write-Output 'saved D:\WE-Gaming-Setup\patch\_installed_login.png'

Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 2
Write-Output 'done'
