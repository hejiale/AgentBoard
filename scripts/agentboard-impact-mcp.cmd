@echo off
setlocal

set "CLI=%~dp0..\AgentBoardCLI.exe"
if exist "%CLI%" (
  "%CLI%" mcp-impact %*
  exit /b
)
"%~dp0..\backend\.venv\Scripts\python.exe" -m agentboard.mcp_impact %*