$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$backendDir = Join-Path $root "backend"
$frontendDir = Join-Path $root "frontend"
$python = Join-Path $backendDir ".venv\Scripts\python.exe"
$dist = Join-Path $root "dist-client"

if (-not (Test-Path $python)) {
  throw "backend venv not found: $python. Run: uv sync --project backend --all-extras"
}

$running = Get-Process AgentBoard -ErrorAction SilentlyContinue
if ($running) {
  throw "AgentBoard.exe is running. Close the client window before rebuilding."
}

Write-Host "==> Build frontend"
if (-not (Test-Path (Join-Path $frontendDir "node_modules"))) {
  pnpm --dir $frontendDir install
}
pnpm --dir $frontendDir build

Write-Host "==> Build Windows client"
$builder = Join-Path $root "packaging\build_client.py"
& $python $builder

Write-Host ""
Write-Host "Done: $dist\AgentBoard\AgentBoard.exe"
Write-Host "Double-click the exe. It uses D:\AgentBoardData when present, or AGENTBOARD_HOME."