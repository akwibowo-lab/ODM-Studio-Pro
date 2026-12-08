"""Tes unit dan integrasi UI untuk ETA Estimator. Bebas subprocess sungguhan."""

import json
import os
import time
from unittest.mock import patch

import pytest

import config
import eta_estimator
from eta_estimator import (
    ETAEstimator,
    MAX_HISTORY_ENTRIES,
    estimate_prior_total_seconds,
    format_eta,
    load_eta_history,
    save_eta_history,
    work_fraction,
)


def test_work_fraction_monotonic_and_bounds():
    for skip_3d in (False, True):
        points = [0.0, 0.10, 0.20, 0.35, 0.50, 0.68, 0.75, 0.80, 0.85, 0.88, 0.95, 1.0]
        vals = [work_fraction(p, skip_3d=skip_3d) for p in points]
        assert vals[0] == 0.0
        assert vals[-1] == 1.0
        assert vals == sorted(vals)
        # Format 0..100 juga didukung.
        assert work_fraction(50, skip_3d=skip_3d) == pytest.approx(work_fraction(0.50, skip_3d=skip_3d))

    # Saat skip_3d=True, porsi kerja di tahap 0.50 lebih besar karena tidak ada meshing/texturing 3D.
    assert work_fraction(0.50, skip_3d=True) > work_fraction(0.50, skip_3d=False)


def test_format_eta_variants():
    assert format_eta(None) == "Menghitung estimasi..."
    assert format_eta(0) == "Sisa < 1m (perkiraan)"
    assert format_eta(45) == "Sisa < 1m (perkiraan)"
    assert format_eta(60) == "Sisa ~1m (perkiraan)"
    assert format_eta(125) == "Sisa ~2m (perkiraan)"
    assert format_eta(3600) == "Sisa ~1j (perkiraan)"
    assert format_eta(5400) == "Sisa ~1j 30m (perkiraan)"
    # Overrun saat progres masih < 95% tidak boleh menampilkan '< 1m'.
    assert format_eta(0, progress=0.50) == "Menyesuaikan estimasi..."
    assert format_eta(0, progress=0.95) == "Sisa < 1m (perkiraan)"


def test_early_opensfm_jump_does_not_lock_bogus_subminute_eta():
    """Lonjakan ke 50% di detik ke-30 saat opensfm baru mulai tidak boleh mengunci ETA < 1m."""
    t0 = 5000.0
    est = ETAEstimator(start_time=t0, photo_count=256, use_gpu=True, skip_3d=True, history=[])

    # Running opensfm stage muncul di t+30s -> masih di bawah MIN_CALIBRATION_ELAPSED_SEC (45s).
    est.update_progress(0.50, now=t0 + 30)
    assert est.estimate_remaining(t0 + 600) is None
    assert format_eta(est.estimate_remaining(t0 + 600), progress=0.50) == "Menghitung estimasi..."

    # Setelah opensfm selesai dan openmvs (68%) mulai di menit ke-22.7 -> kalibrasi realistis (~48m tersisa).
    est.update_progress(0.68, now=t0 + 1362)
    rem = est.estimate_remaining(t0 + 1362)
    assert rem is not None
    assert 2000.0 <= rem <= 4000.0


def test_cold_start_calibrates_and_counts_down_smoothly():
    t0 = 1000.0
    est = ETAEstimator(start_time=t0, photo_count=100, use_gpu=True, skip_3d=False, history=[])

    # Belum ada riwayat dan masih 0% -> belum cukup data.
    assert est.estimate_remaining(t0 + 2) is None

    # Tahap dataset (10%, work_fraction=0.03 < 0.10) -> masih menunggu kalibrasi.
    est.update_progress(0.10, now=t0 + 15)
    assert est.estimate_remaining(t0 + 20) is None

    # Masuk ekstraksi fitur (20%, work_fraction=0.13) pada t0+65s -> est_total = 65 / 0.13 = 500s.
    est.update_progress(0.20, now=t0 + 65)
    rem_a = est.estimate_remaining(t0 + 65)
    rem_b = est.estimate_remaining(t0 + 75)
    rem_c = est.estimate_remaining(t0 + 125)

    assert rem_a == pytest.approx(435.0, abs=1.0)
    # Di antara tahap, sisa waktu wajib turun mulus 1 detik per detik (tidak naik).
    assert rem_b == pytest.approx(rem_a - 10.0, abs=0.1)
    assert rem_c == pytest.approx(rem_a - 60.0, abs=0.1)

    # Jika melebihi perkiraan sementara belum 100%, tidak boleh negatif.
    assert est.estimate_remaining(t0 + 9999) == 0.0

    # Progres turun diabaikan (monotonik).
    est.update_progress(0.15, now=t0 + 130)
    assert est.current_progress == 0.20


def test_history_prior_scales_by_photo_count_and_matches_mode():
    history = [
        {"photo_count": 100, "use_gpu": True, "skip_3d": True, "total_sec": 300.0},
        {"photo_count": 200, "use_gpu": True, "skip_3d": True, "total_sec": 600.0},
        # Outlier ekstrem tidak merusak median.
        {"photo_count": 100, "use_gpu": True, "skip_3d": True, "total_sec": 9000.0},
        # Mode CPU terpisah agar tidak mencemari estimasi GPU.
        {"photo_count": 100, "use_gpu": False, "skip_3d": True, "total_sec": 2400.0},
    ]

    # Median GPU skip_3d = 3.0 detik/foto -> untuk 150 foto = 450 detik.
    prior_gpu = estimate_prior_total_seconds(history, photo_count=150, use_gpu=True, skip_3d=True)
    assert prior_gpu == pytest.approx(450.0)

    # Mode CPU mengambil riwayat CPU: 24 detik/foto -> untuk 50 foto = 1200 detik.
    prior_cpu = estimate_prior_total_seconds(history, photo_count=50, use_gpu=False, skip_3d=True)
    assert prior_cpu == pytest.approx(1200.0)

    # Estimator dengan riwayat langsung punya perkiraan sejak 0%.
    t0 = 2000.0
    est = ETAEstimator(start_time=t0, photo_count=150, use_gpu=True, skip_3d=True, history=history)
    assert est.estimate_remaining(t0) == pytest.approx(450.0)
    assert est.estimate_remaining(t0 + 30) == pytest.approx(420.0)


def test_history_persistence_roundtrip_and_trim(tmp_path):
    hist_file = tmp_path / "eta_history.json"
    assert load_eta_history(str(hist_file)) == []

    # JSON rusak tidak menyebabkan error.
    hist_file.write_text("{bukan json", encoding="utf-8")
    assert load_eta_history(str(hist_file)) == []

    # Trim otomatis ke MAX_HISTORY_ENTRIES.
    many = [{"photo_count": i + 1, "use_gpu": True, "skip_3d": False, "total_sec": 100.0 + i} for i in range(45)]
    assert save_eta_history(many, str(hist_file)) is True
    loaded = load_eta_history(str(hist_file))
    assert len(loaded) == MAX_HISTORY_ENTRIES
    assert loaded[-1]["photo_count"] == 45

    # record_completion mengabaikan run terlalu singkat, menyimpan run normal.
    est_short = ETAEstimator(start_time=100.0, photo_count=20, history_path=str(hist_file))
    assert est_short.record_completion(now=103.0) is False

    est_ok = ETAEstimator(start_time=100.0, photo_count=80, use_gpu=True, skip_3d=True, history_path=str(hist_file))
    assert est_ok.record_completion(now=400.0) is True
    final_data = json.loads(hist_file.read_text(encoding="utf-8"))
    assert final_data[-1]["photo_count"] == 80
    assert final_data[-1]["total_sec"] == 300.0


@pytest.fixture(scope="module")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_process_page_eta_integration(qapp, tmp_path, monkeypatch):
    """ProcessPage memakai ETAEstimator saat mulai, update progres, tick, dan simpan riwayat saat sukses."""
    monkeypatch.setattr(config, "CONFIG_FILE", str(tmp_path / "config.json"))
    from ui.pages.process_page import ProcessPage

    ws = tmp_path / "ws"
    img_dir = ws / "proyek_eta" / "images"
    img_dir.mkdir(parents=True)
    for i in range(10):
        (img_dir / f"DJI_{i:04d}.jpg").write_bytes(b"\xff\xd8\xff\xd9")

    page = ProcessPage(is_demo_mode=True)
    page.is_demo_mode = False
    page.workspace_dir = str(ws)
    page.refresh_projects()
    page.select_project("proyek_eta")

    with patch.object(page.runner, "start"), patch("ui.pages.process_page.SystemMonitorWorker"):
        page.start_processing()
        assert page.eta_estimator is not None
        assert "Menghitung estimasi..." in page.lbl_time_info.text()

        # Simulasikan progres naik ke 50% setelah 100 detik berjalan.
        page.process_start_time = time.time() - 100.0
        page.eta_estimator.start_time = page.process_start_time
        page._on_progress_received(0.50, "SfM Reconstruction")
        page._on_elapsed_tick()
        assert "Sisa ~" in page.lbl_time_info.text()

        # Selesai sukses -> riwayat tersimpan di eta_history.json.
        page._on_process_finished(0)

    hist_path = eta_estimator.get_eta_history_path()
    saved = load_eta_history(hist_path)
    assert len(saved) == 1
    assert saved[0]["photo_count"] == 10
    assert saved[0]["total_sec"] >= 90.0
