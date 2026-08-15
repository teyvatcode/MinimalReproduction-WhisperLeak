$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
$python = ".\.venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $python)) {
    throw "Run .\setup.ps1 first."
}

& $python scripts\00_doctor.py
& $python scripts\01_prepare_manifest.py
& $python scripts\06_generate_synthetic.py
& $python scripts\05_train_evaluate.py --input data\processed\synthetic_metadata.jsonl --name synthetic
& $python -m pytest -q

Write-Host "Offline pipeline check completed. Synthetic metrics are not experimental evidence."
