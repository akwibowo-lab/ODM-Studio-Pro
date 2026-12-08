"""
Modul parser log fotogrametri ODM dan penanganan teks ANSI.
Fungsi-fungsi murni (pure functions) tanpa dependensi GUI.
"""

import re
from typing import Optional, Tuple, List

# Pola regex untuk mendeteksi ANSI escape sequences (kode warna/gaya terminal)
ANSI_ESCAPE_PATTERN = re.compile(r"\x1b\[[0-9;]*[a-zA-Z]")


# Baris dump pengaturan ODM: "[info]    nama_opsi: nilai"
SETTINGS_DUMP_PATTERN = re.compile(r"^\[info\]\s+[a-z0-9_]+:\s")


def strip_ansi(text: str) -> str:
    """Menghapus semua kode escape warna ANSI dari teks."""
    return ANSI_ESCAPE_PATTERN.sub("", text)


def parse_ansi(text: str) -> List[Tuple[str, Optional[str]]]:
    """
    Memisahkan teks menjadi segmen (teks_bersih, kode_warna/gaya).
    Disiapkan untuk rendering warna teks terminal di GUI.
    """
    segments = []
    last_end = 0
    current_style = None

    for match in ANSI_ESCAPE_PATTERN.finditer(text):
        start, end = match.span()
        if start > last_end:
            segments.append((text[last_end:start], current_style))
        current_style = match.group(0)
        last_end = end

    if last_end < len(text):
        segments.append((text[last_end:], current_style))

    return segments if segments else [(text, None)]


def parse_stage_progress(line: str) -> Optional[Tuple[float, str]]:
    """
    Menganalisa baris log ODM untuk mengembalikan persentase dan nama tahapan.
    Fungsi murni: teks baris -> (persen: float, nama_tahap: str) atau None.
    Memprioritaskan baris resmi 'running <stage> stage' dari ODM dan mengabaikan
    pencetakan perintah/argumen CLI untuk mencegah lonjakan persentase di awal.
    """
    if not line or not line.strip():
        return None

    line_lower = strip_ansi(line).lower().strip()

    # Abaikan dump pengaturan ODM di awal proses (mis. "[INFO]    orthophoto_kmz: True")
    # dan baris informasi awal yang bukan penanda tahap.
    if SETTINGS_DUMP_PATTERN.match(line_lower) or "turned on" in line_lower or "initializing odm" in line_lower:
        return None

    # Abaikan baris pencetakan perintah docker run, flag argumen, dan prefix log internal
    if (
        line_lower.startswith("[command]")
        or line_lower.startswith("args:")
        or "docker run" in line_lower
        or "opendronemap/odm" in line_lower
    ):
        return None

    # 1. Prioritas Utama: Pola standar resmi ODM 'running <stage> stage'
    if "running" in line_lower and "stage" in line_lower:
        if "dataset" in line_lower:
            return (0.10, "Pemeriksaan & Load Foto")
        if "split" in line_lower:
            return (0.15, "Pemisahan Dataset (Split)")
        if "opensfm" in line_lower:
            return (0.50, "Struktur dari Gerakan (SfM Reconstruction)")
        if "openmvs" in line_lower:
            return (0.68, "Penyusunan Dense Point Cloud")
        if "filterpoints" in line_lower:
            return (0.75, "Filtering Point Cloud")
        if "meshing" in line_lower or "mesh" in line_lower:
            return (0.80, "Generasi 3D Mesh")
        if "texturing" in line_lower:
            return (0.85, "Texturing 3D Mesh")
        if "dem" in line_lower or "mve" in line_lower:
            return (0.88, "Generasi DSM & DTM Elevasi")
        if "orthophoto" in line_lower:
            return (0.95, "Penyusunan Orthomosaic & KMZ")
        if "report" in line_lower:
            return (0.98, "Pembuatan Laporan & Post-Processing")

    # 2. Pola kata kunci sub-tahap (identik dengan spesifikasi awal)
    if "loading dataset" in line_lower or "resizing" in line_lower:
        return (0.10, "Pemeriksaan & Load Foto")
    elif "extracting features" in line_lower or "sift" in line_lower:
        return (0.20, "Ekstraksi Titik Fitur Foto")
    elif "matching" in line_lower:
        return (0.35, "Feature Matching")
    elif "opensfm" in line_lower or "reconstruction" in line_lower or "resection inliers" in line_lower:
        return (0.50, "Struktur dari Gerakan (SfM Reconstruction)")
    elif "openmvs" in line_lower or "dense" in line_lower or "depthmap" in line_lower or "visibility checks" in line_lower:
        return (0.68, "Penyusunan Dense Point Cloud")
    elif "meshing" in line_lower or "3d mesh" in line_lower or "texturing" in line_lower:
        return (0.80, "Generasi 3D Mesh")
    elif "generating dsm" in line_lower or "generating dtm" in line_lower or "dem" in line_lower or "dsm" in line_lower or "dtm" in line_lower:
        return (0.88, "Generasi DSM & DTM Elevasi")
    elif "orthophoto" in line_lower or "mosaicing" in line_lower:
        return (0.95, "Penyusunan Orthomosaic & KMZ")

    return None


STAGE_NAMES: List[str] = [
    "Foto",
    "Fitur",
    "SfM",
    "Dense",
    "DEM",
    "Ortho",
]

# Rentang persentase (min, max) dalam skala 0.0 - 1.0 untuk tiap tahap
STAGE_RANGES: List[Tuple[float, float]] = [
    (0.00, 0.10),  # 0: Foto (<= 10%)
    (0.10, 0.35),  # 1: Fitur (20% & 35%)
    (0.35, 0.50),  # 2: SfM (50%)
    (0.50, 0.80),  # 3: Dense (65% s/d 80%)
    (0.80, 0.88),  # 4: DEM (88%)
    (0.88, 1.00),  # 5: Ortho (95% & 100%)
]


def stage_index(progress: float) -> int:
    """
    Menghitung indeks tahap (0 sampai 5) berdasarkan persentase proses.
    Fungsi murni:
      <= 10%       -> 0: Foto
      20% dan 35%  -> 1: Fitur
      50%          -> 2: SfM
      65% s/d 80%  -> 3: Dense
      88%          -> 4: DEM
      95% dan 100% -> 5: Ortho
    Menerima format 0.0 - 1.0 maupun 0 - 100.
    """
    val = float(progress)
    if val > 1.0:
        val = val / 100.0

    if val <= 0.10:
        return 0
    elif val <= 0.35:
        return 1
    elif val <= 0.50:
        return 2
    elif val <= 0.80:
        return 3
    elif val <= 0.88:
        return 4
    else:
        return 5


def calculate_stage_fills(progress: float) -> List[float]:
    """
    Menghitung tingkat pengisian (0.0 sampai 1.0) untuk keenam batang tahap:
    - Batang sebelum tahap aktif terisi penuh (1.0)
    - Batang pada tahap aktif terisi proporsional sesuai posisinya dalam rentang
    - Batang setelah tahap aktif kosong (0.0)
    """
    val = float(progress)
    if val > 1.0:
        val = val / 100.0
    val = max(0.0, min(1.0, val))

    current_idx = stage_index(val)
    fills: List[float] = []

    for idx, (low, high) in enumerate(STAGE_RANGES):
        if idx < current_idx:
            fills.append(1.0)
        elif idx == current_idx:
            span = high - low
            fraction = (val - low) / span if span > 0 else 1.0
            fills.append(max(0.0, min(1.0, fraction)))
        else:
            fills.append(0.0)

    # Bila progress tepat 1.0 (100%), pastikan semua batang penuh
    if val >= 1.0:
        fills = [1.0] * len(STAGE_RANGES)

    return fills

