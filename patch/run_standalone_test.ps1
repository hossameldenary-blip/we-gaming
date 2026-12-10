$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms

$exe  = 'D:\WeGaming 4\WE-Gaming\WE-Gaming.exe'
$work = 'D:\WeGaming 4\WE-Gaming'
$own  = Join-Path $work 'data'
$shared = Join-Path $env:LOCALAPPDATA 'HossGaming\data'

function Snap($label) {
    Write-Output "--- $label"
    foreach ($dir in @($own, $shared)) {
        if (Test-Path $dir) {
            Get-ChildItem $dir -File | ForEach-Object {
                Write-Output ("  {0}  {1}  {2}" -f $_.Name, $_.Length, $_.LastWriteTime.ToString('HH:mm:ss'))
            }
        } else {
            Write-Output "  (missing) $dir"
        }
    }
}

Snap 'BEFORE'
$before = Get-Item (Join-Path $shared 'hossgaming.db')
$beforeWrite = $before.LastWriteTime

$proc = Start-Process -FilePath $exe -WorkingDirectory $work -PassThru
Start-Sleep -Seconds 8
$proc.Refresh()
Write-Output ("PID={0} HasExited={1} Title='{2}'" -f $proc.Id, $proc.HasExited, $proc.MainWindowTitle)
if ($proc.HasExited -or $proc.MainWindowTitle -notmatch '\u062a\u0633\u062c\u064a\u0644 \u0627\u0644\u062f\u062e\u0648\u0644|Sign in') {
    if (-not $proc.HasExited) { Stop-Process -Id $proc.Id -Force }
    throw 'The executable did not reach its sign-in screen.'
}

if (-not $proc.HasExited) {
    $bounds = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
    $bmp = New-Object System.Drawing.Bitmap $bounds.Width, $bounds.Height
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.CopyFromScreen($bounds.Location, [System.Drawing.Point]::Empty, $bounds.Size)
    $out = 'D:\WeGaming 4\patch\_standalone_login.png'
    $bmp.Save($out, [System.Drawing.Imaging.ImageFormat]::Png)
    $g.Dispose(); $bmp.Dispose()
    Write-Output "saved $out"
    Stop-Process -Id $proc.Id -Force
    Write-Output 'process stopped'
}

Start-Sleep -Seconds 2
Snap 'AFTER'
$afterWrite = (Get-Item (Join-Path $shared 'hossgaming.db')).LastWriteTime
Write-Output ("shared db before={0} after={1} changed={2}" -f $beforeWrite.ToString('HH:mm:ss'), $afterWrite.ToString('HH:mm:ss'), ($beforeWrite -ne $afterWrite))
