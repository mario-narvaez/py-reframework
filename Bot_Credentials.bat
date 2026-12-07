@echo off
setlocal
set "PROJECT_DIR=%~dp0"
set "PYTHONW=%PROJECT_DIR%.venv\Scripts\pythonw.exe"

if not exist "%PYTHONW%" (
    echo Python environment not found. Run the setup instructions first.
    pause
    exit /b 1
)

set "PYTHONPATH=%PROJECT_DIR%code\python;%PYTHONPATH%"
start "" "%PYTHONW%" -m py_reframework.credential_manager
endlocal
