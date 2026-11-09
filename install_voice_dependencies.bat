@echo off
setlocal EnableExtensions
cd /d "%~dp0"

set "BASE_PYTHON="
set "PYTHON_KIND="

rem Reuse a working project-local environment when one already exists.
if exist ".venv\Scripts\python.exe" goto check_existing_venv
if exist ".venv" goto remove_incomplete_venv
goto select_python

:check_existing_venv
".venv\Scripts\python.exe" --version >nul 2>nul
if errorlevel 1 goto remove_incomplete_venv
set "BASE_PYTHON=.venv\Scripts\python.exe"
set "PYTHON_KIND=LOCAL"
goto install_dependencies

:remove_incomplete_venv
echo [JARVIS] Removing an incomplete project-local .venv environment...
rmdir /s /q ".venv" >nul 2>nul
if exist ".venv" goto venv_cleanup_failed

goto select_python

:select_python
rem Prefer explicitly supported Python versions. Avoid py -3, which may
rem resolve to a stale Python registration on some Windows installations.
call :select_launcher 3.13
call :select_launcher 3.12
call :select_launcher 3.11
if defined BASE_PYTHON goto create_venv

rem PATH fallback: accept only 64-bit Python 3.11, 3.12 or 3.13.
python -c "import sys; sys.exit(sys.version_info[0] != 3 or sys.version_info[1] not in [11,12,13] or sys.maxsize <= 2**32)" >nul 2>nul
if errorlevel 1 goto no_supported_python
set "BASE_PYTHON=python"
set "PYTHON_KIND=PATH"
goto create_venv

:create_venv
echo Creating project-local Python environment...
if "%PYTHON_KIND%"=="PATH" goto create_with_path
call %BASE_PYTHON% -m venv .venv
if errorlevel 1 goto venv_creation_failed
goto install_dependencies

:create_with_path
python -m venv .venv
if errorlevel 1 goto venv_creation_failed

:install_dependencies
set "PYTHON_CMD=.venv\Scripts\python.exe"
if not exist "%PYTHON_CMD%" goto venv_creation_failed
"%PYTHON_CMD%" --version
if errorlevel 1 goto venv_creation_failed

echo Installing JARVIS Version 0.2 dependencies into .venv...
"%PYTHON_CMD%" -m pip install --upgrade pip
if errorlevel 1 goto dependency_install_failed
"%PYTHON_CMD%" -m pip install -r requirements.txt
if errorlevel 1 goto dependency_install_failed

echo.
echo [OK] Python dependencies installed in .venv.
echo Download/configure Vosk and Piper models as described in:
echo docs\JARVIS_VERSION_0_2_VOICE_SETUP_AND_STAGE_3_READINESS.md
pause
exit /b 0

:select_launcher
if defined BASE_PYTHON exit /b 0
py -%~1 -c "import sys; sys.exit(sys.maxsize <= 2**32)" >nul 2>nul
if errorlevel 1 exit /b 0
set "BASE_PYTHON=py -%~1"
set "PYTHON_KIND=LAUNCHER"
exit /b 0

:no_supported_python
echo.
echo [ERROR] No supported 64-bit Python 3.11, 3.12 or 3.13 was found.
echo Run: py -0p
echo Install 64-bit Python 3.13 or 3.12, then run this installer again.
pause
exit /b 1

:venv_cleanup_failed
echo [ERROR] Could not remove the incomplete .venv folder.
echo Close programs using JARVIS, then manually rename or delete the .venv folder.
pause
exit /b 1

:venv_creation_failed
echo.
echo [ERROR] Could not create the project-local Python environment.
echo Check that the selected Python installation is healthy and try again.
pause
exit /b 1

:dependency_install_failed
echo.
echo [ERROR] Dependency installation failed. Review the pip output above.
pause
exit /b 1
