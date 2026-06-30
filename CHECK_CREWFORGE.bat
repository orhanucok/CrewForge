@echo off
setlocal
title CrewForge Doctor
chcp 65001 >nul

set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
cd /d "%ROOT%"

rem Prefer the installed launcher, then the legacy fcc alias, then a local fallback.
where crewforge-doctor >nul 2>nul
if not errorlevel 1 (
    crewforge-doctor %*
    goto :done
)

where fcc-doctor >nul 2>nul
if not errorlevel 1 (
    fcc-doctor %*
    goto :done
)

where uv >nul 2>nul
if not errorlevel 1 (
    uv run python -c "from cli.doctor import main; raise SystemExit(main())" %*
    goto :done
)

echo [X] CrewForge is not installed. Run INSTALL_CREWFORGE.bat first.
pause
exit /b 1

:done
pause
endlocal
