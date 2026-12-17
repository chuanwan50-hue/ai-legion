@echo off
setlocal DisableDelayedExpansion

set "DO_PAUSE=1"
if defined BEAVER_NO_PAUSE set "DO_PAUSE=0"

pushd "%~dp0"
if errorlevel 1 (
    echo [FAIL] Cannot open script directory.
    if "%DO_PAUSE%"=="1" pause
    exit /b 2
)

chcp 65001 >nul 2>&1

set "CHECK_PY=.\win_self_check.py"
if not exist "%CHECK_PY%" (
    echo [FAIL] Missing win_self_check.py next to this .cmd file.
    popd
    if "%DO_PAUSE%"=="1" pause
    exit /b 2
)

set "APP_ARG="
set "PY_EXE="
set "FIRST_ARG=%~1"
if defined FIRST_ARG if not "%FIRST_ARG:~0,1%"=="-" if exist "%FIRST_ARG%\runtime\python.exe" set "APP_ARG=%FIRST_ARG%"
if defined APP_ARG set "PY_EXE=%APP_ARG%\runtime\python.exe"
if not defined PY_EXE if /i "%~1"=="--app-dir" if exist "%~2\runtime\python.exe" set "PY_EXE=%~2\runtime\python.exe"

if not defined PY_EXE if exist ".\runtime\python.exe" if exist ".\core\panel.py" set "PY_EXE=.\runtime\python.exe"
if not defined PY_EXE if exist ".\Windows\runtime\python.exe" if exist ".\Windows\core\panel.py" set "PY_EXE=.\Windows\runtime\python.exe"
if not defined PY_EXE (
    for /d %%D in (*) do (
        if not defined PY_EXE if exist "%%~D\runtime\python.exe" if exist "%%~D\core\panel.py" set "PY_EXE=%%~D\runtime\python.exe"
    )
)
if not defined PY_EXE (
    for /d %%D in (*) do (
        for /d %%E in ("%%~D\*") do (
            if not defined PY_EXE if exist "%%~E\runtime\python.exe" if exist "%%~E\core\panel.py" set "PY_EXE=%%~E\runtime\python.exe"
        )
    )
)

if not defined PY_EXE (
    echo [FAIL] Cannot find bundled runtime\python.exe and core\panel.py.
    echo        Place this .cmd and win_self_check.py inside or next to the unpacked folder,
    echo        or drag the unpacked folder onto this .cmd file.
    popd
    if "%DO_PAUSE%"=="1" pause
    exit /b 2
)

if /i "%~1"=="--no-pause" set "DO_PAUSE=0"
if /i "%~2"=="--no-pause" set "DO_PAUSE=0"
if /i "%~3"=="--no-pause" set "DO_PAUSE=0"
if /i "%~4"=="--no-pause" set "DO_PAUSE=0"
if /i "%~5"=="--no-pause" set "DO_PAUSE=0"
if /i "%~6"=="--no-pause" set "DO_PAUSE=0"

"%PY_EXE%" -I -B -X utf8 "%CHECK_PY%" %*
set "RC=%ERRORLEVEL%"

popd
if "%DO_PAUSE%"=="1" (
    echo.
    echo Exit code: %RC%
    pause
)
exit /b %RC%
