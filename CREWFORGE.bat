@echo off
setlocal
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"

rem Convenience launcher: delegates to START_CREWFORGE.bat
call "%ROOT%\START_CREWFORGE.bat" %*
endlocal
