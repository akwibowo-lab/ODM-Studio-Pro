@echo off
setlocal
cd /d "%~dp0"
echo Menjalankan ODM Studio Pro (PySide6)...
python app_qt.py
if errorlevel 1 (
    echo.
    echo Aplikasi berhenti dengan error code %errorlevel%.
    pause
)
endlocal
