@echo off
setlocal

set "CLI=%~dp0..\AgentBoardCLI.exe"
if exist "%CLI%" (
  "%CLI%" mcp-browser %*
  exit /b
)
"%~dp0..\backend\.venv\Scripts\python.exe" -m agentboard.mcp_browser %*