@echo off
setlocal
set "HERE=%~dp0"
set "VENV=%HERE%.venv"

if not exist "%VENV%\Scripts\python.exe" (
    set "PYTHON="
    where py >nul 2>nul && py -3 -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul && set "PYTHON=py -3"
    if not defined PYTHON (
        where python >nul 2>nul && python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul && set "PYTHON=python"
    )
    if not defined PYTHON (
        echo Python 3.10 or newer was not found.
        echo Install it from https://www.python.org/downloads/ and run this file again.
        exit /b 1
    )
    %PYTHON% -m venv "%VENV%"
    if errorlevel 1 (
        echo Could not create a virtual environment.
        rmdir /s /q "%VENV%" 2>nul
        exit /b 1
    )
)

"%VENV%\Scripts\python.exe" -c "import pulp" >nul 2>nul
if errorlevel 1 (
    "%VENV%\Scripts\python.exe" -m pip install --quiet -r "%HERE%requirements.txt"
    if errorlevel 1 exit /b 1
)

"%VENV%\Scripts\python.exe" "%HERE%puzzle_ilp.py" %*
exit /b %errorlevel%
