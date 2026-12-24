"""
Pembacaan dan pemformatan ringkasan laporan kualitas hasil ODM di sisi host.
Membaca stats.json dan lokasi report.pdf melalui postproc.list_result_files
serta menghitung luas area dari odm_georeferenced_model.bounds.geojson.
DILARANG mengimpor PySide6, modul ui, osgeo, pyproj, atau numpy.
"""

from datetime import datetime
import json
import math
import os
import re
from typing import Any

from postproc import PostprocError, list_result_files
from projects import BULAN_INDONESIA

KUNCI_RINGKASAN: tuple[str, ...] = (
    "gsd_cm",
    "luas_m2",
    "foto_terpakai",
    "foto_total",
    "galat_reproyeksi_px",
    "galat_gps_m",
    "galat_gcp_m",
    "ada_gcp",
    "tanggal",
)

BOUNDS_GEOJSON_RELATIF: tuple[str, ...] = (
    "odm_georeferencing",
    "odm_georeferenced_model.bounds.geojson",
)

_POLA_TANGGAL_ODM = re.compile(
    r"^(\d{2})/(\d{2})/(\d{4})\s+at\s+(\d{2}):(\d{2}):(\d{2})$"
)


def _ringkasan_kosong() -> dict[str, Any]:
    """Mengembalikan dict ringkasan baku dengan seluruh nilai bernilai None."""
    return {kunci: None for kunci in KUNCI_RINGKASAN}


def _ambil_dict(induk: dict[str, Any], kunci: str) -> dict[str, Any]:
    """Mengambil sub-dict dari dict induk secara aman, atau {} bila bukan dict."""
    nilai = induk.get(kunci)
    if isinstance(nilai, dict):
        return nilai
    return {}


def _ke_float_non_negatif(nilai: Any) -> float | None:
    """Mengonversi nilai ke float terbatas >= 0, atau None bila tidak valid."""
    if isinstance(nilai, bool) or not isinstance(nilai, (int, float)):
        return None
    angka = float(nilai)
    if not math.isfinite(angka) or angka < 0.0:
        return None
    return angka


def _ke_int_non_negatif(nilai: Any) -> int | None:
    """Memvalidasi bilangan bulat >= 0 (bukan bool), atau None bila tidak valid."""
    if isinstance(nilai, bool) or not isinstance(nilai, int):
        return None
    if nilai < 0:
        return None
    return nilai


def _ke_bool(nilai: Any) -> bool | None:
    """Memvalidasi nilai boolean murni, atau None bila bukan boolean."""
    if isinstance(nilai, bool):
        return nilai
    return None


def _ke_teks(nilai: Any) -> str | None:
    """Memvalidasi string tidak kosong dan menghapus spasi di tepi."""
    if isinstance(nilai, str):
        bersih = nilai.strip()
        if bersih:
            return bersih
    return None


def _format_desimal_id(nilai: float, desimal: int = 2) -> str:
    """Memformat angka desimal dengan koma sebagai pemisah desimal."""
    teks = f"{float(nilai):.{desimal}f}"
    if teks.startswith("-") and float(teks) == 0.0:
        teks = teks[1:]
    return teks.replace(".", ",")


def _format_tanggal(teks: str) -> str:
    """
    Memformat tanggal ODM 'DD/MM/YYYY at HH:MM:SS' menjadi 'D Bln YYYY, HH:MM'
    memakai projects.BULAN_INDONESIA. Bila tidak cocok atau tidak valid, teks
    asli dikembalikan apa adanya.
    """
    cocok = _POLA_TANGGAL_ODM.match(teks)
    if not cocok:
        return teks
    hari, bulan, tahun, jam, menit, detik = (int(bagian) for bagian in cocok.groups())
    try:
        dt = datetime(tahun, bulan, hari, jam, menit, detik)
    except ValueError:
        return teks
    return f"{dt.day} {BULAN_INDONESIA[dt.month]} {dt.year}, {dt.hour:02d}:{dt.minute:02d}"


def _parse_cincin(cincin_mentah: Any) -> list[tuple[float, float]] | None:
    """
    Memvalidasi satu cincin koordinat GeoJSON menjadi daftar titik (x, y)
    bernilai float terbatas. Mengembalikan None bila struktur atau nilai rusak.
    """
    if not isinstance(cincin_mentah, list) or not cincin_mentah:
        return None

    titik: list[tuple[float, float]] = []
    for pos in cincin_mentah:
        if not isinstance(pos, (list, tuple)) or len(pos) < 2:
            return None
        x_mentah, y_mentah = pos[0], pos[1]
        if (
            isinstance(x_mentah, bool)
            or isinstance(y_mentah, bool)
            or not isinstance(x_mentah, (int, float))
            or not isinstance(y_mentah, (int, float))
        ):
            return None
        x = float(x_mentah)
        y = float(y_mentah)
        if not (math.isfinite(x) and math.isfinite(y)):
            return None
        if len(pos) >= 3:
            z_mentah = pos[2]
            if (
                not isinstance(z_mentah, bool)
                and isinstance(z_mentah, (int, float))
                and not math.isfinite(float(z_mentah))
            ):
                return None
        titik.append((x, y))
    return titik


def _luas_cincin_shoelace(cincin: list[tuple[float, float]]) -> float:
    """Menghitung luas planar satu cincin menggunakan rumus shoelace."""
    n = len(cincin)
    if n < 3:
        return 0.0
    x0, y0 = cincin[0]
    jumlah = 0.0
    for i in range(n):
        xi, yi = cincin[i]
        xj, yj = cincin[(i + 1) % n]
        jumlah += (xi - x0) * (yj - y0) - (xj - x0) * (yi - y0)
    return abs(jumlah) * 0.5


def _tampak_lonlat(titik: list[tuple[float, float]]) -> bool:
    """Mengembalikan True bila seluruh titik berada pada rentang lon/lat (|x|<=180, |y|<=90)."""
    return bool(titik) and all(abs(x) <= 180.0 and abs(y) <= 90.0 for x, y in titik)


def _luas_poligon(poligon_mentah: Any) -> float | None:
    """
    Menghitung luas planar satu poligon GeoJSON (cincin luar dikurangi lubang).
    Mengembalikan None bila rusak, non-terbatas, atau koordinat tampak lon/lat.
    """
    if not isinstance(poligon_mentah, list) or not poligon_mentah:
        return None

    cincin_valid: list[list[tuple[float, float]]] = []
    semua_titik: list[tuple[float, float]] = []
    for cincin_mentah in poligon_mentah:
        cincin = _parse_cincin(cincin_mentah)
        if cincin is None:
            return None
        cincin_valid.append(cincin)
        semua_titik.extend(cincin)

    if _tampak_lonlat(semua_titik):
        return None

    luas_luar = _luas_cincin_shoelace(cincin_valid[0])
    luas_lubang = sum(_luas_cincin_shoelace(lubang) for lubang in cincin_valid[1:])
    luas = luas_luar - luas_lubang
    if not math.isfinite(luas):
        return None
    return max(0.0, luas)


def _kumpulkan_geometri(objek: Any, hasil: list[dict[str, Any]]) -> bool:
    """
    Mengumpulkan seluruh objek geometri dari FeatureCollection, Feature,
    GeometryCollection, atau geometri tunggal. Mengembalikan False bila rusak.
    """
    if not isinstance(objek, dict):
        return False

    tipe = objek.get("type")
    if tipe == "FeatureCollection":
        features = objek.get("features")
        if not isinstance(features, list):
            return False
        for feat in features:
            if not isinstance(feat, dict):
                return False
            geom = feat.get("geometry")
            if geom is None:
                continue
            if not _kumpulkan_geometri(geom, hasil):
                return False
        return True

    if tipe == "Feature":
        geom = objek.get("geometry")
        if geom is None:
            return True
        return _kumpulkan_geometri(geom, hasil)

    if tipe == "GeometryCollection":
        geoms = objek.get("geometries")
        if not isinstance(geoms, list):
            return False
        for geom in geoms:
            if not _kumpulkan_geometri(geom, hasil):
                return False
        return True

    if isinstance(tipe, str):
        hasil.append(objek)
        return True

    return False


def _hitung_luas_geojson(data: Any) -> float | None:
    """
    Menghitung total luas planar (m²) seluruh fitur Polygon dan MultiPolygon
    dalam koordinat proyeksi meter. Mengembalikan None bila rusak, tampak
    lon/lat, non-terbatas, atau bernilai <= 0.
    """
    geometri: list[dict[str, Any]] = []
    if not _kumpulkan_geometri(data, geometri):
        return None

    total_luas = 0.0
    ada_poligon = False

    for geom in geometri:
        tipe = geom.get("type")
        if tipe == "Polygon":
            luas_poly = _luas_poligon(geom.get("coordinates"))
            if luas_poly is None:
                return None
            total_luas += luas_poly
            ada_poligon = True
        elif tipe == "MultiPolygon":
            daftar_poly = geom.get("coordinates")
            if not isinstance(daftar_poly, list) or not daftar_poly:
                return None
            for poly_mentah in daftar_poly:
                luas_poly = _luas_poligon(poly_mentah)
                if luas_poly is None:
                    return None
                total_luas += luas_poly
                ada_poligon = True

    if not ada_poligon or not math.isfinite(total_luas) or total_luas <= 0.0:
        return None
    return total_luas


def _baca_luas_bounds_file(jalur_bounds: str) -> float | None:
    """
    Membaca berkas bounds GeoJSON dan mengembalikan luas terhitung dalam m²,
    atau None bila berkas hilang, kosong, rusak, tampak lon/lat, atau <= 0.
    Tidak pernah melempar pengecualian.
    """
    try:
        if not os.path.isfile(jalur_bounds) or os.path.getsize(jalur_bounds) <= 0:
            return None
        with open(jalur_bounds, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        return _hitung_luas_geojson(data)
    except (OSError, ValueError, TypeError, OverflowError):
        return None


def baca_ringkasan(workspace_dir: str, proj_name: str) -> dict[str, Any]:
    """
    Membaca ringkasan metrik kualitas dari <proyek>/odm_report/stats.json
    serta luas area dari <proyek>/odm_georeferencing/odm_georeferenced_model.bounds.geojson
    menggunakan validasi proyek yang sama dengan postproc.list_result_files.
    Nilai yang hilang atau tidak valid diisi None dan fungsi ini tidak pernah
    melempar pengecualian untuk JSON rusak, kosong, non-dict, NaN, sebagian hilang,
    maupun nama proyek yang tidak valid.
    """
    ringkasan = _ringkasan_kosong()

    try:
        berkas = list_result_files(workspace_dir, proj_name)
    except (PostprocError, TypeError, ValueError, OSError):
        return ringkasan

    if not isinstance(workspace_dir, str) or not workspace_dir.strip():
        return ringkasan

    jalur_bounds = os.path.join(workspace_dir, proj_name, *BOUNDS_GEOJSON_RELATIF)
    ringkasan["luas_m2"] = _baca_luas_bounds_file(jalur_bounds)

    jalur_stats = berkas.get("statistik")
    if not jalur_stats:
        return ringkasan

    try:
        with open(jalur_stats, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, ValueError, TypeError):
        return ringkasan

    if not isinstance(data, dict):
        return ringkasan

    proc_stats = _ambil_dict(data, "processing_statistics")
    recon_stats = _ambil_dict(data, "reconstruction_statistics")
    odm_stats = _ambil_dict(data, "odm_processing_statistics")
    gps_err = _ambil_dict(data, "gps_errors")
    gcp_err = _ambil_dict(data, "gcp_errors")

    ringkasan["gsd_cm"] = _ke_float_non_negatif(odm_stats.get("average_gsd"))
    ringkasan["foto_terpakai"] = _ke_int_non_negatif(
        recon_stats.get("reconstructed_shots_count")
    )
    ringkasan["foto_total"] = _ke_int_non_negatif(
        recon_stats.get("initial_shots_count")
    )
    ringkasan["galat_reproyeksi_px"] = _ke_float_non_negatif(
        recon_stats.get("reprojection_error_pixels")
    )
    ringkasan["galat_gps_m"] = _ke_float_non_negatif(gps_err.get("average_error"))
    ringkasan["galat_gcp_m"] = _ke_float_non_negatif(gcp_err.get("average_error"))
    ringkasan["ada_gcp"] = _ke_bool(recon_stats.get("has_gcp"))
    ringkasan["tanggal"] = _ke_teks(proc_stats.get("date"))

    return ringkasan


def format_ringkasan(ringkasan: dict[str, Any]) -> list[tuple[str, str]]:
    """
    Memformat dict ringkasan kualitas menjadi daftar pasangan (label, nilai)
    berbahasa Indonesia dengan koma desimal. Luas ditampilkan dalam m²
    (dibulatkan ke bilangan bulat) di bawah 10000 dan dalam ha mulai 10000 ke atas.
    Tanggal berformat ODM diformat memakai bulan Indonesia. Hanya nilai yang
    tersedia yang disertakan.
    """
    if not isinstance(ringkasan, dict):
        return []

    baris: list[tuple[str, str]] = []

    tanggal = _ke_teks(ringkasan.get("tanggal"))
    if tanggal is not None:
        baris.append(("Tanggal", _format_tanggal(tanggal)))

    foto_terpakai = _ke_int_non_negatif(ringkasan.get("foto_terpakai"))
    foto_total = _ke_int_non_negatif(ringkasan.get("foto_total"))
    if foto_terpakai is not None and foto_total is not None:
        baris.append(("Foto terpakai", f"{foto_terpakai} dari {foto_total}"))
    elif foto_terpakai is not None:
        baris.append(("Foto terpakai", f"{foto_terpakai}"))
    elif foto_total is not None:
        baris.append(("Total foto", f"{foto_total}"))

    gsd_cm = _ke_float_non_negatif(ringkasan.get("gsd_cm"))
    if gsd_cm is not None:
        baris.append(("GSD rata-rata", f"{_format_desimal_id(gsd_cm, 2)} cm"))

    luas_m2 = _ke_float_non_negatif(ringkasan.get("luas_m2"))
    if luas_m2 is not None:
        if luas_m2 < 10000.0:
            baris.append(("Luas area", f"{round(luas_m2)} m²"))
        else:
            baris.append(
                ("Luas area", f"{_format_desimal_id(luas_m2 / 10000.0, 2)} ha")
            )

    galat_reproyeksi = _ke_float_non_negatif(ringkasan.get("galat_reproyeksi_px"))
    if galat_reproyeksi is not None:
        baris.append(
            ("Galat reproyeksi", f"{_format_desimal_id(galat_reproyeksi, 2)} px")
        )

    galat_gps = _ke_float_non_negatif(ringkasan.get("galat_gps_m"))
    if galat_gps is not None:
        baris.append(("Galat GPS rata-rata", f"{_format_desimal_id(galat_gps, 2)} m"))

    ada_gcp = _ke_bool(ringkasan.get("ada_gcp"))
    if ada_gcp is not None:
        baris.append(("GCP", "Ya" if ada_gcp else "Tidak"))

    galat_gcp = _ke_float_non_negatif(ringkasan.get("galat_gcp_m"))
    if galat_gcp is not None:
        baris.append(("Galat GCP rata-rata", f"{_format_desimal_id(galat_gcp, 3)} m"))

    return baris


def path_laporan_pdf(workspace_dir: str, proj_name: str) -> str | None:
    """
    Mengembalikan jalur absolut berkas report.pdf proyek bila tersedia dan
    berukuran > 0 byte, atau None bila tidak ada atau nama proyek tidak valid.
    """
    try:
        berkas = list_result_files(workspace_dir, proj_name)
    except (PostprocError, TypeError, ValueError, OSError):
        return None
    return berkas.get("laporan")
