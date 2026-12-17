@echo off
setlocal
cd /d "%~dp0"

powershell.exe -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 1 http://127.0.0.1:5000 | Out-Null; exit 0 } catch { exit 1 }"
if errorlevel 1 (
    if exist ".venv\Scripts\python.exe" (
        start "MediStock Server" cmd /k ""%~dp0.venv\Scripts\python.exe" app.py"
    ) else (
        start "MediStock Server" cmd /k "py app.py"
    )
    timeout /t 3 /nobreak >nul
)

start "" "http://127.0.0.1:5000"
endlocal
