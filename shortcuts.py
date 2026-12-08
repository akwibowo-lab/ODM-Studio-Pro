"""
Pembuatan pintasan Windows (.lnk) untuk versi portable ODM Studio Pro.

ODM Studio hanya dirilis sebagai satu berkas ODM_Studio.exe tanpa installer,
sehingga tidak ada uninstaller. Modul ini hanya MENULIS satu berkas .lnk per
lokasi dan tidak pernah menghapus berkas atau folder apa pun.
"""

import ntpath
import os
import subprocess
import sys

import config
from version import APP_NAME

LOCATION_DESKTOP = "desktop"
LOCATION_START_MENU = "start_menu"

# Nama folder khusus untuk [Environment]::GetFolderPath. Memakai API Windows
# (bukan menebak %USERPROFILE%\Desktop) agar Desktop yang dipindah ke OneDrive tetap benar.
_SPECIAL_FOLDERS = {
    LOCATION_DESKTOP: "Desktop",
    LOCATION_START_MENU: "Programs",
}

SHORTCUT_FILENAME = f"{APP_NAME}.lnk"


def get_portable_exe() -> str | None:
    """Jalur ODM_Studio.exe yang sedang berjalan, atau None saat dijalankan dari kode Python."""
    if getattr(sys, "frozen", False):
        return os.path.abspath(sys.executable)
    return None


def _ps_quote(value: str) -> str:
    """Membungkus teks sebagai string PowerShell berkutip tunggal yang aman."""
    return "'" + value.replace("'", "''") + "'"


def build_shortcut_script(location: str, target_exe: str) -> str:
    """Menyusun perintah PowerShell untuk membuat satu pintasan; mencetak jalur .lnk."""
    if location not in _SPECIAL_FOLDERS:
        raise ValueError(f"Lokasi pintasan tidak dikenal: {location}")
    folder = _SPECIAL_FOLDERS[location]
    work_dir = ntpath.dirname(target_exe)  # jalur Windows, juga saat tes di Linux
    return (
        f"$dir = [Environment]::GetFolderPath('{folder}'); "
        f"$lnk = Join-Path $dir {_ps_quote(SHORTCUT_FILENAME)}; "
        "$ws = New-Object -ComObject WScript.Shell; "
        "$s = $ws.CreateShortcut($lnk); "
        f"$s.TargetPath = {_ps_quote(target_exe)}; "
        f"$s.WorkingDirectory = {_ps_quote(work_dir)}; "
        f"$s.IconLocation = {_ps_quote(target_exe + ',0')}; "
        f"$s.Description = {_ps_quote(APP_NAME)}; "
        "$s.Save(); "
        "Write-Output $lnk"
    )


def create_shortcut(location: str, target_exe: str | None = None) -> tuple[bool, str]:
    """Membuat pintasan ke ODM_Studio.exe. Mengembalikan (berhasil, pesan untuk pengguna)."""
    target = target_exe or get_portable_exe()
    if not target:
        return False, "Pintasan hanya bisa dibuat dari ODM_Studio.exe, bukan dari mode pengembangan."
    if sys.platform != "win32" and target_exe is None:
        return False, "Pintasan hanya tersedia di Windows."
    script = build_shortcut_script(location, target)
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
            capture_output=True,
            text=True,
            timeout=30,
            **config.get_silent_kwargs(),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"Gagal membuat pintasan: {exc}"
    if res.returncode != 0:
        detail = (res.stderr or "").strip().splitlines()
        return False, "Gagal membuat pintasan" + (f": {detail[-1]}" if detail else ".")
    lnk_path = (res.stdout or "").strip().splitlines()
    place = "Desktop" if location == LOCATION_DESKTOP else "Start Menu"
    return True, f"Pintasan dibuat di {place}" + (f" ({lnk_path[-1]})." if lnk_path else ".")
