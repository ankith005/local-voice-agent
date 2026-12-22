@echo off
rem Opens the Jarvis uninstall window. "Uninstall Jarvis.cmd /console" uninstalls in this window instead.
cd /d "%~dp0"
if /i "%~1"=="/console" (
    title Uninstalling Jarvis
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\uninstall.ps1"
    goto :eof
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\uninstall_window.ps1" -Launch
