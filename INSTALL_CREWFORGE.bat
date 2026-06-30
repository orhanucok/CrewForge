@echo off
setlocal
title CrewForge Installer
chcp 65001 >nul

set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
cd /d "%ROOT%"

echo ===================================================
echo               Installing CrewForge
echo ===================================================
echo.

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\scripts\install.ps1" -PackagePath "%ROOT%" -InitializeConfig -CreateDesktopShortcut -CreateStartMenuShortcut -StartAfterInstall
set "RC=%ERRORLEVEL%"

if not "%RC%"=="0" (
    echo.
    echo [X] Installation failed ^(exit %RC%^).
    pause
    exit /b %RC%
)

echo.
echo [*] CrewForge installed. Start it anytime with START_CREWFORGE.bat
pause
endlocal
