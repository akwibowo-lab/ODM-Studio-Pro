"""
Skrip pascapemrosesan transformasi sistem koordinat (reproyeksi CRS horizontal
dan koreksi geoid EGM2008 opsional) di dalam container ODM.
Kompatibel dengan Python 3.8-3.12, GDAL 3.4-3.11, NumPy 1.23-2.3,
pyproj 3.3-3.7, dan PDAL 2.4-2.9.
Impor osgeo, pyproj, dan numpy dilakukan secara malas di dalam fungsi agar
modul dapat diimpor pada host tanpa pustaka geospasial terpasang.
"""

import json
import math
import os
import shutil
import subprocess
import sys

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

import umum

BERKAS_VALID = ("ortho", "dsm", "dtm", "pointcloud")
GEOID_BERKAS = ("dsm", "dtm", "pointcloud")
BATAS_RESIDU_GEOID = 0.02

INPUT_RELATIF = {
    "ortho": ("odm_orthophoto", "odm_orthophoto.tif"),
    "dsm": ("odm_dem", "dsm.tif"),
    "dtm": ("odm_dem", "dtm.tif"),
    "pointcloud": ("odm_georeferencing", "odm_georeferenced_model.laz"),
}


def nama_keluaran(jenis, epsg, geoid):
    """
    Membentuk nama berkas keluaran: <berkas>_EPSG<kode>[_EGM2008].tif / .laz.
    Koreksi geoid hanya berlaku untuk dsm, dtm, dan pointcloud.
    """
    ekst = ".laz" if jenis == "pointcloud" else ".tif"
    pakai_geoid = bool(geoid) and (jenis in GEOID_BERKAS)
    sufiks = "_EGM2008" if pakai_geoid else ""
    return "{}_EPSG{}{}{}".format(jenis, int(epsg), sufiks, ekst)


def validasi_params(params):
    """Memvalidasi parameter tugas dan mengembalikan (proyek, berkas, epsg, geoid)."""
    if not isinstance(params, dict):
        umum.galat("Parameter tugas harus berupa objek JSON.")

    proyek = params.get("proyek")
    if not isinstance(proyek, str) or not proyek.strip():
        umum.galat("Parameter 'proyek' tidak boleh kosong.")

    berkas_mentah = params.get("berkas")
    if not isinstance(berkas_mentah, (list, tuple)) or not berkas_mentah:
        umum.galat("Parameter 'berkas' harus berupa daftar yang tidak kosong.")

    berkas = []
    for item in berkas_mentah:
        if not isinstance(item, str) or item not in BERKAS_VALID:
            umum.galat(
                "Jenis berkas tidak dikenal: '{}'. Pilih dari {}.".format(
                    item, ", ".join(BERKAS_VALID)
                )
            )
        if item not in berkas:
            berkas.append(item)

    epsg = params.get("epsg")
    if isinstance(epsg, bool) or not isinstance(epsg, int):
        umum.galat("Parameter 'epsg' harus berupa bilangan bulat.")
    if epsg < 1024 or epsg > 999999:
        umum.galat("Kode EPSG tujuan di luar rentang valid (1024-999999): {}.".format(epsg))

    geoid = params.get("geoid", False)
    if not isinstance(geoid, bool):
        umum.galat("Parameter 'geoid' harus berupa boolean.")

    return proyek, berkas, epsg, geoid


def cocokkan_bidang_geoid(xs, ys, n_vals, x0, y0):
    """
    Mencocokkan undulasi geoid N sebagai bidang a + b*(X - x0) + c*(Y - y0)
    menggunakan metode kuadrat terkecil. Mengembalikan (a, b, c, residu_maks).
    """
    import numpy as np

    dx = np.asarray(xs, dtype=np.float64).ravel() - float(x0)
    dy = np.asarray(ys, dtype=np.float64).ravel() - float(y0)
    nv = np.asarray(n_vals, dtype=np.float64).ravel()

    if dx.size == 0 or dx.size != dy.size or dx.size != nv.size:
        raise ValueError("Ukuran larik xs, ys, dan n_vals harus sama dan tidak kosong.")

    mat_a = np.column_stack([np.ones_like(dx), dx, dy])
    koef, _, _, _ = np.linalg.lstsq(mat_a, nv, rcond=None)
    a = float(koef[0])
    b = float(koef[1])
    c = float(koef[2])

    prediksi = a + b * dx + c * dy
    residu_maks = float(np.max(np.abs(nv - prediksi)))
    return a, b, c, residu_maks


def ekspresi_assign_geoid(a, b, c, x0, y0):
    """
    Menyusun ekspresi PDAL filters.assign untuk mengurangi bidang undulasi
    N = a + b*(X - x0) + c*(Y - y0) dari nilai Z:
    Z = Z - a - b*(X - x0) - c*(Y - y0).
    """
    tanda_a = "-" if a >= 0.0 else "+"
    tanda_b = "-" if b >= 0.0 else "+"
    tanda_c = "-" if c >= 0.0 else "+"
    geser_x = "- {:.6f}".format(x0) if x0 >= 0.0 else "+ {:.6f}".format(abs(x0))
    geser_y = "- {:.6f}".format(y0) if y0 >= 0.0 else "+ {:.6f}".format(abs(y0))

    return "Z = Z {} {:.6f} {} {:.12f} * (X {}) {} {:.12f} * (Y {})".format(
        tanda_a,
        abs(float(a)),
        tanda_b,
        abs(float(b)),
        geser_x,
        tanda_c,
        abs(float(c)),
        geser_y,
    )


def _format_nodata(nilai):
    """Memformat nilai nodata untuk argumen baris perintah gdalwarp."""
    if isinstance(nilai, float) and math.isnan(nilai):
        return "nan"
    return repr(nilai)


def bangun_perintah_gdalwarp(src_path, dst_path, epsg, jenis, nodata=None, is_float=None):
    """
    Merakit daftar argumen gdalwarp untuk raster (ortho, dsm, dtm).
    - DEM float memakai PREDICTOR=3 dan mempertahankan nodata.
    - Ortho memakai PREDICTOR=2, mempertahankan band dan alpha tanpa menambah alpha baru.
    """
    adalah_dem = jenis in ("dsm", "dtm")
    if is_float is None:
        is_float = adalah_dem
    predictor = "3" if (adalah_dem and is_float) else "2"

    cmd = [
        "gdalwarp",
        "-overwrite",
        "-t_srs",
        "EPSG:{}".format(int(epsg)),
        "-r",
        "bilinear",
        "-multi",
        "-wo",
        "NUM_THREADS=ALL_CPUS",
        "-co",
        "COMPRESS=DEFLATE",
        "-co",
        "TILED=YES",
        "-co",
        "BIGTIFF=IF_SAFER",
        "-co",
        "PREDICTOR={}".format(predictor),
    ]

    if adalah_dem and nodata is not None:
        teks_nd = _format_nodata(nodata)
        cmd.extend(["-srcnodata", teks_nd, "-dstnodata", teks_nd])

    cmd.extend([str(src_path), str(dst_path)])
    return cmd


def bangun_pipeline_pdal(src_path, dst_path, epsg, bidang_geoid=None):
    """
    Merakit objek JSON pipeline PDAL untuk reproyeksi point cloud LAZ.
    Bila bidang_geoid diberikan sebagai (a, b, c, x0, y0), tahap filters.assign
    disisipkan sebelum filters.reprojection untuk mengurangi geoid pada Z.
    """
    tahapan = [
        {
            "type": "readers.las",
            "filename": str(src_path),
        }
    ]

    if bidang_geoid is not None:
        a, b, c, x0, y0 = bidang_geoid
        tahapan.append(
            {
                "type": "filters.assign",
                "value": ekspresi_assign_geoid(a, b, c, x0, y0),
            }
        )

    tahapan.append(
        {
            "type": "filters.reprojection",
            "out_srs": "EPSG:{}".format(int(epsg)),
        }
    )

    tahapan.append(
        {
            "type": "writers.las",
            "filename": str(dst_path),
            "compression": "laszip",
            "offset_x": "auto",
            "offset_y": "auto",
            "offset_z": "auto",
            "scale_x": 0.001,
            "scale_y": 0.001,
            "scale_z": 0.001,
        }
    )

    return {"pipeline": tahapan}


def parse_ringkasan_pdal(data):
    """
    Mengekstrak ((xmin, ymin, xmax, ymax), srs_text) dari dict hasil 'pdal info --summary'.
    Mengembalikan (extent_atau_None, srs_atau_None).
    """
    if not isinstance(data, dict):
        return None, None

    ringkasan = data.get("summary")
    if not isinstance(ringkasan, dict):
        return None, None

    bounds = ringkasan.get("bounds")
    extent = None
    if isinstance(bounds, dict):
        if all(k in bounds for k in ("minx", "maxx", "miny", "maxy")):
            try:
                extent = (
                    float(bounds["minx"]),
                    float(bounds["miny"]),
                    float(bounds["maxx"]),
                    float(bounds["maxy"]),
                )
            except (TypeError, ValueError):
                extent = None
        elif isinstance(bounds.get("X"), dict) and isinstance(bounds.get("Y"), dict):
            try:
                extent = (
                    float(bounds["X"]["min"]),
                    float(bounds["Y"]["min"]),
                    float(bounds["X"]["max"]),
                    float(bounds["Y"]["max"]),
                )
            except (KeyError, TypeError, ValueError):
                extent = None

    srs_text = None
    srs_obj = ringkasan.get("srs")
    if isinstance(srs_obj, dict):
        for kunci in ("horizontal", "wkt", "compoundwkt", "proj4", "prettywkt"):
            nilai = srs_obj.get(kunci)
            if isinstance(nilai, str) and nilai.strip():
                srs_text = nilai.strip()
                break
    elif isinstance(srs_obj, str) and srs_obj.strip():
        srs_text = srs_obj.strip()

    return extent, srs_text


def _siapkan_lingkungan_proj(proyek, aktifkan_jaringan):
    """
    Menyiapkan variabel lingkungan PROJ (termasuk direktori cache dapat tulis)
    SEBELUM modul pyproj diimpor pertama kali.
    """
    cache_dir = os.path.join(proyek, "odm_studio", ".cache_proj")
    os.makedirs(cache_dir, exist_ok=True)
    os.environ["PROJ_USER_WRITABLE_DIRECTORY"] = cache_dir
    if aktifkan_jaringan:
        os.environ["PROJ_NETWORK"] = "ON"


def _adalah_satuan_meter(crs_obj):
    """Memeriksa apakah dua sumbu horizontal CRS memakai satuan meter."""
    axis_info = getattr(crs_obj, "axis_info", None)
    if not axis_info or len(axis_info) < 2:
        return False
    for axis in axis_info[:2]:
        nama = (getattr(axis, "unit_name", "") or "").strip().lower()
        faktor = getattr(axis, "unit_conversion_factor", None)
        if nama not in ("metre", "meter", "m"):
            return False
        if faktor is not None and abs(float(faktor) - 1.0) > 1e-9:
            return False
    return True


def _validasi_crs_tujuan(epsg):
    """Memastikan EPSG tujuan adalah CRS terproyeksi (projected) dengan satuan meter."""
    from pyproj import CRS

    try:
        crs_tujuan = CRS.from_epsg(int(epsg))
    except Exception as exc:
        umum.galat("CRS tujuan EPSG:{} tidak dikenali: {}".format(epsg, exc))

    if not crs_tujuan.is_projected:
        umum.galat(
            "CRS tujuan EPSG:{} harus berupa sistem koordinat terproyeksi (projected).".format(
                epsg
            )
        )
    if not _adalah_satuan_meter(crs_tujuan):
        umum.galat(
            "CRS tujuan EPSG:{} harus menggunakan satuan meter.".format(epsg)
        )


def _hitung_bidang_geoid(src_crs_input, extent):
    """
    Menghitung undulasi geoid EGM2008 pada grid 11x11 di cakupan CRS sumber,
    mencocokkan bidang a + b*(X - x0) + c*(Y - y0), mencetak N pusat serta
    residu maksimum, dan menghentikan proses bila gagal atau residu > 0.02 m.
    """
    import numpy as np
    import pyproj
    from pyproj import CRS, Transformer

    pyproj.network.set_network_enabled(True)

    xmin, ymin, xmax, ymax = extent
    x0 = 0.5 * (xmin + xmax)
    y0 = 0.5 * (ymin + ymax)

    xs_1d = np.linspace(xmin, xmax, 11, dtype=np.float64)
    ys_1d = np.linspace(ymin, ymax, 11, dtype=np.float64)
    gx, gy = np.meshgrid(xs_1d, ys_1d)
    gx_flat = gx.ravel()
    gy_flat = gy.ravel()

    try:
        src_crs = CRS.from_user_input(src_crs_input)
        src_crs_2d = src_crs.to_2d() if hasattr(src_crs, "to_2d") else src_crs
        t_ke_wgs84 = Transformer.from_crs(src_crs_2d, "EPSG:4326", always_xy=True)
        lons, lats = t_ke_wgs84.transform(gx_flat, gy_flat, errcheck=True)
    except Exception as exc:
        umum.galat("Gagal mengubah cakupan sumber ke WGS 84 untuk perhitungan geoid: {}".format(exc))

    try:
        t_geoid = Transformer.from_crs(
            "EPSG:4979",
            "EPSG:4326+3855",
            always_xy=True,
            allow_ballpark=False,
        )
        h_ref = np.full(gx_flat.shape, 100.0, dtype=np.float64)
        _, _, z_out = t_geoid.transform(lons, lats, h_ref, errcheck=True)
        z_arr = np.asarray(z_out, dtype=np.float64)
    except Exception as exc:
        umum.galat(
            "Gagal menghitung undulasi geoid EGM2008 ({}). "
            "Grid EGM2008 memerlukan koneksi internet pada penggunaan pertama untuk mengunduh berkas grid.".format(
                exc
            )
        )

    if not np.all(np.isfinite(z_arr)):
        umum.galat(
            "Hasil undulasi geoid EGM2008 tidak valid (non-finite). "
            "Grid EGM2008 memerlukan koneksi internet pada penggunaan pertama untuk mengunduh berkas grid."
        )

    n_vals = 100.0 - z_arr
    a, b, c, residu_maks = cocokkan_bidang_geoid(gx_flat, gy_flat, n_vals, x0, y0)
    umum.info(
        "Geoid EGM2008: undulasi N di pusat = {:.4f} m, residu maksimum = {:.4f} m".format(
            a, residu_maks
        )
    )

    if residu_maks > BATAS_RESIDU_GEOID:
        umum.galat(
            "Residu aproksimasi bidang geoid EGM2008 terlalu besar ({:.4f} m > {:.2f} m); "
            "cakupan area terlalu luas.".format(residu_maks, BATAS_RESIDU_GEOID)
        )

    return a, b, c, x0, y0, residu_maks


def _ekstent_raster(ds):
    """Menghitung (xmin, ymin, xmax, ymax) dari GeoTransform dataset GDAL."""
    gt = ds.GetGeoTransform()
    lebar = ds.RasterXSize
    tinggi = ds.RasterYSize
    sudut = (
        (0.0, 0.0),
        (float(lebar), 0.0),
        (0.0, float(tinggi)),
        (float(lebar), float(tinggi)),
    )
    xs = [gt[0] + kol * gt[1] + bar * gt[2] for kol, bar in sudut]
    ys = [gt[3] + kol * gt[4] + bar * gt[5] for kol, bar in sudut]
    return (min(xs), min(ys), max(xs), max(ys))


def _kurangi_geoid_dem(src_path, dst_path, a, b, c, x0, y0):
    """
    Mengurangi bidang geoid a + b*(X - x0) + c*(Y - y0) dari DEM secara per-blok
    memakai osgeo.gdal dan numpy sambil mempertahankan piksel nodata.
    """
    import numpy as np
    from osgeo import gdal

    gdal.UseExceptions()

    try:
        src_ds = gdal.Open(src_path, gdal.GA_ReadOnly)
    except Exception as exc:
        umum.galat("Gagal membuka DEM sumber '{}': {}".format(src_path, exc))
    if src_ds is None:
        umum.galat("Gagal membuka DEM sumber: {}".format(src_path))

    dst_ds = None
    try:
        band = src_ds.GetRasterBand(1)
        lebar = src_ds.RasterXSize
        tinggi = src_ds.RasterYSize
        gt = src_ds.GetGeoTransform()
        proj = src_ds.GetProjection()
        nodata = band.GetNoDataValue()
        src_dtype = band.DataType

        if src_dtype == gdal.GDT_Float64:
            out_gdal_dtype = gdal.GDT_Float64
            out_np_dtype = np.float64
        else:
            out_gdal_dtype = gdal.GDT_Float32
            out_np_dtype = np.float32

        driver = gdal.GetDriverByName("GTiff")
        dst_ds = driver.Create(
            dst_path,
            lebar,
            tinggi,
            1,
            out_gdal_dtype,
            options=["TILED=YES", "COMPRESS=DEFLATE", "BIGTIFF=IF_SAFER"],
        )
        if dst_ds is None:
            umum.galat("Gagal membuat berkas DEM sementara: {}".format(dst_path))

        dst_ds.SetGeoTransform(gt)
        if proj:
            dst_ds.SetProjection(proj)
        out_band = dst_ds.GetRasterBand(1)
        if nodata is not None:
            out_band.SetNoDataValue(nodata)

        bx, by = band.GetBlockSize()
        step_x = bx if (bx and 64 <= bx <= 1024) else min(lebar, 512)
        step_y = by if (by and 64 <= by <= 1024) else min(tinggi, 512)

        nd_is_nan = (nodata is not None) and isinstance(nodata, float) and math.isnan(nodata)

        for yoff in range(0, tinggi, step_y):
            ysize = min(step_y, tinggi - yoff)
            rows = np.arange(yoff, yoff + ysize, dtype=np.float64) + 0.5
            for xoff in range(0, lebar, step_x):
                xsize = min(step_x, lebar - xoff)
                cols = np.arange(xoff, xoff + xsize, dtype=np.float64) + 0.5

                arr = band.ReadAsArray(xoff, yoff, xsize, ysize)
                if arr is None:
                    umum.galat("Gagal membaca blok raster pada ({}, {}).".format(xoff, yoff))

                if nodata is None:
                    valid = np.isfinite(arr)
                elif nd_is_nan:
                    valid = ~np.isnan(arr)
                else:
                    if arr.dtype == np.float32:
                        nd_cmp = np.float32(nodata)
                    else:
                        nd_cmp = nodata
                    valid = (arr != nd_cmp) & np.isfinite(arr)

                out_arr = arr.astype(out_np_dtype, copy=True)
                if np.any(valid):
                    x_grid = gt[0] + cols[None, :] * gt[1] + rows[:, None] * gt[2]
                    y_grid = gt[3] + cols[None, :] * gt[4] + rows[:, None] * gt[5]
                    n_block = a + b * (x_grid - x0) + c * (y_grid - y0)
                    dikoreksi = arr[valid].astype(np.float64) - n_block[valid]
                    out_arr[valid] = dikoreksi.astype(out_np_dtype)

                out_band.WriteArray(out_arr, xoff, yoff)

        dst_ds.FlushCache()
    except SystemExit:
        raise
    except Exception as exc:
        umum.galat("Gagal menerapkan koreksi geoid pada DEM '{}': {}".format(src_path, exc))
    finally:
        dst_ds = None
        src_ds = None


def _tulis_tag_tinggi_egm2008(tif_path):
    """Menulis tag metadata TINGGI=EGM2008 pada raster keluaran tanpa menyematkan CRS vertikal."""
    from osgeo import gdal

    gdal.UseExceptions()
    ds = None
    try:
        ds = gdal.Open(tif_path, gdal.GA_Update)
        if ds is None:
            umum.galat("Gagal membuka raster keluaran untuk menulis metadata: {}".format(tif_path))
        ds.SetMetadataItem("TINGGI", "EGM2008")
        ds.FlushCache()
    except SystemExit:
        raise
    except Exception as exc:
        umum.galat("Gagal menulis metadata TINGGI=EGM2008 pada '{}': {}".format(tif_path, exc))
    finally:
        ds = None


def _proses_raster(jenis, src_path, dst_path, epsg, geoid, tmp_dir):
    """Memproses reproyeksi satu berkas raster (ortho, dsm, atau dtm)."""
    from osgeo import gdal

    gdal.UseExceptions()
    adalah_dem = jenis in ("dsm", "dtm")
    pakai_geoid = bool(geoid) and adalah_dem

    nodata = None
    is_float = False
    extent = None
    src_proj = ""

    if adalah_dem:
        ds = None
        try:
            ds = gdal.Open(src_path, gdal.GA_ReadOnly)
            if ds is None:
                umum.galat("Gagal membuka berkas raster sumber: {}".format(src_path))
            band = ds.GetRasterBand(1)
            nodata = band.GetNoDataValue()
            is_float = band.DataType in (gdal.GDT_Float32, gdal.GDT_Float64)
            if pakai_geoid:
                extent = _ekstent_raster(ds)
                src_proj = ds.GetProjection()
        except SystemExit:
            raise
        except Exception as exc:
            umum.galat("Gagal membaca informasi DEM sumber '{}': {}".format(src_path, exc))
        finally:
            ds = None

    sumber_warp = src_path
    berkas_antara = None
    try:
        if pakai_geoid:
            if not src_proj or not src_proj.strip():
                umum.galat("CRS sumber pada '{}' tidak ditemukan.".format(src_path))
            a, b, c, x0, y0, _ = _hitung_bidang_geoid(src_proj, extent)
            berkas_antara = os.path.join(tmp_dir, "_geoid_{}.tif".format(jenis))
            _kurangi_geoid_dem(src_path, berkas_antara, a, b, c, x0, y0)
            sumber_warp = berkas_antara
            is_float = True

        cmd = bangun_perintah_gdalwarp(
            sumber_warp,
            dst_path,
            epsg,
            jenis,
            nodata=nodata,
            is_float=is_float,
        )
        umum.jalankan(cmd)

        if pakai_geoid:
            _tulis_tag_tinggi_egm2008(dst_path)
    finally:
        if berkas_antara and os.path.exists(berkas_antara):
            try:
                os.remove(berkas_antara)
            except OSError:
                pass


def _info_pointcloud(src_path):
    """Membaca cakupan dan CRS sumber point cloud melalui 'pdal info --summary'."""
    try:
        hasil = subprocess.run(
            ["pdal", "info", "--summary", src_path],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
            timeout=120,
        )
    except Exception as exc:
        umum.galat("Gagal menjalankan 'pdal info --summary': {}".format(exc))

    if hasil.returncode != 0:
        pesan = (hasil.stderr or hasil.stdout or "").strip()
        umum.galat("Gagal membaca ringkasan point cloud: {}".format(pesan))

    try:
        data = json.loads(hasil.stdout)
    except Exception as exc:
        umum.galat("Keluaran 'pdal info --summary' bukan JSON valid: {}".format(exc))

    extent, srs_text = parse_ringkasan_pdal(data)

    if not srs_text:
        try:
            hasil_meta = subprocess.run(
                ["pdal", "info", "--metadata", src_path],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                universal_newlines=True,
                timeout=120,
            )
            if hasil_meta.returncode == 0:
                meta_json = json.loads(hasil_meta.stdout)
                meta = meta_json.get("metadata") or {}
                if isinstance(meta.get("spatialreference"), str) and meta["spatialreference"].strip():
                    srs_text = meta["spatialreference"].strip()
                elif isinstance(meta.get("srs"), dict):
                    for kunci in ("horizontal", "wkt", "compoundwkt", "proj4"):
                        val = meta["srs"].get(kunci)
                        if isinstance(val, str) and val.strip():
                            srs_text = val.strip()
                            break
        except Exception:
            pass

    if extent is None:
        umum.galat("Cakupan (bounds) point cloud sumber tidak ditemukan.")
    if not srs_text:
        umum.galat("CRS sumber pada point cloud tidak ditemukan.")

    return extent, srs_text


def _proses_pointcloud(src_path, dst_path, epsg, geoid, tmp_dir):
    """Memproses reproyeksi (dan koreksi geoid opsional) satu point cloud LAZ memakai PDAL."""
    bidang_geoid = None
    if geoid:
        extent, srs_text = _info_pointcloud(src_path)
        a, b, c, x0, y0, _ = _hitung_bidang_geoid(srs_text, extent)
        bidang_geoid = (a, b, c, x0, y0)

    pipeline = bangun_pipeline_pdal(src_path, dst_path, epsg, bidang_geoid=bidang_geoid)
    jalur_pipeline = os.path.join(tmp_dir, "_pdal_pipeline.json")
    try:
        with open(jalur_pipeline, "w", encoding="utf-8") as f:
            json.dump(pipeline, f, indent=2, ensure_ascii=True)
        umum.jalankan(["pdal", "pipeline", jalur_pipeline])
    finally:
        if os.path.exists(jalur_pipeline):
            try:
                os.remove(jalur_pipeline)
            except OSError:
                pass


def main():
    """Titik masuk utama skrip transformasi sistem koordinat."""
    params = umum.baca_params()
    proyek, berkas, epsg, geoid = validasi_params(params)

    # Periksa seluruh berkas masukan sebelum memproses apa pun
    daftar_masukan = []
    for jenis in berkas:
        jalur_masuk = os.path.join(proyek, *INPUT_RELATIF[jenis])
        if not os.path.isfile(jalur_masuk) or os.path.getsize(jalur_masuk) <= 0:
            umum.galat(
                "Berkas masukan '{}' tidak ditemukan atau kosong: {}".format(
                    jenis, jalur_masuk
                )
            )
        daftar_masukan.append((jenis, jalur_masuk))

    if "pointcloud" in berkas and shutil.which("pdal") is None:
        umum.galat(
            "Perintah 'pdal' tidak tersedia di dalam container untuk memproses point cloud."
        )

    perlu_geoid = geoid and any(j in GEOID_BERKAS for j in berkas)
    _siapkan_lingkungan_proj(proyek, aktifkan_jaringan=perlu_geoid)
    _validasi_crs_tujuan(epsg)

    folder_keluaran = os.path.join(proyek, "odm_studio", "koordinat")
    total = len(daftar_masukan)

    with umum.hasil_sementara(folder_keluaran) as tmp_dir:
        for indeks, (jenis, jalur_masuk) in enumerate(daftar_masukan, 1):
            nama_out = nama_keluaran(jenis, epsg, geoid)
            jalur_out = os.path.join(tmp_dir, nama_out)
            pakai_geoid = geoid and (jenis in GEOID_BERKAS)
            umum.info(
                "[{}/{}] Mengonversi {} ke EPSG:{}{} -> {}".format(
                    indeks,
                    total,
                    jenis,
                    epsg,
                    " + EGM2008" if pakai_geoid else "",
                    nama_out,
                )
            )
            if jenis == "pointcloud":
                _proses_pointcloud(jalur_masuk, jalur_out, epsg, pakai_geoid, tmp_dir)
            else:
                _proses_raster(jenis, jalur_masuk, jalur_out, epsg, pakai_geoid, tmp_dir)

    umum.info(
        "Selesai mengonversi {} berkas ke {}.".format(total, folder_keluaran)
    )


if __name__ == "__main__":
    main()
