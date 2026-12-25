"""
Komponen UI kustom PySide6 untuk ODM Studio Pro.
Sesuai spesifikasi docs/design/DESIGN.md:
Card, NavButton, SegmentedControl, ToggleSwitch, StatusPill,
PrimaryButton, SecondaryButton, DangerButton, SectionLabel, StatCard.
"""

from PySide6.QtCore import (
    QEasingCurve,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSize,
    Qt,
    Property,
    Signal,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QIcon,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QStyle,
    QStyleOptionButton,
    QVBoxLayout,
    QWidget,
)

from ui.theme import THEMES


class NoWheelComboBox(QComboBox):
    """QComboBox yang mengabaikan guliran roda mouse saat tertutup agar halaman yang bergulir."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.StrongFocus)

    def wheelEvent(self, event: QWheelEvent) -> None:
        event.ignore()


class NoWheelSpinBox(QSpinBox):
    """QSpinBox yang mengabaikan guliran roda mouse agar guliran halaman tidak mengubah nilai."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.StrongFocus)

    def wheelEvent(self, event: QWheelEvent) -> None:
        event.ignore()


class CheckBox(QCheckBox):
    """QCheckBox dengan tanda centang vektor antialias yang mengikuti tema dan lebar sesuai isi."""

    def __init__(self, text: str = "", parent: QWidget | None = None):
        super().__init__(text, parent)
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self._mark_color = QColor(THEMES["dark"]["teks-di-aksen"])
        self._disabled_mark_color = QColor(THEMES["dark"]["muted"])

    def sync_theme(self, theme: str | dict) -> None:
        """Menyelaraskan warna tanda centang dengan token tema aktif."""
        tokens = THEMES.get(theme, THEMES["dark"]) if isinstance(theme, str) else theme
        self._mark_color = QColor(tokens["teks-di-aksen"])
        self._disabled_mark_color = QColor(tokens["muted"])
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        if not self.isChecked():
            return

        opt = QStyleOptionButton()
        self.initStyleOption(opt)
        ind = self.style().subElementRect(QStyle.SE_CheckBoxIndicator, opt, self)
        if ind.isEmpty():
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        color = self._mark_color if self.isEnabled() else self._disabled_mark_color
        pen = QPen(color, 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)

        r = QRectF(ind)
        path = QPainterPath()
        path.moveTo(r.left() + r.width() * 0.24, r.top() + r.height() * 0.52)
        path.lineTo(r.left() + r.width() * 0.43, r.top() + r.height() * 0.72)
        path.lineTo(r.left() + r.width() * 0.77, r.top() + r.height() * 0.30)
        painter.drawPath(path)
        painter.end()


class Card(QFrame):
    """
    Kartu wadah konten dengan border-radius 20px, warna latar surface.
    Mendukung bayangan tipis pada mode terang.
    """

    def __init__(self, parent: QWidget | None = None, is_light: bool = False):
        super().__init__(parent)
        self.setObjectName("card")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.layout_container = QVBoxLayout(self)
        self.layout_container.setContentsMargins(28, 28, 28, 28)
        self.layout_container.setSpacing(24)

        if is_light:
            self._apply_shadow()

    def _apply_shadow(self):
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(16)
        shadow.setColor(QColor(20, 25, 34, 15))
        shadow.setOffset(0, 4)
        self.setGraphicsEffect(shadow)

    def set_light_shadow(self, enabled: bool):
        if enabled:
            self._apply_shadow()
        else:
            self.setGraphicsEffect(None)


class NavButton(QPushButton):
    """
    Tombol navigasi sidebar dengan tinggi 48px, radius 12px,
    state normal/hover/aktif (aksen-bg).
    """

    def __init__(
        self,
        text: str,
        icon: QIcon | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self._full_text = text
        clean_label = text.replace("&&", "&")
        self.setObjectName("nav_button")
        self.setText(text)
        self.setToolTip(clean_label)
        self.setAccessibleName(clean_label)
        self.setFixedHeight(48)
        self.setCursor(Qt.PointingHandCursor)
        if icon:
            self.setIcon(icon)
            self.setIconSize(QSize(20, 20))
        self.setProperty("active", "false")
        self.setProperty("collapsed", "false")

    def set_active(self, active: bool):
        self.setProperty("active", "true" if active else "false")
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def set_collapsed(self, collapsed: bool):
        self.setText("" if collapsed else self._full_text)
        self.setProperty("collapsed", "true" if collapsed else "false")
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()


class SegmentedControl(QWidget):
    """
    Kontrol segmented (misal Preset / Kustom) dengan tinggi 44px,
    padding wadah 4px, dan pilihan aktif.
    """

    selection_changed = Signal(int, str)

    def __init__(
        self,
        options: list[str],
        parent: QWidget | None = None,
        default_index: int = 0,
    ):
        super().__init__(parent)
        self.options = options
        self.selected_index = default_index
        self.setFixedHeight(44)
        self.setObjectName("segmented_control")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        self.button_group = QButtonGroup(self)
        self.button_group.setExclusive(True)
        self.buttons: list[QPushButton] = []

        for idx, opt in enumerate(options):
            btn = QPushButton(opt, self)
            btn.setFixedHeight(36)
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setChecked(idx == default_index)
            btn.clicked.connect(lambda checked=False, i=idx: self._on_button_clicked(i))
            self.button_group.addButton(btn, idx)
            layout.addWidget(btn)
            self.buttons.append(btn)

        self.update_style()

    def _on_button_clicked(self, index: int):
        self.selected_index = index
        self.update_style()
        self.selection_changed.emit(index, self.options[index])

    def set_current_index(self, index: int):
        if 0 <= index < len(self.buttons):
            self.buttons[index].setChecked(True)
            self._on_button_clicked(index)

    def update_style(self):
        # Tombol yang aktif akan mendapat styling kontras
        for idx, btn in enumerate(self.buttons):
            if idx == self.selected_index:
                btn.setStyleSheet(
                    "background-color: palette(highlight); color: palette(highlighted-text); "
                    "border-radius: 10px; border: none; font-weight: 600; font-size: 14px;"
                )
            else:
                btn.setStyleSheet(
                    "background-color: transparent; color: palette(window-text); "
                    "border-radius: 10px; border: none; font-weight: 500; font-size: 14px;"
                )


class ToggleSwitch(QWidget):
    """
    Toggle switch 52x30 px dengan animasi geser lingkaran thumb.
    """

    toggled = Signal(bool)

    def __init__(self, parent: QWidget | None = None, checked: bool = False):
        super().__init__(parent)
        self.setFixedSize(52, 30)
        self.setCursor(Qt.PointingHandCursor)
        self._checked = checked
        self._thumb_offset = 24.0 if checked else 4.0

        self._anim = QPropertyAnimation(self, b"thumb_offset", self)
        self._anim.setDuration(160)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

    def isChecked(self) -> bool:
        return self._checked

    def setChecked(self, checked: bool):
        if self._checked != checked:
            self._checked = checked
            self._start_animation()
            self.toggled.emit(self._checked)

    def _get_thumb_offset(self) -> float:
        return self._thumb_offset

    def _set_thumb_offset(self, val: float):
        self._thumb_offset = val
        self.update()

    thumb_offset = Property(float, _get_thumb_offset, _set_thumb_offset)

    def _start_animation(self):
        start = self._thumb_offset
        end = 26.0 if self._checked else 4.0
        self._anim.stop()
        self._anim.setStartValue(start)
        self._anim.setEndValue(end)
        self._anim.start()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._checked = not self._checked
            self._start_animation()
            self.toggled.emit(self._checked)
        super().mouseReleaseEvent(event)

    def paintEvent(self, event: QPaintEvent):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        # Latar track pill
        track_rect = QRectF(0, 0, 52, 30)
        if self._checked:
            track_color = QColor("#5B9DFF")
        else:
            track_color = QColor(100, 110, 125, 100)

        painter.setBrush(QBrush(track_color))
        painter.setPen(Qt.NoPen)
        painter.drawRoundedRect(track_rect, 15, 15)

        # Thumb lingkaran
        thumb_rect = QRectF(self._thumb_offset, 4, 22, 22)
        painter.setBrush(QBrush(QColor("#FFFFFF")))
        painter.drawEllipse(thumb_rect)
        painter.end()


class StatusPill(QLabel):
    """
    Pill status dengan border-radius 999px dan background transparan.
    Status: 'ok', 'warn', 'danger', 'info'.
    """

    def __init__(
        self,
        text: str,
        status: str = "ok",
        parent: QWidget | None = None,
    ):
        super().__init__(text, parent)
        self.setObjectName("status_pill")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setProperty("status", status)
        self.setAlignment(Qt.AlignCenter)
        self.setFixedHeight(30)

    def set_status(self, status: str, text: str | None = None):
        self.setProperty("status", status)
        if text:
            self.setText(text)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()


class PrimaryButton(QPushButton):
    """Tombol utama dengan aksen penuh, tinggi 56px, radius 14px."""

    def __init__(self, text: str, parent: QWidget | None = None):
        super().__init__(text, parent)
        self.setObjectName("primary_button")
        self.setFixedHeight(56)
        self.setCursor(Qt.PointingHandCursor)


class SecondaryButton(QPushButton):
    """Tombol sekunder, tinggi 56px, radius 14px."""

    def __init__(self, text: str, parent: QWidget | None = None):
        super().__init__(text, parent)
        self.setObjectName("secondary_button")
        self.setFixedHeight(56)
        self.setCursor(Qt.PointingHandCursor)


class DangerButton(QPushButton):
    """Tombol bahaya/hentikan, tinggi 56px, radius 14px."""

    def __init__(self, text: str, parent: QWidget | None = None):
        super().__init__(text, parent)
        self.setObjectName("danger_button")
        self.setFixedHeight(56)
        self.setCursor(Qt.PointingHandCursor)


class SectionLabel(QLabel):
    """Label seksi: teks 12px kapital, letter-spacing 0.8px, muted."""

    def __init__(self, text: str, parent: QWidget | None = None):
        super().__init__(text.upper(), parent)
        self.setObjectName("section_label")


class StatCard(QFrame):
    """Kartu metrik statistik kecil dengan background surface2 dan radius 14px."""

    def __init__(
        self,
        title: str,
        value: str,
        subtext: str = "",
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setObjectName("stat_card")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedHeight(84)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(4)

        self.title_label = QLabel(title.upper(), self)
        self.title_label.setObjectName("section_label")

        self.value_label = QLabel(value, self)
        self.value_label.setStyleSheet("font-size: 20px; font-weight: 600;")

        layout.addWidget(self.title_label)
        layout.addWidget(self.value_label)

        if subtext:
            self.sub_label = QLabel(subtext, self)
            self.sub_label.setStyleSheet("font-size: 12px; color: #8D96A5;")
            layout.addWidget(self.sub_label)


class StageBarItem(QWidget):
    """
    Satu batang tahap dalam rangkaian 6 tahap proses ODM.
    Menampilkan nama tahap dan progress bar mini (tinggi 8px, radius 4px).
    """

    def __init__(self, stage_name: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.stage_name = stage_name
        self.fill_fraction = 0.0  # 0.0 s/d 1.0

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.label = QLabel(stage_name, self)
        self.label.setStyleSheet("font-size: 12px; font-weight: 500; color: #8D96A5;")
        self.label.setAlignment(Qt.AlignLeft)
        layout.addWidget(self.label)

        # Bar canvas
        self.bar_widget = QWidget(self)
        self.bar_widget.setFixedHeight(8)
        self.bar_widget.paintEvent = self._paint_bar
        layout.addWidget(self.bar_widget)

    def set_fraction(self, fraction: float, is_current: bool = False):
        self.fill_fraction = max(0.0, min(1.0, float(fraction)))
        if self.fill_fraction >= 1.0:
            self.label.setStyleSheet("font-size: 12px; font-weight: 600; color: #3DD68C;")
        elif is_current:
            self.label.setStyleSheet("font-size: 12px; font-weight: 600; color: #5B9DFF;")
        else:
            self.label.setStyleSheet("font-size: 12px; font-weight: 500; color: #8D96A5;")
        self.bar_widget.update()

    def _paint_bar(self, event):
        painter = QPainter(self.bar_widget)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = self.bar_widget.rect()

        # Track background
        bg_rect = QRectF(0, 0, rect.width(), rect.height())
        painter.setBrush(QBrush(QColor(100, 110, 125, 60)))
        painter.setPen(Qt.NoPen)
        painter.drawRoundedRect(bg_rect, 4, 4)

        # Fill bar
        if self.fill_fraction > 0:
            fill_w = max(4.0, rect.width() * self.fill_fraction)
            fill_rect = QRectF(0, 0, fill_w, rect.height())
            fill_color = QColor("#3DD68C") if self.fill_fraction >= 1.0 else QColor("#5B9DFF")
            painter.setBrush(QBrush(fill_color))
            painter.drawRoundedRect(fill_rect, 4, 4)

        painter.end()


class StepBar(QWidget):
    """
    Rangkaian 6 batang tahap ODM: Foto, Fitur, SfM, Dense, DEM, Ortho.
    Memperbarui tingkat pengisian secara proporsional.
    """

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        self.stage_names = ["Foto", "Fitur", "SfM", "Dense", "DEM", "Ortho"]
        self.items: list[StageBarItem] = []

        for name in self.stage_names:
            item = StageBarItem(name, self)
            layout.addWidget(item)
            self.items.append(item)

    def update_progress(self, current_stage_idx: int, fills: list[float]):
        """Memperbarui visual pengisian setiap batang tahap."""
        for idx, item in enumerate(self.items):
            fraction = fills[idx] if idx < len(fills) else 0.0
            is_cur = (idx == current_stage_idx and fraction < 1.0)
            item.set_fraction(fraction, is_current=is_cur)


class MiniProgressBar(QWidget):
    """Batang progress tipis (tinggi 4-6px) untuk kartu metrik hardware."""

    def __init__(self, parent: QWidget | None = None, height: int = 5):
        super().__init__(parent)
        self.setFixedHeight(height)
        self.fraction = 0.0
        self.accent_color = QColor("#5B9DFF")

    def set_value(self, fraction: float, color_hex: str | None = None):
        self.fraction = max(0.0, min(1.0, fraction))
        if color_hex:
            self.accent_color = QColor(color_hex)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = self.rect()

        # Track
        bg_rect = QRectF(0, 0, rect.width(), rect.height())
        painter.setBrush(QBrush(QColor(100, 110, 125, 40)))
        painter.setPen(Qt.NoPen)
        painter.drawRoundedRect(bg_rect, 2, 2)

        # Fill
        if self.fraction > 0:
            fill_w = max(2.0, rect.width() * self.fraction)
            fill_rect = QRectF(0, 0, fill_w, rect.height())
            painter.setBrush(QBrush(self.accent_color))
            painter.drawRoundedRect(fill_rect, 2, 2)

        painter.end()


class StatCardWithBar(QFrame):
    """Kartu metrik hardware (GPU, VRAM, RAM, Disk) dengan mini progress bar di bawahnya."""

    def __init__(
        self,
        title: str,
        value: str = "-",
        subtext: str = "",
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setObjectName("stat_card")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedHeight(88)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(4)

        header_layout = QHBoxLayout()
        self.title_label = QLabel(title.upper(), self)
        self.title_label.setObjectName("section_label")
        header_layout.addWidget(self.title_label)
        header_layout.addStretch()

        self.value_label = QLabel(value, self)
        self.value_label.setStyleSheet("font-size: 16px; font-weight: 600;")
        header_layout.addWidget(self.value_label)

        layout.addLayout(header_layout)

        if subtext:
            self.sub_label = QLabel(subtext, self)
            self.sub_label.setStyleSheet("font-size: 11px; color: #8D96A5;")
            layout.addWidget(self.sub_label)
        else:
            self.sub_label = None

        layout.addStretch()
        self.bar = MiniProgressBar(self)
        layout.addWidget(self.bar)

    def set_stats(self, value_text: str, fraction: float, sub_text: str | None = None):
        self.value_label.setText(value_text)
        self.bar.set_value(fraction)
        if sub_text and self.sub_label:
            self.sub_label.setText(sub_text)


class PresetCard(QFrame):
    """
    Kartu pilihan preset dengan radio bullet, judul, dan deskripsi.
    Dapat diklik untuk memilih.
    """

    selected = Signal(str)

    def __init__(
        self,
        key: str,
        title: str,
        desc: str,
        is_selected: bool = False,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.key = key
        self.title = title
        self.desc = desc
        self.is_selected = is_selected
        self.setObjectName("stat_card")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(68)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(12)

        # Radio bullet visual
        self.radio_widget = QWidget(self)
        self.radio_widget.setFixedSize(20, 20)
        self.radio_widget.paintEvent = self._paint_radio
        layout.addWidget(self.radio_widget)

        # Text column
        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(2)

        self.title_lbl = QLabel(title, self)
        self.title_lbl.setStyleSheet("font-size: 14px; font-weight: 600;")
        text_col.addWidget(self.title_lbl)

        self.desc_lbl = QLabel(desc, self)
        self.desc_lbl.setStyleSheet("font-size: 12px; color: #8D96A5;")
        self.desc_lbl.setWordWrap(True)
        text_col.addWidget(self.desc_lbl)

        layout.addLayout(text_col, stretch=1)
        self.update_appearance()

    def set_selected(self, selected: bool):
        self.is_selected = selected
        self.update_appearance()

    def update_appearance(self):
        if self.is_selected:
            self.setStyleSheet(
                "PresetCard {"
                "  border: 1.5px solid #5B9DFF;"
                "  border-radius: 14px;"
                "  background-color: rgba(91, 157, 255, 0.10);"
                "}"
            )
        else:
            self.setStyleSheet(
                "PresetCard {"
                "  border: 1px solid transparent;"
                "  border-radius: 14px;"
                "}"
            )
        self.radio_widget.update()

    def _paint_radio(self, event):
        painter = QPainter(self.radio_widget)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = self.radio_widget.rect()

        center_x = rect.width() / 2.0
        center_y = rect.height() / 2.0
        radius = 8.0

        if self.is_selected:
            painter.setPen(QColor("#5B9DFF"))
            painter.setBrush(QBrush(QColor("#5B9DFF")))
            painter.drawEllipse(QRectF(center_x - radius, center_y - radius, radius * 2, radius * 2))

            painter.setBrush(QBrush(QColor("#FFFFFF")))
            painter.drawEllipse(QRectF(center_x - 3.5, center_y - 3.5, 7.0, 7.0))
        else:
            painter.setPen(QColor(140, 150, 165))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(QRectF(center_x - radius, center_y - radius, radius * 2, radius * 2))

        painter.end()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.selected.emit(self.key)
        super().mouseReleaseEvent(event)


class LogView(QFrame):
    """
    Panel Log lengkap:
    - QPlainTextEdit dengan batas 5000 baris
    - Pembersihan ANSI
    - Format bertimestamp & label level berwarna (INFO ok, WARN warn, ERROR danger)
    - Filter Semua / Peringatan / Error
    - Tombol Salin dan Simpan ke berkas .txt
    - Panel dapat diciutkan (collapsible)
    - Auto-scroll pintar (berhenti saat pengguna scroll ke atas, aktif lagi saat di bawah)
    """

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("card")
        self.setAttribute(Qt.WA_StyledBackground, True)

        self._raw_entries: list[dict] = []  # Buffer penuh: [{'time': ..., 'level': ..., 'msg': ...}]
        self._max_buffer = 5000
        self._filter_mode = "all"  # 'all', 'warn', 'error'
        self._auto_scroll = True
        self._is_collapsed = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)

        # 1. Header Toolbar
        toolbar = QHBoxLayout()
        toolbar.setSpacing(12)

        self.title_label = QLabel("LOG PROSES", self)
        self.title_label.setObjectName("section_label")
        toolbar.addWidget(self.title_label)

        # Filter Segmented / Group
        self.btn_all = QPushButton("Semua", self)
        self.btn_warn = QPushButton("Peringatan", self)
        self.btn_error = QPushButton("Error", self)

        for btn in (self.btn_all, self.btn_warn, self.btn_error):
            btn.setFixedHeight(30)
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet(
                "QPushButton { font-size: 12px; padding: 2px 12px; border-radius: 8px; border: none; background: rgba(140,150,165,0.15); }"
                "QPushButton:checked { background-color: #5B9DFF; color: #FFFFFF; font-weight: 600; }"
            )

        self.btn_all.setChecked(True)
        self.filter_group = QButtonGroup(self)
        self.filter_group.setExclusive(True)
        self.filter_group.addButton(self.btn_all, 0)
        self.filter_group.addButton(self.btn_warn, 1)
        self.filter_group.addButton(self.btn_error, 2)
        self.filter_group.idClicked.connect(self._on_filter_changed)

        toolbar.addWidget(self.btn_all)
        toolbar.addWidget(self.btn_warn)
        toolbar.addWidget(self.btn_error)
        toolbar.addStretch()

        self._action_btn_style = (
            "QPushButton { font-size: 12px; padding: 2px 14px; border-radius: 8px; "
            "border: 1px solid rgba(140,150,165,0.3); background: transparent; }"
            "QPushButton:hover { background: rgba(140,150,165,0.15); }"
        )
        self._copy_done_btn_style = (
            "QPushButton { font-size: 12px; font-weight: 600; padding: 2px 14px; border-radius: 8px; "
            "border: 1px solid #3DD68C; background: rgba(61,214,140,0.18); color: #3DD68C; }"
        )

        from PySide6.QtCore import QTimer

        self._copy_feedback_timer = QTimer(self)
        self._copy_feedback_timer.setSingleShot(True)
        self._copy_feedback_timer.setInterval(1500)
        self._copy_feedback_timer.timeout.connect(self._reset_copy_button)

        # Tombol Salin
        self.btn_copy = QPushButton("Salin", self)
        self.btn_copy.setFixedHeight(30)
        self.btn_copy.setCursor(Qt.PointingHandCursor)
        self.btn_copy.setStyleSheet(self._action_btn_style)
        self.btn_copy.clicked.connect(self.copy_log_to_clipboard)
        toolbar.addWidget(self.btn_copy)

        # Tombol Simpan
        self.btn_save = QPushButton("Simpan", self)
        self.btn_save.setFixedHeight(30)
        self.btn_save.setCursor(Qt.PointingHandCursor)
        self.btn_save.setStyleSheet(self._action_btn_style)
        self.btn_save.clicked.connect(self.save_log_to_file)
        toolbar.addWidget(self.btn_save)

        # Tombol Ciutkan / Buka (gaya border seragam dengan Salin & Simpan)
        self.btn_toggle = QPushButton("Ciutkan", self)
        self.btn_toggle.setFixedHeight(30)
        self.btn_toggle.setCursor(Qt.PointingHandCursor)
        self.btn_toggle.setStyleSheet(self._action_btn_style)
        self.btn_toggle.clicked.connect(self.toggle_collapsed)
        toolbar.addWidget(self.btn_toggle)

        layout.addLayout(toolbar)

        # 2. Text Area (QPlainTextEdit)
        from PySide6.QtWidgets import QPlainTextEdit
        from PySide6.QtGui import QTextCursor

        self.text_edit = QPlainTextEdit(self)
        self.text_edit.setReadOnly(True)
        self.text_edit.setMaximumBlockCount(5000)
        self.text_edit.setMinimumHeight(88)
        self.text_edit.setStyleSheet(
            "QPlainTextEdit {"
            "  font-family: 'JetBrains Mono', Consolas, monospace;"
            "  font-size: 13px;"
            "  line-height: 1.4;"
            "  border: none;"
            "  background-color: transparent;"
            "}"
        )
        self.text_edit.verticalScrollBar().valueChanged.connect(self._on_scroll_changed)
        layout.addWidget(self.text_edit)

    def _on_scroll_changed(self, value: int):
        bar = self.text_edit.verticalScrollBar()
        # Jika berada dalam jarak 10 px dari dasar, aktifkan auto-scroll kembali
        if bar.maximum() - value <= 10:
            self._auto_scroll = True
        else:
            self._auto_scroll = False

    def append_log_line(self, line: str, level: str | None = None):
        """Memproses baris log baru, membedah level, dan menambahkannya."""
        from datetime import datetime
        from log_parser import strip_ansi

        clean_text = strip_ansi(line).rstrip()
        if not clean_text:
            return

        ts = datetime.now().strftime("%H:%M:%S")
        if level is not None:
            norm_level = level.upper()
            if norm_level == "WARNING":
                norm_level = "WARN"
            if norm_level == "ERROR":
                resolved_level = "ERROR"
                color_hex = "#FF7A7A"
            elif norm_level == "WARN":
                resolved_level = "WARN"
                color_hex = "#F5B94A"
            else:
                resolved_level = "INFO"
                color_hex = "#3DD68C"
        else:
            lower = clean_text.lower()

            is_debug_line = (
                " debug:" in lower
                or lower.startswith("debug:")
                or "[debug]" in lower
                or "matches: failed" in lower
            )
            if is_debug_line:
                resolved_level = "INFO"
                color_hex = "#3DD68C"
            elif "error" in lower or "fatal" in lower or "exception" in lower or "fail" in lower:
                resolved_level = "ERROR"
                color_hex = "#FF7A7A"
            elif "warning" in lower or "warn" in lower:
                resolved_level = "WARN"
                color_hex = "#F5B94A"
            else:
                resolved_level = "INFO"
                color_hex = "#3DD68C"

        entry = {
            "time": ts,
            "level": resolved_level,
            "color": color_hex,
            "text": clean_text,
        }
        self._raw_entries.append(entry)
        if len(self._raw_entries) > self._max_buffer:
            self._raw_entries.pop(0)

        # Cek apakah baris ini lolos filter saat ini
        if self._matches_filter(resolved_level):
            self._render_line(entry)

    def _matches_filter(self, level: str) -> bool:
        if self._filter_mode == "all":
            return True
        elif self._filter_mode == "warn":
            return level in ("WARN", "ERROR")
        elif self._filter_mode == "error":
            return level == "ERROR"
        return True

    def _render_line(self, entry: dict):
        from PySide6.QtGui import QTextCursor

        # HTML formatting baris: timestamp muted, badge warna, teks isi
        html = (
            f"<span style='color: #8D96A5;'>[{entry['time']}]</span> "
            f"<b style='color: {entry['color']};'>[{entry['level']}]</b> "
            f"<span>{entry['text']}</span>"
        )
        self.text_edit.appendHtml(html)

        if self._auto_scroll:
            self.text_edit.moveCursor(QTextCursor.End)

    def _on_filter_changed(self, btn_id: int):
        modes = ["all", "warn", "error"]
        self._filter_mode = modes[btn_id]
        self._rebuild_display()

    def _rebuild_display(self):
        from PySide6.QtGui import QTextCursor

        self.text_edit.clear()
        for entry in self._raw_entries:
            if self._matches_filter(entry["level"]):
                self._render_line(entry)
        if self._auto_scroll:
            self.text_edit.moveCursor(QTextCursor.End)

    def clear(self):
        self._raw_entries.clear()
        self.text_edit.clear()

    def get_raw_lines(self) -> list[str]:
        """Mengembalikan seluruh baris log bertimestamp untuk kebutuhan ekspor atau sanitasi."""
        return [
            f"[{e['time']}] [{e['level']}] {e['text']}"
            for e in self._raw_entries
        ]

    def _reset_copy_button(self):
        self.btn_copy.setText("Salin")
        self.btn_copy.setStyleSheet(self._action_btn_style)

    def copy_log_to_clipboard(self):
        from PySide6.QtWidgets import QApplication

        filtered_text = "\n".join(
            f"[{e['time']}] [{e['level']}] {e['text']}"
            for e in self._raw_entries
            if self._matches_filter(e["level"])
        )
        if filtered_text:
            QApplication.clipboard().setText(filtered_text)
            self.btn_copy.setText("Tersalin")
            self.btn_copy.setStyleSheet(self._copy_done_btn_style)
            self._copy_feedback_timer.start()

    def save_log_to_file(self):
        from PySide6.QtWidgets import QFileDialog

        full_text = "\n".join(
            f"[{e['time']}] [{e['level']}] {e['text']}" for e in self._raw_entries
        )
        if not full_text:
            return

        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Simpan Log Pemrosesan ODM",
            "odm_process_log.txt",
            "Text Files (*.txt);;All Files (*)",
        )
        if file_path:
            try:
                with open(file_path, "w", encoding="utf-8") as f:
                    f.write(full_text)
            except OSError as e:
                from PySide6.QtWidgets import QMessageBox

                QMessageBox.warning(self, "Gagal Menyimpan Log", f"Berkas log tidak bisa disimpan:\n{e}")

    def toggle_collapsed(self):
        self._is_collapsed = not self._is_collapsed
        self.text_edit.setVisible(not self._is_collapsed)
        self.btn_toggle.setText("Buka" if self._is_collapsed else "Ciutkan")


class ShutdownBanner(QFrame):
    """Spanduk hitung mundur 60 detik auto-shutdown dengan tombol batalkan."""

    cancelled = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("card")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(
            "ShutdownBanner {"
            "  border: 1.5px solid #F5B94A;"
            "  background-color: rgba(245, 185, 74, 0.12);"
            "  border-radius: 14px;"
            "}"
        )
        self.setFixedHeight(64)

        from PySide6.QtCore import QTimer

        self.remaining_seconds = 60
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self._on_tick)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 10, 20, 10)
        layout.setSpacing(16)

        self.info_lbl = QLabel(f"Komputer akan mati otomatis dalam {self.remaining_seconds} detik...", self)
        self.info_lbl.setStyleSheet("font-size: 14px; font-weight: 600; color: #F5B94A;")
        layout.addWidget(self.info_lbl)

        layout.addStretch()

        self.btn_cancel = QPushButton("Batalkan Shutdown", self)
        self.btn_cancel.setFixedHeight(40)
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.setStyleSheet(
            "QPushButton {"
            "  background-color: #F5B94A;"
            "  color: #07101F;"
            "  font-weight: 600;"
            "  font-size: 13px;"
            "  border-radius: 10px;"
            "  padding: 0 16px;"
            "  border: none;"
            "}"
            "QPushButton:hover { background-color: #E0A639; }"
        )
        self.btn_cancel.clicked.connect(self.cancel_shutdown)
        layout.addWidget(self.btn_cancel)

    def start_countdown(self, seconds: int = 60):
        self.remaining_seconds = seconds
        self.info_lbl.setText(f"Komputer akan mati otomatis dalam {self.remaining_seconds} detik...")
        self.timer.start()

    def _on_tick(self):
        self.remaining_seconds -= 1
        if self.remaining_seconds <= 0:
            self.timer.stop()
            self.info_lbl.setText("Mematikan komputer sekarang...")
        else:
            self.info_lbl.setText(f"Komputer akan mati otomatis dalam {self.remaining_seconds} detik...")

    def cancel_shutdown(self):
        self.timer.stop()
        self.cancelled.emit()


class ProjectRow(QFrame):
    """
    Kartu baris proyek setinggi 80 px sesuai DESIGN.md:
    - Ikon folder SVG dalam kotak 44x44 px
    - Nama proyek (15px, weight 600) & metadata '{n} foto · {tanggal}' (13px, muted)
    - StatusPill ('Selesai', 'Belum diproses', 'Gagal')
    - Mendukung pemilihan (selected state dengan border aksen biru)
    """

    clicked = Signal(str)
    double_clicked = Signal(str)

    def __init__(
        self,
        project_name: str,
        photo_count: int,
        date_str: str,
        status: str = "Belum diproses",
        is_selected: bool = False,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.project_name = project_name
        self.photo_count = photo_count
        self.date_str = date_str
        self.status_text = status
        self.is_selected = is_selected

        self.setObjectName("project_row")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedHeight(80)
        self.setCursor(Qt.PointingHandCursor)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(16)

        # 1. Kotak Ikon Folder
        self.icon_box = QLabel(self)
        self.icon_box.setObjectName("project_icon_box")
        self.icon_box.setFixedSize(44, 44)
        self.icon_box.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.icon_box)

        # 2. Kolom Teks (Nama & Info)
        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(4)
        text_col.setAlignment(Qt.AlignVCenter)

        self.lbl_name = QLabel(project_name, self)
        self.lbl_name.setStyleSheet("border: none; font-size: 15px; font-weight: 600; background: transparent;")
        text_col.addWidget(self.lbl_name)

        self.lbl_meta = QLabel(f"{photo_count} foto · {date_str}", self)
        self.lbl_meta.setStyleSheet("border: none; font-size: 13px; color: #8D96A5; background: transparent;")
        text_col.addWidget(self.lbl_meta)

        layout.addLayout(text_col, stretch=1)

        # 3. Status Pill
        if status == "Selesai":
            pill_kind = "ok"
        elif status == "Gagal":
            pill_kind = "danger"
        elif status == "Berjalan":
            pill_kind = "warn"
        else:
            pill_kind = "info"
        self.pill = StatusPill(status, status=pill_kind, parent=self)
        self.pill.setMinimumWidth(104)
        layout.addWidget(self.pill, alignment=Qt.AlignVCenter)

        self.update_appearance()

    def set_selected(self, selected: bool):
        self.is_selected = selected
        self.update_appearance()

    def update_appearance(self):
        from ui.icons import get_svg_pixmap

        if self.is_selected:
            self.setStyleSheet(
                "QFrame#project_row {"
                "  border: 1.5px solid #5B9DFF;"
                "  border-radius: 14px;"
                "  background-color: rgba(91, 157, 255, 0.10);"
                "}"
            )
            self.icon_box.setStyleSheet(
                "QLabel#project_icon_box { border: none; background-color: rgba(91, 157, 255, 0.16); border-radius: 12px; }"
            )
            self.icon_box.setPixmap(get_svg_pixmap("folder", "#5B9DFF", 20))
        else:
            self.setStyleSheet(
                "QFrame#project_row {"
                "  border: 1px solid transparent;"
                "  border-radius: 14px;"
                "  background-color: rgba(140, 150, 165, 0.08);"
                "}"
            )
            self.icon_box.setStyleSheet(
                "QLabel#project_icon_box { border: none; background-color: rgba(140, 150, 165, 0.12); border-radius: 12px; }"
            )
            self.icon_box.setPixmap(get_svg_pixmap("folder", "#8D96A5", 20))

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.project_name)
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.double_clicked.emit(self.project_name)
        super().mouseDoubleClickEvent(event)


class MonthCalendar(QWidget):
    """
    Kalender bulanan minimalis (Senin pertama) sesuai mockup DESIGN.md.
    Menampilkan header bulan/tahun, hari Sen..Min, dan grid tanggal interaktif.
    """

    date_selected = Signal(object)  # emits datetime.date

    def __init__(self, initial_date=None, parent: QWidget | None = None):
        super().__init__(parent)
        import calendar
        from datetime import date
        from PySide6.QtWidgets import QGridLayout
        from projects import BULAN_PANJANG_INDONESIA

        self._cal = calendar.Calendar(firstweekday=0)  # 0 = Senin
        self._bulan_names = BULAN_PANJANG_INDONESIA
        self.selected_date: date = initial_date or date.today()
        self.view_year: int = self.selected_date.year
        self.view_month: int = self.selected_date.month

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)

        # Header baris: TANGGAL PEMOTRETAN + < Bulan Tahun >
        hdr = QHBoxLayout()
        hdr.setSpacing(6)

        lbl_sec = SectionLabel("TANGGAL PEMOTRETAN", self)
        hdr.addWidget(lbl_sec)
        hdr.addStretch()

        self.btn_prev = QPushButton("‹", self)
        self.btn_prev.setFixedSize(26, 26)
        self.btn_prev.setCursor(Qt.PointingHandCursor)
        self.btn_prev.setStyleSheet(
            "QPushButton { border: none; border-radius: 6px; font-size: 16px; font-weight: 600; background: transparent; color: #8D96A5; }"
            "QPushButton:hover { background: rgba(140,150,165,0.15); color: #5B9DFF; }"
        )
        self.btn_prev.clicked.connect(self.prev_month)
        hdr.addWidget(self.btn_prev)

        self.lbl_month_year = QLabel("", self)
        self.lbl_month_year.setStyleSheet("font-size: 13px; font-weight: 600;")
        self.lbl_month_year.setAlignment(Qt.AlignCenter)
        hdr.addWidget(self.lbl_month_year)

        self.btn_next = QPushButton("›", self)
        self.btn_next.setFixedSize(26, 26)
        self.btn_next.setCursor(Qt.PointingHandCursor)
        self.btn_next.setStyleSheet(
            "QPushButton { border: none; border-radius: 6px; font-size: 16px; font-weight: 600; background: transparent; color: #8D96A5; }"
            "QPushButton:hover { background: rgba(140,150,165,0.15); color: #5B9DFF; }"
        )
        self.btn_next.clicked.connect(self.next_month)
        hdr.addWidget(self.btn_next)

        root.addLayout(hdr)

        # Grid 7 kolom (Sen..Min + maks 6 baris minggu)
        self.grid = QGridLayout()
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(4)
        self.grid.setVerticalSpacing(4)

        day_headers = ["Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min"]
        for col, d_name in enumerate(day_headers):
            lbl = QLabel(d_name, self)
            lbl.setAlignment(Qt.AlignCenter)
            lbl.setFixedHeight(24)
            lbl.setStyleSheet("font-size: 12px; color: #8D96A5; font-weight: 500;")
            self.grid.addWidget(lbl, 0, col)

        self.day_buttons: list[QPushButton] = []
        for idx in range(42):
            btn = QPushButton("", self)
            btn.setFixedSize(40, 34)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, b=btn: self._on_day_btn_clicked(b))
            row = (idx // 7) + 1
            col = idx % 7
            self.grid.addWidget(btn, row, col)
            self.day_buttons.append(btn)

        root.addLayout(self.grid)
        self._render_calendar()

    def _on_day_btn_clicked(self, btn: QPushButton):
        from datetime import date

        day_num = btn.property("day_num")
        if day_num and int(day_num) > 0:
            self.set_selected_date(date(self.view_year, self.view_month, int(day_num)))

    def set_selected_date(self, new_date):
        self.selected_date = new_date
        self.view_year = new_date.year
        self.view_month = new_date.month
        self._render_calendar()
        self.date_selected.emit(self.selected_date)

    def prev_month(self):
        if self.view_month == 1:
            self.view_month = 12
            self.view_year -= 1
        else:
            self.view_month -= 1
        self._render_calendar()

    def next_month(self):
        if self.view_month == 12:
            self.view_month = 1
            self.view_year += 1
        else:
            self.view_month += 1
        self._render_calendar()

    def _render_calendar(self):
        from datetime import date

        m_name = self._bulan_names[self.view_month]
        self.lbl_month_year.setText(f"{m_name} {self.view_year}")

        weeks = self._cal.monthdayscalendar(self.view_year, self.view_month)
        flat_days: list[int] = []
        for w in weeks:
            flat_days.extend(w)
        while len(flat_days) < 42:
            flat_days.append(0)

        for idx, btn in enumerate(self.day_buttons):
            day_num = flat_days[idx]
            btn.setProperty("day_num", day_num)

            if day_num == 0:
                btn.setText("")
                btn.setEnabled(False)
                btn.setStyleSheet("border: none; background: transparent;")
            else:
                btn.setText(str(day_num))
                btn.setEnabled(True)
                cur_d = date(self.view_year, self.view_month, day_num)
                is_sel = (cur_d == self.selected_date)
                if is_sel:
                    btn.setStyleSheet(
                        "QPushButton {"
                        "  background-color: #5B9DFF;"
                        "  color: #07101F;"
                        "  font-size: 13px;"
                        "  font-weight: 700;"
                        "  border-radius: 10px;"
                        "  border: none;"
                        "}"
                    )
                else:
                    btn.setStyleSheet(
                        "QPushButton {"
                        "  background-color: transparent;"
                        "  font-size: 13px;"
                        "  font-weight: 500;"
                        "  border-radius: 10px;"
                        "  border: none;"
                        "}"
                        "QPushButton:hover {"
                        "  background-color: rgba(140, 150, 165, 0.16);"
                        "}"
                    )



