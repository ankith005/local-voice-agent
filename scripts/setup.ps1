# One-time setup on Windows. From the repo folder, in PowerShell:
#   powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
# Safe to run again: it skips anything already done.

# 'Continue' on purpose: in Windows PowerShell, 'Stop' turns any warning a program
# prints into a crash. Each step below checks $LASTEXITCODE instead.
$ErrorActionPreference = 'Continue'
Set-Location (Split-Path -Parent $PSScriptRoot)

function Stop-OnError($what) {
    if ($LASTEXITCODE -ne 0) { Write-Host "Failed: $what"; exit 1 }
}

# 1. Ollama (runs the models locally)
if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
    Write-Host 'Installing Ollama...'
    winget install --id Ollama.Ollama -e --accept-source-agreements --accept-package-agreements
    Stop-OnError 'installing Ollama (or download it from ollama.com)'
    Write-Host ''
    Write-Host 'Ollama is installed. Close this PowerShell window, open a new one, and run this script again.'
    exit 0
}
Write-Host "Ollama: $(ollama --version)"

# 2. Python 3.11 or 3.12 (the voice libraries in phase 2 support these best)
$py = $null
if (Get-Command py -ErrorAction SilentlyContinue) {
    foreach ($v in '3.12', '3.11') {
        $null = & py "-$v" --version 2>&1
        if ($LASTEXITCODE -eq 0) { $py = @('py', "-$v"); break }
    }
}
if (-not $py) {
    Write-Host 'Python 3.12 not found. Installing it...'
    winget install --id Python.Python.3.12 -e --accept-source-agreements --accept-package-agreements
    Stop-OnError 'installing Python 3.12 (or download it from python.org)'
    Write-Host 'Python is installed. Open a new PowerShell window and run this script again.'
    exit 0
}

# 3. Virtual environment + packages
if (-not (Test-Path .venv)) {
    Write-Host 'Creating .venv...'
    & $py[0] $py[1] -m venv .venv
    Stop-OnError 'creating the virtual environment'
}
& .venv\Scripts\python -m pip install --upgrade pip --quiet
& .venv\Scripts\python -m pip install -r requirements.txt --quiet
Stop-OnError 'installing Python packages'
Write-Host 'Python packages installed.'

# 4. Candidate models (a few GB in total)
& .venv\Scripts\python scripts\pull_models.py
Stop-OnError 'downloading models (is the Ollama app running?)'

Write-Host ''
Write-Host 'Setup done. Next:  .venv\Scripts\python bench\run_bench.py'
