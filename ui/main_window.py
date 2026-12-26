"""
Jendela utama ODM Studio Pro (PySide6).
Menyediakan Sidebar navigasi lebar 248 px, QStackedWidget halaman,
kartu status Docker placeholder statis, dan sakelar tema Gelap/Terang.
"""

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

import threading
import config
import odm_engine
from ui.first_run_wizard import FirstRunWizardDialog, should_show_first_run_wizard
from ui.icons import get_app_logo_pixmap, get_svg_icon, get_svg_pixmap, load_app_icon
from ui.pages import (
    AnalysisPage,
    ColabPage,
    CreditsPage,
    ProcessPage,
    ProjectsPage,
    SettingsPage,
    WebODMPage,
)
from ui.theme import THEMES, build_qss
from ui.widgets import NavButton, ToggleSwitch
from PySide6.QtCore import QObject, Signal, QTimer
from PySide6.QtWidgets import QMessageBox

PAGE_PROJECTS = 0
PAGE_PROCESS = 1
PAGE_ANALYSIS = 2
PAGE_WEBODM = 3
PAGE_SETTINGS = 4
PAGE_COLAB = 5
PAGE_CREDITS = 6


class DockerStatusSignals(QObject):
    sig_status_ready = Signal(dict)


class MainWindow(QMainWindow):
    """Jendela utama aplikasi ODM Studio Pro."""

    SIDEBAR_EXPANDED_WIDTH = 248
    SIDEBAR_COLLAPSED_WIDTH = 72

    def __init__(self, parent: QWidget | None = None, is_demo_mode: bool = False):
        super().__init__(parent)
        self.is_demo_mode = is_demo_mode
        self.setWindowTitle("ODM Studio Pro")
        self.setWindowIcon(load_app_icon())
        self.resize(1280, 800)
        self.setMinimumSize(1100, 720)

        # Muat tema dari konfigurasi (fallback ke tema Windows)
        self.current_theme = config.get_theme()

        # Root container
        root = QWidget(self)
        root.setObjectName("root_container")
        self.setCentralWidget(root)

        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # 1. Sidebar (lebar 248 px, dapat diciutkan menjadi 72 px rail ikon)
        self.sidebar_collapsed = False
        self.sidebar = QWidget(root)
        self.sidebar.setObjectName("sidebar_container")
        self.sidebar.setFixedWidth(self.SIDEBAR_EXPANDED_WIDTH)
        self.sidebar_layout = QVBoxLayout(self.sidebar)
        self.sidebar_layout.setContentsMargins(16, 24, 16, 20)
        self.sidebar_layout.setSpacing(8)

        # App Header di Sidebar (Logo aplikasi sekaligus trigger ciutkan/buka sidebar)
        self.header_widget = QWidget(self.sidebar)
        self.header_layout = QHBoxLayout(self.header_widget)
        self.header_layout.setContentsMargins(4, 0, 4, 16)
        self.header_layout.setSpacing(12)

        self.btn_logo_toggle = QPushButton(self.header_widget)
        self.btn_logo_toggle.setObjectName("sidebar_logo_btn")
        self.btn_logo_toggle.setFixedSize(42, 42)
        self.btn_logo_toggle.setCursor(Qt.PointingHandCursor)
        self.btn_logo_toggle.setToolTip("Klik untuk sembunyikan sidebar")
        self.btn_logo_toggle.setAccessibleName("Klik untuk sembunyikan sidebar")
        self.btn_logo_toggle.clicked.connect(self.toggle_sidebar)

        logo_btn_layout = QHBoxLayout(self.btn_logo_toggle)
        logo_btn_layout.setContentsMargins(0, 0, 0, 0)
        logo_btn_layout.setAlignment(Qt.AlignCenter)

        self.logo_label = QLabel(self.btn_logo_toggle)
        self.logo_label.setObjectName("sidebar_logo")
        self.logo_label.setFixedSize(38, 38)
        self.logo_label.setAlignment(Qt.AlignCenter)
        self.logo_label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        logo_btn_layout.addWidget(self.logo_label)

        self.title_container = QWidget(self.header_widget)
        title_col = QVBoxLayout(self.title_container)
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(2)

        self.title_label = QLabel("ODM Studio Pro", self.title_container)
        self.title_label.setObjectName("sidebar_title")
        self.subtitle_label = QLabel("by Akut Wibowo", self.title_container)
        self.subtitle_label.setObjectName("sidebar_subtitle")

        title_col.addWidget(self.title_label)
        title_col.addWidget(self.subtitle_label)

        self.header_layout.addWidget(self.btn_logo_toggle, alignment=Qt.AlignVCenter)
        self.header_layout.addWidget(self.title_container, stretch=1)
        self.sidebar_layout.addWidget(self.header_widget)

        # Menu Navigasi
        self.nav_buttons: list[NavButton] = []
        self.nav_specs = [
            ("Proyek", "folder"),
            ("Proses ODM", "process"),
            ("Analisis Hasil", "analysis"),
            ("WebODM", "webodm"),
            ("Pengaturan", "settings"),
            ("ODM Colab Studio", "cloud"),
            ("Kredit && ODM", "credits"),
        ]

        for idx, (label, icon_name) in enumerate(self.nav_specs):
            btn = NavButton(label, parent=self.sidebar)
            btn.clicked.connect(lambda checked=False, i=idx: self.switch_page(i))
            self.sidebar_layout.addWidget(btn)
            self.nav_buttons.append(btn)

        self.sidebar_layout.addStretch()

        # Kartu Status Docker (tampilan penuh saat terbuka, badge ikon Docker + GPU/CPU saat ciut)
        self.docker_card = QFrame(self.sidebar)
        self.docker_card.setObjectName("stat_card")
        self.docker_card.setAttribute(Qt.WA_StyledBackground, True)
        self.docker_card.setFixedHeight(76)
        self.docker_card_layout = QVBoxLayout(self.docker_card)
        self.docker_card_layout.setContentsMargins(0, 0, 0, 0)
        self.docker_card_layout.setSpacing(0)

        self.docker_expanded_widget = QWidget(self.docker_card)
        expanded_docker_layout = QVBoxLayout(self.docker_expanded_widget)
        expanded_docker_layout.setContentsMargins(14, 10, 14, 10)
        expanded_docker_layout.setSpacing(4)

        self.docker_status_row = QHBoxLayout()
        self.docker_status_row.setSpacing(8)
        self.status_dot = QLabel(self.docker_expanded_widget)
        self.status_dot.setFixedSize(10, 10)

        self.status_text = QLabel("Docker siap", self.docker_expanded_widget)
        self.status_text.setStyleSheet("font-size: 13px; font-weight: 600;")
        self.docker_status_row.addWidget(self.status_dot)
        self.docker_status_row.addWidget(self.status_text)
        self.docker_status_row.addStretch()

        self.gpu_text = QLabel("GPU NVIDIA terdeteksi", self.docker_expanded_widget)
        self.gpu_text.setStyleSheet("font-size: 12px; color: #8D96A5;")

        expanded_docker_layout.addLayout(self.docker_status_row)
        expanded_docker_layout.addWidget(self.gpu_text)
        self.docker_card_layout.addWidget(self.docker_expanded_widget)

        self.docker_compact_widget = QWidget(self.docker_card)
        compact_docker_layout = QVBoxLayout(self.docker_compact_widget)
        compact_docker_layout.setContentsMargins(4, 6, 4, 6)
        compact_docker_layout.setSpacing(2)
        compact_docker_layout.setAlignment(Qt.AlignCenter)

        self.docker_compact_icon = QLabel(self.docker_compact_widget)
        self.docker_compact_icon.setFixedSize(20, 20)
        self.docker_compact_icon.setAlignment(Qt.AlignCenter)
        compact_docker_layout.addWidget(self.docker_compact_icon, alignment=Qt.AlignHCenter)

        self.docker_compact_mode = QLabel("GPU", self.docker_compact_widget)
        self.docker_compact_mode.setAlignment(Qt.AlignCenter)
        self.docker_compact_mode.setStyleSheet(
            "font-size: 11px; font-weight: 700; letter-spacing: 0.5px; color: #3DD68C;"
        )
        compact_docker_layout.addWidget(self.docker_compact_mode, alignment=Qt.AlignHCenter)

        self.docker_compact_widget.setVisible(False)
        self.docker_card_layout.addWidget(self.docker_compact_widget)
        self.docker_card.setToolTip("Docker siap · GPU NVIDIA terdeteksi")
        self.sidebar_layout.addWidget(self.docker_card)

        # Sakelar Tema (Sun / Moon + ToggleSwitch saat terbuka; tombol ikon saat ciut)
        self.theme_bar = QWidget(self.sidebar)
        theme_layout = QHBoxLayout(self.theme_bar)
        theme_layout.setContentsMargins(8, 12, 8, 4)
        theme_layout.setSpacing(12)

        self.theme_icon_label = QLabel(self.theme_bar)
        self.theme_text_label = QLabel("Mode Gelap", self.theme_bar)
        self.theme_text_label.setStyleSheet("font-size: 13px; font-weight: 500;")

        self.theme_toggle = ToggleSwitch(self.theme_bar, checked=(self.current_theme == "dark"))
        self.theme_toggle.toggled.connect(self.on_theme_toggled)

        theme_layout.addWidget(self.theme_icon_label)
        theme_layout.addWidget(self.theme_text_label)
        theme_layout.addStretch()
        theme_layout.addWidget(self.theme_toggle)
        self.sidebar_layout.addWidget(self.theme_bar)

        self.btn_theme_compact = QPushButton(self.sidebar)
        self.btn_theme_compact.setObjectName("sidebar_toggle_btn")
        self.btn_theme_compact.setFixedSize(48, 40)
        self.btn_theme_compact.setIconSize(QSize(18, 18))
        self.btn_theme_compact.setCursor(Qt.PointingHandCursor)
        self.btn_theme_compact.setToolTip("Ganti tema Gelap / Terang")
        self.btn_theme_compact.setAccessibleName("Ganti tema Gelap atau Terang")
        self.btn_theme_compact.setVisible(False)
        self.btn_theme_compact.clicked.connect(
            lambda: self.theme_toggle.setChecked(not self.theme_toggle.isChecked())
        )
        self.sidebar_layout.addWidget(self.btn_theme_compact, alignment=Qt.AlignHCenter)

        root_layout.addWidget(self.sidebar)

        # 2. Main Content Area (QStackedWidget)
        self.stack = QStackedWidget(root)
        self.page_projects = ProjectsPage(self.stack, is_demo_mode=self.is_demo_mode)
        self.page_process = ProcessPage(self.stack, is_demo_mode=self.is_demo_mode)
        self.page_analysis = AnalysisPage(self.stack, is_demo_mode=self.is_demo_mode)
        self.page_webodm = WebODMPage(self.stack, is_demo_mode=self.is_demo_mode)
        self.page_settings = SettingsPage(self.stack, is_demo_mode=self.is_demo_mode)
        self.page_colab = ColabPage(self.stack)
        self.page_credits = CreditsPage(self.stack)

        # Mutual exclusion via callable tanpa impor antar halaman
        self.page_process.set_other_busy_check(self.page_analysis.is_busy)
        self.page_analysis.set_other_busy_check(self.page_process.is_busy)

        self._last_notified_page = PAGE_PROCESS
        self.page_projects.open_in_process_requested.connect(self._on_open_project_in_process)
        self.page_projects.add_to_queue_requested.connect(self._on_add_project_to_queue)
        self.page_projects.workspace_changed.connect(self._on_workspace_changed)
        self.page_projects.projects_refreshed.connect(self._on_projects_refreshed)
        self.page_process.open_prereq_wizard_requested.connect(self.open_prerequisite_wizard)
        self.page_process.open_analysis_requested.connect(self._on_open_project_in_analysis)
        self.page_process.run_finished.connect(
            lambda s, t, m: self.notify_run_finished(s, t, m, page_index=PAGE_PROCESS)
        )
        self.page_analysis.run_finished.connect(
            lambda s, t, m: self.notify_run_finished(s, t, m, page_index=PAGE_ANALYSIS)
        )
        self.tray_icon = None  # dibuat saat notifikasi pertama
        self.page_settings.workspace_changed.connect(self._on_workspace_changed)
        self.page_settings.webodm_path_changed.connect(self._on_webodm_path_changed)
        self.page_settings.theme_changed.connect(self._on_settings_theme_changed)
        self.page_settings.processing_mode_changed.connect(self._on_processing_mode_changed)
        self.page_webodm.webodm_path_changed.connect(self._on_webodm_path_changed)

        self.stack.addWidget(self.page_projects)  # PAGE_PROJECTS (0)
        self.stack.addWidget(self.page_process)   # PAGE_PROCESS  (1)
        self.stack.addWidget(self.page_analysis)  # PAGE_ANALYSIS (2)
        self.stack.addWidget(self.page_webodm)    # PAGE_WEBODM   (3)
        self.stack.addWidget(self.page_settings)  # PAGE_SETTINGS (4)
        self.stack.addWidget(self.page_colab)     # PAGE_COLAB    (5)
        self.stack.addWidget(self.page_credits)   # PAGE_CREDITS  (6)

        root_layout.addWidget(self.stack, stretch=1)

        # Inisialisasi sinyal status Docker di background
        self.docker_signals = DockerStatusSignals()
        self.docker_signals.sig_status_ready.connect(self._on_docker_status_ready)

        self.docker_timer = QTimer(self)
        self.docker_timer.setInterval(30000)  # Polling tiap 30 detik
        self.docker_timer.timeout.connect(self.check_docker_async)
        self.docker_timer.start()

        self.last_docker_status = {}
        self._wizard_shown_once = False
        self.first_run_wizard: FirstRunWizardDialog | None = None
        if should_show_first_run_wizard(is_demo_mode=self.is_demo_mode):
            self._init_first_run_wizard()

        # Inisialisasi halaman aktif dan tampilan tema
        self.switch_page(PAGE_PROJECTS)
        self.apply_theme(self.current_theme)
        self.check_docker_async()

    def _init_first_run_wizard(self):
        if self.first_run_wizard is None:
            self.first_run_wizard = FirstRunWizardDialog(
                self, is_demo_mode=self.is_demo_mode
            )
            self.first_run_wizard.workspace_saved.connect(self._on_workspace_changed)
            self.first_run_wizard.finished.connect(self._on_wizard_finished)

    def _on_wizard_finished(self, _result: int):
        self.check_docker_async()
        if hasattr(self.page_process, "run_system_checks_async"):
            self.page_process.run_system_checks_async()
        if hasattr(self.page_settings, "run_diagnostics_async"):
            self.page_settings.run_diagnostics_async()

    def open_prerequisite_wizard(self):
        """Membuka dialog pemeriksaan prasyarat dan setup awal secara manual maupun otomatis."""
        self._init_first_run_wizard()
        if self.first_run_wizard is not None:
            self.first_run_wizard.run_diagnostics_async()
            self.first_run_wizard.show()
            self.first_run_wizard.raise_()
            self.first_run_wizard.activateWindow()

    def showEvent(self, event):
        super().showEvent(event)
        if self.first_run_wizard is not None and not self._wizard_shown_once:
            self._wizard_shown_once = True
            self.first_run_wizard.show()
            self.first_run_wizard.raise_()

    def check_docker_async(self):
        """Mengecek status Docker & GPU di thread pekerja."""
        if self.is_demo_mode:
            self._on_docker_status_ready({
                "docker": {"running": True, "installed": True},
                "gpu": {"has_nvidia": True, "name": "RTX 3060"},
            })
            return

        import threading

        def _worker():
            doc = odm_engine.check_docker_status()
            gpu = odm_engine.check_gpu_info()
            try:
                self.docker_signals.sig_status_ready.emit({"docker": doc, "gpu": gpu})
            except RuntimeError:
                # Jendela sudah ditutup sebelum pengecekan selesai.
                pass

        threading.Thread(target=_worker, daemon=True).start()

    def _on_docker_status_ready(self, data: dict):
        self.last_docker_status = data
        theme = THEMES.get(self.current_theme, THEMES["dark"])
        doc = data.get("docker", {})
        gpu = data.get("gpu", {})

        if doc.get("running"):
            docker_color = theme["ok"]
            self.status_dot.setPixmap(get_svg_pixmap("dot", docker_color, 10))
            self.status_text.setText("Docker siap")
        elif doc.get("installed"):
            docker_color = theme["warn"]
            self.status_dot.setPixmap(get_svg_pixmap("dot", docker_color, 10))
            self.status_text.setText("Docker belum aktif")
        else:
            docker_color = theme["danger"]
            self.status_dot.setPixmap(get_svg_pixmap("dot", docker_color, 10))
            self.status_text.setText("Docker belum ada")

        if gpu.get("has_nvidia") and config.get_force_cpu():
            self.gpu_text.setText("Mode Paksa CPU (image CPU)")
            mode_short = "CPU"
            mode_color = theme["warn"] if doc.get("running") else docker_color
        elif gpu.get("has_nvidia"):
            self.gpu_text.setText("GPU NVIDIA terdeteksi")
            mode_short = "GPU"
            mode_color = docker_color
        else:
            self.gpu_text.setText("CPU Mode (image CPU)")
            mode_short = "CPU"
            mode_color = theme["aksen"] if doc.get("running") else docker_color

        self.docker_compact_icon.setPixmap(get_svg_pixmap("docker", docker_color, 20))
        self.docker_compact_mode.setText(mode_short)
        self.docker_compact_mode.setStyleSheet(
            f"font-size: 11px; font-weight: 700; letter-spacing: 0.5px; color: {mode_color};"
        )
        self.docker_card.setToolTip(f"{self.status_text.text()} · {self.gpu_text.text()}")

    def toggle_sidebar(self):
        """Menciutkan atau membuka kembali sidebar navigasi agar area konten lebih lega."""
        self.set_sidebar_collapsed(not self.sidebar_collapsed)

    def set_sidebar_collapsed(self, collapsed: bool):
        """Mengatur mode sidebar penuh (248 px) atau rail ikon (72 px) tanpa mengecilkan area kanan."""
        self.sidebar_collapsed = bool(collapsed)
        self.sidebar.setFixedWidth(
            self.SIDEBAR_COLLAPSED_WIDTH if self.sidebar_collapsed else self.SIDEBAR_EXPANDED_WIDTH
        )
        if self.sidebar_collapsed:
            self.sidebar_layout.setContentsMargins(10, 20, 10, 16)
            self.header_layout.setContentsMargins(0, 0, 0, 12)
            self.header_layout.setSpacing(0)
            self.header_layout.setAlignment(Qt.AlignHCenter)
            self.docker_card.setFixedHeight(56)
        else:
            self.sidebar_layout.setContentsMargins(16, 24, 16, 20)
            self.header_layout.setContentsMargins(4, 0, 4, 16)
            self.header_layout.setSpacing(12)
            self.header_layout.setAlignment(Qt.Alignment())
            self.docker_card.setFixedHeight(76)

        self.title_container.setVisible(not self.sidebar_collapsed)
        self.docker_expanded_widget.setVisible(not self.sidebar_collapsed)
        self.docker_compact_widget.setVisible(self.sidebar_collapsed)
        self.theme_bar.setVisible(not self.sidebar_collapsed)
        self.btn_theme_compact.setVisible(self.sidebar_collapsed)

        for btn in self.nav_buttons:
            btn.set_collapsed(self.sidebar_collapsed)

        self._update_sidebar_toggle_icon()

    def _update_sidebar_toggle_icon(self):
        label = (
            "Klik untuk tampilkan sidebar"
            if self.sidebar_collapsed
            else "Klik untuk sembunyikan sidebar"
        )
        self.btn_logo_toggle.setToolTip(label)
        self.btn_logo_toggle.setAccessibleName(label)

    def notify_run_finished(
        self,
        status: str,
        title: str,
        message: str,
        page_index: int | None = None,
    ):
        """Notifikasi Windows dan kedip taskbar saat proses selesai atau gagal, bila jendela tidak sedang dilihat."""
        if page_index is not None:
            self._last_notified_page = page_index
        if self.isActiveWindow():
            return
        QApplication.alert(self)
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        if self.tray_icon is None:
            self.tray_icon = QSystemTrayIcon(load_app_icon(), self)
            self.tray_icon.setToolTip("ODM Studio Pro")
            self.tray_icon.messageClicked.connect(self._bring_to_front)
        self.tray_icon.show()
        icon = QSystemTrayIcon.Information if status == "success" else QSystemTrayIcon.Critical
        self.tray_icon.showMessage(title, message, icon, 10000)

    def _bring_to_front(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.switch_page(self._last_notified_page)

    def switch_page(self, index: int):
        """Berpindah ke halaman indeks tertentu dan memperbarui state NavButton."""
        if 0 <= index < self.stack.count():
            self.stack.setCurrentIndex(index)
            for idx, btn in enumerate(self.nav_buttons):
                btn.set_active(idx == index)
            if index == PAGE_PROJECTS and hasattr(self.page_projects, "refresh_project_list"):
                if hasattr(self.page_projects, "set_active_project") and hasattr(
                    self.page_process, "get_running_project_name"
                ):
                    self.page_projects.set_active_project(
                        self.page_process.get_running_project_name()
                    )
                self.page_projects.refresh_project_list()
            elif index == PAGE_PROCESS:
                if (
                    hasattr(self.page_process, "refresh_projects")
                    and self.page_process.current_state != "running"
                ):
                    self.page_process.refresh_projects()
                if hasattr(self.page_process, "run_system_checks_async"):
                    self.page_process.run_system_checks_async()
            elif index == PAGE_ANALYSIS:
                if (
                    hasattr(self.page_analysis, "refresh_projects")
                    and not self.page_analysis.is_busy()
                ):
                    self.page_analysis.refresh_projects()
            elif index == PAGE_SETTINGS and hasattr(self.page_settings, "run_diagnostics_async"):
                self.page_settings.run_diagnostics_async()

    def _on_open_project_in_process(self, project_name: str):
        """Beralih ke halaman Proses ODM dengan proyek yang dipilih."""
        if hasattr(self.page_process, "select_project"):
            self.page_process.select_project(project_name)
        self.switch_page(PAGE_PROCESS)

    def _on_open_project_in_analysis(self, project_name: str):
        """Beralih ke halaman Analisis Hasil dengan proyek selesai yang dipilih."""
        if hasattr(self.page_analysis, "select_project"):
            self.page_analysis.select_project(project_name)
        self.switch_page(PAGE_ANALYSIS)

    def _on_add_project_to_queue(self, project_name: str):
        """Menambahkan proyek dari halaman Proyek ke antrean batch dan membuka Proses ODM."""
        if hasattr(self.page_process, "add_project_to_queue"):
            self.page_process.add_project_to_queue(project_name)
        self.switch_page(PAGE_PROCESS)

    def _on_projects_refreshed(self):
        """Menyinkronkan daftar proyek di halaman Proses ODM & Analisis Hasil setelah refresh manual."""
        if hasattr(self.page_process, "refresh_projects") and self.page_process.current_state != "running":
            self.page_process.refresh_projects()
        if hasattr(self.page_analysis, "refresh_projects") and not self.page_analysis.is_busy():
            self.page_analysis.refresh_projects()

    def _on_workspace_changed(self, new_workspace: str):
        """Menyinkronkan perubahan workspace ke seluruh halaman terkait."""
        if hasattr(self.page_projects, "workspace_dir") and self.page_projects.workspace_dir != new_workspace:
            self.page_projects.workspace_dir = new_workspace
            self.page_projects.refresh_project_list()
        if hasattr(self.page_process, "set_workspace"):
            self.page_process.set_workspace(new_workspace)
        if hasattr(self.page_analysis, "set_workspace"):
            self.page_analysis.set_workspace(new_workspace)
        if hasattr(self.page_webodm, "set_workspace"):
            self.page_webodm.set_workspace(new_workspace)
        if hasattr(self.page_settings, "set_workspace") and self.page_settings.workspace_dir != new_workspace:
            self.page_settings.set_workspace(new_workspace, save=False, emit_signal=False)

    def _on_webodm_path_changed(self, new_webodm_path: str):
        """Menyinkronkan perubahan jalur instalasi WebODM antara halaman WebODM dan Pengaturan."""
        if hasattr(self.page_webodm, "webodm_path") and self.page_webodm.webodm_path != new_webodm_path:
            self.page_webodm.set_webodm_path(new_webodm_path, save=False)
        if hasattr(self.page_settings, "webodm_path") and self.page_settings.webodm_path != new_webodm_path:
            self.page_settings.set_webodm_path(new_webodm_path, save=False, emit_signal=False)

    def _on_processing_mode_changed(self, _force_cpu: bool):
        """Mode GPU/CPU berubah: perbarui label sidebar dan cek ulang image di halaman Proses."""
        if self.last_docker_status:
            self._on_docker_status_ready(self.last_docker_status)
        if self.page_process.current_state != "running":
            self.page_process.run_system_checks_async()

    def _on_settings_theme_changed(self, theme_name: str):
        """Menyinkronkan pergantian tema dari halaman Pengaturan ke sakelar sidebar dan jendela."""
        is_dark = theme_name == "dark"
        self.theme_toggle.blockSignals(True)
        self.theme_toggle.setChecked(is_dark)
        self.theme_toggle.blockSignals(False)
        self.apply_theme(theme_name)

    def on_theme_toggled(self, checked: bool):
        """Menangani pergantian tema oleh pengguna."""
        new_theme = "dark" if checked else "light"
        self.apply_theme(new_theme)
        config.set_theme(new_theme)
        if hasattr(self.page_settings, "sync_theme_from_external"):
            self.page_settings.sync_theme_from_external(new_theme)

    def apply_theme(self, theme_name: str):
        """Menerapkan QSS, QPalette, dan memperbarui warna elemen dinamis sesuai tema."""
        from PySide6.QtGui import QColor, QPalette
        from PySide6.QtWidgets import QApplication
        from ui.widgets import SegmentedControl

        self.current_theme = theme_name
        theme = THEMES.get(theme_name, THEMES["dark"])
        is_dark = (theme_name == "dark")

        # Sinkronkan QPalette agar semua widget anak (termasuk yang memakai inline font-size)
        # mewarisi warna teks dan highlight sesuai tema aktif
        pal = QPalette()
        pal.setColor(QPalette.Window, QColor(theme["bg"]))
        pal.setColor(QPalette.WindowText, QColor(theme["teks"]))
        pal.setColor(QPalette.Base, QColor(theme["surface"]))
        pal.setColor(QPalette.AlternateBase, QColor(theme["surface2"]))
        pal.setColor(QPalette.Text, QColor(theme["teks"]))
        pal.setColor(QPalette.Button, QColor(theme["surface2"]))
        pal.setColor(QPalette.ButtonText, QColor(theme["teks"]))
        pal.setColor(QPalette.Highlight, QColor(theme["aksen"]))
        pal.setColor(QPalette.HighlightedText, QColor(theme["teks-di-aksen"]))
        pal.setColor(QPalette.PlaceholderText, QColor(theme["muted"]))
        self.setPalette(pal)
        app = QApplication.instance()
        if app:
            app.setPalette(pal)

        # Terapkan stylesheet QSS
        qss = build_qss(theme)
        self.setStyleSheet(qss)
        if self.first_run_wizard is not None:
            self.first_run_wizard.setStyleSheet(qss)

        # Segarkan semua SegmentedControl agar memakai warna tema aktif
        for seg in self.findChildren(SegmentedControl):
            seg.update_style()

        # Perbarui teks dan posisi sakelar tema serta sinkronkan halaman Pengaturan
        self.theme_toggle.blockSignals(True)
        self.theme_toggle.setChecked(is_dark)
        self.theme_toggle._thumb_offset = 26.0 if is_dark else 4.0
        self.theme_toggle.update()
        self.theme_toggle.blockSignals(False)

        if is_dark:
            self.theme_text_label.setText("Mode Gelap")
            self.theme_icon_label.setPixmap(get_svg_pixmap("moon", theme["muted"], 18))
            self.btn_theme_compact.setIcon(get_svg_icon("moon", theme["muted"], 18))
            self.btn_theme_compact.setToolTip("Mode Gelap (klik untuk Mode Terang)")
        else:
            self.theme_text_label.setText("Mode Terang")
            self.theme_icon_label.setPixmap(get_svg_pixmap("sun", theme["muted"], 18))
            self.btn_theme_compact.setIcon(get_svg_icon("sun", theme["muted"], 18))
            self.btn_theme_compact.setToolTip("Mode Terang (klik untuk Mode Gelap)")

        self._update_sidebar_toggle_icon()

        if hasattr(self, "page_settings") and hasattr(self.page_settings, "sync_theme_from_external"):
            self.page_settings.sync_theme_from_external(theme_name)
        if hasattr(self, "page_analysis") and hasattr(self.page_analysis, "sync_theme"):
            self.page_analysis.sync_theme(theme_name)

        # Perbarui logo header sidebar sesuai tema aktif
        self.logo_label.setPixmap(
            get_app_logo_pixmap(theme["aksen"], theme["teks-di-aksen"], 38)
        )

        # Perbarui ikon NavButton
        for idx, (label, icon_name) in enumerate(self.nav_specs):
            btn = self.nav_buttons[idx]
            color = theme["aksen"] if btn.property("active") == "true" else theme["muted"]
            btn.setIcon(get_svg_icon(icon_name, color, 20))

        # Perbarui status Docker di sidebar
        if self.last_docker_status:
            self._on_docker_status_ready(self.last_docker_status)
        else:
            self.status_dot.setPixmap(get_svg_pixmap("dot", theme["ok"], 10))
            self.docker_compact_icon.setPixmap(get_svg_pixmap("docker", theme["ok"], 20))
            self.docker_compact_mode.setStyleSheet(
                f"font-size: 11px; font-weight: 700; letter-spacing: 0.5px; color: {theme['ok']};"
            )

        # Perbarui shadow kartu di halaman aktif
        for page in [
            self.page_projects,
            self.page_process,
            self.page_analysis,
            self.page_webodm,
            self.page_settings,
            self.page_colab,
            self.page_credits,
        ]:
            for child in page.findChildren(QFrame, "card"):
                if hasattr(child, "set_light_shadow"):
                    child.set_light_shadow(not is_dark)

    def closeEvent(self, event):
        """Menangani konfirmasi penutupan jendela saat proses ODM atau Analisis Hasil sedang berjalan."""
        if hasattr(self, "page_process") and self.page_process.current_state == "running":
            reply = QMessageBox.question(
                self,
                "Proses ODM Sedang Berjalan",
                "Proses rekonstruksi ODM masih berjalan di latar belakang.\n"
                "Apakah Anda ingin menghentikan proses dan keluar dari aplikasi?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if reply == QMessageBox.Yes:
                self.docker_timer.stop()
                if hasattr(self.page_process, "cleanup_for_exit"):
                    self.page_process.cleanup_for_exit()
                if hasattr(self.page_analysis, "cleanup_for_exit"):
                    self.page_analysis.cleanup_for_exit()
                # docker stop bisa memakan hingga 20 detik. Jalankan di thread non-daemon:
                # jendela langsung tertutup, dan Python menunggu thread ini selesai sebelum keluar.
                stopper = threading.Thread(target=self.page_process.runner.stop, daemon=False)
                stopper.start()
                stopper.join(timeout=0.5)
                if self.first_run_wizard is not None:
                    self.first_run_wizard.close()
                event.accept()
            else:
                event.ignore()
        elif hasattr(self, "page_analysis") and self.page_analysis.is_busy():
            reply = QMessageBox.question(
                self,
                "Analisis Hasil Sedang Berjalan",
                "Proses analisis hasil masih berjalan di latar belakang.\n"
                "Apakah Anda ingin menghentikan proses dan keluar dari aplikasi?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if reply == QMessageBox.Yes:
                self.docker_timer.stop()
                if hasattr(self.page_process, "cleanup_for_exit"):
                    self.page_process.cleanup_for_exit()
                self.page_analysis.cleanup_for_exit()
                stopper = threading.Thread(
                    target=self.page_analysis.stop_runner_blocking, daemon=False
                )
                stopper.start()
                stopper.join(timeout=0.5)
                if self.first_run_wizard is not None:
                    self.first_run_wizard.close()
                event.accept()
            else:
                event.ignore()
        else:
            self.docker_timer.stop()
            if hasattr(self, "page_process") and hasattr(self.page_process, "cleanup_for_exit"):
                self.page_process.cleanup_for_exit()
            if hasattr(self, "page_analysis") and hasattr(self.page_analysis, "cleanup_for_exit"):
                self.page_analysis.cleanup_for_exit()
            if self.first_run_wizard is not None:
                self.first_run_wizard.close()
            event.accept()


