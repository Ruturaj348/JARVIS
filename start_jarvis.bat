@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "ENTRY=scripts\open_dashboard.py"
if not exist "%ENTRY%" goto missing_entry
set "BASE_PYTHON="
set "PYTHON_KIND="

if exist ".venv\Scripts\python.exe" goto use_project_venv
if exist "venv\Scripts\python.exe" goto use_legacy_venv
call :select_launcher 3.13
call :select_launcher 3.12
call :select_launcher 3.11
if defined BASE_PYTHON goto run_jarvis
python -c "import sys; sys.exit(sys.version_info[0] != 3 or sys.version_info[1] not in [11,12,13] or sys.maxsize <= 2**32)" >nul 2>nul
if errorlevel 1 goto no_supported_python
set "BASE_PYTHON=python"
set "PYTHON_KIND=PATH"
goto run_jarvis

:use_project_venv
set "BASE_PYTHON=.venv\Scripts\python.exe"
set "PYTHON_KIND=LOCAL"
goto run_jarvis

:use_legacy_venv
set "BASE_PYTHON=venv\Scripts\python.exe"
set "PYTHON_KIND=LOCAL"
goto run_jarvis

:run_jarvis
if "%PYTHON_KIND%"=="LOCAL" goto run_local
if "%PYTHON_KIND%"=="LAUNCHER" goto run_launcher
python "%ENTRY%"
goto finish

:run_local
"%BASE_PYTHON%" "%ENTRY%"
goto finish

:run_launcher
%BASE_PYTHON% "%ENTRY%"
goto finish

:finish
set "RESULT=%ERRORLEVEL%"
if not "%RESULT%"=="0" goto startup_failed
exit /b 0

:select_launcher
if defined BASE_PYTHON exit /b 0
py -%~1 -c "import sys; sys.exit(sys.maxsize <= 2**32)" >nul 2>nul
if errorlevel 1 exit /b 0
set "BASE_PYTHON=py -%~1"
set "PYTHON_KIND=LAUNCHER"
exit /b 0

:missing_entry
echo [JARVIS] ERROR: missing dashboard launcher: %ENTRY%
pause
exit /b 1

:no_supported_python
echo [JARVIS] ERROR: Python 3.11, 3.12 or 3.13 (64-bit) was not found.
echo Install a supported Python version and run install_voice_dependencies.bat.
pause
exit /b 1

:startup_failed
echo.
echo [JARVIS] Startup failed. Review the console output and setup guide.
pause
exit /b %RESULT%
