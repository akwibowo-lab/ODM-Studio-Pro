"""
Dialog Preview & Kirim Laporan Bug / Benchmark (PySide6) untuk ODM Studio Pro.
Menampilkan payload JSON yang telah disanitasi sebelum dikirim via HTTPS POST.
"""

import json
import threading
from typing import Any, Dict, Iterable, Optional, Sequence

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

import config
from report_sanitizer import build_report_payload, send_report
from ui.theme import THEMES, build_qss
from ui.widgets import (
    Card,
    PrimaryButton,
    SecondaryButton,
    SectionLabel,
    SegmentedControl,
    StatusPill,
)


class ReportDialogSignals(QObject):
    """Sinyal Qt thread-safe untuk hasil pengiriman laporan HTTPS."""

    sig_send_finished = Signal(bool, str)


class ReportPreviewDialog(QDialog):
    """Dialog pratinjau payload JSON anonim sebelum mengirim laporan bug atau benchmark."""

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        default_report_type: str = "bug",
        log_lines: Sequence[str] = (),
        benchmark_data: Optional[Dict[str, Any]] = None,
        project_names: Iterable[str] = (),
        extra_tokens: Iterable[str] = (),
        endpoint_url: Optional[str] = None,
    ):
        super().__init__(parent)
        self._log_lines = list(log_lines)
        self._benchmark_data = dict(benchmark_data or {})
        self._project_names = list(project_names)
        self._extra_tokens = list(extra_tokens)
        self._endpoint_url = endpoint_url
        self._is_sending = False
        self._report_type = "benchmark" if default_report_type == "benchmark" else "bug"

        self.setWindowTitle("Kirim Laporan Bug / Benchmark - ODM Studio Pro")
        self.setMinimumSize(720, 620)
        self.resize(780, 680)
        self.setWindowModality(Qt.ApplicationModal)

        cfg = config.load_config()
        self._force_cpu = config.get_force_cpu(cfg)
        theme_name = config.get_theme(cfg)
        self._theme = THEMES.get(theme_name, THEMES["dark"])
        self.setStyleSheet(build_qss(self._theme))

        self.signals = ReportDialogSignals()
        self.signals.sig_send_finished.connect(self._on_send_finished)

        self._setup_ui()
        self._refresh_preview()

    def _setup_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 20, 20, 20)
        outer.setSpacing(12)

        self.card = Card(self)
        layout = self.card.layout_container
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(16)

        # Header
        header_row = QHBoxLayout()
        header_row.setSpacing(12)

        title_col = QVBoxLayout()
        title_col.setSpacing(4)
        self.lbl_title = QLabel("Kirim Laporan Bug / Benchmark", self.card)
        self.lbl_title.setStyleSheet("font-size: 22px; font-weight: 700;")
        title_col.addWidget(self.lbl_title)

        self.lbl_subtitle = QLabel(
            "Path lokal, nama proyek, username, dan IP lokal otomatis disamarkan sebelum dikirim.",
            self.card,
        )
        self.lbl_subtitle.setStyleSheet(f"font-size: 13px; color: {self._theme['muted']};")
        self.lbl_subtitle.setWordWrap(True)
        title_col.addWidget(self.lbl_subtitle)

        header_row.addLayout(title_col, stretch=1)
        self.privacy_pill = StatusPill("Data Anonim", status="ok", parent=self.card)
        header_row.addWidget(self.privacy_pill, alignment=Qt.AlignTop)
        layout.addLayout(header_row)

        # Jenis laporan
        layout.addWidget(SectionLabel("JENIS LAPORAN", self.card))
        self.type_segmented = SegmentedControl(
            ["Laporan Bug", "Benchmark Kinerja"],
            parent=self.card,
            default_index=1 if self._report_type == "benchmark" else 0,
        )
        self.type_segmented.selection_changed.connect(self._on_type_changed)
        layout.addWidget(self.type_segmented)

        # Catatan opsional
        layout.addWidget(SectionLabel("CATATAN OPSIONAL", self.card))
        self.note_input = QPlainTextEdit(self.card)
        self.note_input.setPlaceholderText(
            "Tambahkan gejala bug, langkah reproduksi, atau catatan benchmark (opsional)..."
        )
        self.note_input.setFixedHeight(74)
        self.note_input.setStyleSheet(
            f"QPlainTextEdit {{ background-color: {self._theme['surface2']}; "
            f"color: {self._theme['teks']}; border-radius: 12px; padding: 10px 12px; "
            f"border: 1px solid rgba(141, 150, 165, 0.2); font-size: 13px; }}"
        )
        self.note_input.textChanged.connect(self._refresh_preview)
        layout.addWidget(self.note_input)

        # Preview JSON
        preview_header = QHBoxLayout()
        preview_header.addWidget(SectionLabel("PRATINJAU PAYLOAD JSON", self.card))
        preview_header.addStretch()

        self.btn_copy_json = SecondaryButton("Salin JSON", self.card)
        self.btn_copy_json.setFixedHeight(34)
        self.btn_copy_json.clicked.connect(self._copy_payload_json)
        preview_header.addWidget(self.btn_copy_json)
        layout.addLayout(preview_header)

        self.preview_edit = QPlainTextEdit(self.card)
        self.preview_edit.setReadOnly(True)
        self.preview_edit.setStyleSheet(
            f"QPlainTextEdit {{ background-color: {self._theme['surface2']}; "
            f"color: {self._theme['teks']}; border-radius: 14px; padding: 12px; "
            f"border: 1px solid rgba(141, 150, 165, 0.2); "
            f"font-family: 'JetBrains Mono', Consolas, monospace; font-size: 12px; }}"
        )
        layout.addWidget(self.preview_edit, stretch=1)

        # Status & tombol aksi
        self.lbl_status = QLabel("", self.card)
        self.lbl_status.setStyleSheet(f"font-size: 13px; font-weight: 600; color: {self._theme['muted']};")
        self.lbl_status.setWordWrap(True)
        layout.addWidget(self.lbl_status)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(12)

        self.btn_close = SecondaryButton("Tutup", self.card)
        self.btn_close.clicked.connect(self.reject)
        btn_row.addWidget(self.btn_close, stretch=1)

        self.btn_send = PrimaryButton("Kirim Laporan", self.card)
        self.btn_send.clicked.connect(self.send_current_report)
        btn_row.addWidget(self.btn_send, stretch=2)

        layout.addLayout(btn_row)
        outer.addWidget(self.card)

    def _on_type_changed(self, index: int, _label: str = ""):
        self._report_type = "benchmark" if index == 1 else "bug"
        self._refresh_preview()

    def build_current_payload(self) -> Dict[str, Any]:
        """Menghasilkan payload tersanitasi terkini sesuai input pengguna."""
        return build_report_payload(
            report_type=self._report_type,
            log_lines=self._log_lines,
            benchmark_data=self._benchmark_data,
            user_note=self.note_input.toPlainText(),
            project_names=self._project_names,
            extra_tokens=self._extra_tokens,
            force_cpu=self._force_cpu,
        )

    def _refresh_preview(self):
        payload = self.build_current_payload()
        self.preview_edit.setPlainText(json.dumps(payload, indent=2, ensure_ascii=False))

    def _copy_payload_json(self):
        QApplication.clipboard().setText(self.preview_edit.toPlainText())
        self.lbl_status.setStyleSheet(f"font-size: 13px; font-weight: 600; color: {self._theme['ok']};")
        self.lbl_status.setText("Payload JSON tersanitasi disalin ke clipboard.")

    def send_current_report(self):
        """Mengirim payload laporan secara asinkron ke endpoint relay HTTPS."""
        if self._is_sending:
            return
        self._is_sending = True
        self.btn_send.setEnabled(False)
        self.btn_send.setText("Mengirim...")
        self.lbl_status.setStyleSheet(f"font-size: 13px; font-weight: 600; color: {self._theme['muted']};")
        self.lbl_status.setText("Mengirim laporan terenkripsi HTTPS ke endpoint relay...")

        payload = self.build_current_payload()
        endpoint = self._endpoint_url

        def _worker():
            try:
                res = send_report(payload, endpoint_url=endpoint)
                msg = f"Laporan berhasil dikirim (HTTP {res.get('status_code', 200)})."
                self._emit_send_result(True, msg)
            except Exception as exc:
                self._emit_send_result(False, str(exc))

        threading.Thread(target=_worker, daemon=True).start()

    def _emit_send_result(self, success: bool, message: str):
        try:
            self.signals.sig_send_finished.emit(success, message)
        except RuntimeError:
            pass

    def _on_send_finished(self, success: bool, message: str):
        self._is_sending = False
        self.btn_send.setEnabled(True)
        self.btn_send.setText("Kirim Laporan")
        color = self._theme["ok"] if success else self._theme["danger"]
        self.lbl_status.setStyleSheet(f"font-size: 13px; font-weight: 600; color: {color};")
        self.lbl_status.setText(message)
