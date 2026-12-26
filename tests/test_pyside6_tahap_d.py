"""
Pengujian offscreen PySide6 untuk Tahap D:
- WebODMPage (deteksi path, start/stop WebODM & shutdown_wsl di worker, log di LogView)
- SettingsPage (penyimpanan & sinkronisasi workspace_dir dan webodm_path, utilitas sistem, sinkronisasi tema)
- CreditsPage (atribusi resmi GPLv3, Akut Wibowo, dan opendronemap.org)
- FirstRunWizardDialog (muncul otomatis saat workspace belum diatur, dilewati saat --demo)
Seluruh pemanggilan subprocess, Docker, WSL, dan webbrowser di-mock penuh.
"""

import os
from unittest.mock import patch

import pytest
from PySide6.QtWidgets import QApplication

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import config
from ui.first_run_wizard import FirstRunWizardDialog, should_show_first_run_wizard
from ui.main_window import MainWindow
from ui.pages.colab_page import ColabPage
from ui.pages.credits_page import CreditsPage, ODM_DOCS_URL
from ui.pages.settings_page import SettingsPage
from ui.pages.webodm_page import WebODMPage


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_webodm_page_path_detection_and_worker_actions(qapp, tmp_path, monkeypatch):
    """Menguji deteksi path WebODM, start/stop WebODM & shutdown_wsl di worker, serta LogView."""
    cfg_file = str(tmp_path / "config.json")
    monkeypatch.setattr(config, "CONFIG_FILE", cfg_file)

    fake_webodm_dir = tmp_path / "WebODM_Install"
    fake_webodm_dir.mkdir()
    fake_ws_dir = tmp_path / "Workspace_ODM"
    fake_ws_dir.mkdir()

    config.save_config(
        {
            "workspace_dir": str(fake_ws_dir),
            "webodm_path": str(fake_webodm_dir),
        }
    )

    page = WebODMPage(is_demo_mode=False)
    assert page.webodm_path == str(fake_webodm_dir)
    assert page.status_pill.text() == "Siap"

    # Uji perubahan folder WebODM tersimpan ke config.json
    new_webodm_dir = tmp_path / "WebODM_Baru"
    new_webodm_dir.mkdir()
    page.set_webodm_path(str(new_webodm_dir), save=True)
    assert config.load_config()["webodm_path"] == str(new_webodm_dir)

    # Uji start_webodm memanggil start_webodm_process di worker dan mengalirkan log ke LogView
    def fake_start_webodm(webodm_path, workspace_dir, on_line=None):
        if on_line:
            on_line("Starting WebODM containers...")
            on_line("WebODM listening on port 8000")
        return 0

    with patch("odm_engine.start_webodm_process", side_effect=fake_start_webodm) as mock_start:
        page.start_webodm()
        if page.worker_thread is not None:
            page.worker_thread.join(timeout=2.0)
        qapp.processEvents()

        assert mock_start.called
        args, kwargs = mock_start.call_args
        assert kwargs["webodm_path"] == str(new_webodm_dir)
        assert kwargs["workspace_dir"] == str(fake_ws_dir)
        assert page.server_state == "running"
        assert page.status_pill.text() == "Berjalan"

        log_text = page.log_view.text_edit.toPlainText()
        assert "Starting WebODM containers..." in log_text
        assert "WebODM listening on port 8000" in log_text

    # Uji buka dashboard localhost:8000
    with patch("webbrowser.open") as mock_browser:
        page.open_dashboard()
        mock_browser.assert_called_once_with("http://localhost:8000")

    # Uji stop_webodm memanggil stop_webodm_process diikuti shutdown_wsl di worker
    call_order = []

    def fake_stop_webodm(webodm_path, on_line=None):
        call_order.append("stop_webodm")
        if on_line:
            on_line("Stopping WebODM containers...")
        return 0

    def fake_shutdown_wsl():
        call_order.append("shutdown_wsl")
        return 0

    with patch("odm_engine.stop_webodm_process", side_effect=fake_stop_webodm) as mock_stop, \
         patch("odm_engine.shutdown_wsl", side_effect=fake_shutdown_wsl) as mock_wsl:
        page.stop_webodm()
        if page.worker_thread is not None:
            page.worker_thread.join(timeout=2.0)
        qapp.processEvents()

        assert mock_stop.called
        assert mock_wsl.called
        assert call_order == ["stop_webodm", "shutdown_wsl"]
        assert page.server_state == "stopped"
        assert page.status_pill.text() == "Berhenti"

        log_text_after = page.log_view.text_edit.toPlainText()
        assert "Stopping WebODM containers..." in log_text_after


def test_settings_page_sync_and_utilities(qapp, tmp_path, monkeypatch):
    """Menguji penyimpanan & sinkronisasi direktori, tombol utilitas sistem, dan tema di SettingsPage."""
    cfg_file = str(tmp_path / "config.json")
    monkeypatch.setattr(config, "CONFIG_FILE", cfg_file)

    ws_initial = tmp_path / "WS_Awal"
    ws_initial.mkdir()
    config.save_config({"workspace_dir": str(ws_initial), "theme": "dark"})

    with patch("odm_engine.check_docker_status", return_value={"installed": True, "running": True}), \
         patch("odm_engine.check_gpu_info", return_value={"has_nvidia": True, "name": "RTX 4070"}), \
         patch("odm_engine.check_odm_image", return_value=True), \
         patch("odm_engine.check_disk_space", return_value={"free_gb": 64.0, "status": "safe"}):

        win = MainWindow(is_demo_mode=False)
        settings: SettingsPage = win.page_settings

        # 1. Perubahan workspace_dir dan webodm_path di SettingsPage tersimpan & tersinkronisasi
        ws_baru = tmp_path / "WS_Baru"
        ws_baru.mkdir()
        webodm_baru = tmp_path / "WebODM_Path_Baru"
        webodm_baru.mkdir()

        settings.entry_workspace.setText(str(ws_baru))
        settings.entry_webodm.setText(str(webodm_baru))
        settings.save_directories()
        qapp.processEvents()

        saved_cfg = config.load_config()
        assert saved_cfg["workspace_dir"] == str(ws_baru)
        assert saved_cfg["webodm_path"] == str(webodm_baru)

        # Tersinkronisasi ke halaman Proyek, Proses ODM, dan WebODM
        assert win.page_projects.workspace_dir == str(ws_baru)
        assert win.page_process.workspace_dir == str(ws_baru)
        assert win.page_webodm.workspace_dir == str(ws_baru)
        assert win.page_webodm.webodm_path == str(webodm_baru)

        # 2. Sinkronisasi tema antara SettingsPage, sakelar sidebar MainWindow, dan config.json
        settings.select_theme("light")
        qapp.processEvents()
        assert win.current_theme == "light"
        assert not win.theme_toggle.isChecked()
        assert config.get_theme() == "light"

        # Ubah dari sidebar -> SettingsPage ikut tersinkronisasi
        win.on_theme_toggled(True)
        qapp.processEvents()
        assert win.current_theme == "dark"
        assert settings.current_theme == "dark"
        assert settings.theme_segmented.selected_index == 0
        assert config.get_theme() == "dark"

        # 3. Tombol utilitas memanggil fungsi engine (mock)
        with patch("odm_engine.start_docker_desktop_background", return_value=True) as mock_start_docker:
            settings.btn_start_docker.click()
            assert mock_start_docker.called

        with patch("webbrowser.open") as mock_browser:
            settings.btn_download_docker.click()
            mock_browser.assert_called_once_with(config.DOCKER_DOWNLOAD_URL)

        with patch("odm_engine.shutdown_wsl", return_value=0) as mock_wsl:
            settings.btn_clean_ram.click()
            if settings.worker_thread is not None:
                settings.worker_thread.join(timeout=2.0)
            qapp.processEvents()
            assert mock_wsl.called

        win.close()


def test_credits_page_attribution_and_links(qapp):
    """Memastikan halaman Kredit & ODM menampilkan atribusi Akut Wibowo, GPLv3, dan opendronemap.org."""
    page = CreditsPage()

    attr_text = page.lbl_attribution.text()
    assert "Akut Wibowo" in page.lbl_author.text()
    assert "OpenDroneMap (ODM)" in attr_text
    assert "GNU General Public License v3 (GPLv3)" in attr_text
    assert "https://www.opendronemap.org" in attr_text
    assert config.ODM_WEBSITE_URL in attr_text

    with patch("webbrowser.open") as mock_browser:
        page.btn_open_website.click()
        mock_browser.assert_called_once_with(config.ODM_WEBSITE_URL)

    with patch("webbrowser.open") as mock_browser_docs:
        page.btn_open_docs.click()
        mock_browser_docs.assert_called_once_with(ODM_DOCS_URL)


def test_colab_page_info_and_link(qapp):
    """Memastikan halaman ODM Colab Studio menampilkan info dan membuka halaman proyeknya."""
    page = ColabPage()

    assert page.lbl_title.text() == "ODM Colab Studio"
    assert "Google Colab" in page.lbl_features.text()
    assert config.ODM_COLAB_STUDIO_URL == "https://akutwibowo.com/project/odm-colab-studio"

    with patch("webbrowser.open") as mock_browser:
        page.btn_open_colab.click()
        mock_browser.assert_called_once_with(config.ODM_COLAB_STUDIO_URL)


def test_first_run_wizard_trigger_and_save(qapp, tmp_path, monkeypatch):
    """Menguji logika kemunculan FirstRunWizardDialog dan penyimpanan workspace awal."""
    cfg_file = str(tmp_path / "config.json")
    monkeypatch.setattr(config, "CONFIG_FILE", cfg_file)

    # Saat config.json belum ada: harus muncul di mode normal, dilewati di mode demo
    assert should_show_first_run_wizard(is_demo_mode=False) is True
    assert should_show_first_run_wizard(is_demo_mode=True) is False

    target_ws = tmp_path / "Proyek_Drone_Pertama"
    with patch("odm_engine.check_docker_status", return_value={"installed": True, "running": True}), \
         patch("odm_engine.check_gpu_info", return_value={"has_nvidia": True, "name": "RTX 3060"}), \
         patch("odm_engine.check_odm_image", return_value=True), \
         patch("odm_engine.check_disk_space", return_value={"free_gb": 50.0, "status": "safe"}):

        wizard = FirstRunWizardDialog(is_demo_mode=False)
        wizard.entry_workspace.setText(str(target_ws))
        saved_path = wizard.save_and_close()

        assert saved_path == str(target_ws)
        assert os.path.isdir(str(target_ws))
        assert config.load_config()["workspace_dir"] == str(target_ws)
        assert should_show_first_run_wizard(is_demo_mode=False) is False

    # Meskipun workspace_dir sudah ada, wizard tetap muncul bila Docker belum jalan atau image ODM belum ada
    with patch("odm_engine.check_docker_status", return_value={"installed": False, "running": False}), \
         patch("odm_engine.check_odm_image", return_value=False):
        assert should_show_first_run_wizard(is_demo_mode=False) is True

    with patch("odm_engine.check_docker_status", return_value={"installed": True, "running": True}), \
         patch("odm_engine.check_odm_image", return_value=False):
        assert should_show_first_run_wizard(is_demo_mode=False) is True


def test_first_run_wizard_prerequisite_guides_and_pull(qapp, tmp_path, monkeypatch):
    """Menguji panduan interaktif dan aksi unduh image ODM saat prasyarat belum terpenuhi."""
    cfg_file = str(tmp_path / "config.json")
    monkeypatch.setattr(config, "CONFIG_FILE", cfg_file)
    ws_dir = tmp_path / "WS_Ready"
    ws_dir.mkdir()
    config.save_config({"workspace_dir": str(ws_dir)})

    # 1. Kondisi Docker belum terpasang: pastikan teks panduan tidak terpotong dan tombol memiliki &&
    with patch("odm_engine.check_docker_status", return_value={"installed": False, "running": False}), \
         patch("odm_engine.check_gpu_info", return_value={"has_nvidia": True, "name": "RTX 2060"}), \
         patch("odm_engine.check_odm_image", return_value=False), \
         patch("odm_engine.check_disk_space", return_value={"free_gb": 100.0, "status": "safe"}):

        wiz_missing = FirstRunWizardDialog(is_demo_mode=False)
        wiz_missing.show()
        qapp.processEvents()

        assert wiz_missing.btn_save.text() == "Simpan && Masuk ke Aplikasi"
        assert not wiz_missing.guide_box.isHidden()
        assert "Langkah 1 - Pasang Docker Desktop" in wiz_missing.lbl_guide_steps.text()
        assert "Langkah 2 - Unduh Image OpenDroneMap" in wiz_missing.lbl_guide_steps.text()
        assert wiz_missing.lbl_guide_steps.height() >= 84
        assert wiz_missing.guide_box.height() >= 150
        wiz_missing.close()

    # 2. Kondisi Docker aktif tetapi image opendronemap/odm:gpu belum ada
    with patch("odm_engine.check_docker_status", return_value={"installed": True, "running": True}), \
         patch("odm_engine.check_gpu_info", return_value={"has_nvidia": True, "name": "RTX 2060"}), \
         patch("odm_engine.check_odm_image", return_value=False), \
         patch("odm_engine.check_disk_space", return_value={"free_gb": 100.0, "status": "safe"}):

        wizard = FirstRunWizardDialog(is_demo_mode=False)
        wizard.show()
        qapp.processEvents()

        assert not wizard.guide_box.isHidden()
        assert not wizard.btn_pull_image.isHidden()
        assert "opendronemap/odm:gpu" in wizard.lbl_guide_steps.text()

        # Uji tombol pull image memanggil ODMProcessRunner.start dengan docker pull
        with patch.object(wizard.pull_runner, "start") as mock_runner_start:
            wizard.btn_pull_image.click()
            assert mock_runner_start.called
            _, kwargs = mock_runner_start.call_args
            assert kwargs["cmd_list"] == ["docker", "pull", "opendronemap/odm:gpu"]

        wizard.close()


def test_process_page_responsive_no_overlap(qapp, tmp_path, monkeypatch):
    """Memastikan kartu preset dan baris checklist di ProcessPage tidak tumpang tindih pada ukuran minimum."""
    cfg_file = str(tmp_path / "config.json")
    monkeypatch.setattr(config, "CONFIG_FILE", cfg_file)
    ws_dir = tmp_path / "WS_OverlapCheck"
    ws_dir.mkdir()
    config.save_config({"workspace_dir": str(ws_dir)})

    win = MainWindow(is_demo_mode=True)
    win.resize(1100, 720)
    win.show()
    win.switch_page(1)
    qapp.processEvents()

    proc = win.page_process
    assert len(proc.preset_cards) == 3

    # Pastikan ketiga PresetCard memiliki tinggi >= 68 px dan koordinat Y saling terpisah (tidak bertumpuk)
    for i, card in enumerate(proc.preset_cards):
        assert card.height() >= 68
        if i > 0:
            prev = proc.preset_cards[i - 1]
            assert card.y() >= prev.y() + prev.height()

    # Pastikan keempat baris checklist memiliki tinggi >= 40 px dan tidak bertumpuk
    check_rows = [
        proc.item_docker["container"],
        proc.item_gpu["container"],
        proc.item_image["container"],
        proc.item_disk["container"],
    ]
    for i, row in enumerate(check_rows):
        assert row.height() >= 40
        if i > 0:
            prev_row = check_rows[i - 1]
            assert row.y() >= prev_row.y() + prev_row.height()

    win.close()


def test_process_page_no_horizontal_clipping_and_sidebar_expands_right_pane(qapp, tmp_path, monkeypatch):
    """Kartu Proses ODM tidak terpotong di 1280x800 dan pane kanan melebar saat sidebar diciutkan."""
    cfg_file = str(tmp_path / "config.json")
    monkeypatch.setattr(config, "CONFIG_FILE", cfg_file)
    ws_dir = tmp_path / "WS_LayoutCheck"
    ws_dir.mkdir()
    config.save_config({"workspace_dir": str(ws_dir)})

    win = MainWindow(is_demo_mode=True)
    win.resize(1280, 800)
    win.show()
    win.switch_page(1)
    qapp.processEvents()

    proc = win.page_process
    for state in ("ready", "running", "success"):
        proc.set_page_state(state)
        qapp.processEvents()
        vp_w = proc.scroll_area.viewport().width()
        assert proc.scroll_content.width() <= vp_w, (
            f"State '{state}' meluber: content={proc.scroll_content.width()} > viewport={vp_w}"
        )
        assert proc.right_card.x() + proc.right_card.width() <= proc.scroll_content.width()
        assert proc.queue_card.x() + proc.queue_card.width() <= proc.scroll_content.width()

    expanded_stack_w = win.stack.width()
    expanded_right_w = proc.right_card.width()
    assert win.sidebar.width() == win.SIDEBAR_EXPANDED_WIDTH

    # Ciutkan sidebar -> area kanan wajib melebar (+176 px), tidak boleh ikut mengecil
    win.toggle_sidebar()
    qapp.processEvents()
    assert win.sidebar_collapsed is True
    assert win.sidebar.width() == win.SIDEBAR_COLLAPSED_WIDTH
    assert win.stack.width() >= expanded_stack_w + 170
    assert proc.right_card.width() >= expanded_right_w + 150

    # Buka kembali sidebar -> kembali ke lebar semula
    win.toggle_sidebar()
    qapp.processEvents()
    assert win.sidebar_collapsed is False
    assert win.sidebar.width() == win.SIDEBAR_EXPANDED_WIDTH
    assert win.stack.width() == expanded_stack_w

    win.close()


def test_pyinstaller_spec_and_legacy_archive():
    """Memastikan ODM_Studio.spec mengarah ke app_qt.py dan odm_studio_v2.py telah diarsipkan ke _legacy/."""
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    spec_path = os.path.join(repo_root, "ODM_Studio.spec")
    assert os.path.isfile(spec_path)

    with open(spec_path, "r", encoding="utf-8") as f:
        spec_content = f.read()

    assert "app_qt.py" in spec_content
    assert "ui.main_window" in spec_content
    assert "ui.first_run_wizard" in spec_content
    assert "odm_studio_v2.py" not in spec_content

    legacy_v2 = os.path.join(repo_root, "_legacy", "odm_studio_v2.py")
    assert os.path.isfile(legacy_v2)

