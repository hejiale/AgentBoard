@echo off
setlocal

set "CLI=%~dp0..\AgentBoardCLI.exe"
if exist "%CLI%" (
  "%CLI%" api-index-scan %*
  exit /b
)
"%~dp0..\backend\.venv\Scripts\python.exe" -m agentboard api-index-scan %*