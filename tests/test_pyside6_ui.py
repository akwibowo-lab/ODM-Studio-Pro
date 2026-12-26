"""
Pengujian offscreen untuk UI PySide6 ODM Studio Pro.
Sesuai aturan AGENTS.md, pengujian UI Qt dijalankan dengan offscreen platform.
"""

import os
import re
import pytest
from PySide6.QtWidgets import QApplication

# Pastikan platform offscreen aktif untuk pengujian headless
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from ui.theme import (
    THEME_DARK,
    THEME_LIGHT,
    THEMES,
    build_qss,
    calculate_contrast_ratio,
)
import config


@pytest.fixture(scope="session")
def qapp():
    """Memastikan QApplication tersedia untuk tes Qt."""
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_theme_tokens_identical_keys():
    """Memastikan kunci token tema gelap dan terang 100% identik."""
    assert set(THEME_DARK.keys()) == set(THEME_LIGHT.keys())


def test_theme_contrast_ratios():
    """
    Memastikan kontras warna >= 4.5:1 untuk:
    - teks vs surface
    - teks vs surface2
    - muted vs surface
    - muted vs surface2
    - teks-di-aksen vs aksen
    di kedua tema (gelap dan terang).
    """
    pairs_to_check = [
        ("teks", "surface"),
        ("teks", "surface2"),
        ("muted", "surface"),
        ("muted", "surface2"),
        ("teks-di-aksen", "aksen"),
    ]

    failed_pairs = []

    for theme_name, theme in THEMES.items():
        for foreground_key, background_key in pairs_to_check:
            fg_color = theme[foreground_key]
            bg_color = theme[background_key]
            ratio = calculate_contrast_ratio(fg_color, bg_color)
            if ratio < 4.5:
                failed_pairs.append(
                    f"[{theme_name}] {foreground_key} ({fg_color}) vs "
                    f"{background_key} ({bg_color}): ratio {ratio:.2f} < 4.5"
                )

    assert not failed_pairs, f"Pasangan kontras gagal: {', '.join(failed_pairs)}"


def test_build_qss_no_remaining_placeholders():
    """Memastikan build_qss menghasilkan QSS tanpa placeholder yang belum terisi."""
    token_keys = list(THEME_DARK.keys()) + ["sidebar_border", "card_border"]

    for theme_name, theme in THEMES.items():
        qss = build_qss(theme)
        assert len(qss) > 200, f"QSS terlalu pendek untuk tema {theme_name}"

        # Cek apakah ada placeholder format yang tersisa misal {teks}, {bg}, dll
        for key in token_keys:
            placeholder = f"{{{key}}}"
            assert placeholder not in qss, (
                f"Placeholder {placeholder} masih tersisa di QSS tema {theme_name}"
            )

        # Cek bahwa tidak ada sintaks Python format string tunggal yang tersisa
        pattern = re.compile(r"\{[a-zA-Z_][a-zA-Z0-9_]*\}")
        matches = pattern.findall(qss)
        assert not matches, (
            f"Ditemukan placeholder format belum terselesaikan di {theme_name}: {matches}"
        )


def test_config_theme_getter_setter(tmp_path, monkeypatch):
    """Memastikan config.get_theme dan config.set_theme berfungsi tanpa error."""
    test_cfg_file = str(tmp_path / "config.json")
    monkeypatch.setattr(config, "CONFIG_FILE", test_cfg_file)

    # Awalnya belum ada file, fallback ke default (dark atau light)
    initial_theme = config.get_theme()
    assert initial_theme in ("dark", "light")

    # Set ke light
    config.set_theme("light")
    assert config.get_theme() == "light"

    # Set ke dark
    config.set_theme("dark")
    assert config.get_theme() == "dark"

    # Nilai invalid harus ValueError
    with pytest.raises(ValueError):
        config.set_theme("neon")


def test_main_window_instantiation_and_navigation(qapp, tmp_path, monkeypatch):
    """Memastikan MainWindow dapat dibuat, berpindah halaman, dan berganti tema."""
    test_cfg_file = str(tmp_path / "config.json")
    monkeypatch.setattr(config, "CONFIG_FILE", test_cfg_file)

    from ui.main_window import (
        MainWindow,
        PAGE_ANALYSIS,
        PAGE_COLAB,
        PAGE_CREDITS,
        PAGE_PROCESS,
        PAGE_PROJECTS,
        PAGE_SETTINGS,
        PAGE_WEBODM,
    )

    window = MainWindow()
    window.show()

    # Periksa ukuran jendela awal
    assert window.width() >= 1100
    assert window.height() >= 720

    # Navigasi seluruh halaman sesuai konstanta bernama
    expected_pages = [
        (PAGE_PROJECTS, window.page_projects),
        (PAGE_PROCESS, window.page_process),
        (PAGE_ANALYSIS, window.page_analysis),
        (PAGE_WEBODM, window.page_webodm),
        (PAGE_SETTINGS, window.page_settings),
        (PAGE_COLAB, window.page_colab),
        (PAGE_CREDITS, window.page_credits),
    ]
    assert window.stack.count() == len(expected_pages)
    assert len(window.nav_buttons) == len(expected_pages)

    for page_idx, expected_widget in expected_pages:
        window.switch_page(page_idx)
        assert window.stack.currentIndex() == page_idx
        assert window.stack.currentWidget() is expected_widget
        assert window.nav_buttons[page_idx].property("active") == "true"
        for other_idx, other_btn in enumerate(window.nav_buttons):
            if other_idx != page_idx:
                assert other_btn.property("active") == "false"

    # Pengujian pergantian tema
    window.on_theme_toggled(False)  # Light
    assert window.current_theme == "light"
    assert config.get_theme() == "light"

    window.on_theme_toggled(True)   # Dark
    assert window.current_theme == "dark"
    assert config.get_theme() == "dark"

    # Verifikasi logo sidebar & ikon jendela terpasang
    assert not window.windowIcon().isNull()
    assert not window.logo_label.pixmap().isNull()
    assert window.logo_label.width() == 38
    assert window.logo_label.height() == 38

    window.close()


def test_sidebar_collapse_rail_preserves_navigation_and_theme(qapp, tmp_path, monkeypatch):
    """Logo jadi trigger collapse sidebar, badge kompak tampilkan GPU/CPU, dan navigasi tetap jalan."""
    test_cfg_file = str(tmp_path / "config.json")
    monkeypatch.setattr(config, "CONFIG_FILE", test_cfg_file)

    from ui.main_window import MainWindow

    window = MainWindow(is_demo_mode=True)
    window.show()
    qapp.processEvents()

    assert window.btn_logo_toggle.toolTip() == "Klik untuk sembunyikan sidebar"
    assert window.logo_label.isVisible() is True

    # Klik logo untuk menciutkan sidebar -> logo tetap tampil & tooltip berubah
    window.btn_logo_toggle.click()
    qapp.processEvents()
    assert window.sidebar_collapsed is True
    assert window.logo_label.isVisible() is True
    assert window.btn_logo_toggle.toolTip() == "Klik untuk tampilkan sidebar"
    assert window.btn_theme_compact.isVisible() is True
    assert window.theme_bar.isVisible() is False
    assert window.docker_compact_widget.isVisible() is True
    assert window.docker_expanded_widget.isVisible() is False
    assert window.docker_compact_mode.text() in ("GPU", "CPU")

    # Mode Paksa CPU mengubah badge kompak ke CPU
    config.set_force_cpu(True)
    window._on_docker_status_ready(
        {"docker": {"running": True, "installed": True}, "gpu": {"has_nvidia": True}}
    )
    assert window.docker_compact_mode.text() == "CPU"

    for btn in window.nav_buttons:
        assert btn.text() == ""
        assert btn.property("collapsed") == "true"
        assert len(btn.toolTip()) > 0
        assert len(btn.accessibleName()) > 0

    # Ganti tema dari tombol kompak saat sidebar ciut
    initial_theme = window.current_theme
    window.btn_theme_compact.click()
    qapp.processEvents()
    assert window.current_theme != initial_theme

    # Navigasi tetap berjalan saat ciut
    from ui.main_window import PAGE_ANALYSIS

    window.nav_buttons[PAGE_ANALYSIS].click()
    assert window.stack.currentIndex() == PAGE_ANALYSIS
    assert window.nav_buttons[PAGE_ANALYSIS].property("active") == "true"

    window.close()


def test_app_logo_and_assets(qapp):
    """Memastikan logo aplikasi (Opsi A) beserta aset SVG, PNG, dan ICO valid."""
    from ui.icons import (
        get_app_logo_icon,
        get_app_logo_pixmap,
        get_app_logo_svg,
        get_asset_path,
        load_app_icon,
    )

    svg = get_app_logo_svg("#5B9DFF", "#07101F")
    assert "<svg" in svg and "#5B9DFF" in svg and "#07101F" in svg

    pm = get_app_logo_pixmap("#2563EB", "#FFFFFF", size=38)
    assert not pm.isNull() and pm.width() == 38 and pm.height() == 38

    fallback_icon = get_app_logo_icon()
    assert not fallback_icon.isNull()
    assert len(fallback_icon.availableSizes()) >= 4

    app_icon = load_app_icon()
    assert not app_icon.isNull()
    assert len(app_icon.availableSizes()) >= 1

    import inspect
    import app_qt

    assert "_set_windows_app_id()" in inspect.getsource(app_qt.main)

    for ext in ("svg", "png", "ico"):
        path = get_asset_path(f"logo.{ext}")
        assert os.path.isfile(path) and os.path.getsize(path) > 0
        assert not os.path.exists(get_asset_path(f"logo_alt_ac.{ext}"))
