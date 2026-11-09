@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "BASE_PYTHON="
set "PYTHON_KIND="

if exist ".venv\Scripts\python.exe" goto use_local_venv
if exist "venv\Scripts\python.exe" goto use_legacy_venv
call :select_launcher 3.13
call :select_launcher 3.12
call :select_launcher 3.11
if defined BASE_PYTHON goto run_verification
python -c "import sys; sys.exit(sys.version_info[0] != 3 or sys.version_info[1] not in [11,12,13] or sys.maxsize <= 2**32)" >nul 2>nul
if errorlevel 1 goto no_supported_python
set "BASE_PYTHON=python"
set "PYTHON_KIND=PATH"
goto run_verification

:use_local_venv
set "BASE_PYTHON=.venv\Scripts\python.exe"
set "PYTHON_KIND=LOCAL"
goto run_verification

:use_legacy_venv
set "BASE_PYTHON=venv\Scripts\python.exe"
set "PYTHON_KIND=LOCAL"
goto run_verification

:run_verification
if not exist "scripts\verify_voice_install.py" goto missing_script
if "%PYTHON_KIND%"=="LOCAL" goto run_local
if "%PYTHON_KIND%"=="LAUNCHER" goto run_launcher
python "scripts\verify_voice_install.py"
goto finish

:run_local
"%BASE_PYTHON%" "scripts\verify_voice_install.py"
goto finish

:run_launcher
%BASE_PYTHON% "scripts\verify_voice_install.py"
goto finish

:finish
set "RESULT=%ERRORLEVEL%"
pause
exit /b %RESULT%

:select_launcher
if defined BASE_PYTHON exit /b 0
py -%~1 -c "import sys; sys.exit(sys.maxsize <= 2**32)" >nul 2>nul
if errorlevel 1 exit /b 0
set "BASE_PYTHON=py -%~1"
set "PYTHON_KIND=LAUNCHER"
exit /b 0

:no_supported_python
echo [ERROR] No supported 64-bit Python 3.11, 3.12 or 3.13 was found.
echo Install 64-bit Python 3.13 or 3.12, then rerun this script.
pause
exit /b 1

:missing_script
echo [ERROR] Missing scripts\verify_voice_install.py
pause
exit /b 1
