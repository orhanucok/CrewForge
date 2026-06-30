@echo off
setlocal
title CrewForge
chcp 65001 >nul

set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
cd /d "%ROOT%"

set "SCRIPT=%ROOT%\scripts\start-windows.ps1"

if not exist "%SCRIPT%" (
    echo [X] scripts\start-windows.ps1 not found. Run INSTALL_CREWFORGE.bat first.
    pause
    exit /b 1
)

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT%" %*
set "RC=%ERRORLEVEL%"

if not "%RC%"=="0" (
    echo.
    echo [X] CrewForge exited with code %RC%.
    pause
)

endlocal
