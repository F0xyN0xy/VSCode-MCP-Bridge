$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectRoot

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    py -3.12 -m venv .venv
    if ($LASTEXITCODE -ne 0) {
        throw "Could not create the Python virtual environment."
    }
}

$Python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
& $Python -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) {
    throw "Could not upgrade pip."
}

& $Python -m pip install -r build-requirements.txt
if ($LASTEXITCODE -ne 0) {
    throw "Could not install the build requirements."
}

& $Python -m PyInstaller --noconfirm --clean VSCodeMCPBridge.spec
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed to build the manager."
}

Write-Host ""
Write-Host "Build complete: $ProjectRoot\dist\VSCodeMCPBridge\VSCodeMCPBridge.exe"
Write-Host "This is the manager-only developer build. Use .\package-windows.ps1 for a portable release ZIP or .\build-installer.ps1 to compile the Inno Setup bootstrap installer."
