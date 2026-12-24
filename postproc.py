"""
Fondasi pascapemrosesan ODM Studio Pro: perakitan perintah Docker,
validasi nama folder/skrip, penyalinan skrip ke folder proyek,
pendataan berkas hasil ODM, serta pembacaan hasil pemeriksaan image.
DILARANG mengimpor PySide6 atau modul ui apa pun (zero GUI dependencies).
"""

import json
import os
import re
import shutil
import sys
import time
from typing import Any

POSTPROC_DIR = "odm_studio"
SCRIPTS_SUBDIR = ".scripts"
KNOWN_SCRIPTS: tuple[str, ...] = (
    "cek.py",
    "koordinat.py",
    "kontur.py",
    "titik_tinggi.py",
)
CHECK_OUTPUT_PREFIX = "ODMSTUDIO_CEK "

# Urutan tetap kunci keluaran hasil utama ODM
RESULT_FILE_PATHS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("ortho", ("odm_orthophoto", "odm_orthophoto.tif")),
    ("dsm", ("odm_dem", "dsm.tif")),
    ("dtm", ("odm_dem", "dtm.tif")),
    ("pointcloud", ("odm_georeferencing", "odm_georeferenced_model.laz")),
    ("laporan", ("odm_report", "report.pdf")),
    ("statistik", ("odm_report", "stats.json")),
)

# Skrip pembuka bash di dalam container agar mendukung dua tata letak image ODM:
# - ODM >= 3.6 (pixi): meneruskan argumen lewat /code/scripts/docker-entrypoint.sh
# - ODM 3.5.x: menambahkan /code/SuperBuild/install/bin di akhir PATH lalu exec
CONTAINER_PRELUDE = (
    'if [ -f /code/scripts/docker-entrypoint.sh ]; then '
    'exec bash /code/scripts/docker-entrypoint.sh "$@"; '
    'else '
    'export PATH="$PATH:/code/SuperBuild/install/bin"; '
    'exec "$@"; '
    'fi'
)


class PostprocError(ValueError):
    """Kesalahan validasi atau persiapan tugas pascapemrosesan."""


def _validate_folder_name(name: str, label: str) -> str:
    """Memastikan nama berupa satu nama folder biasa tanpa path traversal."""
    if not isinstance(name, str) or not name or not name.strip():
        raise PostprocError(f"{label} tidak boleh kosong.")
    if name in (".", "..") or name.strip() in (".", ".."):
        raise PostprocError(f"{label} tidak valid: '{name}'.")
    if any(ch in name for ch in ("/", "\\", ":", "\x00")):
        raise PostprocError(
            f"{label} tidak boleh mengandung karakter '/', '\\', atau ':': '{name}'."
        )
    return name


def generate_post_container_name(
    proj_name: str, timestamp: int | None = None
) -> str:
    """Membuat nama container pascapemrosesan yang unik: odmstudio_post_<proyek>_<ts>."""
    if timestamp is None:
        timestamp = int(time.time())
    clean_proj = re.sub(r"[^a-zA-Z0-9_.-]", "_", proj_name)
    return f"odmstudio_post_{clean_proj}_{timestamp}"


def build_job_command(
    workspace_dir: str,
    proj_name: str,
    script_name: str,
    params: dict[str, Any],
    image: str,
    container_name: str | None = None,
    timestamp: int | None = None,
) -> list[str]:
    """
    Merakit daftar argumen Docker untuk menjalankan satu skrip pascapemrosesan.
    Fungsi murni: tidak menyentuh sistem berkas dan tidak mengubah dict params pemanggil.
    """
    if not isinstance(workspace_dir, str) or not workspace_dir.strip():
        raise PostprocError("Folder workspace tidak boleh kosong.")
    _validate_folder_name(proj_name, "Nama proyek")
    if not isinstance(script_name, str) or script_name not in KNOWN_SCRIPTS:
        raise PostprocError(f"Skrip pascapemrosesan tidak dikenal: '{script_name}'.")
    if not isinstance(params, dict):
        raise PostprocError("Parameter tugas harus berupa dict.")
    if not isinstance(image, str) or not image.strip():
        raise PostprocError("Nama Docker image tidak boleh kosong.")

    actual_cname = container_name or generate_post_container_name(proj_name, timestamp)
    workspace_docker = workspace_dir.replace("\\", "/")

    payload = dict(params)
    payload["proyek"] = f"/datasets/{proj_name}"
    params_json = json.dumps(payload, ensure_ascii=True)
    script_in_container = (
        f"/datasets/{proj_name}/{POSTPROC_DIR}/{SCRIPTS_SUBDIR}/{script_name}"
    )

    return [
        "docker",
        "run",
        "-i",
        "--rm",
        "--name",
        actual_cname,
        "-v",
        f"{workspace_docker}:/datasets",
        "-e",
        "PYTHONUNBUFFERED=1",
        "-e",
        "PYTHONIOENCODING=utf-8",
        "--entrypoint",
        "bash",
        image,
        "-c",
        CONTAINER_PRELUDE,
        "odmstudio",
        "python3",
        script_in_container,
        params_json,
    ]


def ensure_output_dir(workspace_dir: str, proj_name: str, kind: str) -> str:
    """
    Membuat folder keluaran <proyek>/odm_studio/<kind> dan mengembalikan jalurnya.
    Melempar PostprocError bila nama tidak valid atau folder proyek belum ada.
    """
    if not isinstance(workspace_dir, str) or not workspace_dir.strip():
        raise PostprocError("Folder workspace tidak boleh kosong.")
    _validate_folder_name(proj_name, "Nama proyek")
    _validate_folder_name(kind, "Jenis keluaran")

    proj_dir = os.path.join(workspace_dir, proj_name)
    if not os.path.isdir(proj_dir):
        raise PostprocError(f"Folder proyek tidak ditemukan: {proj_dir}")

    out_dir = os.path.join(proj_dir, POSTPROC_DIR, kind)
    os.makedirs(out_dir, exist_ok=True)
    return os.path.abspath(out_dir)


def get_bundled_scripts_dir() -> str:
    """Mengembalikan jalur folder postproc_scripts bawaan (mendukung PyInstaller)."""
    base_dir = getattr(sys, "_MEIPASS", None)
    if not base_dir:
        base_dir = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base_dir, "postproc_scripts")


def install_scripts(workspace_dir: str, proj_name: str) -> str:
    """
    Menyalin semua berkas .py dari folder postproc_scripts bawaan ke
    <proyek>/odm_studio/.scripts/, menimpa salinan lama, lalu mengembalikan jalurnya.
    """
    if not isinstance(workspace_dir, str) or not workspace_dir.strip():
        raise PostprocError("Folder workspace tidak boleh kosong.")
    _validate_folder_name(proj_name, "Nama proyek")

    proj_dir = os.path.join(workspace_dir, proj_name)
    if not os.path.isdir(proj_dir):
        raise PostprocError(f"Folder proyek tidak ditemukan: {proj_dir}")

    src_dir = get_bundled_scripts_dir()
    if not os.path.isdir(src_dir):
        raise PostprocError(f"Folder skrip pascapemrosesan tidak ditemukan: {src_dir}")

    dst_dir = os.path.join(proj_dir, POSTPROC_DIR, SCRIPTS_SUBDIR)
    os.makedirs(dst_dir, exist_ok=True)

    for entry in sorted(os.listdir(src_dir)):
        if not entry.endswith(".py"):
            continue
        src_file = os.path.join(src_dir, entry)
        if os.path.isfile(src_file):
            shutil.copy2(src_file, os.path.join(dst_dir, entry))

    return os.path.abspath(dst_dir)


def list_result_files(workspace_dir: str, proj_name: str) -> dict[str, str | None]:
    """
    Mendata berkas hasil utama ODM di folder proyek dengan urutan kunci tetap.
    Mengembalikan None bila berkas tidak ada atau berukuran 0 byte.
    """
    _validate_folder_name(proj_name, "Nama proyek")

    results: dict[str, str | None] = {}
    if not isinstance(workspace_dir, str) or not workspace_dir.strip():
        for key, _ in RESULT_FILE_PATHS:
            results[key] = None
        return results

    proj_dir = os.path.join(workspace_dir, proj_name)
    for key, rel_parts in RESULT_FILE_PATHS:
        candidate = os.path.join(proj_dir, *rel_parts)
        try:
            if os.path.isfile(candidate) and os.path.getsize(candidate) > 0:
                results[key] = os.path.abspath(candidate)
            else:
                results[key] = None
        except OSError:
            results[key] = None
    return results


def parse_check_output(lines: list[str]) -> dict[str, Any]:
    """
    Mencari baris berawalan 'ODMSTUDIO_CEK ' diikuti JSON dan mengembalikan dict hasilnya.
    Mengembalikan {} bila baris tidak ditemukan atau JSON rusak.
    """
    for line in lines:
        if not isinstance(line, str):
            continue
        stripped = line.strip()
        if not stripped.startswith(CHECK_OUTPUT_PREFIX):
            continue
        raw_json = stripped[len(CHECK_OUTPUT_PREFIX):]
        try:
            parsed = json.loads(raw_json)
        except (ValueError, TypeError):
            return {}
        if isinstance(parsed, dict):
            return parsed
        return {}
    return {}


def is_image_capable(info: dict[str, Any]) -> bool:
    """Mengembalikan True hanya bila gdal, numpy, dan pyproj bernilai benar (tersedia)."""
    if not isinstance(info, dict):
        return False
    return (
        bool(info.get("gdal"))
        and bool(info.get("numpy"))
        and bool(info.get("pyproj"))
    )
