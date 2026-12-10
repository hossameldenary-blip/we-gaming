$ErrorActionPreference = 'Stop'
Set-Location 'D:\WeGaming 4\packaging'
$iscc = Join-Path $env:LOCALAPPDATA 'Programs\Inno Setup 6\ISCC.exe'
& $iscc /Q 'WE-Gaming-4.iss' | Out-File -Encoding utf8 'D:\WeGaming 4\patch\iscc-glass.log'
Write-Output ("exit=" + $LASTEXITCODE)
Get-Content 'D:\WeGaming 4\patch\iscc-glass.log' -Tail 4
Get-ChildItem 'D:\WeGaming 4\installer' | ForEach-Object { Write-Output ("{0}  {1}  {2}" -f $_.Name, $_.Length, $_.LastWriteTime) }
