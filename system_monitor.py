"""
Modul pemantau sumber daya sistem (GPU, VRAM, RAM, Disk) untuk ODM Studio Pro.
Logika murni tanpa import pustaka GUI (zero GUI dependencies).
"""

import os
import shutil
import subprocess
import sys
import threading
import time
from typing import Dict, Any, Optional, Callable

from config import get_silent_kwargs

# Definisi struktur ctypes untuk RAM di Windows (GlobalMemoryStatusEx)
if sys.platform == "win32":
    import ctypes

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]


def parse_nvidia_smi_output(stdout: str) -> Dict[str, Any]:
    """
    Fungsi murni untuk mengurai output teks dari:
    nvidia-smi --query-gpu=utilization.gpu,memory.used,memory.total --format=csv,noheader,nounits
    Contoh output: "45, 2048, 8192"
    """
    if not stdout or not stdout.strip():
        return {
            "available": False,
            "gpu_pct": 0.0,
            "gpu_text": "n/a",
            "vram_pct": 0.0,
            "vram_text": "n/a",
            "vram_used_mb": 0,
            "vram_total_mb": 0,
        }

    first_line = stdout.strip().splitlines()[0]
    parts = [p.strip() for p in first_line.split(",")]
    if len(parts) >= 3:
        try:
            gpu_util = float(parts[0])
            mem_used = float(parts[1])
            mem_total = float(parts[2])
            vram_pct = (mem_used / mem_total * 100.0) if mem_total > 0 else 0.0

            return {
                "available": True,
                "gpu_pct": round(gpu_util, 1),
                "gpu_text": f"{int(round(gpu_util))}%",
                "vram_pct": round(vram_pct, 1),
                "vram_text": f"{mem_used / 1024:.1f} / {mem_total / 1024:.1f} GB",
                "vram_used_mb": int(mem_used),
                "vram_total_mb": int(mem_total),
            }
        except (ValueError, ZeroDivisionError):
            pass

    return {
        "available": False,
        "gpu_pct": 0.0,
        "gpu_text": "n/a",
        "vram_pct": 0.0,
        "vram_text": "n/a",
        "vram_used_mb": 0,
        "vram_total_mb": 0,
    }


def get_gpu_stats() -> Dict[str, Any]:
    """
    Mengambil data penggunaan GPU dan VRAM melalui nvidia-smi.
    Jika tidak tersedia atau timeout, mengembalikan status "n/a" tanpa crash.
    """
    try:
        res = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=utilization.gpu,memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=2.0,
            **get_silent_kwargs(),
        )
        if res.returncode == 0:
            return parse_nvidia_smi_output(res.stdout)
    except Exception:
        pass

    return {
        "available": False,
        "gpu_pct": 0.0,
        "gpu_text": "n/a",
        "vram_pct": 0.0,
        "vram_text": "n/a",
        "vram_used_mb": 0,
        "vram_total_mb": 0,
    }


def get_ram_stats() -> Dict[str, Any]:
    """
    Mengambil statistik RAM fisik via ctypes GlobalMemoryStatusEx di Windows.
    Bebas dependensi psutil.
    """
    if sys.platform == "win32":
        try:
            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                total_bytes = stat.ullTotalPhys
                avail_bytes = stat.ullAvailPhys
                used_bytes = total_bytes - avail_bytes

                total_gb = total_bytes / (1024**3)
                used_gb = used_bytes / (1024**3)
                pct = stat.dwMemoryLoad

                return {
                    "ram_pct": float(pct),
                    "ram_used_gb": round(used_gb, 1),
                    "ram_total_gb": round(total_gb, 1),
                    "ram_text": f"{used_gb:.1f} / {total_gb:.1f} GB",
                }
        except Exception:
            pass

    return {
        "ram_pct": 0.0,
        "ram_used_gb": 0.0,
        "ram_total_gb": 0.0,
        "ram_text": "n/a",
    }


def get_disk_stats(path: Optional[str] = None) -> Dict[str, Any]:
    """
    Mengambil data kapasitas dan ruang bebas disk tempat workspace berada.
    """
    target = path or os.getcwd()
    try:
        drive = os.path.splitdrive(os.path.abspath(target))[0] or target
        total_b, used_b, free_b = shutil.disk_usage(drive)
        total_gb = total_b / (1024**3)
        free_gb = free_b / (1024**3)
        used_gb = used_b / (1024**3)
        pct = (used_gb / total_gb * 100.0) if total_gb > 0 else 0.0

        return {
            "disk_free_gb": round(free_gb, 1),
            "disk_total_gb": round(total_gb, 1),
            "disk_used_pct": round(pct, 1),
            "disk_text": f"{free_gb:.1f} GB bebas",
        }
    except Exception:
        return {
            "disk_free_gb": 0.0,
            "disk_total_gb": 0.0,
            "disk_used_pct": 0.0,
            "disk_text": "n/a",
        }


def get_system_snapshot(workspace_dir: Optional[str] = None) -> Dict[str, Any]:
    """
    Mengambil gabungan data seluruh sumber daya: GPU, VRAM, RAM, Disk.
    """
    gpu = get_gpu_stats()
    ram = get_ram_stats()
    disk = get_disk_stats(workspace_dir)

    return {
        "gpu_pct": gpu["gpu_pct"],
        "gpu_text": gpu["gpu_text"],
        "vram_pct": gpu["vram_pct"],
        "vram_text": gpu["vram_text"],
        "ram_pct": ram["ram_pct"],
        "ram_text": ram["ram_text"],
        "disk_pct": disk["disk_used_pct"],
        "disk_free_gb": disk["disk_free_gb"],
        "disk_text": disk["disk_text"],
    }


class SystemMonitorWorker:
    """
    Worker pemantau sumber daya yang berjalan di thread terpisah.
    Memanggil callback on_stats(stats_dict) tiap `interval_sec`.
    """

    def __init__(
        self,
        workspace_dir: Optional[str] = None,
        interval_sec: float = 2.0,
        on_stats: Optional[Callable[[Dict[str, Any]], None]] = None,
    ):
        self.workspace_dir = workspace_dir
        self.interval_sec = interval_sec
        self.on_stats = on_stats
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self):
        """Memulai loop polling di thread daemon."""
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        while not self._stop_event.is_set():
            stats = get_system_snapshot(self.workspace_dir)
            if self.on_stats and not self._stop_event.is_set():
                try:
                    self.on_stats(stats)
                except Exception:
                    pass
            self._stop_event.wait(self.interval_sec)

    def stop(self):
        """Menghentikan thread pemantauan."""
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        self._thread = None
