"""
Halaman Pengaturan & Diagnostik (PySide6) untuk ODM Studio Pro.
Menyediakan Kartu Direktori (Workspace Proyek & Instalasi WebODM),
Kartu Diagnostik & Utilitas Sistem (Docker, GPU, Image ODM, Disk, WSL Shutdown),
Kartu Tampilan (pilihan tema Gelap / Terang yang tersinkronisasi),
serta Kartu Pintasan (membuat shortcut Desktop / Start Menu untuk versi portable).
"""

import os
import threading
import webbrowser
from typing import Optional

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

import config
import odm_engine
import shortcuts
from ui.widgets import (
    Card,
    DangerButton,
    PrimaryButton,
    SecondaryButton,
    SectionLabel,
    SegmentedControl,
)


class SettingsSignals(QObject):
    """Sinyal Qt untuk pembaruan hasil diagnostik dan utilitas dari worker thread."""

    sig_diagnostics_ready = Signal(dict)
    sig_utility_feedback = Signal(str, str)
    sig_shortcut_feedback = Signal(bool, str)


class SettingsPage(QWidget):
    """Halaman Pengaturan direktori, diagnostik sistem, dan tema tampilan."""

    workspace_changed = Signal(str)
    webodm_path_changed = Signal(str)
    theme_changed = Signal(str)
    processing_mode_changed = Signal(bool)

    def __init__(self, parent: QWidget | None = None, is_demo_mode: bool = False):
        super().__init__(parent)
        self.is_demo_mode = is_demo_mode
        self.worker_thread: Optional[threading.Thread] = None

        cfg = config.load_config()
        self.workspace_dir = (
            cfg.get("workspace_dir") or config.get_default_workspace()
        )
        self.webodm_path = config.find_webodm_path(cfg) or ""
        if self.is_demo_mode and not self.webodm_path:
            self.webodm_path = r"D:\WebODM"

        self.current_theme = config.get_theme(cfg)
        self.force_cpu = config.get_force_cpu(cfg)

        self.signals = SettingsSignals()
        self.signals.sig_diagnostics_ready.connect(self._on_diagnostics_ready)
        self.signals.sig_utility_feedback.connect(self._on_utility_feedback)
        self.signals.sig_shortcut_feedback.connect(self._on_shortcut_feedback)

        self.setup_ui()
        self.run_diagnostics_async()

    def setup_ui(self):
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(0)

        self.scroll_area = QScrollArea(self)
        self.scroll_area.setObjectName("settings_scroll_area")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.NoFrame)
        self.scroll_area.setStyleSheet(
            "QScrollArea#settings_scroll_area { background: transparent; border: none; }"
        )

        self.scroll_content = QWidget(self.scroll_area)
        self.scroll_content.setObjectName("settings_scroll_content")
        self.scroll_content.setStyleSheet(
            "QWidget#settings_scroll_content { background: transparent; }"
        )
        root_layout = QVBoxLayout(self.scroll_content)
        root_layout.setContentsMargins(40, 28, 40, 24)
        root_layout.setSpacing(20)

        self.scroll_area.setWidget(self.scroll_content)
        outer_layout.addWidget(self.scroll_area)

        header_layout = QHBoxLayout()
        header_layout.setSpacing(16)

        title_col = QVBoxLayout()
        title_col.setSpacing(4)

        self.lbl_title = QLabel("Pengaturan", self)
        self.lbl_title.setObjectName("page_title")
        title_col.addWidget(self.lbl_title)

        self.lbl_subtitle = QLabel(
            "Konfigurasi direktori kerja, pemeriksaan prasyarat perangkat keras, dan tema tampilan",
            self,
        )
        self.lbl_subtitle.setStyleSheet("font-size: 14px; color: #8D96A5;")
        title_col.addWidget(self.lbl_subtitle)

        header_layout.addLayout(title_col)
        header_layout.addStretch()

        self.btn_refresh_diag = SecondaryButton("Periksa Ulang Sistem", self)
        self.btn_refresh_diag.setFixedHeight(46)
        self.btn_refresh_diag.clicked.connect(self.run_diagnostics_async)
        header_layout.addWidget(self.btn_refresh_diag, alignment=Qt.AlignVCenter)

        root_layout.addLayout(header_layout)

        top_row = QHBoxLayout()
        top_row.setSpacing(28)

        self.dir_card = Card(self)
        dir_layout = self.dir_card.layout_container
        dir_layout.setSpacing(16)

        lbl_sec_dir = SectionLabel("DIREKTORI KERJA", self.dir_card)
        dir_layout.addWidget(lbl_sec_dir)

        input_style = (
            "QLineEdit {"
            "  background-color: rgba(140, 150, 165, 0.10);"
            "  border: 1px solid transparent;"
            "  border-radius: 14px;"
            "  padding: 0 16px;"
            "  font-family: 'JetBrains Mono', Consolas, monospace;"
            "  font-size: 13px;"
            "  font-weight: 500;"
            "}"
            "QLineEdit:focus {"
            "  border: 1.5px solid #5B9DFF;"
            "}"
        )

        ws_col = QVBoxLayout()
        ws_col.setSpacing(6)
        lbl_ws = QLabel("Folder Workspace Proyek Drone", self.dir_card)
        lbl_ws.setStyleSheet("font-size: 13px; font-weight: 600;")
        ws_col.addWidget(lbl_ws)

        ws_row = QHBoxLayout()
        ws_row.setSpacing(12)
        self.entry_workspace = QLineEdit(self.workspace_dir, self.dir_card)
        self.entry_workspace.setPlaceholderText("Contoh: D:\\Project_ODM")
        self.entry_workspace.setFixedHeight(48)
        self.entry_workspace.setStyleSheet(input_style)
        ws_row.addWidget(self.entry_workspace, stretch=1)

        self.btn_browse_workspace = SecondaryButton("Pilih Workspace", self.dir_card)
        self.btn_browse_workspace.setFixedHeight(48)
        self.btn_browse_workspace.clicked.connect(self.browse_workspace)
        ws_row.addWidget(self.btn_browse_workspace)
        ws_col.addLayout(ws_row)
        dir_layout.addLayout(ws_col)

        web_col = QVBoxLayout()
        web_col.setSpacing(6)
        lbl_web = QLabel("Folder Instalasi WebODM", self.dir_card)
        lbl_web.setStyleSheet("font-size: 13px; font-weight: 600;")
        web_col.addWidget(lbl_web)

        web_row = QHBoxLayout()
        web_row.setSpacing(12)
        self.entry_webodm = QLineEdit(self.webodm_path, self.dir_card)
        self.entry_webodm.setPlaceholderText("Contoh: D:\\WebODM")
        self.entry_webodm.setFixedHeight(48)
        self.entry_webodm.setStyleSheet(input_style)
        web_row.addWidget(self.entry_webodm, stretch=1)

        self.btn_browse_webodm = SecondaryButton("Pilih WebODM", self.dir_card)
        self.btn_browse_webodm.setFixedHeight(48)
        self.btn_browse_webodm.clicked.connect(self.browse_webodm)
        web_row.addWidget(self.btn_browse_webodm)
        web_col.addLayout(web_row)
        dir_layout.addLayout(web_col)

        save_dir_row = QHBoxLayout()
        save_dir_row.setSpacing(14)

        self.btn_save_dirs = PrimaryButton("Simpan Direktori", self.dir_card)
        self.btn_save_dirs.setFixedHeight(48)
        self.btn_save_dirs.clicked.connect(self.save_directories)
        save_dir_row.addWidget(self.btn_save_dirs)

        self.lbl_dir_saved = QLabel("", self.dir_card)
        self.lbl_dir_saved.setStyleSheet("font-size: 13px; color: #3DD68C; font-weight: 600;")
        save_dir_row.addWidget(self.lbl_dir_saved)
        save_dir_row.addStretch()

        dir_layout.addLayout(save_dir_row)
        top_row.addWidget(self.dir_card, stretch=1)

        self.theme_card = Card(self)
        self.theme_card.setFixedWidth(360)
        theme_layout = self.theme_card.layout_container
        theme_layout.setSpacing(18)

        lbl_sec_theme = SectionLabel("TAMPILAN", self.theme_card)
        theme_layout.addWidget(lbl_sec_theme)

        lbl_theme_title = QLabel("Tema Antarmuka", self.theme_card)
        lbl_theme_title.setStyleSheet("font-size: 18px; font-weight: 600;")
        theme_layout.addWidget(lbl_theme_title)

        lbl_theme_desc = QLabel(
            "Pilih mode warna antarmuka aplikasi. Perubahan berlaku seketika dan "
            "disimpan otomatis ke berkas konfigurasi.",
            self.theme_card,
        )
        lbl_theme_desc.setStyleSheet("font-size: 13px; color: #8D96A5;")
        lbl_theme_desc.setWordWrap(True)
        theme_layout.addWidget(lbl_theme_desc)

        default_theme_idx = 0 if self.current_theme == "dark" else 1
        self.theme_segmented = SegmentedControl(
            ["Gelap", "Terang"],
            parent=self.theme_card,
            default_index=default_theme_idx,
        )
        self.theme_segmented.selection_changed.connect(self._on_theme_segment_changed)
        theme_layout.addWidget(self.theme_segmented)

        self.lbl_active_theme = QLabel(
            f"Tema aktif: {'Mode Gelap' if self.current_theme == 'dark' else 'Mode Terang'}",
            self.theme_card,
        )
        self.lbl_active_theme.setStyleSheet("font-size: 13px; color: #8D96A5; font-weight: 500;")
        theme_layout.addWidget(self.lbl_active_theme)

        lbl_mode_title = QLabel("Mode Pemrosesan", self.theme_card)
        lbl_mode_title.setStyleSheet("font-size: 18px; font-weight: 600;")
        theme_layout.addWidget(lbl_mode_title)

        lbl_mode_desc = QLabel(
            "Otomatis memakai GPU NVIDIA bila terdeteksi. Paksa CPU memakai image "
            "opendronemap/odm:latest tanpa GPU (lebih lambat), berguna bila VRAM kurang "
            "atau driver GPU di Docker bermasalah.",
            self.theme_card,
        )
        lbl_mode_desc.setStyleSheet("font-size: 13px; color: #8D96A5;")
        lbl_mode_desc.setWordWrap(True)
        theme_layout.addWidget(lbl_mode_desc)

        self.mode_segmented = SegmentedControl(
            ["Otomatis", "Paksa CPU"],
            parent=self.theme_card,
            default_index=1 if self.force_cpu else 0,
        )
        self.mode_segmented.selection_changed.connect(self._on_mode_segment_changed)
        theme_layout.addWidget(self.mode_segmented)
        theme_layout.addStretch()

        top_row.addWidget(self.theme_card)
        root_layout.addLayout(top_row)

        self.diag_card = Card(self)
        diag_layout = self.diag_card.layout_container
        diag_layout.setSpacing(18)

        diag_header = QHBoxLayout()
        lbl_sec_diag = SectionLabel("DIAGNOSTIK & UTILITAS SISTEM", self.diag_card)
        diag_header.addWidget(lbl_sec_diag)
        diag_header.addStretch()

        self.lbl_util_feedback = QLabel("", self.diag_card)
        self.lbl_util_feedback.setStyleSheet("font-size: 13px; font-weight: 600;")
        diag_header.addWidget(self.lbl_util_feedback)
        diag_layout.addLayout(diag_header)

        grid = QGridLayout()
        grid.setSpacing(14)

        self.diag_docker = self._create_diag_tile(
            "Docker Engine", "Memeriksa status layanan Docker..."
        )
        self.diag_gpu = self._create_diag_tile(
            "GPU NVIDIA", "Memeriksa dukungan akselerasi CUDA..."
        )
        self.diag_image = self._create_diag_tile(
            "Image opendronemap/odm:gpu", "Memeriksa ketersediaan image lokal..."
        )
        self.diag_disk = self._create_diag_tile(
            "Ruang Disk Workspace", "Menghitung kapasitas penyimpanan bebas..."
        )

        grid.addWidget(self.diag_docker["frame"], 0, 0)
        grid.addWidget(self.diag_gpu["frame"], 0, 1)
        grid.addWidget(self.diag_image["frame"], 1, 0)
        grid.addWidget(self.diag_disk["frame"], 1, 1)
        diag_layout.addLayout(grid)

        util_row = QHBoxLayout()
        util_row.setSpacing(14)

        self.btn_start_docker = PrimaryButton("Nyalakan Docker Desktop", self.diag_card)
        self.btn_start_docker.clicked.connect(self.start_docker_desktop)
        util_row.addWidget(self.btn_start_docker, stretch=1)

        self.btn_download_docker = SecondaryButton("Unduh Docker Desktop", self.diag_card)
        self.btn_download_docker.clicked.connect(self.open_docker_download)
        util_row.addWidget(self.btn_download_docker, stretch=1)

        self.btn_clean_ram = DangerButton("Bersihkan RAM (WSL Shutdown)", self.diag_card)
        self.btn_clean_ram.clicked.connect(self.clean_ram_wsl)
        util_row.addWidget(self.btn_clean_ram, stretch=1)

        diag_layout.addLayout(util_row)
        root_layout.addWidget(self.diag_card)

        self.shortcut_card = Card(self)
        sc_layout = self.shortcut_card.layout_container
        sc_layout.setSpacing(12)

        sc_header = QHBoxLayout()
        sc_header.addWidget(SectionLabel("PINTASAN WINDOWS", self.shortcut_card))
        sc_header.addStretch()
        self.lbl_shortcut_feedback = QLabel("", self.shortcut_card)
        self.lbl_shortcut_feedback.setStyleSheet("font-size: 13px; font-weight: 600;")
        self.lbl_shortcut_feedback.setWordWrap(True)
        sc_header.addWidget(self.lbl_shortcut_feedback, stretch=1)
        sc_layout.addLayout(sc_header)

        lbl_sc_desc = QLabel(
            "ODM Studio adalah aplikasi portable tanpa installer. Buat pintasan agar mudah "
            "dibuka dari Desktop atau Start Menu. Jika ODM_Studio.exe dipindah, buat ulang pintasannya.",
            self.shortcut_card,
        )
        lbl_sc_desc.setWordWrap(True)
        lbl_sc_desc.setStyleSheet("font-size: 13px; color: #8D96A5;")
        sc_layout.addWidget(lbl_sc_desc)

        sc_row = QHBoxLayout()
        sc_row.setSpacing(14)
        self.btn_shortcut_desktop = SecondaryButton("Buat Shortcut di Desktop", self.shortcut_card)
        self.btn_shortcut_desktop.clicked.connect(
            lambda: self.create_shortcut(shortcuts.LOCATION_DESKTOP)
        )
        sc_row.addWidget(self.btn_shortcut_desktop, stretch=1)
        self.btn_shortcut_start = SecondaryButton("Tambah ke Start Menu", self.shortcut_card)
        self.btn_shortcut_start.clicked.connect(
            lambda: self.create_shortcut(shortcuts.LOCATION_START_MENU)
        )
        sc_row.addWidget(self.btn_shortcut_start, stretch=1)
        sc_layout.addLayout(sc_row)

        if shortcuts.get_portable_exe() is None:
            tip = "Tersedia saat aplikasi dijalankan dari ODM_Studio.exe."
            for btn in (self.btn_shortcut_desktop, self.btn_shortcut_start):
                btn.setEnabled(False)
                btn.setToolTip(tip)

        root_layout.addWidget(self.shortcut_card)
        root_layout.addStretch()

    def _create_diag_tile(self, title: str, initial_sub: str) -> dict:
        frame = QFrame(self.diag_card)
        frame.setObjectName("stat_card")
        frame.setAttribute(Qt.WA_StyledBackground, True)
        frame.setMinimumHeight(74)

        layout = QHBoxLayout(frame)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(12)

        dot = QLabel("●", frame)
        dot.setStyleSheet("font-size: 16px; color: #8D96A5;")
        layout.addWidget(dot, alignment=Qt.AlignTop)

        col = QVBoxLayout()
        col.setSpacing(3)
        lbl_title = QLabel(title, frame)
        lbl_title.setStyleSheet("font-size: 14px; font-weight: 600;")
        lbl_sub = QLabel(initial_sub, frame)
        lbl_sub.setStyleSheet("font-size: 12px; color: #8D96A5;")
        lbl_sub.setWordWrap(True)
        col.addWidget(lbl_title)
        col.addWidget(lbl_sub)

        layout.addLayout(col, stretch=1)
        return {"frame": frame, "dot": dot, "title": lbl_title, "sub": lbl_sub}

    def browse_workspace(self):
        start_dir = self.workspace_dir if os.path.exists(self.workspace_dir) else ""
        chosen = QFileDialog.getExistingDirectory(
            self, "Pilih Folder Workspace Proyek", start_dir
        )
        if chosen:
            self.set_workspace(os.path.abspath(chosen), save=True)

    def browse_webodm(self):
        start_dir = self.webodm_path if (self.webodm_path and os.path.exists(self.webodm_path)) else ""
        chosen = QFileDialog.getExistingDirectory(
            self, "Pilih Folder Instalasi WebODM", start_dir
        )
        if chosen:
            self.set_webodm_path(os.path.abspath(chosen), save=True)

    def set_workspace(self, new_workspace: str, save: bool = True, emit_signal: bool = True):
        """Memperbarui jalur workspace proyek dan menyimpannya ke config.json."""
        clean_ws = os.path.abspath(new_workspace.strip()) if new_workspace.strip() else ""
        if not clean_ws:
            return
        self.workspace_dir = clean_ws
        self.entry_workspace.setText(self.workspace_dir)
        if save:
            cfg = config.load_config()
            cfg["workspace_dir"] = self.workspace_dir
            config.save_config(cfg)
            self.lbl_dir_saved.setText("Tersimpan")
        if emit_signal:
            self.workspace_changed.emit(self.workspace_dir)
        self.run_diagnostics_async()

    def set_webodm_path(self, new_webodm_path: str, save: bool = True, emit_signal: bool = True):
        """Memperbarui jalur instalasi WebODM dan menyimpannya ke config.json."""
        clean_web = os.path.abspath(new_webodm_path.strip()) if new_webodm_path.strip() else ""
        self.webodm_path = clean_web
        self.entry_webodm.setText(self.webodm_path)
        if save and clean_web:
            cfg = config.load_config()
            cfg["webodm_path"] = self.webodm_path
            config.save_config(cfg)
            self.lbl_dir_saved.setText("Tersimpan")
        if emit_signal and clean_web:
            self.webodm_path_changed.emit(self.webodm_path)

    def save_directories(self):
        """Menyimpan nilai input Workspace dan WebODM ke config.json sekaligus menyinkronkan."""
        ws_val = self.entry_workspace.text().strip()
        web_val = self.entry_webodm.text().strip()

        cfg = config.load_config()
        if ws_val:
            self.workspace_dir = os.path.abspath(ws_val)
            self.entry_workspace.setText(self.workspace_dir)
            cfg["workspace_dir"] = self.workspace_dir
        if web_val:
            self.webodm_path = os.path.abspath(web_val)
            self.entry_webodm.setText(self.webodm_path)
            cfg["webodm_path"] = self.webodm_path

        config.save_config(cfg)
        self.lbl_dir_saved.setText("Direktori berhasil disimpan")

        if ws_val:
            self.workspace_changed.emit(self.workspace_dir)
        if web_val:
            self.webodm_path_changed.emit(self.webodm_path)
        self.run_diagnostics_async()

    def _on_mode_segment_changed(self, index: int, label: str):
        self.set_force_cpu(index == 1)

    def set_force_cpu(self, force_cpu: bool):
        """Menyimpan mode pemrosesan dan memberi tahu halaman lain agar cek prasyarat diulang."""
        if force_cpu == self.force_cpu:
            return
        self.force_cpu = force_cpu
        config.set_force_cpu(force_cpu)
        self.processing_mode_changed.emit(force_cpu)
        self.run_diagnostics_async()

    def _on_theme_segment_changed(self, index: int, label: str):
        new_theme = "dark" if index == 0 else "light"
        self.select_theme(new_theme)

    def select_theme(self, theme_name: str):
        """Memilih tema ('dark' atau 'light'), menyimpan ke config.json, dan memancarkan sinyal."""
        if theme_name not in ("dark", "light"):
            return
        self.current_theme = theme_name
        config.set_theme(theme_name)
        self.sync_theme_from_external(theme_name)
        self.theme_changed.emit(theme_name)

    def sync_theme_from_external(self, theme_name: str):
        """Menyinkronkan posisi SegmentedControl tema tanpa memicu loop sinyal."""
        self.current_theme = theme_name
        target_idx = 0 if theme_name == "dark" else 1
        self.theme_segmented.selected_index = target_idx
        for idx, btn in enumerate(self.theme_segmented.buttons):
            btn.setChecked(idx == target_idx)
        self.theme_segmented.update_style()
        self.lbl_active_theme.setText(
            f"Tema aktif: {'Mode Gelap' if theme_name == 'dark' else 'Mode Terang'}"
        )

    def _run_in_worker(self, target_fn):
        self.worker_thread = threading.Thread(target=target_fn, daemon=True)
        self.worker_thread.start()
        self.worker_thread.join(timeout=0.05)
        app = QApplication.instance()
        if app is not None:
            app.processEvents()

    def run_diagnostics_async(self):
        """Menjalankan pemeriksaan Docker, GPU, Image ODM, dan Disk di worker thread."""
        if self.is_demo_mode:
            self._on_diagnostics_ready(
                {
                    "docker": {
                        "installed": True,
                        "running": True,
                        "message": "Docker Engine aktif & siap.",
                    },
                    "gpu": {
                        "has_nvidia": True,
                        "name": "NVIDIA GeForce RTX 3060",
                    },
                    "image": True,
                    "disk": {
                        "free_gb": 48.5,
                        "status": "safe",
                    },
                }
            )
            return

        target_ws = self.workspace_dir

        def _worker():
            doc = odm_engine.check_docker_status()
            gpu = odm_engine.check_gpu_info()
            use_gpu = odm_engine.decide_use_gpu(bool(gpu.get("has_nvidia")), config.get_force_cpu())
            image_name = odm_engine.get_odm_image_name(use_gpu)
            img = odm_engine.check_odm_image(image_name)
            disk = odm_engine.check_disk_space(target_ws)
            try:
                self.signals.sig_diagnostics_ready.emit(
                    {
                        "docker": doc,
                        "gpu": gpu,
                        "image": img,
                        "image_name": image_name,
                        "use_gpu": use_gpu,
                        "disk": disk,
                    }
                )
            except RuntimeError:
                # Jendela sudah ditutup sebelum pengecekan selesai.
                pass

        self._run_in_worker(_worker)

    def _on_diagnostics_ready(self, data: dict):
        doc = data.get("docker", {})
        if doc.get("running"):
            self.diag_docker["dot"].setStyleSheet("font-size: 16px; color: #3DD68C;")
            self.diag_docker["sub"].setText("Docker Engine aktif dan siap digunakan")
        elif doc.get("installed"):
            self.diag_docker["dot"].setStyleSheet("font-size: 16px; color: #F5B94A;")
            self.diag_docker["sub"].setText("Terpasang namun belum berjalan")
        else:
            self.diag_docker["dot"].setStyleSheet("font-size: 16px; color: #FF7A7A;")
            self.diag_docker["sub"].setText("Docker Desktop belum terpasang di komputer")

        gpu = data.get("gpu", {})
        if gpu.get("has_nvidia"):
            self.diag_gpu["dot"].setStyleSheet("font-size: 16px; color: #3DD68C;")
            self.diag_gpu["sub"].setText(f"{gpu.get('name', 'NVIDIA')} (CUDA Aktif)")
        else:
            self.diag_gpu["dot"].setStyleSheet("font-size: 16px; color: #8D96A5;")
            self.diag_gpu["sub"].setText("CPU Mode, memakai image CPU (lebih lambat; disarankan GPU NVIDIA)")

        use_gpu = data.get("use_gpu", bool(gpu.get("has_nvidia")))
        image_name = data.get("image_name") or odm_engine.get_odm_image_name(use_gpu)
        self.diag_image["title"].setText(f"Image {image_name}")
        img_ok = data.get("image", False)
        if img_ok:
            self.diag_image["dot"].setStyleSheet("font-size: 16px; color: #3DD68C;")
            self.diag_image["sub"].setText(f"Image {image_name} tersedia di sistem")
        else:
            self.diag_image["dot"].setStyleSheet("font-size: 16px; color: #F5B94A;")
            self.diag_image["sub"].setText(f"Belum terunduh (jalankan: docker pull {image_name})")

        disk = data.get("disk", {})
        free_gb = disk.get("free_gb", 0.0)
        st = disk.get("status", "danger")
        if st == "safe":
            self.diag_disk["dot"].setStyleSheet("font-size: 16px; color: #3DD68C;")
            self.diag_disk["sub"].setText(f"{free_gb:.1f} GB bebas (Aman, minimal 20 GB)")
        elif st == "warning":
            self.diag_disk["dot"].setStyleSheet("font-size: 16px; color: #F5B94A;")
            self.diag_disk["sub"].setText(f"{free_gb:.1f} GB bebas (Peringatan: disarankan 20 GB)")
        else:
            self.diag_disk["dot"].setStyleSheet("font-size: 16px; color: #FF7A7A;")
            self.diag_disk["sub"].setText(f"{free_gb:.1f} GB bebas (Kurang dari batas aman 20 GB)")

    def start_docker_desktop(self) -> bool:
        """Menyalakan Docker Desktop di background via odm_engine.start_docker_desktop_background."""
        started = odm_engine.start_docker_desktop_background()
        if started:
            self._on_utility_feedback("ok", "Perintah menyalakan Docker Desktop telah dikirim.")
        else:
            self._on_utility_feedback("warn", "Gagal menyalakan Docker Desktop secara otomatis.")
        return started

    def open_docker_download(self):
        """Membuka halaman unduhan resmi Docker Desktop di peramban."""
        webbrowser.open(config.DOCKER_DOWNLOAD_URL)
        self._on_utility_feedback("ok", "Membuka halaman unduhan resmi Docker Desktop.")

    def clean_ram_wsl(self):
        """Mengeksekusi odm_engine.shutdown_wsl di thread kerja untuk membebaskan RAM."""
        self.btn_clean_ram.setEnabled(False)

        def _worker():
            ret = odm_engine.shutdown_wsl()
            if ret == 0:
                self.signals.sig_utility_feedback.emit(
                    "ok", "WSL berhasil dimatikan, memori RAM telah dibebaskan."
                )
            else:
                self.signals.sig_utility_feedback.emit(
                    "warn", f"Perintah WSL shutdown selesai dengan kode {ret}."
                )

        self._run_in_worker(_worker)
        self.btn_clean_ram.setEnabled(True)

    def create_shortcut(self, location: str) -> None:
        """Membuat pintasan .lnk ke ODM_Studio.exe di worker thread agar UI tidak membeku."""
        self.btn_shortcut_desktop.setEnabled(False)
        self.btn_shortcut_start.setEnabled(False)
        self.lbl_shortcut_feedback.setStyleSheet("font-size: 13px; color: #8D96A5;")
        self.lbl_shortcut_feedback.setText("Membuat pintasan...")

        def _worker():
            ok, message = shortcuts.create_shortcut(location)
            try:
                self.signals.sig_shortcut_feedback.emit(ok, message)
            except RuntimeError:
                pass

        self._run_in_worker(_worker)

    def _on_shortcut_feedback(self, ok: bool, message: str):
        can_create = shortcuts.get_portable_exe() is not None
        self.btn_shortcut_desktop.setEnabled(can_create)
        self.btn_shortcut_start.setEnabled(can_create)
        color = "#3DD68C" if ok else "#F5B94A"
        self.lbl_shortcut_feedback.setStyleSheet(
            f"font-size: 13px; font-weight: 600; color: {color};"
        )
        self.lbl_shortcut_feedback.setText(message)

    def _on_utility_feedback(self, status: str, message: str):
        color = "#3DD68C" if status == "ok" else "#F5B94A"
        self.lbl_util_feedback.setStyleSheet(f"font-size: 13px; font-weight: 600; color: {color};")
        self.lbl_util_feedback.setText(message)
