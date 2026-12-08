"""
Validasi foto drone sebelum diproses ODM.
Membaca header berkas saja (tanpa Pillow) untuk mengecek GPS di EXIF, resolusi,
berkas rusak, dan kemungkinan duplikat. Bebas dependensi UI.
"""

import hashlib
import os
import struct
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

VALID_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".tif", ".tiff", ".png"}

MIN_PHOTOS_ERROR = 5      # di bawah ini ODM hampir pasti gagal merekonstruksi
MIN_PHOTOS_WARNING = 20   # di bawah ini hasil biasanya kurang lengkap

HEADER_READ_BYTES = 256 * 1024
FINGERPRINT_BYTES = 64 * 1024

TAG_IMAGE_WIDTH = 0x0100
TAG_IMAGE_LENGTH = 0x0101
TAG_EXIF_IFD = 0x8769
TAG_GPS_IFD = 0x8825
TAG_EXIF_PIXEL_X = 0xA002
TAG_EXIF_PIXEL_Y = 0xA003
TAG_GPS_LATITUDE = 0x0002
TAG_GPS_LONGITUDE = 0x0004


@dataclass
class PhotoInfo:
    name: str
    size_bytes: int
    width: Optional[int] = None
    height: Optional[int] = None
    has_gps: bool = False
    readable: bool = True


@dataclass
class ValidationIssue:
    level: str  # "error" | "warning"
    message: str


@dataclass
class ValidationReport:
    photo_count: int = 0
    with_gps: int = 0
    issues: List[ValidationIssue] = field(default_factory=list)

    @property
    def has_errors(self) -> bool:
        return any(i.level == "error" for i in self.issues)

    @property
    def is_clean(self) -> bool:
        return not self.issues


# ---------------------------------------------------------------------------
# Parser header
# ---------------------------------------------------------------------------

def _parse_tiff(data: bytes) -> Tuple[Optional[int], Optional[int], bool]:
    """Mengurai struktur TIFF (dipakai EXIF JPEG dan berkas .tif). Mengembalikan (lebar, tinggi, ada_gps)."""
    if len(data) < 8:
        return None, None, False
    if data[:2] == b"II":
        endian = "<"
    elif data[:2] == b"MM":
        endian = ">"
    else:
        return None, None, False
    if struct.unpack(endian + "H", data[2:4])[0] != 42:
        return None, None, False

    def read_ifd(offset: int) -> Dict[int, Tuple[int, int, bytes]]:
        entries: Dict[int, Tuple[int, int, bytes]] = {}
        if offset <= 0 or offset + 2 > len(data):
            return entries
        count = struct.unpack(endian + "H", data[offset:offset + 2])[0]
        for i in range(min(count, 512)):
            pos = offset + 2 + i * 12
            if pos + 12 > len(data):
                break
            tag, typ, n = struct.unpack(endian + "HHI", data[pos:pos + 8])
            entries[tag] = (typ, n, data[pos + 8:pos + 12])
        return entries

    def as_int(entry: Optional[Tuple[int, int, bytes]]) -> Optional[int]:
        if not entry:
            return None
        typ, _, raw = entry
        if typ == 3:  # SHORT
            return struct.unpack(endian + "H", raw[:2])[0]
        if typ == 4:  # LONG
            return struct.unpack(endian + "I", raw)[0]
        return None

    ifd0 = read_ifd(struct.unpack(endian + "I", data[4:8])[0])
    width = as_int(ifd0.get(TAG_IMAGE_WIDTH))
    height = as_int(ifd0.get(TAG_IMAGE_LENGTH))

    exif_ptr = as_int(ifd0.get(TAG_EXIF_IFD))
    if exif_ptr:
        exif = read_ifd(exif_ptr)
        width = as_int(exif.get(TAG_EXIF_PIXEL_X)) or width
        height = as_int(exif.get(TAG_EXIF_PIXEL_Y)) or height

    has_gps = False
    gps_ptr = as_int(ifd0.get(TAG_GPS_IFD))
    if gps_ptr:
        gps = read_ifd(gps_ptr)
        has_gps = TAG_GPS_LATITUDE in gps and TAG_GPS_LONGITUDE in gps
    return width, height, has_gps


def _parse_jpeg(data: bytes) -> Tuple[Optional[int], Optional[int], bool, bool]:
    """Mengembalikan (lebar, tinggi, ada_gps, valid) dari header JPEG."""
    if data[:2] != b"\xff\xd8":
        return None, None, False, False
    width = height = None
    has_gps = False
    pos = 2
    while pos + 4 <= len(data):
        if data[pos] != 0xFF:
            break
        marker = data[pos + 1]
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            pos += 2
            continue
        seg_len = struct.unpack(">H", data[pos + 2:pos + 4])[0]
        seg = data[pos + 4:pos + 2 + seg_len]
        if marker == 0xE1 and seg[:6] == b"Exif\x00\x00":
            ew, eh, has_gps = _parse_tiff(seg[6:])
            width = width or ew
            height = height or eh
        elif marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            if len(seg) >= 5:
                height, width = struct.unpack(">HH", seg[1:5])
            break
        elif marker == 0xDA:  # awal data gambar
            break
        pos += 2 + seg_len
    return width, height, has_gps, True


def _parse_png(data: bytes) -> Tuple[Optional[int], Optional[int], bool]:
    if data[:8] != b"\x89PNG\r\n\x1a\n" or len(data) < 24:
        return None, None, False
    width, height = struct.unpack(">II", data[16:24])
    return width, height, True


def read_photo_info(path: str) -> PhotoInfo:
    """Membaca resolusi dan keberadaan GPS dari header satu foto."""
    name = os.path.basename(path)
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            data = f.read(HEADER_READ_BYTES)
    except OSError:
        return PhotoInfo(name=name, size_bytes=0, readable=False)

    ext = os.path.splitext(name.lower())[1]
    info = PhotoInfo(name=name, size_bytes=size)
    if ext in (".jpg", ".jpeg"):
        w, h, gps, ok = _parse_jpeg(data)
        info.width, info.height, info.has_gps, info.readable = w, h, gps, ok and bool(w and h)
    elif ext in (".tif", ".tiff"):
        w, h, gps = _parse_tiff(data)
        info.width, info.height, info.has_gps = w, h, gps
        info.readable = bool(w and h)
    elif ext == ".png":
        w, h, ok = _parse_png(data)
        info.width, info.height, info.readable = w, h, ok
    return info


def file_fingerprint(path: str, size: int) -> Optional[str]:
    """Sidik cepat: ukuran + hash 64 KB awal dan akhir (tanpa membaca seluruh foto)."""
    try:
        h = hashlib.sha1(str(size).encode())
        with open(path, "rb") as f:
            h.update(f.read(FINGERPRINT_BYTES))
            if size > FINGERPRINT_BYTES * 2:
                f.seek(-FINGERPRINT_BYTES, os.SEEK_END)
                h.update(f.read(FINGERPRINT_BYTES))
        return h.hexdigest()
    except OSError:
        return None


# ---------------------------------------------------------------------------
# Validasi folder
# ---------------------------------------------------------------------------

def _photo_dir(project_dir: str) -> str:
    images = os.path.join(project_dir, "images")
    return images if os.path.isdir(images) else project_dir


def _names(items: List[str], limit: int = 3) -> str:
    shown = ", ".join(items[:limit])
    return shown + (f", dan {len(items) - limit} lainnya" if len(items) > limit else "")


def validate_project_photos(project_dir: str) -> ValidationReport:
    """Memeriksa foto di <proyek>/images dan mengembalikan daftar masalah yang ditemukan."""
    report = ValidationReport()
    folder = _photo_dir(project_dir)
    try:
        files = sorted(
            f for f in os.listdir(folder)
            if os.path.splitext(f.lower())[1] in VALID_IMAGE_EXTENSIONS
            and os.path.isfile(os.path.join(folder, f))
        )
    except OSError:
        files = []

    report.photo_count = len(files)
    if report.photo_count == 0:
        report.issues.append(ValidationIssue("error", "Tidak ada foto di folder images/."))
        return report
    if report.photo_count < MIN_PHOTOS_ERROR:
        report.issues.append(ValidationIssue(
            "error",
            f"Hanya {report.photo_count} foto. ODM butuh minimal {MIN_PHOTOS_ERROR} foto yang saling tumpang tindih.",
        ))
    elif report.photo_count < MIN_PHOTOS_WARNING:
        report.issues.append(ValidationIssue(
            "warning",
            f"Hanya {report.photo_count} foto. Hasil biasanya kurang lengkap di bawah {MIN_PHOTOS_WARNING} foto.",
        ))

    infos = [read_photo_info(os.path.join(folder, f)) for f in files]

    unreadable = [i.name for i in infos if not i.readable]
    if unreadable:
        report.issues.append(ValidationIssue(
            "warning", f"{len(unreadable)} foto tidak bisa dibaca atau rusak: {_names(unreadable)}."
        ))

    report.with_gps = sum(1 for i in infos if i.has_gps)
    no_gps = [i.name for i in infos if i.readable and not i.has_gps]
    if report.with_gps == 0:
        report.issues.append(ValidationIssue(
            "warning",
            "Tidak ada foto yang punya koordinat GPS. Hasil tidak bergeoreferensi, dan KMZ Google Earth "
            "tidak bisa dibuat kecuali memakai GCP.",
        ))
    elif no_gps:
        report.issues.append(ValidationIssue(
            "warning", f"{len(no_gps)} foto tanpa koordinat GPS: {_names(no_gps)}."
        ))

    sizes: Dict[Tuple[int, int], int] = {}
    for i in infos:
        if i.width and i.height:
            sizes[(i.width, i.height)] = sizes.get((i.width, i.height), 0) + 1
    if len(sizes) > 1:
        parts = ", ".join(f"{w}x{h} ({n} foto)" for (w, h), n in sorted(sizes.items(), key=lambda kv: -kv[1]))
        report.issues.append(ValidationIssue(
            "warning", f"Resolusi foto berbeda-beda: {parts}. Pastikan semua dari kamera/misi yang sama."
        ))

    seen: Dict[str, str] = {}
    dupes: List[str] = []
    for f, info in zip(files, infos):
        if not info.readable:
            continue
        fp = file_fingerprint(os.path.join(folder, f), info.size_bytes)
        if fp is None:
            continue
        if fp in seen:
            dupes.append(f"{f} = {seen[fp]}")
        else:
            seen[fp] = f
    if dupes:
        report.issues.append(ValidationIssue(
            "warning", f"{len(dupes)} foto kemungkinan duplikat: {_names(dupes)}."
        ))

    return report
