@echo off
setlocal
cd /d "%~dp0"
echo ========================================================
echo Menjalankan ODM Studio Pro dalam MODE DEMO (Tanpa Docker)
echo ========================================================
python app_qt.py --demo
if errorlevel 1 (
    echo.
    echo Aplikasi berhenti dengan error code %errorlevel%.
    pause
)
endlocal

