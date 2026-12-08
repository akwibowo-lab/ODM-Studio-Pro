"""
Pengujian offscreen PySide6 untuk Halaman Proses ODM, Mesin Status,
System Monitor, Parser Log, dan Modul Projects.
Semua pemanggilan Docker, subprocess, dan shutdown di-mock (zero real subprocess).
"""

import os
from unittest.mock import MagicMock, patch
import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

import log_parser
from log_parser import stage_index, calculate_stage_fills
import projects
from projects import list_projects, count_photos
import system_monitor
from system_monitor import parse_nvidia_smi_output, get_ram_stats, get_disk_stats
from ui.widgets import LogView, StepBar, ShutdownBanner
from ui.pages.process_page import ProcessPage
from ui.main_window import MainWindow


@pytest.fixture(scope="session")
def qapp():
    """Memastikan instance QApplication aktif untuk pengujian offscreen."""
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


# =============================================================================
# 1. TEST STAGE_INDEX & CALCULATE_STAGE_FILLS
# =============================================================================

def test_stage_index_all_ranges():
    # 0: Foto (<= 10%)
    assert stage_index(0.00) == 0
    assert stage_index(0.05) == 0
    assert stage_index(0.10) == 0
    assert stage_index(10) == 0  # Format 0-100

    # 1: Fitur (20% & 35%)
    assert stage_index(0.20) == 1
    assert stage_index(0.35) == 1
    assert stage_index(20) == 1

    # 2: SfM (50%)
    assert stage_index(0.50) == 2
    assert stage_index(50) == 2

    # 3: Dense (65% s/d 80%)
    assert stage_index(0.65) == 3
    assert stage_index(0.68) == 3
    assert stage_index(0.75) == 3
    assert stage_index(0.80) == 3
    assert stage_index(80) == 3

    # 4: DEM (88%)
    assert stage_index(0.88) == 4
    assert stage_index(88) == 4

    # 5: Ortho (95% & 100%)
    assert stage_index(0.95) == 5
    assert stage_index(1.00) == 5
    assert stage_index(100) == 5


def test_calculate_stage_fills():
    # Di awal (0%): semua 0.0
    fills_0 = calculate_stage_fills(0.0)
    assert len(fills_0) == 6
    assert fills_0[0] == 0.0
    assert all(f == 0.0 for f in fills_0)

    # Di tengah SfM (0.425 -> antara 0.35 dan 0.50)
    fills_sfm = calculate_stage_fills(0.425)
    assert fills_sfm[0] == 1.0  # Foto selesai penuh
    assert fills_sfm[1] == 1.0  # Fitur selesai penuh
    assert 0.0 < fills_sfm[2] < 1.0  # SfM terisi sebagian
    assert fills_sfm[3] == 0.0  # Dense belum
    assert fills_sfm[4] == 0.0  # DEM belum
    assert fills_sfm[5] == 0.0  # Ortho belum

    # Di akhir (100%): semua 1.0
    fills_100 = calculate_stage_fills(1.0)
    assert all(f == 1.0 for f in fills_100)


# =============================================================================
# 2. TEST SYSTEM_MONITOR PARSING
# =============================================================================

def test_parse_nvidia_smi_output_valid():
    sample_out = "64, 4096, 8192\n"
    res = parse_nvidia_smi_output(sample_out)
    assert res["available"] is True
    assert res["gpu_pct"] == 64.0
    assert res["gpu_text"] == "64%"
    assert res["vram_pct"] == 50.0
    assert res["vram_used_mb"] == 4096
    assert res["vram_total_mb"] == 8192


def test_parse_nvidia_smi_output_empty_or_error():
    res_empty = parse_nvidia_smi_output("")
    assert res_empty["available"] is False
    assert res_empty["gpu_text"] == "n/a"
    assert res_empty["vram_text"] == "n/a"

    res_garbage = parse_nvidia_smi_output("Error: GPU not responding")
    assert res_garbage["available"] is False
    assert res_garbage["gpu_text"] == "n/a"


def test_get_ram_stats():
    stats = get_ram_stats()
    assert "ram_pct" in stats
    assert "ram_text" in stats
    assert stats["ram_pct"] >= 0.0


def test_get_disk_stats(tmp_path):
    stats = get_disk_stats(str(tmp_path))
    assert "disk_free_gb" in stats
    assert "disk_text" in stats
    assert stats["disk_free_gb"] >= 0.0


# =============================================================================
# 3. TEST PROJECTS MODULE
# =============================================================================

def test_list_projects_and_filtering(tmp_path):
    # Buat direktori proyek valid dan invalid
    (tmp_path / "2611-01_PetaNormal").mkdir()
    (tmp_path / "2611-02_ProyekBagus").mkdir()
    (tmp_path / "_arsip_v1").mkdir()  # Harus diabaikan (berawalan _)
    (tmp_path / ".git").mkdir()       # Harus diabaikan (berawalan .)
    (tmp_path / "__pycache__").mkdir()  # Harus diabaikan (ignored)
    (tmp_path / "build").mkdir()        # Harus diabaikan (ignored)
    (tmp_path / "catatan.txt").write_text("bukan folder")  # Bukan folder

    proj_list = list_projects(str(tmp_path))
    assert "2611-02_ProyekBagus" in proj_list
    assert "2611-01_PetaNormal" in proj_list
    assert "_arsip_v1" not in proj_list
    assert ".git" not in proj_list
    assert "__pycache__" not in proj_list
    assert "build" not in proj_list
    assert "catatan.txt" not in proj_list

    # Pastikan terurut descending
    assert proj_list == ["2611-02_ProyekBagus", "2611-01_PetaNormal"]


def test_count_photos(tmp_path):
    proj_dir = tmp_path / "ProyekA"
    images_dir = proj_dir / "images"
    images_dir.mkdir(parents=True)

    (images_dir / "DJI_0001.JPG").write_text("fake")
    (images_dir / "DJI_0002.png").write_text("fake")
    (images_dir / "DJI_0003.tif").write_text("fake")
    (images_dir / "info.txt").write_text("bukan foto")

    assert count_photos(str(proj_dir)) == 3
    assert count_photos(str(tmp_path / "FolderKosong")) == 0


# =============================================================================
# 4. TEST LOGVIEW WIDGET
# =============================================================================

def test_log_view_strips_ansi_and_filters(qapp):
    log_widget = LogView()
    log_widget.clear()

    # Tambahkan baris dengan kode warna ANSI
    ansi_line = "\x1b[32m[INFO]\x1b[0m Memulai proses foto..."
    warn_line = "\x1b[33m[WARN]\x1b[0m Resolusi foto bervariasi"
    err_line = "\x1b[31m[ERROR]\x1b[0m CUDA Out of Memory"

    log_widget.append_log_line(ansi_line)
    log_widget.append_log_line(warn_line)
    log_widget.append_log_line(err_line)

    assert len(log_widget._raw_entries) == 3
    # Kode ANSI harus terhapus dari teks
    assert "\x1b[" not in log_widget._raw_entries[0]["text"]
    assert log_widget._raw_entries[0]["level"] == "INFO"
    assert log_widget._raw_entries[1]["level"] == "WARN"
    assert log_widget._raw_entries[2]["level"] == "ERROR"

    # Filter Mode: Error Only
    log_widget._on_filter_changed(2)  # 2: error
    text = log_widget.text_edit.toPlainText()
    assert "CUDA Out of Memory" in text
    assert "Memulai proses foto" not in text

    # Filter Mode: Semua
    log_widget._on_filter_changed(0)
    all_text = log_widget.text_edit.toPlainText()
    assert "Memulai proses foto" in all_text
    assert "CUDA Out of Memory" in all_text


def test_log_view_debug_level_filtered_copy_feedback_and_toggle_style(qapp):
    """Baris DEBUG Matches: FAILED masuk INFO, Salin ikuti filter & beri feedback hijau, Ciutkan konsisten."""
    log_widget = LogView()
    log_widget.clear()

    log_widget.append_log_line(
        "2026-12-06 23:41:37,507 DEBUG: Matching DJI_001.JPG and DJI_002.JPG. Matches: FAILED"
    )
    log_widget.append_log_line("[WARN] Foto tanpa GPS ditemukan")
    log_widget.append_log_line("[ERROR] PermissionError: [Errno 13] Permission denied")

    assert log_widget._raw_entries[0]["level"] == "INFO"
    assert log_widget._raw_entries[1]["level"] == "WARN"
    assert log_widget._raw_entries[2]["level"] == "ERROR"

    # Salin pada tab Error hanya menyalin baris Error, bukan INFO/WARN
    log_widget._on_filter_changed(2)
    log_widget.copy_log_to_clipboard()
    copied = qapp.clipboard().text()
    assert "PermissionError" in copied
    assert "Matches: FAILED" not in copied
    assert "Foto tanpa GPS" not in copied

    # Feedback tombol Salin berubah hijau ('Tersalin') dan bisa reset kembali ke 'Salin'
    assert log_widget.btn_copy.text() == "Tersalin"
    assert "#3DD68C" in log_widget.btn_copy.styleSheet()
    log_widget._reset_copy_button()
    assert log_widget.btn_copy.text() == "Salin"

    # Tombol Ciutkan memakai gaya border konsisten dengan Simpan & Salin
    assert log_widget.btn_toggle.styleSheet() == log_widget.btn_save.styleSheet()
    assert "border: 1px solid" in log_widget.btn_toggle.styleSheet()


# =============================================================================
# 5. TEST PROCESS PAGE STATE MACHINE & MONOTONIC PROGRESS
# =============================================================================

def test_process_page_state_transitions(qapp, tmp_path):
    page = ProcessPage(is_demo_mode=True)
    page.workspace_dir = str(tmp_path)

    # 1. Kondisi awal: Siap
    assert page.current_state == "ready"
    assert page.status_pill.text() == "Siap"

    # 2. Transisi ke Berjalan
    page.set_page_state("running")
    assert page.current_state == "running"
    assert page.status_pill.text() == "Sedang berjalan"
    assert not page.combo_project.isEnabled()  # Kontrol konfigurasi ODM dinonaktifkan
    assert page.toggle_shutdown["toggle"].isEnabled()  # Auto-shutdown tetap bisa diubah saat berjalan

    # 3. Progres Monotonik: tidak boleh turun
    page.max_progress = 0.0
    page._on_progress_received(0.35, "Feature Matching")
    assert page.current_progress == 0.35

    # Coba kirim progres lebih rendah (misal 0.20)
    page._on_progress_received(0.20, "Regresi palsu")
    assert page.current_progress == 0.35  # Tetap 0.35, tidak turun

    # Naik ke 0.50
    page._on_progress_received(0.50, "Structure from Motion")
    assert page.current_progress == 0.50

    # 4. Transisi ke Selesai (exit code 0)
    page._on_process_finished(0)
    assert page.current_state == "success"
    assert page.status_pill.text() == "Selesai"
    assert page.combo_project.isEnabled()  # Kontrol kembali aktif

    # 5. Transisi ke Gagal (exit code 1)
    page.last_error_line = "Fatal segmentation fault"
    page._on_process_finished(1)
    assert page.current_state == "failed"
    assert page.status_pill.text() == "Gagal"
    assert "Fatal segmentation fault" in page.lbl_error_message.text()

    # 6. Transisi ke Dihentikan
    page.user_stopped = True
    page._on_process_finished(-9)
    assert page.current_state == "stopped"
    assert page.status_pill.text() == "Dihentikan"


# =============================================================================
# 6. TEST AUTO-SHUTDOWN TRIGGER & CANCEL (MOCKED)
# =============================================================================

def test_auto_shutdown_trigger_and_cancel(qapp, tmp_path):
    page = ProcessPage(is_demo_mode=True)
    page.workspace_dir = str(tmp_path)

    with patch("ui.pages.process_page.trigger_system_shutdown") as mock_trigger, \
         patch("ui.pages.process_page.cancel_system_shutdown") as mock_cancel:

        # Aktifkan toggle shutdown
        page.toggle_shutdown["toggle"].setChecked(True)

        # Proses selesai dengan sukses (exit code 0)
        page.set_page_state("running")
        page._on_process_finished(0)

        # Harus memicu trigger_system_shutdown (60s)
        assert mock_trigger.called
        assert not page.shutdown_banner.isHidden()

        # Batalkan shutdown
        page.shutdown_banner.cancel_shutdown()
        assert mock_cancel.called
        assert page.shutdown_banner.isHidden()


def test_main_window_close_event_prompt(qapp):
    win = MainWindow(is_demo_mode=True)
    win.page_process.set_page_state("running")

    # Mock QMessageBox.question agar memilih No (Batal keluar)
    with patch("PySide6.QtWidgets.QMessageBox.question", return_value=QMessageBox.No):
        fake_event = MagicMock()
        win.closeEvent(fake_event)
        assert fake_event.ignore.called
        assert not fake_event.accept.called

    # Mock QMessageBox.question agar memilih Yes (Hentikan dan keluar)
    with patch("PySide6.QtWidgets.QMessageBox.question", return_value=QMessageBox.Yes), \
         patch.object(win.page_process.runner, "stop") as mock_stop:
        fake_event = MagicMock()
        win.closeEvent(fake_event)
        assert mock_stop.called
        assert fake_event.accept.called
