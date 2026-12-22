@echo off
rem Starts the W key guard. Close this window to stop it.
cd /d "%~dp0"
python wkeyguard.py %*
if errorlevel 1 pause
