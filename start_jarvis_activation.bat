.@echo off
setlocal EnableDelayedExpansion
rem ============================================================
rem  J.A.R.V.I.S. Activation Component  (resident Ctrl+Space host)
rem
rem  Starts the lightweight component that owns the Windows-global
rem  Ctrl+Space shortcut and launches the JARVIS main runtime on demand.
rem  It runs console-less and keeps running after this file exits.
rem
rem  Usage:
rem     start_jarvis_activation.bat [--port 8765]
rem
rem  The component itself refuses to start twice (named single-instance
rem  mutex). This wrapper only resolves paths and reports state, so all
rem  logic that matters lives in Python, where it can also be unit tested.
rem ============================================================

rem Resolve this .bat's own folder, independent of the caller's cwd.
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"

set "COMPONENT=%ROOT%\src\jarvis_frontend\activation.py"
if not exist "%COMPONENT%" (
  echo [JARVIS] ERROR: could not find the activation component:
  echo           %COMPONENT%
  echo           This batch file must stay in the JARVIS project root.
  exit /b 1
)

rem --- resolve the interpreter -------------------------------------------
if exist "%ROOT%\.venv\Scripts\python.exe" set "PY=%ROOT%\.venv\Scripts\python.exe"
if exist "%ROOT%\venv\Scripts\python.exe" set "PY=%ROOT%\venv\Scripts\python.exe"
if "%PY%"=="" (
  where >nul 2>&1 python
  if errorlevel 1 (
    echo [JARVIS] ERROR: no Python interpreter was found on PATH.
    exit /b 1
  )
  set "PY=python"
)

rem --- ask the component for the live state ------------------------------
"%PY%" "%COMPONENT%" --check >nul 2>&1
if not errorlevel 1 (
  echo [JARVIS] An activation component is already running and owns Ctrl+Space.
  echo           Nothing to start. To restart it with new code, stop it first:
  echo             "%PY%" "%COMPONENT%" --stop
  "%PY%" "%COMPONENT%" --check
  exit /b 0
)

set "LOGF=%ROOT%\logs\activation.log"
set "ERRLOG=%ROOT%\logs\activation_startup.log"
if not exist "%ROOT%\logs" mkdir "%ROOT%\logs" >nul 2>&1

rem --- prefer pythonw.exe so no console window flashes -------------------
set "RUNNER=pythonw"
where >nul 2>&1 pythonw
if errorlevel 1 (
  echo [JARVIS] NOTE: pythonw.exe was not found; a console window will appear.
  set "RUNNER=%PY%"
)

echo [JARVIS] starting activation component ...
echo          runner : %RUNNER%
echo          script : %COMPONENT%
echo          log    : %LOGF%

rem start /b keeps the process alive after this batch file exits.
rem The child's stdout/stderr are redirected to a file so the resident
rem process does NOT inherit this file's output handles. Otherwise any
rem caller that captures output (a pipe, a CI log, "run | more") would
rem block until the resident component exits, because the pipe only sees
rem EOF once every writer closes it.
start "" /b %RUNNER% "%COMPONENT%" %* >>"%ERRLOG%" 2>&1

rem --- confirm the component is actually resident, not just spawned ------
rem "timeout" aborts with "Input redirection is not supported" whenever its
rem output is redirected, so a portable sleep is used instead.
set /a _waited=0
:waitloop
if %_waited% GEQ 5 goto waited
ping -n 2 127.0.0.1 >nul 2>&1
set /a _waited+=1
goto waitloop
:waited
"%PY%" "%COMPONENT%" --check
if not errorlevel 1 (
  echo.
  echo [JARVIS] OK: the activation component is resident and owns Ctrl+Space.
  echo           Press Ctrl+Space anywhere in Windows to open the JARVIS sidebar.
  echo           Stop it with:  "%PY%" "%COMPONENT%" --stop
  exit /b 0
)

echo.
echo [JARVIS] FAILURE: the activation component is not running.
echo           The most common cause is that another application already owns
echo           Ctrl+Space. Inspect the log to see the exact failing stage:
echo           %LOGF%
exit /b 2