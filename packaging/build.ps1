$ErrorActionPreference = "Stop"

# WE Gaming 4 — build script. Everything it writes stays inside this folder.
$root = Split-Path -Parent $PSScriptRoot

# Reuse the shared interpreter, but never write into that folder.
$python = Join-Path $root "venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python)) {
    $python = Join-Path (Split-Path -Parent $root) "WeGaming\venv\Scripts\python.exe"
}
if (-not (Test-Path -LiteralPath $python)) {
    $python = (Get-Command python.exe -ErrorAction Stop).Source
}
Write-Host "Interpreter: $python"

Set-Location $root

& $python (Join-Path $root "tools\create_icon.py")
if ($LASTEXITCODE -ne 0) {
    throw "Could not generate the Windows application icon."
}

$assetPath = Join-Path $root "hossgaming\assets"
$arguments = @(
    "-m", "PyInstaller",
    "--noconfirm",
    "--clean",
    "--windowed",
    "--onedir",
    "--name", "WE-Gaming-4",
    "--icon", (Join-Path $assetPath "icons\we-gaming.ico"),
    "--distpath", (Join-Path $root "dist"),
    "--workpath", (Join-Path $root "build\pyinstaller"),
    "--specpath", (Join-Path $root "build\pyinstaller"),
    "--add-data", "$assetPath\fonts;hossgaming\assets\fonts",
    "--add-data", "$assetPath\sounds;hossgaming\assets\sounds",
    "--add-data", "$assetPath\icons\we-gaming.ico;hossgaming\assets\icons",
    (Join-Path $root "main.py")
)

& $python @arguments
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed to create WE Gaming 4."
}

$compilerPath = (Get-Command ISCC.exe -ErrorAction SilentlyContinue).Source
if (-not $compilerPath) {
    $candidates = @(
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
    )
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path -LiteralPath $candidate)) {
            $compilerPath = $candidate
            break
        }
    }
}

if ($compilerPath) {
    $installerOutput = Join-Path $env:TEMP "we-gaming-4-installer-$PID"
    New-Item -ItemType Directory -Force -Path $installerOutput | Out-Null
    & $compilerPath "/O$installerOutput" (Join-Path $PSScriptRoot "WE-Gaming-4.iss")
    if ($LASTEXITCODE -ne 0) {
        Remove-Item -LiteralPath $installerOutput -Recurse -Force
        throw "Inno Setup failed to create the installer."
    }
    $builtInstaller = Join-Path $installerOutput "WE-Gaming-Setup.exe"
    if (-not (Test-Path -LiteralPath $builtInstaller)) {
        Remove-Item -LiteralPath $installerOutput -Recurse -Force
        throw "Inno Setup completed without creating the expected installer."
    }
    $releasePath = Join-Path $root "release"
    New-Item -ItemType Directory -Force -Path $releasePath | Out-Null
    Copy-Item -LiteralPath $builtInstaller -Destination (Join-Path $releasePath "WE-Gaming-Setup.exe") -Force
    Remove-Item -LiteralPath $installerOutput -Recurse -Force
    Write-Host "Installer created at $releasePath\WE-Gaming-Setup.exe"
} else {
    Write-Warning "The app is ready in dist\WE-Gaming-4. Install Inno Setup 6 to compile the setup file."
}
