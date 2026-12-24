"""
Skrip pascapemrosesan pembuatan garis kontur dari DEM (DTM/DSM) di dalam
container ODM. Mendukung reproyeksi CRS horizontal dan koreksi geoid EGM2008
opsional dengan memanfaatkan utilitas pada postproc_scripts/koordinat.py,
penghalusan DEM opsional, klasifikasi kontur indeks/biasa, serta ekspor ke
SHP, GeoJSON, DXF, KML, dan GPKG.

Kompatibel dengan Python 3.8-3.12, GDAL 3.4-3.11, dan NumPy 1.23-2.3.
Impor osgeo, pyproj, dan numpy dilakukan secara malas di dalam fungsi agar
modul dapat diimpor pada host tanpa pustaka geospasial terpasang.
"""

import importlib.util
import math
import os
import shutil
import sys
import tempfile

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

import umum

SUMBER_VALID = ("dtm", "dsm")
PENGHALUSAN_VALID = ("tidak", "sedang", "kuat")
FORMAT_VALID = ("shp", "geojson", "dxf", "kml", "gpkg")
BATAS_LEVEL_MAKS = 5000
JARAK_ISI_LUBANG_PX = 3
NAMA_LAYER_KONTUR = "kontur"

INPUT_RELATIF = {
    "dsm": ("odm_dem", "dsm.tif"),
    "dtm": ("odm_dem", "dtm.tif"),
}

EKSTENSI_FORMAT = {
    "shp": ".shp",
    "geojson": ".geojson",
    "dxf": ".dxf",
    "kml": ".kml",
    "gpkg": ".gpkg",
}


def format_angka(nilai):
    """
    Memformat bilangan interval atau elevasi tanpa angka nol berlebih di
    belakang koma (contoh: 1.0 -> '1', 0.5 -> '0.5', 0.25 -> '0.25').
    """
    val = float(nilai)
    if val == 0.0:
        return "0"
    teks = "{:.6f}".format(val).rstrip("0").rstrip(".")
    if not teks or teks in ("0", "-0"):
        teks = "{:.10f}".format(val).rstrip("0").rstrip(".")
    if teks in ("", "-0"):
        return "0"
    return teks


def sufiks_nama(epsg=None, geoid=False):
    """Membentuk sufiks nama keluaran: [_EPSG<kode>][_EGM2008]."""
    bagian = []
    if epsg is not None:
        bagian.append("_EPSG{}".format(int(epsg)))
    if geoid:
        bagian.append("_EGM2008")
    return "".join(bagian)


def nama_dasar(sumber, interval, epsg=None, geoid=False):
    """Membentuk nama dasar keluaran: kontur_<sumber>_<interval>m<sufiks>."""
    return "kontur_{}_{}m{}".format(
        sumber,
        format_angka(interval),
        sufiks_nama(epsg=epsg, geoid=geoid),
    )


def nama_berkas_keluaran(dasar, fmt):
    """Mengembalikan nama berkas lengkap untuk format keluaran yang diminta."""
    if fmt not in EKSTENSI_FORMAT:
        raise ValueError("Format keluaran tidak dikenal: '{}'".format(fmt))
    return "{}{}".format(dasar, EKSTENSI_FORMAT[fmt])


def validasi_params(params):
    """
    Memvalidasi seluruh parameter tugas kontur dan mengembalikan dict terstruktur.
    Memanggil umum.galat() bila terdapat parameter tidak valid.
    """
    if not isinstance(params, dict):
        umum.galat("Parameter tugas harus berupa objek JSON.")

    proyek = params.get("proyek")
    if not isinstance(proyek, str) or not proyek.strip():
        umum.galat("Parameter 'proyek' tidak boleh kosong.")

    sumber = params.get("sumber")
    if not isinstance(sumber, str) or sumber not in SUMBER_VALID:
        umum.galat(
            "Parameter 'sumber' tidak valid: '{}'. Pilih dari {}.".format(
                sumber, ", ".join(SUMBER_VALID)
            )
        )

    epsg = params.get("epsg", None)
    if epsg is not None:
        if isinstance(epsg, bool) or not isinstance(epsg, int):
            umum.galat("Parameter 'epsg' harus berupa bilangan bulat atau null.")
        if epsg < 1024 or epsg > 999999:
            umum.galat(
                "Kode EPSG tujuan di luar rentang valid (1024-999999): {}.".format(epsg)
            )

    geoid = params.get("geoid", False)
    if not isinstance(geoid, bool):
        umum.galat("Parameter 'geoid' harus berupa boolean.")

    interval_mentah = params.get("interval")
    if (
        isinstance(interval_mentah, bool)
        or not isinstance(interval_mentah, (int, float))
    ):
        umum.galat("Parameter 'interval' harus berupa angka lebih besar dari 0.")
    interval = float(interval_mentah)
    if not math.isfinite(interval) or interval <= 0.0:
        umum.galat("Parameter 'interval' harus berupa bilangan terbatas lebih besar dari 0.")

    offset_mentah = params.get("offset", 0.0)
    if (
        isinstance(offset_mentah, bool)
        or not isinstance(offset_mentah, (int, float))
    ):
        umum.galat("Parameter 'offset' harus berupa angka.")
    offset = float(offset_mentah)
    if not math.isfinite(offset):
        umum.galat("Parameter 'offset' harus berupa bilangan terbatas.")

    indeks_tiap = params.get("indeks_tiap", 5)
    if isinstance(indeks_tiap, bool) or not isinstance(indeks_tiap, int):
        umum.galat("Parameter 'indeks_tiap' harus berupa bilangan bulat >= 0.")
    if indeks_tiap < 0:
        umum.galat("Parameter 'indeks_tiap' tidak boleh negatif: {}.".format(indeks_tiap))

    penghalusan = params.get("penghalusan", "tidak")
    if not isinstance(penghalusan, str) or penghalusan not in PENGHALUSAN_VALID:
        umum.galat(
            "Parameter 'penghalusan' tidak valid: '{}'. Pilih dari {}.".format(
                penghalusan, ", ".join(PENGHALUSAN_VALID)
            )
        )

    format_mentah = params.get("format")
    if not isinstance(format_mentah, (list, tuple)) or not format_mentah:
        umum.galat("Parameter 'format' harus berupa daftar yang tidak kosong.")

    daftar_format = []
    for item in format_mentah:
        if not isinstance(item, str) or item not in FORMAT_VALID:
            umum.galat(
                "Format keluaran tidak dikenal: '{}'. Pilih dari {}.".format(
                    item, ", ".join(FORMAT_VALID)
                )
            )
        if item not in daftar_format:
            daftar_format.append(item)

    return {
        "proyek": proyek,
        "sumber": sumber,
        "epsg": epsg,
        "geoid": geoid,
        "interval": interval,
        "offset": offset,
        "indeks_tiap": indeks_tiap,
        "penghalusan": penghalusan,
        "format": daftar_format,
    }


def resolusi_penghalusan(pixel, interval, penghalusan):
    """
    Menghitung resolusi target resampling penghalusan DEM (dalam satuan peta):
    - 'tidak'  -> None (tanpa penghalusan)
    - 'sedang' -> max(4 * pixel, interval / 2)
    - 'kuat'   -> max(8 * pixel, interval)
    """
    if penghalusan not in PENGHALUSAN_VALID:
        raise ValueError("Mode penghalusan tidak dikenal: '{}'".format(penghalusan))
    px = float(pixel)
    iv = float(interval)
    if not math.isfinite(px) or px <= 0.0:
        raise ValueError("Ukuran piksel harus lebih besar dari 0.")
    if not math.isfinite(iv) or iv <= 0.0:
        raise ValueError("Interval harus lebih besar dari 0.")

    if penghalusan == "tidak":
        return None
    if penghalusan == "sedang":
        return max(4.0 * px, iv / 2.0)
    return max(8.0 * px, iv)


def klasifikasi_elevasi(elev, interval, offset=0.0, indeks_tiap=5):
    """
    Merapikan nilai elevasi ke kisi offset + k * interval (dibulatkan 6 desimal)
    dan menentukan jenis garis kontur ('indeks' atau 'biasa').
    Berlaku akurat untuk elevasi negatif, offset non-nol, serta interval pecahan.
    """
    iv = float(interval)
    off = float(offset)
    k = int(round((float(elev) - off) / iv))
    elev_rapi = round(off + k * iv, 6)
    if elev_rapi == 0.0:
        elev_rapi = 0.0
    if indeks_tiap > 0 and (k % indeks_tiap == 0):
        jenis = "indeks"
    else:
        jenis = "biasa"
    return elev_rapi, jenis


def nama_layer_dxf(jenis):
    """Mengembalikan nama layer DXF sesuai jenis kontur."""
    return "KONTUR_INDEKS" if jenis == "indeks" else "KONTUR_BIASA"


def periksa_batas_level(z_min, z_max, interval, batas=BATAS_LEVEL_MAKS):
    """
    Memeriksa apakah DEM datar atau perkiraan jumlah level kontur melebihi batas.
    Memanggil umum.galat() bila DEM datar atau (z_max - z_min) / interval > batas.
    """
    if z_max <= z_min:
        umum.galat(
            "DEM bersifat datar (elevasi konstan {} m), tidak ada garis kontur yang dapat dibuat.".format(
                format_angka(z_min)
            )
        )
    jumlah_level = (float(z_max) - float(z_min)) / float(interval)
    if jumlah_level > float(batas):
        umum.galat(
            "Jumlah level kontur terlalu banyak ({:.0f} > {}); "
            "rentang elevasi {}..{} m terlalu lebar untuk interval {} m.".format(
                jumlah_level,
                int(batas),
                format_angka(z_min),
                format_angka(z_max),
                format_angka(interval),
            )
        )


def _format_nodata(nilai):
    """Memformat nilai nodata untuk argumen baris perintah gdalwarp."""
    if isinstance(nilai, float) and math.isnan(nilai):
        return "nan"
    return repr(nilai)


def bangun_perintah_penghalusan(src_path, dst_path, resolusi, nodata=None):
    """
    Merakit daftar argumen gdalwarp untuk resampling DEM dengan metode average
    ke resolusi target yang ditentukan.
    """
    teks_res = format_angka(resolusi)
    cmd = [
        "gdalwarp",
        "-overwrite",
        "-r",
        "average",
        "-tr",
        teks_res,
        teks_res,
        "-multi",
        "-wo",
        "NUM_THREADS=ALL_CPUS",
        "-co",
        "TILED=YES",
        "-co",
        "BIGTIFF=IF_SAFER",
    ]
    if nodata is not None:
        teks_nd = _format_nodata(nodata)
        cmd.extend(["-srcnodata", teks_nd, "-dstnodata", teks_nd])
    cmd.extend([str(src_path), str(dst_path)])
    return cmd


def bangun_perintah_kontur(dem_path, gpkg_path, interval, offset=0.0):
    """
    Merakit daftar argumen gdal_contour untuk menghasilkan garis kontur 3D
    (LineString Z) ke berkas GPKG sementara dengan layer 'kontur' dan atribut 'ELEV'.
    """
    return [
        "gdal_contour",
        "-a",
        "ELEV",
        "-i",
        format_angka(interval),
        "-off",
        format_angka(offset),
        "-3d",
        "-f",
        "GPKG",
        "-nln",
        NAMA_LAYER_KONTUR,
        str(dem_path),
        str(gpkg_path),
    ]


def bangun_perintah_ekspor_gpkg(src_gpkg, dst_gpkg):
    """Merakit perintah ogr2ogr untuk ekspor kontur ke GPKG dalam CRS kerja."""
    return [
        "ogr2ogr",
        "-f",
        "GPKG",
        "-nln",
        NAMA_LAYER_KONTUR,
        str(dst_gpkg),
        str(src_gpkg),
        NAMA_LAYER_KONTUR,
    ]


def bangun_perintah_ekspor_shp(src_gpkg, dst_shp):
    """Merakit perintah ogr2ogr untuk ekspor kontur ke ESRI Shapefile UTF-8."""
    return [
        "ogr2ogr",
        "-f",
        "ESRI Shapefile",
        "-lco",
        "ENCODING=UTF-8",
        str(dst_shp),
        str(src_gpkg),
        NAMA_LAYER_KONTUR,
    ]


def bangun_perintah_ekspor_geojson(src_gpkg, dst_geojson):
    """Merakit perintah ogr2ogr untuk ekspor kontur ke GeoJSON RFC 7946 (7 desimal)."""
    return [
        "ogr2ogr",
        "-f",
        "GeoJSON",
        "-t_srs",
        "EPSG:4326",
        "-lco",
        "RFC7946=YES",
        "-lco",
        "COORDINATE_PRECISION=7",
        str(dst_geojson),
        str(src_gpkg),
        NAMA_LAYER_KONTUR,
    ]


def format_ringkasan(jumlah, jumlah_indeks, elev_min, elev_max):
    """Menyusun baris ringkasan akhir hasil pembuatan kontur."""
    return "Jumlah kontur: {} (indeks {}), elevasi {}..{} m".format(
        int(jumlah),
        int(jumlah_indeks),
        format_angka(elev_min),
        format_angka(elev_max),
    )


def _muat_modul_koordinat():
    """
    Memuat modul postproc_scripts/koordinat.py yang berada di folder yang sama
    tanpa bentrok dengan modul koordinat.py di sisi host.
    """
    jalur_koord = os.path.join(_SCRIPT_DIR, "koordinat.py")
    mod_ada = sys.modules.get("koordinat")
    if mod_ada is not None:
        berkas_mod = getattr(mod_ada, "__file__", None)
        if berkas_mod and os.path.abspath(berkas_mod) == os.path.abspath(jalur_koord):
            return mod_ada
        if hasattr(mod_ada, "_proses_raster") and hasattr(mod_ada, "_validasi_crs_tujuan"):
            return mod_ada

    spec = importlib.util.spec_from_file_location("_postproc_koordinat", jalur_koord)
    if spec is None or spec.loader is None:
        umum.galat("Gagal memuat modul koordinat: {}".format(jalur_koord))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _baca_epsg_sumber(src_path):
    """Membaca kode EPSG horizontal dari DEM sumber untuk keperluan koreksi geoid."""
    from osgeo import gdal, osr
    from pyproj import CRS

    gdal.UseExceptions()
    ds = None
    try:
        ds = gdal.Open(src_path, gdal.GA_ReadOnly)
        if ds is None:
            umum.galat("Gagal membuka DEM sumber: {}".format(src_path))
        wkt = ds.GetProjection()
    except SystemExit:
        raise
    except Exception as exc:
        umum.galat("Gagal membaca CRS DEM sumber '{}': {}".format(src_path, exc))
    finally:
        ds = None

    if not wkt or not wkt.strip():
        umum.galat("CRS pada DEM sumber tidak ditemukan: {}".format(src_path))

    try:
        crs = CRS.from_user_input(wkt)
        crs_2d = crs.to_2d() if hasattr(crs, "to_2d") else crs
        kode = crs_2d.to_epsg()
        if kode is None:
            kode = crs_2d.to_epsg(min_confidence=70)
        if kode is not None:
            return int(kode)
    except Exception:
        pass

    try:
        srs = osr.SpatialReference()
        srs.ImportFromWkt(wkt)
        srs.AutoIdentifyEPSG()
        for target in (None, "PROJCS", "GEOGCS"):
            auth = srs.GetAuthorityName(target)
            code = srs.GetAuthorityCode(target)
            if auth and auth.upper() == "EPSG" and code:
                return int(code)
    except Exception:
        pass

    umum.galat(
        "Kode EPSG CRS sumber tidak dapat dikenali secara otomatis; "
        "tentukan parameter 'epsg' secara eksplisit."
    )


def _analisis_dem(dem_path):
    """
    Membaca statistik valid (z_min, z_max), ukuran piksel, dan nilai nodata
    pada DEM secara per-blok. Memanggil umum.galat() bila DEM kosong/nodata
    atau tidak memiliki CRS.
    """
    import numpy as np
    from osgeo import gdal

    gdal.UseExceptions()
    ds = None
    try:
        ds = gdal.Open(dem_path, gdal.GA_ReadOnly)
        if ds is None:
            umum.galat("Gagal membuka berkas DEM: {}".format(dem_path))

        proj = ds.GetProjection()
        if not proj or not proj.strip():
            umum.galat("DEM tidak memiliki informasi sistem koordinat (CRS): {}".format(dem_path))

        gt = ds.GetGeoTransform()
        px_x = math.hypot(gt[1], gt[4])
        px_y = math.hypot(gt[2], gt[5])
        pixel = max(px_x, px_y)
        if not math.isfinite(pixel) or pixel <= 0.0:
            umum.galat("Resolusi piksel DEM tidak valid: {}".format(dem_path))

        band = ds.GetRasterBand(1)
        lebar = ds.RasterXSize
        tinggi = ds.RasterYSize
        nodata = band.GetNoDataValue()
        nd_is_nan = (
            nodata is not None
            and isinstance(nodata, float)
            and math.isnan(nodata)
        )

        bx, by = band.GetBlockSize()
        step_x = bx if (bx and 64 <= bx <= 1024) else min(lebar, 512)
        step_y = by if (by and 64 <= by <= 1024) else min(tinggi, 512)

        z_min = None
        z_max = None
        jumlah_valid = 0

        for yoff in range(0, tinggi, step_y):
            ysize = min(step_y, tinggi - yoff)
            for xoff in range(0, lebar, step_x):
                xsize = min(step_x, lebar - xoff)
                arr = band.ReadAsArray(xoff, yoff, xsize, ysize)
                if arr is None:
                    umum.galat("Gagal membaca blok DEM pada ({}, {}).".format(xoff, yoff))

                if nodata is None:
                    mask = np.isfinite(arr)
                elif nd_is_nan:
                    mask = ~np.isnan(arr)
                else:
                    nd_cmp = np.float32(nodata) if arr.dtype == np.float32 else nodata
                    mask = (arr != nd_cmp) & np.isfinite(arr)

                valid_vals = arr[mask]
                if valid_vals.size == 0:
                    continue

                jumlah_valid += int(valid_vals.size)
                b_min = float(np.min(valid_vals))
                b_max = float(np.max(valid_vals))
                if z_min is None or b_min < z_min:
                    z_min = b_min
                if z_max is None or b_max > z_max:
                    z_max = b_max
    except SystemExit:
        raise
    except Exception as exc:
        umum.galat("Gagal menganalisis DEM '{}': {}".format(dem_path, exc))
    finally:
        ds = None

    if jumlah_valid == 0 or z_min is None or z_max is None:
        umum.galat("DEM tidak memiliki piksel elevasi yang valid (seluruh piksel bernilai nodata).")

    return {
        "z_min": z_min,
        "z_max": z_max,
        "pixel": pixel,
        "nodata": nodata,
    }


def _haluskan_dem(src_path, dst_path, resolusi, nodata):
    """
    Menghaluskan DEM melalui resampling average ke resolusi target, lalu mengisi
    lubang kecil dengan gdal.FillNodata (jarak pencarian maksimum 3 piksel).
    """
    from osgeo import gdal

    cmd = bangun_perintah_penghalusan(src_path, dst_path, resolusi, nodata=nodata)
    umum.jalankan(cmd)

    gdal.UseExceptions()
    ds = None
    try:
        ds = gdal.Open(dst_path, gdal.GA_Update)
        if ds is None:
            umum.galat("Gagal membuka DEM hasil penghalusan: {}".format(dst_path))
        band = ds.GetRasterBand(1)
        rc = gdal.FillNodata(band, None, JARAK_ISI_LUBANG_PX, 0)
        if rc != 0:
            umum.galat("gdal.FillNodata gagal dengan kode {}.".format(rc))
        ds.FlushCache()
    except SystemExit:
        raise
    except Exception as exc:
        umum.galat("Gagal mengisi lubang kecil pada DEM hasil penghalusan: {}".format(exc))
    finally:
        ds = None


def _rapikan_z_geometri(geom, z_val):
    """Menyelaraskan nilai Z setiap vertex LineString/MultiLineString ke z_val."""
    if geom is None:
        return
    sub_count = geom.GetGeometryCount()
    if sub_count > 0:
        for idx in range(sub_count):
            _rapikan_z_geometri(geom.GetGeometryRef(idx), z_val)
        return
    n_pts = geom.GetPointCount()
    for idx in range(n_pts):
        geom.SetPoint(idx, geom.GetX(idx), geom.GetY(idx), z_val)


def _perbarui_atribut_kontur(gpkg_path, interval, offset, indeks_tiap):
    """
    Menambahkan atribut JENIS ('indeks'/'biasa'), merapikan atribut ELEV serta
    koordinat Z tiap vertex pada berkas GPKG sementara.
    Mengembalikan (jumlah_total, jumlah_indeks, elev_min, elev_max).
    """
    from osgeo import ogr

    ogr.UseExceptions()
    ds = None
    try:
        ds = ogr.Open(gpkg_path, 1)
        if ds is None:
            umum.galat("Gagal membuka GPKG kontur sementara: {}".format(gpkg_path))

        layer = ds.GetLayerByName(NAMA_LAYER_KONTUR)
        if layer is None:
            layer = ds.GetLayer(0)
        if layer is None:
            umum.galat("Layer '{}' tidak ditemukan pada GPKG sementara.".format(NAMA_LAYER_KONTUR))

        layer_defn = layer.GetLayerDefn()
        if layer_defn.GetFieldIndex("JENIS") < 0:
            field_jenis = ogr.FieldDefn("JENIS", ogr.OFTString)
            field_jenis.SetWidth(10)
            layer.CreateField(field_jenis)

        jumlah_total = 0
        jumlah_indeks = 0
        elev_min = None
        elev_max = None

        # Kumpulkan FID terlebih dahulu agar pembaruan tidak bentrok dengan kursor baca GPKG
        fids = []
        layer.ResetReading()
        for feat in layer:
            fids.append(feat.GetFID())
        layer.ResetReading()

        layer.StartTransaction()
        try:
            for fid in fids:
                feat = layer.GetFeature(fid)
                if feat is None:
                    continue
                geom = feat.GetGeometryRef()
                if geom is None or geom.IsEmpty():
                    feat = None
                    continue
                elev_asli = feat.GetField("ELEV")
                if elev_asli is None:
                    feat = None
                    continue
                elev_rapi, jenis = klasifikasi_elevasi(
                    elev_asli, interval, offset=offset, indeks_tiap=indeks_tiap
                )
                feat.SetField("ELEV", elev_rapi)
                feat.SetField("JENIS", jenis)
                _rapikan_z_geometri(geom, elev_rapi)
                feat.SetGeometry(geom)
                layer.SetFeature(feat)
                feat = None

                jumlah_total += 1
                if jenis == "indeks":
                    jumlah_indeks += 1
                if elev_min is None or elev_rapi < elev_min:
                    elev_min = elev_rapi
                if elev_max is None or elev_rapi > elev_max:
                    elev_max = elev_rapi
            layer.CommitTransaction()
        except Exception:
            try:
                layer.RollbackTransaction()
            except Exception:
                pass
            raise

        ds.FlushCache()
    except SystemExit:
        raise
    except Exception as exc:
        umum.galat("Gagal memproses atribut garis kontur: {}".format(exc))
    finally:
        ds = None

    if jumlah_total == 0 or elev_min is None or elev_max is None:
        umum.galat(
            "Tidak ada garis kontur yang dihasilkan dari DEM "
            "(area datar, kosong, atau rentang elevasi tidak melintasi level kontur)."
        )

    return jumlah_total, jumlah_indeks, elev_min, elev_max


def _ekspor_dxf(tmp_gpkg_path, dst_dxf):
    """
    Mengekspor garis kontur ke format DXF memakai OGR dengan atribut string
    Layer = KONTUR_INDEKS / KONTUR_BIASA serta koordinat Z asli pada tiap vertex.
    """
    from osgeo import ogr

    ogr.UseExceptions()
    if os.path.exists(dst_dxf):
        os.remove(dst_dxf)

    src_ds = None
    dst_ds = None
    try:
        src_ds = ogr.Open(tmp_gpkg_path, 0)
        if src_ds is None:
            umum.galat("Gagal membuka GPKG sementara untuk ekspor DXF: {}".format(tmp_gpkg_path))
        src_layer = src_ds.GetLayerByName(NAMA_LAYER_KONTUR)
        if src_layer is None:
            src_layer = src_ds.GetLayer(0)
        if src_layer is None:
            umum.galat("Layer kontur tidak ditemukan di GPKG sementara.")

        dxf_drv = ogr.GetDriverByName("DXF")
        if dxf_drv is None:
            umum.galat("Driver OGR DXF tidak tersedia di dalam container.")

        dst_ds = dxf_drv.CreateDataSource(dst_dxf)
        if dst_ds is None:
            umum.galat("Gagal membuat berkas DXF keluaran: {}".format(dst_dxf))

        src_srs = src_layer.GetSpatialRef()
        dst_layer = dst_ds.CreateLayer(
            "entities", srs=src_srs, geom_type=ogr.wkbLineString25D
        )
        if dst_layer is None:
            umum.galat("Gagal membuat layer DXF.")

        layer_defn = dst_layer.GetLayerDefn()
        if layer_defn.GetFieldIndex("Layer") < 0:
            dst_layer.CreateField(ogr.FieldDefn("Layer", ogr.OFTString))
            layer_defn = dst_layer.GetLayerDefn()

        src_layer.ResetReading()
        for feat in src_layer:
            geom = feat.GetGeometryRef()
            if geom is None or geom.IsEmpty():
                continue
            jenis = feat.GetField("JENIS") or "biasa"
            out_feat = ogr.Feature(layer_defn)
            out_feat.SetField("Layer", nama_layer_dxf(jenis))
            out_feat.SetGeometry(geom.Clone())
            dst_layer.CreateFeature(out_feat)
            out_feat = None

        dst_ds.FlushCache()
    except SystemExit:
        raise
    except Exception as exc:
        umum.galat("Gagal mengekspor DXF '{}': {}".format(dst_dxf, exc))
    finally:
        dst_ds = None
        src_ds = None


def _siapkan_srs_2d(src_srs, axis_strategy=None):
    """
    Menyalin SpatialReference untuk transformasi 2D dengan urutan sumbu GIS
    tradisional. Memanggil StripVertical() hanya bila metode tersedia agar
    tetap kompatibel dengan GDAL 3.4.
    """
    srs_2d = src_srs.Clone()
    strip_vertical = getattr(srs_2d, "StripVertical", None)
    if callable(strip_vertical):
        strip_vertical()
    if axis_strategy is not None:
        set_axis = getattr(srs_2d, "SetAxisMappingStrategy", None)
        if callable(set_axis):
            set_axis(axis_strategy)
    return srs_2d


def _ekspor_kml(tmp_gpkg_path, dst_kml):
    """
    Mengekspor garis kontur ke format KML 2.2 dalam EPSG:4326 dengan nama
    berupa teks elevasi serta altitudeMode clampToGround.
    """
    from xml.sax.saxutils import escape
    from osgeo import ogr, osr

    ogr.UseExceptions()
    if os.path.exists(dst_kml):
        os.remove(dst_kml)

    src_ds = None
    try:
        src_ds = ogr.Open(tmp_gpkg_path, 0)
        if src_ds is None:
            umum.galat("Gagal membuka GPKG sementara untuk ekspor KML: {}".format(tmp_gpkg_path))
        src_layer = src_ds.GetLayerByName(NAMA_LAYER_KONTUR)
        if src_layer is None:
            src_layer = src_ds.GetLayer(0)
        if src_layer is None:
            umum.galat("Layer kontur tidak ditemukan di GPKG sementara.")

        src_srs = src_layer.GetSpatialRef()
        if src_srs is None:
            umum.galat("CRS layer kontur tidak ditemukan untuk ekspor KML.")

        src_srs_2d = _siapkan_srs_2d(src_srs, osr.OAMS_TRADITIONAL_GIS_ORDER)

        dst_srs = osr.SpatialReference()
        dst_srs.ImportFromEPSG(4326)
        dst_srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)

        ct = osr.CoordinateTransformation(src_srs_2d, dst_srs)

        with open(dst_kml, "w", encoding="utf-8") as f:
            f.write('<?xml version="1.0" encoding="utf-8"?>\n')
            f.write('<kml xmlns="http://www.opengis.net/kml/2.2">\n')
            f.write('<Document id="root_doc">\n')
            f.write('<Schema name="kontur" id="kontur">\n')
            f.write('  <SimpleField name="ELEV" type="double"></SimpleField>\n')
            f.write('  <SimpleField name="JENIS" type="string"></SimpleField>\n')
            f.write('</Schema>\n')
            f.write('<Style id="kontur_indeks">\n')
            f.write('  <LineStyle><color>ff0055aa</color><width>2.0</width></LineStyle>\n')
            f.write('</Style>\n')
            f.write('<Style id="kontur_biasa">\n')
            f.write('  <LineStyle><color>ff4488cc</color><width>1.0</width></LineStyle>\n')
            f.write('</Style>\n')
            f.write('<Folder><name>{}</name>\n'.format(NAMA_LAYER_KONTUR))

            src_layer.ResetReading()
            for feat in src_layer:
                geom = feat.GetGeometryRef()
                if geom is None or geom.IsEmpty():
                    continue
                geom_wgs = geom.Clone()
                geom_wgs.Transform(ct)

                elev = feat.GetField("ELEV")
                jenis = feat.GetField("JENIS") or "biasa"
                nama_elev = format_angka(elev)
                style_id = "kontur_indeks" if jenis == "indeks" else "kontur_biasa"

                n_pts = geom_wgs.GetPointCount()
                if n_pts == 0 and geom_wgs.GetGeometryCount() > 0:
                    bagian = []
                    for idx_g in range(geom_wgs.GetGeometryCount()):
                        sub = geom_wgs.GetGeometryRef(idx_g)
                        coords = " ".join(
                            "{:.7f},{:.7f}".format(sub.GetX(i), sub.GetY(i))
                            for i in range(sub.GetPointCount())
                        )
                        if coords:
                            bagian.append(
                                "<LineString><altitudeMode>clampToGround</altitudeMode>"
                                "<coordinates>{}</coordinates></LineString>".format(coords)
                            )
                    geom_xml = "<MultiGeometry>{}</MultiGeometry>".format("".join(bagian))
                else:
                    coords = " ".join(
                        "{:.7f},{:.7f}".format(geom_wgs.GetX(i), geom_wgs.GetY(i))
                        for i in range(n_pts)
                    )
                    geom_xml = (
                        "<LineString><altitudeMode>clampToGround</altitudeMode>"
                        "<coordinates>{}</coordinates></LineString>".format(coords)
                    )

                f.write("  <Placemark>\n")
                f.write("    <name>{}</name>\n".format(escape(nama_elev)))
                f.write("    <styleUrl>#{}</styleUrl>\n".format(style_id))
                f.write('    <ExtendedData><SchemaData schemaUrl="#kontur">\n')
                f.write(
                    '      <SimpleData name="ELEV">{}</SimpleData>\n'.format(
                        escape(nama_elev)
                    )
                )
                f.write(
                    '      <SimpleData name="JENIS">{}</SimpleData>\n'.format(
                        escape(str(jenis))
                    )
                )
                f.write("    </SchemaData></ExtendedData>\n")
                f.write("    {}\n".format(geom_xml))
                f.write("  </Placemark>\n")

            f.write("</Folder>\n")
            f.write("</Document>\n")
            f.write("</kml>\n")
    except SystemExit:
        raise
    except Exception as exc:
        umum.galat("Gagal mengekspor KML '{}': {}".format(dst_kml, exc))
    finally:
        src_ds = None


def _ekspor_format(fmt, tmp_gpkg_path, dst_path, local_dir=None):
    """Mengekspor satu format keluaran dari GPKG kontur sementara."""
    if fmt == "gpkg":
        if local_dir:
            local_gpkg = os.path.join(
                local_dir, "_ekspor_{}".format(os.path.basename(dst_path))
            )
            if os.path.exists(local_gpkg):
                os.remove(local_gpkg)
            umum.jalankan(bangun_perintah_ekspor_gpkg(tmp_gpkg_path, local_gpkg))
            shutil.copyfile(local_gpkg, dst_path)
        else:
            umum.jalankan(bangun_perintah_ekspor_gpkg(tmp_gpkg_path, dst_path))
    elif fmt == "shp":
        umum.jalankan(bangun_perintah_ekspor_shp(tmp_gpkg_path, dst_path))
        cpg_path = os.path.splitext(dst_path)[0] + ".cpg"
        if not os.path.isfile(cpg_path):
            with open(cpg_path, "w", encoding="utf-8") as f:
                f.write("UTF-8")
    elif fmt == "geojson":
        umum.jalankan(bangun_perintah_ekspor_geojson(tmp_gpkg_path, dst_path))
    elif fmt == "dxf":
        _ekspor_dxf(tmp_gpkg_path, dst_path)
    elif fmt == "kml":
        _ekspor_kml(tmp_gpkg_path, dst_path)
    else:
        umum.galat("Format keluaran tidak didukung: '{}'".format(fmt))


def main():
    """Titik masuk utama skrip pembuatan garis kontur."""
    params = umum.baca_params()
    cfg = validasi_params(params)

    proyek = cfg["proyek"]
    sumber = cfg["sumber"]
    epsg = cfg["epsg"]
    geoid = cfg["geoid"]
    interval = cfg["interval"]
    offset = cfg["offset"]
    indeks_tiap = cfg["indeks_tiap"]
    penghalusan = cfg["penghalusan"]
    daftar_format = cfg["format"]

    jalur_sumber = os.path.join(proyek, *INPUT_RELATIF[sumber])
    if not os.path.isfile(jalur_sumber) or os.path.getsize(jalur_sumber) <= 0:
        umum.galat(
            "Berkas DEM sumber '{}' tidak ditemukan atau kosong: {}".format(
                sumber, jalur_sumber
            )
        )

    perlu_dem_kerja = (epsg is not None) or geoid
    koord = None
    epsg_kerja = epsg
    if perlu_dem_kerja:
        koord = _muat_modul_koordinat()
        koord._siapkan_lingkungan_proj(proyek, aktifkan_jaringan=geoid)
        if epsg_kerja is None:
            epsg_kerja = _baca_epsg_sumber(jalur_sumber)
        koord._validasi_crs_tujuan(epsg_kerja)

    dasar = nama_dasar(sumber, interval, epsg=epsg, geoid=geoid)
    folder_keluaran = os.path.join(proyek, "odm_studio", "kontur")

    total_langkah = (
        (1 if perlu_dem_kerja else 0)
        + (1 if penghalusan != "tidak" else 0)
        + 1
        + len(daftar_format)
    )
    langkah = 0

    with umum.hasil_sementara(folder_keluaran) as tmp_dir:
        work_dir = os.path.join(tmp_dir, "_kerja")
        local_dir = None
        try:
            os.makedirs(work_dir, exist_ok=True)
            local_dir = tempfile.mkdtemp(prefix="odmstudio_kontur_")

            dem_kerja = jalur_sumber
            if perlu_dem_kerja:
                langkah += 1
                label_crs = "EPSG:{}".format(epsg_kerja)
                if geoid:
                    label_crs += " + EGM2008"
                umum.info(
                    "[{}/{}] Menyiapkan DEM kerja {} ({})...".format(
                        langkah, total_langkah, sumber.upper(), label_crs
                    )
                )
                dem_kerja = os.path.join(work_dir, "_dem_kerja.tif")
                koord._proses_raster(
                    sumber, jalur_sumber, dem_kerja, epsg_kerja, geoid, work_dir
                )

            info_dem = _analisis_dem(dem_kerja)
            periksa_batas_level(info_dem["z_min"], info_dem["z_max"], interval)

            dem_kontur = dem_kerja
            if penghalusan != "tidak":
                res_target = resolusi_penghalusan(
                    info_dem["pixel"], interval, penghalusan
                )
                langkah += 1
                umum.info(
                    "[{}/{}] Menghaluskan DEM (mode {}, resolusi {} m)...".format(
                        langkah, total_langkah, penghalusan, format_angka(res_target)
                    )
                )
                dem_kontur = os.path.join(work_dir, "_dem_halus.tif")
                _haluskan_dem(dem_kerja, dem_kontur, res_target, info_dem["nodata"])

            langkah += 1
            umum.info(
                "[{}/{}] Membuat garis kontur (interval {} m, offset {} m)...".format(
                    langkah,
                    total_langkah,
                    format_angka(interval),
                    format_angka(offset),
                )
            )
            tmp_gpkg = os.path.join(local_dir, "_kontur_sementara.gpkg")
            if os.path.exists(tmp_gpkg):
                os.remove(tmp_gpkg)
            umum.jalankan(
                bangun_perintah_kontur(dem_kontur, tmp_gpkg, interval, offset=offset)
            )

            jumlah, jumlah_indeks, elev_min, elev_max = _perbarui_atribut_kontur(
                tmp_gpkg, interval, offset, indeks_tiap
            )

            for fmt in daftar_format:
                langkah += 1
                nama_out = nama_berkas_keluaran(dasar, fmt)
                jalur_out = os.path.join(tmp_dir, nama_out)
                umum.info(
                    "[{}/{}] Mengekspor format {} -> {}".format(
                        langkah, total_langkah, fmt.upper(), nama_out
                    )
                )
                _ekspor_format(fmt, tmp_gpkg, jalur_out, local_dir=local_dir)
        finally:
            if os.path.exists(work_dir):
                shutil.rmtree(work_dir, ignore_errors=True)
            if local_dir and os.path.exists(local_dir):
                shutil.rmtree(local_dir, ignore_errors=True)

    umum.info(format_ringkasan(jumlah, jumlah_indeks, elev_min, elev_max))


if __name__ == "__main__":
    main()
