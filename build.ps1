# Build TURBEX for Windows.
#   .\build.ps1               -> tests, dist\TURBEX\TURBEX.exe, dist\Setup.exe (+ Setup.exe.sha256)
#   .\build.ps1 -NoInstaller  -> only dist\TURBEX\TURBEX.exe
# Needs Inno Setup 6 for Setup.exe:  winget install JRSoftware.InnoSetup
param([switch]$NoInstaller, [switch]$SkipTests)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path .venv)) { python -m venv .venv }
.\.venv\Scripts\python -m pip install --quiet -r requirements.txt pyinstaller pytest

if (-not $SkipTests) {
    .\.venv\Scripts\python -m pytest tests -q
    if ($LASTEXITCODE -ne 0) { throw "Tests failed - build stopped." }
}

$extra = @()
if ($NoInstaller) { $extra += "--no-installer" }
.\.venv\Scripts\python packaging\build_release.py @extra
if ($LASTEXITCODE -ne 0) { throw "Build failed." }
