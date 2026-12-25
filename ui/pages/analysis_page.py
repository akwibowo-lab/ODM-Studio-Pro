"""
Halaman Analisis Hasil (PySide6) untuk ODM Studio Pro.
Menyediakan pascapemrosesan hasil proyek ODM yang telah selesai:
- Transformasi Sistem Koordinat (reproyeksi CRS horizontal & geoid EGM2008)
- Pembuatan Garis Kontur (DTM/DSM, interval, indeks, penghalusan, multi-format)
- Ekstraksi Titik Tinggi (spot heights DXF & CSV)
- Ringkasan Laporan Kualitas (stats.json & report.pdf)
- Daftar berkas keluaran terbaru dan panel LogView terintegrasi.
"""

import math
import os
import re
import subprocess
import threading
from typing import Any, Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

import config
import koordinat
import laporan_kualitas
import log_parser
import odm_engine
import postproc
import projects
from ui.theme import THEMES
from ui.widgets import (
    Card,
    CheckBox,
    DangerButton,
    LogView,
    NoWheelComboBox,
    NoWheelSpinBox,
    PrimaryButton,
    SecondaryButton,
    SectionLabel,
    SegmentedControl,
    StatusPill,
    ToggleSwitch,
)

# Cache kemampuan image Docker (cek.py) sekali per image per sesi aplikasi (hanya hasil mampu)
_IMAGE_CAPABILITY_CACHE: Dict[str, Dict[str, Any]] = {}
_IMAGE_CAPABILITY_LOCK = threading.Lock()
_LEADING_LOG_LEVEL_RE = re.compile(
    r"^\[(INFO|WARN|WARNING|ERROR)\]\s*(.*)$", re.IGNORECASE
)


def clear_capability_cache() -> None:
    """Mengosongkan cache hasil cek.py (berguna untuk pengujian)."""
    with _IMAGE_CAPABILITY_LOCK:
        _IMAGE_CAPABILITY_CACHE.clear()


DGN95_NOTE = (
    "Konversi WGS84 ke DGN95 memakai parameter bawaan dengan ketelitian sekitar 1 m. "
    "Untuk ketelitian sentimeter gunakan GCP dalam sistem tujuan."
)
GEOID_INTERNET_NOTE = "Butuh internet saat pertama dipakai di lokasi ini."
GEOID_GCP_WARNING = (
    "Proyek ini memakai GCP. Bila tinggi GCP sudah di atas geoid, jangan aktifkan opsi ini."
)
MISSING_DTM_HINT = (
    "DTM tidak tersedia. Jalankan ulang ODM dengan keluaran DTM untuk kontur permukaan tanah."
)

TOOL_KEYS: Tuple[str, ...] = ("koordinat", "kontur", "titik_tinggi")
TOOL_LABELS: Dict[str, str] = {
    "koordinat": "Koordinat",
    "kontur": "Kontur",
    "titik_tinggi": "Titik Tinggi",
}
TOOL_SCRIPTS: Dict[str, str] = {
    "koordinat": "koordinat.py",
    "kontur": "kontur.py",
    "titik_tinggi": "titik_tinggi.py",
}

DEMO_PROJECT_NAME = "2611-06_Uji"
DEMO_LOCATION: Tuple[float, float] = (110.37, -7.77)
DEMO_SUMMARY: Dict[str, Any] = {
    "gsd_cm": 2.45,
    "luas_m2": 148500.0,
    "foto_terpakai": 148,
    "foto_total": 150,
    "galat_reproyeksi_px": 0.42,
    "galat_gps_m": 1.18,
    "galat_gcp_m": None,
    "ada_gcp": False,
    "tanggal": "2026-11-06",
}


def parse_positive_float(raw_text: str, field_label: str) -> float:
    """Mengurai angka positif dengan koma atau titik desimal (menerima akhiran 'm' opsional)."""
    if not isinstance(raw_text, str):
        raise postproc.PostprocError(f"{field_label} harus berupa angka lebih besar dari 0.")
    cleaned = raw_text.strip()
    if cleaned.lower().endswith("m"):
        cleaned = cleaned[:-1].strip()
    if not cleaned:
        raise postproc.PostprocError(f"{field_label} tidak boleh kosong.")
    normalized = cleaned.replace(",", ".")
    try:
        val = float(normalized)
    except ValueError as exc:
        raise postproc.PostprocError(
            f"{field_label} tidak valid: '{raw_text}'. Gunakan angka positif."
        ) from exc
    if not math.isfinite(val) or val <= 0.0:
        raise postproc.PostprocError(f"{field_label} harus lebih besar dari 0.")
    return val


def format_file_size(size_bytes: int) -> str:
    """Memformat ukuran berkas ke satuan B/KB/MB/GB dengan koma desimal."""
    if size_bytes < 1024:
        return f"{int(size_bytes)} B"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024.0:.1f} KB".replace(".", ",")
    if size_bytes < 1024 ** 3:
        return f"{size_bytes / (1024.0 ** 2):.2f} MB".replace(".", ",")
    return f"{size_bytes / (1024.0 ** 3):.2f} GB".replace(".", ",")


class CRSSelectorWidget(QWidget):
    """
    Widget pemilih CRS terpadu untuk Koordinat, Kontur, dan Titik Tinggi.
    - Menampilkan daftar CRS terkelompok dari koordinat.daftar_crs()
    - Memindahkan zona yang disarankan dari lokasi_proyek ke bagian atas dengan label '(disarankan)'
    - Menampilkan kolom EPSG khusus hanya saat 'EPSG lain...' dipilih
    - Menampilkan catatan ketelitian WGS84 ke DGN95 di bawah pilihan CRS
    """

    SAME_AS_PROJECT = "__same__"
    CUSTOM_EPSG = "__custom__"
    GROUP_HEADER = "__header__"

    def __init__(
        self,
        allow_same_as_project: bool = False,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.allow_same_as_project = allow_same_as_project
        self.suggested_codes: List[int] = []
        self._location: Optional[Tuple[float, float]] = None
        self._zone_warning: Optional[str] = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.lbl_title = QLabel("Sistem Koordinat (CRS)", self)
        self.lbl_title.setStyleSheet("font-size: 13px; font-weight: 600;")
        layout.addWidget(self.lbl_title)

        self.combo = NoWheelComboBox(self)
        self.combo.setFixedHeight(40)
        self.combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.combo.setMinimumContentsLength(16)
        self.combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.combo.setCursor(Qt.PointingHandCursor)
        self.combo.currentIndexChanged.connect(self._on_combo_changed)
        layout.addWidget(self.combo)

        self.entry_epsg = QLineEdit(self)
        self.entry_epsg.setFixedHeight(40)
        self.entry_epsg.setPlaceholderText("Contoh: 32749 atau EPSG:23836")
        self.entry_epsg.setVisible(False)
        self.entry_epsg.textChanged.connect(self._on_epsg_text_changed)
        layout.addWidget(self.entry_epsg)

        self.lbl_zone_warning = QLabel("", self)
        self.lbl_zone_warning.setWordWrap(True)
        self.lbl_zone_warning.setStyleSheet(
            "font-size: 12px; font-weight: 600; color: #F5B94A;"
        )
        self.lbl_zone_warning.setVisible(False)
        layout.addWidget(self.lbl_zone_warning)

        self.lbl_note = QLabel(DGN95_NOTE, self)
        self.lbl_note.setWordWrap(True)
        self.lbl_note.setStyleSheet("font-size: 12px; color: #8D96A5;")
        layout.addWidget(self.lbl_note)

        self.update_suggestions([], project_changed=True)

    def _on_combo_changed(self, _index: int):
        is_custom = self.combo.currentData() == self.CUSTOM_EPSG
        self.entry_epsg.setVisible(is_custom)
        self._update_zone_warning()

    def _on_epsg_text_changed(self, _text: str) -> None:
        self._update_zone_warning()

    def set_location(self, loc: Optional[Tuple[float, float]]) -> None:
        """Menetapkan lokasi proyek (lon, lat) untuk pemeriksaan kecocokan zona CRS."""
        self._location = loc
        self._update_zone_warning()

    def _update_zone_warning(self) -> None:
        warning: Optional[str] = None
        if self._location is not None:
            data = self.combo.currentData()
            code: Optional[int] = None
            if data in (self.SAME_AS_PROJECT, self.GROUP_HEADER):
                code = None
            elif data == self.CUSTOM_EPSG:
                try:
                    code = koordinat.validasi_epsg(self.entry_epsg.text())
                except postproc.PostprocError:
                    code = None
            elif isinstance(data, int):
                code = data
            if code is not None:
                lon, lat = self._location
                warning = koordinat.periksa_zona(code, lon, lat)

        self._zone_warning = warning
        if warning:
            self.lbl_zone_warning.setText(warning)
            self.lbl_zone_warning.setVisible(True)
        else:
            self.lbl_zone_warning.clear()
            self.lbl_zone_warning.setVisible(False)

    def get_zone_warning(self) -> Optional[str]:
        """Mengembalikan teks peringatan ketidakcocokan zona aktif, atau None."""
        self._update_zone_warning()
        return self._zone_warning

    def _format_suggested_label(
        self, code: int, by_code: Dict[int, Dict[str, Any]]
    ) -> str:
        if code in by_code:
            return f"{by_code[code]['nama']} (EPSG:{code}) (disarankan)"
        if 32601 <= code <= 32660:
            return f"WGS 84 / UTM Zona {code - 32600}N (EPSG:{code}) (disarankan)"
        if 32701 <= code <= 32760:
            return f"WGS 84 / UTM Zona {code - 32700}S (EPSG:{code}) (disarankan)"
        return f"EPSG:{code} (disarankan)"

    def update_suggestions(
        self, suggested_codes: List[int], project_changed: bool
    ) -> None:
        """
        Memperbarui isi dropdown CRS berdasarkan daftar kode saran.
        - Bila project_changed=True: pilihan direset ke bawaan (Sama dengan proyek atau saran pertama).
        - Bila project_changed=False: pilihan pengguna sebelumnya tetap dipertahankan.
        """
        prev_data = self.combo.currentData() if self.combo.count() > 0 else None
        prev_custom = self.entry_epsg.text()

        dedup_sugg: List[int] = []
        for c in suggested_codes:
            if isinstance(c, int) and c not in dedup_sugg:
                dedup_sugg.append(c)
        self.suggested_codes = dedup_sugg
        sugg_set = set(dedup_sugg)

        all_crs = koordinat.daftar_crs()
        by_code = {entry["kode"]: entry for entry in all_crs}

        self.combo.blockSignals(True)
        self.combo.clear()

        if self.allow_same_as_project:
            self.combo.addItem("Sama dengan proyek", userData=self.SAME_AS_PROJECT)

        for code in dedup_sugg:
            self.combo.addItem(self._format_suggested_label(code, by_code), userData=code)

        groups: List[Tuple[str, List[Dict[str, Any]]]] = []
        group_map: Dict[str, List[Dict[str, Any]]] = {}
        for entry in all_crs:
            if entry["kode"] in sugg_set:
                continue
            grp = entry["kelompok"]
            if grp not in group_map:
                group_map[grp] = []
                groups.append((grp, group_map[grp]))
            group_map[grp].append(entry)

        model = self.combo.model()
        for grp_name, entries in groups:
            self.combo.addItem(f"-- {grp_name} --", userData=self.GROUP_HEADER)
            hdr_item = model.item(self.combo.count() - 1) if hasattr(model, "item") else None
            if hdr_item is not None:
                hdr_item.setEnabled(False)
            for entry in entries:
                self.combo.addItem(
                    f"{entry['nama']} (EPSG:{entry['kode']})",
                    userData=entry["kode"],
                )

        self.combo.addItem("EPSG lain...", userData=self.CUSTOM_EPSG)

        target_index = -1
        if (
            not project_changed
            and prev_data is not None
            and prev_data != self.GROUP_HEADER
        ):
            for idx in range(self.combo.count()):
                if self.combo.itemData(idx) == prev_data:
                    target_index = idx
                    break

        if target_index < 0:
            if self.allow_same_as_project:
                target_index = 0
            elif dedup_sugg:
                for idx in range(self.combo.count()):
                    if self.combo.itemData(idx) == dedup_sugg[0]:
                        target_index = idx
                        break
            if target_index < 0:
                for idx in range(self.combo.count()):
                    data = self.combo.itemData(idx)
                    if data not in (self.GROUP_HEADER, self.CUSTOM_EPSG):
                        target_index = idx
                        break

        if target_index >= 0:
            self.combo.setCurrentIndex(target_index)

        self.combo.blockSignals(False)

        is_custom = self.combo.currentData() == self.CUSTOM_EPSG
        self.entry_epsg.setVisible(is_custom)
        if not project_changed and is_custom:
            self.entry_epsg.setText(prev_custom)
        elif project_changed and not is_custom:
            self.entry_epsg.clear()
        self._update_zone_warning()

    def select_epsg(self, code: Optional[int]) -> bool:
        """Memilih kode EPSG tertentu (atau None untuk 'Sama dengan proyek')."""
        target = self.SAME_AS_PROJECT if code is None else code
        for idx in range(self.combo.count()):
            if self.combo.itemData(idx) == target:
                self.combo.setCurrentIndex(idx)
                return True
        return False

    def select_custom_epsg(self, text: str = "") -> None:
        """Memilih opsi 'EPSG lain...' dan mengisi teks EPSG kustom."""
        for idx in range(self.combo.count()):
            if self.combo.itemData(idx) == self.CUSTOM_EPSG:
                self.combo.setCurrentIndex(idx)
                break
        self.entry_epsg.setText(text)

    def get_epsg(self) -> Optional[int]:
        """Mengembalikan kode EPSG int, None (Sama dengan proyek), atau melempar PostprocError."""
        data = self.combo.currentData()
        if data == self.SAME_AS_PROJECT:
            return None
        if data == self.CUSTOM_EPSG:
            return koordinat.validasi_epsg(self.entry_epsg.text())
        if isinstance(data, int):
            return data
        raise postproc.PostprocError("Pilih sistem koordinat tujuan terlebih dahulu.")

    def set_inputs_enabled(self, enabled: bool) -> None:
        self.combo.setEnabled(enabled)
        self.entry_epsg.setEnabled(enabled)

    def sync_theme(self, theme: Dict[str, str], combo_qss: str, line_qss: str) -> None:
        self.combo.setStyleSheet(combo_qss)
        self.entry_epsg.setStyleSheet(line_qss)
        self.lbl_zone_warning.setStyleSheet(
            f"font-size: 12px; font-weight: 600; color: {theme['warn']};"
        )
        self.lbl_note.setStyleSheet(f"font-size: 12px; color: {theme['muted']};")


class GeoidOptionWidget(QWidget):
    """Toggle koreksi geoid EGM2008 beserta catatan internet dan peringatan GCP."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._ada_gcp = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(6)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)

        self.lbl_title = QLabel("Ubah tinggi ke geoid EGM2008", self)
        self.lbl_title.setStyleSheet("font-size: 13px; font-weight: 500;")
        row.addWidget(self.lbl_title)
        row.addStretch()

        self.toggle = ToggleSwitch(self, checked=False)
        self.toggle.toggled.connect(self._on_toggled)
        row.addWidget(self.toggle)
        layout.addLayout(row)

        self.lbl_internet_note = QLabel(GEOID_INTERNET_NOTE, self)
        self.lbl_internet_note.setWordWrap(True)
        self.lbl_internet_note.setStyleSheet("font-size: 12px; color: #8D96A5;")
        self.lbl_internet_note.setVisible(False)
        layout.addWidget(self.lbl_internet_note)

        self.lbl_gcp_warning = QLabel(GEOID_GCP_WARNING, self)
        self.lbl_gcp_warning.setWordWrap(True)
        self.lbl_gcp_warning.setStyleSheet(
            "font-size: 12px; font-weight: 600; color: #F5B94A;"
        )
        self.lbl_gcp_warning.setVisible(False)
        layout.addWidget(self.lbl_gcp_warning)

    def _on_toggled(self, _checked: bool) -> None:
        self._update_notes()

    def _update_notes(self) -> None:
        is_on = self.toggle.isChecked()
        self.lbl_internet_note.setVisible(is_on)
        self.lbl_gcp_warning.setVisible(is_on and self._ada_gcp)

    def set_ada_gcp(self, ada_gcp: bool) -> None:
        self._ada_gcp = bool(ada_gcp)
        self._update_notes()

    def isChecked(self) -> bool:
        return self.toggle.isChecked()

    def setChecked(self, checked: bool) -> None:
        self.toggle.setChecked(checked)
        self._update_notes()

    def set_inputs_enabled(self, enabled: bool) -> None:
        self.toggle.setEnabled(enabled)

    def sync_theme(self, theme: Dict[str, str]) -> None:
        self.lbl_internet_note.setStyleSheet(f"font-size: 12px; color: {theme['muted']};")
        self.lbl_gcp_warning.setStyleSheet(
            f"font-size: 12px; font-weight: 600; color: {theme['warn']};"
        )


class DemSourceWidget(QWidget):
    """Pemilih sumber DEM (DTM/DSM) dengan penanganan otomatis saat DTM tidak tersedia."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._has_dtm = False
        self._has_dsm = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        lbl = QLabel("Sumber Elevasi (DEM)", self)
        lbl.setStyleSheet("font-size: 13px; font-weight: 600;")
        layout.addWidget(lbl)

        radio_row = QHBoxLayout()
        radio_row.setContentsMargins(0, 0, 0, 0)
        radio_row.setSpacing(16)

        self.group = QButtonGroup(self)
        self.rb_dtm = QRadioButton("DTM (Tanah)", self)
        self.rb_dsm = QRadioButton("DSM (Permukaan)", self)
        self.rb_dtm.setCursor(Qt.PointingHandCursor)
        self.rb_dsm.setCursor(Qt.PointingHandCursor)
        self.group.addButton(self.rb_dtm, 0)
        self.group.addButton(self.rb_dsm, 1)
        self.rb_dtm.setChecked(True)

        radio_row.addWidget(self.rb_dtm)
        radio_row.addWidget(self.rb_dsm)
        radio_row.addStretch()
        layout.addLayout(radio_row)

        self.lbl_missing_dtm = QLabel(MISSING_DTM_HINT, self)
        self.lbl_missing_dtm.setWordWrap(True)
        self.lbl_missing_dtm.setStyleSheet(
            "font-size: 12px; font-weight: 500; color: #F5B94A;"
        )
        self.lbl_missing_dtm.setVisible(False)
        layout.addWidget(self.lbl_missing_dtm)

    def update_availability(
        self,
        has_dtm: bool,
        has_dsm: bool,
        project_changed: bool,
        inputs_enabled: bool = True,
    ) -> None:
        self._has_dtm = bool(has_dtm)
        self._has_dsm = bool(has_dsm)
        self.rb_dtm.setEnabled(self._has_dtm and inputs_enabled)
        self.rb_dsm.setEnabled(self._has_dsm and inputs_enabled)
        self.lbl_missing_dtm.setVisible(not self._has_dtm)

        if not self._has_dtm:
            self.rb_dsm.setChecked(True)
        elif not self._has_dsm:
            self.rb_dtm.setChecked(True)
        elif project_changed:
            self.rb_dtm.setChecked(True)

    def set_inputs_enabled(self, enabled: bool) -> None:
        self.rb_dtm.setEnabled(self._has_dtm and enabled)
        self.rb_dsm.setEnabled(self._has_dsm and enabled)

    def selected_source(self) -> Optional[str]:
        if self.rb_dtm.isChecked() and self._has_dtm:
            return "dtm"
        if self.rb_dsm.isChecked() and self._has_dsm:
            return "dsm"
        return None

    def sync_theme(self, theme: Dict[str, str]) -> None:
        self.lbl_missing_dtm.setStyleSheet(
            f"font-size: 12px; font-weight: 500; color: {theme['warn']};"
        )


class AnalysisSignals(QObject):
    """Sinyal Qt thread-safe untuk mengalirkan event worker Analisis Hasil ke UI."""

    sig_log = Signal(str)
    sig_preflight_done = Signal(int, dict)
    sig_finished = Signal(int, int)


class AnalysisPage(QWidget):
    """
    Halaman Analisis Hasil dengan 3 alat pascapemrosesan:
    Koordinat, Kontur, dan Titik Tinggi, ditambah ringkasan kualitas ODM.
    """

    # (status, judul, pesan) — konsisten dengan ProcessPage ('success' | 'failed')
    run_finished = Signal(str, str, str)
    busy_changed = Signal(bool)

    def __init__(
        self,
        parent: QWidget | None = None,
        is_demo_mode: bool = False,
        is_other_busy: Optional[Callable[[], bool]] = None,
    ):
        super().__init__(parent)
        self.is_demo_mode = is_demo_mode
        self._is_other_busy = is_other_busy
        if self.is_demo_mode:
            self.current_theme = "dark"
            self.workspace_dir = ""
        else:
            cfg = config.load_config()
            self.current_theme = config.get_theme(cfg)
            self.workspace_dir = (
                cfg.get("workspace_dir") or config.get_default_workspace()
            )

        self.current_state = "ready"  # ready | running | success | failed | stopped
        self._busy = False
        self._in_preflight = False
        self._stop_requested = False
        self._stop_event = threading.Event()
        self._active_run_id = 0
        self._active_tool_key = "koordinat"
        self._running_tool_key: Optional[str] = None
        self._active_project_name: Optional[str] = None
        self._loaded_project_name: Optional[str] = None
        self._project_location: Optional[Tuple[float, float]] = None
        self._result_files: Dict[str, Optional[str]] = {}
        self._quality_summary: Dict[str, Any] = {}
        self._report_pdf_path: Optional[str] = None
        self._last_tagged_error_line = ""
        self._last_any_error_line = ""
        self._output_file_items: List[Tuple[str, str]] = []
        self._demo_outputs: Dict[str, List[Tuple[str, str]]] = {
            "koordinat": [],
            "kontur": [],
            "titik_tinggi": [],
        }

        self.runner = odm_engine.ODMProcessRunner()
        self._check_lock = threading.Lock()
        self._check_proc: Optional[subprocess.Popen] = None
        self._check_container_name: Optional[str] = None

        self.signals = AnalysisSignals()
        self.signals.sig_log.connect(self._on_log_received)
        self.signals.sig_preflight_done.connect(self._on_preflight_done)
        self.signals.sig_finished.connect(self._on_process_finished)

        self._demo_timer = QTimer(self)
        self._demo_timer.setInterval(120)
        self._demo_timer.timeout.connect(self._on_demo_tick)
        self._demo_lines: List[str] = []
        self._demo_idx = 0

        self._setup_ui()
        self.sync_theme(self.current_theme)
        self.refresh_projects()

    # =========================================================================
    # API PUBLIK
    # =========================================================================

    def set_other_busy_check(self, check_fn: Optional[Callable[[], bool]]) -> None:
        """Menetapkan callable pengecek kesibukan halaman lain (mutual exclusion)."""
        self._is_other_busy = check_fn

    def is_busy(self) -> bool:
        """True bila pengecekan prasyarat atau tugas analisis sedang berjalan."""
        return bool(self._busy)

    def set_workspace(self, workspace_dir: str) -> None:
        """Memperbarui direktori workspace aktif dan menyegarkan daftar proyek selesai."""
        self.workspace_dir = workspace_dir
        if not self._busy:
            self.refresh_projects()

    def select_project(self, project_name: str) -> None:
        """Menyegarkan daftar proyek selesai lalu memilih proyek tertentu bila ada."""
        if not self._busy:
            self.refresh_projects()
        for idx in range(self.combo_project.count()):
            if self.combo_project.itemData(idx) == project_name:
                self.combo_project.setCurrentIndex(idx)
                break

    def refresh_projects(self) -> None:
        """
        Memuat ulang daftar proyek dengan status 'Selesai' dari workspace aktif.
        Menjaga pilihan proyek dan pilihan CRS pengguna bila proyek yang sama tetap terpilih.
        """
        previous_proj = self.combo_project.currentData()
        self.combo_project.blockSignals(True)
        self.combo_project.clear()

        if self.is_demo_mode:
            finished_projects = [DEMO_PROJECT_NAME]
        else:
            all_projs = projects.list_projects(self.workspace_dir)
            finished_projects = [
                p
                for p in all_projs
                if projects.get_project_status(self.workspace_dir, p) == "Selesai"
            ]

        for p in finished_projects:
            self.combo_project.addItem(p, userData=p)

        selected_proj: Optional[str] = None
        if finished_projects:
            if previous_proj in finished_projects:
                self.combo_project.setCurrentIndex(finished_projects.index(previous_proj))
                selected_proj = previous_proj
            else:
                self.combo_project.setCurrentIndex(0)
                selected_proj = finished_projects[0]
            self.combo_project.setEnabled(not self._busy)
            self.lbl_empty_projects.setVisible(False)
        else:
            self.combo_project.addItem("Belum ada proyek selesai", userData=None)
            self.combo_project.setEnabled(False)
            self.lbl_empty_projects.setVisible(True)

        self.combo_project.blockSignals(False)
        self._load_project_context(selected_proj)

    def cleanup_for_exit(self) -> None:
        """Menghentikan timer demo dan membatalkan pengecekan sebelum jendela ditutup."""
        self._demo_timer.stop()
        self._stop_requested = True
        self._stop_event.set()
        self._in_preflight = False
        self._running_tool_key = None
        self._active_run_id += 1
        self._set_busy(False)

    def stop_runner_blocking(self) -> None:
        """Menghentikan proses cek atau container analisis aktif (dipanggil di thread non-daemon)."""
        self._abort_check_process()
        self.runner.stop()

    def sync_theme(self, theme_name: str) -> None:
        """Menyelaraskan warna dinamis komponen halaman dengan tema Gelap/Terang aktif."""
        self.current_theme = theme_name
        theme = THEMES.get(theme_name, THEMES["dark"])

        combo_qss = (
            "QComboBox {"
            f"  background-color: {theme['surface2']};"
            f"  color: {theme['teks']};"
            "  border-radius: 12px;"
            "  padding: 6px 14px;"
            "  font-size: 13px;"
            "  font-weight: 500;"
            "  border: 1px solid transparent;"
            "}"
            f"QComboBox:focus {{ border: 1.5px solid {theme['aksen']}; }}"
            f"QComboBox:disabled {{ color: {theme['muted']}; }}"
            "QComboBox::drop-down { border: none; width: 28px; }"
            f"QComboBox QAbstractItemView {{ background-color: {theme['surface']}; color: {theme['teks']}; selection-background-color: {theme['aksen']}; selection-color: {theme['teks-di-aksen']}; }}"
        )
        line_qss = (
            "QLineEdit {"
            f"  background-color: {theme['surface2']};"
            f"  color: {theme['teks']};"
            "  border-radius: 12px;"
            "  padding: 0 14px;"
            "  font-size: 13px;"
            "  font-weight: 500;"
            "  border: 1px solid transparent;"
            "}"
            f"QLineEdit:focus {{ border: 1.5px solid {theme['aksen']}; }}"
            f"QLineEdit:disabled {{ color: {theme['muted']}; }}"
        )
        spin_qss = (
            "QSpinBox {"
            f"  background-color: {theme['surface2']};"
            f"  color: {theme['teks']};"
            "  border-radius: 12px;"
            "  padding: 4px 12px;"
            "  font-size: 13px;"
            "  font-weight: 500;"
            "  border: 1px solid transparent;"
            "}"
            f"QSpinBox:focus {{ border: 1.5px solid {theme['aksen']}; }}"
            f"QSpinBox:disabled {{ color: {theme['muted']}; }}"
            "QSpinBox::up-button, QSpinBox::down-button { width: 0px; height: 0px; border: none; }"
        )

        self.lbl_subtitle.setStyleSheet(f"font-size: 14px; color: {theme['muted']};")
        self.lbl_empty_projects.setStyleSheet(
            f"font-size: 13px; color: {theme['muted']}; padding: 4px 0;"
        )
        self.combo_project.setStyleSheet(combo_qss)
        self.combo_interval.setStyleSheet(combo_qss)
        self.spin_index_every.setStyleSheet(spin_qss)
        self.entry_spacing.setStyleSheet(line_qss)
        self.spin_decimals.setStyleSheet(spin_qss)

        for crs_w in (self.crs_koordinat, self.crs_kontur, self.crs_titik):
            crs_w.sync_theme(theme, combo_qss, line_qss)
        for geo_w in (self.geoid_koordinat, self.geoid_kontur, self.geoid_titik):
            geo_w.sync_theme(theme)
        for dem_w in (self.source_kontur, self.source_titik):
            dem_w.sync_theme(theme)
        for cb in self._all_checkboxes():
            cb.sync_theme(theme)

        self.error_box.setStyleSheet(
            "QFrame#analysis_error_box {"
            f"  background-color: {theme['danger-bg']};"
            f"  border: 1px solid {theme['danger']};"
            "  border-radius: 12px;"
            "}"
        )
        self.lbl_inline_error.setStyleSheet(
            f"font-size: 13px; font-weight: 600; color: {theme['danger']}; background: transparent;"
        )
        self.lbl_quality_empty.setStyleSheet(
            f"font-size: 13px; color: {theme['muted']};"
        )
        self.lbl_outputs_empty.setStyleSheet(
            f"font-size: 13px; color: {theme['muted']};"
        )

        self._render_quality_rows()
        self._render_output_rows()

    # =========================================================================
    # SETUP UI
    # =========================================================================

    def _setup_ui(self) -> None:
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(0)

        self.scroll_area = QScrollArea(self)
        self.scroll_area.setObjectName("analysis_scroll_area")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll_area.setFrameShape(QFrame.NoFrame)
        self.scroll_area.setStyleSheet(
            "QScrollArea#analysis_scroll_area { background: transparent; border: none; }"
        )

        self.scroll_content = QWidget(self.scroll_area)
        self.scroll_content.setObjectName("analysis_scroll_content")
        self.scroll_content.setStyleSheet(
            "QWidget#analysis_scroll_content { background: transparent; }"
        )
        root_layout = QVBoxLayout(self.scroll_content)
        root_layout.setContentsMargins(28, 22, 28, 20)
        root_layout.setSpacing(16)

        self.scroll_area.setWidget(self.scroll_content)
        outer_layout.addWidget(self.scroll_area)

        # 1. Header
        header_layout = QHBoxLayout()
        header_layout.setSpacing(16)

        title_col = QVBoxLayout()
        title_col.setSpacing(4)

        self.lbl_title = QLabel("Analisis Hasil", self)
        self.lbl_title.setObjectName("page_title")
        title_col.addWidget(self.lbl_title)

        self.lbl_subtitle = QLabel(
            "Konversi sistem koordinat, pembuatan kontur, titik tinggi, dan ringkasan kualitas hasil ODM",
            self,
        )
        self.lbl_subtitle.setWordWrap(True)
        title_col.addWidget(self.lbl_subtitle)

        header_layout.addLayout(title_col, stretch=1)

        self.status_pill = StatusPill("Siap", status="info", parent=self)
        header_layout.addWidget(self.status_pill, alignment=Qt.AlignVCenter)
        root_layout.addLayout(header_layout)

        # 2. Baris Proyek & Pil Ketersediaan Hasil
        project_row = QHBoxLayout()
        project_row.setSpacing(12)

        self.combo_project = NoWheelComboBox(self)
        self.combo_project.setFixedHeight(42)
        self.combo_project.setMinimumWidth(160)
        self.combo_project.setSizeAdjustPolicy(
            QComboBox.AdjustToMinimumContentsLengthWithIcon
        )
        self.combo_project.setMinimumContentsLength(12)
        self.combo_project.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.combo_project.setCursor(Qt.PointingHandCursor)
        self.combo_project.currentIndexChanged.connect(self._on_project_combo_changed)
        project_row.addWidget(self.combo_project, stretch=1)

        pills_row = QHBoxLayout()
        pills_row.setSpacing(6)
        self.pill_ortho = StatusPill("Ortho", status="neutral", parent=self)
        self.pill_dsm = StatusPill("DSM", status="neutral", parent=self)
        self.pill_dtm = StatusPill("DTM", status="neutral", parent=self)
        self.pill_pointcloud = StatusPill("Point cloud", status="neutral", parent=self)
        self.pill_laporan = StatusPill("Laporan", status="neutral", parent=self)

        self.result_pills: Dict[str, StatusPill] = {
            "ortho": self.pill_ortho,
            "dsm": self.pill_dsm,
            "dtm": self.pill_dtm,
            "pointcloud": self.pill_pointcloud,
            "laporan": self.pill_laporan,
        }
        for pill in self.result_pills.values():
            pill.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            pills_row.addWidget(pill)

        project_row.addLayout(pills_row)
        root_layout.addLayout(project_row)

        self.lbl_empty_projects = QLabel(
            "Belum ada proyek selesai di workspace ini. Selesaikan pemrosesan ODM terlebih dahulu untuk menggunakan Analisis Hasil.",
            self,
        )
        self.lbl_empty_projects.setWordWrap(True)
        self.lbl_empty_projects.setVisible(False)
        root_layout.addWidget(self.lbl_empty_projects)

        # 3. Baris Kartu Utama (Kiri fleksibel + Kanan 340px)
        cards_row = QHBoxLayout()
        cards_row.setSpacing(20)

        # --- Kartu Kiri: Form Parameter Alat ---
        self.left_card = Card(self)
        self.left_card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.left_card.setMinimumWidth(0)
        left_layout = self.left_card.layout_container
        left_layout.setContentsMargins(24, 20, 24, 20)
        left_layout.setSpacing(14)

        left_layout.addWidget(SectionLabel("ALAT PASCAPEMROSESAN", self.left_card))

        self.tool_segmented = SegmentedControl(
            ["Koordinat", "Kontur", "Titik Tinggi"],
            parent=self.left_card,
            default_index=0,
        )
        self.tool_segmented.selection_changed.connect(self._on_tool_switched)
        left_layout.addWidget(self.tool_segmented)

        self.form_stack = QStackedWidget(self.left_card)
        self.form_stack.setMinimumWidth(0)
        self.form_stack.addWidget(self._build_koordinat_form())
        self.form_stack.addWidget(self._build_kontur_form())
        self.form_stack.addWidget(self._build_titik_tinggi_form())
        left_layout.addWidget(self.form_stack)

        cards_row.addWidget(self.left_card, stretch=1)

        # --- Kartu Kanan: Ringkasan Kualitas (~340 px) ---
        self.right_card = Card(self)
        self.right_card.setFixedWidth(340)
        right_layout = self.right_card.layout_container
        right_layout.setContentsMargins(22, 20, 22, 20)
        right_layout.setSpacing(14)

        right_layout.addWidget(SectionLabel("RINGKASAN KUALITAS", self.right_card))

        self.quality_box = QFrame(self.right_card)
        self.quality_box.setObjectName("stat_card")
        self.quality_box.setAttribute(Qt.WA_StyledBackground, True)
        self.quality_box_layout = QVBoxLayout(self.quality_box)
        self.quality_box_layout.setContentsMargins(16, 14, 16, 14)
        self.quality_box_layout.setSpacing(8)

        self.lbl_quality_empty = QLabel(
            "Ringkasan kualitas belum tersedia untuk proyek ini.",
            self.quality_box,
        )
        self.lbl_quality_empty.setWordWrap(True)
        self.quality_box_layout.addWidget(self.lbl_quality_empty)
        self._quality_row_widgets: List[QWidget] = []

        right_layout.addWidget(self.quality_box)
        right_layout.addStretch()

        self.btn_open_report = SecondaryButton("Laporan Kualitas", self.right_card)
        self.btn_open_report.setFixedHeight(48)
        self.btn_open_report.clicked.connect(self.open_quality_report)
        right_layout.addWidget(self.btn_open_report)

        self.btn_open_output_folder = SecondaryButton("Buka Folder Hasil", self.right_card)
        self.btn_open_output_folder.setFixedHeight(48)
        self.btn_open_output_folder.clicked.connect(self.open_output_folder)
        right_layout.addWidget(self.btn_open_output_folder)

        cards_row.addWidget(self.right_card)
        root_layout.addLayout(cards_row)

        # 4. Inline Error Box + Tombol Aksi Jalankan / Hentikan
        self.error_box = QFrame(self)
        self.error_box.setObjectName("analysis_error_box")
        self.error_box.setAttribute(Qt.WA_StyledBackground, True)
        err_layout = QVBoxLayout(self.error_box)
        err_layout.setContentsMargins(14, 10, 14, 10)
        self.lbl_inline_error = QLabel("", self.error_box)
        self.lbl_inline_error.setWordWrap(True)
        err_layout.addWidget(self.lbl_inline_error)
        self.error_box.setVisible(False)
        root_layout.addWidget(self.error_box)

        action_row = QHBoxLayout()
        action_row.setSpacing(14)

        self.btn_run = PrimaryButton("Jalankan", self)
        self.btn_run.clicked.connect(self.start_analysis)
        action_row.addWidget(self.btn_run, stretch=1)

        self.btn_stop = DangerButton("Hentikan", self)
        self.btn_stop.setVisible(False)
        self.btn_stop.clicked.connect(self.stop_analysis)
        action_row.addWidget(self.btn_stop)

        root_layout.addLayout(action_row)

        # 5. Daftar Berkas Keluaran Alat Terpilih
        self.outputs_card = Card(self)
        out_layout = self.outputs_card.layout_container
        out_layout.setContentsMargins(22, 16, 22, 16)
        out_layout.setSpacing(10)

        self.lbl_outputs_section = SectionLabel("BERKAS KELUARAN KOORDINAT", self.outputs_card)
        out_layout.addWidget(self.lbl_outputs_section)

        self.outputs_list_container = QWidget(self.outputs_card)
        self.outputs_list_layout = QVBoxLayout(self.outputs_list_container)
        self.outputs_list_layout.setContentsMargins(0, 0, 0, 0)
        self.outputs_list_layout.setSpacing(6)
        out_layout.addWidget(self.outputs_list_container)

        self.lbl_outputs_empty = QLabel(
            "Belum ada berkas keluaran untuk alat ini.", self.outputs_card
        )
        out_layout.addWidget(self.lbl_outputs_empty)
        self._output_row_widgets: List[QWidget] = []

        root_layout.addWidget(self.outputs_card)

        # 6. Panel LogView
        self.log_view = LogView(self)
        self.log_view.title_label.setText("LOG ANALISIS HASIL")
        self.log_view.text_edit.setMinimumHeight(110)
        root_layout.addWidget(self.log_view)

    def _build_koordinat_form(self) -> QWidget:
        page = QWidget(self.form_stack)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(12)

        lbl_files = QLabel("Berkas yang Dikonversi", page)
        lbl_files.setStyleSheet("font-size: 13px; font-weight: 600;")
        layout.addWidget(lbl_files)

        files_grid = QGridLayout()
        files_grid.setContentsMargins(0, 0, 0, 0)
        files_grid.setHorizontalSpacing(16)
        files_grid.setVerticalSpacing(8)

        self.cb_koord_ortho = CheckBox("Ortho", page)
        self.cb_koord_dsm = CheckBox("DSM", page)
        self.cb_koord_dtm = CheckBox("DTM", page)
        self.cb_koord_pointcloud = CheckBox("Point cloud", page)

        self.koord_file_checkboxes: Dict[str, CheckBox] = {
            "ortho": self.cb_koord_ortho,
            "dsm": self.cb_koord_dsm,
            "dtm": self.cb_koord_dtm,
            "pointcloud": self.cb_koord_pointcloud,
        }
        for cb in self.koord_file_checkboxes.values():
            cb.setCursor(Qt.PointingHandCursor)

        files_grid.addWidget(self.cb_koord_ortho, 0, 0, Qt.AlignLeft)
        files_grid.addWidget(self.cb_koord_dsm, 0, 1, Qt.AlignLeft)
        files_grid.addWidget(self.cb_koord_dtm, 1, 0, Qt.AlignLeft)
        files_grid.addWidget(self.cb_koord_pointcloud, 1, 1, Qt.AlignLeft)
        layout.addLayout(files_grid)

        self.crs_koordinat = CRSSelectorWidget(allow_same_as_project=False, parent=page)
        layout.addWidget(self.crs_koordinat)

        self.geoid_koordinat = GeoidOptionWidget(parent=page)
        layout.addWidget(self.geoid_koordinat)

        layout.addStretch()
        return page

    def _build_kontur_form(self) -> QWidget:
        page = QWidget(self.form_stack)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(12)

        self.source_kontur = DemSourceWidget(parent=page)
        layout.addWidget(self.source_kontur)

        # Interval & Indeks tiap N sejajar
        params_row = QHBoxLayout()
        params_row.setSpacing(12)

        interval_col = QVBoxLayout()
        interval_col.setSpacing(4)
        lbl_int = QLabel("Interval Kontur (m)", page)
        lbl_int.setStyleSheet("font-size: 13px; font-weight: 600;")
        interval_col.addWidget(lbl_int)

        self.combo_interval = NoWheelComboBox(page)
        self.combo_interval.setEditable(True)
        self.combo_interval.setFixedHeight(40)
        self.combo_interval.setSizeAdjustPolicy(
            QComboBox.AdjustToMinimumContentsLengthWithIcon
        )
        self.combo_interval.setMinimumContentsLength(6)
        self.combo_interval.addItems(["0,25", "0,5", "1", "2", "5"])
        self.combo_interval.setCurrentText("1")
        interval_col.addWidget(self.combo_interval)
        params_row.addLayout(interval_col, stretch=1)

        idx_col = QVBoxLayout()
        idx_col.setSpacing(4)
        lbl_idx = QLabel("Indeks Tiap N Garis", page)
        lbl_idx.setStyleSheet("font-size: 13px; font-weight: 600;")
        idx_col.addWidget(lbl_idx)

        self.spin_index_every = NoWheelSpinBox(page)
        self.spin_index_every.setButtonSymbols(QSpinBox.NoButtons)
        self.spin_index_every.setFixedHeight(40)
        self.spin_index_every.setRange(0, 20)
        self.spin_index_every.setValue(5)
        idx_col.addWidget(self.spin_index_every)
        params_row.addLayout(idx_col, stretch=1)

        layout.addLayout(params_row)

        # Penghalusan
        lbl_smooth = QLabel("Penghalusan DEM", page)
        lbl_smooth.setStyleSheet("font-size: 13px; font-weight: 600;")
        layout.addWidget(lbl_smooth)

        self.smooth_segmented = SegmentedControl(
            ["Tidak", "Sedang", "Kuat"], parent=page, default_index=0
        )
        layout.addWidget(self.smooth_segmented)

        # Format keluaran
        lbl_fmt = QLabel("Format Keluaran", page)
        lbl_fmt.setStyleSheet("font-size: 13px; font-weight: 600;")
        layout.addWidget(lbl_fmt)

        fmt_grid = QGridLayout()
        fmt_grid.setContentsMargins(0, 0, 0, 0)
        fmt_grid.setHorizontalSpacing(14)
        fmt_grid.setVerticalSpacing(6)

        self.cb_kontur_dxf = CheckBox("DXF", page)
        self.cb_kontur_shp = CheckBox("SHP", page)
        self.cb_kontur_geojson = CheckBox("GeoJSON", page)
        self.cb_kontur_kml = CheckBox("KML", page)
        self.cb_kontur_gpkg = CheckBox("GPKG", page)

        self.cb_kontur_dxf.setChecked(True)
        self.cb_kontur_shp.setChecked(True)

        self.kontur_format_checkboxes: Dict[str, CheckBox] = {
            "dxf": self.cb_kontur_dxf,
            "shp": self.cb_kontur_shp,
            "geojson": self.cb_kontur_geojson,
            "kml": self.cb_kontur_kml,
            "gpkg": self.cb_kontur_gpkg,
        }
        for cb in self.kontur_format_checkboxes.values():
            cb.setCursor(Qt.PointingHandCursor)

        fmt_grid.addWidget(self.cb_kontur_dxf, 0, 0, Qt.AlignLeft)
        fmt_grid.addWidget(self.cb_kontur_shp, 0, 1, Qt.AlignLeft)
        fmt_grid.addWidget(self.cb_kontur_geojson, 0, 2, Qt.AlignLeft)
        fmt_grid.addWidget(self.cb_kontur_kml, 1, 0, Qt.AlignLeft)
        fmt_grid.addWidget(self.cb_kontur_gpkg, 1, 1, Qt.AlignLeft)
        layout.addLayout(fmt_grid)

        self.crs_kontur = CRSSelectorWidget(allow_same_as_project=True, parent=page)
        layout.addWidget(self.crs_kontur)

        self.geoid_kontur = GeoidOptionWidget(parent=page)
        layout.addWidget(self.geoid_kontur)

        layout.addStretch()
        return page

    def _build_titik_tinggi_form(self) -> QWidget:
        page = QWidget(self.form_stack)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(12)

        self.source_titik = DemSourceWidget(parent=page)
        layout.addWidget(self.source_titik)

        # Jarak antar titik & Desimal sejajar
        params_row = QHBoxLayout()
        params_row.setSpacing(12)

        spacing_col = QVBoxLayout()
        spacing_col.setSpacing(4)
        lbl_sp = QLabel("Jarak titik (m)", page)
        lbl_sp.setStyleSheet("font-size: 13px; font-weight: 600;")
        spacing_col.addWidget(lbl_sp)

        self.entry_spacing = QLineEdit("5", page)
        self.entry_spacing.setFixedHeight(40)
        self.entry_spacing.setPlaceholderText("Contoh: 5 atau 2,5")
        spacing_col.addWidget(self.entry_spacing)
        params_row.addLayout(spacing_col, stretch=1)

        dec_col = QVBoxLayout()
        dec_col.setSpacing(4)
        lbl_dec = QLabel("Desimal", page)
        lbl_dec.setStyleSheet("font-size: 13px; font-weight: 600;")
        dec_col.addWidget(lbl_dec)

        self.spin_decimals = NoWheelSpinBox(page)
        self.spin_decimals.setButtonSymbols(QSpinBox.NoButtons)
        self.spin_decimals.setFixedHeight(40)
        self.spin_decimals.setRange(0, 3)
        self.spin_decimals.setValue(2)
        dec_col.addWidget(self.spin_decimals)
        params_row.addLayout(dec_col, stretch=1)

        layout.addLayout(params_row)

        # Format keluaran DXF / CSV
        lbl_fmt = QLabel("Format Keluaran", page)
        lbl_fmt.setStyleSheet("font-size: 13px; font-weight: 600;")
        layout.addWidget(lbl_fmt)

        fmt_row = QHBoxLayout()
        fmt_row.setContentsMargins(0, 0, 0, 0)
        fmt_row.setSpacing(18)

        self.cb_titik_dxf = CheckBox("DXF", page)
        self.cb_titik_csv = CheckBox("CSV", page)
        self.cb_titik_dxf.setChecked(True)
        self.cb_titik_csv.setChecked(True)
        self.cb_titik_dxf.setCursor(Qt.PointingHandCursor)
        self.cb_titik_csv.setCursor(Qt.PointingHandCursor)

        self.titik_format_checkboxes: Dict[str, CheckBox] = {
            "dxf": self.cb_titik_dxf,
            "csv": self.cb_titik_csv,
        }

        fmt_row.addWidget(self.cb_titik_dxf)
        fmt_row.addWidget(self.cb_titik_csv)
        fmt_row.addStretch()
        layout.addLayout(fmt_row)

        self.crs_titik = CRSSelectorWidget(allow_same_as_project=True, parent=page)
        layout.addWidget(self.crs_titik)

        self.geoid_titik = GeoidOptionWidget(parent=page)
        layout.addWidget(self.geoid_titik)

        layout.addStretch()
        return page

    def _all_checkboxes(self) -> List[CheckBox]:
        return [
            *self.koord_file_checkboxes.values(),
            *self.kontur_format_checkboxes.values(),
            *self.titik_format_checkboxes.values(),
        ]

    def _crs_widget_for_tool(self, tool_key: str) -> Optional[CRSSelectorWidget]:
        if tool_key == "koordinat":
            return self.crs_koordinat
        if tool_key == "kontur":
            return self.crs_kontur
        if tool_key == "titik_tinggi":
            return self.crs_titik
        return None

    # =========================================================================
    # PEMUATAN KONTEKS PROYEK, KUALITAS, & BERKAS KELUARAN
    # =========================================================================

    def _on_project_combo_changed(self, _index: int) -> None:
        proj_name = self.combo_project.currentData()
        self._load_project_context(proj_name)

    def _on_tool_switched(self, index: int, _label: str) -> None:
        if 0 <= index < len(TOOL_KEYS):
            self._active_tool_key = TOOL_KEYS[index]
            self.form_stack.setCurrentIndex(index)
            self._clear_inline_error()
            self._refresh_output_files()

    def _load_project_context(self, proj_name: Optional[str]) -> None:
        project_changed = proj_name != self._loaded_project_name
        self._loaded_project_name = proj_name

        loc: Optional[Tuple[float, float]] = None
        if not proj_name:
            self._result_files = {k: None for k in self.result_pills}
            self._quality_summary = {}
            self._report_pdf_path = None
            suggested: List[int] = []
        elif self.is_demo_mode:
            self._result_files = {
                "ortho": f"<demo>/{proj_name}/odm_orthophoto/odm_orthophoto.tif",
                "dsm": f"<demo>/{proj_name}/odm_dem/dsm.tif",
                "dtm": f"<demo>/{proj_name}/odm_dem/dtm.tif",
                "pointcloud": f"<demo>/{proj_name}/odm_georeferencing/odm_georeferenced_model.laz",
                "laporan": f"<demo>/{proj_name}/odm_report/report.pdf",
                "statistik": f"<demo>/{proj_name}/odm_report/stats.json",
            }
            self._quality_summary = dict(DEMO_SUMMARY)
            self._report_pdf_path = self._result_files["laporan"]
            loc = DEMO_LOCATION
            suggested = self._compute_suggested_codes(loc)
        else:
            try:
                self._result_files = postproc.list_result_files(self.workspace_dir, proj_name)
            except postproc.PostprocError:
                self._result_files = {k: None for k in self.result_pills}
            self._quality_summary = laporan_kualitas.baca_ringkasan(
                self.workspace_dir, proj_name
            )
            self._report_pdf_path = laporan_kualitas.path_laporan_pdf(
                self.workspace_dir, proj_name
            )
            loc = koordinat.lokasi_proyek(self.workspace_dir, proj_name)
            suggested = self._compute_suggested_codes(loc)

        self._project_location = loc

        # Update result pills
        for key, pill in self.result_pills.items():
            pill.set_status("ok" if self._result_files.get(key) else "neutral")

        # Update Koordinat checkboxes
        for key, cb in self.koord_file_checkboxes.items():
            avail = bool(self._result_files.get(key))
            cb.setEnabled(avail and not self._busy)
            if not avail:
                cb.setChecked(False)
            elif project_changed:
                cb.setChecked(True)

        # Update DEM sources (Kontur & Titik Tinggi)
        has_dtm = bool(self._result_files.get("dtm"))
        has_dsm = bool(self._result_files.get("dsm"))
        self.source_kontur.update_availability(
            has_dtm, has_dsm, project_changed=project_changed, inputs_enabled=not self._busy
        )
        self.source_titik.update_availability(
            has_dtm, has_dsm, project_changed=project_changed, inputs_enabled=not self._busy
        )

        # Update CRS suggestions & lokasi proyek
        for crs_w in (self.crs_koordinat, self.crs_kontur, self.crs_titik):
            crs_w.update_suggestions(suggested, project_changed=project_changed)
            crs_w.set_location(loc)

        # Update GCP warnings
        ada_gcp = self._quality_summary.get("ada_gcp") is True
        for geo_w in (self.geoid_koordinat, self.geoid_kontur, self.geoid_titik):
            geo_w.set_ada_gcp(ada_gcp)

        # Update Right Card (Quality summary & buttons)
        self._render_quality_rows()
        self._update_right_buttons()

        # Update Output files list & Run button
        self._refresh_output_files()
        self.btn_run.setEnabled(bool(proj_name) and not self._busy)

    def _compute_suggested_codes(
        self, loc: Optional[Tuple[float, float]]
    ) -> List[int]:
        if not loc:
            return []
        lon, lat = loc
        codes: List[int] = []
        tm3 = koordinat.saran_tm3(lon)
        if tm3 is not None:
            codes.append(tm3)
        try:
            utm = koordinat.saran_utm(lon, lat)
            if utm not in codes:
                codes.append(utm)
        except ValueError:
            pass
        return codes

    def _render_quality_rows(self) -> None:
        for w in self._quality_row_widgets:
            self.quality_box_layout.removeWidget(w)
            w.hide()
            w.setParent(None)
            w.deleteLater()
        self._quality_row_widgets.clear()

        theme = THEMES.get(self.current_theme, THEMES["dark"])
        rows = laporan_kualitas.format_ringkasan(self._quality_summary)
        self.lbl_quality_empty.setVisible(len(rows) == 0)

        for label_text, value_text in rows:
            row_widget = QWidget(self.quality_box)
            r_layout = QHBoxLayout(row_widget)
            r_layout.setContentsMargins(0, 1, 0, 1)
            r_layout.setSpacing(8)

            lbl_k = QLabel(label_text, row_widget)
            lbl_k.setStyleSheet(f"font-size: 12px; color: {theme['muted']};")
            lbl_v = QLabel(value_text, row_widget)
            lbl_v.setStyleSheet(
                f"font-size: 13px; font-weight: 600; color: {theme['teks']};"
            )
            lbl_v.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

            r_layout.addWidget(lbl_k)
            r_layout.addStretch()
            r_layout.addWidget(lbl_v)

            self.quality_box_layout.addWidget(row_widget)
            self._quality_row_widgets.append(row_widget)

    def _update_right_buttons(self) -> None:
        if self._report_pdf_path:
            self.btn_open_report.setEnabled(True)
            self.btn_open_report.setToolTip("Buka laporan kualitas PDF (report.pdf)")
        else:
            self.btn_open_report.setEnabled(False)
            self.btn_open_report.setToolTip(
                "Laporan kualitas (report.pdf) tidak tersedia untuk proyek ini."
            )

        out_dir = self._get_project_postproc_dir()
        if self.is_demo_mode:
            has_any_demo = any(bool(v) for v in self._demo_outputs.values())
            self.btn_open_output_folder.setEnabled(has_any_demo)
            self.btn_open_output_folder.setToolTip(
                "Buka folder hasil analisis (odm_studio)"
                if has_any_demo
                else "Folder hasil analisis belum dibuat."
            )
        else:
            exists = bool(out_dir and os.path.isdir(out_dir))
            self.btn_open_output_folder.setEnabled(exists)
            self.btn_open_output_folder.setToolTip(
                f"Buka folder {out_dir}"
                if exists
                else "Folder hasil analisis (odm_studio) belum tersedia."
            )

    def _get_project_postproc_dir(self) -> Optional[str]:
        proj_name = self.combo_project.currentData()
        if not proj_name:
            return None
        return os.path.join(self.workspace_dir, proj_name, postproc.POSTPROC_DIR)

    def _refresh_output_files(self, tool_key: Optional[str] = None) -> None:
        active_key = tool_key or self._active_tool_key
        self.lbl_outputs_section.setText(
            f"BERKAS KELUARAN {TOOL_LABELS[active_key].upper()}"
        )

        items: List[Tuple[str, str]] = []
        proj_name = self.combo_project.currentData()

        if proj_name:
            if self.is_demo_mode:
                items = list(self._demo_outputs.get(active_key, []))[:12]
            else:
                tool_dir = os.path.join(
                    self.workspace_dir, proj_name, postproc.POSTPROC_DIR, active_key
                )
                if os.path.isdir(tool_dir):
                    candidates: List[Tuple[float, str, int]] = []
                    try:
                        for entry in os.listdir(tool_dir):
                            if entry.startswith("."):
                                continue
                            full_path = os.path.join(tool_dir, entry)
                            if os.path.isfile(full_path):
                                try:
                                    st = os.stat(full_path)
                                    candidates.append((st.st_mtime, entry, st.st_size))
                                except OSError:
                                    continue
                    except OSError:
                        pass
                    candidates.sort(key=lambda t: (-t[0], t[1]))
                    for _mtime, name, size in candidates[:12]:
                        items.append((name, format_file_size(size)))

        self._output_file_items = items
        self._render_output_rows()

    def _render_output_rows(self) -> None:
        for w in self._output_row_widgets:
            self.outputs_list_layout.removeWidget(w)
            w.hide()
            w.setParent(None)
            w.deleteLater()
        self._output_row_widgets.clear()

        theme = THEMES.get(self.current_theme, THEMES["dark"])
        self.lbl_outputs_empty.setVisible(len(self._output_file_items) == 0)

        for name, size_str in self._output_file_items:
            row = QFrame(self.outputs_list_container)
            row.setObjectName("stat_card")
            row.setAttribute(Qt.WA_StyledBackground, True)
            r_layout = QHBoxLayout(row)
            r_layout.setContentsMargins(12, 7, 12, 7)
            r_layout.setSpacing(12)

            lbl_name = QLabel(name, row)
            lbl_name.setStyleSheet(
                f"font-family: 'JetBrains Mono', Consolas, monospace; font-size: 12px; font-weight: 500; color: {theme['teks']};"
            )
            lbl_size = QLabel(size_str, row)
            lbl_size.setStyleSheet(f"font-size: 12px; color: {theme['muted']};")

            r_layout.addWidget(lbl_name, stretch=1)
            r_layout.addWidget(lbl_size)

            self.outputs_list_layout.addWidget(row)
            self._output_row_widgets.append(row)

    # =========================================================================
    # PEMBANGUNAN & VALIDASI PARAMETER FORM
    # =========================================================================

    def build_current_params(self) -> Tuple[str, str, Dict[str, Any]]:
        """
        Memvalidasi form alat aktif dan mengembalikan (tool_key, script_name, params_dict).
        Melempar postproc.PostprocError bila ada masukan tidak valid.
        """
        tool_key = self._active_tool_key
        script_name = TOOL_SCRIPTS[tool_key]

        if tool_key == "koordinat":
            berkas = [
                k
                for k, cb in self.koord_file_checkboxes.items()
                if cb.isEnabled() and cb.isChecked()
            ]
            if not berkas:
                raise postproc.PostprocError(
                    "Pilih minimal satu berkas hasil yang akan dikonversi."
                )
            epsg = self.crs_koordinat.get_epsg()
            if epsg is None:
                raise postproc.PostprocError("Pilih sistem koordinat tujuan terlebih dahulu.")
            params: Dict[str, Any] = {
                "berkas": berkas,
                "epsg": epsg,
                "geoid": self.geoid_koordinat.isChecked(),
            }
            return tool_key, script_name, params

        if tool_key == "kontur":
            sumber = self.source_kontur.selected_source()
            if not sumber:
                raise postproc.PostprocError(
                    "Berkas DEM sumber (DTM/DSM) tidak tersedia pada proyek ini."
                )
            interval = parse_positive_float(
                self.combo_interval.currentText(), "Interval kontur"
            )
            indeks_tiap = int(self.spin_index_every.value())
            smooth_map = {0: "tidak", 1: "sedang", 2: "kuat"}
            penghalusan = smooth_map.get(self.smooth_segmented.selected_index, "tidak")
            formats = [
                fmt
                for fmt, cb in self.kontur_format_checkboxes.items()
                if cb.isChecked()
            ]
            if not formats:
                raise postproc.PostprocError(
                    "Pilih minimal satu format keluaran untuk garis kontur."
                )
            epsg = self.crs_kontur.get_epsg()
            params = {
                "sumber": sumber,
                "epsg": epsg,
                "geoid": self.geoid_kontur.isChecked(),
                "interval": interval,
                "offset": 0.0,
                "indeks_tiap": indeks_tiap,
                "penghalusan": penghalusan,
                "format": formats,
            }
            return tool_key, script_name, params

        if tool_key == "titik_tinggi":
            sumber = self.source_titik.selected_source()
            if not sumber:
                raise postproc.PostprocError(
                    "Berkas DEM sumber (DTM/DSM) tidak tersedia pada proyek ini."
                )
            jarak = parse_positive_float(
                self.entry_spacing.text(), "Jarak antar titik"
            )
            desimal = int(self.spin_decimals.value())
            formats = [
                fmt
                for fmt, cb in self.titik_format_checkboxes.items()
                if cb.isChecked()
            ]
            if not formats:
                raise postproc.PostprocError(
                    "Pilih minimal satu format keluaran untuk titik tinggi."
                )
            epsg = self.crs_titik.get_epsg()
            params = {
                "sumber": sumber,
                "epsg": epsg,
                "geoid": self.geoid_titik.isChecked(),
                "jarak": jarak,
                "desimal": desimal,
                "format": formats,
            }
            return tool_key, script_name, params

        raise postproc.PostprocError(f"Alat analisis tidak dikenal: {tool_key}")

    # =========================================================================
    # STATUS & KONTROL INPUT
    # =========================================================================

    def _show_inline_error(self, message: str) -> None:
        self.lbl_inline_error.setText(message)
        self.error_box.setVisible(True)

    def _clear_inline_error(self) -> None:
        self.lbl_inline_error.clear()
        self.error_box.setVisible(False)

    def _set_busy(self, busy: bool) -> None:
        busy_bool = bool(busy)
        if self._busy != busy_bool:
            self._busy = busy_bool
            self.busy_changed.emit(self._busy)

    def set_page_state(self, state: str) -> None:
        """Mengatur status halaman: ready | running | success | failed | stopped."""
        self.current_state = state
        if state == "running":
            self.status_pill.set_status("ok", "Sedang berjalan")
            self._set_inputs_enabled(False)
            self.btn_run.setEnabled(False)
            self.btn_stop.setVisible(True)
            self.btn_stop.setEnabled(True)
        elif state == "success":
            self.status_pill.set_status("ok", "Selesai")
            self._set_inputs_enabled(True)
            self.btn_run.setEnabled(bool(self.combo_project.currentData()))
            self.btn_stop.setVisible(False)
        elif state == "failed":
            self.status_pill.set_status("danger", "Gagal")
            self._set_inputs_enabled(True)
            self.btn_run.setEnabled(bool(self.combo_project.currentData()))
            self.btn_stop.setVisible(False)
        elif state == "stopped":
            self.status_pill.set_status("warn", "Dihentikan")
            self._set_inputs_enabled(True)
            self.btn_run.setEnabled(bool(self.combo_project.currentData()))
            self.btn_stop.setVisible(False)
        else:
            self.status_pill.set_status("info", "Siap")
            self._set_inputs_enabled(True)
            self.btn_run.setEnabled(bool(self.combo_project.currentData()))
            self.btn_stop.setVisible(False)

    def _set_inputs_enabled(self, enabled: bool) -> None:
        has_proj = bool(self.combo_project.currentData())
        self.combo_project.setEnabled(enabled and has_proj)
        self.tool_segmented.setEnabled(enabled)

        for key, cb in self.koord_file_checkboxes.items():
            cb.setEnabled(enabled and bool(self._result_files.get(key)))
        self.crs_koordinat.set_inputs_enabled(enabled)
        self.geoid_koordinat.set_inputs_enabled(enabled)

        self.source_kontur.set_inputs_enabled(enabled)
        self.combo_interval.setEnabled(enabled)
        self.spin_index_every.setEnabled(enabled)
        self.smooth_segmented.setEnabled(enabled)
        for cb in self.kontur_format_checkboxes.values():
            cb.setEnabled(enabled)
        self.crs_kontur.set_inputs_enabled(enabled)
        self.geoid_kontur.set_inputs_enabled(enabled)

        self.source_titik.set_inputs_enabled(enabled)
        self.entry_spacing.setEnabled(enabled)
        self.spin_decimals.setEnabled(enabled)
        for cb in self.titik_format_checkboxes.values():
            cb.setEnabled(enabled)
        self.crs_titik.set_inputs_enabled(enabled)
        self.geoid_titik.set_inputs_enabled(enabled)

    # =========================================================================
    # EKSEKUSI TUGAS, PEMERIKSAAN PRASYARAT, & PENGHENTIAN
    # =========================================================================

    def _append_log(self, line: str, level: Optional[str] = None) -> None:
        """Menulis baris ke LogView tanpa menggandakan awalan [INFO]/[WARN]/[ERROR]."""
        clean = log_parser.strip_ansi(line).rstrip()
        if not clean:
            return
        parsed_level: Optional[str] = None
        body = clean
        match = _LEADING_LOG_LEVEL_RE.match(clean.lstrip())
        if match:
            tag = match.group(1).upper()
            parsed_level = "WARN" if tag == "WARNING" else tag
            rest = match.group(2).strip()
            if rest:
                body = rest
        resolved_level = level if level is not None else parsed_level
        self.log_view.append_log_line(body, level=resolved_level)

    def start_analysis(self) -> None:
        """Memvalidasi masukan lalu memulai pemeriksaan prasyarat dan eksekusi di background."""
        if self._busy:
            return

        if self._is_other_busy is not None and self._is_other_busy():
            self._show_inline_error(
                "Tidak dapat menjalankan analisis saat proses ODM sedang berjalan. "
                "Tunggu hingga proses ODM selesai atau hentikan terlebih dahulu."
            )
            return

        proj_name = self.combo_project.currentData()
        if not proj_name:
            self._show_inline_error("Pilih proyek selesai terlebih dahulu.")
            return

        try:
            tool_key, script_name, params = self.build_current_params()
        except postproc.PostprocError as exc:
            self._show_inline_error(str(exc))
            return

        crs_widget = self._crs_widget_for_tool(tool_key)
        zone_warning = crs_widget.get_zone_warning() if crs_widget is not None else None
        if zone_warning:
            reply = QMessageBox.question(
                self,
                "Periksa Zona Koordinat",
                f"{zone_warning}\n\nTetap lanjutkan?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if reply != QMessageBox.Yes:
                return

        self._clear_inline_error()
        self.log_view.clear()
        self._last_tagged_error_line = ""
        self._last_any_error_line = ""
        self._stop_requested = False
        stop_event = threading.Event()
        self._stop_event = stop_event
        self._active_run_id += 1
        run_id = self._active_run_id
        self._running_tool_key = tool_key
        self._active_project_name = proj_name

        if self.is_demo_mode:
            self._start_demo_run(tool_key, proj_name, params)
            return

        self._in_preflight = True
        self._set_busy(True)
        self.set_page_state("running")
        self._append_log(
            "Memeriksa kesiapan Docker, image ODM, dan pustaka pascapemrosesan...",
            level="INFO",
        )

        workspace_dir = self.workspace_dir

        def _preflight_worker():
            result = self._run_preflight_checks(
                workspace_dir=workspace_dir,
                proj_name=proj_name,
                script_name=script_name,
                params=params,
                stop_event=stop_event,
            )
            try:
                self.signals.sig_preflight_done.emit(run_id, result)
            except RuntimeError:
                pass

        threading.Thread(target=_preflight_worker, daemon=True).start()

    def _run_preflight_checks(
        self,
        workspace_dir: str,
        proj_name: str,
        script_name: str,
        params: Dict[str, Any],
        stop_event: threading.Event,
    ) -> Dict[str, Any]:
        """Menjalankan seluruh pemeriksaan pemblokir di thread pekerja (tidak menyentuh UI)."""
        if stop_event.is_set():
            return {"stopped": True}

        doc = odm_engine.check_docker_status()
        if stop_event.is_set():
            return {"stopped": True}
        if not doc.get("running"):
            return {
                "error": (
                    "Docker belum berjalan. Nyalakan Docker Desktop terlebih dahulu "
                    "lalu coba lagi."
                )
            }

        gpu = odm_engine.check_gpu_info()
        if stop_event.is_set():
            return {"stopped": True}

        use_gpu = odm_engine.decide_use_gpu(
            bool(gpu.get("has_nvidia")), config.get_force_cpu()
        )
        preferred_image = odm_engine.get_odm_image_name(use_gpu)
        fallback_image = odm_engine.get_odm_image_name(not use_gpu)

        chosen_image: Optional[str] = None
        fallback_used = False
        if odm_engine.check_odm_image(preferred_image):
            chosen_image = preferred_image
        elif not stop_event.is_set() and odm_engine.check_odm_image(fallback_image):
            chosen_image = fallback_image
            fallback_used = True

        if stop_event.is_set():
            return {"stopped": True}
        if not chosen_image:
            return {
                "error": (
                    "Image ODM belum tersedia di Docker lokal. "
                    "Unduh image opendronemap/odm terlebih dahulu."
                )
            }

        try:
            postproc.install_scripts(workspace_dir, proj_name)
        except (postproc.PostprocError, OSError) as exc:
            return {"error": f"Gagal menyiapkan skrip pascapemrosesan: {exc}"}

        if stop_event.is_set():
            return {"stopped": True}

        with _IMAGE_CAPABILITY_LOCK:
            cached_info = _IMAGE_CAPABILITY_CACHE.get(chosen_image)

        if cached_info is None:
            check_res = self._run_capability_check(
                workspace_dir, proj_name, chosen_image, stop_event=stop_event
            )
            if stop_event.is_set() or check_res is None:
                return {"stopped": True}
            if not check_res.get("ok"):
                detail = check_res.get("last_line") or ""
                msg = "Pemeriksaan image ODM gagal dijalankan"
                if detail:
                    msg = f"{msg}: {detail}"
                else:
                    msg = f"{msg}."
                return {"error": msg}
            info = check_res["info"]
            if not postproc.is_image_capable(info):
                return {
                    "error": (
                        f"Image {chosen_image} terlalu lama atau tidak memiliki GDAL, NumPy, "
                        "dan pyproj. Perbarui image ODM lalu coba lagi."
                    )
                }
            with _IMAGE_CAPABILITY_LOCK:
                _IMAGE_CAPABILITY_CACHE[chosen_image] = info
        else:
            info = cached_info

        if stop_event.is_set():
            return {"stopped": True}

        if not postproc.is_image_capable(info):
            return {
                "error": (
                    f"Image {chosen_image} terlalu lama atau tidak memiliki GDAL, NumPy, "
                    "dan pyproj. Perbarui image ODM lalu coba lagi."
                )
            }

        try:
            cmd_list = postproc.build_job_command(
                workspace_dir=workspace_dir,
                proj_name=proj_name,
                script_name=script_name,
                params=params,
                image=chosen_image,
            )
        except postproc.PostprocError as exc:
            return {"error": str(exc)}

        if stop_event.is_set():
            return {"stopped": True}

        return {
            "ok": True,
            "image": chosen_image,
            "fallback_used": fallback_used,
            "cmd_list": cmd_list,
        }

    def _run_capability_check(
        self,
        workspace_dir: str,
        proj_name: str,
        image: str,
        stop_event: Optional[threading.Event] = None,
    ) -> Optional[Dict[str, Any]]:
        """Menjalankan cek.py di container sekali untuk memeriksa ketersediaan GDAL/NumPy/pyproj."""
        active_stop = stop_event or self._stop_event
        cname = postproc.generate_post_container_name(f"cek_{proj_name}")
        cmd = postproc.build_job_command(
            workspace_dir=workspace_dir,
            proj_name=proj_name,
            script_name="cek.py",
            params={},
            image=image,
            container_name=cname,
        )
        lines: List[str] = []
        proc = None
        retcode: Optional[int] = None
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                **config.get_silent_kwargs(),
            )
            with self._check_lock:
                self._check_proc = proc
                self._check_container_name = cname

            if proc.stdout is not None:
                for line in iter(proc.stdout.readline, ""):
                    if active_stop.is_set():
                        break
                    clean = line.strip()
                    if clean:
                        lines.append(clean)
                proc.stdout.close()
            retcode = proc.wait()
        except Exception as exc:
            if active_stop.is_set():
                return None
            last_line = lines[-1] if lines else str(exc).strip()
            return {"ok": False, "last_line": last_line}
        finally:
            with self._check_lock:
                if self._check_proc is proc:
                    self._check_proc = None
                    self._check_container_name = None

        if active_stop.is_set():
            return None
        if retcode != 0:
            last_line = lines[-1] if lines else f"Kode keluar {retcode}"
            return {"ok": False, "last_line": last_line}
        parsed = postproc.parse_check_output(lines)
        if not parsed:
            last_line = lines[-1] if lines else ""
            return {"ok": False, "last_line": last_line}
        return {"ok": True, "info": parsed}

    def _abort_check_process(self) -> None:
        """Menghentikan subprocess/container cek.py yang mungkin masih berjalan."""
        with self._check_lock:
            proc = self._check_proc
            cname = self._check_container_name
        if cname:
            try:
                subprocess.run(
                    ["docker", "kill", cname],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=10,
                    **config.get_silent_kwargs(),
                )
            except Exception:
                pass
        if proc is not None:
            try:
                proc.terminate()
            except Exception:
                pass

    def _on_preflight_done(self, run_id: int, result: Dict[str, Any]) -> None:
        if run_id != self._active_run_id:
            return
        self._in_preflight = False

        if self._stop_requested or result.get("stopped"):
            self._running_tool_key = None
            self._set_busy(False)
            self.set_page_state("stopped")
            self._append_log(
                "Analisis dihentikan sebelum proses dijalankan.", level="WARN"
            )
            return

        if not result.get("ok"):
            err_msg = result.get("error") or "Pemeriksaan prasyarat analisis gagal."
            self._running_tool_key = None
            self._set_busy(False)
            self.set_page_state("failed")
            self._show_inline_error(err_msg)
            self._append_log(err_msg, level="ERROR")
            self.run_finished.emit("failed", "Analisis Hasil gagal", err_msg)
            return

        image = result["image"]
        if result.get("fallback_used"):
            self._append_log(
                f"Image pilihan utama tidak terpasang; memakai image cadangan {image}.",
                level="INFO",
            )

        run_tool_key = self._running_tool_key or self._active_tool_key
        tool_label = TOOL_LABELS.get(run_tool_key, run_tool_key)
        self._append_log(
            f"Menjalankan {tool_label} pada proyek '{self._active_project_name}' ({image})...",
            level="INFO",
        )

        self.runner.start(
            cmd_list=result["cmd_list"],
            on_line=lambda line: self.signals.sig_log.emit(line),
            on_finish=lambda ret: self.signals.sig_finished.emit(run_id, ret),
        )

    def _on_log_received(self, line: str) -> None:
        self._append_log(line)
        clean = line.strip()
        lower = clean.lower()
        if "[error]" in lower:
            self._last_tagged_error_line = clean
        elif "error" in lower or "fatal" in lower or "exception" in lower:
            self._last_any_error_line = clean

    def _on_process_finished(self, run_id: int, exit_code: int) -> None:
        if run_id != self._active_run_id:
            return

        self._in_preflight = False
        self._set_busy(False)
        run_tool_key = self._running_tool_key or self._active_tool_key
        self._running_tool_key = None
        tool_label = TOOL_LABELS.get(run_tool_key, run_tool_key)
        proj_label = self._active_project_name or "Proyek"

        if self._stop_requested:
            self.set_page_state("stopped")
            self._append_log("Proses analisis telah dihentikan.", level="WARN")
            self._refresh_output_files(run_tool_key)
            self._update_right_buttons()
            return

        if exit_code == 0:
            self._clear_inline_error()
            self.set_page_state("success")
            self._append_log(
                f"{tool_label} selesai dengan kode keluar 0.", level="INFO"
            )
            self._refresh_output_files(run_tool_key)
            self._update_right_buttons()
            self.run_finished.emit(
                "success",
                "Analisis Hasil selesai",
                f"{tool_label} untuk proyek {proj_label} selesai diproses.",
            )
        else:
            err_msg = (
                self._last_tagged_error_line
                or self._last_any_error_line
                or f"Proses analisis gagal dengan kode keluar {exit_code}."
            )
            self.set_page_state("failed")
            self._show_inline_error(err_msg)
            self._append_log(
                f"{tool_label} gagal dengan kode keluar {exit_code}.", level="ERROR"
            )
            self._refresh_output_files(run_tool_key)
            self._update_right_buttons()
            self.run_finished.emit(
                "failed",
                "Analisis Hasil gagal",
                f"{tool_label} pada proyek {proj_label} gagal (kode keluar {exit_code}).",
            )

    def stop_analysis(self) -> None:
        """Menghentikan tugas analisis yang sedang memeriksa prasyarat atau sedang berjalan."""
        if not self._busy:
            return

        self._stop_requested = True
        self._stop_event.set()
        self.btn_stop.setEnabled(False)

        if self.is_demo_mode:
            self._demo_timer.stop()
            self._running_tool_key = None
            self._set_busy(False)
            self.set_page_state("stopped")
            self._append_log("Simulasi analisis dihentikan.", level="WARN")
            return

        if self._in_preflight:
            # Batalkan pemeriksaan yang masih berjalan; job tidak akan pernah dimulai
            self._in_preflight = False
            self._running_tool_key = None
            self._active_run_id += 1
            self._set_busy(False)
            self.set_page_state("stopped")
            self._append_log(
                "Pemeriksaan prasyarat dihentikan oleh pengguna.", level="WARN"
            )
            threading.Thread(target=self._abort_check_process, daemon=True).start()
            return

        self._append_log("Menghentikan container analisis...", level="WARN")
        run_id = self._active_run_id

        def _stop_worker():
            was_running = self.runner.is_running()
            self.runner.stop(on_log=lambda line: self.signals.sig_log.emit(line))
            if not was_running:
                try:
                    self.signals.sig_finished.emit(run_id, -9)
                except RuntimeError:
                    pass

        threading.Thread(target=_stop_worker, daemon=True).start()

    # =========================================================================
    # MODE DEMO (TANPA DOCKER / AKSES BERKAS)
    # =========================================================================

    def _start_demo_run(
        self, tool_key: str, proj_name: str, params: Dict[str, Any]
    ) -> None:
        self._demo_tool_key = tool_key
        self._demo_params = dict(params)
        tool_label = TOOL_LABELS[tool_key]
        self._demo_lines = [
            f"Mode demo: memulai simulasi {tool_label} untuk proyek {proj_name}...",
            "Memvalidasi berkas masukan dan parameter...",
            f"Memproses data {tool_label.lower()}...",
            f"Simulasi {tool_label} selesai.",
        ]
        self._demo_idx = 0
        self._set_busy(True)
        self.set_page_state("running")
        self._demo_timer.start()

    def _on_demo_tick(self) -> None:
        if self._stop_requested:
            self._demo_timer.stop()
            return
        if self._demo_idx < len(self._demo_lines):
            self._append_log(self._demo_lines[self._demo_idx], level="INFO")
            self._demo_idx += 1
            return

        self._demo_timer.stop()
        tool_key = getattr(
            self, "_demo_tool_key", self._running_tool_key or self._active_tool_key
        )
        self._running_tool_key = None
        params = getattr(self, "_demo_params", {})
        self._demo_outputs[tool_key] = self._build_demo_output_names(tool_key, params)
        self._set_busy(False)
        self.set_page_state("success")
        self._refresh_output_files(tool_key)
        self._update_right_buttons()
        self.run_finished.emit(
            "success",
            "Analisis Hasil selesai",
            f"Simulasi {TOOL_LABELS[tool_key]} untuk {DEMO_PROJECT_NAME} selesai.",
        )

    def _build_demo_output_names(
        self, tool_key: str, params: Dict[str, Any]
    ) -> List[Tuple[str, str]]:
        epsg = params.get("epsg")
        geoid = bool(params.get("geoid"))
        suf = (f"_EPSG{epsg}" if epsg else "") + ("_EGM2008" if geoid else "")
        if tool_key == "koordinat":
            berkas = params.get("berkas") or ["ortho", "dtm"]
            out: List[Tuple[str, str]] = []
            for b in berkas:
                ext = ".laz" if b == "pointcloud" else ".tif"
                b_suf = f"_EPSG{epsg}" + ("_EGM2008" if geoid and b != "ortho" else "")
                size = "18,40 MB" if b == "ortho" else "4,20 MB"
                out.append((f"{b}{b_suf}{ext}", size))
            return out
        if tool_key == "kontur":
            sumber = params.get("sumber", "dtm")
            iv = str(params.get("interval", 1)).rstrip("0").rstrip(".")
            fmts = params.get("format") or ["dxf", "shp"]
            return [(f"kontur_{sumber}_{iv}m{suf}.{f}", "1,85 MB") for f in fmts]
        sumber = params.get("sumber", "dtm")
        jarak = str(params.get("jarak", 5)).rstrip("0").rstrip(".")
        fmts = params.get("format") or ["dxf", "csv"]
        return [(f"titik_{sumber}_{jarak}m{suf}.{f}", "640,0 KB") for f in fmts]

    # =========================================================================
    # AKSI BUKA BERKAS / FOLDER
    # =========================================================================

    def _open_path_in_os(self, path: str) -> None:
        if self.is_demo_mode:
            self._append_log(
                f"Mode demo: membuka {os.path.basename(path)}", level="INFO"
            )
            return
        if not path or not os.path.exists(path):
            return
        if hasattr(os, "startfile"):
            os.startfile(path)
        else:
            subprocess.Popen(["xdg-open", path])

    def open_quality_report(self) -> None:
        """Membuka berkas report.pdf proyek aktif."""
        if self._report_pdf_path:
            self._open_path_in_os(self._report_pdf_path)

    def open_output_folder(self) -> None:
        """Membuka folder <proyek>/odm_studio."""
        out_dir = self._get_project_postproc_dir()
        if out_dir:
            self._open_path_in_os(out_dir)
