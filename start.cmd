@echo off
chcp 65001 >nul
cd /d "%~dp0"
title EBCA Lab
set PYTHONIOENCODING=utf-8
set PYTHONUTF8=1

set "PY="
where py >nul 2>nul
if %errorlevel%==0 set "PY=py -3"

if not defined PY (
  where python >nul 2>nul
  if %errorlevel%==0 set "PY=python"
)

if not defined PY (
  if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
)
if not defined PY (
  if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
)

if not defined PY (
  echo.
  echo   Python 3.9+ not found.
  echo   Install from https://www.python.org/downloads/
  echo   and tick "Add python.exe to PATH".
  echo.
  pause
  exit /b 1
)

%PY% server.py
echo.
echo   Server stopped. Press any key to close.
pause >nul
