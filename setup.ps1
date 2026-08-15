param(
    [string]$PythonExe = ""
)

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

if (Test-Path -LiteralPath ".venv\Scripts\python.exe") {
    $venvPython = (Resolve-Path ".venv\Scripts\python.exe").Path
} else {
    $candidates = @()
    if ($PythonExe) { $candidates += $PythonExe }
    if ($env:WHISPERLEAK_PYTHON) { $candidates += $env:WHISPERLEAK_PYTHON }
    $candidates += "python"

    $selected = $null
    foreach ($candidate in $candidates) {
        try {
            & $candidate --version 2>$null
            if ($LASTEXITCODE -eq 0) {
                $selected = $candidate
                break
            }
        } catch {
            continue
        }
    }
    if (-not $selected) {
        throw "Python 3.11 or 3.12 was not found. Install Python and rerun setup.ps1."
    }
    & $selected -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "Failed to create .venv with $selected" }
    $venvPython = (Resolve-Path ".venv\Scripts\python.exe").Path
}

& $venvPython -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "Failed to upgrade pip" }
& $venvPython -m pip install -r requirements.txt --index-url https://pypi.org/simple --only-binary=:all: --timeout 30 --retries 2
if ($LASTEXITCODE -ne 0) { throw "Failed to install project dependencies" }

Write-Host "Environment ready: $venvPython"
Write-Host "Next check: .\.venv\Scripts\python.exe scripts\00_doctor.py"
