"""
Skrip pemeriksaan kesiapan pustaka pascapemrosesan di dalam container ODM.
Mencetak satu baris berawalan ODMSTUDIO_CEK diikuti JSON versi gdal, numpy, pyproj,
dan pdal, lalu selalu keluar dengan kode 0 walau ada paket yang tidak tersedia.
Kompatibel dengan Python 3.8 hingga Python 3.12.
"""

import json
import re
import subprocess


def _cek_gdal():
    """Mengembalikan string versi GDAL atau None bila tidak tersedia."""
    try:
        from osgeo import gdal

        versi = getattr(gdal, "__version__", None)
        if versi:
            return str(versi)
        if hasattr(gdal, "VersionInfo"):
            return str(gdal.VersionInfo("RELEASE_NAME"))
        return None
    except Exception:
        return None


def _cek_numpy():
    """Mengembalikan string versi NumPy atau None bila tidak tersedia."""
    try:
        import numpy

        versi = getattr(numpy, "__version__", None)
        return str(versi) if versi else None
    except Exception:
        return None


def _cek_pyproj():
    """Mengembalikan string versi pyproj atau None bila tidak tersedia."""
    try:
        import pyproj

        versi = getattr(pyproj, "__version__", None)
        return str(versi) if versi else None
    except Exception:
        return None


def _cek_pdal():
    """Mengembalikan string versi PDAL dari 'pdal --version' atau None bila tidak ada."""
    try:
        hasil = subprocess.run(
            ["pdal", "--version"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            universal_newlines=True,
            timeout=15,
        )
    except Exception:
        return None

    if hasil.returncode != 0:
        return None

    keluaran = (hasil.stdout or "").strip()
    if not keluaran:
        return None

    cocok = re.search(r"pdal\s+([0-9]+(?:\.[0-9]+)*)", keluaran, re.IGNORECASE)
    if cocok:
        return cocok.group(1)

    for baris in keluaran.splitlines():
        teks = baris.strip().strip("-")
        if teks:
            return teks
    return None


def main():
    """Memeriksa ketersediaan paket pascapemrosesan dan mencetak hasil JSON satu baris."""
    hasil = {
        "gdal": _cek_gdal(),
        "numpy": _cek_numpy(),
        "pyproj": _cek_pyproj(),
        "pdal": _cek_pdal(),
    }
    print("ODMSTUDIO_CEK " + json.dumps(hasil, ensure_ascii=True), flush=True)


if __name__ == "__main__":
    main()
