"""
Pustaka ikon SVG garis dengan stroke-width 1.8 px sesuai DESIGN.md.
Ikon diwarnai secara dinamis sesuai token tema tanpa emoji.
"""

import os
import sys

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

APP_LOGO_TEMPLATE = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40" fill="none">
    <rect x="1" y="1" width="38" height="38" rx="9.5" fill="{bg_color}"/>
    <polygon points="20,9.8 28.83,14.9 28.83,25.1 20,30.2 11.17,25.1 11.17,14.9" stroke="{fg_color}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>
    <circle cx="20" cy="20" r="3.4" stroke="{fg_color}" stroke-width="2.2"/>
</svg>"""

SVG_TEMPLATES = {
    "folder": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
        <path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"></path>
    </svg>""",

    "process": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
        <polygon points="5 3 19 12 5 21 5 3"></polygon>
    </svg>""",

    "analysis": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
        <path d="M3 16c2.5-3 5.5-4 9-3s6.5 0 9-3"></path>
        <path d="M3 11c2.5-3 5.5-4 9-3s6.5 0 9-3"></path>
        <path d="M3 21c2.5-3 5.5-4 9-3s6.5 0 9-3"></path>
    </svg>""",

    "webodm": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
        <circle cx="12" cy="12" r="10"></circle>
        <line x1="2" y1="12" x2="22" y2="12"></line>
        <path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"></path>
    </svg>""",

    "settings": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
        <circle cx="12" cy="12" r="3"></circle>
        <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1 0 2.83 2 2 0 0 1-2.83 0l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-2 2 2 2 0 0 1-2-2v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83 0 2 2 0 0 1 0-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1-2-2 2 2 0 0 1 2-2h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 0-2.83 2 2 0 0 1 2.83 0l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 2-2 2 2 0 0 1 2 2v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 0 2 2 0 0 1 0 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 2 2 2 2 0 0 1-2 2h-.09a1.65 1.65 0 0 0-1.51 1z"></path>
    </svg>""",

    "cloud": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
        <path d="M18 10h-1.26A8 8 0 1 0 9 20h9a5 5 0 0 0 0-10z"></path>
    </svg>""",

    "credits": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
        <circle cx="12" cy="12" r="10"></circle>
        <line x1="12" y1="16" x2="12" y2="12"></line>
        <line x1="12" y1="8" x2="12.01" y2="8"></line>
    </svg>""",

    "sun": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
        <circle cx="12" cy="12" r="5"></circle>
        <line x1="12" y1="1" x2="12" y2="3"></line>
        <line x1="12" y1="21" x2="12" y2="23"></line>
        <line x1="4.22" y1="4.22" x2="5.64" y2="5.64"></line>
        <line x1="18.36" y1="18.36" x2="19.78" y2="19.78"></line>
        <line x1="1" y1="12" x2="3" y2="12"></line>
        <line x1="21" y1="12" x2="23" y2="12"></line>
        <line x1="4.22" y1="19.78" x2="5.64" y2="18.36"></line>
        <line x1="18.36" y1="5.64" x2="19.78" y2="4.22"></line>
    </svg>""",

    "moon": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
        <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"></path>
    </svg>""",

    "docker": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
        <rect x="2" y="8" width="4" height="4"></rect>
        <rect x="7" y="8" width="4" height="4"></rect>
        <rect x="12" y="8" width="4" height="4"></rect>
        <rect x="7" y="3" width="4" height="4"></rect>
        <rect x="12" y="3" width="4" height="4"></rect>
        <path d="M2 13c1 3 4 6 10 6 7 0 10-4 10-6"></path>
    </svg>""",

    "check": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
        <polyline points="20 6 9 17 4 12"></polyline>
    </svg>""",

    "cross": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
        <line x1="18" y1="6" x2="6" y2="18"></line>
        <line x1="6" y1="6" x2="18" y2="18"></line>
    </svg>""",

    "dot": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="{color}" stroke="none">
        <circle cx="12" cy="12" r="6"></circle>
    </svg>""",

    "panel_left_close": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
        <rect x="3" y="3" width="18" height="18" rx="3"></rect>
        <line x1="9" y1="3" x2="9" y2="21"></line>
        <polyline points="15 9 12 12 15 15"></polyline>
    </svg>""",

    "panel_left_open": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
        <rect x="3" y="3" width="18" height="18" rx="3"></rect>
        <line x1="9" y1="3" x2="9" y2="21"></line>
        <polyline points="13 9 16 12 13 15"></polyline>
    </svg>""",
}


def _render_svg_to_pixmap(svg_content: str, size: int) -> QPixmap:
    """Merender string SVG menjadi QPixmap transparan berukuran persegi."""
    byte_array = QByteArray(svg_content.encode("utf-8"))
    renderer = QSvgRenderer(byte_array)

    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)

    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    return pixmap


def get_svg_icon(name: str, color: str, size: int = 20) -> QIcon:
    """Merender SVG template dengan warna tertentu menjadi QIcon."""
    pixmap = get_svg_pixmap(name, color, size)
    if pixmap.isNull():
        return QIcon()
    return QIcon(pixmap)


def get_svg_pixmap(name: str, color: str, size: int = 20) -> QPixmap:
    """Merender SVG template dengan warna tertentu menjadi QPixmap."""
    template = SVG_TEMPLATES.get(name)
    if not template:
        return QPixmap()
    return _render_svg_to_pixmap(template.format(color=color), size)


def get_app_logo_svg(bg_color: str, fg_color: str) -> str:
    """Mengembalikan string SVG logo aplikasi dengan pasangan warna tema."""
    return APP_LOGO_TEMPLATE.format(bg_color=bg_color, fg_color=fg_color)


def get_app_logo_pixmap(bg_color: str, fg_color: str, size: int = 36) -> QPixmap:
    """Merender logo aplikasi menjadi QPixmap berukuran persegi."""
    return _render_svg_to_pixmap(get_app_logo_svg(bg_color, fg_color), size)


def get_app_logo_icon(
    bg_color: str = "#2563EB",
    fg_color: str = "#FFFFFF",
    size: int = 64,
) -> QIcon:
    """Merender logo aplikasi menjadi QIcon multi-ukuran agar tajam di title bar & taskbar."""
    icon = QIcon()
    sizes = sorted({16, 24, 32, 48, 64, 128, size})
    for s in sizes:
        icon.addPixmap(get_app_logo_pixmap(bg_color, fg_color, s))
    return icon


def get_asset_path(filename: str) -> str:
    """Mengembalikan jalur absolut berkas di folder assets/ (mendukung PyInstaller)."""
    base_dir = getattr(
        sys,
        "_MEIPASS",
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    )
    return os.path.join(base_dir, "assets", filename)


def load_app_icon() -> QIcon:
    """Memuat QIcon aplikasi dari assets/logo.ico (cek availableSizes) atau fallback PNG/SVG."""
    ico_path = get_asset_path("logo.ico")
    if os.path.isfile(ico_path):
        icon = QIcon(ico_path)
        if not icon.isNull() and icon.availableSizes():
            return icon
    png_path = get_asset_path("logo.png")
    if os.path.isfile(png_path):
        icon = QIcon(png_path)
        if not icon.isNull() and icon.availableSizes():
            return icon
    return get_app_logo_icon()
