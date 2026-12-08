"""
Modul manajemen proyek fotogrametri ODM Studio Pro.
Fungsi murni untuk mendata proyek di workspace, menghitung foto,
mengecek status pemrosesan, membuat folder proyek baru, dan
mengonversi KMZ SuperOverlay menjadi KMZ GroundOverlay standar Google Earth.
Bebas dari dependensi widget UI.
"""

import os
import re
import zipfile
from xml.sax.saxutils import escape as xml_escape
from datetime import date, datetime
from typing import List, Dict, Any, Optional

IGNORED_NAMES = {
    "__pycache__",
    "build",
    "dist",
    "_archive_bat",
    "_legacy_bat",
    "qgis_files",
    "images",
    "assets",
    "docs",
    "logs",
}

VALID_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".tif", ".tiff", ".png"}

BULAN_INDONESIA = [
    "",
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "Mei",
    "Jun",
    "Jul",
    "Agu",
    "Sep",
    "Okt",
    "Nov",
    "Des",
]

BULAN_PANJANG_INDONESIA = [
    "",
    "Januari",
    "Februari",
    "Maret",
    "April",
    "Mei",
    "Juni",
    "Juli",
    "Agustus",
    "September",
    "Oktober",
    "November",
    "Desember",
]


def list_projects(workspace_dir: Optional[str]) -> List[str]:
    """
    Mendata nama folder proyek di direktori workspace secara descending.
    Menyalin logika penyaringan dari odm_studio_v2.py:
    - Hanya direktori nyata
    - Mengabaikan folder berawalan titik ('.') atau garis bawah ('_')
    - Mengabaikan folder sistem dalam IGNORED_NAMES
    """
    if not workspace_dir or not os.path.exists(workspace_dir):
        return []

    try:
        entries = os.listdir(workspace_dir)
    except Exception:
        return []

    projects = [
        f
        for f in entries
        if os.path.isdir(os.path.join(workspace_dir, f))
        and not f.startswith((".", "_"))
        and f not in IGNORED_NAMES
    ]
    projects.sort(reverse=True)
    return projects


def count_photos(path: Optional[str]) -> int:
    """
    Menghitung jumlah foto fotogrametri (.jpg, .jpeg, .tif, .tiff, .png).
    Jika path memiliki subfolder 'images', foto dihitung di dalam subfolder tersebut.
    Jika tidak, foto dihitung langsung di path yang diberikan.
    """
    if not path or not os.path.exists(path):
        return 0

    target_dir = path
    images_sub = os.path.join(path, "images")
    if os.path.isdir(images_sub):
        target_dir = images_sub

    try:
        files = os.listdir(target_dir)
    except Exception:
        return 0

    count = 0
    for f in files:
        ext = os.path.splitext(f.lower())[1]
        if ext in VALID_IMAGE_EXTENSIONS:
            count += 1
    return count


def get_project_status(workspace_dir: str, project_name: str) -> str:
    """
    Mendeteksi status pemrosesan proyek:
    - 'Selesai': jika odm_orthophoto/odm_orthophoto.tif atau berkas .kmz tersedia.
    - 'Gagal': jika ada artefak kerja ODM (opensfm / odm_meshing / benchmark.txt)
      tetapi tidak ada hasil orthophoto akhir.
    - 'Belum diproses': belum pernah diproses (hanya ada foto / folder kosong).
    """
    if not workspace_dir or not project_name:
        return "Belum diproses"

    proj_dir = os.path.join(workspace_dir, project_name)
    if not os.path.isdir(proj_dir):
        return "Belum diproses"

    ortho_dir = os.path.join(proj_dir, "odm_orthophoto")
    ortho_tif = os.path.join(ortho_dir, "odm_orthophoto.tif")
    ortho_kmz = os.path.join(ortho_dir, "odm_orthophoto.kmz")
    ge_kmz = os.path.join(ortho_dir, "odm_orthophoto_google_earth.kmz")

    if os.path.isfile(ortho_tif) or os.path.isfile(ortho_kmz) or os.path.isfile(ge_kmz):
        return "Selesai"

    # Cek apakah ada folder tahapan ODM setengah jalan tanpa hasil akhir
    partial_markers = ["opensfm", "odm_meshing", "odm_dem", "odm_texturing"]
    for marker in partial_markers:
        if os.path.exists(os.path.join(proj_dir, marker)):
            return "Gagal"

    return "Belum diproses"


def parse_project_date_str(workspace_dir: str, project_name: str) -> str:
    """
    Mengekstrak tanggal yang mudah dibaca (mis. '6 Nov 2026') dari nama folder
    berformat YYMM-DD_Nama, atau fallback ke mtime folder.
    """
    m = re.match(r"^(\d{2})(\d{2})-(\d{2})(?:_|$)", project_name)
    if m:
        yy, mm, dd = int(m.group(1)), int(m.group(2)), int(m.group(3))
        year = 2000 + yy
        if 1 <= mm <= 12 and 1 <= dd <= 31:
            return f"{dd} {BULAN_INDONESIA[mm]} {year}"

    if workspace_dir:
        proj_dir = os.path.join(workspace_dir, project_name)
        if os.path.exists(proj_dir):
            try:
                dt = datetime.fromtimestamp(os.path.getmtime(proj_dir))
                return f"{dt.day} {BULAN_INDONESIA[dt.month]} {dt.year}"
            except Exception:
                pass
    return "-"


def format_folder_name(selected_date: date, project_title: str) -> str:
    """
    Menghasilkan nama folder dengan format standar YYMM-DD_Nama.
    """
    date_prefix = selected_date.strftime("%y%m-%d")
    clean_title = project_title.strip()
    if not clean_title:
        return f"{date_prefix}_(Nama_Proyek)"
    # Ganti karakter ilegal path Windows dengan underscore
    clean_title = re.sub(r'[<>:"/\\|?*]', "_", clean_title)
    return f"{date_prefix}_{clean_title}"


def create_project_folder(workspace_dir: str, folder_name: str) -> str:
    """
    Membuat folder proyek baru beserta subfolder 'images' di dalamnya.
    Mengembalikan path absolut folder proyek yang dibuat.
    Melempar FileExistsError bila folder sudah ada, atau ValueError bila nama kosong.
    """
    if not workspace_dir:
        raise ValueError("Folder workspace belum diatur.")
    if not folder_name or folder_name.endswith("_(Nama_Proyek)"):
        raise ValueError("Nama proyek tidak boleh kosong.")

    full_path = os.path.join(workspace_dir, folder_name)
    if os.path.exists(full_path):
        raise FileExistsError(f"Folder proyek '{folder_name}' sudah ada di workspace.")

    images_path = os.path.join(full_path, "images")
    os.makedirs(images_path, exist_ok=False)
    return os.path.abspath(full_path)


def find_kmz_file(workspace_dir: str, project_name: str) -> Optional[str]:
    """
    Mencari berkas orthophoto .kmz hasil pemrosesan ODM.
    Memprioritaskan berkas KMZ standar yang kompatibel dengan Google Earth:
    1. <project>/odm_orthophoto/odm_orthophoto_google_earth.kmz
    2. <project>/odm_orthophoto/odm_orthophoto_google_earth_lite.kmz
    3. <project>/odm_orthophoto/odm_orthophoto.kmz
    4. berkas .kmz apa pun di dalam folder proyek
    """
    if not workspace_dir or not project_name:
        return None

    proj_dir = os.path.join(workspace_dir, project_name)
    if not os.path.isdir(proj_dir):
        return None

    ortho_dir = os.path.join(proj_dir, "odm_orthophoto")
    priorities = [
        os.path.join(ortho_dir, "odm_orthophoto_google_earth.kmz"),
        os.path.join(ortho_dir, "odm_orthophoto_google_earth_lite.kmz"),
        os.path.join(ortho_dir, "odm_orthophoto.kmz"),
    ]
    for cand in priorities:
        if os.path.isfile(cand):
            return os.path.abspath(cand)

    for root, _, files in os.walk(proj_dir):
        for f in files:
            if f.lower().endswith(".kmz"):
                return os.path.abspath(os.path.join(root, f))
    return None


def convert_superoverlay_kmz_to_google_earth(
    src_kmz_path: str,
    project_label: str = "ODM Orthophoto",
) -> List[str]:
    """
    Mengonversi berkas odm_orthophoto.kmz (KML SuperOverlay dengan ribuan tile NetworkLink/Region)
    menjadi dua berkas KMZ GroundOverlay datar yang 100% kompatibel dengan Google Earth Web,
    Mobile, dan Desktop:
    1. odm_orthophoto_google_earth.kmz (Level 4, ~3300px)
    2. odm_orthophoto_google_earth_lite.kmz (Level 3, ~1600px)
    Berkas asli odm_orthophoto.kmz tetap dipertahankan utuh.
    """
    if not src_kmz_path or not os.path.isfile(src_kmz_path):
        return []

    from PySide6.QtCore import QByteArray, QBuffer, QIODevice, Qt
    from PySide6.QtGui import QImage, QPainter

    out_dir = os.path.dirname(os.path.abspath(src_kmz_path))
    created_files: List[str] = []

    try:
        with zipfile.ZipFile(src_kmz_path, "r") as z:
            names_set = set(z.namelist())
            kml_ref = "0/0/0.kml" if "0/0/0.kml" in names_set else ("doc.kml" if "doc.kml" in names_set else None)
            if not kml_ref:
                return []

            kml_text = z.read(kml_ref).decode("utf-8", errors="replace")
            m_n = re.search(r"<north>([\d.\-]+)</north>", kml_text)
            m_s = re.search(r"<south>([\d.\-]+)</south>", kml_text)
            m_e = re.search(r"<east>([\d.\-]+)</east>", kml_text)
            m_w = re.search(r"<west>([\d.\-]+)</west>", kml_text)
            if not (m_n and m_s and m_e and m_w):
                return []

            north, south, east, west = m_n.group(1), m_s.group(1), m_e.group(1), m_w.group(1)

            # Tentukan level yang tersedia di dalam KMZ
            avail_levels = sorted(
                {
                    int(n.split("/")[0])
                    for n in names_set
                    if "/" in n and n.endswith(".png") and n.split("/")[0].isdigit()
                }
            )
            if not avail_levels:
                return []

            variants = [
                ("odm_orthophoto_google_earth.kmz", min(4, max(avail_levels))),
                ("odm_orthophoto_google_earth_lite.kmz", min(3, max(avail_levels))),
            ]

            for out_filename, lvl in variants:
                sample_key = f"{lvl}/0/0.png"
                if sample_key not in names_set:
                    continue

                n_grid = 2**lvl
                sample_tile = QImage.fromData(z.read(sample_key))
                tw, th = sample_tile.width(), sample_tile.height()
                if tw <= 0 or th <= 0:
                    continue

                canvas = QImage(tw * n_grid, th * n_grid, QImage.Format_ARGB32)
                canvas.fill(Qt.transparent)
                painter = QPainter(canvas)

                for x in range(n_grid):
                    for y in range(n_grid):
                        t_key = f"{lvl}/{x}/{y}.png"
                        if t_key in names_set:
                            t_img = QImage.fromData(z.read(t_key))
                            painter.drawImage(x * tw, (n_grid - 1 - y) * th, t_img)
                painter.end()

                ba = QByteArray()
                buf = QBuffer(ba)
                buf.open(QIODevice.WriteOnly)
                canvas.save(buf, "PNG")
                png_bytes = bytes(ba)

                safe_label = xml_escape(project_label)
                doc_kml = (
                    '<?xml version="1.0" encoding="UTF-8"?>\n'
                    '<kml xmlns="http://www.opengis.net/kml/2.2">\n'
                    "  <Document>\n"
                    f"    <name>{safe_label}</name>\n"
                    "    <GroundOverlay>\n"
                    f"      <name>{safe_label}</name>\n"
                    "      <Icon>\n"
                    "        <href>orthophoto.png</href>\n"
                    "      </Icon>\n"
                    "      <LatLonBox>\n"
                    f"        <north>{north}</north>\n"
                    f"        <south>{south}</south>\n"
                    f"        <east>{east}</east>\n"
                    f"        <west>{west}</west>\n"
                    "      </LatLonBox>\n"
                    "    </GroundOverlay>\n"
                    "  </Document>\n"
                    "</kml>\n"
                )

                dst_path = os.path.join(out_dir, out_filename)
                with zipfile.ZipFile(dst_path, "w", compression=zipfile.ZIP_DEFLATED) as zout:
                    zout.writestr("doc.kml", doc_kml.encode("utf-8"))
                    zout.writestr("orthophoto.png", png_bytes)

                created_files.append(dst_path)
    except Exception:
        pass

    return created_files
