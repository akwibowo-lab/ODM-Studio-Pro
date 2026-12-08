"""Tes Qt offscreen untuk ReportPreviewDialog dan tombol pemicu laporan di UI."""

import json
import os
import sys
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ui.pages.credits_page import CreditsPage
from ui.pages.process_page import ProcessPage
from ui.report_dialog import ReportPreviewDialog
from ui.widgets import LogView


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_report_preview_dialog_sanitizes_and_switches_type(qapp, monkeypatch):
    monkeypatch.setenv("USERNAME", "tester_qt")
    dlg = ReportPreviewDialog(
        default_report_type="bug",
        log_lines=[r"[ERROR] Cannot open C:\Users\tester_qt\2612-08_Rahasia\img.jpg"],
        benchmark_data={"preset": "High", "photo_count": 45, "duration_sec": 120.0, "exit_code": 1},
        project_names=["2612-08_Rahasia"],
        extra_tokens=[r"C:\Users\tester_qt"],
        endpoint_url="https://relay.example.com/v1/report",
    )

    preview_text = dlg.preview_edit.toPlainText()
    assert "tester_qt" not in preview_text
    assert "2612-08_Rahasia" not in preview_text
    parsed = json.loads(preview_text)
    assert parsed["report_type"] == "bug"

    # Ubah ke Benchmark Kinerja
    dlg.type_segmented.set_current_index(1)
    parsed_bench = json.loads(dlg.preview_edit.toPlainText())
    assert parsed_bench["report_type"] == "benchmark"

    # Tambah catatan dengan nama proyek -> ikut tersanitasi di preview
    dlg.note_input.setPlainText("Benchmark 2612-08_Rahasia lambat")
    parsed_note = json.loads(dlg.preview_edit.toPlainText())
    assert "2612-08_Rahasia" not in parsed_note["user_note"]
    assert "<PROJECT>" in parsed_note["user_note"]
    dlg.close()


def test_report_preview_dialog_send_async_success(qapp):
    dlg = ReportPreviewDialog(
        default_report_type="benchmark",
        endpoint_url="https://relay.example.com/v1/report",
    )

    with patch("ui.report_dialog.send_report", return_value={"ok": True, "status_code": 202, "response": "ok"}):
        dlg.send_current_report()
        # Tunggu sinyal selesai dari worker thread
        for _ in range(50):
            qapp.processEvents()
            if not dlg._is_sending:
                break
            import time
            time.sleep(0.02)

    assert not dlg._is_sending
    assert "202" in dlg.lbl_status.text()
    assert dlg.btn_send.isEnabled()
    dlg.close()


def test_log_view_get_raw_lines_and_page_buttons_exist(qapp):
    lv = LogView()
    lv.append_log_line("[INFO] Uji log baris satu")
    raw = lv.get_raw_lines()
    assert len(raw) == 1
    assert "Uji log baris satu" in raw[0]

    credits = CreditsPage()
    credits.resize(1032, 800)
    credits.show()
    qapp.processEvents()
    assert credits.btn_send_report.text() == "Kirim Laporan Bug / Benchmark"
    assert credits.odm_card.geometry().right() <= credits.width()
    assert credits.btn_open_docs.geometry().right() <= credits.odm_card.width()

    process = ProcessPage(is_demo_mode=True)
    assert process.btn_report_succ.text() == "Kirim Benchmark"
    assert process.btn_report_fail.text() == "Kirim Laporan Bug"
    process.close()
    credits.close()
