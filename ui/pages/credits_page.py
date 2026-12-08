"""
Halaman Kredit & ODM (PySide6) untuk ODM Studio Pro.
Menampilkan informasi aplikasi ODM Studio Pro (by Akut Wibowo),
atribusi resmi OpenDroneMap (GPLv3, https://www.opendronemap.org),
serta tombol akses situs resmi dan dokumentasi.
"""

import webbrowser

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

import config
from ui.widgets import (
    Card,
    PrimaryButton,
    SecondaryButton,
    SectionLabel,
    StatusPill,
)
from version import APP_NAME, __version__

ODM_DOCS_URL = "https://docs.opendronemap.org"


class CreditsPage(QWidget):
    """Halaman informasi pengembang, atribusi OpenDroneMap, dan lisensi GPLv3."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setup_ui()

    def setup_ui(self):
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(0)

        self.scroll_area = QScrollArea(self)
        self.scroll_area.setObjectName("credits_scroll_area")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll_area.setStyleSheet(
            "QScrollArea#credits_scroll_area { background: transparent; border: none; }"
        )

        self.scroll_content = QWidget(self.scroll_area)
        self.scroll_content.setObjectName("credits_scroll_content")
        self.scroll_content.setStyleSheet(
            "QWidget#credits_scroll_content { background: transparent; }"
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

        self.lbl_title = QLabel("Kredit & ODM", self)
        self.lbl_title.setObjectName("page_title")
        title_col.addWidget(self.lbl_title)

        self.lbl_subtitle = QLabel(
            "Informasi pengembang aplikasi dan atribusi mesin sumber terbuka OpenDroneMap",
            self,
        )
        self.lbl_subtitle.setStyleSheet("font-size: 14px; color: #8D96A5;")
        self.lbl_subtitle.setWordWrap(True)
        title_col.addWidget(self.lbl_subtitle)

        header_layout.addLayout(title_col)
        header_layout.addStretch()

        self.license_pill = StatusPill("Lisensi GPLv3", status="ok", parent=self)
        header_layout.addWidget(self.license_pill, alignment=Qt.AlignVCenter)

        root_layout.addLayout(header_layout)

        cards_row = QHBoxLayout()
        cards_row.setSpacing(28)

        self.app_card = Card(self)
        self.app_card.setFixedWidth(360)
        app_layout = self.app_card.layout_container
        app_layout.setSpacing(18)

        lbl_sec_app = SectionLabel("TENTANG APLIKASI", self.app_card)
        app_layout.addWidget(lbl_sec_app)

        self.lbl_app_name = QLabel(APP_NAME, self.app_card)
        self.lbl_app_name.setStyleSheet("font-size: 24px; font-weight: 700;")
        app_layout.addWidget(self.lbl_app_name)

        self.lbl_version = QLabel(f"Versi {__version__}", self.app_card)
        self.lbl_version.setStyleSheet("font-size: 13px; color: #8D96A5;")
        app_layout.addWidget(self.lbl_version)

        self.lbl_author = QLabel(
            "Dibuat & Dikembangkan oleh: Akut Wibowo", self.app_card
        )
        self.lbl_author.setStyleSheet("font-size: 15px; font-weight: 600; color: #5B9DFF;")
        app_layout.addWidget(self.lbl_author)

        purpose_box = QFrame(self.app_card)
        purpose_box.setObjectName("stat_card")
        purpose_box.setAttribute(Qt.WA_StyledBackground, True)
        p_layout = QVBoxLayout(purpose_box)
        p_layout.setContentsMargins(18, 16, 18, 16)
        p_layout.setSpacing(8)

        lbl_purpose_title = QLabel("Tujuan Software Ini", purpose_box)
        lbl_purpose_title.setStyleSheet("font-size: 14px; font-weight: 600;")
        p_layout.addWidget(lbl_purpose_title)

        self.lbl_purpose_text = QLabel(
            "Menyediakan antarmuka portable, sederhana, dan terotomasi untuk rekan-rekan surveyor "
            "agar dapat menghasilkan Orthomosaic, DSM/DTM, dan KMZ berkualitas tinggi tanpa "
            "ketergantungan software berbayar.",
            purpose_box,
        )
        self.lbl_purpose_text.setStyleSheet("font-size: 13px; color: #8D96A5; line-height: 1.5;")
        self.lbl_purpose_text.setWordWrap(True)
        p_layout.addWidget(self.lbl_purpose_text)

        app_layout.addWidget(purpose_box)
        app_layout.addStretch()

        self.btn_send_report = SecondaryButton(
            "Kirim Laporan Bug / Benchmark", self.app_card
        )
        self.btn_send_report.clicked.connect(self.open_report_dialog)
        app_layout.addWidget(self.btn_send_report)

        cards_row.addWidget(self.app_card)

        self.odm_card = Card(self)
        self.odm_card.setMinimumWidth(0)
        odm_layout = self.odm_card.layout_container
        odm_layout.setSpacing(18)

        lbl_sec_odm = SectionLabel("PENGHARGAAN & KREDIT RESMI", self.odm_card)
        odm_layout.addWidget(lbl_sec_odm)

        self.lbl_odm_heading = QLabel(
            "Engine Fotogrametri: OpenDroneMap (ODM)", self.odm_card
        )
        self.lbl_odm_heading.setStyleSheet("font-size: 20px; font-weight: 600;")
        self.lbl_odm_heading.setWordWrap(True)
        self.lbl_odm_heading.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        odm_layout.addWidget(self.lbl_odm_heading)

        self.attr_box = QFrame(self.odm_card)
        self.attr_box.setMinimumWidth(0)
        self.attr_box.setObjectName("stat_card")
        self.attr_box.setAttribute(Qt.WA_StyledBackground, True)
        attr_layout = QVBoxLayout(self.attr_box)
        attr_layout.setContentsMargins(20, 18, 20, 18)
        attr_layout.setSpacing(12)

        attribution_text = (
            "PENGHARGAAN & KREDIT RESMI:\n\n"
            "• Engine Fotogrametri: OpenDroneMap (ODM)\n"
            "  Dikembangkan secara luar biasa oleh Komunitas Pengembang OpenDroneMap internasional.\n"
            f"  Situs Resmi: {config.ODM_WEBSITE_URL}\n\n"
            "• Lisensi Engine: GNU General Public License v3 (GPLv3)\n"
            "  Open source sepenuhnya dan gratis digunakan oleh praktisi pemetaan drone dunia.\n\n"
            "• Tujuan Software ini:\n"
            "  Menyediakan antarmuka portable, sederhana, dan terotomasi untuk rekan-rekan surveyor "
            "  agar dapat menghasilkan Orthomosaic, DSM/DTM, dan KMZ berkualitas tinggi tanpa "
            "  ketergantungan software berbayar."
        )
        self.lbl_attribution = QLabel(attribution_text, self.attr_box)
        self.lbl_attribution.setStyleSheet("font-size: 14px; line-height: 1.5;")
        self.lbl_attribution.setWordWrap(True)
        self.lbl_attribution.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.lbl_attribution.setTextInteractionFlags(Qt.TextSelectableByMouse)
        attr_layout.addWidget(self.lbl_attribution)

        odm_layout.addWidget(self.attr_box)
        odm_layout.addStretch()

        btn_row = QHBoxLayout()
        btn_row.setSpacing(16)

        self.btn_open_website = PrimaryButton(
            "Situs Resmi OpenDroneMap", self.odm_card
        )
        self.btn_open_website.clicked.connect(self.open_odm_website)
        btn_row.addWidget(self.btn_open_website, stretch=3)

        self.btn_open_docs = SecondaryButton(
            "Dokumentasi ODM", self.odm_card
        )
        self.btn_open_docs.clicked.connect(self.open_odm_documentation)
        btn_row.addWidget(self.btn_open_docs, stretch=2)

        odm_layout.addLayout(btn_row)
        cards_row.addWidget(self.odm_card, stretch=1)

        root_layout.addLayout(cards_row, stretch=1)

    def open_odm_website(self):
        """Membuka situs resmi OpenDroneMap (https://www.opendronemap.org) di peramban."""
        webbrowser.open(config.ODM_WEBSITE_URL)

    def open_odm_documentation(self):
        """Membuka halaman dokumentasi resmi OpenDroneMap di peramban."""
        webbrowser.open(ODM_DOCS_URL)

    def open_report_dialog(self):
        """Membuka dialog pratinjau kirim laporan bug / benchmark anonim."""
        from ui.report_dialog import ReportPreviewDialog

        cfg = config.load_config()
        ws = cfg.get("workspace_dir") or ""
        dlg = ReportPreviewDialog(
            parent=self,
            default_report_type="bug",
            extra_tokens=[ws] if ws else (),
        )
        dlg.exec()
