$ErrorActionPreference = 'Stop'
$exe = 'D:\WE-Gaming-Setup\app\WE-Gaming\WE-Gaming-patched.exe'
$work = 'D:\WE-Gaming-Setup\app\WE-Gaming'
$proc = Start-Process -FilePath $exe -WorkingDirectory $work -PassThru
Start-Sleep -Seconds 6
$proc.Refresh()
Write-Output ("PID={0} HasExited={1} Title='{2}'" -f $proc.Id, $proc.HasExited, $proc.MainWindowTitle)
if (-not $proc.HasExited) {
    Add-Type -AssemblyName System.Windows.Forms
    Start-Sleep -Seconds 2
    $bounds = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
    $bmp = New-Object System.Drawing.Bitmap $bounds.Width, $bounds.Height
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.CopyFromScreen($bounds.Location, [System.Drawing.Point]::Empty, $bounds.Size)
    $out = 'D:\WE-Gaming-Setup\patch\_patched_screen.png'
    $bmp.Save($out, [System.Drawing.Imaging.ImageFormat]::Png)
    $g.Dispose(); $bmp.Dispose()
    Write-Output "saved $out"
}
