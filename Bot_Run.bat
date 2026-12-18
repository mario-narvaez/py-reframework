@echo off
setlocal
set "PROJECT_DIR=%~dp0"
set "PYTHON=%PROJECT_DIR%.venv\Scripts\python.exe"

if not exist "%PYTHON%" (
    echo Python environment not found. Run the setup instructions first.
    pause
    exit /b 1
)

set "PLAYWRIGHT_BROWSERS_PATH=%PROJECT_DIR%.venv\ms-playwright"
if not exist "%PLAYWRIGHT_BROWSERS_PATH%" (
    echo Chromium is not installed. See docs\setup-and-operation.md.
    pause
    exit /b 1
)

set "PYTHONPATH=%PROJECT_DIR%code\python;%PYTHONPATH%"

rem Arguments, for example from a shortcut or scheduled task, skip the prompt.
set "MODE_ARG="
if not "%~1"=="" goto run
echo How do you want to run the bot?
echo   [V] Visible browser - watch it work
echo   [H] Headless - no browser window, faster
choice /c VH /n /m "Press V or H: "
if "%ERRORLEVEL%"=="2" (
    set "MODE_ARG=--headless"
    echo Running headless.
) else (
    echo Running with a visible browser.
)
echo.

:run
pushd "%PROJECT_DIR%"
"%PYTHON%" -m py_reframework.run %MODE_ARG% %*
set "EXIT_CODE=%ERRORLEVEL%"
popd
echo.
pause
endlocal & exit /b %EXIT_CODE%
