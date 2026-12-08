"""
Halaman WebODM (PySide6) untuk ODM Studio Pro.
Mengelola server antarmuka web WebODM, deteksi jalur instalasi,
pembukaan dashboard localhost:8000, pembersihan RAM via WSL shutdown,
dan penampil log real-time.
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
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

import config
import odm_engine
from ui.widgets import (
    Card,
    DangerButton,
    LogView,
    PrimaryButton,
    SecondaryButton,
    SectionLabel,
    StatusPill,
)


class WebODMSignals(QObject):
    """Sinyal Qt untuk komunikasi thread kerja WebODM ke antarmuka utama."""

    sig_log = Signal(str)
    sig_start_finished = Signal(int)
    sig_stop_finished = Signal(int, int)


class WebODMPage(QWidget):
    """Halaman kontrol server WebODM dan pemantauan log langsung."""

    webodm_path_changed = Signal(str)

    def __init__(self, parent: QWidget | None = None, is_demo_mode: bool = False):
        super().__init__(parent)
        self.is_demo_mode = is_demo_mode
        self.server_state = "ready"
        self.worker_thread: Optional[threading.Thread] = None

        cfg = config.load_config()
        self.workspace_dir = (
            cfg.get("workspace_dir") or config.get_default_workspace()
        )
        self.webodm_path = config.find_webodm_path(cfg)
        if self.is_demo_mode and not self.webodm_path:
            self.webodm_path = r"D:\WebODM"

        self.signals = WebODMSignals()
        self.signals.sig_log.connect(self._on_log_received)
        self.signals.sig_start_finished.connect(self._on_start_finished)
        self.signals.sig_stop_finished.connect(self._on_stop_finished)

        self.setup_ui()
        self.refresh_path_display()

    def setup_ui(self):
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(0)

        self.scroll_area = QScrollArea(self)
        self.scroll_area.setObjectName("webodm_scroll_area")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.NoFrame)
        self.scroll_area.setStyleSheet(
            "QScrollArea#webodm_scroll_area { background: transparent; border: none; }"
        )

        self.scroll_content = QWidget(self.scroll_area)
        self.scroll_content.setObjectName("webodm_scroll_content")
        self.scroll_content.setStyleSheet(
            "QWidget#webodm_scroll_content { background: transparent; }"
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

        self.lbl_title = QLabel("WebODM", self)
        self.lbl_title.setObjectName("page_title")
        title_col.addWidget(self.lbl_title)

        self.lbl_subtitle = QLabel(
            "Manajemen server lokal WebODM untuk inspeksi peta, kontur, dan pengukuran volume di peramban",
            self,
        )
        self.lbl_subtitle.setStyleSheet("font-size: 14px; color: #8D96A5;")
        title_col.addWidget(self.lbl_subtitle)

        header_layout.addLayout(title_col)
        header_layout.addStretch()

        self.status_pill = StatusPill("Siap", status="info", parent=self)
        header_layout.addWidget(self.status_pill, alignment=Qt.AlignVCenter)

        root_layout.addLayout(header_layout)

        cards_row = QHBoxLayout()
        cards_row.setSpacing(28)

        self.control_card = Card(self)
        ctrl_layout = self.control_card.layout_container
        ctrl_layout.setSpacing(16)

        lbl_sec_server = SectionLabel("KONFIGURASI & KONTROL SERVER", self.control_card)
        ctrl_layout.addWidget(lbl_sec_server)

        self.path_box = QFrame(self.control_card)
        self.path_box.setObjectName("stat_card")
        self.path_box.setAttribute(Qt.WA_StyledBackground, True)
        path_layout = QVBoxLayout(self.path_box)
        path_layout.setContentsMargins(18, 14, 18, 14)
        path_layout.setSpacing(6)

        path_top_row = QHBoxLayout()
        lbl_path_caption = QLabel("Jalur Instalasi WebODM Aktif", self.path_box)
        lbl_path_caption.setStyleSheet("font-size: 12px; color: #8D96A5; font-weight: 600;")
        path_top_row.addWidget(lbl_path_caption)
        path_top_row.addStretch()

        self.lbl_path_status = QLabel("", self.path_box)
        self.lbl_path_status.setStyleSheet("font-size: 12px; font-weight: 600;")
        path_top_row.addWidget(self.lbl_path_status)
        path_layout.addLayout(path_top_row)

        self.lbl_webodm_path = QLabel("", self.path_box)
        self.lbl_webodm_path.setStyleSheet(
            "font-family: 'JetBrains Mono', Consolas, monospace;"
            "font-size: 14px;"
            "font-weight: 600;"
        )
        self.lbl_webodm_path.setWordWrap(True)
        path_layout.addWidget(self.lbl_webodm_path)

        self.lbl_workspace_info = QLabel("", self.path_box)
        self.lbl_workspace_info.setStyleSheet("font-size: 12px; color: #8D96A5;")
        path_layout.addWidget(self.lbl_workspace_info)

        ctrl_layout.addWidget(self.path_box)

        folder_row = QHBoxLayout()
        folder_row.setSpacing(12)

        self.btn_choose_folder = SecondaryButton("Pilih Folder WebODM", self.control_card)
        self.btn_choose_folder.setFixedHeight(46)
        self.btn_choose_folder.clicked.connect(self.choose_webodm_folder)
        folder_row.addWidget(self.btn_choose_folder)

        self.btn_detect_auto = SecondaryButton("Deteksi Otomatis", self.control_card)
        self.btn_detect_auto.setFixedHeight(46)
        self.btn_detect_auto.clicked.connect(self.auto_detect_webodm_path)
        folder_row.addWidget(self.btn_detect_auto)
        folder_row.addStretch()

        ctrl_layout.addLayout(folder_row)
        ctrl_layout.addStretch()

        action_top_row = QHBoxLayout()
        action_top_row.setSpacing(12)

        self.btn_start_webodm = PrimaryButton("Jalankan WebODM", self.control_card)
        self.btn_start_webodm.clicked.connect(self.start_webodm)
        action_top_row.addWidget(self.btn_start_webodm, stretch=1)

        self.btn_open_dashboard = SecondaryButton(
            "Buka Dashboard (localhost:8000)", self.control_card
        )
        self.btn_open_dashboard.clicked.connect(self.open_dashboard)
        action_top_row.addWidget(self.btn_open_dashboard, stretch=1)

        ctrl_layout.addLayout(action_top_row)

        self.btn_stop_webodm = DangerButton(
            "Matikan WebODM && Bebaskan RAM", self.control_card
        )
        self.btn_stop_webodm.clicked.connect(self.stop_webodm)
        ctrl_layout.addWidget(self.btn_stop_webodm)

        cards_row.addWidget(self.control_card, stretch=3)

        self.info_card = Card(self)
        self.info_card.setFixedWidth(360)
        info_layout = self.info_card.layout_container
        info_layout.setSpacing(12)

        lbl_sec_info = SectionLabel("PANDUAN & ALOKASI MEMORI", self.info_card)
        info_layout.addWidget(lbl_sec_info)

        lbl_info_title = QLabel("Kapan Menggunakan WebODM?", self.info_card)
        lbl_info_title.setStyleSheet("font-size: 17px; font-weight: 600;")
        info_layout.addWidget(lbl_info_title)

        lbl_info_body = QLabel(
            "Gunakan halaman Proses ODM (CLI Runner) untuk pemrosesan cepat Orthophoto, DSM/DTM, dan KMZ.\n\n"
            "Gunakan WebODM bila memerlukan analisis interaktif di peramban (pengukuran volume, kontur, dan inspeksi 3D).",
            self.info_card,
        )
        lbl_info_body.setStyleSheet("font-size: 13px; color: #8D96A5;")
        lbl_info_body.setWordWrap(True)
        info_layout.addWidget(lbl_info_body)

        wsl_box = QFrame(self.info_card)
        wsl_box.setObjectName("stat_card")
        wsl_box.setAttribute(Qt.WA_StyledBackground, True)
        wsl_layout = QVBoxLayout(wsl_box)
        wsl_layout.setContentsMargins(16, 12, 16, 12)
        wsl_layout.setSpacing(4)

        lbl_wsl_title = QLabel("Pembersihan RAM (WSL2)", wsl_box)
        lbl_wsl_title.setStyleSheet("font-size: 13px; font-weight: 600;")
        wsl_layout.addWidget(lbl_wsl_title)

        lbl_wsl_desc = QLabel(
            "Tombol Matikan WebODM otomatis menghentikan container dan menjalankan "
            "wsl --shutdown agar alokasi RAM kembali ke Windows.",
            wsl_box,
        )
        lbl_wsl_desc.setStyleSheet("font-size: 12px; color: #8D96A5;")
        lbl_wsl_desc.setWordWrap(True)
        wsl_layout.addWidget(lbl_wsl_desc)

        info_layout.addWidget(wsl_box)
        info_layout.addStretch()

        cards_row.addWidget(self.info_card)
        root_layout.addLayout(cards_row)

        self.log_view = LogView(self)
        self.log_view.title_label.setText("LOG SERVER WEBODM")
        self.log_view.text_edit.setMinimumHeight(140)
        root_layout.addWidget(self.log_view, stretch=1)

    def set_server_state(self, state: str):
        """Mengatur status server WebODM: 'ready' (Siap), 'running' (Berjalan), 'stopped' (Berhenti)."""
        self.server_state = state
        if state == "running":
            self.status_pill.set_status("ok", "Berjalan")
        elif state == "stopped":
            self.status_pill.set_status("warn", "Berhenti")
        else:
            self.status_pill.set_status("info", "Siap")

    def refresh_path_display(self):
        """Memperbarui label path instalasi WebODM dan workspace aktif."""
        if self.webodm_path and (os.path.exists(self.webodm_path) or self.is_demo_mode):
            self.lbl_webodm_path.setText(self.webodm_path)
            self.lbl_path_status.setText("Terdeteksi")
            self.lbl_path_status.setStyleSheet("font-size: 12px; font-weight: 600; color: #3DD68C;")
        else:
            self.lbl_webodm_path.setText("Belum diatur (Pilih folder instalasi WebODM)")
            self.lbl_path_status.setText("Belum ditemukan")
            self.lbl_path_status.setStyleSheet("font-size: 12px; font-weight: 600; color: #F5B94A;")

        self.lbl_workspace_info.setText(f"Workspace terhubung: {self.workspace_dir}")

    def auto_detect_webodm_path(self) -> Optional[str]:
        """Mendeteksi ulang jalur instalasi WebODM menggunakan config.find_webodm_path."""
        cfg = config.load_config()
        detected = config.find_webodm_path(cfg)
        self.webodm_path = detected
        self.refresh_path_display()
        if detected:
            self.log_view.append_log_line(f"[INFO] Folder WebODM terdeteksi di: {detected}")
        else:
            self.log_view.append_log_line("[WARN] Folder instalasi WebODM belum ditemukan secara otomatis.")
        return detected

    def choose_webodm_folder(self):
        """Membuka dialog pemilihan folder WebODM dan menyimpannya ke config.json."""
        start_dir = self.webodm_path if (self.webodm_path and os.path.exists(self.webodm_path)) else ""
        chosen = QFileDialog.getExistingDirectory(
            self,
            "Pilih Folder Instalasi WebODM",
            start_dir,
        )
        if chosen:
            self.set_webodm_path(os.path.abspath(chosen), save=True)

    def set_webodm_path(self, new_path: str, save: bool = True):
        """Menetapkan path WebODM aktif dan menyimpannya ke config.json bila diminta."""
        self.webodm_path = os.path.abspath(new_path) if new_path else None
        if save and self.webodm_path:
            cfg = config.load_config()
            cfg["webodm_path"] = self.webodm_path
            config.save_config(cfg)
            self.log_view.append_log_line(
                f"[INFO] Jalur WebODM disimpan ke config.json: {self.webodm_path}"
            )
            self.webodm_path_changed.emit(self.webodm_path)
        self.refresh_path_display()

    def set_workspace(self, workspace_dir: str):
        """Menyinkronkan direktori workspace aktif."""
        self.workspace_dir = workspace_dir
        self.refresh_path_display()

    def _run_in_worker(self, target_fn):
        self.worker_thread = threading.Thread(target=target_fn, daemon=True)
        self.worker_thread.start()
        self.worker_thread.join(timeout=0.05)
        app = QApplication.instance()
        if app is not None:
            app.processEvents()

    def start_webodm(self):
        """Menjalankan server WebODM di thread kerja melalui odm_engine.start_webodm_process."""
        if not self.webodm_path:
            self.webodm_path = config.find_webodm_path()
            self.refresh_path_display()

        if not self.webodm_path or not os.path.exists(self.webodm_path):
            self.log_view.append_log_line(
                "[ERROR] Folder WebODM belum diatur atau tidak ditemukan."
            )
            return

        target_path = self.webodm_path
        target_ws = self.workspace_dir
        self.set_server_state("running")
        self.btn_start_webodm.setEnabled(False)
        self.log_view.append_log_line(
            f"[INFO] Menyiapkan server WebODM di {target_path} (Workspace: {target_ws})..."
        )

        def _worker():
            ret = odm_engine.start_webodm_process(
                webodm_path=target_path,
                workspace_dir=target_ws,
                on_line=lambda line: self.signals.sig_log.emit(line),
            )
            self.signals.sig_start_finished.emit(ret)

        self._run_in_worker(_worker)

    def _on_start_finished(self, return_code: int):
        self.btn_start_webodm.setEnabled(True)
        if return_code == 0:
            self.set_server_state("running")
            self.log_view.append_log_line(
                "[INFO] Server WebODM aktif dan siap diakses pada http://localhost:8000"
            )
        else:
            self.set_server_state("stopped")
            self.log_view.append_log_line(
                f"[ERROR] Gagal menjalankan WebODM (kode keluar: {return_code})."
            )

    def open_dashboard(self):
        """Membuka dashboard WebODM (http://localhost:8000) di peramban."""
        url = "http://localhost:8000"
        self.log_view.append_log_line(f"[INFO] Membuka dashboard WebODM di peramban: {url}")
        webbrowser.open(url)

    def stop_webodm(self):
        """Menghentikan proses WebODM diikuti shutdown_wsl di thread kerja."""
        target_path = self.webodm_path or config.find_webodm_path()
        self.btn_stop_webodm.setEnabled(False)
        self.log_view.append_log_line("[INFO] Menghentikan server WebODM dan membebaskan RAM...")

        def _worker():
            ret_stop = 0
            if target_path and os.path.exists(target_path):
                ret_stop = odm_engine.stop_webodm_process(
                    webodm_path=target_path,
                    on_line=lambda line: self.signals.sig_log.emit(line),
                )
            else:
                self.signals.sig_log.emit(
                    "[WARN] Jalur WebODM tidak ditemukan, langsung menjalankan WSL shutdown..."
                )
            self.signals.sig_log.emit("[INFO] Mengeksekusi wsl --shutdown untuk membebaskan RAM...")
            ret_wsl = odm_engine.shutdown_wsl()
            self.signals.sig_stop_finished.emit(ret_stop, ret_wsl)

        self._run_in_worker(_worker)

    def _on_stop_finished(self, ret_stop: int, ret_wsl: int):
        self.btn_stop_webodm.setEnabled(True)
        self.set_server_state("stopped")
        if ret_wsl == 0:
            self.log_view.append_log_line(
                "[INFO] WebODM dihentikan dan memori RAM WSL berhasil dibebaskan."
            )
        else:
            self.log_view.append_log_line(
                f"[WARN] Perintah penghentian selesai (status WSL: {ret_wsl})."
            )

    def _on_log_received(self, line: str):
        self.log_view.append_log_line(line)
