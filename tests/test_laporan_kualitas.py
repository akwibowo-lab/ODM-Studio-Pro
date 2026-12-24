"""
Pengujian unit untuk modul laporan_kualitas.py di sisi host.
Berjalan tanpa PySide6, Docker, GDAL, pyproj, atau numpy.
"""

import ast
import json
import os

import pytest

import laporan_kualitas

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _tulis_stats(workspace, proj_name: str, isi: str) -> None:
    """Menulis berkas odm_report/stats.json di dalam folder proyek uji."""
    folder = workspace / proj_name / "odm_report"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "stats.json").write_text(isi, encoding="utf-8")


def _tulis_bounds(workspace, proj_name: str, isi: str) -> None:
    """Menulis berkas odm_georeferencing/odm_georeferenced_model.bounds.geojson."""
    folder = workspace / proj_name / "odm_georeferencing"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "odm_georeferenced_model.bounds.geojson").write_text(
        isi, encoding="utf-8"
    )


def _buat_kotak_utm(x0: float, y0: float, lebar: float, tinggi: float) -> list[list[float]]:
    """Membuat cincin poligon persegi panjang tertutup dalam koordinat proyeksi meter."""
    return [
        [x0, y0],
        [x0 + lebar, y0],
        [x0 + lebar, y0 + tinggi],
        [x0, y0 + tinggi],
        [x0, y0],
    ]


def test_laporan_kualitas_no_gui_or_geo_dependencies():
    """laporan_kualitas.py tidak boleh mengimpor PySide6, ui, osgeo, pyproj, atau numpy."""
    jalur = os.path.join(REPO_ROOT, "laporan_kualitas.py")
    with open(jalur, "r", encoding="utf-8") as f:
        tree = ast.parse(f.read(), filename="laporan_kualitas.py")

    terimpor = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                terimpor.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            terimpor.add(node.module.split(".")[0])

    for terlarang in ("PySide6", "ui", "osgeo", "pyproj", "numpy"):
        assert terlarang not in terimpor

    # Pastikan projects.py yang diimpor juga tidak mengimpor PySide6 di tingkat modul
    jalur_projects = os.path.join(REPO_ROOT, "projects.py")
    with open(jalur_projects, "r", encoding="utf-8") as f:
        tree_proj = ast.parse(f.read(), filename="projects.py")

    impor_tingkat_modul = set()
    for node in tree_proj.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                impor_tingkat_modul.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            impor_tingkat_modul.add(node.module.split(".")[0])

    assert "PySide6" not in impor_tingkat_modul


def test_baca_ringkasan_lengkap_abaikan_processing_statistics_area(tmp_path):
    """
    baca_ringkasan() mengekstrak metrik dari stats.json dan menghitung luas_m2
    dari bounds.geojson tanpa pernah memakai processing_statistics.area.
    """
    stats = {
        "processing_statistics": {
            "area": 26.79,
            "date": "06/11/2026 at 07:06:59",
        },
        "reconstruction_statistics": {
            "initial_shots_count": 20,
            "reconstructed_shots_count": 18,
            "reprojection_error_pixels": 0.42,
            "has_gcp": True,
        },
        "odm_processing_statistics": {
            "average_gsd": 2.35,
        },
        "gps_errors": {
            "average_error": 1.15,
        },
        "gcp_errors": {
            "average_error": 0.025,
        },
    }
    bounds = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [_buat_kotak_utm(786000.0, 9234000.0, 190.0, 220.0)],
                },
            }
        ],
    }
    _tulis_stats(tmp_path, "Proyek_Lengkap", json.dumps(stats))
    _tulis_bounds(tmp_path, "Proyek_Lengkap", json.dumps(bounds))

    hasil = laporan_kualitas.baca_ringkasan(str(tmp_path), "Proyek_Lengkap")
    assert hasil == {
        "gsd_cm": 2.35,
        "luas_m2": pytest.approx(41800.0),
        "foto_terpakai": 18,
        "foto_total": 20,
        "galat_reproyeksi_px": 0.42,
        "galat_gps_m": 1.15,
        "galat_gcp_m": 0.025,
        "ada_gcp": True,
        "tanggal": "06/11/2026 at 07:06:59",
    }


def test_baca_ringkasan_parsial_dan_tanpa_bounds_tidak_pakai_area_stats(tmp_path):
    """Tanpa bounds.geojson, luas_m2 bernilai None meski processing_statistics.area ada."""
    stats = {
        "processing_statistics": {"area": 4500.0},
        "reconstruction_statistics": {
            "initial_shots_count": 15,
            "reconstructed_shots_count": 15,
            "has_gcp": False,
        },
        "odm_processing_statistics": {"average_gsd": 1.8},
    }
    _tulis_stats(tmp_path, "Proyek_Parsial", json.dumps(stats))

    hasil = laporan_kualitas.baca_ringkasan(str(tmp_path), "Proyek_Parsial")
    assert hasil["gsd_cm"] == 1.8
    assert hasil["luas_m2"] is None
    assert hasil["foto_terpakai"] == 15
    assert hasil["foto_total"] == 15
    assert hasil["ada_gcp"] is False
    assert hasil["galat_reproyeksi_px"] is None
    assert hasil["galat_gps_m"] is None
    assert hasil["galat_gcp_m"] is None
    assert hasil["tanggal"] is None


def test_baca_ringkasan_bounds_polygon_lubang_dan_multipolygon(tmp_path):
    """Menghitung luas Polygon berlubang serta MultiPolygon dalam koordinat proyeksi meter."""
    # Poligon 1: 200 x 200 m (40000) dikurangi lubang 50 x 40 m (2000) = 38000 m²
    poly_berlubang = {
        "type": "Feature",
        "properties": {},
        "geometry": {
            "type": "Polygon",
            "coordinates": [
                _buat_kotak_utm(700000.0, 9200000.0, 200.0, 200.0),
                _buat_kotak_utm(700050.0, 9200050.0, 50.0, 40.0),
            ],
        },
    }
    # MultiPolygon: (100 x 100 - 10 x 20) + (50 x 80) = 9800 + 4000 = 13800 m²
    # Sertakan koordinat Z untuk memastikan 3D tetap diterima
    cincin_3d = [
        [p[0], p[1], 125.5] for p in _buat_kotak_utm(700500.0, 9200000.0, 50.0, 80.0)
    ]
    multi_poly = {
        "type": "Feature",
        "properties": {},
        "geometry": {
            "type": "MultiPolygon",
            "coordinates": [
                [
                    _buat_kotak_utm(700300.0, 9200000.0, 100.0, 100.0),
                    _buat_kotak_utm(700310.0, 9200010.0, 10.0, 20.0),
                ],
                [cincin_3d],
            ],
        },
    }
    # Fitur non-poligon dan geometry None diabaikan
    bounds = {
        "type": "FeatureCollection",
        "features": [
            poly_berlubang,
            multi_poly,
            {
                "type": "Feature",
                "properties": {},
                "geometry": {"type": "Point", "coordinates": [700000.0, 9200000.0]},
            },
            {"type": "Feature", "properties": {}, "geometry": None},
        ],
    }
    _tulis_bounds(tmp_path, "Proyek_Multi", json.dumps(bounds))

    hasil = laporan_kualitas.baca_ringkasan(str(tmp_path), "Proyek_Multi")
    assert hasil["luas_m2"] == pytest.approx(51800.0)
    assert hasil["gsd_cm"] is None


def test_baca_ringkasan_bounds_poligon_langsung(tmp_path):
    """GeoJSON berbentuk objek Polygon langsung tanpa FeatureCollection tetap terbaca."""
    bounds = {
        "type": "Polygon",
        "coordinates": [_buat_kotak_utm(500000.0, 9100000.0, 80.0, 50.0)],
    }
    _tulis_bounds(tmp_path, "Proyek_Langsung", json.dumps(bounds))

    hasil = laporan_kualitas.baca_ringkasan(str(tmp_path), "Proyek_Langsung")
    assert hasil["luas_m2"] == pytest.approx(4000.0)


@pytest.mark.parametrize(
    "geojson_lonlat",
    [
        # Koordinat geografis derajat di Indonesia
        {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [
                            [
                                [107.60, -6.91],
                                [107.61, -6.91],
                                [107.61, -6.90],
                                [107.60, -6.90],
                                [107.60, -6.91],
                            ]
                        ],
                    },
                }
            ],
        },
        # Tepat pada batas |x|<=180 dan |y|<=90
        {
            "type": "Polygon",
            "coordinates": [
                [[-180.0, -90.0], [180.0, -90.0], [180.0, 90.0], [-180.0, 90.0], [-180.0, -90.0]]
            ],
        },
        # Campuran satu fitur UTM dan satu fitur lon/lat -> ditolak (None)
        {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [_buat_kotak_utm(700000.0, 9200000.0, 100.0, 100.0)],
                    },
                },
                {
                    "type": "Feature",
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [
                            [
                                [107.60, -6.91],
                                [107.62, -6.91],
                                [107.62, -6.89],
                                [107.60, -6.89],
                                [107.60, -6.91],
                            ]
                        ],
                    },
                },
            ],
        },
    ],
)
def test_baca_ringkasan_bounds_lonlat_ditolak(tmp_path, geojson_lonlat):
    """Koordinat yang tampak seperti lon/lat (semua |x|<=180 dan |y|<=90) menghasilkan None."""
    _tulis_bounds(tmp_path, "Proyek_LonLat", json.dumps(geojson_lonlat))
    hasil = laporan_kualitas.baca_ringkasan(str(tmp_path), "Proyek_LonLat")
    assert hasil["luas_m2"] is None


@pytest.mark.parametrize(
    "isi_bounds",
    [
        "",
        "{rusak",
        "[]",
        "null",
        '{"type": "FeatureCollection", "features": []}',
        '{"type": "FeatureCollection", "features": "bukan_list"}',
        '{"type": "Polygon", "coordinates": [[[700000, 9200000], [700100, 9200000], [700200, 9200000], [700000, 9200000]]]}',
        '{"type": "Polygon", "coordinates": [[[700000, NaN], [700100, 9200000], [700100, 9200100], [700000, 9200000]]]}',
        '{"type": "Polygon", "coordinates": [[[700000, Infinity], [700100, 9200000], [700100, 9200100], [700000, 9200000]]]}',
        '{"type": "Polygon", "coordinates": [[[true, 9200000], [700100, 9200000], [700100, 9200100], [700000, 9200000]]]}',
        '{"type": "Polygon", "coordinates": [[["700000", 9200000], [700100, 9200000], [700100, 9200100]]]}',
        '{"type": "MultiPolygon", "coordinates": []}',
    ],
)
def test_baca_ringkasan_bounds_rusak_non_finite_atau_nol(tmp_path, isi_bounds):
    """Berkas bounds kosong, rusak, non-terbatas, atau berluas 0 menghasilkan None tanpa galat."""
    _tulis_bounds(tmp_path, "Proyek_Bounds_Buruk", isi_bounds)
    hasil = laporan_kualitas.baca_ringkasan(str(tmp_path), "Proyek_Bounds_Buruk")
    assert hasil["luas_m2"] is None


@pytest.mark.parametrize(
    "isi_json",
    [
        "",
        "   ",
        "{rusak",
        "[]",
        '"teks saja"',
        "null",
        "123",
    ],
)
def test_baca_ringkasan_json_rusak_atau_non_dict(tmp_path, isi_json):
    """baca_ringkasan() tidak pernah gagal untuk JSON kosong, rusak, atau non-dict."""
    _tulis_stats(tmp_path, "Proyek_Rusak", isi_json)
    hasil = laporan_kualitas.baca_ringkasan(str(tmp_path), "Proyek_Rusak")
    assert set(hasil.keys()) == set(laporan_kualitas.KUNCI_RINGKASAN)
    assert all(v is None for v in hasil.values())


def test_baca_ringkasan_nan_dan_tipe_salah(tmp_path):
    """Nilai NaN, Infinity, negatif, atau tipe salah dikonversi menjadi None."""
    isi_nan = (
        '{"processing_statistics": {"area": NaN, "date": "   "},'
        '"reconstruction_statistics": {'
        '"initial_shots_count": true,'
        '"reconstructed_shots_count": -5,'
        '"reprojection_error_pixels": Infinity,'
        '"has_gcp": "yes"},'
        '"odm_processing_statistics": {"average_gsd": -1.0},'
        '"gps_errors": "bukan_dict",'
        '"gcp_errors": {"average_error": "0.1"}}'
    )
    _tulis_stats(tmp_path, "Proyek_NaN", isi_nan)

    hasil = laporan_kualitas.baca_ringkasan(str(tmp_path), "Proyek_NaN")
    assert all(v is None for v in hasil.values())


@pytest.mark.parametrize("nama_buruk", ["", "   ", ".", "..", "../rahasia", "a/b", "a\\b", None])
def test_baca_ringkasan_nama_proyek_tidak_valid(tmp_path, nama_buruk):
    """Nama proyek tidak valid mengembalikan seluruh kunci bernilai None tanpa galat."""
    bounds = {
        "type": "Polygon",
        "coordinates": [_buat_kotak_utm(700000.0, 9200000.0, 100.0, 100.0)],
    }
    _tulis_bounds(tmp_path, "rahasia", json.dumps(bounds))

    hasil = laporan_kualitas.baca_ringkasan(str(tmp_path), nama_buruk)
    assert set(hasil.keys()) == set(laporan_kualitas.KUNCI_RINGKASAN)
    assert all(v is None for v in hasil.values())


def test_baca_ringkasan_workspace_kosong(tmp_path):
    """Workspace kosong mengembalikan seluruh nilai None tanpa galat."""
    hasil = laporan_kualitas.baca_ringkasan("", "Proyek_A")
    assert set(hasil.keys()) == set(laporan_kualitas.KUNCI_RINGKASAN)
    assert all(v is None for v in hasil.values())


def test_baca_ringkasan_berkas_tidak_ada(tmp_path):
    """Proyek tanpa stats.json dan bounds.geojson mengembalikan seluruh nilai None."""
    (tmp_path / "Proyek_Baru").mkdir()
    hasil = laporan_kualitas.baca_ringkasan(str(tmp_path), "Proyek_Baru")
    assert all(v is None for v in hasil.values())


def test_format_ringkasan_m2_ha_koma_desimal_dan_tanggal():
    """
    format_ringkasan() memakai m² bulat di bawah 10000, ha mulai 10000,
    koma desimal, serta memformat tanggal ODM dengan BULAN_INDONESIA.
    """
    ringkasan_kecil = {
        "gsd_cm": 2.35,
        "luas_m2": 4520.6,
        "foto_terpakai": 15,
        "foto_total": 15,
        "galat_reproyeksi_px": 0.45,
        "galat_gps_m": 1.2,
        "galat_gcp_m": 0.025,
        "ada_gcp": True,
        "tanggal": "06/11/2026 at 07:06:59",
    }
    pasangan = laporan_kualitas.format_ringkasan(ringkasan_kecil)
    peta = dict(pasangan)

    assert peta["Tanggal"] == "6 Nov 2026, 07:06"
    assert peta["Foto terpakai"] == "15 dari 15"
    assert peta["GSD rata-rata"] == "2,35 cm"
    assert peta["Luas area"] == "4521 m²"
    assert peta["Galat reproyeksi"] == "0,45 px"
    assert peta["Galat GPS rata-rata"] == "1,20 m"
    assert peta["GCP"] == "Ya"
    assert peta["Galat GCP rata-rata"] == "0,025 m"

    # Pembulatan ke bawah pada m²
    peta_bulat_bawah = dict(laporan_kualitas.format_ringkasan({"luas_m2": 4520.4}))
    assert peta_bulat_bawah["Luas area"] == "4520 m²"

    # Batas tepat 10000 m² dan di atasnya memakai satuan ha
    peta_batas = dict(laporan_kualitas.format_ringkasan({"luas_m2": 10000.0}))
    assert peta_batas["Luas area"] == "1,00 ha"

    peta_besar = dict(
        laporan_kualitas.format_ringkasan({"luas_m2": 25430.0, "ada_gcp": False})
    )
    assert peta_besar["Luas area"] == "2,54 ha"
    assert peta_besar["GCP"] == "Tidak"


@pytest.mark.parametrize(
    ("tanggal_mentah", "harapan"),
    [
        ("06/11/2026 at 07:06:59", "6 Nov 2026, 07:06"),
        ("15/05/2026 at 14:05:33", "15 Mei 2026, 14:05"),
        ("01/08/2026 at 00:00:00", "1 Agu 2026, 00:00"),
        ("2026-04-15", "2026-04-15"),
        ("2026-04-15T08:30:00", "2026-04-15T08:30:00"),
        ("31/02/2026 at 07:06:59", "31/02/2026 at 07:06:59"),
        ("06/13/2026 at 07:06:59", "06/13/2026 at 07:06:59"),
    ],
)
def test_format_ringkasan_tanggal_cocok_dan_mentah(tanggal_mentah, harapan):
    """Tanggal ODM valid diformat ke bahasa Indonesia; format lain dipertahankan mentah."""
    peta = dict(laporan_kualitas.format_ringkasan({"tanggal": tanggal_mentah}))
    assert peta["Tanggal"] == harapan


def test_format_ringkasan_kosong_dan_sebagian():
    """Hanya nilai tersedia dan valid yang ditampilkan dalam format_ringkasan()."""
    assert laporan_kualitas.format_ringkasan({}) == []
    assert laporan_kualitas.format_ringkasan(
        {k: None for k in laporan_kualitas.KUNCI_RINGKASAN}
    ) == []
    assert laporan_kualitas.format_ringkasan(
        {"gsd_cm": float("nan"), "luas_m2": -10.0}
    ) == []

    hanya_terpakai = laporan_kualitas.format_ringkasan({"foto_terpakai": 12})
    assert hanya_terpakai == [("Foto terpakai", "12")]

    hanya_total = laporan_kualitas.format_ringkasan({"foto_total": 20})
    assert hanya_total == [("Total foto", "20")]


def test_path_laporan_pdf(tmp_path):
    """path_laporan_pdf() mengembalikan jalur absolut bila ada & >0 byte, selain itu None."""
    proj = tmp_path / "Proyek_PDF"
    rep = proj / "odm_report"
    rep.mkdir(parents=True)

    # Belum ada berkas
    assert laporan_kualitas.path_laporan_pdf(str(tmp_path), "Proyek_PDF") is None

    # Berkas kosong (0 byte) -> None
    pdf = rep / "report.pdf"
    pdf.write_bytes(b"")
    assert laporan_kualitas.path_laporan_pdf(str(tmp_path), "Proyek_PDF") is None

    # Berkas terisi -> jalur absolut
    pdf.write_bytes(b"%PDF-1.4\n")
    hasil = laporan_kualitas.path_laporan_pdf(str(tmp_path), "Proyek_PDF")
    assert hasil == os.path.abspath(str(pdf))

    # Nama proyek tidak valid atau workspace kosong -> None
    assert laporan_kualitas.path_laporan_pdf(str(tmp_path), "../Proyek_PDF") is None
    assert laporan_kualitas.path_laporan_pdf("", "Proyek_PDF") is None
