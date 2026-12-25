"""
Pengujian offscreen PySide6 untuk fitur Batch Queue Processing di ProcessPage,
ProjectsPage, dan MainWindow. Semua pemanggilan Docker, subprocess, dan shutdown di-mock.
"""

import os
from unittest.mock import patch
import pytest
from PySide6.QtWidgets import QApplication

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from batch_queue import STATUS_FAILED, STATUS_SKIPPED, STATUS_SUCCESS
import config
from photo_validator import ValidationIssue, ValidationReport
from ui.main_window import MainWindow
from ui.pages.process_page import ProcessPage


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_process_page_batch_queue_runs_sequentially_and_triggers_shutdown_at_end(
    qapp, tmp_path, monkeypatch
):
    """Antrean 2 proyek dijalankan berurutan; auto-shutdown hanya dipicu setelah semua tuntas."""
    monkeypatch.setattr(config, "CONFIG_FILE", str(tmp_path / "config.json"))
    ws = tmp_path / "workspace"
    (ws / "2601-10_BlokA" / "images").mkdir(parents=True)
    (ws / "2601-11_BlokB" / "images").mkdir(parents=True)
    config.save_config({"workspace_dir": str(ws)})

    page = ProcessPage(is_demo_mode=True)
    page.set_workspace(str(ws))
    page.toggle_shutdown["toggle"].setChecked(True)

    assert page.add_project_to_queue("2601-10_BlokA") is not None
    assert page.add_project_to_queue("2601-11_BlokB") is not None
    assert len(page.batch_queue.items) == 2

    notified = []
    page.run_finished.connect(lambda st, title, msg: notified.append((st, title, msg)))

    with patch("ui.pages.process_page.trigger_system_shutdown") as mock_shutdown:
        page.start_batch_queue()
        assert page.batch_queue.is_active is True
        assert page._active_project_name == "2601-10_BlokA"
        assert "Antrean 1/2" in page.lbl_header_sub.text()

        # Selesaikan proyek 1 -> belum boleh shutdown, langsung lanjut proyek 2
        page._on_process_finished(0)
        mock_shutdown.assert_not_called()
        assert page.batch_queue.is_active is True
        assert page._active_project_name == "2601-11_BlokB"
        assert "Antrean 2/2" in page.lbl_header_sub.text()

        # Selesaikan proyek 2 -> seluruh batch selesai, shutdown baru dipicu sekali
        page._on_process_finished(0)
        assert page.batch_queue.is_active is False
        assert page.current_state == "success"
        assert page.batch_queue.summary()[STATUS_SUCCESS] == 2
        mock_shutdown.assert_called_once_with(60)
        assert len(notified) == 1
        assert notified[0][0] == "success"

    page.close()


def test_process_page_batch_queue_continues_on_failure_and_skip(qapp, tmp_path, monkeypatch):
    """Bila proyek 1 gagal validasi foto dan proyek 2 gagal ODM, proyek 3 tetap dijalankan."""
    monkeypatch.setattr(config, "CONFIG_FILE", str(tmp_path / "config.json"))
    ws = tmp_path / "workspace"
    for name in ("P1_Invalid", "P2_Fail", "P3_Ok"):
        (ws / name / "images").mkdir(parents=True)
    config.save_config({"workspace_dir": str(ws)})
    monkeypatch.setattr(ProcessPage, "run_system_checks_async", lambda self: None)

    page = ProcessPage(is_demo_mode=False)
    page.set_workspace(str(ws))
    page.system_ready_to_run = True

    page.add_project_to_queue("P1_Invalid")
    page.add_project_to_queue("P2_Fail")
    page.add_project_to_queue("P3_Ok")

    started_projects = []

    def fake_start(cmd_list, on_line, on_progress, on_finish):
        started_projects.append(page._active_project_name)

    with patch.object(page.runner, "start", side_effect=fake_start):
        # Mulai item 1 (validasi dipicu manual lewat _on_validation_done agar deterministik)
        first = page.batch_queue.start()
        assert first is not None
        page._batch_validating_item_id = first.item_id
        page._active_project_name = first.project_name

        # P1 error validasi -> dilewati otomatis, lanjut ke P2
        bad_report = ValidationReport(
            photo_count=1,
            with_gps=0,
            issues=[ValidationIssue("error", "Minimal 5 foto diperlukan.")],
        )
        with patch("ui.pages.process_page.threading.Thread"):
            page._on_validation_done("P1_Invalid", bad_report)

        assert page.batch_queue.items[0].status == STATUS_SKIPPED
        assert page._active_project_name == "P2_Fail"

        # P2 valid -> mulai runner lalu selesai dengan exit_code=1
        clean_report = ValidationReport(photo_count=20, with_gps=20, issues=[])
        page._on_validation_done("P2_Fail", clean_report)
        assert started_projects == ["P2_Fail"]

        with patch("ui.pages.process_page.threading.Thread"):
            page._on_process_finished(1)

        assert page.batch_queue.items[1].status == STATUS_FAILED
        assert page._active_project_name == "P3_Ok"

        # P3 valid -> mulai runner lalu sukses
        page._on_validation_done("P3_Ok", clean_report)
        assert started_projects == ["P2_Fail", "P3_Ok"]
        page._on_process_finished(0)

        assert page.batch_queue.is_active is False
        assert page.batch_queue.items[2].status == STATUS_SUCCESS
        assert page.current_state == "success"

    page.close()


def test_projects_page_add_to_queue_wired_in_main_window(qapp, tmp_path, monkeypatch):
    """Tombol 'Tambah ke Antrean' di ProjectsPage menambahkan proyek ke antrean dan membuka Proses ODM."""
    monkeypatch.setattr(config, "CONFIG_FILE", str(tmp_path / "config.json"))
    ws = tmp_path / "workspace"
    (ws / "2601-15_SurveyUtara" / "images").mkdir(parents=True)
    config.save_config({"workspace_dir": str(ws)})

    win = MainWindow(is_demo_mode=True)
    win.page_projects.set_workspace(str(ws))
    win.page_projects.select_project("2601-15_SurveyUtara")
    win.page_projects.add_selected_to_queue()

    assert win.stack.currentIndex() == 1
    assert any(
        item.project_name == "2601-15_SurveyUtara"
        for item in win.page_process.batch_queue.items
    )
    win.close()


def test_batch_queue_syncs_new_project_into_dropdown_and_running_label(qapp, tmp_path, monkeypatch):
    """Folder baru yang masuk antrean otomatis masuk dropdown dan tampil di kartu progres aktif."""
    monkeypatch.setattr(config, "CONFIG_FILE", str(tmp_path / "config.json"))
    ws = tmp_path / "workspace"
    (ws / "2611-06_ProyekLama" / "images").mkdir(parents=True)
    config.save_config({"workspace_dir": str(ws)})

    with patch("ui.pages.process_page.ProcessPage.run_system_checks_async"):
        page = ProcessPage(is_demo_mode=False)
        page.system_ready_to_run = True

        # Folder baru dibuat setelah ProcessPage terbuka (seperti dari Windows Explorer)
        (ws / "2612-06_ProyekBaru" / "images").mkdir(parents=True)
        page.add_project_to_queue("2612-06_ProyekBaru")

        clean_report = ValidationReport(photo_count=20, with_gps=20, issues=[])
        with patch.object(page.runner, "start"), patch(
            "ui.pages.process_page.SystemMonitorWorker.start"
        ), patch("ui.pages.process_page.threading.Thread"):
            page.start_batch_queue()
            assert page.combo_project.currentData() == "2612-06_ProyekBaru"

            page._on_validation_done("2612-06_ProyekBaru", clean_report)
            assert "2612-06_ProyekBaru" in page.lbl_running_project.text()
            assert page.get_running_project_name() == "2612-06_ProyekBaru"

            page.cleanup_for_exit()
            assert not page.elapsed_timer.isActive()

        page.close()


def test_batch_queue_open_analysis_targets_last_succeeded_project(
    qapp, tmp_path, monkeypatch
):
    """Setelah batch sukses sebagian lalu item terakhir gagal, Analisis Hasil membuka proyek terakhir yang sukses."""
    monkeypatch.setattr(config, "CONFIG_FILE", str(tmp_path / "config.json"))
    ws = tmp_path / "workspace"
    (ws / "2601-10_BlokOk" / "images").mkdir(parents=True)
    (ws / "2601-11_BlokFail" / "images").mkdir(parents=True)
    config.save_config({"workspace_dir": str(ws)})

    page = ProcessPage(is_demo_mode=True)
    page.set_workspace(str(ws))

    assert page.add_project_to_queue("2601-10_BlokOk") is not None
    assert page.add_project_to_queue("2601-11_BlokFail") is not None

    emitted = []
    page.open_analysis_requested.connect(emitted.append)

    with patch("ui.pages.process_page.SystemMonitorWorker.start"):
        page.start_batch_queue()
        assert page._active_project_name == "2601-10_BlokOk"

        # Proyek 1 sukses -> lanjut ke proyek 2
        page._on_process_finished(0)
        assert page.batch_queue.items[0].status == STATUS_SUCCESS
        assert page._active_project_name == "2601-11_BlokFail"

        # Proyek 2 gagal -> batch tetap masuk status sukses (1 berhasil, 1 gagal)
        page._on_process_finished(1)
        assert page.batch_queue.is_active is False
        assert page.batch_queue.items[1].status == STATUS_FAILED
        assert page.current_state == "success"

        page.btn_open_analysis.click()
        assert emitted == ["2601-10_BlokOk"]

    page.close()

