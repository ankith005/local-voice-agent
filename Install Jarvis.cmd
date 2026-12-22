@echo off
rem Opens the Jarvis setup window. "Install Jarvis.cmd /console" installs in this window instead.
cd /d "%~dp0"
if /i "%~1"=="/console" (
    title Installing Jarvis
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\install.ps1"
    goto :eof
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\setup_window.ps1" -Launch
