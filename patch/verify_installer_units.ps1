$ErrorActionPreference = "Stop"
$setup = "D:\WeGaming 4\installer\WE-Gaming-Setup.exe"
$dir = "D:\WeGaming 4\patch\probe\setup_test_units"
if (Test-Path $dir) { Remove-Item $dir -Recurse -Force }

& $setup /VERYSILENT /SUPPRESSMSGBOXES /NORESTART "/DIR=$dir" /TASKS="" | Out-Null
Write-Output ("install exit=" + $LASTEXITCODE)

$exe = Join-Path $dir "WE-Gaming.exe"
if (Test-Path $exe) {
    Write-Output ("installed exe: " + (Get-FileHash $exe -Algorithm SHA256).Hash.ToLower())
} else {
    Write-Output "installed exe MISSING"
}

Get-ChildItem (Join-Path $dir "data") -ErrorAction SilentlyContinue | ForEach-Object { Write-Output ("data: " + $_.Name) }
Write-Output ("logo leaked: " + (Test-Path (Join-Path $dir "data\receipt_logo_for_thermal.jpg")))

# the silent install still launches the app (known Inno quirk); stop only the test one
& powershell -NoProfile -ExecutionPolicy Bypass -File "D:\WeGaming 4\patch\probe\kill_test_instance.ps1"

$db = Join-Path $dir "data\hossgaming.db"
& "D:\WeGaming3\venv\Scripts\python.exe" -c @"
import sqlite3, sys
conn = sqlite3.connect(r'$db')
print('products:', conn.execute('select count(*) from products').fetchone()[0])
print('users:', conn.execute('select count(*) from users').fetchone()[0])
print('columns:', [r[1] for r in conn.execute('PRAGMA table_info(products)')][-3:])
"@

$unins = Join-Path $dir "unins000.exe"
if (Test-Path $unins) {
    & $unins /VERYSILENT /SUPPRESSMSGBOXES /NORESTART | Out-Null
    Write-Output ("uninstall exit=" + $LASTEXITCODE)
    Write-Output ("dir still there: " + (Test-Path $dir))
}
