$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not $env:SUMO_HOME) {
    if (Test-Path "C:\Program Files (x86)\sumo\tools") {
        $env:SUMO_HOME = "C:\Program Files (x86)\sumo"
    } elseif (Test-Path "C:\Program Files\sumo\tools") {
        $env:SUMO_HOME = "C:\Program Files\sumo"
    }
}

$pythonExe = Join-Path $PSScriptRoot "venv\Scripts\python.exe"
if (-not (Test-Path $pythonExe)) {
    $pythonExe = "py"
}

Write-Host "============================================================"
Write-Host "Starting Fog Traffic Dashboard Server"
Write-Host "============================================================"
Write-Host "SUMO_HOME=$env:SUMO_HOME"
Write-Host "Python=$pythonExe"
Write-Host ""

& $pythonExe "check_environment.py"
if ($LASTEXITCODE -ne 0) {
    Write-Host ""
    Write-Host "[WARN] Environment check did not pass."
    exit 1
}

& $pythonExe "serve_dashboard.py"
