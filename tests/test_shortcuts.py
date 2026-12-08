"""Tes pembuat pintasan Desktop/Start Menu versi portable. Semua subprocess di-mock."""

import os
import subprocess
import sys
import threading
from unittest.mock import patch

import pytest
from PySide6.QtWidgets import QApplication

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import config
import shortcuts
from ui.pages.settings_page import SettingsPage


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


@pytest.fixture
def cfg_file(tmp_path, monkeypatch):
    path = tmp_path / "config.json"
    monkeypatch.setattr(config, "CONFIG_FILE", str(path))
    return path


EXE = r"D:\Aplikasi\Tim O'Brien\ODM_Studio.exe"


def test_script_memakai_folder_khusus_windows_dan_escape_kutip():
    script = shortcuts.build_shortcut_script(shortcuts.LOCATION_DESKTOP, EXE)
    assert "GetFolderPath('Desktop')" in script
    assert "'ODM Studio Pro.lnk'" in script
    # Kutip tunggal di jalur digandakan agar tidak memutus string PowerShell.
    assert r"$s.TargetPath = 'D:\Aplikasi\Tim O''Brien\ODM_Studio.exe'" in script
    assert r"$s.WorkingDirectory = 'D:\Aplikasi\Tim O''Brien'" in script
    start = shortcuts.build_shortcut_script(shortcuts.LOCATION_START_MENU, EXE)
    assert "GetFolderPath('Programs')" in start
    with pytest.raises(ValueError):
        shortcuts.build_shortcut_script("system32", EXE)


def test_script_tidak_pernah_menghapus_apa_pun():
    for loc in (shortcuts.LOCATION_DESKTOP, shortcuts.LOCATION_START_MENU):
        low = shortcuts.build_shortcut_script(loc, EXE).lower()
        for forbidden in ("remove-item", "del ", "rmdir", "rd ", "erase"):
            assert forbidden not in low


def test_create_shortcut_berhasil_dan_gagal():
    ok_res = subprocess.CompletedProcess([], 0, stdout="C:\\Users\\a\\Desktop\\ODM Studio Pro.lnk\n", stderr="")
    with patch("shortcuts.subprocess.run", return_value=ok_res) as run:
        ok, msg = shortcuts.create_shortcut(shortcuts.LOCATION_DESKTOP, EXE)
    assert ok is True and "Desktop" in msg and "ODM Studio Pro.lnk" in msg
    args = run.call_args[0][0]
    assert args[0] == "powershell" and "-Command" in args

    bad_res = subprocess.CompletedProcess([], 1, stdout="", stderr="Access denied\n")
    with patch("shortcuts.subprocess.run", return_value=bad_res):
        ok, msg = shortcuts.create_shortcut(shortcuts.LOCATION_START_MENU, EXE)
    assert ok is False and "Access denied" in msg

    with patch("shortcuts.subprocess.run", side_effect=OSError("powershell tidak ada")):
        ok, msg = shortcuts.create_shortcut(shortcuts.LOCATION_DESKTOP, EXE)
    assert ok is False and "powershell tidak ada" in msg


def test_mode_pengembangan_tidak_membuat_pintasan(monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert shortcuts.get_portable_exe() is None
    with patch("shortcuts.subprocess.run") as run:
        ok, msg = shortcuts.create_shortcut(shortcuts.LOCATION_DESKTOP)
    assert ok is False and "ODM_Studio.exe" in msg
    run.assert_not_called()


def test_halaman_pengaturan_tombol_shortcut(qapp, cfg_file, monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)
    page = SettingsPage(is_demo_mode=True)
    # Dari kode Python (bukan .exe) tombol dinonaktifkan dengan penjelasan.
    assert not page.btn_shortcut_desktop.isEnabled()
    assert "ODM_Studio.exe" in page.btn_shortcut_desktop.toolTip()

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", EXE)
    page = SettingsPage(is_demo_mode=True)
    assert page.btn_shortcut_desktop.isEnabled() and page.btn_shortcut_start.isEnabled()

    calls = []
    worker_threads = []

    def _fake_create(loc, target_exe=None):
        calls.append(loc)
        worker_threads.append(threading.current_thread() is not threading.main_thread())
        return True, f"OK {loc}"

    monkeypatch.setattr(shortcuts, "create_shortcut", _fake_create)
    page.btn_shortcut_desktop.click()
    page.btn_shortcut_start.click()
    assert calls == [shortcuts.LOCATION_DESKTOP, shortcuts.LOCATION_START_MENU]
    assert all(worker_threads)
    assert page.btn_shortcut_desktop.isEnabled() and page.btn_shortcut_start.isEnabled()
    assert page.lbl_shortcut_feedback.text() == f"OK {shortcuts.LOCATION_START_MENU}"
