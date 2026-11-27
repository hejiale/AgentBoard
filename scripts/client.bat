@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0client.ps1"
if errorlevel 1 pause