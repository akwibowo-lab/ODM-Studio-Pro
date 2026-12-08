"""
Pengujian offscreen PySide6 untuk Halaman Proyek (Tahap C),
pembuatan proyek baru (YYMM-DD_Nama), filter status, kalender bulanan,
navigasi lintas halaman, dan konverter KMZ standar Google Earth.
"""

import os
import zipfile
from datetime import date
import pytest
from PySide6.QtCore import QByteArray, QBuffer, QIODevice, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from projects import (
    create_project_folder,
    format_folder_name,
    get_project_status,
    parse_project_date_str,
    convert_superoverlay_kmz_to_google_earth,
    find_kmz_file,
)
from ui.pages.projects_page import ProjectsPage
from ui.main_window import MainWindow


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_format_folder_name_and_date_parsing(tmp_path):
    d = date(2026, 11, 10)
    assert format_folder_name(d, "KebunTeh_Petak2") == "2611-10_KebunTeh_Petak2"
    assert format_folder_name(d, "") == "2611-10_(Nama_Proyek)"
    # Sanitasi karakter ilegal path
    assert format_folder_name(d, "Blok:A/B*C") == "2611-10_Blok_A_B_C"

    assert parse_project_date_str(str(tmp_path), "2611-06_KebunTeh_Petak1") == "6 Nov 2026"
    assert parse_project_date_str(str(tmp_path), "2610-24_KebunKopi") == "24 Okt 2026"


def test_create_project_folder_and_status(tmp_path):
    ws = str(tmp_path)
    full_path = create_project_folder(ws, "2611-10_ProyekBaru")
    assert os.path.isdir(full_path)
    assert os.path.isdir(os.path.join(full_path, "images"))

    # Duplikat harus melempar FileExistsError
    with pytest.raises(FileExistsError):
        create_project_folder(ws, "2611-10_ProyekBaru")

    # Status awal: Belum diproses
    assert get_project_status(ws, "2611-10_ProyekBaru") == "Belum diproses"

    # Jika ada opensfm tanpa orthophoto -> Gagal
    os.makedirs(os.path.join(full_path, "opensfm"))
    assert get_project_status(ws, "2611-10_ProyekBaru") == "Gagal"

    # Jika ada odm_orthophoto.tif -> Selesai
    ortho_dir = os.path.join(full_path, "odm_orthophoto")
    os.makedirs(ortho_dir)
    with open(os.path.join(ortho_dir, "odm_orthophoto.tif"), "wb") as f:
        f.write(b"fake tif")
    assert get_project_status(ws, "2611-10_ProyekBaru") == "Selesai"


def test_convert_superoverlay_kmz_to_google_earth(qapp, tmp_path):
    proj_dir = tmp_path / "2611-06_UjiKMZ"
    ortho_dir = proj_dir / "odm_orthophoto"
    ortho_dir.mkdir(parents=True)
    raw_kmz = ortho_dir / "odm_orthophoto.kmz"

    # Buat tile PNG 16x16 px di memori
    img = QImage(16, 16, QImage.Format_ARGB32)
    img.fill(QColor(40, 120, 200, 255))
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    png_bytes = bytes(ba)

    kml_0 = """<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2">
  <Document>
    <Region>
      <LatLonAltBox>
        <north>1.060520</north>
        <south>1.056030</south>
        <east>104.234180</east>
        <west>104.229470</west>
      </LatLonAltBox>
    </Region>
  </Document>
</kml>"""

    with zipfile.ZipFile(raw_kmz, "w") as z:
        z.writestr("0/0/0.kml", kml_0)
        z.writestr("0/0/0.png", png_bytes)

    created = convert_superoverlay_kmz_to_google_earth(str(raw_kmz), "2611-06_UjiKMZ")
    assert len(created) == 2

    ge_kmz = ortho_dir / "odm_orthophoto_google_earth.kmz"
    assert ge_kmz.is_file()

    # Pastikan doc.kml di dalam KMZ baru bebas dari NetworkLink dan Region
    with zipfile.ZipFile(ge_kmz, "r") as z:
        names = z.namelist()
        assert "doc.kml" in names
        assert "orthophoto.png" in names
        doc_txt = z.read("doc.kml").decode("utf-8")
        assert "<GroundOverlay>" in doc_txt
        assert "<LatLonBox>" in doc_txt
        assert "NetworkLink" not in doc_txt
        assert "Region" not in doc_txt

    # find_kmz_file harus memprioritaskan odm_orthophoto_google_earth.kmz
    found = find_kmz_file(str(tmp_path), "2611-06_UjiKMZ")
    assert found.endswith("odm_orthophoto_google_earth.kmz")


def test_projects_page_filtering_and_creation(qapp, tmp_path):
    # Siapkan 2 proyek: 1 selesai, 1 belum diproses, dan 1 folder sistem (_arsip_v1)
    p_done = tmp_path / "2611-06_SelesaiProj" / "odm_orthophoto"
    p_done.mkdir(parents=True)
    (p_done / "odm_orthophoto.tif").write_text("done")

    p_pend = tmp_path / "2611-05_BelumProj" / "images"
    p_pend.mkdir(parents=True)
    (p_pend / "foto1.jpg").write_text("jpg")

    (tmp_path / "_arsip_v1").mkdir()

    page = ProjectsPage(is_demo_mode=False)
    page.workspace_dir = str(tmp_path)
    page.refresh_project_list()

    # Hanya 2 proyek yang tampil (_arsip_v1 disaring)
    assert len(page.project_rows) == 2

    # Filter Selesai (index 1)
    page._on_filter_changed(1, "Selesai")
    assert len(page.project_rows) == 1
    assert page.project_rows[0].project_name == "2611-06_SelesaiProj"

    # Filter Belum (index 2)
    page._on_filter_changed(2, "Belum")
    assert len(page.project_rows) == 1
    assert page.project_rows[0].project_name == "2611-05_BelumProj"

    # Kembali ke Semua (index 0)
    page._on_filter_changed(0, "Semua")
    assert len(page.project_rows) == 2

    # Uji live preview & buat proyek baru
    page.calendar.set_selected_date(date(2026, 11, 11))
    page.entry_name.setText("KebunTeh_Petak2")
    assert page.lbl_folder_preview.text() == "2611-11_KebunTeh_Petak2"

    created_path = page.create_project(open_explorer=False)
    assert created_path is not None
    assert os.path.isdir(os.path.join(created_path, "images"))
    assert len(page.project_rows) == 3


def test_open_in_process_navigation(qapp, tmp_path):
    from unittest.mock import patch

    (tmp_path / "2611-06_TargetProyek" / "images").mkdir(parents=True)

    with (
        patch("config.save_config"),
        patch("config.load_config", return_value={"first_run_done": True}),
        patch("ui.main_window.should_show_first_run_wizard", return_value=False),
        patch.object(MainWindow, "check_docker_async"),
        patch("ui.pages.process_page.ProcessPage.run_system_checks_async"),
        patch("ui.pages.settings_page.SettingsPage.run_diagnostics_async"),
    ):
        win = MainWindow(is_demo_mode=False)
        win.page_projects.set_workspace(str(tmp_path))
        win.page_projects.select_project("2611-06_TargetProyek")

        # Klik Buka di Proses ODM
        win.page_projects.open_selected_in_process()

        # MainWindow harus berpindah ke halaman Proses (index 1) dan memilih proyek tersebut
        assert win.stack.currentIndex() == 1
        assert win.page_process.combo_project.currentData() == "2611-06_TargetProyek"
        win.close()


def test_projects_page_action_buttons_not_clipped_and_generic_placeholder(qapp, tmp_path):
    """Tombol bawah ProjectsPage tidak terpotong di 1280x800 dan placeholder bersifat generik."""
    from unittest.mock import patch

    (tmp_path / "2612-06_SurveiA" / "images").mkdir(parents=True)

    with (
        patch("config.save_config"),
        patch("config.load_config", return_value={"first_run_done": True}),
        patch("ui.main_window.should_show_first_run_wizard", return_value=False),
        patch.object(MainWindow, "check_docker_async"),
        patch("ui.pages.process_page.ProcessPage.run_system_checks_async"),
        patch("ui.pages.settings_page.SettingsPage.run_diagnostics_async"),
    ):
        win = MainWindow(is_demo_mode=False)
        win.resize(1280, 800)
        win.page_projects.set_workspace(str(tmp_path))
        win.show()
        qapp.processEvents()

        page = win.page_projects
        assert "KebunTeh" not in page.entry_name.placeholderText()
        assert "Petak1" not in page.entry_name.placeholderText()

        for btn in (page.btn_open_in_process, page.btn_add_queue, page.btn_open_folder):
            text_w = btn.fontMetrics().horizontalAdvance(btn.text())
            # QSS button memakai padding horizontal 24px kiri + 24px kanan = 48px
            assert btn.width() >= text_w + 48, (
                f"Tombol '{btn.text()}' terpotong: width={btn.width()} < text+pad={text_w + 48}"
            )

        win.close()


def test_projects_page_refresh_button_and_running_status(qapp, tmp_path):
    """Tombol Muat ulang mendeteksi folder baru dan proyek aktif berstatus 'Berjalan', bukan 'Gagal'."""
    from unittest.mock import patch

    proj = tmp_path / "2612-06_TestRun"
    (proj / "images").mkdir(parents=True)
    # Artefak opensfm tanpa orthophoto biasanya memicu status 'Gagal' di disk
    (proj / "opensfm").mkdir()

    with (
        patch("config.save_config"),
        patch("config.load_config", return_value={"first_run_done": True}),
        patch("ui.main_window.should_show_first_run_wizard", return_value=False),
        patch.object(MainWindow, "check_docker_async"),
        patch("ui.pages.process_page.ProcessPage.run_system_checks_async"),
        patch("ui.pages.settings_page.SettingsPage.run_diagnostics_async"),
    ):
        win = MainWindow(is_demo_mode=False)
        win.page_projects.set_workspace(str(tmp_path))

        # Saat belum berjalan -> status disk adalah Gagal
        assert win.page_projects.project_rows[0].status_text == "Gagal"

        # Simulasikan proyek ini sedang berjalan di ProcessPage
        win.page_process._active_project_name = "2612-06_TestRun"
        win.page_process.current_state = "running"
        win.switch_page(0)
        assert win.page_projects.project_rows[0].status_text == "Berjalan"

        # Tambah folder baru di disk lalu klik tombol Muat ulang
        (tmp_path / "2612-07_BaruDariExplorer" / "images").mkdir(parents=True)
        win.page_process.current_state = "ready"
        win.page_projects.btn_refresh.click()

        names = [r.project_name for r in win.page_projects.project_rows]
        assert "2612-07_BaruDariExplorer" in names
        combo_items = [
            win.page_process.combo_project.itemData(i)
            for i in range(win.page_process.combo_project.count())
        ]
        assert "2612-07_BaruDariExplorer" in combo_items

        # Pastikan closeEvent menghentikan docker_timer dengan bersih
        win.close()
        assert not win.docker_timer.isActive()


