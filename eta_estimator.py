"""
Estimator sisa waktu pemrosesan (ETA) untuk ODM Studio Pro.
Logika murni tanpa dependensi GUI. Memakai bobot tahap ODM non-linear,
kalibrasi kecepatan saat perpindahan tahap agar countdown selalu mundur mulus,
dan riwayat lokal ringan (eta_history.json) untuk perkiraan sejak awal proses.
"""

import json
import os
import statistics
import time
from typing import Any, Dict, List, Optional, Tuple

import config

MAX_HISTORY_ENTRIES = 30
MIN_CALIBRATION_WORK = 0.10
MIN_CALIBRATION_ELAPSED_SEC = 45.0
MIN_RECORD_DURATION_SEC = 10.0

# Kurva kumulatif (progress_odm, porsi_waktu_kumulatif) berbasis benchmark durasi tahap ODM.
# Full 3D dikalibrasi dari benchmark nyata 110 foto preset High (2612-07_Test4-High, 3559s).
_WORK_ANCHORS_FULL_3D: List[Tuple[float, float]] = [
    (0.00, 0.00),
    (0.10, 0.02),
    (0.20, 0.13),
    (0.35, 0.17),
    (0.50, 0.21),
    (0.68, 0.57),
    (0.75, 0.70),
    (0.80, 0.72),
    (0.85, 0.83),
    (0.88, 0.95),
    (0.95, 0.96),
    (1.00, 1.00),
]

_WORK_ANCHORS_SKIP_3D: List[Tuple[float, float]] = [
    (0.00, 0.00),
    (0.10, 0.03),
    (0.20, 0.14),
    (0.35, 0.19),
    (0.50, 0.23),
    (0.68, 0.28),
    (0.75, 0.55),
    (0.80, 0.58),
    (0.85, 0.65),
    (0.88, 0.78),
    (0.95, 0.88),
    (1.00, 1.00),
]


def _normalize_progress(progress: float) -> float:
    val = float(progress)
    if val > 1.0:
        val = val / 100.0
    return max(0.0, min(1.0, val))


def work_fraction(progress: float, skip_3d: bool = False) -> float:
    """Memetakan progres ODM (0..1 atau 0..100) ke porsi beban waktu kumulatif (0.0..1.0)."""
    val = _normalize_progress(progress)
    anchors = _WORK_ANCHORS_SKIP_3D if skip_3d else _WORK_ANCHORS_FULL_3D

    for idx in range(1, len(anchors)):
        p0, w0 = anchors[idx - 1]
        p1, w1 = anchors[idx]
        if val <= p1:
            span = p1 - p0
            if span <= 0:
                return w1
            ratio = (val - p0) / span
            return w0 + ratio * (w1 - w0)
    return 1.0


def get_eta_history_path() -> str:
    """Lokasi eta_history.json sejajar dengan config.json agar mengikuti mode portable/%APPDATA%."""
    base_dir = os.path.dirname(config.CONFIG_FILE) or "."
    return os.path.join(base_dir, "eta_history.json")


def load_eta_history(history_path: Optional[str] = None) -> List[Dict[str, Any]]:
    """Membaca riwayat durasi proses ODM. Mengembalikan daftar kosong bila berkas belum ada atau rusak."""
    path = history_path or get_eta_history_path()
    if not os.path.isfile(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, list):
            return []
        valid: List[Dict[str, Any]] = []
        for item in data:
            if not isinstance(item, dict):
                continue
            total_sec = item.get("total_sec")
            if isinstance(total_sec, (int, float)) and total_sec > 0:
                valid.append(item)
        return valid[-MAX_HISTORY_ENTRIES:]
    except (OSError, ValueError, TypeError):
        return []


def save_eta_history(entries: List[Dict[str, Any]], history_path: Optional[str] = None) -> bool:
    """Menyimpan maks. 30 entri riwayat durasi proses ODM secara aman."""
    path = history_path or get_eta_history_path()
    trimmed = list(entries)[-MAX_HISTORY_ENTRIES:]
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(trimmed, f, indent=2)
        return True
    except OSError:
        return False


def estimate_prior_total_seconds(
    history: List[Dict[str, Any]],
    photo_count: int,
    use_gpu: bool,
    skip_3d: bool,
) -> Optional[float]:
    """
    Menghitung estimasi awal total durasi (detik) dari riwayat proses serupa.
    Prioritas: cocok (use_gpu & skip_3d) -> cocok use_gpu saja.
    Memakai median detik-per-foto bila photo_count > 0 agar tahan terhadap outlier.
    """
    if not history:
        return None

    exact = [
        h for h in history
        if bool(h.get("use_gpu", True)) == bool(use_gpu)
        and bool(h.get("skip_3d", False)) == bool(skip_3d)
    ]
    candidates = exact or [
        h for h in history
        if bool(h.get("use_gpu", True)) == bool(use_gpu)
    ]
    if not candidates:
        return None

    if photo_count > 0:
        rates = [
            float(h["total_sec"]) / float(h["photo_count"])
            for h in candidates
            if isinstance(h.get("photo_count"), (int, float)) and h["photo_count"] > 0
        ]
        if rates:
            return max(1.0, statistics.median(rates) * photo_count)

    totals = [float(h["total_sec"]) for h in candidates if h.get("total_sec", 0) > 0]
    if not totals:
        return None
    return max(1.0, statistics.median(totals))


def format_eta(remaining_sec: Optional[float], progress: Optional[float] = None) -> str:
    """Memformat sisa waktu (detik) menjadi label ringkas bahasa Indonesia."""
    if remaining_sec is None:
        return "Menghitung estimasi..."
    if remaining_sec <= 0 and progress is not None and _normalize_progress(progress) < 0.95:
        return "Menyesuaikan estimasi..."
    if remaining_sec < 60:
        return "Sisa < 1m (perkiraan)"

    total_mins = int(round(remaining_sec / 60.0))
    hrs, mins = divmod(total_mins, 60)
    if hrs > 0 and mins > 0:
        return f"Sisa ~{hrs}j {mins}m (perkiraan)"
    if hrs > 0:
        return f"Sisa ~{hrs}j (perkiraan)"
    return f"Sisa ~{mins}m (perkiraan)"


class ETAEstimator:
    """Pelacak estimasi sisa waktu untuk satu sesi eksekusi ODM."""

    def __init__(
        self,
        start_time: Optional[float] = None,
        photo_count: int = 0,
        use_gpu: bool = True,
        skip_3d: bool = False,
        history: Optional[List[Dict[str, Any]]] = None,
        history_path: Optional[str] = None,
        min_calibration_elapsed: float = MIN_CALIBRATION_ELAPSED_SEC,
        min_record_duration: float = MIN_RECORD_DURATION_SEC,
    ):
        self.start_time = time.time() if start_time is None else float(start_time)
        self.photo_count = max(0, int(photo_count))
        self.use_gpu = bool(use_gpu)
        self.skip_3d = bool(skip_3d)
        self.history_path = history_path
        self.min_calibration_elapsed = float(min_calibration_elapsed)
        self.min_record_duration = float(min_record_duration)

        loaded = list(history) if history is not None else load_eta_history(history_path)
        self._history = loaded
        self.current_progress = 0.0
        self.estimated_total_sec: Optional[float] = estimate_prior_total_seconds(
            loaded, self.photo_count, self.use_gpu, self.skip_3d
        )

    def update_progress(self, progress: float, now: Optional[float] = None) -> None:
        """
        Memperbarui progres secara monotonik dan mengkalibrasi ulang estimasi total durasi
        hanya saat progres naik ke tonggak baru agar hitungan sisa waktu mundur mulus di antara tahap.
        """
        val = _normalize_progress(progress)
        if val <= self.current_progress:
            return
        self.current_progress = val

        current_time = time.time() if now is None else float(now)
        elapsed = max(0.0, current_time - self.start_time)
        if val >= 1.0:
            self.estimated_total_sec = elapsed
            return

        w = work_fraction(val, skip_3d=self.skip_3d)
        if w < MIN_CALIBRATION_WORK or elapsed < self.min_calibration_elapsed:
            return

        observed_total = elapsed / w
        if self.estimated_total_sec is None:
            self.estimated_total_sec = observed_total
        else:
            # Bobot adaptif: makin besar porsi kerja selesai, makin kuat kepercayaan ke kecepatan aktual.
            alpha = min(0.75, max(0.30, w))
            self.estimated_total_sec = (1.0 - alpha) * self.estimated_total_sec + alpha * observed_total

    def estimate_remaining(self, now: Optional[float] = None) -> Optional[float]:
        """Mengembalikan perkiraan sisa waktu (detik), atau None bila belum cukup data."""
        if self.current_progress >= 1.0:
            return 0.0
        if self.estimated_total_sec is None:
            return None
        current_time = time.time() if now is None else float(now)
        elapsed = max(0.0, current_time - self.start_time)
        return max(0.0, self.estimated_total_sec - elapsed)

    def record_completion(self, now: Optional[float] = None) -> bool:
        """Menyimpan durasi proses yang selesai sukses ke riwayat lokal."""
        current_time = time.time() if now is None else float(now)
        total_sec = max(0.0, current_time - self.start_time)
        if total_sec < self.min_record_duration:
            return False

        entry = {
            "photo_count": self.photo_count,
            "use_gpu": self.use_gpu,
            "skip_3d": self.skip_3d,
            "total_sec": round(total_sec, 1),
            "timestamp": int(current_time),
        }
        updated = self._history + [entry]
        ok = save_eta_history(updated, history_path=self.history_path)
        if ok:
            self._history = updated[-MAX_HISTORY_ENTRIES:]
        return ok
