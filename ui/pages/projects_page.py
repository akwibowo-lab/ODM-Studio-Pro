"""
Halaman Proyek (PySide6) untuk ODM Studio Pro.
Sesuai spesifikasi docs/design/DESIGN.md dan docs/design/mockup-proyek-gelap.png:
- Header: Judul Proyek, path Workspace aktif, tombol 'Ganti workspace'.
- Kartu Kiri (Fleksibel): Daftar proyek sebagai baris kartu (ProjectRow),
  filter Semua / Selesai / Belum, tombol 'Buka di Proses ODM' dan 'Buka Folder'.
- Kartu Kanan (400 px): Form 'Proyek baru' dengan kalender bulanan (Senin pertama),
  input nama proyek, pratinjau langsung format YYMM-DD_Nama, dan tombol 'Buat proyek'.
"""

import os
import subprocess
from datetime import date
from typing import Optional, List, Dict, Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

import config
from projects import (
    list_projects,
    count_photos,
    get_project_status,
    parse_project_date_str,
    format_folder_name,
    create_project_folder,
)
from ui.widgets import (
    Card,
    MonthCalendar,
    PrimaryButton,
    ProjectRow,
    SecondaryButton,
    SectionLabel,
    SegmentedControl,
)


class ProjectsPage(QWidget):
    """Halaman manajemen daftar proyek dan pembuatan proyek baru."""

    open_in_process_requested = Signal(str)
    add_to_queue_requested = Signal(str)
    workspace_changed = Signal(str)
    projects_refreshed = Signal()

    def __init__(self, parent: QWidget | None = None, is_demo_mode: bool = False):
        super().__init__(parent)
        self.is_demo_mode = is_demo_mode
        self.workspace_dir = (
            config.load_config().get("workspace_dir") or config.get_default_workspace()
        )
        self.filter_mode = "all"  # 'all' | 'done' | 'pending'
        self.selected_project: Optional[str] = None
        self.active_project_name: Optional[str] = None
        self.all_projects_meta: List[Dict[str, Any]] = []
        self.project_rows: List[ProjectRow] = []

        self.setup_ui()
        self.refresh_project_list()

    def setup_ui(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(40, 36, 40, 32)
        root_layout.setSpacing(24)

        # ---------------------------------------------------------------------
        # 1. Header Halaman (Judul, Workspace Path, Tombol Ganti Workspace)
        # ---------------------------------------------------------------------
        header_layout = QHBoxLayout()
        header_layout.setSpacing(16)

        title_col = QVBoxLayout()
        title_col.setSpacing(4)

        self.lbl_title = QLabel("Proyek", self)
        self.lbl_title.setObjectName("page_title")
        title_col.addWidget(self.lbl_title)

        self.lbl_workspace = QLabel(f"Workspace {self.workspace_dir}", self)
        self.lbl_workspace.setStyleSheet("font-size: 14px; color: #8D96A5;")
        title_col.addWidget(self.lbl_workspace)

        header_layout.addLayout(title_col)
        header_layout.addStretch()

        self.btn_refresh = SecondaryButton("Muat ulang", self)
        self.btn_refresh.setFixedHeight(46)
        self.btn_refresh.setMinimumWidth(124)
        self.btn_refresh.clicked.connect(self._on_refresh_clicked)
        header_layout.addWidget(self.btn_refresh, alignment=Qt.AlignVCenter)

        self.btn_change_workspace = SecondaryButton("Ganti workspace", self)
        self.btn_change_workspace.setFixedHeight(46)
        self.btn_change_workspace.setMinimumWidth(160)
        self.btn_change_workspace.clicked.connect(self.change_workspace)
        header_layout.addWidget(self.btn_change_workspace, alignment=Qt.AlignVCenter)

        root_layout.addLayout(header_layout)

        # ---------------------------------------------------------------------
        # 2. Baris Utama: Kartu Kiri (Daftar Proyek) + Kartu Kanan (Proyek Baru)
        # ---------------------------------------------------------------------
        cards_row = QHBoxLayout()
        cards_row.setSpacing(28)

        # === KARTU KIRI: DAFTAR PROYEK (FLEKSIBEL) ===
        self.left_card = Card(self)
        left_layout = self.left_card.layout_container
        left_layout.setSpacing(18)

        # Toolbar atas kartu kiri: "Semua proyek  4 proyek" + Filter Segmented
        top_bar = QHBoxLayout()
        top_bar.setSpacing(12)

        self.lbl_list_title = QLabel("Semua proyek", self.left_card)
        self.lbl_list_title.setStyleSheet("font-size: 18px; font-weight: 600;")
        top_bar.addWidget(self.lbl_list_title)

        self.lbl_project_count = QLabel("0 proyek", self.left_card)
        self.lbl_project_count.setStyleSheet("font-size: 14px; color: #8D96A5;")
        top_bar.addWidget(self.lbl_project_count)

        top_bar.addStretch()

        self.filter_segmented = SegmentedControl(
            ["Semua", "Selesai", "Belum"], self.left_card, default_index=0
        )
        self.filter_segmented.setFixedWidth(240)
        self.filter_segmented.selection_changed.connect(self._on_filter_changed)
        top_bar.addWidget(self.filter_segmented)

        left_layout.addLayout(top_bar)

        # Scroll Area daftar baris proyek
        self.scroll_area = QScrollArea(self.left_card)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.NoFrame)
        self.scroll_area.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
        )

        self.list_container = QWidget(self.scroll_area)
        self.list_container.setStyleSheet("background: transparent;")
        self.list_layout = QVBoxLayout(self.list_container)
        self.list_layout.setContentsMargins(0, 0, 4, 0)
        self.list_layout.setSpacing(12)

        self.lbl_empty = QLabel(
            "Belum ada proyek di workspace ini.", self.list_container
        )
        self.lbl_empty.setStyleSheet("font-size: 14px; color: #8D96A5; padding: 24px 0;")
        self.lbl_empty.setAlignment(Qt.AlignCenter)
        self.list_layout.addWidget(self.lbl_empty)
        self.list_layout.addStretch()

        self.scroll_area.setWidget(self.list_container)
        left_layout.addWidget(self.scroll_area, stretch=1)

        # Tombol Aksi Bawah Kartu Kiri (2 baris agar teks tidak terpotong di lebar default)
        bottom_btns = QVBoxLayout()
        bottom_btns.setSpacing(10)

        self.btn_open_in_process = PrimaryButton("Buka di Proses ODM", self.left_card)
        self.btn_open_in_process.clicked.connect(self.open_selected_in_process)
        bottom_btns.addWidget(self.btn_open_in_process)

        secondary_btns = QHBoxLayout()
        secondary_btns.setSpacing(12)

        self.btn_add_queue = SecondaryButton("Ke Antrean", self.left_card)
        self.btn_add_queue.setToolTip("Tambahkan proyek terpilih ke Antrean Batch")
        self.btn_add_queue.clicked.connect(self.add_selected_to_queue)
        secondary_btns.addWidget(self.btn_add_queue, stretch=1)

        self.btn_open_folder = SecondaryButton("Buka Folder", self.left_card)
        self.btn_open_folder.clicked.connect(self.open_selected_folder)
        secondary_btns.addWidget(self.btn_open_folder)

        bottom_btns.addLayout(secondary_btns)
        left_layout.addLayout(bottom_btns)
        cards_row.addWidget(self.left_card, stretch=1)

        # === KARTU KANAN: PROYEK BARU (400 px) ===
        self.right_card = Card(self)
        self.right_card.setFixedWidth(400)
        right_layout = self.right_card.layout_container
        right_layout.setSpacing(18)

        lbl_new_title = QLabel("Proyek baru", self.right_card)
        lbl_new_title.setStyleSheet("font-size: 18px; font-weight: 600;")
        right_layout.addWidget(lbl_new_title)

        # Kalender Bulanan (Senin pertama)
        self.calendar = MonthCalendar(date.today(), self.right_card)
        self.calendar.date_selected.connect(self._on_date_changed)
        right_layout.addWidget(self.calendar)

        # Input Nama Proyek
        name_col = QVBoxLayout()
        name_col.setSpacing(8)

        lbl_name_sec = SectionLabel("NAMA PROYEK", self.right_card)
        name_col.addWidget(lbl_name_sec)

        self.entry_name = QLineEdit(self.right_card)
        self.entry_name.setPlaceholderText("Contoh: SurveiLahan_BlokA")
        self.entry_name.setFixedHeight(52)
        self.entry_name.setStyleSheet(
            "QLineEdit {"
            "  background-color: rgba(140, 150, 165, 0.10);"
            "  border: 1px solid transparent;"
            "  border-radius: 14px;"
            "  padding: 0 16px;"
            "  font-size: 15px;"
            "  font-weight: 500;"
            "}"
            "QLineEdit:focus {"
            "  border: 1.5px solid #5B9DFF;"
            "}"
        )
        self.entry_name.textChanged.connect(self.update_folder_preview)
        name_col.addWidget(self.entry_name)
        right_layout.addLayout(name_col)

        # Kotak Pratinjau Nama Folder (Live Preview)
        self.preview_box = QFrame(self.right_card)
        self.preview_box.setObjectName("stat_card")
        self.preview_box.setAttribute(Qt.WA_StyledBackground, True)
        self.preview_box.setFixedHeight(68)
        self.preview_box.setStyleSheet(
            "QFrame#stat_card {"
            "  background-color: rgba(91, 157, 255, 0.10);"
            "  border-radius: 14px;"
            "}"
        )
        prev_layout = QVBoxLayout(self.preview_box)
        prev_layout.setContentsMargins(16, 10, 16, 10)
        prev_layout.setSpacing(2)

        lbl_prev_caption = QLabel("Nama folder", self.preview_box)
        lbl_prev_caption.setStyleSheet("font-size: 12px; color: #8D96A5;")
        prev_layout.addWidget(lbl_prev_caption)

        self.lbl_folder_preview = QLabel("", self.preview_box)
        self.lbl_folder_preview.setStyleSheet(
            "font-family: 'JetBrains Mono', Consolas, monospace;"
            "font-size: 14px;"
            "font-weight: 600;"
            "color: #5B9DFF;"
        )
        prev_layout.addWidget(self.lbl_folder_preview)
        right_layout.addWidget(self.preview_box)

        right_layout.addStretch()

        # Tombol Buat Proyek
        self.btn_create_project = PrimaryButton("Buat proyek", self.right_card)
        self.btn_create_project.clicked.connect(self.create_project)
        right_layout.addWidget(self.btn_create_project)

        cards_row.addWidget(self.right_card)
        root_layout.addLayout(cards_row, stretch=1)

        self.update_folder_preview()

    # =========================================================================
    # LOGIKA DAFTAR PROYEK & FILTER
    # =========================================================================

    def refresh_project_list(self):
        """Memindai ulang folder workspace dan memperbarui tampilan daftar proyek."""
        self.lbl_workspace.setText(f"Workspace {self.workspace_dir}")
        self.all_projects_meta.clear()

        if self.is_demo_mode:
            self.lbl_workspace.setText(r"Workspace D:\Project_ODM")
            self.all_projects_meta = [
                {
                    "name": "2611-06_SurveiLahan_BlokA",
                    "photos": 256,
                    "date": "6 Nov 2026",
                    "status": "Selesai",
                },
                {
                    "name": "2610-24_PemetaanKebun_Utara",
                    "photos": 312,
                    "date": "24 Okt 2026",
                    "status": "Selesai",
                },
                {
                    "name": "2610-12_KoridorJalan_Seksi1",
                    "photos": 188,
                    "date": "12 Okt 2026",
                    "status": "Belum diproses",
                },
                {
                    "name": "2609-30_AreaTambang_Uji",
                    "photos": 15,
                    "date": "30 Sep 2026",
                    "status": "Gagal",
                },
            ]
        else:
            folder_names = list_projects(self.workspace_dir)
            for name in folder_names:
                p_dir = os.path.join(self.workspace_dir, name)
                n_photos = count_photos(p_dir)
                if self.active_project_name and name == self.active_project_name:
                    st = "Berjalan"
                else:
                    st = get_project_status(self.workspace_dir, name)
                d_str = parse_project_date_str(self.workspace_dir, name)
                self.all_projects_meta.append(
                    {
                        "name": name,
                        "photos": n_photos,
                        "date": d_str,
                        "status": st,
                    }
                )

        self._rebuild_filtered_rows()

    def set_active_project(self, project_name: Optional[str]):
        """Menandai proyek yang sedang diproses agar tidak keliru berstatus Gagal."""
        self.active_project_name = project_name

    def _on_refresh_clicked(self):
        self.refresh_project_list()
        self.projects_refreshed.emit()

    def _on_filter_changed(self, index: int, label: str):
        modes = ["all", "done", "pending"]
        self.filter_mode = modes[index] if 0 <= index < len(modes) else "all"
        self._rebuild_filtered_rows()

    def _matches_filter(self, status: str) -> bool:
        if self.filter_mode == "all":
            return True
        if self.filter_mode == "done":
            return status == "Selesai"
        if self.filter_mode == "pending":
            return status != "Selesai"
        return True

    def _rebuild_filtered_rows(self):
        # Bersihkan widget baris lama
        for row in self.project_rows:
            self.list_layout.removeWidget(row)
            row.hide()
            row.setParent(None)
            row.deleteLater()
        self.project_rows.clear()

        filtered = [
            m for m in self.all_projects_meta if self._matches_filter(m["status"])
        ]
        self.lbl_project_count.setText(f"{len(filtered)} proyek")

        if not filtered:
            self.lbl_empty.setVisible(True)
            self.selected_project = None
            self.btn_open_in_process.setEnabled(False)
            self.btn_add_queue.setEnabled(False)
            self.btn_open_folder.setEnabled(False)
            return

        self.lbl_empty.setVisible(False)

        # Pastikan proyek terpilih valid
        valid_names = [m["name"] for m in filtered]
        if self.selected_project not in valid_names:
            self.selected_project = valid_names[0]

        for idx, meta in enumerate(filtered):
            is_sel = meta["name"] == self.selected_project
            row = ProjectRow(
                project_name=meta["name"],
                photo_count=meta["photos"],
                date_str=meta["date"],
                status=meta["status"],
                is_selected=is_sel,
                parent=self.list_container,
            )
            row.clicked.connect(self.select_project)
            row.double_clicked.connect(self._on_row_double_clicked)
            self.list_layout.insertWidget(idx, row)
            self.project_rows.append(row)

        self.btn_open_in_process.setEnabled(True)
        self.btn_add_queue.setEnabled(True)
        self.btn_open_folder.setEnabled(True)

    def select_project(self, project_name: str):
        self.selected_project = project_name
        for row in self.project_rows:
            row.set_selected(row.project_name == project_name)
        self.btn_open_in_process.setEnabled(bool(project_name))
        self.btn_add_queue.setEnabled(bool(project_name))
        self.btn_open_folder.setEnabled(bool(project_name))

    def _on_row_double_clicked(self, project_name: str):
        self.select_project(project_name)
        self.open_selected_in_process()

    # =========================================================================
    # AKSI TOMBOL: BUKA DI PROSES ODM, BUKA FOLDER, GANTI WORKSPACE
    # =========================================================================

    def open_selected_in_process(self):
        if self.selected_project:
            self.open_in_process_requested.emit(self.selected_project)

    def add_selected_to_queue(self):
        if self.selected_project:
            self.add_to_queue_requested.emit(self.selected_project)

    def open_selected_folder(self):
        if not self.selected_project:
            return
        target = os.path.join(self.workspace_dir, self.selected_project)
        if os.path.exists(target):
            try:
                os.startfile(target)
            except Exception:
                subprocess.Popen(["explorer", target])

    def change_workspace(self):
        new_dir = QFileDialog.getExistingDirectory(
            self,
            "Pilih Folder Workspace Proyek ODM",
            self.workspace_dir if os.path.exists(self.workspace_dir) else "",
        )
        if new_dir:
            self.set_workspace(os.path.abspath(new_dir))

    def set_workspace(self, new_workspace: str):
        self.workspace_dir = new_workspace
        cfg = config.load_config()
        cfg["workspace_dir"] = self.workspace_dir
        config.save_config(cfg)
        self.refresh_project_list()
        self.workspace_changed.emit(self.workspace_dir)

    # =========================================================================
    # PEMBUATAN PROYEK BARU (FORMAT YYMM-DD_NAMA)
    # =========================================================================

    def _on_date_changed(self, new_date: date):
        self.update_folder_preview()

    def update_folder_preview(self):
        sel_date = self.calendar.selected_date
        raw_name = self.entry_name.text()
        preview_str = format_folder_name(sel_date, raw_name)
        self.lbl_folder_preview.setText(preview_str)

    def create_project(self, open_explorer: bool = True) -> Optional[str]:
        raw_name = self.entry_name.text().strip()
        if not raw_name:
            QMessageBox.warning(
                self,
                "Nama Proyek Kosong",
                "Silakan masukkan nama proyek terlebih dahulu.",
            )
            return None

        folder_name = format_folder_name(self.calendar.selected_date, raw_name)
        try:
            full_path = create_project_folder(self.workspace_dir, folder_name)
        except FileExistsError:
            QMessageBox.warning(
                self,
                "Folder Sudah Ada",
                f"Proyek dengan nama '{folder_name}' sudah ada di workspace.",
            )
            return None
        except Exception as e:
            QMessageBox.critical(
                self,
                "Gagal Membuat Proyek",
                f"Terjadi kesalahan saat membuat folder proyek:\n{e}",
            )
            return None

        self.entry_name.clear()
        self.update_folder_preview()
        self.selected_project = folder_name
        self.refresh_project_list()

        if open_explorer and not self.is_demo_mode and os.path.exists(full_path):
            try:
                os.startfile(full_path)
            except Exception:
                pass

        return full_path
