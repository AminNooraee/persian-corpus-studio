$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (Get-Command py -ErrorAction SilentlyContinue) { $Base = "py" }
elseif (Get-Command python -ErrorAction SilentlyContinue) { $Base = "python" }
else { throw "Install Python 3.11 or newer first." }
& $Base -c "import sys; assert sys.version_info >= (3,11), 'Python >= 3.11 required'"
if ($LASTEXITCODE -ne 0) { throw "Unsupported Python version." }
if (-not (Test-Path ".venv\Scripts\python.exe")) {
    & $Base -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "venv creation failed." }
}
$Python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
& $Python -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw "Installation failed." }
& $Python -m unittest discover -v
if ($LASTEXITCODE -ne 0) { throw "Tests failed." }
New-Item -ItemType Directory -Force -Path "input" | Out-Null
Write-Host "PCS setup complete." -ForegroundColor Green
