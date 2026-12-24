"""
Pengujian unit untuk skrip pascapemrosesan postproc_scripts/titik_tinggi.py.
Berjalan di sisi host tanpa Docker, GDAL, atau pyproj.
"""

import builtins
import importlib.util
import json
import os
import sys

import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "postproc_scripts")


def _muat_skrip_titik_tinggi(nama_modul: str = "postproc_test_titik_tinggi"):
    """Memuat postproc_scripts/titik_tinggi.py langsung dari jalur berkasnya."""
    jalur = os.path.join(SCRIPTS_DIR, "titik_tinggi.py")
    spec = importlib.util.spec_from_file_location(nama_modul, jalur)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_imports_without_gdal_pyproj_numpy(monkeypatch):
    """titik_tinggi.py harus dapat diimpor di host tanpa osgeo, pyproj, dan numpy."""
    for mod_name in ("osgeo", "osgeo.gdal", "osgeo.ogr", "osgeo.osr", "pyproj", "numpy"):
        monkeypatch.delitem(sys.modules, mod_name, raising=False)

    impor_asli = builtins.__import__

    def _blokir_geo(name, *args, **kwargs):
        akar = name.split(".")[0]
        if akar in ("osgeo", "pyproj", "numpy"):
            raise ImportError(f"Modul {name} diblokir untuk uji host")
        return impor_asli(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _blokir_geo)
    mod = _muat_skrip_titik_tinggi("postproc_test_titik_tinggi_nogdal")
    assert mod.nama_dasar("dtm", 5.0, 23833, True) == "titik_dtm_5m_EPSG23833_EGM2008"


@pytest.mark.parametrize(
    ("angka", "harapan"),
    [
        (10, "10"),
        (10.0, "10"),
        (5.0, "5"),
        (2.5, "2.5"),
        (2.50, "2.5"),
        (0.25, "0.25"),
        (0.3, "0.3"),
        (1000000.0, "1000000"),
    ],
)
def test_format_angka_jarak(angka, harapan):
    """format_angka_jarak() menghilangkan nol di belakang koma tanpa notasi ilmiah."""
    mod = _muat_skrip_titik_tinggi("postproc_test_titik_angka")
    assert mod.format_angka_jarak(angka) == harapan


def test_nama_dasar_dan_sufiks():
    """Memverifikasi pola nama keluaran dengan kombinasi epsg dan geoid."""
    mod = _muat_skrip_titik_tinggi("postproc_test_titik_nama")

    assert mod.nama_dasar("dtm", 5.0, None, False) == "titik_dtm_5m"
    assert mod.nama_dasar("dsm", 2.5, 23833, False) == "titik_dsm_2.5m_EPSG23833"
    assert mod.nama_dasar("dtm", 10.0, None, True) == "titik_dtm_10m_EGM2008"
    assert mod.nama_dasar("dsm", 0.5, 32748, True) == "titik_dsm_0.5m_EPSG32748_EGM2008"


def test_validasi_params_valid():
    """validasi_params() menerima parameter sah dan menerapkan nilai bawaan."""
    mod = _muat_skrip_titik_tinggi("postproc_test_titik_val_ok")

    hasil = mod.validasi_params(
        {
            "proyek": "/datasets/P1",
            "sumber": "dtm",
            "jarak": 5,
            "format": ["csv", "dxf", "csv"],
        }
    )
    assert hasil == ("/datasets/P1", "dtm", None, False, 5.0, 2, ["csv", "dxf"])

    hasil2 = mod.validasi_params(
        {
            "proyek": "/datasets/P2",
            "sumber": "dsm",
            "epsg": 23833,
            "geoid": True,
            "jarak": 2.5,
            "desimal": 3,
            "format": ["dxf"],
        }
    )
    assert hasil2 == ("/datasets/P2", "dsm", 23833, True, 2.5, 3, ["dxf"])


@pytest.mark.parametrize(
    "params_buruk",
    [
        "bukan_dict",
        {"proyek": "", "sumber": "dtm", "jarak": 5, "format": ["csv"]},
        {"proyek": "/p", "sumber": "ortho", "jarak": 5, "format": ["csv"]},
        {"proyek": "/p", "sumber": "dtm", "epsg": True, "jarak": 5, "format": ["csv"]},
        {"proyek": "/p", "sumber": "dtm", "epsg": 500, "jarak": 5, "format": ["csv"]},
        {"proyek": "/p", "sumber": "dtm", "geoid": "ya", "jarak": 5, "format": ["csv"]},
        {"proyek": "/p", "sumber": "dtm", "jarak": 0, "format": ["csv"]},
        {"proyek": "/p", "sumber": "dtm", "jarak": -2.0, "format": ["csv"]},
        {"proyek": "/p", "sumber": "dtm", "jarak": float("nan"), "format": ["csv"]},
        {"proyek": "/p", "sumber": "dtm", "jarak": True, "format": ["csv"]},
        {"proyek": "/p", "sumber": "dtm", "jarak": 5, "desimal": -1, "format": ["csv"]},
        {"proyek": "/p", "sumber": "dtm", "jarak": 5, "desimal": 4, "format": ["csv"]},
        {"proyek": "/p", "sumber": "dtm", "jarak": 5, "desimal": True, "format": ["csv"]},
        {"proyek": "/p", "sumber": "dtm", "jarak": 5, "format": []},
        {"proyek": "/p", "sumber": "dtm", "jarak": 5, "format": ["shp"]},
    ],
)
def test_validasi_params_invalid(params_buruk, capsys):
    """validasi_params() menolak parameter tidak sah dengan galat (SystemExit 1)."""
    mod = _muat_skrip_titik_tinggi("postproc_test_titik_val_bad")
    with pytest.raises(SystemExit) as exc:
        mod.validasi_params(params_buruk)
    assert exc.value.code == 1
    assert "[ERROR]" in capsys.readouterr().out


def test_hitung_indeks_grid_dan_batas_titik(capsys):
    """Memverifikasi perhitungan kelipatan jarak, batas tepi, serta batas 200000 titik."""
    mod = _muat_skrip_titik_tinggi("postproc_test_titik_grid")

    # Raster 10x10, pusat piksel X: 100.5..109.5, Y: 200.5..209.5, jarak 2.0
    gt = (100.0, 1.0, 0.0, 210.0, 0.0, -1.0)
    ix_min, ix_max, iy_min, iy_max = mod.hitung_indeks_grid(gt, 10, 10, 2.0)
    assert (ix_min, ix_max, iy_min, iy_max) == (51, 54, 101, 104)
    assert mod.periksa_batas_titik(ix_min, ix_max, iy_min, iy_max, 2.0) == 16

    # Batas tepat pada pusat piksel dengan pembulatan desimal 0.3 / 0.1
    gt_tepi = (-0.05, 0.1, 0.0, 0.35, 0.0, -0.1)
    ix_min2, ix_max2, iy_min2, iy_max2 = mod.hitung_indeks_grid(gt_tepi, 4, 4, 0.1)
    assert (ix_min2, ix_max2, iy_min2, iy_max2) == (0, 3, 0, 3)

    # Raster terlalu kecil (< 2x2) -> kosong
    assert mod.hitung_indeks_grid(gt, 1, 10, 1.0) == (1, 0, 1, 0)

    # Raster berotasi -> ValueError
    with pytest.raises(ValueError):
        mod.hitung_indeks_grid((0.0, 1.0, 0.1, 10.0, 0.0, -1.0), 10, 10, 1.0)

    # Batas tepat 200000 diterima
    assert mod.periksa_batas_titik(1, 500, 1, 400, 1.0) == 200000

    # Melebihi 200000 -> galat dengan saran jarak lebih besar
    with pytest.raises(SystemExit) as exc:
        mod.periksa_batas_titik(1, 500, 1, 401, 1.0)
    assert exc.value.code == 1
    out = capsys.readouterr().out
    assert "[ERROR]" in out
    assert "200000" in out
    assert "lebih besar" in out


def test_interpolasi_bilinear_dan_nodata():
    """Memverifikasi nilai interpolasi bilinear dan penolakan bila ada piksel nodata."""
    mod = _muat_skrip_titik_tinggi("postproc_test_titik_interp")

    # Nilai di 4 sudut: z00=10, z01=20, z10=30, z11=40
    assert mod.interpolasi_bilinear(10, 20, 30, 40, 0.0, 0.0) == pytest.approx(10.0)
    assert mod.interpolasi_bilinear(10, 20, 30, 40, 1.0, 0.0) == pytest.approx(20.0)
    assert mod.interpolasi_bilinear(10, 20, 30, 40, 0.0, 1.0) == pytest.approx(30.0)
    assert mod.interpolasi_bilinear(10, 20, 30, 40, 1.0, 1.0) == pytest.approx(40.0)
    assert mod.interpolasi_bilinear(10, 20, 30, 40, 0.5, 0.5) == pytest.approx(25.0)
    assert mod.interpolasi_bilinear(10, 20, 30, 40, 0.25, 0.75) == pytest.approx(27.5)

    # Salah satu dari 4 piksel nodata atau NaN/inf -> None
    assert mod.interpolasi_bilinear(-9999.0, 20, 30, 40, 0.5, 0.5, nodata=-9999.0) is None
    assert mod.interpolasi_bilinear(10, -9999.0, 30, 40, 0.0, 0.0, nodata=-9999.0) is None
    assert mod.interpolasi_bilinear(10, 20, float("nan"), 40, 0.5, 0.5) is None
    assert mod.interpolasi_bilinear(10, 20, 30, float("inf"), 0.5, 0.5) is None


def test_kelompokkan_jendela_baris():
    """Memverifikasi pengelompokan jendela baris padat dan jarang tanpa mengubah urutan."""
    mod = _muat_skrip_titik_tinggi("postproc_test_titik_window")

    # Kasus padat: r0 tiap 10 baris dengan batas jendela 50 baris
    baris_padat = [(100 - i, float(100 - i), i * 10, i * 10 + 1, 0.5) for i in range(10)]
    kel_padat = mod.kelompokkan_jendela_baris(baris_padat, maks_tinggi_jendela=50)
    assert len(kel_padat) >= 2
    urutan_kembali = []
    for win_r0, win_ysize, batch in kel_padat:
        assert win_ysize <= 50
        for item in batch:
            assert win_r0 <= item[2] and item[3] < win_r0 + win_ysize
            urutan_kembali.append(item)
    assert urutan_kembali == baris_padat

    # Kasus jarang: r0 lompat 1000 baris -> tiap jendela hanya membaca 2 baris
    baris_jarang = [
        (3, 300.0, 10, 11, 0.2),
        (2, 200.0, 1010, 1011, 0.2),
        (1, 100.0, 2010, 2011, 0.2),
    ]
    kel_jarang = mod.kelompokkan_jendela_baris(baris_jarang, maks_tinggi_jendela=256)
    assert [(w0, ws) for w0, ws, _ in kel_jarang] == [(10, 2), (1010, 2), (2010, 2)]


def test_tulis_csv_format_crlf_dan_desimal(tmp_path):
    """CSV memakai header No,X,Y,Z, UTF-8, titik desimal, CRLF, dan presisi sesuai."""
    mod = _muat_skrip_titik_tinggi("postproc_test_titik_csv")

    jalur = tmp_path / "titik.csv"
    titik = [
        (414005.0, 117025.0, 12.3456),
        (414010.0, 117025.0, -0.0001),
        (414005.0, 117020.0, 9.5),
    ]
    mod.tulis_csv(str(jalur), titik, desimal=2)

    mentah = jalur.read_bytes()
    assert b"\r\n" in mentah
    assert mentah == (
        b"No,X,Y,Z\r\n"
        b"1,414005.000,117025.000,12.35\r\n"
        b"2,414010.000,117025.000,0.00\r\n"
        b"3,414005.000,117020.000,9.50\r\n"
    )

    # Uji desimal = 0 dan 3
    jalur0 = tmp_path / "titik0.csv"
    mod.tulis_csv(str(jalur0), [(1.0, 2.0, 12.6)], desimal=0)
    assert jalur0.read_bytes() == b"No,X,Y,Z\r\n1,1.000,2.000,13\r\n"

    jalur3 = tmp_path / "titik3.csv"
    mod.tulis_csv(str(jalur3), [(1.0, 2.0, 12.3456)], desimal=3)
    assert jalur3.read_bytes() == b"No,X,Y,Z\r\n1,1.000,2.000,12.346\r\n"


def test_gaya_label_dan_tinggi_teks_dxf():
    """Memverifikasi tinggi teks DXF max(0.5, jarak/10), satuan g, dan geser ke kanan."""
    mod = _muat_skrip_titik_tinggi("postproc_test_titik_dxf")

    assert mod.tinggi_teks_dxf(1.0) == 0.5
    assert mod.tinggi_teks_dxf(5.0) == 0.5
    assert mod.tinggi_teks_dxf(10.0) == 1.0
    assert mod.tinggi_teks_dxf(25.0) == 2.5

    assert mod.gaya_label_dxf("12.34", 0.5) == 'LABEL(t:"12.34",s:0.5g,p:4)'
    assert mod.gaya_label_dxf("100.0", 2.0) == 'LABEL(t:"100.0",s:2g,p:4)'

    for jarak in (0.2, 1.0, 5.0, 20.0):
        geser = mod.geser_teks_dxf(jarak)
        assert 0.0 < geser < jarak


def test_ekstrak_titik_dari_band_jendela_dan_akurasi():
    """Menguji ekstraksi berjendela per baris, akurasi bilinear, skip nodata, dan urutan."""
    np = pytest.importorskip("numpy")
    mod = _muat_skrip_titik_tinggi("postproc_test_titik_band")

    # Raster 12x12, piksel 1 m: X in [100..112], Y in [200..212]
    # Bidang linier sempurna: z(x, y) = 10 + 0.2*(x - 100) + 0.5*(y - 200)
    gt = (100.0, 1.0, 0.0, 212.0, 0.0, -1.0)
    lebar, tinggi = 12, 12
    nodata = -9999.0

    xs_c = gt[0] + (np.arange(lebar, dtype=np.float64) + 0.5) * gt[1]
    ys_c = gt[3] + (np.arange(tinggi, dtype=np.float64) + 0.5) * gt[5]
    gx, gy = np.meshgrid(xs_c, ys_c)
    data = (10.0 + 0.2 * (gx - 100.0) + 0.5 * (gy - 200.0)).astype(np.float32)

    # Pasang 1 piksel nodata di (baris=3, kolom=3) -> pusat (103.5, 208.5)
    # Ini memengaruhi titik sampel (104, 208) yang diapit kolom 3..4 dan baris 3..4
    data[3, 3] = nodata

    panggilan_baca = []

    class _BandPalsu:
        def ReadAsArray(self, xoff, yoff, xsize, ysize):
            panggilan_baca.append((xoff, yoff, xsize, ysize))
            return data[yoff : yoff + ysize, xoff : xoff + xsize]

    titik = mod._ekstrak_titik_dari_band(
        _BandPalsu(),
        gt,
        lebar,
        tinggi,
        nodata,
        jarak=2.0,
        maks_tinggi_jendela=4,
    )

    # Pastikan pembacaan dilakukan per jendela baris, tidak pernah membaca seluruh raster
    assert len(panggilan_baca) > 1
    assert all(ysize <= 4 for _, _, _, ysize in panggilan_baca)

    # Harus ada 5x5 = 25 titik grid (X: 102,104,106,108,110; Y: 210,208,206,204,202)
    # dikurangi 1 titik (104, 208) yang menyentuh piksel nodata -> 24 titik
    assert len(titik) == 24
    koordinat_xy = [(x, y) for x, y, _ in titik]
    assert (104.0, 208.0) not in koordinat_xy

    # Pastikan urutan utara ke selatan (Y menurun), lalu barat ke timur (X menaik)
    assert koordinat_xy == sorted(koordinat_xy, key=lambda p: (-p[1], p[0]))

    # Pastikan seluruh nilai interpolasi bilinear tepat sesuai bidang analitis
    for x, y, z in titik:
        z_harapan = 10.0 + 0.2 * (x - 100.0) + 0.5 * (y - 200.0)
        assert z == pytest.approx(z_harapan, abs=1e-4)


def test_main_alur_dem_kerja_dan_bersihkan_perantara(tmp_path, monkeypatch, capsys):
    """
    Memverifikasi alur main() saat geoid/epsg aktif:
    memanggil helper koordinat.py, menghapus DEM perantara sebelum publikasi,
    mencetak [n/total] dan ringkasan titik.
    """
    mod = _muat_skrip_titik_tinggi("postproc_test_titik_main")

    proyek = tmp_path / "Proyek_Uji"
    dem_dir = proyek / "odm_dem"
    dem_dir.mkdir(parents=True)
    (dem_dir / "dtm.tif").write_bytes(b"FAKE_DEM")

    jejak_koor = []

    class _KoorPalsu:
        @staticmethod
        def _siapkan_lingkungan_proj(p, aktifkan_jaringan):
            jejak_koor.append(("proj", p, aktifkan_jaringan))

        @staticmethod
        def _validasi_crs_tujuan(kode):
            jejak_koor.append(("validasi", kode))

        @staticmethod
        def _proses_raster(jenis, src, dst, epsg, geoid, tmp_dir):
            jejak_koor.append(("proses", jenis, epsg, geoid))
            with open(dst, "wb") as f:
                f.write(b"DEM_KERJA_SEMENTARA")

    monkeypatch.setattr(mod, "_muat_koordinat_script", lambda: _KoorPalsu)
    monkeypatch.setattr(mod, "_ambil_epsg_sumber", lambda src: 32748)
    monkeypatch.setattr(
        mod,
        "_ekstrak_titik_tinggi",
        lambda path, jarak: [(100.0, 210.0, 12.5), (105.0, 210.0, 15.25)],
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "titik_tinggi.py",
            json.dumps(
                {
                    "proyek": str(proyek),
                    "sumber": "dtm",
                    "epsg": None,
                    "geoid": True,
                    "jarak": 5,
                    "desimal": 2,
                    "format": ["csv"],
                }
            ),
        ],
    )

    mod.main()

    assert jejak_koor == [
        ("proj", str(proyek), True),
        ("validasi", 32748),
        ("proses", "dtm", 32748, True),
    ]

    folder_out = proyek / "odm_studio" / "titik_tinggi"
    isi_folder = sorted(os.listdir(folder_out))
    # Hanya berkas CSV akhir yang dipublikasikan; DEM kerja perantara sudah terhapus
    assert isi_folder == ["titik_dtm_5m_EGM2008.csv"]

    keluaran = capsys.readouterr().out
    assert "[1/3]" in keluaran
    assert "[2/3]" in keluaran
    assert "[3/3]" in keluaran
    assert "Jumlah titik: 2, elevasi 12.50..15.25 m" in keluaran


def test_main_dem_kosong_galat_tanpa_publikasi(tmp_path, monkeypatch, capsys):
    """Bila tidak ada titik yang dihasilkan, main() memanggil galat dan tidak menerbitkan berkas."""
    mod = _muat_skrip_titik_tinggi("postproc_test_titik_empty")

    proyek = tmp_path / "Proyek_Kosong"
    dem_dir = proyek / "odm_dem"
    dem_dir.mkdir(parents=True)
    (dem_dir / "dsm.tif").write_bytes(b"FAKE_DEM")

    monkeypatch.setattr(mod, "_ekstrak_titik_tinggi", lambda path, jarak: [])
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "titik_tinggi.py",
            json.dumps(
                {
                    "proyek": str(proyek),
                    "sumber": "dsm",
                    "jarak": 10,
                    "format": ["csv"],
                }
            ),
        ],
    )

    with pytest.raises(SystemExit) as exc:
        mod.main()
    assert exc.value.code == 1
    assert "[ERROR]" in capsys.readouterr().out

    folder_out = proyek / "odm_studio" / "titik_tinggi"
    assert not os.path.exists(folder_out) or os.listdir(folder_out) == []
