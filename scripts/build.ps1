# Build the distributable folder dist\TabStudio (run from the repository root):
#   powershell -ExecutionPolicy Bypass -File scripts\build.ps1 [-SkipFrontend] [-SkipModels]
param([switch]$SkipFrontend, [switch]$SkipModels)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Invoke-Step([string]$Name, [scriptblock]$Body) {
    Write-Host "== $Name"
    & $Body
    if ($LASTEXITCODE -ne 0) { throw "$Name failed with exit code $LASTEXITCODE" }
}

if (-not $SkipFrontend) {
    Invoke-Step "npm ci" { npm ci --prefix frontend }
    Invoke-Step "npm run build" { npm run build --prefix frontend }
}
Invoke-Step "uv sync" { python -m uv sync --project backend --locked }
if (-not $SkipModels) {
    Invoke-Step "fetch_models (sha256 check)" { python -m uv run --project backend python scripts/fetch_models.py }
}

if (Test-Path dist\TabStudio) { Remove-Item -Recurse -Force dist\TabStudio }
Invoke-Step "PyInstaller" {
    python -m uv run --project backend --with pyinstaller==6.22.3 pyinstaller packaging/tabstudio.spec `
        --noconfirm --distpath dist --workpath build
}

# Frozen layout: <exe folder>\frontend and <exe folder>\models (paths.frontend_dir / models_dir).
Copy-Item -Recurse frontend\dist dist\TabStudio\frontend
Copy-Item -Recurse models dist\TabStudio\models

# torch_cpu.dll appears twice, byte-identical (ADR-0002). Verified: the frozen worker runs with
# only the copy in torch\lib, so the copy in _internal\ is removed (~295 MB).
$dup = "dist\TabStudio\_internal\torch_cpu.dll"
$keep = "dist\TabStudio\_internal\torch\lib\torch_cpu.dll"
if ((Test-Path $dup) -and (Test-Path $keep) -and ((Get-FileHash $dup).Hash -eq (Get-FileHash $keep).Hash)) {
    Remove-Item $dup
}
$size = (Get-ChildItem -Recurse dist\TabStudio | Measure-Object Length -Sum).Sum / 1MB
Write-Host ("dist\TabStudio built: {0:N0} MB" -f $size)
