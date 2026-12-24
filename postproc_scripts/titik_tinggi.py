"""
Skrip pascapemrosesan ekstraksi titik tinggi (spot heights) dari DEM (DTM/DSM)
ke format CSV dan/atau DXF di dalam container ODM.
Kompatibel dengan Python 3.8-3.12, GDAL 3.4-3.11, dan NumPy 1.23-2.3.
Impor osgeo, pyproj, dan numpy dilakukan secara malas di dalam fungsi agar
modul dapat diimpor pada host tanpa pustaka geospasial terpasang.
"""

import csv
import importlib.util
import math
import os
import sys

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

import umum

SUMBER_VALID = ("dtm", "dsm")
FORMAT_VALID = ("dxf", "csv")
BATAS_MAKS_TITIK = 200000
UKURAN_JENDELA_BARIS = 256
NAMA_LAYER_DXF = "TITIK_TINGGI"


def format_angka_jarak(nilai):
    """Memformat angka jarak tanpa nol di belakang koma dan tanpa notasi ilmiah."""
    angka = float(nilai)
    teks = "{:.10f}".format(angka).rstrip("0").rstrip(".")
    if not teks or teks in ("0", "-0"):
        return "{:g}".format(angka)
    if teks == "-0":
        return "0"
    return teks


def _format_bilangan(nilai, desimal):
    """Memformat bilangan titik mengambang dengan jumlah desimal tetap tanpa '-0'."""
    teks = "{:.{}f}".format(float(nilai), int(desimal))
    if teks.startswith("-") and float(teks) == 0.0:
        teks = teks[1:]
    return teks


def sufiks_keluaran(epsg, geoid):
    """Membentuk sufiks nama keluaran: _EPSG<kode> bila epsg diberikan, _EGM2008 bila geoid aktif."""
    bagian = []
    if epsg is not None:
        bagian.append("_EPSG{}".format(int(epsg)))
    if geoid:
        bagian.append("_EGM2008")
    return "".join(bagian)


def nama_dasar(sumber, jarak, epsg, geoid):
    """Membentuk nama dasar keluaran: titik_<sumber>_<jarak>m<sufiks>."""
    return "titik_{}_{}m{}".format(
        sumber,
        format_angka_jarak(jarak),
        sufiks_keluaran(epsg, geoid),
    )


def tinggi_teks_dxf(jarak):
    """Menghitung tinggi teks label elevasi DXF dalam satuan ground: max(0.5, jarak / 10)."""
    return max(0.5, float(jarak) / 10.0)


def geser_teks_dxf(jarak):
    """Menghitung pergeseran X label elevasi sedikit ke kanan dari titik tinggi."""
    tinggi = tinggi_teks_dxf(jarak)
    return min(0.5 * tinggi, 0.2 * float(jarak))


def gaya_label_dxf(teks_elevasi, tinggi_teks):
    """Menyusun string OGR_STYLE LABEL dengan tinggi teks dalam satuan ground (g)."""
    teks_aman = str(teks_elevasi).replace('"', '\\"')
    tinggi_str = format_angka_jarak(tinggi_teks)
    return 'LABEL(t:"{}",s:{}g,p:4)'.format(teks_aman, tinggi_str)


def validasi_params(params):
    """
    Memvalidasi parameter tugas titik tinggi dan mengembalikan tuple:
    (proyek, sumber, epsg, geoid, jarak, desimal, format_list).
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
                "Kode EPSG tujuan di luar rentang valid (1024-999999): {}.".format(
                    epsg
                )
            )

    geoid = params.get("geoid", False)
    if not isinstance(geoid, bool):
        umum.galat("Parameter 'geoid' harus berupa boolean.")

    jarak_mentah = params.get("jarak")
    if isinstance(jarak_mentah, bool) or not isinstance(jarak_mentah, (int, float)):
        umum.galat("Parameter 'jarak' harus berupa bilangan positif dalam meter.")
    jarak = float(jarak_mentah)
    if not math.isfinite(jarak) or jarak <= 0.0:
        umum.galat("Parameter 'jarak' harus lebih besar dari 0 meter.")

    desimal = params.get("desimal", 2)
    if isinstance(desimal, bool) or not isinstance(desimal, int) or not (0 <= desimal <= 3):
        umum.galat("Parameter 'desimal' harus berupa bilangan bulat 0 hingga 3.")

    format_mentah = params.get("format")
    if not isinstance(format_mentah, (list, tuple)) or not format_mentah:
        umum.galat("Parameter 'format' harus berupa daftar tidak kosong dari dxf dan/atau csv.")

    format_list = []
    for item in format_mentah:
        if not isinstance(item, str) or item not in FORMAT_VALID:
            umum.galat(
                "Format keluaran tidak dikenal: '{}'. Pilih dari {}.".format(
                    item, ", ".join(FORMAT_VALID)
                )
            )
        if item not in format_list:
            format_list.append(item)

    return proyek, sumber, epsg, geoid, jarak, desimal, format_list


def hitung_indeks_grid(gt, lebar, tinggi, jarak):
    """
    Menghitung rentang indeks kelipatan bulat jarak pada CRS kerja di dalam
    cakupan pusat piksel raster [0..lebar-1] x [0..tinggi-1].
    Mengembalikan (ix_min, ix_max, iy_min, iy_max).
    """
    if lebar < 2 or tinggi < 2:
        return (1, 0, 1, 0)

    gt0, gt1, gt2, gt3, gt4, gt5 = [float(v) for v in gt]
    if abs(gt2) > 1e-12 or abs(gt4) > 1e-12:
        raise ValueError("Raster DEM berotasi tidak didukung untuk ekstraksi titik tinggi.")
    if gt1 == 0.0 or gt5 == 0.0:
        raise ValueError("GeoTransform raster memiliki ukuran piksel nol.")

    x_c0 = gt0 + 0.5 * gt1
    x_c1 = gt0 + (float(lebar) - 0.5) * gt1
    x_min_c = min(x_c0, x_c1)
    x_max_c = max(x_c0, x_c1)

    y_c0 = gt3 + 0.5 * gt5
    y_c1 = gt3 + (float(tinggi) - 0.5) * gt5
    y_min_c = min(y_c0, y_c1)
    y_max_c = max(y_c0, y_c1)

    j = float(jarak)
    qx_min = x_min_c / j
    qx_max = x_max_c / j
    qy_min = y_min_c / j
    qy_max = y_max_c / j

    tol_x_min = max(1e-9, 1e-12 * abs(qx_min))
    tol_x_max = max(1e-9, 1e-12 * abs(qx_max))
    tol_y_min = max(1e-9, 1e-12 * abs(qy_min))
    tol_y_max = max(1e-9, 1e-12 * abs(qy_max))

    ix_min = int(math.ceil(qx_min - tol_x_min))
    ix_max = int(math.floor(qx_max + tol_x_max))
    iy_min = int(math.ceil(qy_min - tol_y_min))
    iy_max = int(math.floor(qy_max + tol_y_max))
    return (ix_min, ix_max, iy_min, iy_max)


def periksa_batas_titik(ix_min, ix_max, iy_min, iy_max, jarak):
    """
    Memeriksa batas atas jumlah titik sampel terhadap BATAS_MAKS_TITIK (200000).
    Mengembalikan batas atas jumlah titik, atau menghentikan proses dengan galat
    dan saran jarak lebih besar bila melebihi batas.
    """
    nx = max(0, ix_max - ix_min + 1)
    ny = max(0, iy_max - iy_min + 1)
    batas_atas = nx * ny
    if batas_atas > BATAS_MAKS_TITIK:
        jarak_saran = float(jarak) * math.sqrt(
            float(batas_atas) / float(BATAS_MAKS_TITIK)
        )
        umum.galat(
            "Perkiraan jumlah titik ({}) melebihi batas maksimum {}. "
            "Gunakan jarak antar titik yang lebih besar (disarankan >= {:.2f} m).".format(
                batas_atas, BATAS_MAKS_TITIK, jarak_saran
            )
        )
    return batas_atas


def _adalah_nodata(nilai, nodata):
    """Memeriksa apakah satu nilai piksel merupakan nodata atau non-finite."""
    angka = float(nilai)
    if not math.isfinite(angka):
        return True
    if nodata is None:
        return False
    nd = float(nodata)
    if math.isnan(nd):
        return False
    return angka == nd


def interpolasi_bilinear(z00, z01, z10, z11, tx, ty, nodata=None):
    """
    Melakukan interpolasi bilinear dari 4 pusat piksel di sekitar titik sampel.
    Mengembalikan None bila salah satu dari 4 piksel bernilai nodata atau non-finite.
    """
    for val in (z00, z01, z10, z11):
        if _adalah_nodata(val, nodata):
            return None
    f00 = float(z00)
    f01 = float(z01)
    f10 = float(z10)
    f11 = float(z11)
    om_tx = 1.0 - float(tx)
    om_ty = 1.0 - float(ty)
    hasil = (
        om_tx * om_ty * f00
        + float(tx) * om_ty * f01
        + om_tx * float(ty) * f10
        + float(tx) * float(ty) * f11
    )
    if not math.isfinite(hasil):
        return None
    return hasil


def kelompokkan_jendela_baris(baris_sampel, maks_tinggi_jendela=UKURAN_JENDELA_BARIS):
    """
    Mengelompokkan daftar item (iy, y, r0, r1, ty) menjadi kelompok jendela baris
    raster dengan tinggi paling banyak maks_tinggi_jendela sambil mempertahankan
    urutan asli (utara ke selatan).
    Mengembalikan daftar tuple (win_r0, win_ysize, batch_items).
    """
    kelompok = []
    idx = 0
    jumlah = len(baris_sampel)
    while idx < jumlah:
        item = baris_sampel[idx]
        min_r = item[2]
        max_r = item[3]
        batch = [item]
        idx += 1
        while idx < jumlah:
            berikut = baris_sampel[idx]
            calon_min = min(min_r, berikut[2])
            calon_max = max(max_r, berikut[3])
            if (calon_max - calon_min + 1) <= maks_tinggi_jendela:
                min_r = calon_min
                max_r = calon_max
                batch.append(berikut)
                idx += 1
            else:
                break
        kelompok.append((min_r, max_r - min_r + 1, batch))
    return kelompok


def _muat_koordinat_script():
    """Memuat modul postproc_scripts/koordinat.py yang berada di folder yang sama."""
    mod = sys.modules.get("koordinat")
    if mod is not None and hasattr(mod, "_proses_raster"):
        return mod

    cached = sys.modules.get("_postproc_koordinat")
    if cached is not None and hasattr(cached, "_proses_raster"):
        return cached

    jalur = os.path.join(_SCRIPT_DIR, "koordinat.py")
    if not os.path.isfile(jalur):
        umum.galat("Modul koordinat.py tidak ditemukan di {}.".format(_SCRIPT_DIR))

    spec = importlib.util.spec_from_file_location("_postproc_koordinat", jalur)
    if spec is None or spec.loader is None:
        umum.galat("Gagal memuat modul koordinat.py dari {}.".format(jalur))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["_postproc_koordinat"] = mod
    spec.loader.exec_module(mod)
    return mod


def _ambil_epsg_sumber(src_path):
    """Membaca kode EPSG dari CRS DEM sumber menggunakan GDAL OSR dan pyproj."""
    from osgeo import gdal, osr
    from pyproj import CRS

    gdal.UseExceptions()
    osr.UseExceptions()

    ds = None
    try:
        ds = gdal.Open(src_path, gdal.GA_ReadOnly)
        if ds is None:
            umum.galat("Gagal membuka berkas DEM sumber: {}".format(src_path))
        wkt = ds.GetProjection()
    except SystemExit:
        raise
    except Exception as exc:
        umum.galat("Gagal membaca CRS DEM sumber '{}': {}".format(src_path, exc))
    finally:
        ds = None

    if not wkt or not wkt.strip():
        umum.galat("CRS pada DEM sumber '{}' tidak ditemukan.".format(src_path))

    kode = None
    try:
        srs = osr.SpatialReference()
        srs.ImportFromWkt(wkt)
        srs.AutoIdentifyEPSG()
        auth_name = srs.GetAuthorityName(None)
        auth_code = srs.GetAuthorityCode(None)
        if auth_name and auth_name.upper() == "EPSG" and auth_code:
            kode = int(auth_code)
    except Exception:
        kode = None

    if kode is None:
        try:
            crs = CRS.from_user_input(wkt)
            crs_2d = crs.to_2d() if hasattr(crs, "to_2d") else crs
            kode = crs_2d.to_epsg()
            if kode is None:
                kode = crs_2d.to_epsg(min_confidence=20)
        except Exception:
            kode = None

    if kode is None:
        umum.galat(
            "Kode EPSG pada DEM sumber '{}' tidak dapat dikenali secara otomatis. "
            "Tentukan parameter 'epsg' secara eksplisit.".format(src_path)
        )
    return int(kode)


def _ekstrak_titik_dari_band(
    band,
    gt,
    lebar,
    tinggi,
    nodata,
    jarak,
    maks_tinggi_jendela=UKURAN_JENDELA_BARIS,
):
    """
    Mengekstrak daftar titik tinggi (x, y, z) dari satu band DEM secara bertahap
    per jendela baris (row-window) dalam urutan utara ke selatan lalu barat ke timur.
    """
    import numpy as np

    try:
        ix_min, ix_max, iy_min, iy_max = hitung_indeks_grid(gt, lebar, tinggi, jarak)
    except ValueError as exc:
        umum.galat(str(exc))

    batas_atas = periksa_batas_titik(ix_min, ix_max, iy_min, iy_max, jarak)
    if batas_atas == 0:
        return []

    gt0, gt1, _, gt3, _, gt5 = [float(v) for v in gt]
    j = float(jarak)

    # Susun koordinat X valid (barat ke timur)
    xs_list = []
    c0_global_list = []
    tx_list = []
    batas_kolom = float(lebar - 1)
    for ix in range(ix_min, ix_max + 1):
        x = ix * j
        fc = (x - gt0) / gt1 - 0.5
        if fc < -1e-9 or fc > batas_kolom + 1e-9:
            continue
        fc = min(max(fc, 0.0), batas_kolom)
        c0 = min(int(math.floor(fc)), lebar - 2)
        tx = fc - float(c0)
        xs_list.append(x)
        c0_global_list.append(c0)
        tx_list.append(tx)

    if not xs_list:
        return []

    # Susun koordinat Y valid (utara ke selatan: iy menurun)
    baris_sampel = []
    batas_baris = float(tinggi - 1)
    for iy in range(iy_max, iy_min - 1, -1):
        y = iy * j
        fr = (y - gt3) / gt5 - 0.5
        if fr < -1e-9 or fr > batas_baris + 1e-9:
            continue
        fr = min(max(fr, 0.0), batas_baris)
        r0 = min(int(math.floor(fr)), tinggi - 2)
        ty = fr - float(r0)
        baris_sampel.append((iy, y, r0, r0 + 1, ty))

    if not baris_sampel:
        return []

    col_min = min(c0_global_list)
    col_max = max(c0_global_list) + 1
    col_span = col_max - col_min + 1

    xs_arr = np.asarray(xs_list, dtype=np.float64)
    c0_rel = np.asarray([c - col_min for c in c0_global_list], dtype=np.intp)
    c1_rel = c0_rel + 1
    tx_arr = np.asarray(tx_list, dtype=np.float64)

    nd_is_nan = (
        (nodata is not None)
        and isinstance(nodata, float)
        and math.isnan(nodata)
    )

    kelompok = kelompokkan_jendela_baris(
        baris_sampel, maks_tinggi_jendela=maks_tinggi_jendela
    )
    hasil = []

    for win_r0, win_ysize, batch in kelompok:
        arr = band.ReadAsArray(col_min, win_r0, col_span, win_ysize)
        if arr is None:
            umum.galat(
                "Gagal membaca jendela baris raster pada baris {} (tinggi {}).".format(
                    win_r0, win_ysize
                )
            )

        if nodata is not None and not nd_is_nan:
            nd_cmp = np.float32(nodata) if arr.dtype == np.float32 else nodata
        else:
            nd_cmp = None

        for _, y, r0, r1, ty in batch:
            lr0 = r0 - win_r0
            lr1 = r1 - win_r0
            z00 = arr[lr0, c0_rel]
            z01 = arr[lr0, c1_rel]
            z10 = arr[lr1, c0_rel]
            z11 = arr[lr1, c1_rel]

            valid = (
                np.isfinite(z00)
                & np.isfinite(z01)
                & np.isfinite(z10)
                & np.isfinite(z11)
            )
            if nd_cmp is not None:
                valid = (
                    valid
                    & (z00 != nd_cmp)
                    & (z01 != nd_cmp)
                    & (z10 != nd_cmp)
                    & (z11 != nd_cmp)
                )

            if not np.any(valid):
                continue

            z00_v = z00[valid].astype(np.float64)
            z01_v = z01[valid].astype(np.float64)
            z10_v = z10[valid].astype(np.float64)
            z11_v = z11[valid].astype(np.float64)
            tx_v = tx_arr[valid]
            om_tx = 1.0 - tx_v
            om_ty = 1.0 - ty

            zs = (
                om_tx * om_ty * z00_v
                + tx_v * om_ty * z01_v
                + om_tx * ty * z10_v
                + tx_v * ty * z11_v
            )
            xs_v = xs_arr[valid]

            for x_val, z_val in zip(xs_v.tolist(), zs.tolist()):
                if math.isfinite(z_val):
                    hasil.append((x_val, y, z_val))

    return hasil


def _ekstrak_titik_tinggi(dem_path, jarak):
    """Membuka DEM dengan GDAL dan mengekstrak seluruh titik tinggi valid."""
    from osgeo import gdal

    gdal.UseExceptions()
    ds = None
    try:
        ds = gdal.Open(dem_path, gdal.GA_ReadOnly)
        if ds is None:
            umum.galat("Gagal membuka berkas DEM: {}".format(dem_path))
        band = ds.GetRasterBand(1)
        gt = ds.GetGeoTransform()
        lebar = ds.RasterXSize
        tinggi = ds.RasterYSize
        nodata = band.GetNoDataValue()
        return _ekstrak_titik_dari_band(band, gt, lebar, tinggi, nodata, jarak)
    except SystemExit:
        raise
    except Exception as exc:
        umum.galat("Gagal mengekstrak titik tinggi dari '{}': {}".format(dem_path, exc))
    finally:
        ds = None


def tulis_csv(dst_path, titik, desimal):
    """
    Menulis daftar titik (x, y, z) ke berkas CSV UTF-8 dengan akhiran baris CRLF,
    header No,X,Y,Z, pemisah desimal titik, X/Y 3 desimal, dan Z sesuai desimal.
    """
    with open(dst_path, "w", encoding="utf-8", newline="") as f:
        penulis = csv.writer(f, lineterminator="\r\n")
        penulis.writerow(["No", "X", "Y", "Z"])
        for nomor, (x, y, z) in enumerate(titik, 1):
            penulis.writerow(
                [
                    nomor,
                    _format_bilangan(x, 3),
                    _format_bilangan(y, 3),
                    _format_bilangan(z, desimal),
                ]
            )


def _tulis_dxf(dst_path, titik, jarak, desimal):
    """
    Menulis daftar titik (x, y, z) ke berkas DXF menggunakan OGR.
    Setiap titik menghasilkan satu entitas 3D POINT dan satu entitas TEXT
    label elevasi pada layer TITIK_TINGGI dengan OGR_STYLE LABEL satuan ground (g).
    """
    from osgeo import ogr

    ogr.UseExceptions()

    driver = ogr.GetDriverByName("DXF")
    if driver is None:
        umum.galat("Driver OGR DXF tidak tersedia di dalam container.")

    if os.path.exists(dst_path):
        try:
            os.remove(dst_path)
        except OSError:
            pass

    tinggi_teks = tinggi_teks_dxf(jarak)
    geser_x = geser_teks_dxf(jarak)

    ds = None
    try:
        ds = driver.CreateDataSource(dst_path)
        if ds is None:
            umum.galat("Gagal membuat berkas DXF: {}".format(dst_path))

        layer = ds.CreateLayer(NAMA_LAYER_DXF, geom_type=ogr.wkbUnknown)
        if layer is None:
            umum.galat("Gagal membuat layer DXF: {}".format(NAMA_LAYER_DXF))

        layer_defn = layer.GetLayerDefn()
        if layer_defn.GetFieldIndex("Layer") < 0:
            layer.CreateField(ogr.FieldDefn("Layer", ogr.OFTString))
            layer_defn = layer.GetLayerDefn()
        ada_field_text = layer_defn.GetFieldIndex("Text") >= 0

        for x, y, z in titik:
            fx = float(x)
            fy = float(y)
            fz = float(z)
            teks_z = _format_bilangan(fz, desimal)

            feat_pt = ogr.Feature(layer_defn)
            feat_pt.SetField("Layer", NAMA_LAYER_DXF)
            geom_pt = ogr.Geometry(ogr.wkbPoint25D)
            geom_pt.AddPoint(fx, fy, fz)
            feat_pt.SetGeometry(geom_pt)
            layer.CreateFeature(feat_pt)
            feat_pt = None

            feat_txt = ogr.Feature(layer_defn)
            feat_txt.SetField("Layer", NAMA_LAYER_DXF)
            if ada_field_text:
                feat_txt.SetField("Text", teks_z)
            feat_txt.SetStyleString(gaya_label_dxf(teks_z, tinggi_teks))
            geom_txt = ogr.Geometry(ogr.wkbPoint25D)
            geom_txt.AddPoint(fx + geser_x, fy, fz)
            feat_txt.SetGeometry(geom_txt)
            layer.CreateFeature(feat_txt)
            feat_txt = None

        if hasattr(ds, "SyncToDisk"):
            ds.SyncToDisk()
    except SystemExit:
        raise
    except Exception as exc:
        umum.galat("Gagal menulis berkas DXF '{}': {}".format(dst_path, exc))
    finally:
        ds = None


def main():
    """Titik masuk utama skrip ekstraksi titik tinggi."""
    params = umum.baca_params()
    proyek, sumber, epsg, geoid, jarak, desimal, format_list = validasi_params(params)

    jalur_masuk = os.path.join(proyek, "odm_dem", "{}.tif".format(sumber))
    if not os.path.isfile(jalur_masuk) or os.path.getsize(jalur_masuk) <= 0:
        umum.galat(
            "Berkas DEM sumber '{}' tidak ditemukan atau kosong: {}".format(
                sumber, jalur_masuk
            )
        )

    perlu_dem_kerja = (epsg is not None) or geoid
    mod_koor = None
    epsg_kerja = None
    if perlu_dem_kerja:
        mod_koor = _muat_koordinat_script()
        mod_koor._siapkan_lingkungan_proj(proyek, aktifkan_jaringan=bool(geoid))
        epsg_kerja = epsg if epsg is not None else _ambil_epsg_sumber(jalur_masuk)
        mod_koor._validasi_crs_tujuan(epsg_kerja)

    dasar = nama_dasar(sumber, jarak, epsg, geoid)
    folder_keluaran = os.path.join(proyek, "odm_studio", "titik_tinggi")
    total_langkah = (1 if perlu_dem_kerja else 0) + 1 + len(format_list)
    langkah = 0

    with umum.hasil_sementara(folder_keluaran) as tmp_dir:
        dem_kerja = None
        try:
            if perlu_dem_kerja:
                langkah += 1
                umum.info(
                    "[{}/{}] Menyiapkan DEM kerja {} (EPSG:{}{})...".format(
                        langkah,
                        total_langkah,
                        sumber,
                        epsg_kerja,
                        " + EGM2008" if geoid else "",
                    )
                )
                dem_kerja = os.path.join(tmp_dir, "_dem_kerja_{}.tif".format(sumber))
                mod_koor._proses_raster(
                    sumber, jalur_masuk, dem_kerja, epsg_kerja, bool(geoid), tmp_dir
                )
                jalur_dem = dem_kerja
            else:
                jalur_dem = jalur_masuk

            langkah += 1
            umum.info(
                "[{}/{}] Mengambil sampel titik tinggi dari {} (jarak {} m)...".format(
                    langkah,
                    total_langkah,
                    sumber,
                    format_angka_jarak(jarak),
                )
            )
            titik = _ekstrak_titik_tinggi(jalur_dem, jarak)
            if not titik:
                umum.galat(
                    "Tidak ada titik tinggi yang dihasilkan dari DEM '{}' "
                    "(DEM kosong, seluruhnya nodata, atau jarak terlalu besar).".format(
                        sumber
                    )
                )

            z_min = min(t[2] for t in titik)
            z_max = max(t[2] for t in titik)
            umum.info(
                "Jumlah titik: {}, elevasi {}..{} m".format(
                    len(titik),
                    _format_bilangan(z_min, desimal),
                    _format_bilangan(z_max, desimal),
                )
            )

            for fmt in format_list:
                langkah += 1
                nama_berkas = "{}.{}".format(dasar, fmt)
                jalur_out = os.path.join(tmp_dir, nama_berkas)
                if fmt == "csv":
                    umum.info(
                        "[{}/{}] Menulis berkas CSV -> {}".format(
                            langkah, total_langkah, nama_berkas
                        )
                    )
                    tulis_csv(jalur_out, titik, desimal)
                elif fmt == "dxf":
                    umum.info(
                        "[{}/{}] Menulis berkas DXF -> {}".format(
                            langkah, total_langkah, nama_berkas
                        )
                    )
                    _tulis_dxf(jalur_out, titik, jarak, desimal)
        finally:
            if dem_kerja and os.path.exists(dem_kerja):
                try:
                    os.remove(dem_kerja)
                except OSError:
                    pass

    umum.info(
        "Selesai mengekstrak titik tinggi ke {}.".format(folder_keluaran)
    )


if __name__ == "__main__":
    main()
