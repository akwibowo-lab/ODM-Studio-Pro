@echo off
setlocal
cd /d "%~dp0"

rem ODM Studio Pro hanya dirilis sebagai satu berkas portable (dist\ODM_Studio.exe).
rem Tidak ada installer/uninstaller; pintasan dibuat dari menu Pengaturan di dalam aplikasi.

for /f "delims=" %%v in ('python -c "import version; print(version.__version__)"') do set "APP_VERSION=%%v"
if not defined APP_VERSION (
    echo [ERROR] Gagal membaca versi dari version.py.
    exit /b 1
)

echo [1/2] Memeriksa modul PyInstaller di lingkungan Python aktif...
python -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
    echo PyInstaller belum terpasang. Memasang PyInstaller...
    python -m pip install pyinstaller
)

echo [2/2] Membangun ODM Studio Pro v%APP_VERSION% (dist\ODM_Studio.exe)...
python -m PyInstaller ODM_Studio.spec --noconfirm
if errorlevel 1 (
    echo [ERROR] Gagal membangun dist\ODM_Studio.exe.
    exit /b 1
)

if not exist "dist\ODM_Studio.exe" (
    echo [ERROR] Berkas dist\ODM_Studio.exe tidak ditemukan.
    exit /b 1
)

echo.
echo ======================================================================
echo [SELESAI] Versi portable v%APP_VERSION% siap: %CD%\dist\ODM_Studio.exe
echo ======================================================================
endlocal
