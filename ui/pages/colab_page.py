"""
Halaman ODM Colab Studio (PySide6) untuk ODM Studio Pro.
Memperkenalkan aplikasi pendamping yang mengolah foto di Google Colab,
dengan tombol ke halaman proyeknya di akutwibowo.com.
"""

import webbrowser

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

import config
from ui.widgets import Card, PrimaryButton

INTRO_TEXT = (
    "ODM Studio Pro mengolah foto di PC sendiri lewat Docker, dan paling cepat dengan GPU NVIDIA. "
    "Kalau PC Anda tidak punya GPU, ada ODM Colab Studio, aplikasi Windows dari pembuat yang sama. "
    "Gratis dan sumber terbuka."
)

FEATURES_HTML = (
    "<ul style='margin-left: -22px; margin-top: 0px; margin-bottom: 0px;'>"
    "<li style='margin-bottom: 8px;'><b>Diproses di Google Colab</b> memakai akun Google Anda sendiri.</li>"
    "<li style='margin-bottom: 8px;'><b>Mode Cepat</b> untuk ortofoto saja, tanpa GPU.</li>"
    "<li style='margin-bottom: 8px;'><b>Mode Lengkap</b> untuk ortofoto, DSM, dan DTM, memakai GPU Colab.</li>"
    "<li><b>Progres terlihat di aplikasi</b>, dari unggahan foto sampai hasil terunduh ke PC.</li>"
    "</ul>"
)

REQUIREMENTS_TEXT = (
    "Perlu Windows 10 atau 11 (64-bit), koneksi internet, dan akun Google. "
    "Foto diunggah ke akun Google Anda sendiri."
)


class ColabPage(QWidget):
    """Halaman info ODM Colab Studio, alternatif untuk PC tanpa GPU."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setup_ui()

    def setup_ui(self):
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(0)

        self.scroll_area = QScrollArea(self)
        self.scroll_area.setObjectName("colab_scroll_area")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll_area.setStyleSheet(
            "QScrollArea#colab_scroll_area { background: transparent; border: none; }"
        )

        self.scroll_content = QWidget(self.scroll_area)
        self.scroll_content.setObjectName("colab_scroll_content")
        self.scroll_content.setStyleSheet(
            "QWidget#colab_scroll_content { background: transparent; }"
        )
        root_layout = QVBoxLayout(self.scroll_content)
        root_layout.setContentsMargins(40, 28, 40, 24)
        root_layout.setSpacing(20)

        self.scroll_area.setWidget(self.scroll_content)
        outer_layout.addWidget(self.scroll_area)

        title_col = QVBoxLayout()
        title_col.setSpacing(4)

        self.lbl_title = QLabel("ODM Colab Studio", self)
        self.lbl_title.setObjectName("page_title")
        title_col.addWidget(self.lbl_title)

        self.lbl_subtitle = QLabel("Olah foto drone tanpa PC ber-GPU", self)
        self.lbl_subtitle.setStyleSheet("font-size: 14px; color: #8D96A5;")
        self.lbl_subtitle.setWordWrap(True)
        title_col.addWidget(self.lbl_subtitle)
        root_layout.addLayout(title_col)

        self.info_card = Card(self)
        card_layout = self.info_card.layout_container
        card_layout.setSpacing(18)

        self.lbl_heading = QLabel("PC tidak punya GPU?", self.info_card)
        self.lbl_heading.setStyleSheet("font-size: 20px; font-weight: 600;")
        self.lbl_heading.setWordWrap(True)
        card_layout.addWidget(self.lbl_heading)

        self.lbl_intro = self._body_label(INTRO_TEXT)
        card_layout.addWidget(self.lbl_intro)

        self.lbl_features = self._body_label(FEATURES_HTML)
        self.lbl_features.setTextFormat(Qt.RichText)
        card_layout.addWidget(self.lbl_features)

        self.lbl_requirements = self._body_label(REQUIREMENTS_TEXT)
        card_layout.addWidget(self.lbl_requirements)

        self.btn_open_colab = PrimaryButton("Lihat ODM Colab Studio", self.info_card)
        self.btn_open_colab.setToolTip(config.ODM_COLAB_STUDIO_URL)
        self.btn_open_colab.clicked.connect(self.open_colab_website)
        card_layout.addWidget(self.btn_open_colab, alignment=Qt.AlignLeft)

        root_layout.addWidget(self.info_card)
        root_layout.addStretch()

    def _body_label(self, text: str) -> QLabel:
        label = QLabel(text, self.info_card)
        label.setStyleSheet("font-size: 14px;")
        label.setWordWrap(True)
        return label

    def open_colab_website(self):
        """Membuka halaman ODM Colab Studio di peramban."""
        webbrowser.open(config.ODM_COLAB_STUDIO_URL)
