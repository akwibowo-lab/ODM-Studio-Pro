"""
Utilitas sistem koordinat di sisi host untuk ODM Studio Pro:
daftar CRS Indonesia (WGS84 UTM 46-54 N/S dan DGN95 TM-3 zona 46.2-54.1),
saran zona otomatis, pembacaan lokasi proyek dari coords.txt dengan inverse UTM
murni Python, serta validasi kode EPSG.
DILARANG mengimpor PySide6, osgeo, pyproj, atau numpy.
"""

import math
import os
import re

from postproc import PostprocError

# Konstanta elipsoida WGS 84
_WGS84_A = 6378137.0
_WGS84_F = 1.0 / 298.257223563
_WGS84_E2 = 2.0 * _WGS84_F - _WGS84_F * _WGS84_F
_WGS84_EP2 = _WGS84_E2 / (1.0 - _WGS84_E2)
_UTM_K0 = 0.9996

_POLA_COORDS_CRS = re.compile(
    r"^WGS\s*84\s+UTM\s+([0-9]{1,2})\s*([NS])$",
    re.IGNORECASE,
)
_POLA_EPSG = re.compile(r"^(?:EPSG:)?([1-9][0-9]{3,5})$", re.IGNORECASE)


def daftar_crs() -> list[dict]:
    """
    Mengembalikan daftar CRS standar untuk wilayah Indonesia:
    - WGS 84 / UTM zona 46N-54N (EPSG 32646-32654)
    - WGS 84 / UTM zona 46S-54S (EPSG 32746-32754)
    - DGN95 / Indonesia TM-3 zona 46.2, 47.1, ..., 54.1 (EPSG 23830-23845)
    """
    hasil: list[dict] = []

    for zona in range(46, 55):
        hasil.append(
            {
                "kode": 32600 + zona,
                "nama": f"WGS 84 / UTM Zona {zona}N",
                "kelompok": "WGS 84 / UTM Utara",
            }
        )

    for zona in range(46, 55):
        hasil.append(
            {
                "kode": 32700 + zona,
                "nama": f"WGS 84 / UTM Zona {zona}S",
                "kelompok": "WGS 84 / UTM Selatan",
            }
        )

    for idx in range(16):
        kode = 23830 + idx
        zona_utm = 46 + (idx + 1) // 2
        sub_zona = 2 if (idx % 2 == 0) else 1
        meridian_tengah = 94.5 + 3.0 * idx
        hasil.append(
            {
                "kode": kode,
                "nama": f"DGN95 / TM-3 Zona {zona_utm}.{sub_zona} (CM {meridian_tengah:.1f}E)",
                "kelompok": "DGN95 / Indonesia TM-3",
            }
        )

    return hasil


def saran_utm(lon: float, lat: float) -> int:
    """Mengembalikan kode EPSG WGS 84 / UTM yang disarankan untuk pasangan (lon, lat)."""
    if not (math.isfinite(lon) and math.isfinite(lat)):
        raise ValueError("Koordinat lon dan lat harus berupa bilangan terbatas.")
    zona = int(math.floor((lon + 180.0) / 6.0)) + 1
    zona = max(1, min(60, zona))
    dasar = 32600 if lat >= 0.0 else 32700
    return dasar + zona


def saran_tm3(lon: float) -> int | None:
    """
    Mengembalikan kode EPSG DGN95 TM-3 (23830..23845) untuk bujur 93..141 derajat BT,
    atau None bila di luar rentang tersebut.
    """
    if not math.isfinite(lon):
        return None
    if lon < 93.0 or lon > 141.0:
        return None
    idx = int(math.floor((lon - 93.0) / 3.0))
    if idx == 16:
        idx = 15
    return 23830 + idx


def utm_ke_lonlat(
    easting: float, northing: float, zona: int, utara: bool
) -> tuple[float, float]:
    """
    Konversi balik koordinat WGS 84 UTM (easting, northing, zona, belahan utara)
    ke bujur dan lintang derajat (lon, lat) dalam Python murni (persamaan Snyder).
    """
    if not (1 <= zona <= 60):
        raise ValueError(f"Zona UTM tidak valid: {zona}")
    if not (math.isfinite(easting) and math.isfinite(northing)):
        raise ValueError("Nilai easting dan northing harus terbatas.")

    x = float(easting) - 500000.0
    y = float(northing) if utara else float(northing) - 10000000.0

    lon0 = math.radians((zona - 1) * 6 - 180 + 3)

    e2 = _WGS84_E2
    e4 = e2 * e2
    e6 = e4 * e2
    ep2 = _WGS84_EP2

    m = y / _UTM_K0
    mu = m / (_WGS84_A * (1.0 - e2 / 4.0 - 3.0 * e4 / 64.0 - 5.0 * e6 / 256.0))

    akar = math.sqrt(1.0 - e2)
    e1 = (1.0 - akar) / (1.0 + akar)
    e1_2 = e1 * e1
    e1_3 = e1_2 * e1
    e1_4 = e1_2 * e1_2

    phi1 = (
        mu
        + (3.0 * e1 / 2.0 - 27.0 * e1_3 / 32.0) * math.sin(2.0 * mu)
        + (21.0 * e1_2 / 16.0 - 55.0 * e1_4 / 32.0) * math.sin(4.0 * mu)
        + (151.0 * e1_3 / 96.0) * math.sin(6.0 * mu)
        + (1097.0 * e1_4 / 512.0) * math.sin(8.0 * mu)
    )

    sin_phi1 = math.sin(phi1)
    cos_phi1 = math.cos(phi1)
    tan_phi1 = math.tan(phi1)

    c1 = ep2 * cos_phi1 * cos_phi1
    t1 = tan_phi1 * tan_phi1
    denom = 1.0 - e2 * sin_phi1 * sin_phi1
    n1 = _WGS84_A / math.sqrt(denom)
    r1 = _WGS84_A * (1.0 - e2) / (denom * math.sqrt(denom))
    d = x / (n1 * _UTM_K0)

    d2 = d * d
    d3 = d2 * d
    d4 = d2 * d2
    d5 = d4 * d
    d6 = d4 * d2

    lat_rad = phi1 - (n1 * tan_phi1 / r1) * (
        d2 / 2.0
        - (5.0 + 3.0 * t1 + 10.0 * c1 - 4.0 * c1 * c1 - 9.0 * ep2) * d4 / 24.0
        + (
            61.0
            + 90.0 * t1
            + 298.0 * c1
            + 45.0 * t1 * t1
            - 252.0 * ep2
            - 3.0 * c1 * c1
        )
        * d6
        / 720.0
    )

    lon_rad = lon0 + (
        d
        - (1.0 + 2.0 * t1 + c1) * d3 / 6.0
        + (
            5.0
            - 2.0 * c1
            + 28.0 * t1
            - 3.0 * c1 * c1
            + 8.0 * ep2
            + 24.0 * t1 * t1
        )
        * d5
        / 120.0
    ) / cos_phi1

    return (math.degrees(lon_rad), math.degrees(lat_rad))


def lokasi_proyek(workspace_dir: str, proj_name: str) -> tuple[float, float] | None:
    """
    Membaca lokasi proyek (lon, lat) dari <proyek>/odm_georeferencing/coords.txt.
    Mengembalikan None bila berkas tidak ditemukan, tidak valid, atau rusak.
    """
    if not isinstance(workspace_dir, str) or not workspace_dir.strip():
        return None
    if not isinstance(proj_name, str) or not proj_name.strip():
        return None
    if proj_name in (".", "..") or proj_name.strip() in (".", ".."):
        return None
    if any(ch in proj_name for ch in ("/", "\\", ":", "\x00")):
        return None

    jalur = os.path.join(
        workspace_dir, proj_name, "odm_georeferencing", "coords.txt"
    )
    if not os.path.isfile(jalur):
        return None

    try:
        with open(jalur, "r", encoding="utf-8-sig") as f:
            isi = f.read()
    except OSError:
        return None

    baris = [ln.strip() for ln in isi.splitlines()]
    if len(baris) < 2 or not baris[0] or not baris[1]:
        return None

    cocok_crs = _POLA_COORDS_CRS.fullmatch(baris[0])
    if not cocok_crs:
        return None

    zona = int(cocok_crs.group(1))
    if not (1 <= zona <= 60):
        return None
    utara = cocok_crs.group(2).upper() == "N"

    bagian = baris[1].split()
    if len(bagian) != 2:
        return None

    try:
        easting = float(bagian[0])
        northing = float(bagian[1])
    except ValueError:
        return None

    if not (math.isfinite(easting) and math.isfinite(northing)):
        return None
    if not (-500000.0 <= easting <= 1500000.0):
        return None
    if not (-500000.0 <= northing <= 10500000.0):
        return None

    try:
        lon, lat = utm_ke_lonlat(easting, northing, zona, utara)
    except (ValueError, ZeroDivisionError, OverflowError):
        return None

    if not (math.isfinite(lon) and math.isfinite(lat)):
        return None
    if not (-180.0 <= lon <= 180.0 and -85.0 <= lat <= 85.0):
        return None

    return (lon, lat)


def validasi_epsg(teks: str | int) -> int:
    """
    Memvalidasi kode EPSG (angka 1024..999999 dengan awalan 'EPSG:' opsional)
    dan mengembalikannya sebagai int. Melempar PostprocError bila tidak valid.
    """
    if isinstance(teks, bool):
        raise PostprocError("Kode EPSG tidak valid.")
    if isinstance(teks, int):
        nilai_teks = str(teks)
    elif isinstance(teks, str):
        nilai_teks = teks.strip()
    else:
        raise PostprocError("Kode EPSG harus berupa teks atau bilangan bulat.")

    cocok = _POLA_EPSG.fullmatch(nilai_teks)
    if not cocok:
        raise PostprocError(
            f"Format kode EPSG tidak valid: '{teks}'. Gunakan angka 1024-999999 atau 'EPSG:<kode>'."
        )

    kode = int(cocok.group(1))
    if kode < 1024 or kode > 999999:
        raise PostprocError(
            f"Kode EPSG di luar rentang yang diizinkan (1024-999999): {kode}."
        )
    return kode


def _format_zona_utm(kode: int) -> str:
    if 32601 <= kode <= 32660:
        return f"UTM {kode - 32600}N (EPSG:{kode})"
    return f"UTM {kode - 32700}S (EPSG:{kode})"


def _format_zona_tm3(kode: int) -> str:
    idx = kode - 23830
    zona_utm = 46 + (idx + 1) // 2
    sub_zona = 2 if (idx % 2 == 0) else 1
    return f"TM-3 {zona_utm}.{sub_zona} (EPSG:{kode})"


def _jarak_bujur(lon: float, cm: float) -> float:
    return abs(((lon - cm + 180.0) % 360.0) - 180.0)


def periksa_zona(kode: int, lon: float, lat: float) -> str | None:
    """
    Memeriksa apakah kode EPSG UTM (32601-32660, 32701-32760) atau DGN95 TM-3
    (23830-23845) cocok dengan lokasi proyek (lon, lat) dengan toleransi 0,5 derajat
    dari tepi zona dan khatulistiwa. Mengembalikan None bila cocok, kode tidak dinilai,
    atau masukan tidak terbatas.
    """
    if isinstance(kode, bool) or not isinstance(kode, int):
        return None
    if isinstance(lon, bool) or isinstance(lat, bool):
        return None
    if not isinstance(lon, (int, float)) or not isinstance(lat, (int, float)):
        return None
    if not (math.isfinite(lon) and math.isfinite(lat)):
        return None
    if not (-180.0 <= lon <= 180.0 and -90.0 <= lat <= 90.0):
        return None

    toleransi = 0.5
    if 32601 <= kode <= 32660:
        zona = kode - 32600
        cm = (zona - 1) * 6.0 - 180.0 + 3.0
        lon_cocok = _jarak_bujur(lon, cm) <= 3.0 + toleransi
        lat_cocok = lat >= -toleransi
        if lon_cocok and lat_cocok:
            return None
        nama_pilihan = f"Zona {zona}N"
    elif 32701 <= kode <= 32760:
        zona = kode - 32700
        cm = (zona - 1) * 6.0 - 180.0 + 3.0
        lon_cocok = _jarak_bujur(lon, cm) <= 3.0 + toleransi
        lat_cocok = lat <= toleransi
        if lon_cocok and lat_cocok:
            return None
        nama_pilihan = f"Zona {zona}S"
    elif 23830 <= kode <= 23845:
        idx = kode - 23830
        cm = 94.5 + 3.0 * idx
        lon_cocok = _jarak_bujur(lon, cm) <= 1.5 + toleransi
        lat_cocok = True
        if lon_cocok:
            return None
        zona_utm = 46 + (idx + 1) // 2
        sub_zona = 2 if (idx % 2 == 0) else 1
        nama_pilihan = f"Zona TM-3 {zona_utm}.{sub_zona}"
    else:
        return None

    lon_teks = f"{lon:.2f}".replace(".", ",")
    lat_teks = f"{lat:.2f}".replace(".", ",")
    if not lon_cocok and not lat_cocok:
        lokasi_teks = f"bujur {lon_teks}, lintang {lat_teks}"
    elif not lat_cocok:
        lokasi_teks = f"lintang {lat_teks}"
    else:
        lokasi_teks = f"bujur {lon_teks}"

    saran_bagian = [_format_zona_utm(saran_utm(lon, lat))]
    tm3_kode = saran_tm3(lon)
    if tm3_kode is not None:
        saran_bagian.append(_format_zona_tm3(tm3_kode))

    saran_teks = " atau ".join(saran_bagian)
    return (
        f"{nama_pilihan} tidak cocok dengan lokasi proyek ({lokasi_teks}). "
        f"Zona yang disarankan: {saran_teks}."
    )
