$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$backendDir = Join-Path $root "backend"
$frontendDir = Join-Path $root "frontend"
$python = Join-Path $backendDir ".venv\Scripts\python.exe"
$builder = Join-Path $root "packaging\build_client.py"
$exe = Join-Path $root "dist-client\AgentBoard\AgentBoard.exe"
$cli = Join-Path $root "dist-client\AgentBoard\AgentBoardCLI.exe"

if (-not (Test-Path $python)) {
  throw "backend venv not found: $python. Run: uv sync --project backend --all-extras"
}

$running = Get-Process AgentBoard -ErrorAction SilentlyContinue
if ($running) {
  throw "AgentBoard.exe is running. Use scripts\rebuild.ps1 or close the client window first."
}

Write-Host "==> Build frontend"
if (-not (Test-Path (Join-Path $frontendDir "node_modules"))) {
  pnpm --dir $frontendDir install
  if ($LASTEXITCODE -ne 0) {
    throw "pnpm install failed with exit code $LASTEXITCODE"
  }
}
pnpm --dir $frontendDir build
if ($LASTEXITCODE -ne 0) {
  throw "frontend build failed with exit code $LASTEXITCODE"
}

Write-Host "==> Build Windows client"
& $python $builder
if ($LASTEXITCODE -ne 0) {
  throw "client build failed with exit code $LASTEXITCODE"
}

if (-not (Test-Path $exe) -or -not (Test-Path $cli)) {
  throw "client build finished but executables are missing: $exe / $cli"
}

Write-Host ""
Write-Host "Done: $exe"
Write-Host "Double-click the exe. Data dir priority: AGENTBOARD_HOME > launcher.json > D:\AgentBoardData > LOCALAPPDATA\AgentBoard."