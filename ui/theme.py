"""
Modul tema dan gaya UI untuk ODM Studio Pro (PySide6).
Sumber kebenaran: docs/design/DESIGN.md
"""

import re

# Token warna persis dari docs/design/DESIGN.md
THEME_DARK = {
    "bg": "#0E1116",
    "sidebar": "#0A0D11",
    "surface": "#161A21",
    "surface2": "#1D222B",
    "seg": "#2A303B",
    "teks": "#E8EBF1",
    "muted": "#8D96A5",
    "aksen": "#5B9DFF",
    "teks-di-aksen": "#07101F",
    "aksen-bg": "rgba(91, 157, 255, 0.12)",
    "ok": "#3DD68C",
    "ok-bg": "rgba(61, 214, 140, 0.13)",
    "warn": "#F5B94A",
    "danger": "#FF7A7A",
    "danger-bg": "rgba(255, 122, 122, 0.12)",
}

THEME_LIGHT = {
    "bg": "#F4F5F8",
    "sidebar": "#FFFFFF",
    "surface": "#FFFFFF",
    "surface2": "#F1F3F6",
    "seg": "#FFFFFF",
    "teks": "#141922",
    "muted": "#5A6473",
    "aksen": "#2563EB",
    "teks-di-aksen": "#FFFFFF",
    "aksen-bg": "rgba(37, 99, 235, 0.08)",
    "ok": "#15803D",
    "ok-bg": "rgba(21, 128, 61, 0.10)",
    "warn": "#A15A07",
    "danger": "#C62828",
    "danger-bg": "rgba(198, 40, 40, 0.08)",
}

THEMES = {
    "dark": THEME_DARK,
    "light": THEME_LIGHT,
}


def hex_to_rgb(hex_code: str) -> tuple[int, int, int]:
    """Mengubah kode warna heksadesimal (#RRGGBB) menjadi tuple (r, g, b)."""
    hex_clean = hex_code.lstrip("#")
    if len(hex_clean) == 3:
        hex_clean = "".join(c * 2 for c in hex_clean)
    return int(hex_clean[0:2], 16), int(hex_clean[2:4], 16), int(hex_clean[4:6], 16)


def calculate_relative_luminance(color_str: str) -> float:
    """
    Menghitung relative luminance sesuai standar WCAG 2.1.
    Menerima hex (#RRGGBB) atau rgba(r, g, b, a).
    """
    color_str = color_str.strip()
    if color_str.startswith("#"):
        r, g, b = hex_to_rgb(color_str)
    elif color_str.startswith("rgba") or color_str.startswith("rgb"):
        match = re.search(r"\(([\d\.\s]+),([\d\.\s]+),([\d\.\s]+)", color_str)
        if match:
            r = int(float(match.group(1).strip()))
            g = int(float(match.group(2).strip()))
            b = int(float(match.group(3).strip()))
        else:
            raise ValueError(f"Format rgb tidak dikenali: {color_str}")
    else:
        raise ValueError(f"Format warna tidak didukung: {color_str}")

    def channel_luminance(c_val: int) -> float:
        c_norm = c_val / 255.0
        if c_norm <= 0.04045:
            return c_norm / 12.92
        return ((c_norm + 0.055) / 1.055) ** 2.4

    r_lin = channel_luminance(r)
    g_lin = channel_luminance(g)
    b_lin = channel_luminance(b)
    return 0.2126 * r_lin + 0.7152 * g_lin + 0.0722 * b_lin


def calculate_contrast_ratio(color1: str, color2: str) -> float:
    """Menghitung contrast ratio antara dua warna (L1 + 0.05) / (L2 + 0.05)."""
    lum1 = calculate_relative_luminance(color1)
    lum2 = calculate_relative_luminance(color2)
    l_max = max(lum1, lum2)
    l_min = min(lum1, lum2)
    return (l_max + 0.05) / (l_min + 0.05)


def build_qss(theme: dict) -> str:
    """
    Menyusun stylesheet Qt (QSS) lengkap tanpa placeholder tersisa.
    Menggunakan token warna dari kamus tema yang diberikan.
    """
    is_dark = theme["bg"].lower() == "#0e1116"
    card_border = "none" if is_dark else f"1px solid rgba(20, 25, 34, 0.08)"
    sidebar_border = f"1px solid {theme['surface2']}" if not is_dark else "none"
    mr, mg, mb = hex_to_rgb(theme["muted"])
    muted_disabled = f"rgba({mr}, {mg}, {mb}, 0.38)"

    qss_template = """
/* Global Window Styling */
QMainWindow, QDialog, QWidget#root_container {{
    background-color: {bg};
    color: {teks};
    font-family: "Inter", "Segoe UI Variable", "Segoe UI", sans-serif;
    font-size: 15px;
}}

/* Sidebar Container */
QWidget#sidebar_container {{
    background-color: {sidebar};
    border-right: {sidebar_border};
}}

/* App Title & Subtitle in Sidebar */
QLabel#sidebar_title {{
    color: {teks};
    font-size: 16px;
    font-weight: 600;
}}
QLabel#sidebar_subtitle {{
    color: {muted};
    font-size: 13px;
}}

/* Card Container */
QWidget#card {{
    background-color: {surface};
    border-radius: 20px;
    border: {card_border};
}}

QWidget#stat_card {{
    background-color: {surface2};
    border-radius: 14px;
}}

/* Navigation Buttons in Sidebar */
QPushButton#nav_button {{
    background-color: transparent;
    color: {muted};
    border: none;
    border-radius: 12px;
    height: 48px;
    padding-left: 16px;
    text-align: left;
    font-size: 15px;
    font-weight: 500;
}}
QPushButton#nav_button:hover {{
    background-color: {surface2};
    color: {teks};
}}
QPushButton#nav_button[active="true"] {{
    background-color: {aksen_bg};
    color: {aksen};
    font-weight: 600;
}}
QPushButton#nav_button[collapsed="true"] {{
    padding-left: 0px;
    padding-right: 0px;
    text-align: center;
}}

QPushButton#sidebar_logo_btn {{
    background-color: transparent;
    border: 2px solid transparent;
    border-radius: 12px;
    padding: 0px;
}}
QPushButton#sidebar_logo_btn:hover, QPushButton#sidebar_logo_btn:focus {{
    border: 2px solid {aksen};
}}

QPushButton#sidebar_toggle_btn {{
    background-color: transparent;
    color: {muted};
    border: none;
    border-radius: 10px;
    padding: 0px;
}}
QPushButton#sidebar_toggle_btn:hover {{
    background-color: {surface2};
    color: {teks};
}}
QPushButton#sidebar_toggle_btn:focus {{
    border: 1.5px solid {aksen};
}}

/* Action Buttons */
QPushButton#primary_button {{
    background-color: {aksen};
    color: {teks_di_aksen};
    border: none;
    border-radius: 14px;
    height: 56px;
    font-size: 15px;
    font-weight: 600;
    padding: 0 24px;
}}
QPushButton#primary_button:hover {{
    opacity: 0.9;
}}
QPushButton#primary_button:disabled {{
    background-color: {surface2};
    color: {muted};
}}

QPushButton#secondary_button {{
    background-color: {surface2};
    color: {teks};
    border: none;
    border-radius: 14px;
    height: 56px;
    font-size: 15px;
    font-weight: 600;
    padding: 0 24px;
}}
QPushButton#secondary_button:hover {{
    background-color: {seg};
}}
QPushButton#secondary_button:disabled {{
    background-color: {surface2};
    color: {muted};
}}

QPushButton#danger_button {{
    background-color: {danger_bg};
    color: {danger};
    border: none;
    border-radius: 14px;
    height: 56px;
    font-size: 15px;
    font-weight: 600;
    padding: 0 24px;
}}
QPushButton#danger_button:disabled {{
    background-color: {surface2};
    color: {muted};
}}

/* Status Pills */
QLabel#status_pill {{
    border: none;
    border-radius: 14px;
    padding: 4px 14px;
    font-size: 13px;
    font-weight: 600;
}}
QLabel#status_pill[status="ok"] {{
    background-color: {ok_bg};
    color: {ok};
}}
QLabel#status_pill[status="warn"] {{
    background-color: rgba(245, 185, 74, 0.13);
    color: {warn};
}}
QLabel#status_pill[status="danger"] {{
    background-color: {danger_bg};
    color: {danger};
}}
QLabel#status_pill[status="info"] {{
    background-color: {aksen_bg};
    color: {aksen};
}}
QLabel#status_pill[status="neutral"] {{
    background-color: {surface2};
    color: {muted};
}}

/* Section Label */
QLabel#section_label {{
    color: {muted};
    font-size: 12px;
    font-weight: 600;
    letter-spacing: 0.8px;
    text-transform: uppercase;
}}

/* Page Title */
QLabel#page_title {{
    color: {teks};
    font-size: 30px;
    font-weight: 600;
}}

/* Page Placeholder Subtitle */
QLabel#placeholder_text {{
    color: {muted};
    font-size: 16px;
}}

/* Batch Queue Elements */
QLabel#queue_muted {{
    color: {muted};
}}
QFrame#queue_row {{
    background-color: {surface2};
    border-radius: 14px;
}}
QPushButton#queue_icon_btn {{
    background-color: {surface};
    color: {teks};
    border: 1px solid transparent;
    border-radius: 8px;
    font-size: 13px;
    font-weight: 600;
}}
QPushButton#queue_icon_btn:hover {{
    background-color: {aksen_bg};
    color: {aksen};
}}
QPushButton#queue_icon_btn:pressed {{
    background-color: {aksen};
    color: {teks_di_aksen};
}}
QPushButton#queue_icon_btn:focus {{
    border: 1.5px solid {aksen};
}}
QPushButton#queue_icon_btn:disabled {{
    background-color: transparent;
    color: {muted};
}}

/* Form Controls: CheckBox, RadioButton, SpinBox */
QCheckBox, QRadioButton {{
    color: {teks};
    spacing: 8px;
    font-size: 13px;
    font-weight: 500;
    border: 1.5px solid transparent;
    border-radius: 8px;
    padding: 2px 4px;
    outline: none;
}}
QCheckBox:focus, QRadioButton:focus {{
    border: 1.5px solid {aksen};
}}
QCheckBox:disabled, QRadioButton:disabled {{
    color: {muted};
}}

QCheckBox::indicator {{
    width: 15px;
    height: 15px;
    border-radius: 5px;
    background-color: {surface2};
    border: 1.5px solid {muted};
}}
QCheckBox::indicator:hover {{
    background-color: {aksen_bg};
    border: 1.5px solid {aksen};
}}
QCheckBox::indicator:checked {{
    width: 8px;
    height: 8px;
    border-radius: 5px;
    background-color: {teks_di_aksen};
    border: 5px solid {aksen};
}}
QCheckBox::indicator:checked:hover {{
    width: 10px;
    height: 10px;
    border-radius: 5px;
    background-color: {teks_di_aksen};
    border: 4px solid {aksen};
}}
QCheckBox::indicator:disabled {{
    width: 15px;
    height: 15px;
    border-radius: 5px;
    background-color: {surface};
    border: 1.5px solid {muted_disabled};
}}
QCheckBox::indicator:checked:disabled {{
    width: 8px;
    height: 8px;
    border-radius: 5px;
    background-color: {surface2};
    border: 5px solid {muted_disabled};
}}

QRadioButton::indicator {{
    width: 15px;
    height: 15px;
    border-radius: 9px;
    background-color: {surface2};
    border: 1.5px solid {muted};
}}
QRadioButton::indicator:hover {{
    background-color: {aksen_bg};
    border: 1.5px solid {aksen};
}}
QRadioButton::indicator:checked {{
    width: 8px;
    height: 8px;
    border-radius: 9px;
    background-color: {teks_di_aksen};
    border: 5px solid {aksen};
}}
QRadioButton::indicator:checked:hover {{
    width: 10px;
    height: 10px;
    border-radius: 9px;
    background-color: {teks_di_aksen};
    border: 4px solid {aksen};
}}
QRadioButton::indicator:disabled {{
    width: 15px;
    height: 15px;
    border-radius: 9px;
    background-color: {surface};
    border: 1.5px solid {muted_disabled};
}}
QRadioButton::indicator:checked:disabled {{
    width: 8px;
    height: 8px;
    border-radius: 9px;
    background-color: {surface2};
    border: 5px solid {muted_disabled};
}}

QSpinBox {{
    background-color: {surface2};
    color: {teks};
    border-radius: 12px;
    padding: 4px 12px;
    font-size: 13px;
    font-weight: 500;
    border: 1px solid transparent;
}}
QSpinBox:focus {{
    border: 1.5px solid {aksen};
}}
QSpinBox:disabled {{
    color: {muted};
}}
QSpinBox::up-button, QSpinBox::down-button {{
    width: 0px;
    height: 0px;
    border: none;
    subcontrol-origin: border;
}}

/* Scrollbar Styling */
QScrollBar:vertical {{
    background-color: transparent;
    width: 8px;
    margin: 0;
}}
QScrollBar::handle:vertical {{
    background-color: {muted};
    border-radius: 4px;
    min-height: 24px;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
"""
    rendered = qss_template.format(
        bg=theme["bg"],
        sidebar=theme["sidebar"],
        surface=theme["surface"],
        surface2=theme["surface2"],
        seg=theme["seg"],
        teks=theme["teks"],
        muted=theme["muted"],
        aksen=theme["aksen"],
        teks_di_aksen=theme["teks-di-aksen"],
        aksen_bg=theme["aksen-bg"],
        ok=theme["ok"],
        ok_bg=theme["ok-bg"],
        warn=theme["warn"],
        danger=theme["danger"],
        danger_bg=theme["danger-bg"],
        muted_disabled=muted_disabled,
        sidebar_border=sidebar_border,
        card_border=card_border,
    )
    return rendered
