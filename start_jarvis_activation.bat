@echo off
setlocal EnableExtensions
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "BOOTSTRAP=%ROOT%\scripts\activation_bootstrap.py"
if not exist "%BOOTSTRAP%" goto missing_bootstrap
set "BASE_PYTHON="
set "PYTHON_KIND="

if exist "%ROOT%\.venv\Scripts\python.exe" goto use_project_venv
if exist "%ROOT%\venv\Scripts\python.exe" goto use_legacy_venv
call :select_launcher 3.13
call :select_launcher 3.12
call :select_launcher 3.11
if defined BASE_PYTHON goto run_bootstrap
python -c "import sys; sys.exit(sys.version_info[0] != 3 or sys.version_info[1] not in [11,12,13] or sys.maxsize <= 2**32)" >nul 2>nul
if errorlevel 1 goto no_supported_python
set "BASE_PYTHON=python"
set "PYTHON_KIND=PATH"
goto run_bootstrap

:use_project_venv
set "BASE_PYTHON=%ROOT%\.venv\Scripts\python.exe"
set "PYTHON_KIND=LOCAL"
goto run_bootstrap

:use_legacy_venv
set "BASE_PYTHON=%ROOT%\venv\Scripts\python.exe"
set "PYTHON_KIND=LOCAL"
goto run_bootstrap

:run_bootstrap
if "%PYTHON_KIND%"=="LOCAL" goto run_local
if "%PYTHON_KIND%"=="LAUNCHER" goto run_launcher
python "%BOOTSTRAP%"
goto finish

:run_local
"%BASE_PYTHON%" "%BOOTSTRAP%"
goto finish

:run_launcher
%BASE_PYTHON% "%BOOTSTRAP%"
goto finish

:finish
exit /b %ERRORLEVEL%

:select_launcher
if defined BASE_PYTHON exit /b 0
py -%~1 -c "import sys; sys.exit(sys.maxsize <= 2**32)" >nul 2>nul
if errorlevel 1 exit /b 0
set "BASE_PYTHON=py -%~1"
set "PYTHON_KIND=LAUNCHER"
exit /b 0

:missing_bootstrap
echo [JARVIS] ERROR: missing bootstrap script: %BOOTSTRAP%
exit /b 1

:no_supported_python
echo [JARVIS] ERROR: Python 3.11, 3.12 or 3.13 (64-bit) was not found.
echo Install a supported Python version or create .venv in this folder.
pause
exit /b 2
