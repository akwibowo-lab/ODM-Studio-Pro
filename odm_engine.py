"""
Modul engine ODM: pemanggilan Docker CLI, runner proses streaming,
dan pemeriksaan diagnostik sistem.
DILARANG mengimpor library GUI apa pun (zero GUI dependencies).
"""

import os
import re
import shutil
import subprocess
import threading
import time
from typing import Optional, Callable, List, Dict, Any

from config import (
    DOCKER_EXE,
    get_silent_kwargs,
    get_disk_free_gb,
)
from log_parser import parse_stage_progress

ODM_IMAGE_GPU = "opendronemap/odm:gpu"
ODM_IMAGE_CPU = "opendronemap/odm:latest"


def get_odm_image_name(use_gpu: bool = True) -> str:
    """Image ODM yang dipakai: varian GPU (CUDA) bila ada NVIDIA, varian CPU bila tidak."""
    return ODM_IMAGE_GPU if use_gpu else ODM_IMAGE_CPU


def decide_use_gpu(has_nvidia: bool, force_cpu: bool = False) -> bool:
    """GPU dipakai hanya bila NVIDIA terdeteksi dan pengguna tidak memilih 'Paksa CPU'."""
    return bool(has_nvidia) and not force_cpu

PRESET_OPTIONS: Dict[str, str] = {
    "Peta 2D Cepat (Medium, Skip 3D, DTM+DSM, KMZ)": "--feature-quality medium --pc-quality medium --dsm --dtm --skip-3dmodel --orthophoto-resolution 0 --build-overview --orthophoto-kmz",
    "Kualitas Maksimal (High, SIFT 40k, Ada 3D, KMZ)": "--feature-type sift --min-num-features 40000 --feature-quality high --pc-quality high --dsm --orthophoto-resolution 0 --build-overview --orthophoto-kmz",
    "Dataset Masif (+500 foto, Split Mode, KMZ)": "--feature-quality medium --pc-quality medium --split 400 --split-overlap 150 --dsm --dtm --skip-3dmodel --orthophoto-resolution 0 --orthophoto-kmz",
}


def is_docker_installed() -> bool:
    """Memeriksa apakah Docker Desktop atau biner docker terpasang di sistem."""
    if os.path.exists(DOCKER_EXE):
        return True
    try:
        res = subprocess.run(
            ["docker", "--version"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            **get_silent_kwargs(),
        )
        return res.returncode == 0
    except Exception:
        return False


def check_docker_status() -> Dict[str, Any]:
    """
    Memeriksa ketersediaan dan status aktif Docker Engine.
    Mengembalikan data murni (bukan widget).
    """
    if not is_docker_installed():
        return {
            "installed": False,
            "running": False,
            "badge_text": "❌ Docker Belum Ada",
            "badge_color": "#dc2626",
            "message": "Docker Desktop belum terpasang di PC.",
        }

    try:
        res = subprocess.run(
            ["docker", "info"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=30,
            **get_silent_kwargs(),
        )
        returncode = res.returncode
    except FileNotFoundError:
        return {
            "installed": True,
            "running": False,
            "badge_text": "❌ docker tidak ada di PATH",
            "badge_color": "#dc2626",
            "message": "Docker Desktop terpasang, tetapi perintah 'docker' tidak ditemukan di PATH. "
                       "Buka ulang Docker Desktop atau tambahkan folder Docker\\resources\\bin ke PATH.",
        }
    except (subprocess.TimeoutExpired, OSError):
        returncode = -1

    if returncode == 0:
        return {
            "installed": True,
            "running": True,
            "badge_text": "🟢 Docker Siap",
            "badge_color": "#059669",
            "message": "Docker Engine aktif & siap.",
        }
    else:
        return {
            "installed": True,
            "running": False,
            "badge_text": "🟡 Menyalakan Docker...",
            "badge_color": "#d97706",
            "message": "Docker belum aktif (dapat dinyalakan otomatis).",
        }


def start_docker_desktop_background() -> bool:
    """
    Menyalakan Docker Desktop secara langsung (minimized ke tray) tanpa perantara cmd.exe
    agar path berspasi ('Program Files') tidak rusak oleh quote-escaping Windows.
    """
    if not os.path.exists(DOCKER_EXE):
        return False

    try:
        kwargs = {"close_fds": True}
        if os.name == "nt":
            si = subprocess.STARTUPINFO()
            si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            si.wShowWindow = 7  # SW_SHOWMINNOACTIVE
            kwargs["startupinfo"] = si
            kwargs["creationflags"] = (
                getattr(subprocess, "DETACHED_PROCESS", 0)
                | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            )
        subprocess.Popen([DOCKER_EXE], **kwargs)
        return True
    except Exception:
        return False


def check_odm_image(image_name: str = ODM_IMAGE_GPU) -> bool:
    """Memeriksa ketersediaan Docker image ODM di sistem lokal."""
    try:
        res = subprocess.run(
            ["docker", "image", "inspect", image_name],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            **get_silent_kwargs(),
        )
        return res.returncode == 0
    except Exception:
        return False


def check_gpu_info() -> Dict[str, Any]:
    """
    Mendeteksi akselerasi GPU NVIDIA (CUDA) via nvidia-smi.
    Mengembalikan data murni.
    """
    try:
        gpu_res = subprocess.run(
            ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            **get_silent_kwargs(),
        )
        if gpu_res.returncode == 0 and gpu_res.stdout.strip():
            gpu_name = gpu_res.stdout.strip().splitlines()[0]
            return {
                "has_nvidia": True,
                "name": gpu_name,
                "display_text": f"• Akselerasi GPU : {gpu_name} (CUDA Aktif) ✅",
                "color": "#22c55e",
            }
    except Exception:
        pass

    return {
        "has_nvidia": False,
        "name": "CPU Mode",
        "display_text": "• Akselerasi GPU : CPU Mode (Bisa jalan, disarankan NVIDIA) ℹ️",
        "color": "#94a3b8",
    }


def check_disk_space(path: str) -> Dict[str, Any]:
    """
    Memeriksa kapasitas ruang disk dan mengembalikan status evaluasi:
    - >= 20.0 GB: aman (hijau)
    - 10.0 - 20.0 GB: peringatan (kuning)
    - < 10.0 GB: bahaya/merah
    """
    free_gb = get_disk_free_gb(path)
    if free_gb >= 20.0:
        return {
            "free_gb": free_gb,
            "status": "safe",
            "display_text": f"• Sisa Harddisk   : {free_gb:.1f} GB Bebas (Aman) ✅",
            "color": "#22c55e",
        }
    elif free_gb >= 10.0:
        return {
            "free_gb": free_gb,
            "status": "warning",
            "display_text": f"• Sisa Harddisk   : {free_gb:.1f} GB Bebas (Peringatan: Disarankan min 20GB) ⚠️",
            "color": "#eab308",
        }
    else:
        return {
            "free_gb": free_gb,
            "status": "danger",
            "display_text": f"• Sisa Harddisk   : {free_gb:.1f} GB (Kurang, minimal butuh 20GB) ❌",
            "color": "#ef4444",
        }


def generate_container_name(proj_name: str, timestamp: Optional[int] = None) -> str:
    """Membuat nama container unik dan valid: odmstudio_<proyek>_<timestamp>."""
    if timestamp is None:
        timestamp = int(time.time())
    clean_proj = re.sub(r"[^a-zA-Z0-9_.-]", "_", proj_name)
    return f"odmstudio_{clean_proj}_{timestamp}"


def build_odm_command(
    workspace_dir: str,
    proj_name: str,
    mode: str = "preset",
    preset_name: Optional[str] = None,
    custom_quality: str = "MEDIUM",
    check_dsm: bool = True,
    check_dtm: bool = True,
    check_kmz: bool = True,
    check_skip3d: bool = True,
    timestamp: Optional[int] = None,
    container_name: Optional[str] = None,
    use_gpu: bool = True,
) -> List[str]:
    """
    Perakitan perintah CLI Docker ODM. Fungsi murni.
    Menambahkan parameter --name odmstudio_<proyek>_<timestamp> untuk pengelolaan siklus hidup container.
    use_gpu=False memakai image CPU tanpa '--gpus all' agar bisa jalan di PC tanpa NVIDIA.
    """
    if mode == "preset":
        if not preset_name:
            preset_name = list(PRESET_OPTIONS.keys())[0]
        flags = PRESET_OPTIONS[preset_name]
    else:
        q = custom_quality
        if q == "HIGH":
            q_flags = "--feature-type sift --min-num-features 40000 --feature-quality high --pc-quality high"
        else:
            q_flags = "--feature-quality medium --pc-quality medium"

        out_flags = ["--orthophoto-resolution 0", "--build-overview"]
        if check_dsm:
            out_flags.append("--dsm")
        if check_dtm:
            out_flags.append("--dtm")
        if check_kmz:
            out_flags.append("--orthophoto-kmz")
        if check_skip3d:
            out_flags.append("--skip-3dmodel")
        flags = f"{q_flags} {' '.join(out_flags)}"

    actual_cname = container_name or generate_container_name(proj_name, timestamp)
    workspace_docker = workspace_dir.replace("\\", "/")
    docker_cmd = [
        "docker", "run", "-i", "--rm",
        "--name", actual_cname,
        "-v", f"{workspace_docker}:/datasets",
    ]
    if use_gpu:
        docker_cmd += ["--gpus", "all"]
    docker_cmd += [
        get_odm_image_name(use_gpu),
        "--project-path", "/datasets",
        proj_name
    ] + flags.split()
    return docker_cmd


class ODMProcessRunner:
    """
    Runner proses Docker ODM asinkron dengan pemantauan streaming log baris per baris.
    Memanggil callback murni (tanpa menyentuh widget UI langsung).
    """

    def __init__(self):
        self.process: Optional[subprocess.Popen] = None
        self.container_name: Optional[str] = None
        self._is_running = False

    def is_running(self) -> bool:
        return self._is_running

    def start(
        self,
        cmd_list: List[str],
        container_name: Optional[str] = None,
        on_line: Optional[Callable[[str], None]] = None,
        on_progress: Optional[Callable[[float, str], None]] = None,
        on_finish: Optional[Callable[[int], None]] = None,
    ) -> None:
        """Memulai proses di background thread dan mengalirkan log secara real-time."""
        self._is_running = True
        self.container_name = container_name
        if not self.container_name and "--name" in cmd_list:
            idx = cmd_list.index("--name")
            if idx + 1 < len(cmd_list):
                self.container_name = cmd_list[idx + 1]

        def _worker():
            ret = -1
            proc = None
            try:
                # encoding eksplisit: default Windows (cp1252) bisa gagal membaca byte UTF-8
                # dari log ODM dan menghentikan loop baca sementara container tetap jalan.
                proc = subprocess.Popen(
                    cmd_list,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                    **get_silent_kwargs(),
                )
                self.process = proc

                for line in iter(proc.stdout.readline, ""):
                    clean_line = line.strip()
                    if clean_line:
                        if on_line:
                            on_line(clean_line)
                        if on_progress:
                            prog = parse_stage_progress(clean_line)
                            if prog:
                                on_progress(prog[0], prog[1])

                proc.stdout.close()
                ret = proc.wait()
            except Exception as e:
                if on_line:
                    on_line(f"[EXCEPTION] {e}")
                # Pemantauan putus: jangan biarkan container berjalan tanpa pengawasan.
                if proc is not None and proc.poll() is None:
                    self._abort_orphan(proc, on_line)
            finally:
                self.process = None
                self._is_running = False
                if on_finish:
                    on_finish(ret)

        thread = threading.Thread(target=_worker, daemon=True)
        thread.start()

    def _abort_orphan(self, proc: subprocess.Popen, on_line: Optional[Callable[[str], None]]) -> None:
        """Menghentikan container dan proses docker run setelah loop baca log gagal."""
        if self.container_name:
            if on_line:
                on_line(f"[STOP] Menghentikan container '{self.container_name}' karena log tidak bisa dibaca.")
            try:
                subprocess.run(
                    ["docker", "kill", self.container_name],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=30,
                    **get_silent_kwargs(),
                )
            except Exception as e_kill:
                if on_line:
                    on_line(f"[ERROR] docker kill gagal: {e_kill}")
        try:
            proc.terminate()
        except Exception:
            pass

    def stop(self, on_log: Optional[Callable[[str], None]] = None) -> None:
        """
        Menghentikan container Docker secara bersih:
        1. Menjalankan 'docker stop -t 15 <container_name>'
        2. Jika timeout / gagal, menjalankan 'docker kill <container_name>'
        3. Memanggil process.terminate() sebagai cadangan
        Bila Docker tak merespons, dilaporkan via on_log/callback.
        """
        if self.container_name:
            cname = self.container_name
            if on_log:
                on_log(f"[STOP] Menghentikan container Docker '{cname}' (timeout 15s)...")
            try:
                res = subprocess.run(
                    ["docker", "stop", "-t", "15", cname],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    timeout=20,
                    **get_silent_kwargs(),
                )
                if res.returncode == 0:
                    if on_log:
                        on_log(f"[STOP] Container Docker '{cname}' berhasil dihentikan.")
                else:
                    if on_log:
                        on_log(f"[WARN] docker stop mengembalikan status {res.returncode}. Memaksa docker kill...")
                    subprocess.run(
                        ["docker", "kill", cname],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        **get_silent_kwargs(),
                    )
            except subprocess.TimeoutExpired:
                if on_log:
                    on_log(f"[WARN] docker stop timeout 15s! Menjalankan docker kill '{cname}'...")
                try:
                    subprocess.run(
                        ["docker", "kill", cname],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        **get_silent_kwargs(),
                    )
                except Exception as e_kill:
                    if on_log:
                        on_log(f"[ERROR] docker kill gagal: {e_kill}")
            except Exception as e:
                if on_log:
                    on_log(f"[ERROR] Docker tidak merespons: {e}")

        if self.process:
            try:
                self.process.terminate()
            except Exception:
                pass
            self.process = None

        self._is_running = False
        self.container_name = None


def trigger_system_shutdown(timeout_seconds: int = 60, message: str = "ODM Studio: Pemrosesan peta drone telah selesai. Mematikan komputer...") -> None:
    """Memicu shutdown sistem Windows dengan jeda hitung mundur."""
    subprocess.run(
        ["shutdown", "/s", "/t", str(timeout_seconds), "/c", message],
        **get_silent_kwargs(),
    )


def cancel_system_shutdown() -> bool:
    """Membatalkan rencana shutdown sistem Windows via shutdown /a."""
    try:
        res = subprocess.run(
            ["shutdown", "/a"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            **get_silent_kwargs(),
        )
        return res.returncode == 0
    except Exception:
        return False


GIT_SH_CANDIDATES = [
    r"C:\Program Files\Git\bin\sh.exe",
    r"C:\Program Files (x86)\Git\bin\sh.exe",
]

SH_MISSING_MESSAGE = (
    "[WEBODM ERROR] Perintah 'sh' tidak ditemukan. WebODM butuh Git for Windows "
    "(https://git-scm.com/download/win). Pasang lalu buka ulang ODM Studio."
)


def find_sh_executable() -> Optional[str]:
    """Mencari 'sh' (Git Bash) untuk menjalankan webodm.sh: PATH dulu, lalu lokasi instalasi Git standar."""
    found = shutil.which("sh")
    if found:
        return found
    local_app = os.environ.get("LOCALAPPDATA")
    candidates = list(GIT_SH_CANDIDATES)
    if local_app:
        candidates.append(os.path.join(local_app, "Programs", "Git", "bin", "sh.exe"))
    for cand in candidates:
        if os.path.isfile(cand):
            return cand
    return None


def start_webodm_process(webodm_path: str, workspace_dir: str, on_line: Optional[Callable[[str], None]] = None) -> int:
    """Menjalankan server WebODM via sh webodm.sh start."""
    sh = find_sh_executable()
    if not sh:
        if on_line:
            on_line(SH_MISSING_MESSAGE)
        return -1
    cmd = [sh, "webodm.sh", "start", "--gpu", "--data", workspace_dir]
    try:
        proc = subprocess.run(
            cmd,
            cwd=webodm_path,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            **get_silent_kwargs(),
        )
        if on_line and proc.stdout:
            for line in proc.stdout.splitlines():
                if line.strip():
                    on_line(line.strip())
        return proc.returncode
    except Exception as e:
        if on_line:
            on_line(f"[WEBODM ERROR] Gagal memulai WebODM: {e}")
        return -1


def stop_webodm_process(webodm_path: str, on_line: Optional[Callable[[str], None]] = None) -> int:
    """Menghentikan server WebODM via sh webodm.sh stop."""
    sh = find_sh_executable()
    if not sh:
        if on_line:
            on_line(SH_MISSING_MESSAGE)
        return -1
    cmd = [sh, "webodm.sh", "stop"]
    try:
        proc = subprocess.run(
            cmd,
            cwd=webodm_path,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            **get_silent_kwargs(),
        )
        if on_line and proc.stdout:
            for line in proc.stdout.splitlines():
                if line.strip():
                    on_line(line.strip())
        return proc.returncode
    except Exception as e:
        if on_line:
            on_line(f"[ERROR] Gagal mematikan WebODM: {e}")
        return -1


def shutdown_wsl() -> int:
    """Mengeksekusi wsl --shutdown untuk membebaskan RAM."""
    try:
        res = subprocess.run(
            ["wsl", "--shutdown"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            **get_silent_kwargs(),
        )
        return res.returncode
    except Exception:
        return -1
