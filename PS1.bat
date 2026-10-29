@echo off
setlocal
cd /d "%~dp0"
where powershell.exe >nul 2>nul
if errorlevel 1 (
    echo ERROR: Windows PowerShell is required.
    pause
    exit /b 1
)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0PS1.ps1" %*
if errorlevel 1 (
    echo.
    echo PS1 stopped with an error. Read the message above or share the support bundle.
    pause
    exit /b 1
)
endlocal
