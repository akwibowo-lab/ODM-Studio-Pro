"""
Pengujian unit untuk fungsi pembantu murni pada postproc_scripts/kontur.py:
pemformatan nama, klasifikasi kontur indeks (termasuk elevasi negatif, offset,
dan interval 0.25), validasi parameter, perhitungan resolusi penghalusan,
batas jumlah level, serta perakitan perintah GDAL/OGR.
Berjalan tanpa Docker, osgeo, pyproj, atau numpy.
"""

import builtins
import importlib.util
import os
import sys

import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "postproc_scripts")


def _muat_skrip_kontur(nama_modul: str = "postproc_test_kontur"):
    """Memuat postproc_scripts/kontur.py dari jalur berkasnya."""
    jalur = os.path.join(SCRIPTS_DIR, "kontur.py")
    spec = importlib.util.spec_from_file_location(nama_modul, jalur)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_script_imports_without_gdal_pyproj_numpy(monkeypatch):
    """postproc_scripts/kontur.py harus dapat diimpor tanpa osgeo, pyproj, dan numpy."""
    for mod_name in ("osgeo", "osgeo.gdal", "osgeo.ogr", "osgeo.osr", "pyproj", "numpy"):
        monkeypatch.delitem(sys.modules, mod_name, raising=False)

    impor_asli = builtins.__import__

    def _blokir_geo(name, *args, **kwargs):
        akar = name.split(".")[0]
        if akar in ("osgeo", "pyproj", "numpy"):
            raise ImportError(f"Modul {name} diblokir untuk uji host")
        return impor_asli(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _blokir_geo)
    mod = _muat_skrip_kontur("postproc_test_kontur_nogdal")
    assert mod.nama_dasar("dtm", 0.5, epsg=23833, geoid=True) == "kontur_dtm_0.5m_EPSG23833_EGM2008"


@pytest.mark.parametrize(
    ("nilai", "harapan"),
    [
        (1, "1"),
        (1.0, "1"),
        (0.5, "0.5"),
        (0.25, "0.25"),
        (2.5000, "2.5"),
        (10.0, "10"),
        (0.125, "0.125"),
        (0.1 + 0.2, "0.3"),
        (0.0, "0"),
        (-0.0, "0"),
        (-1.25, "-1.25"),
        (-10.0, "-10"),
        (1000000.0, "1000000"),
    ],
)
def test_format_angka(nilai, harapan):
    """format_angka() menghilangkan angka nol berlebih tanpa notasi ilmiah."""
    mod = _muat_skrip_kontur("postproc_test_kontur_fmt")
    assert mod.format_angka(nilai) == harapan


def test_nama_dasar_dan_berkas_keluaran():
    """Memverifikasi pembentukan nama dasar dan ekstensi untuk seluruh kombinasi CRS/geoid/format."""
    mod = _muat_skrip_kontur("postproc_test_kontur_nama")

    assert mod.nama_dasar("dtm", 1.0) == "kontur_dtm_1m"
    assert mod.nama_dasar("dsm", 0.5, epsg=None, geoid=False) == "kontur_dsm_0.5m"
    assert mod.nama_dasar("dtm", 0.25, epsg=23833, geoid=False) == "kontur_dtm_0.25m_EPSG23833"
    assert mod.nama_dasar("dtm", 2.0, epsg=None, geoid=True) == "kontur_dtm_2m_EGM2008"
    assert (
        mod.nama_dasar("dsm", 0.5, epsg=32748, geoid=True)
        == "kontur_dsm_0.5m_EPSG32748_EGM2008"
    )

    dasar = "kontur_dtm_0.25m_EPSG23833"
    assert mod.nama_berkas_keluaran(dasar, "shp") == f"{dasar}.shp"
    assert mod.nama_berkas_keluaran(dasar, "geojson") == f"{dasar}.geojson"
    assert mod.nama_berkas_keluaran(dasar, "dxf") == f"{dasar}.dxf"
    assert mod.nama_berkas_keluaran(dasar, "kml") == f"{dasar}.kml"
    assert mod.nama_berkas_keluaran(dasar, "gpkg") == f"{dasar}.gpkg"

    with pytest.raises(ValueError):
        mod.nama_berkas_keluaran(dasar, "csv")


@pytest.mark.parametrize(
    ("elev", "interval", "offset", "indeks_tiap", "harapan_elev", "harapan_jenis"),
    [
        # Interval 1 m, offset 0, indeks tiap 5
        (0.0, 1.0, 0.0, 5, 0.0, "indeks"),
        (5.0, 1.0, 0.0, 5, 5.0, "indeks"),
        (3.0, 1.0, 0.0, 5, 3.0, "biasa"),
        (-5.0, 1.0, 0.0, 5, -5.0, "indeks"),
        (-4.0, 1.0, 0.0, 5, -4.0, "biasa"),
        (-10.0, 1.0, 0.0, 5, -10.0, "indeks"),
        # Interval 0.25 m termasuk elevasi negatif dan derau float
        (-1.2500000002, 0.25, 0.0, 5, -1.25, "indeks"),
        (-1.0000000001, 0.25, 0.0, 5, -1.0, "biasa"),
        (-0.25, 0.25, 0.0, 5, -0.25, "biasa"),
        (-0.0000000001, 0.25, 0.0, 5, 0.0, "indeks"),
        (0.2500000003, 0.25, 0.0, 5, 0.25, "biasa"),
        (1.2499999998, 0.25, 0.0, 5, 1.25, "indeks"),
        # Offset non-nol positif & negatif
        (0.5, 0.25, 0.5, 5, 0.5, "indeks"),
        (1.75, 0.25, 0.5, 5, 1.75, "indeks"),
        (1.5, 0.25, 0.5, 5, 1.5, "biasa"),
        (-0.75, 0.25, 0.5, 5, -0.75, "indeks"),
        (-0.5, 0.25, 0.5, 5, -0.5, "biasa"),
        (-0.9, 0.25, 0.1, 4, -0.9, "indeks"),
        (-0.65, 0.25, 0.1, 4, -0.65, "biasa"),
        (1.1, 0.25, 0.1, 4, 1.1, "indeks"),
        # Derau float pada interval 0.1 (0.1 + 0.2 = 0.30000000000000004)
        (0.30000000000000004, 0.1, 0.0, 5, 0.3, "biasa"),
        (0.5000000000000001, 0.1, 0.0, 5, 0.5, "indeks"),
        # indeks_tiap = 0 (tidak ada kontur indeks)
        (0.0, 1.0, 0.0, 0, 0.0, "biasa"),
        (5.0, 1.0, 0.0, 0, 5.0, "biasa"),
        (-5.0, 0.25, 0.0, 0, -5.0, "biasa"),
        # indeks_tiap = 1 (semua kontur indeks)
        (0.25, 0.25, 0.0, 1, 0.25, "indeks"),
        (-0.75, 0.25, 0.0, 1, -0.75, "indeks"),
    ],
)
def test_klasifikasi_elevasi(
    elev, interval, offset, indeks_tiap, harapan_elev, harapan_jenis
):
    """Memverifikasi klasifikasi indeks/biasa dan perapian nilai ELEV."""
    mod = _muat_skrip_kontur("postproc_test_kontur_klas")
    elev_rapi, jenis = mod.klasifikasi_elevasi(
        elev, interval, offset=offset, indeks_tiap=indeks_tiap
    )
    assert elev_rapi == harapan_elev
    assert jenis == harapan_jenis
    # Pastikan tidak menghasilkan -0.0
    if elev_rapi == 0.0:
        assert str(elev_rapi) == "0.0"


def test_nama_layer_dxf():
    """nama_layer_dxf() memetakan jenis kontur ke KONTUR_INDEKS dan KONTUR_BIASA."""
    mod = _muat_skrip_kontur("postproc_test_kontur_dxf_layer")
    assert mod.nama_layer_dxf("indeks") == "KONTUR_INDEKS"
    assert mod.nama_layer_dxf("biasa") == "KONTUR_BIASA"


def test_validasi_params_valid_and_defaults():
    """validasi_params() menerima parameter lengkap maupun default serta menghapus duplikat format."""
    mod = _muat_skrip_kontur("postproc_test_kontur_val_ok")

    minimal = {
        "proyek": "/datasets/ProyekA",
        "sumber": "dtm",
        "interval": 1,
        "format": ["gpkg", "shp", "gpkg"],
    }
    cfg = mod.validasi_params(minimal)
    assert cfg == {
        "proyek": "/datasets/ProyekA",
        "sumber": "dtm",
        "epsg": None,
        "geoid": False,
        "interval": 1.0,
        "offset": 0.0,
        "indeks_tiap": 5,
        "penghalusan": "tidak",
        "format": ["gpkg", "shp"],
    }

    lengkap = {
        "proyek": "/datasets/ProyekB",
        "sumber": "dsm",
        "epsg": 23833,
        "geoid": True,
        "interval": 0.25,
        "offset": -0.5,
        "indeks_tiap": 0,
        "penghalusan": "kuat",
        "format": ["shp", "geojson", "dxf", "kml", "gpkg"],
    }
    cfg2 = mod.validasi_params(lengkap)
    assert cfg2["epsg"] == 23833
    assert cfg2["geoid"] is True
    assert cfg2["interval"] == 0.25
    assert cfg2["offset"] == -0.5
    assert cfg2["indeks_tiap"] == 0
    assert cfg2["penghalusan"] == "kuat"
    assert cfg2["format"] == ["shp", "geojson", "dxf", "kml", "gpkg"]


@pytest.mark.parametrize(
    "ubah",
    [
        {"proyek": ""},
        {"proyek": "   "},
        {"proyek": None},
        {"sumber": "ortho"},
        {"sumber": ""},
        {"epsg": True},
        {"epsg": "23833"},
        {"epsg": 1023},
        {"epsg": 1000000},
        {"geoid": "true"},
        {"geoid": 1},
        {"interval": 0},
        {"interval": -0.5},
        {"interval": float("nan")},
        {"interval": float("inf")},
        {"interval": True},
        {"interval": "1.0"},
        {"offset": float("nan")},
        {"offset": float("-inf")},
        {"offset": False},
        {"offset": "0"},
        {"indeks_tiap": -1},
        {"indeks_tiap": 2.5},
        {"indeks_tiap": True},
        {"penghalusan": "halus"},
        {"penghalusan": None},
        {"format": []},
        {"format": "gpkg"},
        {"format": ["shp", "csv"]},
        {"format": [123]},
    ],
)
def test_validasi_params_invalid(ubah):
    """validasi_params() memanggil galat (SystemExit kode 1) untuk parameter tidak valid."""
    mod = _muat_skrip_kontur("postproc_test_kontur_val_bad")
    dasar = {
        "proyek": "/datasets/ProyekA",
        "sumber": "dtm",
        "epsg": None,
        "geoid": False,
        "interval": 1.0,
        "offset": 0.0,
        "indeks_tiap": 5,
        "penghalusan": "tidak",
        "format": ["gpkg"],
    }
    dasar.update(ubah)
    with pytest.raises(SystemExit) as exc:
        mod.validasi_params(dasar)
    assert exc.value.code == 1


def test_resolusi_penghalusan():
    """Memverifikasi rumus resolusi penghalusan tidak/sedang/kuat pada kedua cabang max()."""
    mod = _muat_skrip_kontur("postproc_test_kontur_smooth")

    assert mod.resolusi_penghalusan(0.05, 1.0, "tidak") is None

    # sedang = max(4*pixel, interval/2)
    assert mod.resolusi_penghalusan(0.05, 1.0, "sedang") == pytest.approx(0.5)
    assert mod.resolusi_penghalusan(0.2, 0.5, "sedang") == pytest.approx(0.8)

    # kuat = max(8*pixel, interval)
    assert mod.resolusi_penghalusan(0.05, 1.0, "kuat") == pytest.approx(1.0)
    assert mod.resolusi_penghalusan(0.2, 0.5, "kuat") == pytest.approx(1.6)

    with pytest.raises(ValueError):
        mod.resolusi_penghalusan(0.05, 1.0, "ekstrem")
    with pytest.raises(ValueError):
        mod.resolusi_penghalusan(0.0, 1.0, "sedang")
    with pytest.raises(ValueError):
        mod.resolusi_penghalusan(0.05, 0.0, "kuat")


def test_periksa_batas_level():
    """Menolak DEM datar serta (max-min)/interval > 5000, namun menerima tepat 5000."""
    mod = _muat_skrip_kontur("postproc_test_kontur_batas")

    # Tepat 5000 diperbolehkan
    mod.periksa_batas_level(0.0, 5000.0, 1.0)
    mod.periksa_batas_level(-10.0, 115.0, 0.25)

    # Lebih dari 5000 ditolak
    with pytest.raises(SystemExit) as exc_lebih:
        mod.periksa_batas_level(0.0, 5000.1, 1.0)
    assert exc_lebih.value.code == 1

    # DEM datar ditolak
    with pytest.raises(SystemExit) as exc_datar:
        mod.periksa_batas_level(15.0, 15.0, 1.0)
    assert exc_datar.value.code == 1


def test_command_assembly():
    """Memverifikasi perakitan argumen gdalwarp, gdal_contour, dan ogr2ogr."""
    mod = _muat_skrip_kontur("postproc_test_kontur_cmd")

    # 1. Penghalusan DEM (average resampling)
    cmd_halus = mod.bangun_perintah_penghalusan(
        "/tmp/in.tif", "/tmp/smooth.tif", 0.5, nodata=-9999.0
    )
    assert cmd_halus[0] == "gdalwarp"
    assert "-overwrite" in cmd_halus
    assert cmd_halus[cmd_halus.index("-r") + 1] == "average"
    idx_tr = cmd_halus.index("-tr")
    assert cmd_halus[idx_tr + 1 : idx_tr + 3] == ["0.5", "0.5"]
    assert cmd_halus[cmd_halus.index("-srcnodata") + 1] == "-9999.0"
    assert cmd_halus[cmd_halus.index("-dstnodata") + 1] == "-9999.0"
    assert cmd_halus[-2:] == ["/tmp/in.tif", "/tmp/smooth.tif"]

    cmd_halus_nan = mod.bangun_perintah_penghalusan(
        "/tmp/in.tif", "/tmp/smooth.tif", 1.0, nodata=float("nan")
    )
    assert cmd_halus_nan[cmd_halus_nan.index("-srcnodata") + 1] == "nan"
    assert cmd_halus_nan[cmd_halus_nan.index("-dstnodata") + 1] == "nan"

    cmd_halus_none = mod.bangun_perintah_penghalusan(
        "/tmp/in.tif", "/tmp/smooth.tif", 1.0, nodata=None
    )
    assert "-srcnodata" not in cmd_halus_none
    assert "-dstnodata" not in cmd_halus_none

    # 2. Pembuatan kontur dengan gdal_contour -3d
    cmd_kontur = mod.bangun_perintah_kontur(
        "/tmp/dem.tif", "/tmp/kontur.gpkg", 0.25, offset=-0.5
    )
    assert cmd_kontur[0] == "gdal_contour"
    assert cmd_kontur[cmd_kontur.index("-a") + 1] == "ELEV"
    assert cmd_kontur[cmd_kontur.index("-i") + 1] == "0.25"
    assert cmd_kontur[cmd_kontur.index("-off") + 1] == "-0.5"
    assert "-3d" in cmd_kontur
    assert cmd_kontur[cmd_kontur.index("-f") + 1] == "GPKG"
    assert cmd_kontur[cmd_kontur.index("-nln") + 1] == "kontur"
    assert cmd_kontur[-2:] == ["/tmp/dem.tif", "/tmp/kontur.gpkg"]

    # 3. Ekspor GPKG
    cmd_gpkg = mod.bangun_perintah_ekspor_gpkg("/tmp/src.gpkg", "/tmp/out.gpkg")
    assert cmd_gpkg == [
        "ogr2ogr",
        "-f",
        "GPKG",
        "-nln",
        "kontur",
        "/tmp/out.gpkg",
        "/tmp/src.gpkg",
        "kontur",
    ]

    # 4. Ekspor SHP UTF-8
    cmd_shp = mod.bangun_perintah_ekspor_shp("/tmp/src.gpkg", "/tmp/out.shp")
    assert cmd_shp[0] == "ogr2ogr"
    assert cmd_shp[cmd_shp.index("-f") + 1] == "ESRI Shapefile"
    assert "ENCODING=UTF-8" in cmd_shp
    assert cmd_shp[-3:] == ["/tmp/out.shp", "/tmp/src.gpkg", "kontur"]

    # 5. Ekspor GeoJSON RFC7946 7 desimal
    cmd_gj = mod.bangun_perintah_ekspor_geojson("/tmp/src.gpkg", "/tmp/out.geojson")
    assert cmd_gj[0] == "ogr2ogr"
    assert cmd_gj[cmd_gj.index("-f") + 1] == "GeoJSON"
    assert cmd_gj[cmd_gj.index("-t_srs") + 1] == "EPSG:4326"
    assert "RFC7946=YES" in cmd_gj
    assert "COORDINATE_PRECISION=7" in cmd_gj
    assert cmd_gj[-3:] == ["/tmp/out.geojson", "/tmp/src.gpkg", "kontur"]


def test_format_ringkasan():
    """Memverifikasi format teks ringkasan jumlah kontur dan rentang elevasi."""
    mod = _muat_skrip_kontur("postproc_test_kontur_ringkas")
    assert (
        mod.format_ringkasan(42, 9, -2.5, 10.0)
        == "Jumlah kontur: 42 (indeks 9), elevasi -2.5..10 m"
    )
    assert (
        mod.format_ringkasan(15, 0, 12.25, 15.75)
        == "Jumlah kontur: 15 (indeks 0), elevasi 12.25..15.75 m"
    )


def test_siapkan_srs_2d_tanpa_dan_dengan_strip_vertical():
    """
    _siapkan_srs_2d() tetap berjalan tanpa galat pada SpatialReference GDAL 3.4
    yang tidak memiliki StripVertical(), dan memanggilnya bila tersedia.
    """
    mod = _muat_skrip_kontur("postproc_test_kontur_srs_2d")

    class _FakeSrsGdal34:
        """Tiruan SpatialReference tanpa metode StripVertical."""

        def __init__(self):
            self.axis_strategy = None

        def Clone(self):
            return _FakeSrsGdal34()

        def SetAxisMappingStrategy(self, strategy):
            self.axis_strategy = strategy

    class _FakeSrsGdal38:
        """Tiruan SpatialReference dengan metode StripVertical."""

        def __init__(self):
            self.axis_strategy = None
            self.stripped = False

        def Clone(self):
            return _FakeSrsGdal38()

        def StripVertical(self):
            self.stripped = True

        def SetAxisMappingStrategy(self, strategy):
            self.axis_strategy = strategy

    srs_34 = _FakeSrsGdal34()
    assert not hasattr(srs_34, "StripVertical")
    hasil_34 = mod._siapkan_srs_2d(srs_34, 0)
    assert hasil_34 is not srs_34
    assert hasil_34.axis_strategy == 0
    assert srs_34.axis_strategy is None

    srs_38 = _FakeSrsGdal38()
    hasil_38 = mod._siapkan_srs_2d(srs_38, 0)
    assert hasil_38 is not srs_38
    assert hasil_38.stripped is True
    assert hasil_38.axis_strategy == 0
    assert srs_38.stripped is False
    assert srs_38.axis_strategy is None


def test_ekspor_gpkg_lewat_direktori_lokal(tmp_path, monkeypatch):
    """Ekspor GPKG menulis ke direktori lokal lalu menyalinnya ke folder tujuan."""
    mod = _muat_skrip_kontur("postproc_test_kontur_ekspor_gpkg")

    local_dir = tmp_path / "lokal"
    local_dir.mkdir()
    pub_dir = tmp_path / "publikasi"
    pub_dir.mkdir()

    src_gpkg = local_dir / "_kontur_sementara.gpkg"
    src_gpkg.write_bytes(b"sumber-gpkg")
    dst_gpkg = pub_dir / "kontur_dtm_1m.gpkg"

    perintah_tercatat = []

    def _palsu_jalankan(cmd):
        perintah_tercatat.append(list(cmd))
        target_ogr = cmd[-3]
        assert os.path.dirname(target_ogr) == str(local_dir)
        assert os.path.abspath(target_ogr) != os.path.abspath(str(dst_gpkg))
        with open(target_ogr, "wb") as f:
            f.write(b"isi-gpkg-ekspor")

    monkeypatch.setattr(mod.umum, "jalankan", _palsu_jalankan)
    mod._ekspor_format("gpkg", str(src_gpkg), str(dst_gpkg), local_dir=str(local_dir))

    assert len(perintah_tercatat) == 1
    assert perintah_tercatat[0][0] == "ogr2ogr"
    assert dst_gpkg.is_file()
    assert dst_gpkg.read_bytes() == b"isi-gpkg-ekspor"


def test_main_simpan_gpkg_di_direktori_lokal_dan_bersihkan(tmp_path, monkeypatch):
    """
    main() menempatkan GPKG sementara dan ekspor GPKG di direktori lokal hasil
    tempfile.mkdtemp, membiarkan raster perantara di work_dir, dan menghapus
    direktori lokal tersebut pada blok finally baik saat berhasil maupun gagal.
    """
    mod = _muat_skrip_kontur("postproc_test_kontur_local_dir")

    proj_dir = tmp_path / "Proyek_Uji"
    dem_dir = proj_dir / "odm_dem"
    dem_dir.mkdir(parents=True)
    (dem_dir / "dtm.tif").write_bytes(b"dem-dummy")

    mkdtemp_asli = mod.tempfile.mkdtemp
    daftar_local_dir = []

    def _catat_mkdtemp(*args, **kwargs):
        dibuat = mkdtemp_asli(*args, **kwargs)
        daftar_local_dir.append(dibuat)
        return dibuat

    monkeypatch.setattr(mod.tempfile, "mkdtemp", _catat_mkdtemp)
    monkeypatch.setattr(mod.umum, "info", lambda _msg: None)
    monkeypatch.setattr(
        mod.umum,
        "baca_params",
        lambda: {
            "proyek": str(proj_dir),
            "sumber": "dtm",
            "interval": 1.0,
            "penghalusan": "sedang",
            "format": ["gpkg"],
        },
    )
    monkeypatch.setattr(
        mod,
        "_analisis_dem",
        lambda _path: {"z_min": 10.0, "z_max": 25.0, "pixel": 0.1, "nodata": -9999.0},
    )

    jalur_halus = []

    def _palsu_haluskan(_src, dst, _res, _nodata):
        jalur_halus.append(dst)
        with open(dst, "wb") as f:
            f.write(b"dem-halus")

    monkeypatch.setattr(mod, "_haluskan_dem", _palsu_haluskan)

    perintah = []

    def _palsu_jalankan(cmd):
        perintah.append(list(cmd))
        if cmd[0] == "gdal_contour":
            with open(cmd[-1], "wb") as f:
                f.write(b"tmp-gpkg")
        elif cmd[0] == "ogr2ogr":
            with open(cmd[-3], "wb") as f:
                f.write(b"gpkg-final")

    monkeypatch.setattr(mod.umum, "jalankan", _palsu_jalankan)
    monkeypatch.setattr(
        mod, "_perbarui_atribut_kontur", lambda _p, _i, _o, _idx: (12, 3, 10.0, 25.0)
    )

    mod.main()

    assert len(daftar_local_dir) == 1
    local_dir = daftar_local_dir[0]
    assert not os.path.exists(local_dir)

    # Raster perantara tetap di folder kerja publikasi, bukan di direktori lokal
    assert len(jalur_halus) == 1
    assert os.path.dirname(jalur_halus[0]) != local_dir
    assert os.path.basename(os.path.dirname(jalur_halus[0])) == "_kerja"

    # gdal_contour dan ogr2ogr GPKG keduanya menulis ke direktori lokal
    assert perintah[0][0] == "gdal_contour"
    assert os.path.dirname(perintah[0][-1]) == local_dir
    assert perintah[1][0] == "ogr2ogr"
    assert os.path.dirname(perintah[1][-3]) == local_dir

    hasil_akhir = proj_dir / "odm_studio" / "kontur" / "kontur_dtm_1m.gpkg"
    assert hasil_akhir.is_file()
    assert hasil_akhir.read_bytes() == b"gpkg-final"

    # Pastikan direktori lokal tetap dibersihkan bila terjadi galat di tengah jalan
    def _gagal_jalankan(_cmd):
        raise SystemExit(1)

    monkeypatch.setattr(mod.umum, "jalankan", _gagal_jalankan)
    with pytest.raises(SystemExit) as exc:
        mod.main()
    assert exc.value.code == 1
    assert len(daftar_local_dir) == 2
    assert not os.path.exists(daftar_local_dir[1])
