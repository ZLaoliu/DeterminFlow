@echo off
setlocal
cd /d "%~dp0"

powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0desktop\scripts\install_local_backend.ps1" -Launch %*
set "INSTALL_EXIT=%ERRORLEVEL%"

echo.
if not "%INSTALL_EXIT%"=="0" (
    echo Installation failed. Review the error above.
) else (
    echo Installation succeeded. DeterminFlow has been started.
)
echo.
pause
exit /b %INSTALL_EXIT%
