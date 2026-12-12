Add-Type -AssemblyName System.Drawing
$size = 96
$bmp = New-Object System.Drawing.Bitmap $size, $size
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::HighQuality
$g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
$g.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::HighQuality
$g.Clear([System.Drawing.Color]::FromArgb(16, 18, 20))
$ico = New-Object System.Drawing.Icon('D:\WeGaming 4\WE-Gaming\_internal\hossgaming\assets\icons\we-gaming.ico', 64, 64)
$icon = $ico.ToBitmap()
$g.DrawImage($icon, 16, 16, 64, 64)
$icon.Dispose()
$ico.Dispose()
$g.Dispose()
$bmp.Save('D:\WeGaming 4\installer\we-gaming-logo.bmp', [System.Drawing.Imaging.ImageFormat]::Bmp)
$bmp.Dispose()
