"""Tes validasi foto sebelum proses ODM. Foto dibuat sintetis (header JPEG/EXIF minimal)."""

import os
import struct
from unittest.mock import patch

import pytest

import photo_validator
from photo_validator import read_photo_info, validate_project_photos


def _tiff_with_gps(with_gps: bool) -> bytes:
    """TIFF little-endian: IFD0 berisi pointer GPS IFD dengan lintang dan bujur."""
    entries = []
    if with_gps:
        entries.append((0x8825, 4, 1, 26))  # GPS IFD di offset 26
    ifd0 = struct.pack("<H", len(entries))
    for tag, typ, n, val in entries:
        ifd0 += struct.pack("<HHII", tag, typ, n, val)
    ifd0 += struct.pack("<I", 0)
    data = b"II" + struct.pack("<HI", 42, 8) + ifd0
    if with_gps:
        data = data.ljust(26, b"\x00")
        gps = struct.pack("<H", 2)
        gps += struct.pack("<HHII", 0x0002, 5, 3, 0)  # GPSLatitude
        gps += struct.pack("<HHII", 0x0004, 5, 3, 0)  # GPSLongitude
        gps += struct.pack("<I", 0)
        data += gps
    return data


def make_jpeg(width: int = 4000, height: int = 3000, gps: bool = True, salt: bytes = b"") -> bytes:
    exif = b"Exif\x00\x00" + _tiff_with_gps(gps)
    app1 = b"\xff\xe1" + struct.pack(">H", len(exif) + 2) + exif
    sof_body = struct.pack(">BHHB", 8, height, width, 3) + b"\x01\x11\x00\x02\x11\x00\x03\x11\x00"
    sof = b"\xff\xc0" + struct.pack(">H", len(sof_body) + 2) + sof_body
    return b"\xff\xd8" + app1 + sof + b"\xff\xda\x00\x02" + salt + b"\x00" * 64 + b"\xff\xd9"


def write_photos(folder, count, **kw):
    folder.mkdir(parents=True, exist_ok=True)
    for i in range(count):
        (folder / f"DJI_{i:04d}.JPG").write_bytes(make_jpeg(salt=str(i).encode(), **kw))


def test_read_photo_info_jpeg_with_gps(tmp_path):
    p = tmp_path / "a.jpg"
    p.write_bytes(make_jpeg(5472, 3648, gps=True))
    info = read_photo_info(str(p))
    assert info.readable and info.has_gps
    assert (info.width, info.height) == (5472, 3648)


def test_read_photo_info_jpeg_without_gps(tmp_path):
    p = tmp_path / "b.jpg"
    p.write_bytes(make_jpeg(gps=False))
    info = read_photo_info(str(p))
    assert info.readable and not info.has_gps


def test_read_photo_info_corrupt(tmp_path):
    p = tmp_path / "c.jpg"
    p.write_bytes(b"bukan jpeg")
    assert read_photo_info(str(p)).readable is False


def test_clean_dataset_has_no_issues(tmp_path):
    write_photos(tmp_path / "P" / "images", 25)
    report = validate_project_photos(str(tmp_path / "P"))
    assert report.photo_count == 25 and report.with_gps == 25
    assert report.is_clean


def test_empty_and_too_few_are_errors(tmp_path):
    (tmp_path / "P" / "images").mkdir(parents=True)
    assert validate_project_photos(str(tmp_path / "P")).has_errors

    write_photos(tmp_path / "Q" / "images", 3)
    report = validate_project_photos(str(tmp_path / "Q"))
    assert report.has_errors
    assert "minimal 5" in report.issues[0].message


def test_warnings_for_gps_resolution_duplicates_corrupt(tmp_path):
    images = tmp_path / "P" / "images"
    write_photos(images, 22)
    (images / "NO_GPS.JPG").write_bytes(make_jpeg(gps=False, salt=b"x"))
    (images / "SMALL.JPG").write_bytes(make_jpeg(1920, 1080, salt=b"y"))
    (images / "COPY.JPG").write_bytes((images / "DJI_0001.JPG").read_bytes())
    (images / "BROKEN.JPG").write_bytes(b"rusak")

    report = validate_project_photos(str(tmp_path / "P"))
    assert not report.has_errors
    text = " | ".join(i.message for i in report.issues)
    assert "1 foto tanpa koordinat GPS: NO_GPS.JPG" in text
    assert "Resolusi foto berbeda-beda" in text and "1920x1080 (1 foto)" in text
    assert "kemungkinan duplikat" in text and "DJI_0001.JPG" in text
    assert "BROKEN.JPG" in text


def test_no_gps_at_all_warns_about_georeference(tmp_path):
    write_photos(tmp_path / "P" / "images", 20, gps=False)
    report = validate_project_photos(str(tmp_path / "P"))
    assert any("bergeoreferensi" in i.message for i in report.issues)


# Integrasi dengan halaman Proses
@pytest.fixture(scope="module")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _page_with_project(tmp_path, count, **kw):
    from ui.pages.process_page import ProcessPage

    write_photos(tmp_path / "P1" / "images", count, **kw)
    page = ProcessPage(is_demo_mode=True)
    page.is_demo_mode = False
    page.workspace_dir = str(tmp_path)
    page.combo_project.clear()
    page.combo_project.addItem("P1", userData="P1")
    return page


def _wait(qapp, cond):
    import time
    for _ in range(250):
        qapp.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_request_start_clean_dataset_starts(qapp, tmp_path):
    page = _page_with_project(tmp_path, 25)
    with patch.object(page, "start_processing") as mock_start:
        page.request_start()
        assert _wait(qapp, lambda: mock_start.called)
    assert page.btn_start.text() == "Jalankan ODM"


def test_request_start_blocks_on_errors(qapp, tmp_path):
    page = _page_with_project(tmp_path, 2)
    with patch.object(page, "start_processing") as mock_start, \
         patch("ui.pages.process_page.QMessageBox.warning") as mock_warn:
        page.request_start()
        assert _wait(qapp, lambda: mock_warn.called)
    assert not mock_start.called


def test_request_start_asks_on_warnings(qapp, tmp_path):
    from PySide6.QtWidgets import QMessageBox

    page = _page_with_project(tmp_path, 25, gps=False)
    with patch.object(page, "start_processing") as mock_start, \
         patch("ui.pages.process_page.QMessageBox.question", return_value=QMessageBox.No) as mock_q:
        page.request_start()
        assert _wait(qapp, lambda: mock_q.called)
    assert not mock_start.called
    assert "Tetap jalankan ODM?" in mock_q.call_args[0][2]
