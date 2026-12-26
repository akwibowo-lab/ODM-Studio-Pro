"""
Pengujian offscreen untuk halaman Analisis Hasil (ui/pages/analysis_page.py),
integrasi MainWindow, tombol sukses ProcessPage, mutual exclusion,
validasi parameter skrip, fallback image, cache cek.py, dan mode demo.
Seluruh panggilan Docker, subprocess, dan os.startfile dipatch penuh.
"""

import importlib.util
import io
import json
import os
import subprocess
import threading
import time

import pytest
from PySide6.QtCore import QEventLoop, QPoint, QPointF, Qt, QTimer
from PySide6.QtGui import QCloseEvent, QColor, QWheelEvent
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QMessageBox,
    QSpinBox,
    QStyle,
    QStyleOptionButton,
)

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import config
import odm_engine
import postproc
from ui.icons import get_svg_pixmap
from ui.theme import THEMES, build_qss
from ui.widgets import CheckBox, NoWheelComboBox, NoWheelSpinBox
from ui.main_window import (
    MainWindow,
    PAGE_ANALYSIS,
    PAGE_COLAB,
    PAGE_CREDITS,
    PAGE_PROCESS,
    PAGE_PROJECTS,
    PAGE_SETTINGS,
    PAGE_WEBODM,
)
from ui.pages.analysis_page import (
    AnalysisPage,
    DGN95_NOTE,
    GEOID_GCP_WARNING,
    GEOID_INTERNET_NOTE,
    MISSING_DTM_HINT,
    clear_capability_cache,
)
from ui.pages.process_page import ProcessPage


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


@pytest.fixture(autouse=True)
def _isolate_env(tmp_path, monkeypatch):
    """Mengisolasi config.json, cache cek.py, dan memblokir subprocess/os.startfile nyata."""
    clear_capability_cache()
    monkeypatch.setattr(config, "CONFIG_FILE", str(tmp_path / "config.json"))

    def _forbid_subprocess(*args, **kwargs):
        raise AssertionError(f"subprocess tidak boleh dipanggil langsung: {args}")

    monkeypatch.setattr(subprocess, "run", _forbid_subprocess)
    monkeypatch.setattr(subprocess, "Popen", _forbid_subprocess)
    if hasattr(os, "startfile"):
        monkeypatch.setattr(
            os,
            "startfile",
            lambda *a, **kw: (_ for _ in ()).throw(
                AssertionError("os.startfile tidak boleh dipanggil langsung")
            ),
        )
    yield
    clear_capability_cache()


def _load_postproc_script(filename: str):
    """Memuat modul dari postproc_scripts/<filename> tanpa bentrok dengan modul host."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(root, "postproc_scripts", filename)
    mod_name = f"_test_postproc_{os.path.splitext(filename)[0]}"
    spec = importlib.util.spec_from_file_location(mod_name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _wait_until(predicate, timeout_ms: int = 3000):
    """Memproses event Qt hingga predicate() bernilai True atau timeout."""
    deadline = time.monotonic() + (timeout_ms / 1000.0)
    app = QApplication.instance()
    while time.monotonic() < deadline:
        if app is not None:
            app.processEvents(QEventLoop.AllEvents, 20)
        if predicate():
            return True
        time.sleep(0.01)
    if app is not None:
        app.processEvents()
    return bool(predicate())


def _make_finished_project(
    workspace,
    name: str,
    *,
    with_ortho: bool = True,
    with_dsm: bool = True,
    with_dtm: bool = True,
    with_pointcloud: bool = True,
    with_report: bool = True,
    with_stats: bool = True,
    ada_gcp: bool = False,
    coords_zone: str = "WGS84 UTM 49S",
    coords_xy: str = "430000 9140000",
):
    proj = workspace / name
    proj.mkdir(parents=True, exist_ok=True)
    if with_ortho:
        p = proj / "odm_orthophoto" / "odm_orthophoto.tif"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"TIF" * 10)
    if with_dsm:
        p = proj / "odm_dem" / "dsm.tif"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"DSM" * 10)
    if with_dtm:
        p = proj / "odm_dem" / "dtm.tif"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"DTM" * 10)
    if with_pointcloud:
        p = proj / "odm_georeferencing" / "odm_georeferenced_model.laz"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"LAZ" * 10)
    if coords_zone and coords_xy:
        p = proj / "odm_georeferencing" / "coords.txt"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f"{coords_zone}\n{coords_xy}\n", encoding="utf-8")
    if with_report:
        p = proj / "odm_report" / "report.pdf"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"%PDF-1.4\n")
    if with_stats:
        p = proj / "odm_report" / "stats.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        stats = {
            "processing_statistics": {"area": 25000.0, "date": "2026-11-06"},
            "reconstruction_statistics": {
                "reconstructed_shots_count": 98,
                "initial_shots_count": 100,
                "reprojection_error_pixels": 0.45,
                "has_gcp": ada_gcp,
            },
            "odm_processing_statistics": {"average_gsd": 2.35},
            "gps_errors": {"average_error": 1.12},
        }
        if ada_gcp:
            stats["gcp_errors"] = {"average_error": 0.032}
        p.write_text(json.dumps(stats), encoding="utf-8")
    return proj


class _FakeCheckProc:
    def __init__(self, lines, returncode: int = 0):
        self.stdout = io.StringIO("\n".join(lines) + ("\n" if lines else ""))
        self.terminated = False
        self._returncode = returncode

    def wait(self):
        return self._returncode

    def terminate(self):
        self.terminated = True


def _patch_odm_checks(
    monkeypatch,
    *,
    docker_running: bool = True,
    has_nvidia: bool = True,
    installed_images=None,
    cek_payload=None,
):
    if installed_images is None:
        installed_images = {odm_engine.ODM_IMAGE_GPU}
    if cek_payload is None:
        cek_payload = {
            "gdal": "3.8.4",
            "numpy": "1.26.4",
            "pyproj": "3.6.1",
            "pdal": "2.6.0",
        }

    cek_calls = []

    monkeypatch.setattr(
        odm_engine,
        "check_docker_status",
        lambda: {"installed": True, "running": docker_running},
    )
    monkeypatch.setattr(
        odm_engine,
        "check_gpu_info",
        lambda: {"has_nvidia": has_nvidia, "name": "RTX 4060" if has_nvidia else "CPU"},
    )
    monkeypatch.setattr(
        odm_engine,
        "check_odm_image",
        lambda img: img in installed_images,
    )

    def _fake_popen(cmd, **kwargs):
        cek_calls.append(cmd)
        line = postproc.CHECK_OUTPUT_PREFIX + json.dumps(cek_payload)
        return _FakeCheckProc([line])

    monkeypatch.setattr(subprocess, "Popen", _fake_popen)
    return cek_calls


# =============================================================================
# 1. VALIDASI PARAMETER TIAP FORM TERHADAP SKRIP ASLI
# =============================================================================


def test_params_match_all_three_scripts(qapp, tmp_path):
    ws = tmp_path / "ws"
    _make_finished_project(ws, "2611-06_SiteA")

    page = AnalysisPage()
    page.set_workspace(str(ws))

    # --- Koordinat ---
    page.tool_segmented.set_current_index(0)
    page.geoid_koordinat.setChecked(True)
    tool, script, params = page.build_current_params()
    assert tool == "koordinat"
    assert script == "koordinat.py"
    mod_koord = _load_postproc_script("koordinat.py")
    proyek, berkas, epsg, geoid = mod_koord.validasi_params(
        {"proyek": "/datasets/2611-06_SiteA", **params}
    )
    assert proyek == "/datasets/2611-06_SiteA"
    assert set(berkas) == {"ortho", "dsm", "dtm", "pointcloud"}
    assert epsg == 23835
    assert geoid is True

    # --- Kontur ---
    page.tool_segmented.set_current_index(1)
    page.combo_interval.setCurrentText("0,25")
    page.spin_index_every.setValue(10)
    page.smooth_segmented.set_current_index(2)  # Kuat
    page.cb_kontur_geojson.setChecked(True)
    page.geoid_kontur.setChecked(True)
    tool, script, params = page.build_current_params()
    assert tool == "kontur"
    assert script == "kontur.py"
    assert params["epsg"] is None  # default "Sama dengan proyek"
    assert params["interval"] == pytest.approx(0.25)
    assert params["indeks_tiap"] == 10
    assert params["penghalusan"] == "kuat"
    assert set(params["format"]) == {"dxf", "shp", "geojson"}
    mod_kontur = _load_postproc_script("kontur.py")
    cfg = mod_kontur.validasi_params({"proyek": "/datasets/2611-06_SiteA", **params})
    assert cfg["sumber"] == "dtm"
    assert cfg["interval"] == pytest.approx(0.25)

    # --- Titik Tinggi ---
    page.tool_segmented.set_current_index(2)
    page.entry_spacing.setText("2,5")
    page.spin_decimals.setValue(3)
    page.crs_titik.select_epsg(32749)
    tool, script, params = page.build_current_params()
    assert tool == "titik_tinggi"
    assert script == "titik_tinggi.py"
    assert params["jarak"] == pytest.approx(2.5)
    assert params["desimal"] == 3
    assert params["epsg"] == 32749
    assert set(params["format"]) == {"dxf", "csv"}
    mod_titik = _load_postproc_script("titik_tinggi.py")
    parsed = mod_titik.validasi_params({"proyek": "/datasets/2611-06_SiteA", **params})
    assert parsed[1] == "dtm"
    assert parsed[4] == pytest.approx(2.5)
    assert parsed[5] == 3


# =============================================================================
# 2. DTM HILANG, VALIDASI EPSG, DESIMAL KOMA, VALIDASI INLINE, CATATAN
# =============================================================================


def test_missing_dtm_behavior_and_hint(qapp, tmp_path):
    ws = tmp_path / "ws"
    _make_finished_project(ws, "2611-06_NoDTM", with_dtm=False, with_pointcloud=False)

    page = AnalysisPage()
    page.set_workspace(str(ws))
    page.show()
    qapp.processEvents()

    assert page.pill_ortho.property("status") == "ok"
    assert page.pill_dsm.property("status") == "ok"
    assert page.pill_dtm.property("status") == "neutral"
    assert page.pill_pointcloud.property("status") == "neutral"
    assert not page.cb_koord_dtm.isEnabled()
    assert not page.cb_koord_dtm.isChecked()
    assert not page.cb_koord_pointcloud.isEnabled()

    # Kontur: DTM disabled, DSM dipilih, petunjuk terlihat
    page.tool_segmented.set_current_index(1)
    qapp.processEvents()
    assert not page.source_kontur.rb_dtm.isEnabled()
    assert page.source_kontur.rb_dsm.isChecked()
    assert page.source_kontur.lbl_missing_dtm.isVisible()
    assert page.source_kontur.lbl_missing_dtm.text() == MISSING_DTM_HINT
    _, _, params_kontur = page.build_current_params()
    assert params_kontur["sumber"] == "dsm"

    # Titik Tinggi: sama
    page.tool_segmented.set_current_index(2)
    qapp.processEvents()
    assert not page.source_titik.rb_dtm.isEnabled()
    assert page.source_titik.rb_dsm.isChecked()
    assert page.source_titik.lbl_missing_dtm.isVisible()
    _, _, params_titik = page.build_current_params()
    assert params_titik["sumber"] == "dsm"

    page.close()


def test_epsg_validation_comma_decimals_and_inline_errors(qapp, tmp_path, monkeypatch):
    ws = tmp_path / "ws"
    _make_finished_project(ws, "2611-06_Val")

    # Pastikan tidak pernah memunculkan dialog untuk galat validasi
    monkeypatch.setattr(
        QMessageBox,
        "warning",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("Jangan pakai dialog")),
    )
    monkeypatch.setattr(
        QMessageBox,
        "critical",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("Jangan pakai dialog")),
    )

    page = AnalysisPage()
    page.set_workspace(str(ws))
    page.show()
    qapp.processEvents()

    # Kolom EPSG kustom tersembunyi sampai 'EPSG lain...' dipilih
    assert not page.crs_koordinat.entry_epsg.isVisible()
    page.crs_koordinat.select_custom_epsg("99")
    qapp.processEvents()
    assert page.crs_koordinat.entry_epsg.isVisible()

    # EPSG tidak valid -> error inline, tidak mulai
    page.start_analysis()
    assert not page.is_busy()
    assert page.error_box.isVisible()
    assert "EPSG" in page.lbl_inline_error.text()

    # EPSG valid dengan awalan 'EPSG:' diterima
    page.crs_koordinat.entry_epsg.setText("EPSG:23835")
    _, _, params = page.build_current_params()
    assert params["epsg"] == 23835

    # Tidak ada berkas dicentang pada Koordinat -> error inline
    for cb in page.koord_file_checkboxes.values():
        cb.setChecked(False)
    page.start_analysis()
    assert not page.is_busy()
    assert page.error_box.isVisible()

    # Kontur: angka tidak valid & format kosong -> error inline
    page.tool_segmented.set_current_index(1)
    page.combo_interval.setCurrentText("-0,5")
    page.start_analysis()
    assert not page.is_busy()
    assert page.error_box.isVisible()

    page.combo_interval.setCurrentText("0,5")
    for cb in page.kontur_format_checkboxes.values():
        cb.setChecked(False)
    page.start_analysis()
    assert not page.is_busy()
    assert page.error_box.isVisible()

    # Titik Tinggi: angka buruk & format kosong -> error inline
    page.tool_segmented.set_current_index(2)
    page.entry_spacing.setText("bukan_angka")
    page.start_analysis()
    assert not page.is_busy()
    assert page.error_box.isVisible()

    page.entry_spacing.setText("3,5")
    page.cb_titik_dxf.setChecked(False)
    page.cb_titik_csv.setChecked(False)
    page.start_analysis()
    assert not page.is_busy()
    assert page.error_box.isVisible()

    page.close()


def test_crs_suggestion_project_change_vs_same_refresh(qapp, tmp_path):
    ws = tmp_path / "ws"
    # Proyek A: Yogyakarta (~110.37E, -7.77S) -> UTM 49S (32749), TM-3 49.1 (23835)
    _make_finished_project(
        ws, "2611-06_Yogya", coords_zone="WGS84 UTM 49S", coords_xy="430000 9140000"
    )
    # Proyek B: Jakarta (~106.82E, -6.18S) -> UTM 48S (32748), TM-3 48.2 (23834)
    _make_finished_project(
        ws, "2611-05_Jakarta", coords_zone="WGS84 UTM 48S", coords_xy="701000 9316000"
    )

    page = AnalysisPage()
    page.set_workspace(str(ws))

    # Proyek A terpilih pertama (sort descending): TM-3 di atas UTM, default target TM-3
    assert page.combo_project.currentData() == "2611-06_Yogya"
    assert "(disarankan)" in page.crs_koordinat.combo.itemText(0)
    assert page.crs_koordinat.combo.itemData(0) == 23835
    assert "(disarankan)" in page.crs_koordinat.combo.itemText(1)
    assert page.crs_koordinat.combo.itemData(1) == 32749
    assert page.crs_koordinat.combo.currentData() == 23835
    # Kontur punya "Sama dengan proyek" di indeks 0, TM-3 di indeks 1, UTM di indeks 2
    assert page.crs_kontur.combo.itemText(0) == "Sama dengan proyek"
    assert "(disarankan)" in page.crs_kontur.combo.itemText(1)
    assert page.crs_kontur.combo.itemData(1) == 23835
    assert "(disarankan)" in page.crs_kontur.combo.itemText(2)
    assert page.crs_kontur.combo.itemData(2) == 32749

    # Pengguna memilih zona lain secara manual lalu refresh proyek yang sama
    assert page.crs_koordinat.select_epsg(32750)
    page.refresh_projects()
    assert page.combo_project.currentData() == "2611-06_Yogya"
    assert page.crs_koordinat.combo.currentData() == 32750

    # Pindah ke Proyek B -> saran diperbarui (TM-3 sebelum UTM) dan pilihan mengikuti TM-3 baru
    page.select_project("2611-05_Jakarta")
    assert page.combo_project.currentData() == "2611-05_Jakarta"
    assert "(disarankan)" in page.crs_koordinat.combo.itemText(0)
    assert page.crs_koordinat.combo.itemData(0) == 23834
    assert "(disarankan)" in page.crs_koordinat.combo.itemText(1)
    assert page.crs_koordinat.combo.itemData(1) == 32748
    assert page.crs_koordinat.combo.currentData() == 23834


def test_notes_and_gcp_warning(qapp, tmp_path):
    ws = tmp_path / "ws"
    _make_finished_project(ws, "2611-06_WithGCP", ada_gcp=True)
    _make_finished_project(ws, "2611-05_NoGCP", ada_gcp=False)

    page = AnalysisPage()
    page.set_workspace(str(ws))
    page.show()
    qapp.processEvents()

    assert page.crs_koordinat.lbl_note.text() == DGN95_NOTE
    assert page.crs_koordinat.lbl_note.isVisible()

    # Geoid mati -> catatan internet & peringatan GCP tersembunyi
    assert not page.geoid_koordinat.lbl_internet_note.isVisible()
    assert not page.geoid_koordinat.lbl_gcp_warning.isVisible()

    # Geoid nyala pada proyek ber-GCP -> keduanya tampil
    page.geoid_koordinat.setChecked(True)
    qapp.processEvents()
    assert page.geoid_koordinat.lbl_internet_note.isVisible()
    assert page.geoid_koordinat.lbl_internet_note.text() == GEOID_INTERNET_NOTE
    assert page.geoid_koordinat.lbl_gcp_warning.isVisible()
    assert page.geoid_koordinat.lbl_gcp_warning.text() == GEOID_GCP_WARNING

    # Pindah ke proyek tanpa GCP -> peringatan GCP hilang, catatan internet tetap tampil
    page.select_project("2611-05_NoGCP")
    qapp.processEvents()
    assert page.geoid_koordinat.lbl_internet_note.isVisible()
    assert not page.geoid_koordinat.lbl_gcp_warning.isVisible()

    page.close()


def test_empty_state_and_right_card_and_output_list(qapp, tmp_path, monkeypatch):
    ws = tmp_path / "ws"
    # Buat proyek belum diproses & gagal saja
    (ws / "2611-01_Pending" / "images").mkdir(parents=True)
    (ws / "2611-02_Failed" / "opensfm").mkdir(parents=True)

    page = AnalysisPage()
    page.set_workspace(str(ws))
    page.show()
    qapp.processEvents()

    assert page.lbl_empty_projects.isVisible()
    assert not page.btn_run.isEnabled()
    assert not page.btn_open_report.isEnabled()
    assert page.btn_open_report.toolTip() != ""
    assert not page.btn_open_output_folder.isEnabled()

    # Tambah proyek selesai tanpa report.pdf dulu
    proj = _make_finished_project(ws, "2611-06_Done", with_report=False)
    page.refresh_projects()
    qapp.processEvents()

    assert not page.lbl_empty_projects.isVisible()
    assert page.btn_run.isEnabled()
    assert not page.btn_open_report.isEnabled()
    assert not page.btn_open_output_folder.isEnabled()
    assert len(page._quality_row_widgets) > 0

    # Buat report.pdf dan 15 berkas keluaran di odm_studio/koordinat
    pdf = proj / "odm_report" / "report.pdf"
    pdf.write_bytes(b"%PDF-1.4\n")
    out_dir = proj / "odm_studio" / "koordinat"
    out_dir.mkdir(parents=True)
    (out_dir / ".hidden.tmp").write_bytes(b"x")
    base_ts = time.time() - 100
    for i in range(15):
        f = out_dir / f"file_{i:02d}.tif"
        f.write_bytes(b"0" * (1024 * (i + 1)))
        os.utime(f, (base_ts + i, base_ts + i))

    page.refresh_projects()
    qapp.processEvents()

    assert page.btn_open_report.isEnabled()
    assert page.btn_open_output_folder.isEnabled()
    assert len(page._output_file_items) == 12
    assert page._output_file_items[0][0] == "file_14.tif"
    assert page._output_file_items[-1][0] == "file_03.tif"

    opened = []
    if hasattr(os, "startfile"):
        monkeypatch.setattr(os, "startfile", lambda p: opened.append(p))
    else:
        monkeypatch.setattr(subprocess, "Popen", lambda cmd: opened.append(cmd[-1]))

    page.open_quality_report()
    page.open_output_folder()
    assert os.path.abspath(str(pdf)) in opened
    assert os.path.abspath(str(proj / "odm_studio")) in opened

    page.close()


# =============================================================================
# 3. ALUR EKSEKUSI, STOP, FALLBACK IMAGE, IMAGE LAMA, CACHE CEK.PY
# =============================================================================


def test_run_success_failure_and_stop_flows(qapp, tmp_path, monkeypatch):
    ws = tmp_path / "ws"
    _make_finished_project(ws, "2611-06_Run")
    _patch_odm_checks(monkeypatch)

    page = AnalysisPage()
    page.set_workspace(str(ws))

    busy_events = []
    finished_events = []
    page.busy_changed.connect(busy_events.append)
    page.run_finished.connect(lambda s, t, m: finished_events.append((s, t, m)))

    started_calls = []

    def _fake_start(cmd_list, container_name=None, on_line=None, on_progress=None, on_finish=None):
        assert on_progress is None, "AnalysisPage harus memakai ODMProcessRunner tanpa on_progress"
        started_calls.append((cmd_list, on_line, on_finish))
        page.runner._is_running = True

    monkeypatch.setattr(page.runner, "start", _fake_start)
    monkeypatch.setattr(page.runner, "stop", lambda on_log=None: setattr(page.runner, "_is_running", False))

    # --- 1) Sukses ---
    page.start_analysis()
    assert _wait_until(lambda: len(started_calls) == 1)
    assert page.is_busy()
    assert page.current_state == "running"
    assert not page.combo_project.isEnabled()
    assert not page.btn_run.isEnabled()
    assert not page.btn_stop.isHidden()

    _, on_line, on_finish = started_calls[-1]
    on_line("[INFO] Mengonversi ortho...")
    page.runner._is_running = False
    on_finish(0)
    assert _wait_until(lambda: not page.is_busy())
    assert page.current_state == "success"
    assert page.status_pill.text() == "Selesai"
    assert busy_events[-2:] == [True, False]
    assert finished_events[-1][0] == "success"

    # --- 2) Gagal: tampilkan baris [ERROR] terakhir inline ---
    page.start_analysis()
    assert _wait_until(lambda: len(started_calls) == 2)
    _, on_line, on_finish = started_calls[-1]
    on_line("[ERROR] Kesalahan pertama")
    on_line("[INFO] Mencoba membersihkan...")
    on_line("[ERROR] Proyeksi tujuan gagal dibaca")
    page.runner._is_running = False
    on_finish(1)
    assert _wait_until(lambda: not page.is_busy())
    assert page.current_state == "failed"
    assert page.status_pill.text() == "Gagal"
    assert not page.error_box.isHidden()
    assert page.lbl_inline_error.text() == "[ERROR] Proyeksi tujuan gagal dibaca"
    assert finished_events[-1][0] == "failed"

    # --- 3) Hentikan saat berjalan -> Dihentikan (bukan Gagal) ---
    finished_before = len(finished_events)
    page.start_analysis()
    assert _wait_until(lambda: len(started_calls) == 3)
    _, _, on_finish = started_calls[-1]

    def _stop_and_emit(on_log=None):
        page.runner._is_running = False
        on_finish(143)

    monkeypatch.setattr(page.runner, "stop", _stop_and_emit)
    page.stop_analysis()
    assert _wait_until(lambda: not page.is_busy() and page.current_state == "stopped")
    assert page.status_pill.text() == "Dihentikan"
    assert len(finished_events) == finished_before


def test_stop_during_preflight_checks_prevents_job_start(qapp, tmp_path, monkeypatch):
    ws = tmp_path / "ws"
    _make_finished_project(ws, "2611-06_StopCheck")

    entered_check = threading.Event()
    release_check = threading.Event()

    def _slow_docker_check():
        entered_check.set()
        release_check.wait(timeout=3.0)
        return {"installed": True, "running": True}

    _patch_odm_checks(monkeypatch)
    monkeypatch.setattr(odm_engine, "check_docker_status", _slow_docker_check)

    page = AnalysisPage()
    page.set_workspace(str(ws))

    runner_started = []
    monkeypatch.setattr(
        page.runner, "start", lambda *a, **kw: runner_started.append(True)
    )

    page.start_analysis()
    assert entered_check.wait(timeout=2.0)
    assert page.is_busy()
    assert page.current_state == "running"

    # Hentikan selagi pengecekan belum selesai
    page.stop_analysis()
    release_check.set()
    assert _wait_until(lambda: not page.is_busy())
    qapp.processEvents()

    assert page.current_state == "stopped"
    assert page.status_pill.text() == "Dihentikan"
    assert runner_started == []


def test_preflight_docker_down_no_image_fallback_old_image_and_cache(
    qapp, tmp_path, monkeypatch
):
    ws = tmp_path / "ws"
    _make_finished_project(ws, "2611-06_Preflight")
    page = AnalysisPage()
    page.set_workspace(str(ws))

    started_cmds = []
    monkeypatch.setattr(
        page.runner,
        "start",
        lambda cmd_list, on_line=None, on_finish=None, **kw: (
            started_cmds.append(cmd_list),
            on_finish(0) if on_finish else None,
        ),
    )

    # 1) Docker belum berjalan
    _patch_odm_checks(monkeypatch, docker_running=False)
    page.start_analysis()
    assert _wait_until(lambda: not page.is_busy())
    assert page.current_state == "failed"
    assert "Docker" in page.lbl_inline_error.text()
    assert len(started_cmds) == 0

    # 2) Tidak ada image ODM terpasang
    _patch_odm_checks(monkeypatch, installed_images=set())
    page.start_analysis()
    assert _wait_until(lambda: not page.is_busy())
    assert page.current_state == "failed"
    assert "Image ODM" in page.lbl_inline_error.text()
    assert len(started_cmds) == 0

    # 3) Fallback dari GPU ke CPU saat image GPU tidak terpasang
    clear_capability_cache()
    config.set_force_cpu(False)
    cek_calls = _patch_odm_checks(
        monkeypatch,
        has_nvidia=True,
        installed_images={odm_engine.ODM_IMAGE_CPU},
    )
    page.start_analysis()
    assert _wait_until(lambda: not page.is_busy())
    assert page.current_state == "success"
    assert len(started_cmds) == 1
    assert odm_engine.ODM_IMAGE_CPU in started_cmds[-1]
    assert len(cek_calls) == 1

    # 4) Cache cek.py: eksekusi kedua pada image sama tidak menjalankan cek.py lagi
    page.start_analysis()
    assert _wait_until(lambda: not page.is_busy())
    assert page.current_state == "success"
    assert len(started_cmds) == 2
    assert len(cek_calls) == 1

    # 5) Image terlalu lama (pyproj None) -> pesan "Perbarui image ODM"
    clear_capability_cache()
    _patch_odm_checks(
        monkeypatch,
        installed_images={odm_engine.ODM_IMAGE_GPU},
        cek_payload={"gdal": "3.4.0", "numpy": "1.23.0", "pyproj": None, "pdal": None},
    )
    page.start_analysis()
    assert _wait_until(lambda: not page.is_busy())
    assert page.current_state == "failed"
    assert "Perbarui image ODM" in page.lbl_inline_error.text()
    assert len(started_cmds) == 2


# =============================================================================
# 4. MUTUAL EXCLUSION, CLOSE EVENT, DEMO MODE, NAVIGASI, & TOMBOL SUKSES
# =============================================================================


def test_mutual_exclusion_both_ways(qapp, tmp_path, monkeypatch):
    ws = tmp_path / "ws"
    _make_finished_project(ws, "2611-06_Mutex")
    _patch_odm_checks(monkeypatch)

    analysis_busy = {"value": False}
    odm_busy = {"value": False}

    process_page = ProcessPage(is_demo_mode=True)
    process_page.set_workspace(str(ws))
    process_page.set_other_busy_check(lambda: analysis_busy["value"])

    analysis_page = AnalysisPage()
    analysis_page.set_workspace(str(ws))
    analysis_page.set_other_busy_check(lambda: odm_busy["value"])

    # A) Analisis sedang sibuk -> ODM tunggal dan antrean batch ditolak
    analysis_busy["value"] = True
    process_page.request_start()
    assert process_page.current_state != "running"
    assert "Analisis Hasil" in process_page.lbl_start_warning.text()

    process_page.add_project_to_queue("2611-06_Mutex")
    process_page.start_batch_queue()
    assert not process_page.batch_queue.is_active
    assert "Analisis Hasil" in process_page.lbl_queue_summary.text()

    # B) ODM sedang berjalan -> Analisis Hasil ditolak inline
    analysis_busy["value"] = False
    odm_busy["value"] = True
    analysis_page.start_analysis()
    assert not analysis_page.is_busy()
    assert not analysis_page.error_box.isHidden()
    assert "ODM" in analysis_page.lbl_inline_error.text()


def test_close_event_while_analysis_busy(qapp, tmp_path, monkeypatch):
    _patch_odm_checks(monkeypatch)
    window = MainWindow(is_demo_mode=True)
    window.show()
    qapp.processEvents()

    # Simulasikan analisis sibuk
    window.page_analysis._busy = True
    stop_called = threading.Event()
    monkeypatch.setattr(
        window.page_analysis.runner, "stop", lambda on_log=None: stop_called.set()
    )

    # Pengguna pilih No -> tutup dibatalkan
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **kw: QMessageBox.No)
    ev_no = QCloseEvent()
    window.closeEvent(ev_no)
    assert not ev_no.isAccepted()
    assert not stop_called.is_set()

    # Pengguna pilih Yes -> runner dihentikan lewat thread non-daemon & tutup diterima
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **kw: QMessageBox.Yes)
    ev_yes = QCloseEvent()
    window.closeEvent(ev_yes)
    assert ev_yes.isAccepted()
    assert stop_called.wait(timeout=2.0)


def test_demo_mode_runs_simulation_without_external_access(qapp):
    page = AnalysisPage(is_demo_mode=True)
    page.show()
    qapp.processEvents()

    assert page.combo_project.currentData() == "2611-06_Uji"
    for pill in page.result_pills.values():
        assert pill.property("status") == "ok"
    assert len(page._quality_row_widgets) > 0

    finished = []
    page.run_finished.connect(lambda s, t, m: finished.append((s, t, m)))

    page.start_analysis()
    assert page.is_busy()
    assert page.current_state == "running"

    assert _wait_until(lambda: not page.is_busy(), timeout_ms=4000)
    assert page.current_state == "success"
    assert page.status_pill.text() == "Selesai"
    assert len(page._output_file_items) > 0
    assert page.btn_open_output_folder.isEnabled()
    assert finished and finished[-1][0] == "success"

    page.close()


def test_navigation_bring_to_front_success_button_and_layout(qapp, tmp_path, monkeypatch):
    ws = tmp_path / "ws"
    _make_finished_project(ws, "2611-06_NavProj")
    _patch_odm_checks(monkeypatch)
    config.save_config({"workspace_dir": str(ws)})

    window = MainWindow(is_demo_mode=False)
    window.resize(1100, 720)
    window.show()
    qapp.processEvents()

    # Urutan menu & ikon analisis valid
    assert [label for label, _ in window.nav_specs] == [
        "Proyek",
        "Proses ODM",
        "Analisis Hasil",
        "WebODM",
        "Pengaturan",
        "ODM Colab Studio",
        "Kredit && ODM",
    ]
    assert not get_svg_pixmap("analysis", "#5B9DFF", 20).isNull()
    assert (
        PAGE_PROJECTS,
        PAGE_PROCESS,
        PAGE_ANALYSIS,
        PAGE_WEBODM,
        PAGE_SETTINGS,
        PAGE_COLAB,
        PAGE_CREDITS,
    ) == (0, 1, 2, 3, 4, 5, 6)

    # _bring_to_front membuka halaman terakhir yang mengirim notifikasi
    window.page_analysis.run_finished.emit("success", "Selesai", "Kontur selesai")
    window.switch_page(PAGE_PROJECTS)
    window._bring_to_front()
    assert window.stack.currentIndex() == PAGE_ANALYSIS

    window.page_process.run_finished.emit("success", "Selesai", "ODM selesai")
    window.switch_page(PAGE_PROJECTS)
    window._bring_to_front()
    assert window.stack.currentIndex() == PAGE_PROCESS

    # Tombol 'Analisis Hasil' pada tampilan sukses ProcessPage memilih proyek & membuka Analisis
    window.page_process._last_finished_project = "2611-06_NavProj"
    window.page_process.set_page_state("success")
    qapp.processEvents()
    window.page_process.btn_open_analysis.click()
    qapp.processEvents()
    assert window.stack.currentIndex() == PAGE_ANALYSIS
    assert window.page_analysis.combo_project.currentData() == "2611-06_NavProj"

    # Pastikan tombol sukses ProcessPage: Analisis Hasil langsung di bawah Buka KMZ,
    # dan Kirim Benchmark pada baris penuh sendiri
    window.switch_page(PAGE_PROCESS)
    window.page_process.set_page_state("success")
    qapp.processEvents()
    btn_kmz = window.page_process.btn_open_kmz
    btn_ana = window.page_process.btn_open_analysis
    btn_bench = window.page_process.btn_report_succ
    assert btn_ana.y() >= btn_kmz.y() + btn_kmz.height()
    assert abs(btn_ana.width() - btn_kmz.width()) <= 2
    assert abs(btn_bench.width() - btn_kmz.width()) <= 2
    assert btn_bench.y() >= btn_ana.y() + btn_ana.height()

    window.switch_page(PAGE_ANALYSIS)
    qapp.processEvents()

    # Pastikan muat di 1100x720 dengan sidebar diciutkan tanpa clipping horizontal pada semua alat
    window.set_sidebar_collapsed(True)
    qapp.processEvents()
    assert window.sidebar_collapsed
    for tool_idx in range(3):
        window.page_analysis.tool_segmented.set_current_index(tool_idx)
        qapp.processEvents()
        viewport_w = window.page_analysis.scroll_area.viewport().width()
        content_w = window.page_analysis.scroll_content.width()
        content_min_w = window.page_analysis.scroll_content.minimumSizeHint().width()
        assert content_w <= viewport_w
        assert content_min_w <= viewport_w
        assert content_min_w <= 1024

    assert window.page_analysis.spin_index_every.buttonSymbols() == QSpinBox.NoButtons
    assert window.page_analysis.spin_decimals.buttonSymbols() == QSpinBox.NoButtons

    window.close()


def test_theme_qss_checkbox_radio_spinbox_styles():
    for name, theme in THEMES.items():
        qss = build_qss(theme)
        assert "QCheckBox::indicator" in qss, f"Tema {name} harus menata QCheckBox::indicator"
        assert "QRadioButton::indicator" in qss, f"Tema {name} harus menata QRadioButton::indicator"
        assert "QCheckBox::indicator:checked" in qss
        assert "QRadioButton::indicator:checked" in qss
        assert "QCheckBox::indicator:hover" in qss
        assert "QRadioButton::indicator:hover" in qss
        assert "QCheckBox::indicator:disabled" in qss
        assert "QRadioButton::indicator:disabled" in qss
        assert "QCheckBox:focus" in qss
        assert "QRadioButton:focus" in qss
        assert "border-radius: 5px;" in qss
        assert "border-radius: 9px;" in qss
        assert "QSpinBox::up-button, QSpinBox::down-button" in qss
        assert theme["surface2"] in qss
        assert theme["aksen"] in qss
        assert theme["muted"] in qss


def test_log_view_no_doubled_level_prefix(qapp, tmp_path, monkeypatch):
    ws = tmp_path / "ws"
    _make_finished_project(ws, "2611-06_LogTest")
    _patch_odm_checks(monkeypatch)

    page = AnalysisPage()
    page.set_workspace(str(ws))

    callbacks = {}

    def _fake_start(cmd_list, container_name=None, on_line=None, on_progress=None, on_finish=None):
        callbacks["on_line"] = on_line
        callbacks["on_finish"] = on_finish
        page.runner._is_running = True

    monkeypatch.setattr(page.runner, "start", _fake_start)

    page.start_analysis()
    assert _wait_until(lambda: "on_line" in callbacks)

    callbacks["on_line"]("[INFO] Mengonversi ortho...")
    callbacks["on_line"]("[WARN] Peringatan proyeksi")
    callbacks["on_line"]("[WARNING] Peringatan kedua")
    callbacks["on_line"]("[ERROR] Gagal membaca raster")
    page.runner._is_running = False
    callbacks["on_finish"](1)
    assert _wait_until(lambda: not page.is_busy())

    plain = page.log_view.text_edit.toPlainText()
    assert "[INFO] [INFO]" not in plain
    assert "[WARN] [WARN]" not in plain
    assert "[WARN] [WARNING]" not in plain
    assert "[ERROR] [ERROR]" not in plain
    assert "Mengonversi ortho..." in plain
    assert "Peringatan proyeksi" in plain
    assert "Gagal membaca raster" in plain

    by_text = {e["text"]: e["level"] for e in page.log_view._raw_entries}
    assert by_text["Mengonversi ortho..."] == "INFO"
    assert by_text["Peringatan proyeksi"] == "WARN"
    assert by_text["Peringatan kedua"] == "WARN"
    assert by_text["Gagal membaca raster"] == "ERROR"


def test_capability_check_failures_not_cached_and_messages(qapp, tmp_path, monkeypatch):
    ws = tmp_path / "ws"
    _make_finished_project(ws, "2611-06_CapCheck")
    page = AnalysisPage()
    page.set_workspace(str(ws))

    started_cmds = []
    monkeypatch.setattr(
        page.runner,
        "start",
        lambda cmd_list, on_line=None, on_finish=None, **kw: (
            started_cmds.append(cmd_list),
            on_finish(0) if on_finish else None,
        ),
    )

    monkeypatch.setattr(
        odm_engine,
        "check_docker_status",
        lambda: {"installed": True, "running": True},
    )
    monkeypatch.setattr(
        odm_engine,
        "check_gpu_info",
        lambda: {"has_nvidia": True, "name": "RTX 4060"},
    )
    monkeypatch.setattr(
        odm_engine,
        "check_odm_image",
        lambda img: img == odm_engine.ODM_IMAGE_GPU,
    )

    capable_line = postproc.CHECK_OUTPUT_PREFIX + json.dumps(
        {"gdal": "3.8.4", "numpy": "1.26.4", "pyproj": "3.6.1", "pdal": "2.6.0"}
    )
    incapable_line = postproc.CHECK_OUTPUT_PREFIX + json.dumps(
        {"gdal": "3.4.0", "numpy": "1.23.0", "pyproj": None, "pdal": None}
    )

    # 1) Exception saat menjalankan container cek -> gagal dijalankan, tidak dicache
    clear_capability_cache()
    calls = {"n": 0}

    def _popen_exc(cmd, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("docker daemon timeout")
        return _FakeCheckProc([capable_line], returncode=0)

    monkeypatch.setattr(subprocess, "Popen", _popen_exc)
    page.start_analysis()
    assert _wait_until(lambda: not page.is_busy())
    assert page.current_state == "failed"
    assert "Pemeriksaan image ODM gagal dijalankan" in page.lbl_inline_error.text()
    assert "docker daemon timeout" in page.lbl_inline_error.text()
    assert "Perbarui image ODM" not in page.lbl_inline_error.text()

    page.start_analysis()
    assert _wait_until(lambda: not page.is_busy())
    assert page.current_state == "success"
    assert calls["n"] == 2

    # 2) Kode keluar non-zero -> gagal dijalankan + baris terakhir, tidak dicache
    clear_capability_cache()
    calls["n"] = 0

    def _popen_nonzero(cmd, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            return _FakeCheckProc(
                ["baris awal", "docker: mount denied"], returncode=125
            )
        return _FakeCheckProc([capable_line], returncode=0)

    monkeypatch.setattr(subprocess, "Popen", _popen_nonzero)
    page.start_analysis()
    assert _wait_until(lambda: not page.is_busy())
    assert page.current_state == "failed"
    assert "Pemeriksaan image ODM gagal dijalankan" in page.lbl_inline_error.text()
    assert "docker: mount denied" in page.lbl_inline_error.text()
    assert "Perbarui image ODM" not in page.lbl_inline_error.text()

    page.start_analysis()
    assert _wait_until(lambda: not page.is_busy())
    assert page.current_state == "success"
    assert calls["n"] == 2

    # 3) Exit 0 tapi tanpa baris ODMSTUDIO_CEK -> gagal dijalankan + baris terakhir, tidak dicache
    clear_capability_cache()
    calls["n"] = 0

    def _popen_no_marker(cmd, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            return _FakeCheckProc(["entrypoint error: permission denied"], returncode=0)
        return _FakeCheckProc([capable_line], returncode=0)

    monkeypatch.setattr(subprocess, "Popen", _popen_no_marker)
    page.start_analysis()
    assert _wait_until(lambda: not page.is_busy())
    assert page.current_state == "failed"
    assert "Pemeriksaan image ODM gagal dijalankan" in page.lbl_inline_error.text()
    assert "entrypoint error: permission denied" in page.lbl_inline_error.text()
    assert "Perbarui image ODM" not in page.lbl_inline_error.text()

    page.start_analysis()
    assert _wait_until(lambda: not page.is_busy())
    assert page.current_state == "success"
    assert calls["n"] == 2

    # 4) Hasil terurai tapi tidak mampu -> "Perbarui image ODM", tidak dicache
    clear_capability_cache()
    calls["n"] = 0

    def _popen_incapable_then_capable(cmd, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            return _FakeCheckProc([incapable_line], returncode=0)
        return _FakeCheckProc([capable_line], returncode=0)

    monkeypatch.setattr(subprocess, "Popen", _popen_incapable_then_capable)
    page.start_analysis()
    assert _wait_until(lambda: not page.is_busy())
    assert page.current_state == "failed"
    assert "Perbarui image ODM" in page.lbl_inline_error.text()

    page.start_analysis()
    assert _wait_until(lambda: not page.is_busy())
    assert page.current_state == "success"
    assert calls["n"] == 2


def test_changing_tab_during_active_run_uses_started_tool(qapp, tmp_path, monkeypatch):
    ws = tmp_path / "ws"
    proj = _make_finished_project(ws, "2611-06_TabSwitch")
    _patch_odm_checks(monkeypatch)

    koord_dir = proj / "odm_studio" / "koordinat"
    koord_dir.mkdir(parents=True)
    (koord_dir / "ortho_EPSG23835.tif").write_bytes(b"TIF" * 100)

    kontur_dir = proj / "odm_studio" / "kontur"
    kontur_dir.mkdir(parents=True)
    (kontur_dir / "kontur_dtm_1m.dxf").write_bytes(b"DXF" * 100)

    page = AnalysisPage()
    page.set_workspace(str(ws))

    finished_events = []
    page.run_finished.connect(lambda s, t, m: finished_events.append((s, t, m)))

    callbacks = {}

    def _fake_start(cmd_list, container_name=None, on_line=None, on_progress=None, on_finish=None):
        callbacks["on_finish"] = on_finish
        page.runner._is_running = True

    monkeypatch.setattr(page.runner, "start", _fake_start)

    # Mulai dari tab Koordinat (indeks 0)
    page.tool_segmented.set_current_index(0)
    page.start_analysis()
    assert _wait_until(lambda: "on_finish" in callbacks)

    # Ubah tab ke Kontur (indeks 1) saat proses sedang aktif
    page.tool_segmented.set_current_index(1)
    qapp.processEvents()

    # Selesaikan proses
    page.runner._is_running = False
    callbacks["on_finish"](0)
    assert _wait_until(lambda: not page.is_busy())

    assert page.current_state == "success"
    assert finished_events[-1][0] == "success"
    assert "Koordinat" in finished_events[-1][2]
    assert "Kontur" not in finished_events[-1][2]
    assert "Koordinat selesai dengan kode keluar 0." in page.log_view.text_edit.toPlainText()
    assert page.lbl_outputs_section.text() == "BERKAS KELUARAN KOORDINAT"
    assert [name for name, _ in page._output_file_items] == ["ortho_EPSG23835.tif"]


# =============================================================================
# 5. PERINGATAN ZONA, ANTI-WHEEL, DAN TANDA CENTANG CHECKBOX (v2.4.1)
# =============================================================================


def test_zone_warning_visibility_selection_custom_and_project_change(qapp, tmp_path):
    ws = tmp_path / "ws"
    # Batam ~ lon 104.23, lat 1.06 -> UTM 48N (32648), TM-3 48.1 (23833)
    _make_finished_project(
        ws, "2611-06_Batam", coords_zone="WGS84 UTM 48N", coords_xy="414442 117100"
    )
    # Aceh ~ lon 95.3, lat 5.55 -> UTM 46N (32646), TM-3 46.2 (23830)
    _make_finished_project(
        ws, "2611-05_Aceh", coords_zone="WGS84 UTM 46N", coords_xy="754000 614000"
    )
    # Tanpa coords.txt -> lokasi tidak diketahui
    _make_finished_project(ws, "2611-04_NoCoords", coords_zone="", coords_xy="")

    page = AnalysisPage()
    page.set_workspace(str(ws))
    page.show()
    qapp.processEvents()

    # Default pada Batam (TM-3 48.1) -> tidak ada peringatan
    assert page.combo_project.currentData() == "2611-06_Batam"
    assert not page.crs_koordinat.lbl_zone_warning.isVisible()
    assert not page.crs_kontur.lbl_zone_warning.isVisible()

    # Pilih zona tidak cocok (32646) -> peringatan tampil dengan kode saran
    assert page.crs_koordinat.select_epsg(32646)
    qapp.processEvents()
    assert page.crs_koordinat.lbl_zone_warning.isVisible()
    warn_text = page.crs_koordinat.lbl_zone_warning.text()
    assert "32648" in warn_text
    assert "23833" in warn_text

    # Pilih zona cocok (32648) -> peringatan hilang
    assert page.crs_koordinat.select_epsg(32648)
    qapp.processEvents()
    assert not page.crs_koordinat.lbl_zone_warning.isVisible()

    # Ketik EPSG kustom: sebagian / tidak valid = tidak ada peringatan; tidak cocok = tampil
    page.crs_koordinat.select_custom_epsg("326")
    qapp.processEvents()
    assert not page.crs_koordinat.lbl_zone_warning.isVisible()

    page.crs_koordinat.entry_epsg.setText("abc")
    qapp.processEvents()
    assert not page.crs_koordinat.lbl_zone_warning.isVisible()

    page.crs_koordinat.entry_epsg.setText("32646")
    qapp.processEvents()
    assert page.crs_koordinat.lbl_zone_warning.isVisible()

    page.crs_koordinat.entry_epsg.setText("4326")
    qapp.processEvents()
    assert not page.crs_koordinat.lbl_zone_warning.isVisible()

    page.crs_koordinat.entry_epsg.setText("EPSG:32646")
    qapp.processEvents()
    assert page.crs_koordinat.lbl_zone_warning.isVisible()

    # Kontur: 'Sama dengan proyek' tidak memunculkan peringatan
    page.tool_segmented.set_current_index(1)
    assert page.crs_kontur.select_epsg(32646)
    qapp.processEvents()
    assert page.crs_kontur.lbl_zone_warning.isVisible()
    assert page.crs_kontur.select_epsg(None)
    qapp.processEvents()
    assert not page.crs_kontur.lbl_zone_warning.isVisible()

    # Ganti proyek ke Aceh -> 32646 cocok, 32648 tidak cocok
    page.tool_segmented.set_current_index(0)
    page.select_project("2611-05_Aceh")
    qapp.processEvents()
    assert not page.crs_koordinat.lbl_zone_warning.isVisible()
    assert page.crs_koordinat.select_epsg(32646)
    qapp.processEvents()
    assert not page.crs_koordinat.lbl_zone_warning.isVisible()
    assert page.crs_koordinat.select_epsg(32648)
    qapp.processEvents()
    assert page.crs_koordinat.lbl_zone_warning.isVisible()

    # Ganti ke proyek tanpa lokasi -> tidak ada peringatan
    page.select_project("2611-04_NoCoords")
    assert page.crs_koordinat.select_epsg(32646)
    qapp.processEvents()
    assert not page.crs_koordinat.lbl_zone_warning.isVisible()

    page.close()

    # Mode demo juga meneruskan lokasi untuk peringatan zona
    demo_page = AnalysisPage(is_demo_mode=True)
    demo_page.show()
    qapp.processEvents()
    assert not demo_page.crs_koordinat.lbl_zone_warning.isVisible()
    assert demo_page.crs_koordinat.select_epsg(32646)
    qapp.processEvents()
    assert demo_page.crs_koordinat.lbl_zone_warning.isVisible()
    demo_page.close()


def test_zone_mismatch_jalankan_confirmation(qapp, tmp_path, monkeypatch):
    ws = tmp_path / "ws"
    _make_finished_project(
        ws, "2611-06_Batam", coords_zone="WGS84 UTM 48N", coords_xy="414442 117100"
    )
    _patch_odm_checks(monkeypatch)

    page = AnalysisPage()
    page.set_workspace(str(ws))

    started = []
    monkeypatch.setattr(
        page.runner,
        "start",
        lambda cmd_list, on_line=None, on_finish=None, **kw: (
            started.append(cmd_list),
            on_finish(0) if on_finish else None,
        ),
    )

    asked = []

    def _ask_factory(reply):
        def _fake_question(parent, title, text, buttons, default_button):
            asked.append((title, text, buttons, default_button))
            return reply

        return _fake_question

    # 1) Zona cocok -> tidak bertanya, langsung jalan
    monkeypatch.setattr(QMessageBox, "question", _ask_factory(QMessageBox.No))
    assert page.crs_koordinat.select_epsg(32648)
    page.start_analysis()
    assert _wait_until(lambda: not page.is_busy() and len(started) == 1)
    assert asked == []

    # 2) Validasi lain gagal dulu -> tidak bertanya soal zona
    assert page.crs_koordinat.select_epsg(32646)
    for cb in page.koord_file_checkboxes.values():
        cb.setChecked(False)
    page.start_analysis()
    assert asked == []
    assert not page.is_busy()
    assert len(started) == 1
    page.cb_koord_ortho.setChecked(True)

    # 3) Zona tidak cocok + pilih No -> tidak mulai dan tidak busy
    page.start_analysis()
    assert len(asked) == 1
    title, text, buttons, default_button = asked[-1]
    assert title == "Periksa Zona Koordinat"
    assert "32648" in text and "23833" in text
    assert "Tetap lanjutkan?" in text
    assert buttons == (QMessageBox.Yes | QMessageBox.No)
    assert default_button == QMessageBox.No
    assert not page.is_busy()
    assert page.current_state != "running"
    assert len(started) == 1

    # 4) Zona tidak cocok + pilih Yes -> mulai dan selesai
    monkeypatch.setattr(QMessageBox, "question", _ask_factory(QMessageBox.Yes))
    page.start_analysis()
    assert len(asked) == 2
    assert _wait_until(lambda: not page.is_busy() and len(started) == 2)
    assert page.current_state == "success"

    # 5) Mode demo: perilaku konfirmasi sama
    demo_page = AnalysisPage(is_demo_mode=True)
    assert demo_page.crs_koordinat.select_epsg(32646)
    monkeypatch.setattr(QMessageBox, "question", _ask_factory(QMessageBox.No))
    demo_page.start_analysis()
    assert len(asked) == 3
    assert not demo_page.is_busy()
    assert demo_page.current_state != "running"

    monkeypatch.setattr(QMessageBox, "question", _ask_factory(QMessageBox.Yes))
    demo_page.start_analysis()
    assert len(asked) == 4
    assert demo_page.is_busy()
    assert _wait_until(lambda: not demo_page.is_busy(), timeout_ms=4000)
    assert demo_page.current_state == "success"
    demo_page.close()


def test_wheel_ignored_on_all_combos_and_spinboxes(qapp, tmp_path):
    ws = tmp_path / "ws"
    _make_finished_project(ws, "2611-06_ProjA")
    _make_finished_project(ws, "2611-05_ProjB")

    analysis_page = AnalysisPage()
    analysis_page.set_workspace(str(ws))

    process_page = ProcessPage(is_demo_mode=True)
    process_page.set_workspace(str(ws))

    all_combos = [
        *analysis_page.findChildren(QComboBox),
        *process_page.findChildren(QComboBox),
    ]
    all_spins = [
        *analysis_page.findChildren(QSpinBox),
        *process_page.findChildren(QSpinBox),
    ]

    assert len(all_combos) >= 6
    assert len(all_spins) >= 2

    def _make_wheel_event(dy: int) -> QWheelEvent:
        ev = QWheelEvent(
            QPointF(5.0, 5.0),
            QPointF(5.0, 5.0),
            QPoint(0, 0),
            QPoint(0, dy),
            Qt.NoButton,
            Qt.NoModifier,
            Qt.NoScrollPhase,
            False,
        )
        ev.accept()
        return ev

    for combo in all_combos:
        assert isinstance(combo, NoWheelComboBox)
        assert combo.count() >= 2
        before_idx = combo.currentIndex()
        before_text = combo.currentText()
        for dy in (120, -120):
            ev = _make_wheel_event(dy)
            combo.wheelEvent(ev)
            assert not ev.isAccepted()
            assert combo.currentIndex() == before_idx
            assert combo.currentText() == before_text

    for spin in all_spins:
        assert isinstance(spin, NoWheelSpinBox)
        before_val = spin.value()
        for dy in (120, -120):
            ev = _make_wheel_event(dy)
            spin.wheelEvent(ev)
            assert not ev.isAccepted()
            assert spin.value() == before_val


def test_checkbox_checkmark_render_and_content_width(qapp, tmp_path):
    def _color_close(c1: QColor, c2: QColor, tol: int = 8) -> bool:
        return (
            abs(c1.red() - c2.red()) <= tol
            and abs(c1.green() - c2.green()) <= tol
            and abs(c1.blue() - c2.blue()) <= tol
        )

    for theme_name, theme in THEMES.items():
        cb = CheckBox("Ortho")
        cb.setStyleSheet(build_qss(theme))
        cb.sync_theme(theme_name)
        cb.resize(cb.sizeHint())
        cb.move(300, 300)  # jauh dari kursor (0,0) agar gaya :hover tidak ikut terbaca
        cb.show()
        qapp.processEvents()

        opt = QStyleOptionButton()
        cb.initStyleOption(opt)
        ind = cb.style().subElementRect(QStyle.SE_CheckBoxIndicator, opt, cb)
        assert not ind.isEmpty()

        accent = QColor(theme["aksen"])
        mark = QColor(theme["teks-di-aksen"])

        # Tidak dicentang: indikator tidak mengandung warna aksen
        cb.setChecked(False)
        qapp.processEvents()
        img_un = cb.grab().toImage()
        dpr = img_un.devicePixelRatio()
        un_pixels = [
            img_un.pixelColor(int(round(x * dpr)), int(round(y * dpr)))
            for x in range(ind.left(), ind.right() + 1)
            for y in range(ind.top(), ind.bottom() + 1)
            if 0 <= int(round(x * dpr)) < img_un.width()
            and 0 <= int(round(y * dpr)) < img_un.height()
        ]
        assert not any(_color_close(p, accent) for p in un_pixels)

        # Dicentang: indikator mengandung warna aksen DAN warna tanda centang
        cb.setChecked(True)
        qapp.processEvents()
        img_ch = cb.grab().toImage()
        ch_pixels = [
            img_ch.pixelColor(int(round(x * dpr)), int(round(y * dpr)))
            for x in range(ind.left(), ind.right() + 1)
            for y in range(ind.top(), ind.bottom() + 1)
            if 0 <= int(round(x * dpr)) < img_ch.width()
            and 0 <= int(round(y * dpr)) < img_ch.height()
        ]
        assert any(_color_close(p, accent) for p in ch_pixels)
        assert any(_color_close(p, mark) for p in ch_pixels)
        cb.close()

    # Pastikan seluruh checkbox di AnalysisPage memakai CheckBox dan lebarnya sesuai isi
    ws = tmp_path / "ws"
    _make_finished_project(ws, "2611-06_CB")
    page = AnalysisPage()
    page.set_workspace(str(ws))
    page.resize(1000, 700)
    page.show()
    qapp.processEvents()

    all_cbs = page.findChildren(QCheckBox)
    assert len(all_cbs) == 11
    for cb in all_cbs:
        assert isinstance(cb, CheckBox)

    # Checkbox di grid tidak melebar memenuhi lebar kartu
    assert page.cb_koord_ortho.width() <= page.cb_koord_ortho.sizeHint().width() + 2

    # Pergantian tema menyinkronkan warna tanda centang
    page.sync_theme("light")
    assert page.cb_koord_ortho._mark_color == QColor(THEMES["light"]["teks-di-aksen"])
    page.sync_theme("dark")
    assert page.cb_koord_ortho._mark_color == QColor(THEMES["dark"]["teks-di-aksen"])
    page.close()
