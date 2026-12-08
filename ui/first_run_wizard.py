"""
Wizard Prasyarat First-Run & Pemeriksaan Sistem untuk ODM Studio Pro (PySide6).
Muncul otomatis saat aplikasi dibuka bila workspace_dir di config.json belum diatur/ada,
atau bila prasyarat utama (Docker Engine & image opendronemap/odm:gpu) belum terpenuhi
(dilewati saat mode --demo).
"""

import os
import threading
import webbrowser
from typing import Optional

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

import config
import odm_engine
from ui.theme import THEMES, build_qss
from ui.widgets import (
    Card,
    PrimaryButton,
    SecondaryButton,
    SectionLabel,
)

ODM_IMAGE_NAME = "opendronemap/odm:gpu"
DOCKER_PULL_CMD = f"docker pull {ODM_IMAGE_NAME}"


def should_show_first_run_wizard(
    config_dict: Optional[dict] = None,
    is_demo_mode: bool = False,
    check_system_prereqs: bool = True,
) -> bool:
    """
    Menentukan apakah wizard setup awal & pemeriksaan prasyarat perlu ditampilkan.
    Bernilai True bila bukan mode demo dan salah satu kondisi berikut terjadi:
    1. workspace_dir belum diatur atau foldernya belum ada di disk.
    2. Docker Engine belum terpasang atau belum berjalan (bila check_system_prereqs=True).
    3. Image ODM (varian GPU atau CPU sesuai perangkat) belum tersedia secara lokal (bila check_system_prereqs=True).
    """
    if is_demo_mode:
        return False
    if config_dict is None:
        config_dict = config.load_config()
    ws = config_dict.get("workspace_dir", "")
    if not ws or not os.path.exists(ws):
        return True

    if check_system_prereqs:
        doc = odm_engine.check_docker_status()
        if not doc.get("installed") or not doc.get("running"):
            return True
        use_gpu = odm_engine.decide_use_gpu(
            bool(odm_engine.check_gpu_info().get("has_nvidia")), config.get_force_cpu(config_dict)
        )
        if not odm_engine.check_odm_image(odm_engine.get_odm_image_name(use_gpu)):
            return True

    return False


class WizardSignals(QObject):
    """Sinyal Qt untuk pembaruan hasil cek prasyarat dan unduhan image di FirstRunWizardDialog."""

    sig_checks_ready = Signal(dict)
    sig_pull_log = Signal(str)
    sig_pull_finished = Signal(int)


class FirstRunWizardDialog(QDialog):
    """Dialog pemeriksaan prasyarat sistem, panduan instalasi Docker/ODM, dan pemilihan workspace."""

    workspace_saved = Signal(str)

    def __init__(
        self,
        parent: QWidget | None = None,
        is_demo_mode: bool = False,
    ):
        super().__init__(parent)
        self.is_demo_mode = is_demo_mode
        self.worker_thread: Optional[threading.Thread] = None
        self.pull_runner = odm_engine.ODMProcessRunner()
        self.last_check_data: dict = {}
        # Varian image mengikuti hasil deteksi GPU; diperbarui di _on_checks_ready.
        self.odm_image_name = ODM_IMAGE_NAME

        self.setWindowTitle("Pemeriksaan Prasyarat & Setup Awal - ODM Studio Pro")
        self.setWindowFlags(self.windowFlags() | Qt.WindowMinMaxButtonsHint)
        self.setMinimumSize(760, 640)
        self.resize(820, 700)
        self.setWindowModality(Qt.ApplicationModal)

        cfg = config.load_config()
        default_ws = cfg.get("workspace_dir") or config.get_default_workspace()
        self.workspace_dir = default_ws

        theme_name = config.get_theme(cfg)
        theme = THEMES.get(theme_name, THEMES["dark"])
        self.setStyleSheet(build_qss(theme))

        self.signals = WizardSignals()
        self.signals.sig_checks_ready.connect(self._on_checks_ready)
        self.signals.sig_pull_log.connect(self._on_pull_log)
        self.signals.sig_pull_finished.connect(self._on_pull_finished)

        self.setup_ui()
        self.run_diagnostics_async()

    def setup_ui(self):
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(20, 20, 20, 20)
        outer_layout.setSpacing(12)

        self.card = Card(self)
        card_layout = self.card.layout_container
        card_layout.setContentsMargins(24, 20, 24, 20)
        card_layout.setSpacing(14)

        # Area Gulir (QScrollArea) agar responsif di semua ukuran layar & DPI scaling
        self.scroll_area = QScrollArea(self.card)
        self.scroll_area.setObjectName("wizard_scroll_area")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.NoFrame)
        self.scroll_area.setStyleSheet(
            "QScrollArea#wizard_scroll_area { background: transparent; border: none; }"
        )

        self.scroll_content = QWidget(self.scroll_area)
        self.scroll_content.setObjectName("wizard_scroll_content")
        self.scroll_content.setStyleSheet(
            "QWidget#wizard_scroll_content { background: transparent; }"
        )
        layout = QVBoxLayout(self.scroll_content)
        layout.setContentsMargins(2, 2, 6, 2)
        layout.setSpacing(14)

        # Header
        lbl_sec = SectionLabel("PEMERIKSAAN PRASYARAT & SETUP AWAL", self.scroll_content)
        layout.addWidget(lbl_sec)

        self.lbl_title = QLabel("Kesiapan Komponen ODM Studio Pro", self.scroll_content)
        self.lbl_title.setStyleSheet("font-size: 22px; font-weight: 700;")
        layout.addWidget(self.lbl_title)

        self.lbl_desc = QLabel(
            "Sebelum memproses peta drone, pastikan folder workspace telah dipilih serta "
            "komponen Docker Desktop dan image OpenDroneMap (opendronemap/odm:gpu) sudah siap.",
            self.scroll_content,
        )
        self.lbl_desc.setStyleSheet("font-size: 13px; color: #8D96A5;")
        self.lbl_desc.setWordWrap(True)
        layout.addWidget(self.lbl_desc)

        # 1. Pemilihan Folder Workspace
        ws_col = QVBoxLayout()
        ws_col.setSpacing(6)

        lbl_ws = QLabel("1. Lokasi Folder Workspace Proyek Drone", self.scroll_content)
        lbl_ws.setStyleSheet("font-size: 14px; font-weight: 600;")
        ws_col.addWidget(lbl_ws)

        ws_row = QHBoxLayout()
        ws_row.setSpacing(12)

        self.entry_workspace = QLineEdit(self.workspace_dir, self.scroll_content)
        self.entry_workspace.setFixedHeight(44)
        self.entry_workspace.setStyleSheet(
            "QLineEdit {"
            "  background-color: rgba(140, 150, 165, 0.12);"
            "  border: 1px solid transparent;"
            "  border-radius: 12px;"
            "  padding: 0 16px;"
            "  font-family: 'JetBrains Mono', Consolas, monospace;"
            "  font-size: 13px;"
            "  font-weight: 500;"
            "}"
            "QLineEdit:focus { border: 1.5px solid #5B9DFF; }"
        )
        ws_row.addWidget(self.entry_workspace, stretch=1)

        self.btn_browse = SecondaryButton("Pilih Folder", self.scroll_content)
        self.btn_browse.setFixedHeight(44)
        self.btn_browse.clicked.connect(self.browse_workspace)
        ws_row.addWidget(self.btn_browse)

        ws_col.addLayout(ws_row)
        layout.addLayout(ws_col)

        # 2. Ringkasan Prasyarat Sistem + Tombol Tindakan Cepat
        diag_header = QHBoxLayout()
        diag_header.setSpacing(10)
        lbl_diag = QLabel("2. Status Komponen & Prasyarat Sistem", self.scroll_content)
        lbl_diag.setStyleSheet("font-size: 14px; font-weight: 600;")
        diag_header.addWidget(lbl_diag)
        diag_header.addStretch()

        self.btn_start_docker = SecondaryButton("Nyalakan Docker Desktop", self.scroll_content)
        self.btn_start_docker.setFixedHeight(36)
        self.btn_start_docker.clicked.connect(self.start_docker_desktop)
        self.btn_start_docker.setVisible(False)
        diag_header.addWidget(self.btn_start_docker)

        self.btn_download_docker = SecondaryButton("Unduh Docker Desktop", self.scroll_content)
        self.btn_download_docker.setFixedHeight(36)
        self.btn_download_docker.clicked.connect(
            lambda: webbrowser.open(config.DOCKER_DOWNLOAD_URL)
        )
        self.btn_download_docker.setVisible(False)
        diag_header.addWidget(self.btn_download_docker)

        layout.addLayout(diag_header)

        self.diag_box = QFrame(self.scroll_content)
        self.diag_box.setObjectName("stat_card")
        self.diag_box.setAttribute(Qt.WA_StyledBackground, True)
        self.diag_box.setMinimumHeight(140)
        self.diag_box.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        diag_layout = QVBoxLayout(self.diag_box)
        diag_layout.setContentsMargins(18, 12, 18, 12)
        diag_layout.setSpacing(8)

        self.item_docker = self._create_check_row("Docker Engine", "Memeriksa...")
        self.item_gpu = self._create_check_row("Akselerasi GPU NVIDIA", "Memeriksa...")
        self.item_image = self._create_check_row("Image opendronemap/odm:gpu", "Memeriksa...")
        self.item_disk = self._create_check_row("Kapasitas Disk Workspace", "Memeriksa...")

        diag_layout.addWidget(self.item_docker["container"])
        diag_layout.addWidget(self.item_gpu["container"])
        diag_layout.addWidget(self.item_image["container"])
        diag_layout.addWidget(self.item_disk["container"])
        layout.addWidget(self.diag_box)

        # 3. Panel Panduan & Tindakan Perbaikan (Muncul otomatis bila Docker / Image belum siap)
        self.guide_box = QFrame(self.scroll_content)
        self.guide_box.setObjectName("stat_card")
        self.guide_box.setAttribute(Qt.WA_StyledBackground, True)
        self.guide_box.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.MinimumExpanding)
        self.guide_box.setStyleSheet(
            "QFrame#stat_card {"
            "  background-color: rgba(245, 185, 74, 0.10);"
            "  border: 1px solid rgba(245, 185, 74, 0.35);"
            "  border-radius: 14px;"
            "}"
        )
        guide_layout = QVBoxLayout(self.guide_box)
        guide_layout.setContentsMargins(18, 14, 18, 14)
        guide_layout.setSpacing(10)

        self.lbl_guide_title = QLabel("PANDUAN PENYIAPAN KOMPONEN", self.guide_box)
        self.lbl_guide_title.setStyleSheet("font-size: 12px; font-weight: 700; color: #F5B94A;")
        guide_layout.addWidget(self.lbl_guide_title)

        self.lbl_guide_steps = QLabel("", self.guide_box)
        self.lbl_guide_steps.setStyleSheet("font-size: 13px;")
        self.lbl_guide_steps.setWordWrap(True)
        self.lbl_guide_steps.setMinimumHeight(80)
        self.lbl_guide_steps.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.lbl_guide_steps.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.MinimumExpanding)
        guide_layout.addWidget(self.lbl_guide_steps)

        # Baris aksi khusus unduh image ODM
        pull_action_row = QHBoxLayout()
        pull_action_row.setSpacing(10)

        self.btn_pull_image = PrimaryButton("Unduh Image ODM Sekarang (docker pull)", self.guide_box)
        self.btn_pull_image.setFixedHeight(38)
        self.btn_pull_image.clicked.connect(self.pull_odm_image)
        self.btn_pull_image.setVisible(False)
        pull_action_row.addWidget(self.btn_pull_image)

        self.btn_copy_pull_cmd = SecondaryButton("Salin Perintah Terminal", self.guide_box)
        self.btn_copy_pull_cmd.setFixedHeight(38)
        self.btn_copy_pull_cmd.clicked.connect(self.copy_pull_command)
        self.btn_copy_pull_cmd.setVisible(False)
        pull_action_row.addWidget(self.btn_copy_pull_cmd)

        pull_action_row.addStretch()
        guide_layout.addLayout(pull_action_row)

        self.lbl_pull_progress = QLabel("", self.guide_box)
        self.lbl_pull_progress.setStyleSheet(
            "font-family: 'JetBrains Mono', Consolas, monospace; font-size: 12px; color: #5B9DFF;"
        )
        self.lbl_pull_progress.setWordWrap(True)
        self.lbl_pull_progress.setVisible(False)
        guide_layout.addWidget(self.lbl_pull_progress)

        self.guide_box.setVisible(False)
        layout.addWidget(self.guide_box)

        self.lbl_error = QLabel("", self.scroll_content)
        self.lbl_error.setStyleSheet("font-size: 13px; color: #FF7A7A; font-weight: 600;")
        self.lbl_error.setVisible(False)
        layout.addWidget(self.lbl_error)

        layout.addStretch()

        self.scroll_area.setWidget(self.scroll_content)
        card_layout.addWidget(self.scroll_area, stretch=1)

        # Baris Tombol Bawah (Selalu terlihat di bagian bawah kartu)
        btn_row = QHBoxLayout()
        btn_row.setSpacing(14)

        self.btn_refresh = SecondaryButton("Periksa Ulang", self.card)
        self.btn_refresh.clicked.connect(self.run_diagnostics_async)
        btn_row.addWidget(self.btn_refresh)

        self.btn_save = PrimaryButton("Simpan && Masuk ke Aplikasi", self.card)
        self.btn_save.clicked.connect(self.save_and_close)
        btn_row.addWidget(self.btn_save, stretch=1)

        card_layout.addLayout(btn_row)
        outer_layout.addWidget(self.card)

    def _create_check_row(self, label_text: str, status_text: str) -> dict:
        container = QWidget(self.diag_box)
        container.setMinimumHeight(26)
        row = QHBoxLayout(container)
        row.setContentsMargins(0, 2, 0, 2)
        row.setSpacing(10)

        dot = QLabel("●", container)
        dot.setStyleSheet("font-size: 14px; color: #8D96A5;")
        row.addWidget(dot)

        lbl_name = QLabel(label_text, container)
        lbl_name.setStyleSheet("font-size: 13px; font-weight: 600;")
        row.addWidget(lbl_name)
        row.addStretch()

        lbl_val = QLabel(status_text, container)
        lbl_val.setStyleSheet("font-size: 13px; color: #8D96A5;")
        row.addWidget(lbl_val)

        return {"container": container, "layout": row, "dot": dot, "name": lbl_name, "val": lbl_val}

    def browse_workspace(self):
        current = self.entry_workspace.text().strip()
        start_dir = current if (current and os.path.exists(current)) else ""
        chosen = QFileDialog.getExistingDirectory(
            self, "Pilih Folder Workspace Proyek Drone", start_dir
        )
        if chosen:
            self.entry_workspace.setText(os.path.abspath(chosen))
            self.run_diagnostics_async()

    def start_docker_desktop(self):
        """Menyalakan Docker Desktop di background dari dalam wizard."""
        started = odm_engine.start_docker_desktop_background()
        if started:
            self.lbl_pull_progress.setText(
                "Menjalankan Docker Desktop di latar belakang... Tunggu 15-30 detik lalu klik 'Periksa Ulang'."
            )
        else:
            self.lbl_pull_progress.setText(
                "Gagal menyalakan otomatis. Silakan buka aplikasi Docker Desktop dari Start Menu Windows."
            )
        self.lbl_pull_progress.setVisible(True)

    def copy_pull_command(self):
        """Menyalin perintah docker pull opendronemap/odm:gpu ke clipboard."""
        app = QApplication.instance()
        if app is not None:
            app.clipboard().setText(self.docker_pull_cmd)
        self.lbl_pull_progress.setText(
            f"Perintah '{self.docker_pull_cmd}' berhasil disalin. Tempel dan jalankan di PowerShell / Terminal."
        )
        self.lbl_pull_progress.setVisible(True)

    def pull_odm_image(self):
        """Menjalankan docker pull opendronemap/odm:gpu secara asinkron dengan umpan balik progres."""
        if self.pull_runner.is_running():
            return
        self.btn_pull_image.setEnabled(False)
        self.btn_pull_image.setText("Mengunduh Image ODM...")
        self.lbl_pull_progress.setText(f"Menjalankan: {self.docker_pull_cmd} ...")
        self.lbl_pull_progress.setVisible(True)

        cmd = ["docker", "pull", self.odm_image_name]
        self.pull_runner.start(
            cmd_list=cmd,
            on_line=lambda line: self.signals.sig_pull_log.emit(line),
            on_finish=lambda code: self.signals.sig_pull_finished.emit(code),
        )

    def _on_pull_log(self, line: str):
        self.lbl_pull_progress.setText(f"Progres unduhan: {line}")
        self.lbl_pull_progress.setVisible(True)

    def _on_pull_finished(self, return_code: int):
        self.btn_pull_image.setEnabled(True)
        self.btn_pull_image.setText("Unduh Image ODM Sekarang (docker pull)")
        if return_code == 0:
            self.lbl_pull_progress.setText(
                f"Image {self.odm_image_name} berhasil diunduh! Memperbarui status..."
            )
            self.run_diagnostics_async()
        else:
            self.lbl_pull_progress.setText(
                f"Unduhan gagal (kode keluar {return_code}). Pastikan Docker Desktop aktif dan internet terhubung."
            )

    def run_diagnostics_async(self):
        target_ws = self.entry_workspace.text().strip() or self.workspace_dir
        if self.is_demo_mode:
            self._on_checks_ready(
                {
                    "docker": {"installed": True, "running": True},
                    "gpu": {"has_nvidia": True, "name": "NVIDIA GeForce RTX"},
                    "image": True,
                    "disk": {"free_gb": 48.5, "status": "safe"},
                }
            )
            return

        def _worker():
            doc = odm_engine.check_docker_status()
            gpu = odm_engine.check_gpu_info()
            use_gpu = odm_engine.decide_use_gpu(bool(gpu.get("has_nvidia")), config.get_force_cpu())
            image_name = odm_engine.get_odm_image_name(use_gpu)
            img = odm_engine.check_odm_image(image_name)
            disk = odm_engine.check_disk_space(target_ws)
            try:
                self.signals.sig_checks_ready.emit(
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

        self.worker_thread = threading.Thread(target=_worker, daemon=True)
        self.worker_thread.start()
        self.worker_thread.join(timeout=0.05)
        app = QApplication.instance()
        if app is not None:
            app.processEvents()

    @property
    def docker_pull_cmd(self) -> str:
        return f"docker pull {self.odm_image_name}"

    def _on_checks_ready(self, data: dict):
        self.last_check_data = data
        use_gpu = data.get("use_gpu", bool(data.get("gpu", {}).get("has_nvidia")))
        self.odm_image_name = data.get("image_name") or odm_engine.get_odm_image_name(use_gpu)
        self.item_image["name"].setText(f"Image {self.odm_image_name}")
        doc = data.get("docker", {})
        docker_installed = bool(doc.get("installed"))
        docker_running = bool(doc.get("running"))

        if docker_running:
            self.item_docker["dot"].setStyleSheet("font-size: 14px; color: #3DD68C;")
            self.item_docker["val"].setText("Terpasang & Siap")
            self.btn_download_docker.setVisible(False)
            self.btn_start_docker.setVisible(False)
        elif docker_installed:
            self.item_docker["dot"].setStyleSheet("font-size: 14px; color: #F5B94A;")
            self.item_docker["val"].setText("Terpasang (Belum Aktif)")
            self.btn_download_docker.setVisible(False)
            self.btn_start_docker.setVisible(True)
        else:
            self.item_docker["dot"].setStyleSheet("font-size: 14px; color: #FF7A7A;")
            self.item_docker["val"].setText("Belum Terpasang")
            self.btn_download_docker.setVisible(True)
            self.btn_start_docker.setVisible(False)

        gpu = data.get("gpu", {})
        if gpu.get("has_nvidia"):
            self.item_gpu["dot"].setStyleSheet("font-size: 14px; color: #3DD68C;")
            self.item_gpu["val"].setText(f"{gpu.get('name', 'NVIDIA')} (CUDA Aktif)")
        else:
            self.item_gpu["dot"].setStyleSheet("font-size: 14px; color: #8D96A5;")
            self.item_gpu["val"].setText("CPU Mode (lebih lambat, memakai image CPU)")

        img_ok = bool(data.get("image", False))
        if img_ok:
            self.item_image["dot"].setStyleSheet("font-size: 14px; color: #3DD68C;")
            self.item_image["val"].setText("Sudah Terunduh & Siap")
        else:
            self.item_image["dot"].setStyleSheet("font-size: 14px; color: #FF7A7A;")
            self.item_image["val"].setText("Belum Terunduh (Wajib untuk Proses ODM)")

        disk = data.get("disk", {})
        free_gb = disk.get("free_gb", 0.0)
        st = disk.get("status", "danger")
        if st == "safe":
            self.item_disk["dot"].setStyleSheet("font-size: 14px; color: #3DD68C;")
            self.item_disk["val"].setText(f"{free_gb:.1f} GB bebas (Aman)")
        elif st == "warning":
            self.item_disk["dot"].setStyleSheet("font-size: 14px; color: #F5B94A;")
            self.item_disk["val"].setText(f"{free_gb:.1f} GB bebas (Disarankan 20 GB)")
        else:
            self.item_disk["dot"].setStyleSheet("font-size: 14px; color: #FF7A7A;")
            self.item_disk["val"].setText(f"{free_gb:.1f} GB bebas (Kurang dari 20 GB)")

        # Susun panduan langkah penyelesaian sesuai komponen yang belum siap
        guide_messages = []
        if not docker_installed:
            guide_messages.append(
                "• Langkah 1 - Pasang Docker Desktop:\n"
                "  1. Klik tombol 'Unduh Docker Desktop' di kanan atas, lalu jalankan installer-nya.\n"
                "  2. Pastikan opsi 'Use WSL 2 instead of Hyper-V' dicentang saat instalasi, lalu restart PC bila diminta.\n"
                "  3. Buka aplikasi Docker Desktop hingga berstatus aktif, kemudian klik tombol 'Periksa Ulang' di bawah."
            )
            if not img_ok:
                guide_messages.append(
                    f"• Langkah 2 - Unduh Image OpenDroneMap ({self.odm_image_name}):\n"
                    f"  Setelah Docker Desktop aktif, klik 'Periksa Ulang' lalu tekan tombol 'Unduh Image ODM Sekarang'\n"
                    f"  atau jalankan perintah berikut di PowerShell:  {self.docker_pull_cmd}"
                )
            self.btn_pull_image.setVisible(False)
            self.btn_copy_pull_cmd.setVisible(True)
        elif not docker_running:
            guide_messages.append(
                "• Docker Engine Belum Berjalan:\n"
                "  1. Klik tombol 'Nyalakan Docker Desktop' di atas (atau buka Docker Desktop dari Start Menu Windows).\n"
                "  2. Tunggu sekitar 15-30 detik hingga mesin Docker siap, lalu klik tombol 'Periksa Ulang'."
            )
            if not img_ok:
                guide_messages.append(
                    f"• Image {self.odm_image_name} Belum Terunduh:\n"
                    f"  Setelah Docker aktif, Anda dapat mengunduh image ODM langsung dari jendela ini ({self.docker_pull_cmd})."
                )
            self.btn_pull_image.setVisible(False)
            self.btn_copy_pull_cmd.setVisible(True)
        elif not img_ok:
            guide_messages.append(
                f"• Image {self.odm_image_name} Belum Terunduh:\n"
                "  1. Klik tombol 'Unduh Image ODM Sekarang (docker pull)' di bawah untuk mengunduh otomatis (~3-5 GB),\n"
                f"     atau klik 'Salin Perintah Terminal' lalu jalankan `{self.docker_pull_cmd}` di PowerShell.\n"
                "  2. Setelah unduhan selesai 100%, klik tombol 'Periksa Ulang'."
            )
            self.btn_pull_image.setVisible(True)
            self.btn_copy_pull_cmd.setVisible(True)
        else:
            self.btn_pull_image.setVisible(False)
            self.btn_copy_pull_cmd.setVisible(False)

        if guide_messages:
            full_guide_text = "\n\n".join(guide_messages)
            self.lbl_guide_steps.setText(full_guide_text)
            line_count = full_guide_text.count("\n") + 1
            self.lbl_guide_steps.setMinimumHeight(max(84, line_count * 22))
            self.guide_box.setMinimumHeight(max(150, line_count * 22 + 76))
            self.guide_box.setVisible(True)
        else:
            self.guide_box.setVisible(False)

    def save_and_close(self) -> Optional[str]:
        """Menyimpan folder workspace yang dipilih ke config.json dan menutup wizard."""
        target = self.entry_workspace.text().strip()
        if not target:
            self.lbl_error.setText("Folder workspace tidak boleh kosong.")
            self.lbl_error.setVisible(True)
            return None

        target_abs = os.path.abspath(target)
        os.makedirs(target_abs, exist_ok=True)
        cfg = config.load_config()
        cfg["workspace_dir"] = target_abs
        config.save_config(cfg)

        self.lbl_error.setVisible(False)
        self.workspace_saved.emit(target_abs)
        self.accept()
        return target_abs
