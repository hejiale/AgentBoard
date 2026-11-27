$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$backendDir = Join-Path $root "backend"
$frontendDir = Join-Path $root "frontend"

Write-Host "==> 构建前端"
if (-not (Test-Path (Join-Path $frontendDir "node_modules"))) {
  pnpm --dir $frontendDir install
}
pnpm --dir $frontendDir build

Write-Host "==> 同步后端依赖"
uv sync --project $backendDir --all-extras

Write-Host ""
Write-Host "构建完成。启动桌面窗口："
Write-Host "  $backendDir\.venv\Scripts\python.exe -m agentboard gui"
Write-Host "或者只启动 API + 静态站点："
Write-Host "  $backendDir\.venv\Scripts\python.exe -m agentboard serve"