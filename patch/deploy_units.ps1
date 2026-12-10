$ErrorActionPreference = "Stop"
$live = "D:\WeGaming 4\WE-Gaming\WE-Gaming.exe"
$appdata = "$env:LOCALAPPDATA\Programs\WE Gaming 4\WE-Gaming.exe"
$patched = "D:\WeGaming 4\patch\WE-Gaming-patched.exe"
$backup = "D:\WeGaming 4\patch\WE-Gaming-before-units-20261101.exe"

if (Test-Path $backup) { Remove-Item $backup -Force }
Copy-Item $live $backup -Force
Copy-Item $patched $live -Force
if (Test-Path $appdata) { Copy-Item $patched $appdata -Force }

foreach ($p in @($live, $appdata, $backup, $patched)) {
    if (Test-Path $p) {
        $h = (Get-FileHash $p -Algorithm SHA256).Hash.ToLower()
        $len = (Get-Item $p).Length
        Write-Output "$h  $len  $p"
    }
}
