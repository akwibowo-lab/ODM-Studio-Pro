"""
Titik masuk utama ODM Studio Pro (PySide6).
Mendukung opsi --demo untuk simulasi alur proses fotogrametri tanpa Docker/ODM sungguhan,
serta opsi --screenshot untuk pembuatan berkas bukti visual otomatis.
"""

import sys
import os
import time
import ctypes
import config
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication
from ui.icons import load_app_icon
from ui.main_window import (
    MainWindow,
    PAGE_ANALYSIS,
    PAGE_CREDITS,
    PAGE_PROCESS,
    PAGE_PROJECTS,
    PAGE_SETTINGS,
    PAGE_WEBODM,
)
from version import APP_NAME, __version__


def run_demo_simulation(window: MainWindow, auto_capture: bool = False):
    """
    Memutar alur proses fotogrametri palsu (termasuk skenario siap, berjalan, selesai, gagal)
    secara teratur dan otomatis mengambil screenshot bila auto_capture=True.
    """
    page = window.page_process
    window.switch_page(PAGE_PROCESS)  # Buka halaman Proses ODM

    # Mock combo project data jika belum ada proyek
    if page.combo_project.count() == 0 or not page.combo_project.currentData():
        page.combo_project.clear()
        page.combo_project.addItem("2611-06_Uji (15 foto)", userData="2611-06_Uji")
        page._update_header_project_info("2611-06_Uji")

    # Sequence data demo
    demo_logs = [
        "[INFO] Memeriksa integritas 15 file gambar...",
        "[INFO] Dataset valid. Menjalankan OpenDroneMap v3.2.0...",
        "[INFO] Running dataset stage...",
        "[INFO] Loading dataset and extracting EXIF metadata...",
        "[INFO] Running opensfm stage...",
        "[INFO] Extracting features with SIFT...",
        "[INFO] Matching features across 15 images (pairs: 105)...",
        "[INFO] Structure from Motion reconstruction starting...",
        "[INFO] Running openmvs stage...",
        "[INFO] Generating dense point cloud (depthmaps: 15)...",
        "[INFO] Running meshing stage...",
        "[INFO] Creating 3D surface mesh from points...",
        "[INFO] Running dem stage...",
        "[INFO] Generating Digital Surface Model (DSM)...",
        "[INFO] Generating Digital Terrain Model (DTM)...",
        "[INFO] Running orthophoto stage...",
        "[INFO] Blending orthophoto tiles...",
        "[INFO] Generating Orthophoto KMZ for Google Earth...",
        "[SUCCESS] Rekonstruksi selesai dalam 1 menit 42 detik.",
    ]

    docs_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs", "design")
    os.makedirs(docs_dir, exist_ok=True)

    if auto_capture:
        # 1. Capture State Siap (Gelap & Terang)
        window.apply_theme("dark")
        page.set_page_state("ready")
        QApplication.processEvents()
        window.grab().save(os.path.join(docs_dir, "qt-b-siap-gelap.png"))

        window.apply_theme("light")
        QApplication.processEvents()
        window.grab().save(os.path.join(docs_dir, "qt-b-siap-terang.png"))

        # 2. Capture State Berjalan (Gelap & Terang)
        window.apply_theme("dark")
        page.set_page_state("running")
        page.process_start_time = time.time() - 145  # 2m 25s
        page.current_progress = 0.50
        page.max_progress = 0.50
        page._on_progress_received(0.50, "Struktur dari Gerakan (SfM Reconstruction)")
        page._on_stats_received({
            "gpu_pct": 68.0,
            "gpu_text": "68%",
            "vram_pct": 52.5,
            "vram_text": "4.2 / 8.0 GB",
            "ram_pct": 44.5,
            "ram_text": "14.2 / 31.9 GB",
            "disk_pct": 62.0,
            "disk_text": "48.5 GB bebas",
        })
        for log in demo_logs[:8]:
            page.log_view.append_log_line(log)

        QApplication.processEvents()
        window.grab().save(os.path.join(docs_dir, "qt-b-berjalan-gelap.png"))

        window.apply_theme("light")
        QApplication.processEvents()
        window.grab().save(os.path.join(docs_dir, "qt-b-berjalan-terang.png"))

        # 3. Capture State Selesai (Gelap & Terang)
        window.apply_theme("dark")
        page.set_page_state("success")
        page.lbl_succ_duration.setText("Total Waktu Pemrosesan: 00:01:42")
        for log in demo_logs[8:]:
            page.log_view.append_log_line(log)
        QApplication.processEvents()
        window.grab().save(os.path.join(docs_dir, "qt-b-selesai-gelap.png"))

        window.apply_theme("light")
        QApplication.processEvents()
        window.grab().save(os.path.join(docs_dir, "qt-b-selesai-terang.png"))

        # 4. Capture Skenario Gagal (Gelap & Terang)
        window.apply_theme("dark")
        page.set_page_state("failed")
        page.lbl_error_message.setText("Container exit code 1: MemoryError saat komputasi OpenMVS dense cloud.")
        page.log_view.append_log_line("[ERROR] Fatal: CUDA Out of Memory saat dense reconstruction.")
        QApplication.processEvents()
        window.grab().save(os.path.join(docs_dir, "qt-b-gagal-gelap.png"))

        window.apply_theme("light")
        QApplication.processEvents()
        window.grab().save(os.path.join(docs_dir, "qt-b-gagal-terang.png"))

        # 5. Capture Halaman Proyek (Gelap & Terang)
        window.switch_page(PAGE_PROJECTS)
        window.page_projects.entry_name.setText("SurveiLahan_BlokA")
        window.apply_theme("dark")
        QApplication.processEvents()
        window.grab().save(os.path.join(docs_dir, "qt-c-proyek-gelap.png"))

        window.apply_theme("light")
        QApplication.processEvents()
        window.grab().save(os.path.join(docs_dir, "qt-c-proyek-terang.png"))

        # 6. Capture Halaman Analisis Hasil (Gelap)
        window.switch_page(PAGE_ANALYSIS)
        window.apply_theme("dark")
        QApplication.processEvents()
        window.grab().save(os.path.join(docs_dir, "analisis-gelap.png"))

        # 7. Capture Halaman WebODM (Gelap & Terang)
        window.switch_page(PAGE_WEBODM)
        window.page_webodm.set_server_state("running")
        window.page_webodm.log_view.append_log_line("Menyiapkan container WebODM (GPU Mode)...")
        window.page_webodm.log_view.append_log_line("Starting webapp_1, db_1, worker_1, broker_1...")
        window.page_webodm.log_view.append_log_line("Server WebODM aktif pada http://localhost:8000")
        window.apply_theme("dark")
        QApplication.processEvents()
        window.grab().save(os.path.join(docs_dir, "qt-d-webodm-gelap.png"))

        window.apply_theme("light")
        QApplication.processEvents()
        window.grab().save(os.path.join(docs_dir, "qt-d-webodm-terang.png"))

        # 8. Capture Halaman Pengaturan (Gelap & Terang)
        window.switch_page(PAGE_SETTINGS)
        window.apply_theme("dark")
        QApplication.processEvents()
        window.grab().save(os.path.join(docs_dir, "qt-d-pengaturan-gelap.png"))

        window.apply_theme("light")
        QApplication.processEvents()
        window.grab().save(os.path.join(docs_dir, "qt-d-pengaturan-terang.png"))

        # 9. Capture Halaman Kredit & ODM (Gelap & Terang)
        window.switch_page(PAGE_CREDITS)
        window.apply_theme("dark")
        QApplication.processEvents()
        window.grab().save(os.path.join(docs_dir, "qt-d-kredit-gelap.png"))

        window.apply_theme("light")
        QApplication.processEvents()
        window.grab().save(os.path.join(docs_dir, "qt-d-kredit-terang.png"))

        print("[DEMO] Berkas screenshot berhasil disimpan ke docs/design/qt-b-*.png, qt-c-*.png, analisis-gelap.png, & qt-d-*.png")
        QTimer.singleShot(500, QApplication.instance().quit)
    else:
        # Alur simulasi interaktif berjalan perlahan
        step = {"idx": 0}

        def _tick():
            i = step["idx"]
            if i == 0:
                page.start_processing()
            elif i < len(demo_logs):
                line = demo_logs[i]
                page._on_log_received(line)
                prog = 0.10 + (i / len(demo_logs)) * 0.85
                page._on_progress_received(prog, line)
                page._on_stats_received({
                    "gpu_pct": 50 + (i % 30),
                    "gpu_text": f"{50 + (i % 30)}%",
                    "vram_pct": 40 + (i % 25),
                    "vram_text": f"{(40 + i * 2) / 10:.1f} / 8.0 GB",
                    "ram_pct": 45.0,
                    "ram_text": "14.2 / 31.9 GB",
                    "disk_pct": 60.0,
                    "disk_text": "48.5 GB bebas",
                })
            elif i == len(demo_logs):
                page._on_process_finished(0)
            step["idx"] += 1

        timer = QTimer(window)
        timer.setInterval(400)
        timer.timeout.connect(_tick)
        timer.start()


def _set_windows_app_id(app_id: str = "AkutWibowo.ODMStudioPro") -> None:
    """Menetapkan AppUserModelID Windows agar ikon taskbar selalu sinkron dengan ikon jendela."""
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
        except Exception:
            pass


def main():
    # Pakai folder executable asli saat frozen (--onefile), bukan _MEIPASS,
    # agar direktori sementara PyInstaller (_MEI...) tidak terkunci saat aplikasi ditutup.
    app_dir = config.get_app_dir()
    try:
        os.chdir(app_dir)
    except OSError:
        pass

    _set_windows_app_id()

    is_demo = "--demo" in sys.argv
    is_screenshot = "--screenshot" in sys.argv

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setOrganizationName("Akut Wibowo")
    app.setWindowIcon(load_app_icon())

    window = MainWindow(is_demo_mode=is_demo)
    window.show()

    if is_demo:
        run_demo_simulation(window, auto_capture=is_screenshot)

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
