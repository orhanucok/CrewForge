@echo off
setlocal
title CrewForge Setup
chcp 65001 >nul

echo ===================================================
echo             CrewForge Kolay Kurulum
echo ===================================================
echo.

set "ROOT=%~dp0"
cd /d "%ROOT%"

:: Check uv
where uv >nul 2>nul
if errorlevel 1 (
    echo [!] 'uv' bulunamadi. Python paket yoneticisi uv kuruluyor...
    echo [!] 'uv' not found. Installing Python package manager uv...
    powershell -ExecutionPolicy Bypass -c "irm https://astral.sh/uv/install.ps1 | iex"
    
    :: Add to PATH for this session
    set "PATH=%USERPROFILE%\.local\bin;%USERPROFILE%\.cargo\bin;%PATH%"
)

where uv >nul 2>nul
if errorlevel 1 (
    echo [X] Kurulum basarisiz oldu. Lutfen 'uv' paketini manuel kurun.
    echo [X] Installation failed. Please install 'uv' manually.
    pause
    exit /b 1
)

echo [*] 'uv' hazir. Bagimliliklar kuruluyor...
echo [*] 'uv' is ready. Installing dependencies...
call uv sync
if errorlevel 1 (
    echo [X] Bagimlilik kurulumu basarisiz oldu. / Dependency installation failed.
    pause
    exit /b 1
)

echo.
echo ===================================================
echo    Kurulum Tamamlandi! / Installation Complete!
echo    Sunucu baslatiliyor... / Starting server...
echo ===================================================
echo.

call uv run fcc-server

pause
