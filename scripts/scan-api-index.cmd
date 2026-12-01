@echo off
setlocal
if not defined AGENTBOARD_HOME set AGENTBOARD_HOME=D:\AgentBoardData
"%~dp0..\backend\.venv\Scripts\python.exe" -m agentboard api-index-scan %*