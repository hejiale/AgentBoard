@echo off
setlocal
if not defined AGENTBOARD_HOME (
  if exist "D:\AgentBoardData" (set "AGENTBOARD_HOME=D:\AgentBoardData") else (set "AGENTBOARD_HOME=%LOCALAPPDATA%\AgentBoard")
)
set "CLI=%~dp0..\AgentBoardCLI.exe"
if exist "%CLI%" (
  "%CLI%" mcp-browser %*
  exit /b
)
"%~dp0..\backend\.venv\Scripts\python.exe" -m agentboard.mcp_browser %*