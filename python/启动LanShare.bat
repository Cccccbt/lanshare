@echo off
setlocal
cd /d "%~dp0"
title LanShare
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 "%~dp0lanshare.py" %*
  goto done
)
where python >nul 2>nul
if %errorlevel%==0 (
  python "%~dp0lanshare.py" %*
  goto done
)
echo.
echo   Python 3 was not found.
echo   Install it from https://www.python.org/downloads/
echo   and tick "Add python.exe to PATH" during setup, then run this file again.
echo.
:done
pause
