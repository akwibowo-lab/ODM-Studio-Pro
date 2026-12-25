"""
Pengujian unit untuk modul koordinat.py (host) dan fungsi pembantu murni pada
postproc_scripts/koordinat.py. Berjalan tanpa Docker, GDAL, atau pyproj.
"""

import ast
import builtins
import importlib.util
import os
import sys

import pytest

import koordinat
from postproc import PostprocError

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "postproc_scripts")


def _muat_skrip_koordinat(nama_modul: str = "postproc_test_koordinat"):
    """Memuat postproc_scripts/koordinat.py dari jalur berkasnya."""
    jalur = os.path.join(SCRIPTS_DIR, "koordinat.py")
    spec = importlib.util.spec_from_file_location(nama_modul, jalur)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_koordinat_no_gui_or_geo_dependencies():
    """koordinat.py tidak boleh mengimpor PySide6, ui, osgeo, pyproj, atau numpy."""
    jalur = os.path.join(REPO_ROOT, "koordinat.py")
    with open(jalur, "r", encoding="utf-8") as f:
        tree = ast.parse(f.read(), filename="koordinat.py")

    terimpor = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                terimpor.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            terimpor.add(node.module.split(".")[0])

    for terlarang in ("PySide6", "ui", "osgeo", "pyproj", "numpy"):
        assert terlarang not in terimpor


def test_daftar_crs_complete_and_structured():
    """daftar_crs() memuat 9 UTM N, 9 UTM S, dan 16 DGN95 TM-3 (total 34 entri)."""
    daftar = koordinat.daftar_crs()
    assert len(daftar) == 34

    for item in daftar:
        assert isinstance(item["kode"], int)
        assert isinstance(item["nama"], str) and item["nama"]
        assert isinstance(item["kelompok"], str) and item["kelompok"]

    kode_set = [item["kode"] for item in daftar]
    assert kode_set[:9] == list(range(32646, 32655))
    assert kode_set[9:18] == list(range(32746, 32755))
    assert kode_set[18:] == list(range(23830, 23846))

    # Pastikan mengembalikan salinan baru tiap pemanggilan
    daftar[0]["nama"] = "diubah"
    assert koordinat.daftar_crs()[0]["nama"] != "diubah"


def test_saran_tm3_all_16_zones_and_boundaries():
    """Menguji seluruh 16 zona DGN95 TM-3 (EPSG 23830..23845) beserta batasnya."""
    # Uji meridian tengah tiap zona: 94.5, 97.5, ..., 139.5
    for idx in range(16):
        cm = 94.5 + 3.0 * idx
        kiri = 93.0 + 3.0 * idx
        kanan_dalam = 96.0 + 3.0 * idx - 1e-6
        expected = 23830 + idx
        assert koordinat.saran_tm3(cm) == expected
        assert koordinat.saran_tm3(kiri) == expected
        assert koordinat.saran_tm3(kanan_dalam) == expected

    # Batas tepat kanan wilayah Indonesia (141.0) masuk zona terakhir 54.1 (23845)
    assert koordinat.saran_tm3(141.0) == 23845

    # Di luar 93..141 atau non-finite -> None
    for lon_luar in (92.999999, 90.0, 0.0, -105.0, 141.000001, 150.0, float("nan"), float("inf")):
        assert koordinat.saran_tm3(lon_luar) is None


def test_saran_utm_both_hemispheres():
    """saran_utm() menghasilkan kode UTM Utara (326xx) dan Selatan (327xx) dengan benar."""
    # Belahan utara termasuk khatulistiwa (lat == 0.0)
    assert koordinat.saran_utm(104.2311, 1.0593) == 32648
    assert koordinat.saran_utm(105.0, 0.0) == 32648
    assert koordinat.saran_utm(95.3, 5.55) == 32646
    assert koordinat.saran_utm(96.0, 5.55) == 32647
    assert koordinat.saran_utm(140.7, 0.1) == 32654

    # Belahan selatan
    assert koordinat.saran_utm(106.8456, -6.2088) == 32748
    assert koordinat.saran_utm(110.3695, -7.7956) == 32749
    assert koordinat.saran_utm(115.2126, -8.6705) == 32750
    assert koordinat.saran_utm(140.7, -2.5) == 32754
    assert koordinat.saran_utm(105.0, -0.0001) == 32748

    # Batas global
    assert koordinat.saran_utm(-180.0, 10.0) == 32601
    assert koordinat.saran_utm(180.0, -10.0) == 32760


def test_inverse_utm_known_values():
    """Inverse UTM murni Python cocok dengan nilai acuan pada kedua belahan bumi."""
    # Nilai acuan tugas: zona 48N, E 414442, N 117100 ~ lon 104.2311, lat 1.0593
    lon, lat = koordinat.utm_ke_lonlat(414442.0, 117100.0, 48, True)
    assert lon == pytest.approx(104.2311, abs=1e-3)
    assert lat == pytest.approx(1.0593, abs=1e-3)

    # Meridian tengah zona 48N di khatulistiwa
    lon_eq, lat_eq = koordinat.utm_ke_lonlat(500000.0, 0.0, 48, True)
    assert lon_eq == pytest.approx(105.0, abs=1e-7)
    assert lat_eq == pytest.approx(0.0, abs=1e-7)

    # Meridian tengah zona 48S di khatulistiwa
    lon_eq_s, lat_eq_s = koordinat.utm_ke_lonlat(500000.0, 10000000.0, 48, False)
    assert lon_eq_s == pytest.approx(105.0, abs=1e-7)
    assert lat_eq_s == pytest.approx(0.0, abs=1e-7)

    # Meridian tengah zona 48S pada lintang -6.0 derajat
    lon_s6, lat_s6 = koordinat.utm_ke_lonlat(500000.0, 9336795.428, 48, False)
    assert lon_s6 == pytest.approx(105.0, abs=1e-6)
    assert lat_s6 == pytest.approx(-6.0, abs=1e-4)

    # Belahan selatan: Jakarta ~ (106.8456, -6.2088) -> 48S E ~ 704207, N ~ 9313366
    lon_jkt, lat_jkt = koordinat.utm_ke_lonlat(704207.0, 9313366.0, 48, False)
    assert lon_jkt == pytest.approx(106.8456, abs=1e-3)
    assert lat_jkt == pytest.approx(-6.2088, abs=1e-3)


def test_lokasi_proyek_valid_and_malformed(tmp_path):
    """lokasi_proyek() membaca coords.txt valid dan mengembalikan None untuk berkas hilang/rusak."""
    # Proyek valid (belahan utara)
    geo_n = tmp_path / "Proyek_N" / "odm_georeferencing"
    geo_n.mkdir(parents=True)
    (geo_n / "coords.txt").write_text("WGS84 UTM 48N\n414442 117100\n", encoding="utf-8")

    hasil_n = koordinat.lokasi_proyek(str(tmp_path), "Proyek_N")
    assert hasil_n is not None
    assert hasil_n[0] == pytest.approx(104.2311, abs=1e-3)
    assert hasil_n[1] == pytest.approx(1.0593, abs=1e-3)

    # Proyek valid (belahan selatan dengan BOM dan baris tambahan)
    geo_s = tmp_path / "Proyek_S" / "odm_georeferencing"
    geo_s.mkdir(parents=True)
    (geo_s / "coords.txt").write_text(
        "\ufeffWGS84 UTM 48S\n704207.0 9313366.0\n0.1 0.2 10.0\n",
        encoding="utf-8",
    )
    hasil_s = koordinat.lokasi_proyek(str(tmp_path), "Proyek_S")
    assert hasil_s is not None
    assert hasil_s[0] == pytest.approx(106.8456, abs=1e-3)
    assert hasil_s[1] == pytest.approx(-6.2088, abs=1e-3)

    # Berkas tidak ada / proyek tidak ada / path traversal
    assert koordinat.lokasi_proyek(str(tmp_path), "Tidak_Ada") is None
    assert koordinat.lokasi_proyek(str(tmp_path), "../Proyek_N") is None
    assert koordinat.lokasi_proyek("", "Proyek_N") is None

    # Berbagai bentuk coords.txt rusak -> semuanya None
    kasus_rusak = [
        "",
        "WGS84 UTM 48N\n",
        "EPSG:32648\n414442 117100\n",
        "WGS84 UTM 0N\n414442 117100\n",
        "WGS84 UTM 61N\n414442 117100\n",
        "WGS84 UTM 48X\n414442 117100\n",
        "WGS84 UTM 48N\n414442\n",
        "WGS84 UTM 48N\n414442 117100 99\n",
        "WGS84 UTM 48N\nabc def\n",
        "WGS84 UTM 48N\nnan 117100\n",
        "WGS84 UTM 48N\ninf 117100\n",
        "WGS84 UTM 48N\n999999999 117100\n",
    ]
    for idx, isi in enumerate(kasus_rusak):
        d = tmp_path / f"Rusak_{idx}" / "odm_georeferencing"
        d.mkdir(parents=True)
        (d / "coords.txt").write_text(isi, encoding="utf-8")
        assert koordinat.lokasi_proyek(str(tmp_path), f"Rusak_{idx}") is None


@pytest.mark.parametrize(
    ("masukan", "harapan"),
    [
        ("1024", 1024),
        ("32748", 32748),
        ("23833", 23833),
        ("999999", 999999),
        ("EPSG:32648", 32648),
        ("epsg:23830", 23830),
        ("  EPSG:32748  ", 32748),
        (32748, 32748),
    ],
)
def test_validasi_epsg_valid(masukan, harapan):
    """validasi_epsg() menerima angka 1024..999999 dengan atau tanpa awalan EPSG:."""
    assert koordinat.validasi_epsg(masukan) == harapan


@pytest.mark.parametrize(
    "masukan_buruk",
    [
        "",
        "   ",
        "1023",
        "0",
        "1000000",
        "01024",
        "-32748",
        "32748.5",
        "EPSG:",
        "EPSG:1023",
        "EPSG: 32748",
        "EPSG:32748 extra",
        "CRS:32748",
        "abc",
        None,
        True,
        False,
        1023,
        1000000,
    ],
)
def test_validasi_epsg_invalid(masukan_buruk):
    """validasi_epsg() menolak masukan tidak valid dengan PostprocError."""
    with pytest.raises(PostprocError):
        koordinat.validasi_epsg(masukan_buruk)


def test_periksa_zona_mismatch_and_matches():
    """periksa_zona() memperingatkan ketidakcocokan zona UTM/TM-3 dan None bila cocok."""
    pesan = koordinat.periksa_zona(32646, 104.23, 1.06)
    assert pesan is not None
    assert "46N" in pesan
    assert "32648" in pesan
    assert "23833" in pesan
    assert "104,23" in pesan

    # Zona yang cocok di lokasi tersebut -> None
    assert koordinat.periksa_zona(32648, 104.23, 1.06) is None
    assert koordinat.periksa_zona(23833, 104.23, 1.06) is None

    # TM-3 yang salah zona -> memperingatkan
    pesan_tm3 = koordinat.periksa_zona(23830, 104.23, 1.06)
    assert pesan_tm3 is not None
    assert "46.2" in pesan_tm3
    assert "32648" in pesan_tm3
    assert "23833" in pesan_tm3

    # Di luar jangkauan TM-3 Indonesia -> saran TM-3 tidak dicantumkan
    pesan_luar = koordinat.periksa_zona(32631, 10.0, 50.0)
    assert pesan_luar is not None
    assert "31N" in pesan_luar
    assert "32632" in pesan_luar
    assert "TM-3" not in pesan_luar


def test_periksa_zona_tolerance_and_hemisphere():
    """Toleransi 0,5 derajat pada tepi zona tetangga dan khatulistiwa."""
    # Zona tetangga UTM 48N (tepi barat 102.0): 101.6 masih dalam toleransi 0.5, 101.4 di luar
    assert koordinat.periksa_zona(32648, 101.6, 1.06) is None
    assert koordinat.periksa_zona(32648, 101.4, 1.06) is not None

    # Zona tetangga TM-3 48.1 (CM 103.5, tepi timur 105.0): 105.4 masih dalam toleransi, 105.6 di luar
    assert koordinat.periksa_zona(23833, 105.4, 1.06) is None
    assert koordinat.periksa_zona(23833, 105.6, 1.06) is not None

    # Salah belahan bumi pada UTM
    pesan_s = koordinat.periksa_zona(32748, 104.23, 1.06)
    assert pesan_s is not None
    assert "48S" in pesan_s
    assert "32648" in pesan_s

    pesan_n = koordinat.periksa_zona(32648, 104.23, -1.06)
    assert pesan_n is not None
    assert "48N" in pesan_n
    assert "32748" in pesan_n

    # Toleransi khatulistiwa 0,5 derajat untuk kedua belahan
    assert koordinat.periksa_zona(32748, 104.23, 0.4) is None
    assert koordinat.periksa_zona(32648, 104.23, -0.4) is None
    assert koordinat.periksa_zona(32748, 104.23, 0.6) is not None
    assert koordinat.periksa_zona(32648, 104.23, -0.6) is not None


def test_periksa_zona_unjudged_and_non_finite():
    """Kode di luar UTM/TM-3 atau koordinat non-finite mengembalikan None."""
    assert koordinat.periksa_zona(4326, 104.23, 1.06) is None
    assert koordinat.periksa_zona(3857, 104.23, 1.06) is None
    assert koordinat.periksa_zona(32646, float("nan"), 1.06) is None
    assert koordinat.periksa_zona(32646, 104.23, float("nan")) is None
    assert koordinat.periksa_zona(32646, float("inf"), 1.06) is None
    assert koordinat.periksa_zona(32646, 104.23, float("-inf")) is None


def test_script_imports_without_gdal_pyproj_numpy(monkeypatch):
    """postproc_scripts/koordinat.py harus dapat diimpor tanpa osgeo, pyproj, dan numpy."""
    for mod_name in ("osgeo", "osgeo.gdal", "pyproj", "numpy"):
        monkeypatch.delitem(sys.modules, mod_name, raising=False)

    impor_asli = builtins.__import__

    def _blokir_geo(name, *args, **kwargs):
        akar = name.split(".")[0]
        if akar in ("osgeo", "pyproj", "numpy"):
            raise ImportError(f"Modul {name} diblokir untuk uji host")
        return impor_asli(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _blokir_geo)
    mod = _muat_skrip_koordinat("postproc_test_koordinat_nogdal")
    assert mod.nama_keluaran("dsm", 23833, True) == "dsm_EPSG23833_EGM2008.tif"


def test_script_nama_keluaran():
    """Memverifikasi pola nama berkas keluaran untuk seluruh jenis berkas dan opsi geoid."""
    mod = _muat_skrip_koordinat("postproc_test_koordinat_nama")

    assert mod.nama_keluaran("ortho", 23833, False) == "ortho_EPSG23833.tif"
    # Geoid tidak berlaku untuk ortho
    assert mod.nama_keluaran("ortho", 23833, True) == "ortho_EPSG23833.tif"
    assert mod.nama_keluaran("dsm", 32748, False) == "dsm_EPSG32748.tif"
    assert mod.nama_keluaran("dsm", 32748, True) == "dsm_EPSG32748_EGM2008.tif"
    assert mod.nama_keluaran("dtm", 23830, True) == "dtm_EPSG23830_EGM2008.tif"
    assert mod.nama_keluaran("pointcloud", 23845, False) == "pointcloud_EPSG23845.laz"
    assert mod.nama_keluaran("pointcloud", 23845, True) == "pointcloud_EPSG23845_EGM2008.laz"


def test_script_bangun_perintah_gdalwarp():
    """Memverifikasi perakitan argumen gdalwarp untuk ortho dan DEM float."""
    mod = _muat_skrip_koordinat("postproc_test_koordinat_warp")

    cmd_dem = mod.bangun_perintah_gdalwarp(
        "/datasets/P/odm_dem/dsm.tif",
        "/datasets/P/out/dsm.tif",
        23833,
        "dsm",
        nodata=-9999.0,
        is_float=True,
    )
    assert cmd_dem[0] == "gdalwarp"
    assert "-t_srs" in cmd_dem and cmd_dem[cmd_dem.index("-t_srs") + 1] == "EPSG:23833"
    assert "-r" in cmd_dem and cmd_dem[cmd_dem.index("-r") + 1] == "bilinear"
    assert "-multi" in cmd_dem
    assert "COMPRESS=DEFLATE" in cmd_dem
    assert "TILED=YES" in cmd_dem
    assert "BIGTIFF=IF_SAFER" in cmd_dem
    assert "PREDICTOR=3" in cmd_dem
    assert "-srcnodata" in cmd_dem and cmd_dem[cmd_dem.index("-srcnodata") + 1] == "-9999.0"
    assert "-dstnodata" in cmd_dem and cmd_dem[cmd_dem.index("-dstnodata") + 1] == "-9999.0"
    assert "-dstalpha" not in cmd_dem
    assert cmd_dem[-2:] == ["/datasets/P/odm_dem/dsm.tif", "/datasets/P/out/dsm.tif"]

    # DEM dengan nodata NaN
    cmd_nan = mod.bangun_perintah_gdalwarp(
        "in.tif", "out.tif", 32748, "dtm", nodata=float("nan"), is_float=True
    )
    assert cmd_nan[cmd_nan.index("-srcnodata") + 1] == "nan"
    assert cmd_nan[cmd_nan.index("-dstnodata") + 1] == "nan"

    # Ortho: predictor 2, tanpa -dstalpha dan tanpa -dstnodata
    cmd_ortho = mod.bangun_perintah_gdalwarp(
        "/datasets/P/odm_orthophoto/odm_orthophoto.tif",
        "/datasets/P/out/ortho.tif",
        23833,
        "ortho",
        nodata=-9999.0,
    )
    assert "PREDICTOR=2" in cmd_ortho
    assert "PREDICTOR=3" not in cmd_ortho
    assert "-dstalpha" not in cmd_ortho
    assert "-srcnodata" not in cmd_ortho
    assert "-dstnodata" not in cmd_ortho


def test_script_bangun_pipeline_pdal_and_assign_expression():
    """Memverifikasi pipeline PDAL dengan/tanpa geoid serta keakuratan ekspresi Z."""
    mod = _muat_skrip_koordinat("postproc_test_koordinat_pdal")

    # Tanpa geoid: 3 tahap (readers.las, filters.reprojection, writers.las)
    pipe_plain = mod.bangun_pipeline_pdal("in.laz", "out.laz", 23833)
    stages = pipe_plain["pipeline"]
    assert [s["type"] for s in stages] == [
        "readers.las",
        "filters.reprojection",
        "writers.las",
    ]
    assert stages[1]["out_srs"] == "EPSG:23833"
    assert stages[2]["compression"] == "laszip"
    assert stages[2]["offset_x"] == "auto"
    assert stages[2]["offset_y"] == "auto"
    assert stages[2]["offset_z"] == "auto"
    assert stages[2]["scale_x"] == 0.001
    assert stages[2]["scale_y"] == 0.001
    assert stages[2]["scale_z"] == 0.001

    # Dengan geoid: filters.assign ditempatkan SEBELUM filters.reprojection
    bidang = (15.25, -0.0004, 0.00025, 414500.0, -1000.0)
    pipe_geoid = mod.bangun_pipeline_pdal("in.laz", "out.laz", 23833, bidang_geoid=bidang)
    stages_g = pipe_geoid["pipeline"]
    assert [s["type"] for s in stages_g] == [
        "readers.las",
        "filters.assign",
        "filters.reprojection",
        "writers.las",
    ]
    expr = stages_g[1]["value"]
    assert expr.startswith("Z = ")
    # Evaluasi sisi kanan ekspresi untuk memastikan hasil Z - (a + b*(X-x0) + c*(Y-y0))
    rhs = expr.split("=", 1)[1].strip()
    a, b, c, x0, y0 = bidang
    for x_uji, y_uji, z_uji in ((415500.0, 1000.0, 100.0), (414000.0, -1500.0, 42.5)):
        nilai_expr = eval(rhs, {"__builtins__": {}}, {"X": x_uji, "Y": y_uji, "Z": z_uji})
        n_harapan = a + b * (x_uji - x0) + c * (y_uji - y0)
        assert nilai_expr == pytest.approx(z_uji - n_harapan, abs=1e-6)


def test_script_parse_ringkasan_pdal():
    """Memverifikasi ekstraksi bounds dan SRS dari keluaran 'pdal info --summary'."""
    mod = _muat_skrip_koordinat("postproc_test_koordinat_summary")

    contoh_1 = {
        "summary": {
            "bounds": {
                "minx": 414000.0,
                "maxx": 415000.0,
                "miny": 117000.0,
                "maxy": 118000.0,
                "minz": 10.0,
                "maxz": 80.0,
            },
            "srs": {"horizontal": "EPSG:32648", "wkt": "PROJCS[...]"},
        }
    }
    ext1, srs1 = mod.parse_ringkasan_pdal(contoh_1)
    assert ext1 == (414000.0, 117000.0, 415000.0, 118000.0)
    assert srs1 == "EPSG:32648"

    contoh_2 = {
        "summary": {
            "bounds": {"X": {"min": 1.0, "max": 2.0}, "Y": {"min": 3.0, "max": 4.0}},
            "srs": {"wkt": "PROJCS[test]"},
        }
    }
    ext2, srs2 = mod.parse_ringkasan_pdal(contoh_2)
    assert ext2 == (1.0, 3.0, 2.0, 4.0)
    assert srs2 == "PROJCS[test]"


def test_script_cocokkan_bidang_geoid():
    """Menguji pencocokan bidang geoid 11x11 (dilewati bila numpy tidak terpasang di host)."""
    np = pytest.importorskip("numpy")
    mod = _muat_skrip_koordinat("postproc_test_koordinat_plane")

    x0, y0 = 414500.0, 117500.0
    xs_1d = np.linspace(414000.0, 415000.0, 11)
    ys_1d = np.linspace(117000.0, 118000.0, 11)
    gx, gy = np.meshgrid(xs_1d, ys_1d)

    # Bidang linier sempurna -> residu ~ 0
    n_linier = 14.321 + 0.00012 * (gx - x0) - 0.00008 * (gy - y0)
    a, b, c, res = mod.cocokkan_bidang_geoid(gx, gy, n_linier, x0, y0)
    assert a == pytest.approx(14.321, abs=1e-9)
    assert b == pytest.approx(0.00012, abs=1e-9)
    assert c == pytest.approx(-0.00008, abs=1e-9)
    assert res < 1e-9

    # Permukaan melengkung tajam -> residu > 0.02 m
    n_lengkung = n_linier + 0.1 * ((gx - x0) / 500.0) ** 2
    _, _, _, res_besar = mod.cocokkan_bidang_geoid(gx, gy, n_lengkung, x0, y0)
    assert res_besar > mod.BATAS_RESIDU_GEOID
