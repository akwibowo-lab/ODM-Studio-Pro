"""Tes opsi 'Paksa CPU' di Pengaturan. Semua subprocess di-mock."""

import os
from unittest.mock import patch

import pytest
from PySide6.QtWidgets import QApplication

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import config
import odm_engine
from ui.pages.process_page import ProcessPage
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


def test_decide_use_gpu():
    assert odm_engine.decide_use_gpu(True, False) is True
    assert odm_engine.decide_use_gpu(True, True) is False
    assert odm_engine.decide_use_gpu(False, False) is False


def test_force_cpu_config_roundtrip(cfg_file):
    assert config.get_force_cpu() is False
    assert config.set_force_cpu(True) is True
    assert config.get_force_cpu() is True
    config.set_force_cpu(False)
    assert config.load_config()["processing_mode"] == "auto"


def test_settings_segment_saves_and_emits(qapp, cfg_file):
    page = SettingsPage(is_demo_mode=True)
    emitted = []
    page.processing_mode_changed.connect(emitted.append)

    page.mode_segmented.buttons[1].click()
    assert config.get_force_cpu() is True
    assert emitted == [True]

    page.mode_segmented.buttons[0].click()
    assert config.get_force_cpu() is False
    assert emitted == [True, False]


def test_process_page_uses_cpu_image_when_forced(qapp, cfg_file, tmp_path):
    config.set_force_cpu(True)
    page = ProcessPage(is_demo_mode=True)
    page.is_demo_mode = False  # jalankan jalur cek sungguhan dengan subprocess di-mock
    page.workspace_dir = str(tmp_path)

    with patch("odm_engine.check_docker_status", return_value={"installed": True, "running": True}), \
         patch("odm_engine.check_gpu_info", return_value={"has_nvidia": True, "name": "RTX 3060"}), \
         patch("odm_engine.check_odm_image", return_value=True) as mock_img, \
         patch("odm_engine.check_disk_space", return_value={"free_gb": 100.0, "status": "safe"}):
        page.run_system_checks_async()
        for _ in range(100):
            qapp.processEvents()
            if mock_img.called and page.use_gpu is False:
                break
            import time
            time.sleep(0.02)

    mock_img.assert_called_with(odm_engine.ODM_IMAGE_CPU)
    assert page.use_gpu is False
    assert "dipaksa CPU" in page.item_gpu["sub"].text()


def test_version_single_source():
    """Versi hanya ditulis di version.py; skrip build membacanya dari sana."""
    import version

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    assert version.__version__
    with open(os.path.join(root, "build.bat"), encoding="utf-8") as f:
        bat = f.read()
    assert version.__version__ not in bat
    assert "import version" in bat


def test_run_finished_notification(qapp, cfg_file):
    """Proses selesai/gagal memancarkan run_finished; jendela tidak aktif memicu alert taskbar."""
    from ui.main_window import MainWindow

    win = MainWindow(is_demo_mode=True)
    page = win.page_process
    received = []
    page.run_finished.connect(lambda *a: received.append(a))

    with patch.object(win, "isActiveWindow", return_value=False), \
         patch("ui.main_window.QApplication.alert") as mock_alert, \
         patch("ui.main_window.QSystemTrayIcon.isSystemTrayAvailable", return_value=False):
        page.set_page_state("running")
        page._on_process_finished(1)
        assert mock_alert.called

    assert received and received[-1][0] == "failed"

    with patch.object(win, "isActiveWindow", return_value=True), \
         patch("ui.main_window.QApplication.alert") as mock_alert:
        page.set_page_state("running")
        page._on_process_finished(0)
        assert not mock_alert.called
    assert received[-1][0] == "success"
    win.close()


def test_sidebar_gpu_badge_follows_force_cpu(qapp, cfg_file):
    """Label GPU di sidebar ikut berubah saat opsi Paksa CPU diaktifkan/dimatikan."""
    from ui.main_window import MainWindow

    win = MainWindow(is_demo_mode=True)
    assert win.gpu_text.text() == "GPU NVIDIA terdeteksi"

    win.page_settings.mode_segmented.buttons[1].click()
    assert win.gpu_text.text() == "Mode Paksa CPU (image CPU)"

    win.page_settings.mode_segmented.buttons[0].click()
    assert win.gpu_text.text() == "GPU NVIDIA terdeteksi"
    win.close()
