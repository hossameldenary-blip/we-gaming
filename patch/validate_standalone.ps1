$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms

$setup = 'D:\WeGaming 4\installer\WE-Gaming-Setup.exe'
$dest  = 'D:\WeGaming 4\_install-check'
$data  = Join-Path $dest 'data'
$shared = Join-Path $env:LOCALAPPDATA 'HossGaming\data\hossgaming.db'
$sharedBefore = (Get-Item $shared).LastWriteTime

if (Test-Path $dest) { Remove-Item $dest -Recurse -Force }

$setupArgs = @('/PORTABLE=1', '/SILENT', ('/DIR="' + $dest + '"'), '/NOICONS')
$p = Start-Process -FilePath $setup -ArgumentList $setupArgs -Wait -PassThru
Write-Output ("installer exit={0}" -f $p.ExitCode)
Write-Output ("data folder exists={0}" -f (Test-Path $data))
Get-ChildItem $data -File | ForEach-Object { Write-Output ("  {0} {1}" -f $_.Name, $_.Length) }

$exe = Join-Path $dest 'WE-Gaming.exe'
$proc = Start-Process -FilePath $exe -WorkingDirectory $dest -PassThru
Start-Sleep -Seconds 9
$proc.Refresh()
Write-Output ("PID={0} HasExited={1}" -f $proc.Id, $proc.HasExited)
if ($proc.HasExited -or $proc.MainWindowTitle -notmatch '\u0623\u0648\u0644 \u062a\u0634\u063a\u064a\u0644|First run') {
    if (-not $proc.HasExited) { Stop-Process -Id $proc.Id -Force }
    throw 'The installed executable did not reach its first-run owner screen.'
}

$bounds = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
$bmp = New-Object System.Drawing.Bitmap $bounds.Width, $bounds.Height
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen($bounds.Location, [System.Drawing.Point]::Empty, $bounds.Size)
$bmp.Save('D:\WeGaming 4\patch\_installed_standalone.png', [System.Drawing.Imaging.ImageFormat]::Png)
$g.Dispose(); $bmp.Dispose()

if (-not $proc.HasExited) { Stop-Process -Id $proc.Id -Force }
Start-Sleep -Seconds 2
Get-ChildItem $data -File | ForEach-Object { Write-Output ("  after {0} {1}" -f $_.Name, $_.Length) }
$sharedAfter = (Get-Item $shared).LastWriteTime
Write-Output ("shared db changed={0}" -f ($sharedBefore -ne $sharedAfter))
