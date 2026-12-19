@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_hotkey.ps1"
if errorlevel 1 (
    echo.
    echo Could not create the JARVIS desktop shortcut.
)
pause
