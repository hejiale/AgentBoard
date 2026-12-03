$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$backendDir = Join-Path $root "backend"
$python = Join-Path $backendDir ".venv\Scripts\python.exe"

if (-not (Test-Path $python)) {
  throw "backend venv not found: $python. Run: uv sync --project backend --all-extras"
}

Write-Host "==> Backend tests"
Push-Location $backendDir
try {
  & $python -m pytest -q
  if ($LASTEXITCODE -ne 0) {
    throw "backend tests failed with exit code $LASTEXITCODE"
  }
} finally {
  Pop-Location
}

Write-Host "==> Agent route fixtures"
node (Join-Path $PSScriptRoot "test-agent-router.mjs")
if ($LASTEXITCODE -ne 0) {
  throw "agent route fixtures failed with exit code $LASTEXITCODE"
}

Write-Host "==> Frontend build"
pnpm --dir (Join-Path $root "frontend") build
if ($LASTEXITCODE -ne 0) {
  throw "frontend build failed with exit code $LASTEXITCODE"
}

Write-Host ""
Write-Host "All checks passed."