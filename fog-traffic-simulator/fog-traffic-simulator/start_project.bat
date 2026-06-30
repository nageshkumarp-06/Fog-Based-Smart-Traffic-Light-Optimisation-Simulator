@echo off
setlocal

cd /d "%~dp0"

if not defined SUMO_HOME (
  if exist "C:\Program Files (x86)\sumo\tools" set "SUMO_HOME=C:\Program Files (x86)\sumo"
  if not defined SUMO_HOME if exist "C:\Program Files\sumo\tools" set "SUMO_HOME=C:\Program Files\sumo"
)

set "PYTHON_EXE=%CD%\venv\Scripts\python.exe"
if not exist "%PYTHON_EXE%" (
  echo [WARN] Virtual environment python was not found at "%PYTHON_EXE%"
  set "PYTHON_EXE=py"
)

echo ============================================================
echo Starting Fog Traffic Dashboard Server
echo ============================================================
echo SUMO_HOME=%SUMO_HOME%
echo Python=%PYTHON_EXE%
echo.

"%PYTHON_EXE%" check_environment.py
if errorlevel 1 (
  echo.
  echo [WARN] Environment check did not pass.
  pause
  exit /b 1
)

"%PYTHON_EXE%" serve_dashboard.py
endlocal
