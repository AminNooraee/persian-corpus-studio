param(
    [string]$InputDirectory = "",
    [string]$Workspace = "",
    [ValidateSet("fixed","paragraph","sentence_structure","hierarchical","lexical_structure")]
    [string]$Strategy = "paragraph",
    [int]$MaxWords = 160,
    [int]$OverlapWords = 24,
    [string]$Catalog = ""
)
$ErrorActionPreference = "Stop"
# Resolve caller-supplied paths before changing directory.
if ($InputDirectory) { $InputDirectory = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($InputDirectory) }
if ($Workspace) { $Workspace = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Workspace) }
if ($Catalog) { $Catalog = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Catalog) }
Set-Location $PSScriptRoot
$Python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) { throw "Run setup.ps1 first." }
if (-not $InputDirectory) { $InputDirectory = Join-Path $PSScriptRoot "input" }
if (-not $Workspace) { $Workspace = Join-Path $PSScriptRoot "workspace" }
if (-not $Catalog) { $Catalog = Join-Path $PSScriptRoot "source_catalog.json" }
& $Python pipeline.py --input $InputDirectory --workspace $Workspace --strategy $Strategy --max-words $MaxWords --overlap-words $OverlapWords --catalog $Catalog
if ($LASTEXITCODE -ne 0) { throw "PCS pipeline failed; inspect workspace/last_error.json." }
Write-Host "===== PCS PASS =====" -ForegroundColor Green
