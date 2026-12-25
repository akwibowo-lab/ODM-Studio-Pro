"""
Halaman Proses ODM (PySide6) untuk ODM Studio Pro.
Sesuai spesifikasi docs/design/DESIGN.md:
- Lima kondisi: Siap, Sedang Berjalan, Selesai, Gagal, Dihentikan.
- Kolom kiri: Konfigurasi Proyek & Preset/Kustom, Toggle Shutdown.
- Kolom kanan: Checklist Kesiapan / Monitor Tahapan & Sumber Daya / Ringkasan Hasil.
- Bawah: LogView terintegrasi dengan filter, salin, simpan, collapsible.
- Threading aman via Qt Signal (zero UI touch from worker threads).
"""

import os
import subprocess
import threading
import time
from typing import Optional, Dict, Any, List, Callable

from PySide6.QtCore import Qt, QObject, Signal, QTimer
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

import config
from log_parser import stage_index, calculate_stage_fills, STAGE_NAMES
import odm_engine
from odm_engine import (
    PRESET_OPTIONS,
    build_odm_command,
    ODMProcessRunner,
    trigger_system_shutdown,
    cancel_system_shutdown,
)
import photo_validator
from batch_queue import (
    BatchQueue,
    QueueItem,
    STATUS_FAILED,
    STATUS_LABELS,
    STATUS_PENDING,
    STATUS_RUNNING,
    STATUS_SKIPPED,
    STATUS_STOPPED,
    STATUS_SUCCESS,
)
from eta_estimator import ETAEstimator, format_eta
import projects
from projects import list_projects, count_photos, find_kmz_file
from system_monitor import SystemMonitorWorker
from ui.widgets import (
    Card,
    DangerButton,
    LogView,
    NoWheelComboBox,
    PresetCard,
    PrimaryButton,
    SecondaryButton,
    SectionLabel,
    SegmentedControl,
    ShutdownBanner,
    StatCardWithBar,
    StatusPill,
    StepBar,
    ToggleSwitch,
)


class ProcessSignals(QObject):
    """Sinyal Qt thread-safe untuk mengalirkan event dari worker thread ke UI."""
    sig_log = Signal(str)
    sig_progress = Signal(float, str)
    sig_finished = Signal(int)
    sig_stats = Signal(dict)
    sig_kmz_done = Signal(str, int)
    sig_validation_done = Signal(str, object)  # (nama proyek, ValidationReport)
    sig_checks_done = Signal(dict)


class ProcessPage(QWidget):
    """
    Halaman Proses ODM lengkap dengan mesin status 5 kondisi:
    - ready (Siap)
    - running (Sedang berjalan)
    - success (Selesai)
    - failed (Gagal)
    - stopped (Dihentikan)
    """

    open_prereq_wizard_requested = Signal()
    open_analysis_requested = Signal(str)
    # (status, judul, pesan) untuk notifikasi desktop; status: "success" | "failed"
    run_finished = Signal(str, str, str)

    def __init__(
        self,
        parent: QWidget | None = None,
        is_demo_mode: bool = False,
        is_other_busy: Optional[Callable[[], bool]] = None,
    ):
        super().__init__(parent)
        self.is_demo_mode = is_demo_mode
        self._is_other_busy = is_other_busy
        self._last_finished_project: Optional[str] = None

        # State data
        self.workspace_dir = config.load_config().get("workspace_dir") or config.get_default_workspace()
        self.current_state = "ready"  # ready | running | success | failed | stopped
        self.current_progress = 0.0
        self.max_progress = 0.0
        self.process_start_time = 0.0
        self.total_duration_sec = 0
        self.last_error_line = ""
        self.user_stopped = False

        # Preset data asli
        self.preset_keys = list(PRESET_OPTIONS.keys())
        self.selected_preset_key = self.preset_keys[0] if self.preset_keys else ""
        self.selected_mode = "preset"  # 'preset' | 'custom'
        self.custom_quality = "MEDIUM"

        # Engine & Workers
        self.runner = ODMProcessRunner()
        self.batch_queue = BatchQueue()
        self.system_ready_to_run = False
        self._active_project_name: Optional[str] = None
        self._batch_validating_item_id: Optional[str] = None
        self._batch_total_duration_sec = 0
        self.use_gpu = True  # diperbarui oleh hasil cek GPU di _on_checks_completed
        self.eta_estimator: Optional[ETAEstimator] = None
        self.monitor_worker: Optional[SystemMonitorWorker] = None
        self.signals = ProcessSignals()

        # Connect signals
        self.signals.sig_log.connect(self._on_log_received)
        self.signals.sig_progress.connect(self._on_progress_received)
        self.signals.sig_finished.connect(self._on_process_finished)
        self.signals.sig_stats.connect(self._on_stats_received)
        self.signals.sig_kmz_done.connect(self._on_kmz_converted)
        self.signals.sig_validation_done.connect(self._on_validation_done)
        self.signals.sig_checks_done.connect(self._on_checks_completed)

        # Elapsed Timer (1 detik)
        self.elapsed_timer = QTimer(self)
        self.elapsed_timer.setInterval(1000)
        self.elapsed_timer.timeout.connect(self._on_elapsed_tick)

        self.setup_ui()
        self.refresh_projects()
        self.run_system_checks_async()

    # =========================================================================
    # SETUP UI
    # =========================================================================

    def setup_ui(self):
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(0)

        self.scroll_area = QScrollArea(self)
        self.scroll_area.setObjectName("process_scroll_area")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll_area.setFrameShape(QFrame.NoFrame)
        self.scroll_area.setStyleSheet(
            "QScrollArea#process_scroll_area { background: transparent; border: none; }"
        )

        self.scroll_content = QWidget(self.scroll_area)
        self.scroll_content.setObjectName("process_scroll_content")
        self.scroll_content.setStyleSheet(
            "QWidget#process_scroll_content { background: transparent; }"
        )
        root_layout = QVBoxLayout(self.scroll_content)
        root_layout.setContentsMargins(28, 22, 28, 20)
        root_layout.setSpacing(16)

        self.scroll_area.setWidget(self.scroll_content)
        outer_layout.addWidget(self.scroll_area)

        # ---------------------------------------------------------------------
        # 1. Page Header (Judul, Subtitle info, Status Pill)
        # ---------------------------------------------------------------------
        header_layout = QHBoxLayout()
        header_layout.setSpacing(16)

        title_col = QVBoxLayout()
        title_col.setSpacing(4)

        self.lbl_page_title = QLabel("Proses ODM", self)
        self.lbl_page_title.setObjectName("page_title")
        title_col.addWidget(self.lbl_page_title)

        self.lbl_header_sub = QLabel("Pilih proyek drone untuk memulai rekonstruksi peta", self)
        self.lbl_header_sub.setStyleSheet("font-size: 14px; color: #8D96A5;")
        self.lbl_header_sub.setWordWrap(True)
        title_col.addWidget(self.lbl_header_sub)

        header_layout.addLayout(title_col, stretch=1)

        self.status_pill = StatusPill("Siap", status="info", parent=self)
        header_layout.addWidget(self.status_pill, alignment=Qt.AlignVCenter)

        root_layout.addLayout(header_layout)

        # ---------------------------------------------------------------------
        # 2. Shutdown Banner (Hidden by default, muncul hanya saat countdown)
        # ---------------------------------------------------------------------
        self.shutdown_banner = ShutdownBanner(self)
        self.shutdown_banner.setVisible(False)
        self.shutdown_banner.cancelled.connect(self._on_shutdown_cancelled)
        root_layout.addWidget(self.shutdown_banner)

        # ---------------------------------------------------------------------
        # 3. Main Row (Kartu Kiri 360px + Kartu Kanan Fleksibel)
        # ---------------------------------------------------------------------
        cards_row = QHBoxLayout()
        cards_row.setSpacing(20)

        # --- KARTU KIRI: KONFIGURASI (360 px) ---
        self.left_card = Card(self)
        self.left_card.setFixedWidth(360)
        left_layout = self.left_card.layout_container
        left_layout.setContentsMargins(24, 18, 24, 18)
        left_layout.setSpacing(10)

        # Header Konfigurasi
        left_title = SectionLabel("PENGATURAN PROSES", self.left_card)
        left_layout.addWidget(left_title)

        # Dropdown Proyek
        lbl_proj = QLabel("Pilih Proyek Drone:", self.left_card)
        lbl_proj.setStyleSheet("font-size: 13px; font-weight: 600;")
        left_layout.addWidget(lbl_proj)

        self.combo_project = NoWheelComboBox(self.left_card)
        self.combo_project.setFixedHeight(44)
        self.combo_project.setCursor(Qt.PointingHandCursor)
        self.combo_project.setStyleSheet(
            "QComboBox {"
            "  background-color: rgba(140, 150, 165, 0.12);"
            "  border-radius: 12px;"
            "  padding: 6px 16px;"
            "  font-size: 14px;"
            "  font-weight: 500;"
            "  border: 1px solid transparent;"
            "}"
            "QComboBox:focus { border: 1.5px solid #5B9DFF; }"
            "QComboBox::drop-down { border: none; width: 30px; }"
        )
        self.combo_project.currentIndexChanged.connect(self._on_project_changed)
        left_layout.addWidget(self.combo_project)

        # Segmented Control: Preset | Kustom
        self.mode_segmented = SegmentedControl(["Preset Cepat", "Kustom"], self.left_card)
        self.mode_segmented.selection_changed.connect(self._on_mode_switched)
        left_layout.addWidget(self.mode_segmented)

        # Stack Pengaturan (Preset vs Kustom)
        self.config_stack = QStackedWidget(self.left_card)
        self.config_stack.setMinimumHeight(236)
        self.config_stack.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.MinimumExpanding)

        # Halaman 0: Kartu-kartu Preset
        self.page_preset_cfg = QWidget(self.config_stack)
        self.page_preset_cfg.setMinimumHeight(236)
        preset_layout = QVBoxLayout(self.page_preset_cfg)
        preset_layout.setContentsMargins(0, 2, 0, 2)
        preset_layout.setSpacing(8)

        # 3 Kartu preset memakai PRESET_OPTIONS asli
        preset_meta = [
            (
                "Peta 2D Cepat",
                "Medium, Skip 3D, DTM+DSM, KMZ. Cepat & optimal untuk pemetaan ortofoto standar.",
            ),
            (
                "Kualitas Maksimal",
                "High, SIFT 40k, Ada 3D, KMZ. Detail tertinggi untuk kontur dan mesh elevasi halus.",
            ),
            (
                "Dataset Masif",
                "+500 foto, Split Mode 400/150, KMZ. Pembagian sub-dataset otomatis untuk menghemat RAM.",
            ),
        ]

        self.preset_cards: List[PresetCard] = []
        for idx, key in enumerate(self.preset_keys[:3]):
            title, desc = preset_meta[idx] if idx < len(preset_meta) else (key, "Preset fotogrametri ODM.")
            pcard = PresetCard(key, title, desc, is_selected=(idx == 0), parent=self.page_preset_cfg)
            pcard.selected.connect(self._on_preset_selected)
            preset_layout.addWidget(pcard)
            self.preset_cards.append(pcard)

        preset_layout.addStretch()
        self.config_stack.addWidget(self.page_preset_cfg)

        # Halaman 1: Pengaturan Kustom
        self.page_custom_cfg = QWidget(self.config_stack)
        custom_layout = QVBoxLayout(self.page_custom_cfg)
        custom_layout.setContentsMargins(0, 4, 0, 4)
        custom_layout.setSpacing(12)

        lbl_qual = QLabel("Tingkat Kualitas Fitur & Point Cloud:", self.page_custom_cfg)
        lbl_qual.setStyleSheet("font-size: 12px; color: #8D96A5; font-weight: 600;")
        custom_layout.addWidget(lbl_qual)

        self.quality_segmented = SegmentedControl(["LOW", "MEDIUM", "HIGH", "ULTRA"], self.page_custom_cfg, default_index=1)
        self.quality_segmented.selection_changed.connect(self._on_quality_changed)
        custom_layout.addWidget(self.quality_segmented)

        # Toggle options kustom
        custom_layout.addSpacing(6)
        self.toggle_dsm = self._create_toggle_row("Buat Digital Surface Model (DSM)", checked=True, parent=self.page_custom_cfg)
        self.toggle_dtm = self._create_toggle_row("Buat Digital Terrain Model (DTM)", checked=True, parent=self.page_custom_cfg)
        self.toggle_kmz = self._create_toggle_row("Buat Orthophoto KMZ (Google Earth)", checked=True, parent=self.page_custom_cfg)
        self.toggle_skip3d = self._create_toggle_row("Skip Model 3D (Hanya Peta 2D Cepat)", checked=True, parent=self.page_custom_cfg)

        custom_layout.addWidget(self.toggle_dsm["container"])
        custom_layout.addWidget(self.toggle_dtm["container"])
        custom_layout.addWidget(self.toggle_kmz["container"])
        custom_layout.addWidget(self.toggle_skip3d["container"])

        custom_layout.addStretch()
        self.config_stack.addWidget(self.page_custom_cfg)

        left_layout.addWidget(self.config_stack)

        # Toggle Auto-Shutdown PC
        left_layout.addSpacing(8)
        self.toggle_shutdown = self._create_toggle_row("Matikan PC saat selesai (sukses)", checked=False, parent=self.left_card)
        left_layout.addWidget(self.toggle_shutdown["container"])

        self.btn_add_to_queue = SecondaryButton("Tambah ke Antrean", self.left_card)
        self.btn_add_to_queue.setFixedHeight(44)
        self.btn_add_to_queue.clicked.connect(self.add_current_to_queue)
        left_layout.addWidget(self.btn_add_to_queue)

        cards_row.addWidget(self.left_card)

        # --- KARTU KANAN: MONITOR & CHECKLIST (FLEKSIBEL) ---
        self.right_card = Card(self)
        self.right_card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.right_card.setMinimumWidth(0)
        right_layout = self.right_card.layout_container
        right_layout.setSpacing(20)

        self.right_stack = QStackedWidget(self.right_card)
        self.right_stack.setMinimumWidth(0)

        # -------------------------------------------------------------
        # KONDISI A: SIAP (CHECKLIST KESIAPAN SISTEM)
        # -------------------------------------------------------------
        self.view_ready = QWidget(self.right_stack)
        ready_layout = QVBoxLayout(self.view_ready)
        ready_layout.setContentsMargins(0, 0, 0, 0)
        ready_layout.setSpacing(20)

        ready_title_col = QVBoxLayout()
        ready_title_col.setSpacing(4)
        ready_head = QLabel("Siap Diproses", self.view_ready)
        ready_head.setStyleSheet("font-size: 22px; font-weight: 600;")
        ready_desc = QLabel("Pemeriksaan prasyarat perangkat keras dan engine Docker sebelum memulai.", self.view_ready)
        ready_desc.setStyleSheet("font-size: 14px; color: #8D96A5;")
        ready_desc.setWordWrap(True)
        ready_title_col.addWidget(ready_head)
        ready_title_col.addWidget(ready_desc)
        ready_layout.addLayout(ready_title_col)

        # Checklist container
        self.check_box = QFrame(self.view_ready)
        self.check_box.setObjectName("stat_card")
        self.check_box.setAttribute(Qt.WA_StyledBackground, True)
        self.check_box.setMinimumHeight(196)
        self.check_box.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        self.check_box.setStyleSheet(
            "QFrame#stat_card { background-color: rgba(140, 150, 165, 0.08); border-radius: 14px; }"
        )
        check_layout = QVBoxLayout(self.check_box)
        check_layout.setContentsMargins(20, 14, 20, 14)
        check_layout.setSpacing(10)

        self.item_docker = self._create_checklist_row("Docker Engine", "Memeriksa status...")
        self.item_gpu = self._create_checklist_row("Akselerasi GPU NVIDIA", "Memeriksa CUDA...")
        self.item_image = self._create_checklist_row("Image opendronemap/odm:gpu", "Memeriksa repositori lokal...")
        self.item_disk = self._create_checklist_row("Ruang Harddisk Workspace", "Menghitung sisa...")

        check_layout.addWidget(self.item_docker["container"])
        check_layout.addWidget(self.item_gpu["container"])
        check_layout.addWidget(self.item_image["container"])
        check_layout.addWidget(self.item_disk["container"])
        ready_layout.addWidget(self.check_box)

        # Warning text & panduan bila Docker/Image belum siap
        warn_row = QHBoxLayout()
        warn_row.setSpacing(12)

        self.lbl_start_warning = QLabel("", self.view_ready)
        self.lbl_start_warning.setStyleSheet("font-size: 13px; color: #FF7A7A; font-weight: 500;")
        self.lbl_start_warning.setWordWrap(True)
        self.lbl_start_warning.setVisible(False)
        warn_row.addWidget(self.lbl_start_warning, stretch=1)

        self.btn_open_prereq_wizard = SecondaryButton("Panduan & Perbaiki Prasyarat", self.view_ready)
        self.btn_open_prereq_wizard.setFixedHeight(36)
        self.btn_open_prereq_wizard.setVisible(False)
        self.btn_open_prereq_wizard.clicked.connect(self.open_prereq_wizard_requested.emit)
        warn_row.addWidget(self.btn_open_prereq_wizard)

        ready_layout.addLayout(warn_row)

        ready_layout.addStretch()

        # Action Buttons Siap
        btn_ready_row = QHBoxLayout()
        btn_ready_row.setSpacing(16)

        self.btn_start = PrimaryButton("Jalankan ODM", self.view_ready)
        self.btn_start.clicked.connect(self.request_start)
        btn_ready_row.addWidget(self.btn_start, stretch=1)

        self.btn_open_folder_ready = SecondaryButton("Folder Hasil", self.view_ready)
        self.btn_open_folder_ready.clicked.connect(self.open_results_folder)
        btn_ready_row.addWidget(self.btn_open_folder_ready)

        ready_layout.addLayout(btn_ready_row)
        self.right_stack.addWidget(self.view_ready)  # index 0

        # -------------------------------------------------------------
        # KONDISI B: SEDANG BERJALAN (PROGRESS & RESOURCE STATS)
        # -------------------------------------------------------------
        self.view_running = QWidget(self.right_stack)
        run_layout = QVBoxLayout(self.view_running)
        run_layout.setContentsMargins(0, 0, 0, 0)
        run_layout.setSpacing(18)

        # Nama proyek yang sedang aktif diproses
        self.lbl_running_project = QLabel("Proyek aktif: -", self.view_running)
        self.lbl_running_project.setStyleSheet(
            "font-size: 13px; font-weight: 600; color: #5B9DFF;"
        )
        self.lbl_running_project.setWordWrap(True)
        run_layout.addWidget(self.lbl_running_project)

        # Header Metrik: Persen besar + Tahap info + Waktu
        top_metric_row = QHBoxLayout()
        top_metric_row.setSpacing(20)

        self.lbl_big_percent = QLabel("0%", self.view_running)
        self.lbl_big_percent.setStyleSheet("font-size: 72px; font-weight: 700; line-height: 1;")
        top_metric_row.addWidget(self.lbl_big_percent)

        stage_info_col = QVBoxLayout()
        stage_info_col.setSpacing(4)
        stage_info_col.setAlignment(Qt.AlignVCenter)

        self.lbl_stage_name = QLabel("Menyiapkan dataset...", self.view_running)
        self.lbl_stage_name.setStyleSheet("font-size: 20px; font-weight: 600;")
        self.lbl_stage_name.setWordWrap(True)
        stage_info_col.addWidget(self.lbl_stage_name)

        self.lbl_stage_count = QLabel("Tahap 1 dari 6", self.view_running)
        self.lbl_stage_count.setStyleSheet("font-size: 13px; color: #5B9DFF; font-weight: 600;")
        self.lbl_stage_count.setWordWrap(True)
        stage_info_col.addWidget(self.lbl_stage_count)

        self.lbl_time_info = QLabel("Lama berjalan: 00:00:00", self.view_running)
        self.lbl_time_info.setStyleSheet("font-size: 13px; color: #8D96A5;")
        self.lbl_time_info.setWordWrap(True)
        stage_info_col.addWidget(self.lbl_time_info)

        top_metric_row.addLayout(stage_info_col, stretch=1)
        run_layout.addLayout(top_metric_row)

        # Enam Batang Tahap (StepBar)
        self.step_bar = StepBar(self.view_running)
        run_layout.addWidget(self.step_bar)

        # Empat Kartu Sumber Daya (GPU, VRAM, RAM, Disk) dalam Grid 2x2 agar selalu lega
        stats_grid = QGridLayout()
        stats_grid.setSpacing(12)

        self.card_gpu = StatCardWithBar("GPU", value="n/a", subtext="Load", parent=self.view_running)
        self.card_vram = StatCardWithBar("VRAM", value="n/a", subtext="Terpakai", parent=self.view_running)
        self.card_ram = StatCardWithBar("RAM", value="-", subtext="Fisik", parent=self.view_running)
        self.card_disk = StatCardWithBar("DISK", value="-", subtext="Ruang bebas", parent=self.view_running)

        stats_grid.addWidget(self.card_gpu, 0, 0)
        stats_grid.addWidget(self.card_vram, 0, 1)
        stats_grid.addWidget(self.card_ram, 1, 0)
        stats_grid.addWidget(self.card_disk, 1, 1)
        stats_grid.setColumnStretch(0, 1)
        stats_grid.setColumnStretch(1, 1)
        run_layout.addLayout(stats_grid)

        run_layout.addStretch()

        # Tombol Aksi saat Berjalan
        btn_run_row = QHBoxLayout()
        btn_run_row.setSpacing(16)

        self.btn_stop = DangerButton("Hentikan", self.view_running)
        self.btn_stop.clicked.connect(self.request_stop_process)
        btn_run_row.addWidget(self.btn_stop)

        self.btn_open_folder_run = SecondaryButton("Buka Folder Hasil", self.view_running)
        self.btn_open_folder_run.clicked.connect(self.open_results_folder)
        btn_run_row.addWidget(self.btn_open_folder_run, stretch=1)

        run_layout.addLayout(btn_run_row)
        self.right_stack.addWidget(self.view_running)  # index 1

        # -------------------------------------------------------------
        # KONDISI C: SELESAI (SUKSES EXIT CODE 0)
        # -------------------------------------------------------------
        self.view_success = QWidget(self.right_stack)
        succ_layout = QVBoxLayout(self.view_success)
        succ_layout.setContentsMargins(0, 0, 0, 0)
        succ_layout.setSpacing(20)

        succ_head = QLabel("Pemrosesan Selesai!", self.view_success)
        succ_head.setStyleSheet("font-size: 24px; font-weight: 700; color: #3DD68C;")
        succ_layout.addWidget(succ_head)

        self.lbl_succ_desc = QLabel("Seluruh tahapan fotogrametri berhasil dieksekusi dengan sukses.", self.view_success)
        self.lbl_succ_desc.setStyleSheet("font-size: 14px; color: #8D96A5;")
        self.lbl_succ_desc.setWordWrap(True)
        succ_layout.addWidget(self.lbl_succ_desc)

        # Ringkasan hasil
        succ_info_box = QFrame(self.view_success)
        succ_info_box.setObjectName("stat_card")
        succ_info_box.setAttribute(Qt.WA_StyledBackground, True)
        succ_info_box.setStyleSheet(
            "QFrame#stat_card { background-color: rgba(61, 214, 140, 0.10); border: 1px solid rgba(61, 214, 140, 0.25); border-radius: 14px; }"
        )
        sbox_layout = QVBoxLayout(succ_info_box)
        sbox_layout.setContentsMargins(20, 16, 20, 16)
        sbox_layout.setSpacing(8)

        self.lbl_succ_duration = QLabel("Total Waktu Pemrosesan: 00:00:00", succ_info_box)
        self.lbl_succ_duration.setStyleSheet("font-size: 15px; font-weight: 600;")
        self.lbl_succ_duration.setWordWrap(True)
        sbox_layout.addWidget(self.lbl_succ_duration)

        self.lbl_succ_kmz_info = QLabel("Orthophoto KMZ siap dibuka di Google Earth.", succ_info_box)
        self.lbl_succ_kmz_info.setStyleSheet("font-size: 13px; color: #8D96A5;")
        self.lbl_succ_kmz_info.setWordWrap(True)
        sbox_layout.addWidget(self.lbl_succ_kmz_info)

        succ_layout.addWidget(succ_info_box)
        succ_layout.addStretch()

        # Action Buttons Selesai (baris penuh untuk aksi utama agar tidak meluber)
        btn_succ_col = QVBoxLayout()
        btn_succ_col.setSpacing(10)

        self.btn_open_kmz = PrimaryButton("Buka KMZ", self.view_success)
        self.btn_open_kmz.clicked.connect(self.open_kmz_file)
        btn_succ_col.addWidget(self.btn_open_kmz)

        self.btn_open_analysis = SecondaryButton("Analisis Hasil", self.view_success)
        self.btn_open_analysis.setToolTip("Buka halaman Analisis Hasil untuk proyek yang baru selesai")
        self.btn_open_analysis.clicked.connect(self._on_open_analysis_clicked)
        btn_succ_col.addWidget(self.btn_open_analysis)

        btn_succ_secondary = QHBoxLayout()
        btn_succ_secondary.setSpacing(12)

        self.btn_open_folder_succ = SecondaryButton("Folder Hasil", self.view_success)
        self.btn_open_folder_succ.setToolTip("Buka folder hasil pemrosesan ODM")
        self.btn_open_folder_succ.clicked.connect(self.open_results_folder)
        btn_succ_secondary.addWidget(self.btn_open_folder_succ, stretch=1)

        self.btn_restart_succ = SecondaryButton("Jalankan Ulang", self.view_success)
        self.btn_restart_succ.clicked.connect(self.reset_to_ready)
        btn_succ_secondary.addWidget(self.btn_restart_succ, stretch=1)

        btn_succ_col.addLayout(btn_succ_secondary)

        self.btn_report_succ = SecondaryButton("Kirim Benchmark", self.view_success)
        self.btn_report_succ.setToolTip("Kirim laporan benchmark anonim tanpa path lokal atau nama proyek")
        self.btn_report_succ.clicked.connect(lambda: self.open_report_dialog("benchmark"))
        btn_succ_col.addWidget(self.btn_report_succ)

        succ_layout.addLayout(btn_succ_col)
        self.right_stack.addWidget(self.view_success)  # index 2

        # -------------------------------------------------------------
        # KONDISI D: GAGAL (EXIT CODE != 0)
        # -------------------------------------------------------------
        self.view_failed = QWidget(self.right_stack)
        fail_layout = QVBoxLayout(self.view_failed)
        fail_layout.setContentsMargins(0, 0, 0, 0)
        fail_layout.setSpacing(20)

        fail_head = QLabel("Pemrosesan Gagal", self.view_failed)
        fail_head.setStyleSheet("font-size: 24px; font-weight: 700; color: #FF7A7A;")
        fail_layout.addWidget(fail_head)

        fail_desc = QLabel("Proses ODM terhenti akibat galat pada tahap eksekusi container.", self.view_failed)
        fail_desc.setStyleSheet("font-size: 14px; color: #8D96A5;")
        fail_desc.setWordWrap(True)
        fail_layout.addWidget(fail_desc)

        # Kotak ringkasan error
        self.error_summary_box = QFrame(self.view_failed)
        self.error_summary_box.setObjectName("stat_card")
        self.error_summary_box.setAttribute(Qt.WA_StyledBackground, True)
        self.error_summary_box.setStyleSheet(
            "QFrame#stat_card { background-color: rgba(255, 122, 122, 0.10); border: 1px solid rgba(255, 122, 122, 0.3); border-radius: 14px; }"
        )
        err_box_layout = QVBoxLayout(self.error_summary_box)
        err_box_layout.setContentsMargins(18, 14, 18, 14)
        err_box_layout.setSpacing(6)

        lbl_err_title = QLabel("RINGKASAN ERROR TERAKHIR:", self.error_summary_box)
        lbl_err_title.setStyleSheet("font-size: 12px; font-weight: 700; color: #FF7A7A;")
        err_box_layout.addWidget(lbl_err_title)

        self.lbl_error_message = QLabel("Tidak ada pesan error terperinci.", self.error_summary_box)
        self.lbl_error_message.setStyleSheet("font-family: 'JetBrains Mono', Consolas, monospace; font-size: 13px; color: #E8EBF1;")
        self.lbl_error_message.setWordWrap(True)
        err_box_layout.addWidget(self.lbl_error_message)

        fail_layout.addWidget(self.error_summary_box)
        fail_layout.addStretch()

        btn_fail_col = QVBoxLayout()
        btn_fail_col.setSpacing(10)

        btn_fail_row = QHBoxLayout()
        btn_fail_row.setSpacing(14)

        self.btn_view_log = SecondaryButton("Lihat Log", self.view_failed)
        self.btn_view_log.setToolTip("Fokus ke panel log proses lengkap")
        self.btn_view_log.clicked.connect(self.focus_log_view)
        btn_fail_row.addWidget(self.btn_view_log)

        self.btn_restart_fail = PrimaryButton("Jalankan Ulang", self.view_failed)
        self.btn_restart_fail.clicked.connect(self.reset_to_ready)
        btn_fail_row.addWidget(self.btn_restart_fail)

        btn_fail_col.addLayout(btn_fail_row)

        self.btn_report_fail = SecondaryButton("Kirim Laporan Bug", self.view_failed)
        self.btn_report_fail.setToolTip("Kirim log error yang telah disanitasi via HTTPS")
        self.btn_report_fail.clicked.connect(lambda: self.open_report_dialog("bug"))
        btn_fail_col.addWidget(self.btn_report_fail)

        fail_layout.addLayout(btn_fail_col)
        self.right_stack.addWidget(self.view_failed)  # index 3

        # -------------------------------------------------------------
        # KONDISI E: DIHENTIKAN OLEH PENGGUNA
        # -------------------------------------------------------------
        self.view_stopped = QWidget(self.right_stack)
        stop_layout = QVBoxLayout(self.view_stopped)
        stop_layout.setContentsMargins(0, 0, 0, 0)
        stop_layout.setSpacing(20)

        stop_head = QLabel("Pemrosesan Dihentikan", self.view_stopped)
        stop_head.setStyleSheet("font-size: 24px; font-weight: 700; color: #F5B94A;")
        stop_layout.addWidget(stop_head)

        stop_desc = QLabel("Proses Docker ODM telah dihentikan secara aman atas permintaan pengguna.", self.view_stopped)
        stop_desc.setStyleSheet("font-size: 14px; color: #8D96A5;")
        stop_desc.setWordWrap(True)
        stop_layout.addWidget(stop_desc)

        stop_layout.addStretch()

        btn_stop_row = QHBoxLayout()
        self.btn_restart_stop = PrimaryButton("Jalankan Ulang", self.view_stopped)
        self.btn_restart_stop.clicked.connect(self.reset_to_ready)
        btn_stop_row.addWidget(self.btn_restart_stop)
        stop_layout.addLayout(btn_stop_row)

        self.right_stack.addWidget(self.view_stopped)  # index 4

        right_layout.addWidget(self.right_stack)
        cards_row.addWidget(self.right_card, stretch=1)
        root_layout.addLayout(cards_row)

        # ---------------------------------------------------------------------
        # ---------------------------------------------------------------------
        # 4. Panel Antrean Batch (Sequential Multi-Project Queue)
        # ---------------------------------------------------------------------
        self._build_queue_card(root_layout)

        # ---------------------------------------------------------------------
        # 5. Log Panel (Widget LogView di bagian bawah)
        # ---------------------------------------------------------------------
        self.log_view = LogView(self)
        root_layout.addWidget(self.log_view)

    def _create_checklist_row(self, title: str, subtitle: str) -> dict:
        container = QWidget(self.check_box)
        container.setMinimumHeight(40)
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(12)

        dot = QLabel("●", container)
        dot.setStyleSheet("font-size: 14px; color: #8D96A5;")

        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(2)
        lbl_title = QLabel(title, container)
        lbl_title.setStyleSheet("font-size: 13px; font-weight: 600;")
        lbl_title.setWordWrap(True)
        lbl_sub = QLabel(subtitle, container)
        lbl_sub.setStyleSheet("font-size: 12px; color: #8D96A5;")
        lbl_sub.setWordWrap(True)
        col.addWidget(lbl_title)
        col.addWidget(lbl_sub)

        layout.addWidget(dot, alignment=Qt.AlignTop)
        layout.addLayout(col, stretch=1)

        return {"container": container, "layout": layout, "dot": dot, "title": lbl_title, "sub": lbl_sub}

    def _create_toggle_row(self, label_text: str, checked: bool = False, parent: QWidget | None = None) -> dict:
        row = QWidget(parent)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(4, 2, 4, 2)
        layout.setSpacing(12)

        lbl = QLabel(label_text, row)
        lbl.setStyleSheet("font-size: 13px; font-weight: 500;")
        layout.addWidget(lbl)
        layout.addStretch()

        toggle = ToggleSwitch(row, checked=checked)
        layout.addWidget(toggle)

        return {"container": row, "label": lbl, "toggle": toggle}

    # =========================================================================
    # REFRESH PROYEK & CEK SISTEM
    # =========================================================================

    def refresh_projects(self):
        """Memperbarui daftar proyek drone dari workspace aktif sambil menjaga pilihan lama."""
        previous_proj = self.combo_project.currentData()
        self.combo_project.blockSignals(True)
        self.combo_project.clear()

        proj_list = list_projects(self.workspace_dir)
        for p in proj_list:
            n_photos = count_photos(os.path.join(self.workspace_dir, p))
            self.combo_project.addItem(f"{p} ({n_photos} foto)", userData=p)

        selected_proj = None
        if proj_list:
            if previous_proj in proj_list:
                idx = proj_list.index(previous_proj)
                self.combo_project.setCurrentIndex(idx)
                selected_proj = previous_proj
            else:
                self.combo_project.setCurrentIndex(0)
                selected_proj = proj_list[0]
        else:
            self.combo_project.addItem("Belum ada proyek di workspace", userData=None)

        self.combo_project.blockSignals(False)
        self._update_header_project_info(selected_proj)

    def set_other_busy_check(self, check_fn: Optional[Callable[[], bool]]):
        """Menetapkan callable pengecek kesibukan halaman lain (mutual exclusion)."""
        self._is_other_busy = check_fn

    def is_busy(self) -> bool:
        """True bila proses ODM tunggal atau antrean batch sedang berjalan."""
        return self.current_state == "running" or self.batch_queue.is_active

    def _refuse_if_other_busy(self, for_queue: bool = False) -> bool:
        """Menolak eksekusi ODM bila Analisis Hasil sedang berjalan."""
        if self._is_other_busy is not None and self._is_other_busy():
            msg = (
                "Tidak dapat menjalankan ODM saat Analisis Hasil sedang berjalan. "
                "Tunggu hingga analisis selesai atau hentikan terlebih dahulu."
            )
            self.lbl_start_warning.setText(msg)
            self.lbl_start_warning.setVisible(True)
            if for_queue and hasattr(self, "lbl_queue_summary"):
                self.lbl_queue_summary.setText(msg)
            self.log_view.append_log_line(f"[WARN] {msg}")
            return True
        return False

    def _on_open_analysis_clicked(self):
        proj_name = (
            self._last_finished_project
            or self._active_project_name
            or self.combo_project.currentData()
            or ""
        )
        if proj_name:
            self.open_analysis_requested.emit(proj_name)

    def get_running_project_name(self) -> Optional[str]:
        """Mengembalikan nama proyek yang sedang aktif diproses, atau None."""
        if self.current_state == "running":
            return self._active_project_name or self.combo_project.currentData()
        return None

    def cleanup_for_exit(self):
        """Menghentikan timer, monitor hardware, dan file log sebelum aplikasi ditutup."""
        self.elapsed_timer.stop()
        if self.monitor_worker is not None:
            self.monitor_worker.stop()
            self.monitor_worker = None
        self._close_run_log()

    def set_workspace(self, workspace_dir: str):
        """Memperbarui direktori workspace aktif dan me-refresh daftar proyek."""
        self.workspace_dir = workspace_dir
        self.refresh_projects()
        self.run_system_checks_async()

    def select_project(self, project_name: str):
        """Memilih proyek tertentu di dropdown."""
        self.refresh_projects()
        for i in range(self.combo_project.count()):
            if self.combo_project.itemData(i) == project_name:
                self.combo_project.setCurrentIndex(i)
                self._update_header_project_info(project_name)
                break

    def _on_project_changed(self, index: int):
        proj_name = self.combo_project.currentData()
        self._update_header_project_info(proj_name)

    def _update_header_project_info(self, proj_name: Optional[str]):
        if proj_name:
            n_photos = count_photos(os.path.join(self.workspace_dir, proj_name))
            self.lbl_header_sub.setText(f"{proj_name} · {n_photos} foto terdeteksi")
        else:
            self.lbl_header_sub.setText("Tidak ada proyek yang dipilih di workspace.")
        if hasattr(self, "btn_add_to_queue"):
            self._update_queue_action_buttons()

    def run_system_checks_async(self):
        """Menjalankan pengecekan diagnostik sistem di thread terpisah."""
        if self.is_demo_mode:
            # Di mode demo, pasang nilai sukses instan
            self._on_checks_completed({
                "docker": {"running": True, "message": "Docker Engine aktif & siap."},
                "gpu": {"has_nvidia": True, "name": "NVIDIA GeForce RTX"},
                "image": True,
                "disk": {"free_gb": 48.5, "status": "safe", "display_text": "48.5 GB Bebas (Aman)"},
                "ready_to_run": True,
            })
            return

        def _worker():
            doc = odm_engine.check_docker_status()
            gpu = odm_engine.check_gpu_info()
            use_gpu = odm_engine.decide_use_gpu(bool(gpu.get("has_nvidia")), config.get_force_cpu())
            image_name = odm_engine.get_odm_image_name(use_gpu)
            img = odm_engine.check_odm_image(image_name)
            disk = odm_engine.check_disk_space(self.workspace_dir)

            ready = bool(doc.get("running") and img)
            results = {
                "docker": doc,
                "gpu": gpu,
                "image": img,
                "image_name": image_name,
                "use_gpu": use_gpu,
                "disk": disk,
                "ready_to_run": ready,
            }
            try:
                self.signals.sig_checks_done.emit(results)
            except RuntimeError:
                # Halaman sudah dihapus sebelum pengecekan selesai.
                pass

        threading.Thread(target=_worker, daemon=True).start()

    def _on_checks_completed(self, res: dict):
        # 1. Docker
        doc = res.get("docker", {})
        if doc.get("running"):
            self.item_docker["dot"].setText("●")
            self.item_docker["dot"].setStyleSheet("font-size: 14px; color: #3DD68C;")
            self.item_docker["sub"].setText("Aktif dan siap digunakan")
        elif doc.get("installed"):
            self.item_docker["dot"].setText("●")
            self.item_docker["dot"].setStyleSheet("font-size: 14px; color: #F5B94A;")
            self.item_docker["sub"].setText("Terpasang namun belum aktif")
        else:
            self.item_docker["dot"].setText("●")
            self.item_docker["dot"].setStyleSheet("font-size: 14px; color: #FF7A7A;")
            self.item_docker["sub"].setText("Docker Desktop belum terdeteksi")

        # 2. GPU: menentukan varian image dan flag --gpus untuk proses berikutnya
        gpu = res.get("gpu", {})
        self.use_gpu = bool(res.get("use_gpu", gpu.get("has_nvidia")))
        image_name = res.get("image_name") or odm_engine.get_odm_image_name(self.use_gpu)
        self.item_image["title"].setText(f"Image {image_name}")
        if gpu.get("has_nvidia") and not self.use_gpu:
            self.item_gpu["dot"].setText("●")
            self.item_gpu["dot"].setStyleSheet("font-size: 14px; color: #F5B94A;")
            self.item_gpu["sub"].setText(f"{gpu.get('name', 'NVIDIA')} terdeteksi, tetapi dipaksa CPU (Pengaturan)")
        elif gpu.get("has_nvidia"):
            self.item_gpu["dot"].setText("●")
            self.item_gpu["dot"].setStyleSheet("font-size: 14px; color: #3DD68C;")
            self.item_gpu["sub"].setText(f"{gpu.get('name', 'NVIDIA')} (CUDA Aktif)")
        else:
            self.item_gpu["dot"].setText("●")
            self.item_gpu["dot"].setStyleSheet("font-size: 14px; color: #8D96A5;")
            self.item_gpu["sub"].setText("CPU Mode, memakai image CPU (lebih lambat)")

        # 3. Image
        img_ok = res.get("image", False)
        if img_ok:
            self.item_image["dot"].setText("●")
            self.item_image["dot"].setStyleSheet("font-size: 14px; color: #3DD68C;")
            self.item_image["sub"].setText("Tersedia di Docker lokal")
        else:
            self.item_image["dot"].setText("●")
            self.item_image["dot"].setStyleSheet("font-size: 14px; color: #FF7A7A;")
            self.item_image["sub"].setText(f"Belum terunduh (butuh docker pull {image_name})")

        # 4. Disk
        disk = res.get("disk", {})
        st = disk.get("status", "danger")
        free_gb = disk.get("free_gb", 0.0)
        if st == "safe":
            self.item_disk["dot"].setText("●")
            self.item_disk["dot"].setStyleSheet("font-size: 14px; color: #3DD68C;")
            self.item_disk["sub"].setText(f"{free_gb:.1f} GB bebas (Aman, >= 20 GB)")
        elif st == "warning":
            self.item_disk["dot"].setText("●")
            self.item_disk["dot"].setStyleSheet("font-size: 14px; color: #F5B94A;")
            self.item_disk["sub"].setText(f"{free_gb:.1f} GB bebas (Peringatan: 10-20 GB)")
        else:
            self.item_disk["dot"].setText("●")
            self.item_disk["dot"].setStyleSheet("font-size: 14px; color: #FF7A7A;")
            self.item_disk["sub"].setText(f"{free_gb:.1f} GB bebas (Kurang dari 10 GB)")

        # Evaluasi tombol start
        ready_to_run = res.get("ready_to_run", False)
        self.system_ready_to_run = bool(ready_to_run)
        has_project = bool(self.combo_project.currentData())

        if not ready_to_run:
            reasons = []
            if not doc.get("running"):
                reasons.append("Docker belum berjalan")
            if not img_ok:
                reasons.append("Image ODM belum ada")
            self.lbl_start_warning.setText(f"Tidak dapat menjalankan: {', '.join(reasons)}.")
            self.lbl_start_warning.setVisible(True)
            self.btn_open_prereq_wizard.setVisible(True)
            self.btn_start.setEnabled(False)
        elif not has_project:
            self.lbl_start_warning.setText("Pilih atau buat proyek drone terlebih dahulu.")
            self.lbl_start_warning.setVisible(True)
            self.btn_open_prereq_wizard.setVisible(False)
            self.btn_start.setEnabled(False)
        else:
            self.lbl_start_warning.setVisible(False)
            self.btn_open_prereq_wizard.setVisible(False)
            self.btn_start.setEnabled(True)

        self._update_queue_action_buttons()

    # =========================================================================
    # EVENT HANDLERS PENGATURAN
    # =========================================================================

    def _on_mode_switched(self, index: int, label: str):
        self.selected_mode = "preset" if index == 0 else "custom"
        self.config_stack.setCurrentIndex(index)

    def _on_preset_selected(self, key: str):
        self.selected_preset_key = key
        for card in self.preset_cards:
            card.set_selected(card.key == key)

    def _on_quality_changed(self, index: int, label: str):
        self.custom_quality = label

    # =========================================================================
    # STATE MACHINE (5 KONDISI)
    # =========================================================================

    def set_page_state(self, state: str):
        """Mengubah kondisi visual antarmuka ke salah satu dari 5 kondisi."""
        self.current_state = state

        if state == "ready":
            self.status_pill.set_status("info", "Siap")
            self.right_stack.setCurrentIndex(0)
            self._set_controls_enabled(True)
            self.shutdown_banner.setVisible(False)
        elif state == "running":
            self.status_pill.set_status("ok", "Sedang berjalan")
            self.right_stack.setCurrentIndex(1)
            self._set_controls_enabled(False)
            self.shutdown_banner.setVisible(False)
        elif state == "success":
            self.status_pill.set_status("ok", "Selesai")
            self.right_stack.setCurrentIndex(2)
            self._set_controls_enabled(True)
        elif state == "failed":
            self.status_pill.set_status("danger", "Gagal")
            self.right_stack.setCurrentIndex(3)
            self._set_controls_enabled(True)
            self.shutdown_banner.setVisible(False)
        elif state == "stopped":
            self.status_pill.set_status("warn", "Dihentikan")
            self.right_stack.setCurrentIndex(4)
            self._set_controls_enabled(True)
            self.shutdown_banner.setVisible(False)

    def _set_controls_enabled(self, enabled: bool):
        self.combo_project.setEnabled(enabled)
        self.mode_segmented.setEnabled(enabled)
        for card in self.preset_cards:
            card.setEnabled(enabled)
        self.quality_segmented.setEnabled(enabled)
        self.toggle_dsm["toggle"].setEnabled(enabled)
        self.toggle_dtm["toggle"].setEnabled(enabled)
        self.toggle_kmz["toggle"].setEnabled(enabled)
        self.toggle_skip3d["toggle"].setEnabled(enabled)
        # toggle_shutdown sengaja tetap aktif saat proses berjalan karena nilainya
        # baru dibaca ketika proses/antrean selesai sukses.
        self._update_queue_action_buttons()

    # =========================================================================
    # EKSEKUSI PROSES ODM
    # =========================================================================

    def request_start(self):
        """Tombol Jalankan: periksa foto dulu di thread kerja, lalu mulai bila aman atau pengguna setuju."""
        if self._refuse_if_other_busy():
            return
        proj_name = self.combo_project.currentData()
        if not proj_name:
            return
        if self.is_demo_mode:
            self.start_processing()
            return

        self.btn_start.setEnabled(False)
        self.btn_start.setText("Memeriksa foto...")
        project_dir = os.path.join(self.workspace_dir, proj_name)

        def _validate_worker():
            report = photo_validator.validate_project_photos(project_dir)
            try:
                self.signals.sig_validation_done.emit(proj_name, report)
            except RuntimeError:
                pass

        threading.Thread(target=_validate_worker, daemon=True).start()

    def _on_validation_done(self, proj_name: str, report):
        if self.batch_queue.is_active and self._batch_validating_item_id is not None:
            cur = self.batch_queue.current_item()
            self._batch_validating_item_id = None
            if cur is None or cur.project_name != proj_name:
                return
            summary = f"{report.photo_count} foto, {report.with_gps} dengan GPS."
            self.log_view.append_log_line(f"[BATCH] Pemeriksaan foto '{proj_name}': {summary}")
            for issue in report.issues:
                lvl = "[ERROR] " if issue.level == "error" else "[WARN] "
                self.log_view.append_log_line(lvl + issue.message)
            if report.has_errors:
                reason = "; ".join(i.message for i in report.issues if i.level == "error")
                self.log_view.append_log_line(
                    f"[BATCH] Proyek '{proj_name}' dilewati karena foto belum siap: {reason}"
                )
                next_item = self.batch_queue.skip_current(reason)
                self._refresh_queue_ui()
                if next_item is not None:
                    self._run_batch_item(next_item)
                else:
                    self._finish_batch_run()
                return
            self._start_processing_item(cur)
            return

        self.btn_start.setText("Jalankan ODM")
        self.btn_start.setEnabled(True)
        if proj_name != self.combo_project.currentData():
            return  # pengguna sudah ganti proyek

        summary = f"{report.photo_count} foto, {report.with_gps} dengan GPS."
        self.log_view.append_log_line(f"[INFO] Pemeriksaan foto: {summary}")
        if report.is_clean:
            self.start_processing()
            return

        lines = [("• " if i.level == "warning" else "✖ ") + i.message for i in report.issues]
        for line in lines:
            self.log_view.append_log_line(("[ERROR] " if line.startswith("✖") else "[WARN] ") + line[2:])

        if report.has_errors:
            QMessageBox.warning(
                self,
                "Foto Belum Siap Diproses",
                f"{summary}\n\n" + "\n".join(lines) + "\n\nPerbaiki dulu isi folder images/ lalu coba lagi.",
            )
            return

        reply = QMessageBox.question(
            self,
            "Periksa Foto Sebelum Proses",
            f"{summary}\n\n" + "\n".join(lines) + "\n\nTetap jalankan ODM?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply == QMessageBox.Yes:
            self.start_processing()

    def start_processing(self):
        """Memulai proses rekonstruksi ODM untuk satu proyek terpilih."""
        if self._refuse_if_other_busy():
            return
        proj_name = self.combo_project.currentData()
        if not proj_name:
            return
        self._start_processing_core(
            proj_name=proj_name,
            mode=self.selected_mode,
            preset_name=self.selected_preset_key if self.selected_mode == "preset" else None,
            custom_quality=self.custom_quality if self.selected_mode != "preset" else "MEDIUM",
            check_dsm=self.toggle_dsm["toggle"].isChecked(),
            check_dtm=self.toggle_dtm["toggle"].isChecked(),
            check_kmz=self.toggle_kmz["toggle"].isChecked(),
            check_skip3d=self.toggle_skip3d["toggle"].isChecked(),
            clear_log=True,
        )

    def _start_processing_item(self, item: QueueItem):
        """Memulai proses ODM untuk satu item dari antrean batch."""
        self._start_processing_core(
            proj_name=item.project_name,
            mode=item.mode,
            preset_name=item.preset_name if item.mode == "preset" else None,
            custom_quality=item.custom_quality if item.mode != "preset" else "MEDIUM",
            check_dsm=item.check_dsm,
            check_dtm=item.check_dtm,
            check_kmz=item.check_kmz,
            check_skip3d=item.check_skip3d,
            clear_log=False,
        )

    def _start_processing_core(
        self,
        proj_name: str,
        mode: str,
        preset_name: Optional[str],
        custom_quality: str,
        check_dsm: bool,
        check_dtm: bool,
        check_kmz: bool,
        check_skip3d: bool,
        clear_log: bool = True,
    ):
        """Inti eksekusi ODM yang dipakai oleh mode tunggal maupun antrean batch."""
        self._active_project_name = proj_name
        self.current_progress = 0.0
        self.max_progress = 0.0
        self.user_stopped = False
        self.last_error_line = ""
        self.process_start_time = time.time()
        skip_3d = (
            "--skip-3dmodel" in PRESET_OPTIONS.get(preset_name or "", "")
            if mode == "preset"
            else check_skip3d
        )
        photo_count = 0 if self.is_demo_mode else count_photos(os.path.join(self.workspace_dir, proj_name))
        self.eta_estimator = ETAEstimator(
            start_time=self.process_start_time,
            photo_count=photo_count,
            use_gpu=self.use_gpu,
            skip_3d=skip_3d,
            history=[] if self.is_demo_mode else None,
        )

        # Reset visual
        if self.batch_queue.is_active:
            pos, total = self.batch_queue.current_position()
            self.lbl_running_project.setText(f"Proyek aktif ({pos}/{total}): {proj_name}")
        else:
            self.lbl_running_project.setText(f"Proyek aktif: {proj_name}")
        self.lbl_big_percent.setText("0%")
        self.lbl_stage_name.setText("Menyiapkan dataset...")
        self.lbl_stage_count.setText("Tahap 1 dari 6")
        initial_eta = format_eta(self.eta_estimator.estimate_remaining(self.process_start_time))
        self.lbl_time_info.setText(f"Lama berjalan: 00:00:00 · {initial_eta}")
        self.step_bar.update_progress(0, [0.0] * 6)
        if clear_log:
            self.log_view.clear()

        # Bangun perintah via odm_engine murni
        cmd_list = build_odm_command(
            workspace_dir=self.workspace_dir,
            proj_name=proj_name,
            mode=mode,
            preset_name=preset_name,
            custom_quality=custom_quality,
            check_dsm=check_dsm,
            check_dtm=check_dtm,
            check_kmz=check_kmz,
            check_skip3d=check_skip3d,
            use_gpu=self.use_gpu,
        )

        self.set_page_state("running")
        self.log_view.append_log_line(f"[START] Memulai eksekusi ODM untuk proyek '{proj_name}'...")
        self._open_run_log(proj_name)
        self.elapsed_timer.start()

        # Jalankan Resource Monitor Worker
        self.monitor_worker = SystemMonitorWorker(
            workspace_dir=self.workspace_dir,
            interval_sec=2.0,
            on_stats=lambda s: self.signals.sig_stats.emit(s),
        )
        self.monitor_worker.start()

        # Jalankan ODM Runner di background thread
        if not self.is_demo_mode:
            self.runner.start(
                cmd_list=cmd_list,
                on_line=lambda line: self.signals.sig_log.emit(line),
                on_progress=lambda p, name: self.signals.sig_progress.emit(p, name),
                on_finish=lambda ret: self.signals.sig_finished.emit(ret),
            )

    def _open_run_log(self, proj_name: str):
        """Membuka berkas log penuh di folder proyek. Panel log hanya menyimpan 5.000 baris terakhir."""
        self._close_run_log()
        if self.is_demo_mode:
            return
        stamp = time.strftime("%Y%m%d_%H%M%S")
        path = os.path.join(self.workspace_dir, proj_name, f"odm_studio_log_{stamp}.txt")
        try:
            self._run_log_file = open(path, "w", encoding="utf-8")
            self.log_view.append_log_line(f"[INFO] Log lengkap disimpan ke {path}")
        except OSError as e:
            self._run_log_file = None
            self.log_view.append_log_line(f"[WARN] Tidak bisa membuat berkas log di folder proyek: {e}")

    def _close_run_log(self):
        f = getattr(self, "_run_log_file", None)
        self._run_log_file = None
        if f is not None:
            try:
                f.close()
            except OSError:
                pass

    def _on_log_received(self, line: str):
        self.log_view.append_log_line(line)
        f = getattr(self, "_run_log_file", None)
        if f is not None:
            try:
                f.write(line + "\n")
                f.flush()
            except OSError:
                self._close_run_log()
        lower = line.lower()
        if "error" in lower or "fatal" in lower or "exception" in lower:
            self.last_error_line = line.strip()

    def _on_progress_received(self, progress: float, stage_name: str):
        """Memperbarui status progres secara monotonik (hanya boleh naik)."""
        val = float(progress)
        if val > 1.0:
            val = val / 100.0

        if val > self.max_progress:
            self.max_progress = val

        self.current_progress = self.max_progress
        if self.eta_estimator is not None:
            self.eta_estimator.update_progress(self.current_progress)
        pct_int = int(round(self.current_progress * 100))
        self.lbl_big_percent.setText(f"{pct_int}%")

        if stage_name:
            self.lbl_stage_name.setText(stage_name)

        idx = stage_index(self.current_progress)
        self.lbl_stage_count.setText(f"Tahap {idx + 1} dari 6: {STAGE_NAMES[idx]}")

        fills = calculate_stage_fills(self.current_progress)
        self.step_bar.update_progress(idx, fills)

    def _on_elapsed_tick(self):
        """Tick per detik untuk lama berjalan dan estimasi sisa waktu."""
        if self.process_start_time <= 0:
            return

        now = time.time()
        elapsed = max(0.0, now - self.process_start_time)
        mins, secs = divmod(int(elapsed), 60)
        hrs, mins = divmod(mins, 60)
        elapsed_str = f"{hrs:02d}:{mins:02d}:{secs:02d}"

        if self.eta_estimator is not None and self.current_progress < 1.0:
            rem_sec = self.eta_estimator.estimate_remaining(now)
            est_str = f" · {format_eta(rem_sec, progress=self.current_progress)}"
        else:
            est_str = ""

        self.lbl_time_info.setText(f"Lama berjalan: {elapsed_str}{est_str}")

    def _on_stats_received(self, stats: dict):
        """Memperbarui visual 4 kartu sumber daya."""
        # GPU
        gpu_pct = stats.get("gpu_pct", 0.0)
        self.card_gpu.set_stats(stats.get("gpu_text", "n/a"), gpu_pct / 100.0)

        # VRAM
        vram_pct = stats.get("vram_pct", 0.0)
        self.card_vram.set_stats(stats.get("vram_text", "n/a"), vram_pct / 100.0)

        # RAM
        ram_pct = stats.get("ram_pct", 0.0)
        self.card_ram.set_stats(stats.get("ram_text", "n/a"), ram_pct / 100.0)

        # Disk
        disk_pct = stats.get("disk_pct", 0.0)
        self.card_disk.set_stats(stats.get("disk_text", "n/a"), disk_pct / 100.0)

    def _on_process_finished(self, exit_code: int):
        """Menangani penyelesaian proses fotogrametri."""
        self._last_exit_code = exit_code
        self._close_run_log()
        self.elapsed_timer.stop()
        if self.monitor_worker:
            self.monitor_worker.stop()
            self.monitor_worker = None

        if self.process_start_time > 0:
            self.total_duration_sec = int(time.time() - self.process_start_time)
        mins, secs = divmod(self.total_duration_sec, 60)
        hrs, mins = divmod(mins, 60)
        duration_str = f"{hrs:02d}:{mins:02d}:{secs:02d}"

        if self.batch_queue.is_active:
            self._handle_batch_item_finished(exit_code, duration_str)
            return

        if self.user_stopped:
            self.set_page_state("stopped")
            self.log_view.append_log_line("[STOP] Proses telah dihentikan pengguna.")
        elif exit_code == 0:
            if self.eta_estimator is not None and not self.is_demo_mode:
                self.eta_estimator.record_completion()
            self._last_finished_project = self._active_project_name or self.combo_project.currentData()
            self.set_page_state("success")
            self.log_view.append_log_line("[SUCCESS] Proses ODM selesai dengan exit code 0.")
            self.lbl_succ_duration.setText(f"Total Waktu Pemrosesan: {duration_str}")
            self.run_finished.emit(
                "success",
                "Proses ODM selesai",
                f"{self.combo_project.currentData() or 'Proyek'} selesai dalam {duration_str}.",
            )

            # Konversi KMZ bisa memakan beberapa detik (gambar ribuan piksel),
            # jadi dijalankan di thread kerja; hasilnya kembali lewat sinyal.
            proj_name = self.combo_project.currentData()
            raw_kmz = (
                os.path.join(self.workspace_dir, proj_name, "odm_orthophoto", "odm_orthophoto.kmz")
                if proj_name else ""
            )
            if raw_kmz and os.path.isfile(raw_kmz):
                self.btn_open_kmz.setEnabled(False)
                self.lbl_succ_kmz_info.setText("Menyiapkan KMZ untuk Google Earth...")
                self.log_view.append_log_line("[INFO] Mengonversi KMZ ke format standar Google Earth...")

                def _convert_worker():
                    created = projects.convert_superoverlay_kmz_to_google_earth(raw_kmz, project_label=proj_name)
                    try:
                        self.signals.sig_kmz_done.emit(proj_name, len(created))
                    except RuntimeError:
                        pass

                threading.Thread(target=_convert_worker, daemon=True).start()
            else:
                self._finish_success(proj_name)
        else:
            self.set_page_state("failed")
            self.log_view.append_log_line(f"[ERROR] Proses gagal dengan exit code {exit_code}.")
            msg = self.last_error_line or f"Eksekusi container gagal dengan exit code {exit_code}."
            if "permissionerror" in msg.lower() or "errno 13" in msg.lower():
                msg += (
                    "\nTip: Berkas kemungkinan terkunci oleh Antivirus/Windows Defender, "
                    "Explorer, atau QGIS. Tambahkan folder workspace ke daftar pengecualian "
                    "antivirus lalu coba ulang."
                )
            self.lbl_error_message.setText(msg)
            self.run_finished.emit(
                "failed",
                "Proses ODM gagal",
                f"{self.combo_project.currentData() or 'Proyek'} berhenti dengan exit code {exit_code}.",
            )

    def _on_kmz_converted(self, proj_name: str, created_count: int):
        if created_count:
            self.log_view.append_log_line(
                "[INFO] KMZ standar Google Earth berhasil dibuat (odm_orthophoto_google_earth.kmz)."
            )
        if self.batch_queue.is_active:
            self._advance_batch_after_item(exit_code=0, duration_sec=self.total_duration_sec)
            return
        self._finish_success(proj_name)

    def _finish_success(self, proj_name: Optional[str]):
        """Langkah akhir setelah sukses: status tombol KMZ lalu auto-shutdown bila diminta."""
        kmz_path = find_kmz_file(self.workspace_dir, proj_name) if proj_name else None
        if kmz_path:
            self.btn_open_kmz.setEnabled(True)
            self.lbl_succ_kmz_info.setText("Orthophoto KMZ terdeteksi & siap dibuka di Google Earth.")
        else:
            self.btn_open_kmz.setEnabled(False)
            self.lbl_succ_kmz_info.setText("Berkas KMZ tidak ditemukan pada keluaran proyek.")

        # Auto-Shutdown check
        if self.toggle_shutdown["toggle"].isChecked():
            self.shutdown_banner.setVisible(True)
            self.shutdown_banner.start_countdown(60)
            trigger_system_shutdown(60)

    # =========================================================================
    # AKSI PENGGUNA (HENTIKAN, BUKA FOLDER, SHUTDOWN)
    # =========================================================================

    def request_stop_process(self):
        """Dialog konfirmasi penghentian proses ODM."""
        reply = QMessageBox.question(
            self,
            "Konfirmasi Penghentian",
            "Apakah Anda yakin ingin menghentikan proses ODM yang sedang berjalan?\n"
            "Container Docker akan dihentikan secara aman.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply == QMessageBox.Yes:
            self.user_stopped = True
            if self.batch_queue.is_active:
                self.batch_queue.request_stop()
            self.log_view.append_log_line("[STOP] Menghentikan container ODM...")

            def _stop_worker():
                # Bila runner sedang jalan, thread runner sendiri memanggil on_finish setelah
                # container berhenti. Emit -9 di sini hanya bila tidak ada runner aktif (mis. mode demo),
                # agar _on_process_finished tidak terpanggil dua kali.
                was_running = self.runner.is_running()
                self.runner.stop(on_log=lambda l: self.signals.sig_log.emit(l))
                if not was_running:
                    self.signals.sig_finished.emit(-9)

            threading.Thread(target=_stop_worker, daemon=True).start()

    def reset_to_ready(self):
        """Kembali ke kondisi Siap."""
        self.set_page_state("ready")
        self.run_system_checks_async()

    def open_results_folder(self):
        """Membuka folder proyek di Windows Explorer."""
        proj_name = self.combo_project.currentData()
        if not proj_name:
            target = self.workspace_dir
        else:
            target = os.path.join(self.workspace_dir, proj_name)

        if os.path.exists(target):
            try:
                os.startfile(target)
            except Exception:
                subprocess.Popen(["explorer", target])

    def open_kmz_file(self):
        """Membuka file KMZ dengan aplikasi default (mis. Google Earth)."""
        proj_name = self.combo_project.currentData()
        if not proj_name:
            return
        kmz = find_kmz_file(self.workspace_dir, proj_name)
        if kmz and os.path.exists(kmz):
            try:
                os.startfile(kmz)
            except Exception:
                subprocess.Popen(["explorer", kmz])

    def focus_log_view(self):
        """Memfokuskan tampilan ke panel LogView."""
        if self.log_view._is_collapsed:
            self.log_view.toggle_collapsed()
        self.log_view.text_edit.setFocus()

    def open_report_dialog(self, report_type: str = "bug"):
        """Membuka dialog pratinjau kirim laporan bug / benchmark dengan data proses terakhir."""
        from ui.report_dialog import ReportPreviewDialog

        proj_name = self.combo_project.currentData() or ""
        photo_count = 0
        if proj_name and self.workspace_dir:
            proj_path = os.path.join(self.workspace_dir, proj_name)
            if os.path.isdir(proj_path):
                photo_count = count_photos(proj_path)

        preset_label = (
            self.selected_preset_key if self.selected_mode == "preset" else "Kustom"
        )
        benchmark_data = {
            "preset": preset_label,
            "photo_count": photo_count,
            "duration_sec": getattr(self, "total_duration_sec", None),
            "exit_code": getattr(self, "_last_exit_code", None),
            "last_stage": self.lbl_stage_name.text() if hasattr(self, "lbl_stage_name") else "",
        }
        dlg = ReportPreviewDialog(
            parent=self,
            default_report_type=report_type,
            log_lines=self.log_view.get_raw_lines(),
            benchmark_data=benchmark_data,
            project_names=[proj_name] if proj_name else (),
            extra_tokens=[self.workspace_dir] if self.workspace_dir else (),
        )
        dlg.exec()

    def _on_shutdown_cancelled(self):
        """Membatalkan jadwal shutdown via cancel_system_shutdown()."""
        cancel_system_shutdown()
        self.shutdown_banner.setVisible(False)
        self.log_view.append_log_line("[INFO] Rencana auto-shutdown dibatalkan oleh pengguna.")

    def _build_queue_card(self, parent_layout: QVBoxLayout):
        """Membangun panel Antrean Batch di antara kartu utama dan panel log."""
        self.queue_card = Card(self)
        q_layout = self.queue_card.layout_container
        q_layout.setContentsMargins(24, 18, 24, 18)
        q_layout.setSpacing(12)

        header_row = QHBoxLayout()
        header_row.setSpacing(12)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title_col.addWidget(SectionLabel("ANTREAN BATCH", self.queue_card))
        self.lbl_queue_summary = QLabel("Antrean kosong", self.queue_card)
        self.lbl_queue_summary.setObjectName("queue_muted")
        self.lbl_queue_summary.setStyleSheet("font-size: 13px;")
        title_col.addWidget(self.lbl_queue_summary)
        header_row.addLayout(title_col)
        header_row.addStretch()

        self.btn_clear_queue = SecondaryButton("Bersihkan", self.queue_card)
        self.btn_clear_queue.setFixedHeight(40)
        self.btn_clear_queue.setMinimumWidth(116)
        self.btn_clear_queue.clicked.connect(self.clear_queue)
        header_row.addWidget(self.btn_clear_queue)

        self.btn_start_queue = PrimaryButton("Jalankan Antrean", self.queue_card)
        self.btn_start_queue.setFixedHeight(40)
        self.btn_start_queue.setMinimumWidth(164)
        self.btn_start_queue.clicked.connect(self.start_batch_queue)
        header_row.addWidget(self.btn_start_queue)

        q_layout.addLayout(header_row)

        self.queue_list_container = QWidget(self.queue_card)
        self.queue_list_layout = QVBoxLayout(self.queue_list_container)
        self.queue_list_layout.setContentsMargins(0, 0, 0, 0)
        self.queue_list_layout.setSpacing(8)
        q_layout.addWidget(self.queue_list_container)

        self.lbl_queue_empty = QLabel(
            "Belum ada proyek di antrean. Pilih proyek lalu klik Tambah ke Antrean untuk memproses beberapa proyek berurutan.",
            self.queue_card,
        )
        self.lbl_queue_empty.setObjectName("queue_muted")
        self.lbl_queue_empty.setWordWrap(True)
        self.lbl_queue_empty.setStyleSheet("font-size: 13px; padding: 6px 0;")
        q_layout.addWidget(self.lbl_queue_empty)

        self._queue_row_widgets: List[QWidget] = []
        parent_layout.addWidget(self.queue_card)
        self._refresh_queue_ui()

    def _queue_pill_style(self, status: str) -> str:
        if status in (STATUS_RUNNING, STATUS_SUCCESS):
            return "ok"
        if status == STATUS_FAILED:
            return "danger"
        if status in (STATUS_STOPPED, STATUS_SKIPPED):
            return "warn"
        return "info"

    def _update_queue_action_buttons(self):
        has_items = len(self.batch_queue.items) > 0
        has_pending = self.batch_queue.has_pending()
        has_removable = any(i.status != STATUS_RUNNING for i in self.batch_queue.items)
        can_run = (
            has_pending
            and self.current_state != "running"
            and not self.batch_queue.is_active
            and (self.system_ready_to_run or self.is_demo_mode)
        )
        self.btn_start_queue.setEnabled(can_run)
        self.btn_clear_queue.setEnabled(has_items and has_removable)
        has_selected = bool(self.combo_project.currentData())
        self.btn_add_to_queue.setEnabled(has_selected)

    def _refresh_queue_ui(self):
        """Merender ulang daftar baris antrean sesuai status terbaru BatchQueue."""
        for w in self._queue_row_widgets:
            self.queue_list_layout.removeWidget(w)
            w.hide()
            w.setParent(None)
            w.deleteLater()
        self._queue_row_widgets.clear()

        self.lbl_queue_summary.setText(self.batch_queue.status_text())
        items = self.batch_queue.items
        self.lbl_queue_empty.setVisible(len(items) == 0)

        pending_ids = [i.item_id for i in items if i.status == STATUS_PENDING]
        first_pending = pending_ids[0] if pending_ids else None
        last_pending = pending_ids[-1] if pending_ids else None

        for idx, item in enumerate(items, start=1):
            row = QFrame(self.queue_list_container)
            row.setObjectName("queue_row")
            row.setAttribute(Qt.WA_StyledBackground, True)
            r_layout = QHBoxLayout(row)
            r_layout.setContentsMargins(14, 10, 14, 10)
            r_layout.setSpacing(12)

            lbl_idx = QLabel(f"{idx}.", row)
            lbl_idx.setObjectName("queue_muted")
            lbl_idx.setStyleSheet("font-size: 13px; font-weight: 600;")
            lbl_idx.setFixedWidth(24)
            r_layout.addWidget(lbl_idx)

            info_col = QVBoxLayout()
            info_col.setContentsMargins(0, 0, 0, 0)
            info_col.setSpacing(2)

            lbl_name = QLabel(item.project_name, row)
            lbl_name.setStyleSheet("font-size: 13px; font-weight: 600;")
            info_col.addWidget(lbl_name)

            sub_text = item.config_summary()
            if item.duration_sec > 0:
                mins, secs = divmod(item.duration_sec, 60)
                hrs, mins = divmod(mins, 60)
                sub_text += f" · {hrs:02d}:{mins:02d}:{secs:02d}"
            if item.error_message:
                sub_text += f" · {item.error_message}"
            lbl_sub = QLabel(sub_text, row)
            lbl_sub.setObjectName("queue_muted")
            lbl_sub.setStyleSheet("font-size: 12px;")
            info_col.addWidget(lbl_sub)

            r_layout.addLayout(info_col, stretch=1)

            pill = StatusPill(
                STATUS_LABELS.get(item.status, item.status),
                status=self._queue_pill_style(item.status),
                parent=row,
            )
            r_layout.addWidget(pill)

            up_enabled = item.status == STATUS_PENDING and item.item_id != first_pending
            btn_up = QPushButton("↑", row)
            btn_up.setObjectName("queue_icon_btn")
            btn_up.setToolTip("Geser ke atas")
            btn_up.setAccessibleName(f"Geser {item.project_name} ke atas")
            btn_up.setFixedSize(30, 30)
            btn_up.setEnabled(up_enabled)
            btn_up.setCursor(Qt.PointingHandCursor if up_enabled else Qt.ForbiddenCursor)
            btn_up.clicked.connect(lambda checked=False, qid=item.item_id: self.move_queue_item_up(qid))
            r_layout.addWidget(btn_up)

            down_enabled = item.status == STATUS_PENDING and item.item_id != last_pending
            btn_down = QPushButton("↓", row)
            btn_down.setObjectName("queue_icon_btn")
            btn_down.setToolTip("Geser ke bawah")
            btn_down.setAccessibleName(f"Geser {item.project_name} ke bawah")
            btn_down.setFixedSize(30, 30)
            btn_down.setEnabled(down_enabled)
            btn_down.setCursor(Qt.PointingHandCursor if down_enabled else Qt.ForbiddenCursor)
            btn_down.clicked.connect(lambda checked=False, qid=item.item_id: self.move_queue_item_down(qid))
            r_layout.addWidget(btn_down)

            del_enabled = item.status != STATUS_RUNNING
            btn_del = QPushButton("×", row)
            btn_del.setObjectName("queue_icon_btn")
            btn_del.setToolTip("Hapus dari antrean")
            btn_del.setAccessibleName(f"Hapus {item.project_name} dari antrean")
            btn_del.setFixedSize(30, 30)
            btn_del.setEnabled(del_enabled)
            btn_del.setCursor(Qt.PointingHandCursor if del_enabled else Qt.ForbiddenCursor)
            btn_del.clicked.connect(lambda checked=False, qid=item.item_id: self.remove_queue_item(qid))
            r_layout.addWidget(btn_del)

            self.queue_list_layout.addWidget(row)
            self._queue_row_widgets.append(row)

        self._update_queue_action_buttons()

    def add_current_to_queue(self) -> Optional[QueueItem]:
        """Menambahkan proyek terpilih saat ini beserta konfigurasi aktif ke antrean batch."""
        proj_name = self.combo_project.currentData()
        if not proj_name:
            return None
        return self.add_project_to_queue(proj_name)

    def add_project_to_queue(self, project_name: str) -> Optional[QueueItem]:
        """Menambahkan proyek tertentu ke antrean dengan konfigurasi preset/kustom aktif."""
        if self.current_state != "running":
            known = {self.combo_project.itemData(i) for i in range(self.combo_project.count())}
            if project_name not in known:
                self.refresh_projects()
        item = self.batch_queue.add_item(
            project_name=project_name,
            mode=self.selected_mode,
            preset_name=self.selected_preset_key if self.selected_mode == "preset" else None,
            custom_quality=self.custom_quality,
            check_dsm=self.toggle_dsm["toggle"].isChecked(),
            check_dtm=self.toggle_dtm["toggle"].isChecked(),
            check_kmz=self.toggle_kmz["toggle"].isChecked(),
            check_skip3d=self.toggle_skip3d["toggle"].isChecked(),
        )
        if item is None:
            self.log_view.append_log_line(
                f"[WARN] Proyek '{project_name}' sudah ada di antrean aktif."
            )
            return None
        self.log_view.append_log_line(
            f"[BATCH] Ditambahkan ke antrean: {project_name} ({item.config_summary()})."
        )
        self._refresh_queue_ui()
        return item

    def remove_queue_item(self, item_id: str):
        if self.batch_queue.remove_item(item_id):
            self._refresh_queue_ui()

    def move_queue_item_up(self, item_id: str):
        if self.batch_queue.move_up(item_id):
            self._refresh_queue_ui()

    def move_queue_item_down(self, item_id: str):
        if self.batch_queue.move_down(item_id):
            self._refresh_queue_ui()

    def clear_queue(self):
        """Menghapus semua item yang tidak sedang berjalan dari antrean."""
        self.batch_queue.clear_all()
        self._refresh_queue_ui()

    def start_batch_queue(self):
        """Memulai eksekusi seluruh item menunggu di antrean secara berurutan."""
        if self._refuse_if_other_busy(for_queue=True):
            return
        if self.current_state == "running" or self.batch_queue.is_active:
            return
        if not self.system_ready_to_run and not self.is_demo_mode:
            return
        first_item = self.batch_queue.start()
        if first_item is None:
            return

        self._batch_total_duration_sec = 0
        self.log_view.clear()
        _, total = self.batch_queue.current_position()
        self.log_view.append_log_line(f"[BATCH] Memulai antrean batch ({total} proyek)...")
        self._run_batch_item(first_item)

    def _run_batch_item(self, item: QueueItem):
        """Menyiapkan header, validasi foto, lalu memulai proses untuk 1 item batch."""
        self._active_project_name = item.project_name
        known = {self.combo_project.itemData(i) for i in range(self.combo_project.count())}
        if item.project_name not in known:
            self.refresh_projects()
        for i in range(self.combo_project.count()):
            if self.combo_project.itemData(i) == item.project_name:
                self.combo_project.blockSignals(True)
                self.combo_project.setCurrentIndex(i)
                self.combo_project.blockSignals(False)
                break

        pos, total = self.batch_queue.current_position()
        self.lbl_header_sub.setText(f"Antrean {pos}/{total} · {item.project_name}")
        self._refresh_queue_ui()

        if self.is_demo_mode:
            self._start_processing_item(item)
            return

        self._batch_validating_item_id = item.item_id
        project_dir = os.path.join(self.workspace_dir, item.project_name)
        proj_name = item.project_name

        def _validate_worker():
            report = photo_validator.validate_project_photos(project_dir)
            try:
                self.signals.sig_validation_done.emit(proj_name, report)
            except RuntimeError:
                pass

        threading.Thread(target=_validate_worker, daemon=True).start()

    def _handle_batch_item_finished(self, exit_code: int, duration_str: str):
        """Menangani penyelesaian 1 proyek saat antrean batch sedang berjalan."""
        cur = self.batch_queue.current_item()
        proj_name = cur.project_name if cur else (self._active_project_name or "Proyek")
        self._batch_total_duration_sec += self.total_duration_sec

        if self.user_stopped or self.batch_queue.stop_requested:
            self.batch_queue.complete_current(
                exit_code,
                duration_sec=self.total_duration_sec,
                user_stopped=True,
            )
            self.set_page_state("stopped")
            self.log_view.append_log_line("[BATCH] Antrean dihentikan oleh pengguna.")
            self._refresh_queue_ui()
            return

        if exit_code == 0:
            if self.eta_estimator is not None and not self.is_demo_mode:
                self.eta_estimator.record_completion()
            self.log_view.append_log_line(
                f"[SUCCESS] Proyek '{proj_name}' selesai dalam {duration_str}."
            )
            raw_kmz = os.path.join(
                self.workspace_dir, proj_name, "odm_orthophoto", "odm_orthophoto.kmz"
            )
            if os.path.isfile(raw_kmz):
                self.log_view.append_log_line(
                    f"[INFO] Mengonversi KMZ '{proj_name}' ke format standar Google Earth..."
                )

                def _convert_worker():
                    created = projects.convert_superoverlay_kmz_to_google_earth(
                        raw_kmz, project_label=proj_name
                    )
                    try:
                        self.signals.sig_kmz_done.emit(proj_name, len(created))
                    except RuntimeError:
                        pass

                threading.Thread(target=_convert_worker, daemon=True).start()
                return

            self._advance_batch_after_item(exit_code=0, duration_sec=self.total_duration_sec)
            return

        err_msg = self.last_error_line or f"Exit code {exit_code}"
        self.log_view.append_log_line(
            f"[ERROR] Proyek '{proj_name}' gagal ({err_msg}). Melanjutkan proyek berikutnya..."
        )
        self._advance_batch_after_item(
            exit_code=exit_code,
            duration_sec=self.total_duration_sec,
            error_message=err_msg,
        )

    def _advance_batch_after_item(
        self,
        exit_code: int,
        duration_sec: int,
        error_message: str = "",
    ):
        next_item = self.batch_queue.complete_current(
            exit_code=exit_code,
            duration_sec=duration_sec,
            user_stopped=self.user_stopped,
            error_message=error_message,
        )
        self._refresh_queue_ui()
        if next_item is not None:
            self._run_batch_item(next_item)
        else:
            self._finish_batch_run()

    def _finish_batch_run(self):
        """Menutup sesi antrean batch, memperbarui ringkasan, notifikasi, dan auto-shutdown."""
        s = self.batch_queue.summary()
        mins, secs = divmod(self._batch_total_duration_sec, 60)
        hrs, mins = divmod(mins, 60)
        total_str = f"{hrs:02d}:{mins:02d}:{secs:02d}"

        if self.batch_queue.stop_requested:
            self.set_page_state("stopped")
        elif s[STATUS_SUCCESS] > 0:
            self._last_finished_project = next(
                (
                    item.project_name
                    for item in reversed(self.batch_queue.items)
                    if item.status == STATUS_SUCCESS
                ),
                self._active_project_name,
            )
            self.set_page_state("success")
            summary_msg = (
                f"{s[STATUS_SUCCESS]} berhasil, {s[STATUS_FAILED]} gagal, "
                f"{s[STATUS_SKIPPED]} dilewati"
            )
            self.lbl_succ_duration.setText(
                f"Batch selesai ({summary_msg}) · Total {total_str}"
            )
            self.log_view.append_log_line(f"[BATCH] Selesai: {summary_msg} ({total_str}).")
            self.run_finished.emit(
                "success",
                "Antrean Batch ODM selesai",
                f"{summary_msg} dalam {total_str}.",
            )
            kmz_path = (
                find_kmz_file(self.workspace_dir, self._active_project_name)
                if self._active_project_name
                else None
            )
            if kmz_path:
                self.btn_open_kmz.setEnabled(True)
                self.lbl_succ_kmz_info.setText(
                    "Orthophoto KMZ proyek terakhir siap dibuka di Google Earth."
                )
            else:
                self.btn_open_kmz.setEnabled(False)
                self.lbl_succ_kmz_info.setText(
                    "Gunakan Buka Folder Hasil untuk melihat keluaran tiap proyek."
                )

            if self.batch_queue.should_trigger_shutdown(
                self.toggle_shutdown["toggle"].isChecked()
            ):
                self.shutdown_banner.setVisible(True)
                self.shutdown_banner.start_countdown(60)
                trigger_system_shutdown(60)
        else:
            self.set_page_state("failed")
            fail_msg = (
                f"Tidak ada proyek berhasil ({s[STATUS_FAILED]} gagal, "
                f"{s[STATUS_SKIPPED]} dilewati)."
            )
            self.lbl_error_message.setText(fail_msg)
            self.log_view.append_log_line(f"[BATCH] {fail_msg}")
            self.run_finished.emit("failed", "Antrean Batch ODM gagal", fail_msg)

        self._refresh_queue_ui()
