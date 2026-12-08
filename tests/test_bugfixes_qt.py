"""Tes regresi Qt untuk temuan audit B4, B5, B6, B9. Semua subprocess di-mock."""

import os
import time
import zipfile
from unittest.mock import patch

import pytest
from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication, QMessageBox

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from projects import convert_superoverlay_kmz_to_google_earth
from ui.pages.process_page import ProcessPage


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _make_superoverlay_kmz(path):
    img = QImage(16, 16, QImage.Format_ARGB32)
    img.fill(QColor(40, 120, 200, 255))
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    kml = (
        "<kml><Document><Region><LatLonAltBox><north>1.06</north><south>1.05</south>"
        "<east>104.23</east><west>104.22</west></LatLonAltBox></Region></Document></kml>"
    )
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("0/0/0.kml", kml)
        z.writestr("0/0/0.png", bytes(ba))


def _wait_until(qapp, cond, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        qapp.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


# B5: nama proyek dengan karakter XML
def test_kmz_label_is_xml_escaped(qapp, tmp_path):
    ortho = tmp_path / "odm_orthophoto"
    ortho.mkdir()
    raw = ortho / "odm_orthophoto.kmz"
    _make_superoverlay_kmz(raw)

    created = convert_superoverlay_kmz_to_google_earth(str(raw), "Kebun A&B <Blok 1>")
    assert created
    with zipfile.ZipFile(created[0]) as z:
        doc = z.read("doc.kml").decode("utf-8")
    assert "Kebun A&amp;B &lt;Blok 1&gt;" in doc

    import xml.dom.minidom
    xml.dom.minidom.parseString(doc)  # harus XML valid


# B4: Hentikan tidak boleh memproses selesai dua kali
def test_stop_emits_finish_once_when_runner_active(qapp):
    page = ProcessPage(is_demo_mode=True)
    page.runner._is_running = True
    emitted = []
    page.signals.sig_finished.disconnect()
    page.signals.sig_finished.connect(emitted.append)

    with patch("PySide6.QtWidgets.QMessageBox.question", return_value=QMessageBox.Yes), \
         patch.object(page.runner, "stop"):
        page.request_stop_process()
        _wait_until(qapp, lambda: False, timeout=0.3)

    # Runner aktif: hanya thread runner yang boleh memanggil on_finish
    assert emitted == []


def test_stop_emits_finish_when_no_runner(qapp):
    page = ProcessPage(is_demo_mode=True)
    emitted = []
    page.signals.sig_finished.disconnect()
    page.signals.sig_finished.connect(emitted.append)

    with patch("PySide6.QtWidgets.QMessageBox.question", return_value=QMessageBox.Yes), \
         patch.object(page.runner, "stop"):
        page.request_stop_process()
        assert _wait_until(qapp, lambda: emitted == [-9])


# B6: konversi KMZ di thread kerja, auto-shutdown setelah KMZ siap
def test_kmz_conversion_runs_off_ui_thread_then_shutdown(qapp, tmp_path):
    page = ProcessPage(is_demo_mode=True)
    page.workspace_dir = str(tmp_path)
    proj = "2611-06_Uji"
    ortho = tmp_path / proj / "odm_orthophoto"
    ortho.mkdir(parents=True)
    _make_superoverlay_kmz(ortho / "odm_orthophoto.kmz")
    page.combo_project.clear()
    page.combo_project.addItem(proj, userData=proj)
    page.toggle_shutdown["toggle"].setChecked(True)

    with patch("ui.pages.process_page.trigger_system_shutdown") as mock_trigger:
        page.set_page_state("running")
        page._on_process_finished(0)
        assert page.current_state == "success"
        assert not page.btn_open_kmz.isEnabled()  # masih menunggu konversi
        assert _wait_until(qapp, lambda: mock_trigger.called)

    assert (ortho / "odm_orthophoto_google_earth.kmz").is_file()
    assert page.btn_open_kmz.isEnabled()


# B9: log lengkap ke folder proyek
def test_full_log_written_to_project_folder(qapp, tmp_path):
    page = ProcessPage(is_demo_mode=True)
    page.is_demo_mode = False  # aktifkan penulisan log tanpa menjalankan Docker
    page.workspace_dir = str(tmp_path)
    (tmp_path / "P1").mkdir()

    page._open_run_log("P1")
    for i in range(6000):
        page._on_log_received(f"baris {i}")
    page._close_run_log()

    logs = list((tmp_path / "P1").glob("odm_studio_log_*.txt"))
    assert len(logs) == 1
    content = logs[0].read_text(encoding="utf-8").splitlines()
    assert content[0] == "baris 0"
    assert content[-1] == "baris 5999"
