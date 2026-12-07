@echo off
setlocal
cd /d "%~dp0"
title Resume tailor

echo.
echo   Resume tailor
echo   =============
echo.

set "PY=.venv\Scripts\python.exe"

if not exist "%PY%" (
  echo First run: setting up the app. This takes a few minutes and needs internet.
  echo.
  where py >nul 2>nul
  if not errorlevel 1 (
    py -3 -m venv .venv
  ) else (
    where python >nul 2>nul
    if not errorlevel 1 (
      python -m venv .venv
    )
  )
  if not exist "%PY%" (
    echo.
    echo Python was not found. Install Python 3.11 or newer from
    echo   https://www.python.org/downloads/
    echo Tick "Add Python to PATH" during setup, then double-click this file again.
    echo.
    pause
    exit /b 1
  )
)

rem One import that needs everything requirements.txt provides, so this check
rem cannot drift from that list.
"%PY%" -c "import api.main" >nul 2>nul
if errorlevel 1 (
  echo Installing the pieces this needs. This takes a few minutes and needs internet.
  echo.
  "%PY%" -m pip install -r requirements.txt
  if errorlevel 1 (
    echo.
    echo Setup failed. Check the internet connection and double-click this file again.
    echo.
    pause
    exit /b 1
  )
)

rem Building the Word file runs the renderer in node_modules, so Node is needed
rem even though the page itself is already built.
where node >nul 2>nul
if errorlevel 1 (
  echo.
  echo Node.js was not found. Building the resume needs Node 18 or newer.
  echo Install it from https://nodejs.org - choose the LTS version - then
  echo double-click this file again.
  echo.
  pause
  exit /b 1
)

if not exist "node_modules\" (
  echo Installing the piece that builds the Word file. This needs internet.
  echo.
  call npm install
  if errorlevel 1 (
    echo.
    echo Setup failed. Check the internet connection and double-click this file again.
    echo.
    pause
    exit /b 1
  )
)

rem LibreOffice is optional (it only checks the page count), but when it is
rem installed it should be found: it is not on PATH on Windows.
rem soffice.exe only launches soffice.bin and can hang before doing so, which
rem leaves the page check waiting; soffice.bin converts and returns on its own.
if not defined SOFFICE_BIN if exist "%ProgramFiles%\LibreOffice\program\soffice.bin" set "SOFFICE_BIN=%ProgramFiles%\LibreOffice\program\soffice.bin"
if not defined SOFFICE_BIN if exist "%ProgramFiles(x86)%\LibreOffice\program\soffice.bin" set "SOFFICE_BIN=%ProgramFiles(x86)%\LibreOffice\program\soffice.bin"
if not defined SOFFICE_BIN if exist "%ProgramFiles%\LibreOffice\program\soffice.exe" set "SOFFICE_BIN=%ProgramFiles%\LibreOffice\program\soffice.exe"
if not defined SOFFICE_BIN if exist "%ProgramFiles(x86)%\LibreOffice\program\soffice.exe" set "SOFFICE_BIN=%ProgramFiles(x86)%\LibreOffice\program\soffice.exe"

"%PY%" -m tailor app
if errorlevel 1 (
  echo.
  echo The app stopped with an error. The message above says what went wrong.
  pause
)
