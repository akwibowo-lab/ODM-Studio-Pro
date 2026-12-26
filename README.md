# ODM Studio Pro

![ODM Studio Pro](docs/screenshots/banner.webp)

[![Release](https://img.shields.io/github/v/release/akwibowo-lab/ODM-Studio-Pro)](https://github.com/akwibowo-lab/ODM-Studio-Pro/releases)
[![Tests](https://github.com/akwibowo-lab/ODM-Studio-Pro/actions/workflows/tests.yml/badge.svg)](https://github.com/akwibowo-lab/ODM-Studio-Pro/actions/workflows/tests.yml)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE)
![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11-lightgrey)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)

**Bahasa Indonesia** | [English](README.en.md)

> **Portable & Lightweight Photogrammetry Suite for OpenDroneMap**  
> *Developed by [Akut Wibowo](https://akutwibowo.com)*

ODM Studio Pro adalah aplikasi desktop berbasis PySide6 yang dirancang khusus untuk surveyor, pilot drone, dan praktisi GIS. Aplikasi ini menyederhanakan alur kerja pemrosesan fotogrametri udara menggunakan **OpenDroneMap (ODM)** tanpa memerlukan konfigurasi terminal yang rumit atau beban komputasi server WebODM yang berat.

Dari foto udara, aplikasi menghasilkan ortofoto, DSM, DTM, point cloud, model 3D, dan KMZ. Lewat menu **Analisis Hasil**, keluaran itu bisa langsung diubah ke sistem koordinat Indonesia, dijadikan garis kontur dan titik tinggi untuk CAD/GIS, serta diperiksa kualitasnya tanpa perangkat lunak tambahan.

---

## Tampilan Aplikasi

![Proses ODM — Mode Gelap](docs/screenshots/proses-berjalan-gelap.png)

| Manajemen Proyek (Mode Gelap) | Proses ODM (Mode Terang) |
| --- | --- |
| ![Proyek — Mode Gelap](docs/screenshots/proyek-gelap.png) | ![Proses ODM — Mode Terang](docs/screenshots/proses-berjalan-terang.png) |

| Integrasi WebODM | Pengaturan & Diagnostik |
| --- | --- |
| ![WebODM — Mode Gelap](docs/screenshots/webodm-gelap.png) | ![Pengaturan — Mode Gelap](docs/screenshots/pengaturan-gelap.png) |

**Analisis Hasil: koordinat, kontur, titik tinggi, dan ringkasan kualitas**

![Analisis Hasil — Mode Gelap](docs/screenshots/analisis-gelap.png)

---

## Fitur Utama

- **Antarmuka Modern Dual-Theme (Gelap & Terang) & Sidebar Collapsible**
  - Desain antarmuka PySide6 dengan rasio kontras memenuhi standar aksesibilitas WCAG AA (>= 4.5:1).
  - Sidebar dapat diciutkan (`248 px` <-> `72 px` rail ikon) lewat klik logo aplikasi di header, lengkap dengan indikator ringkas status Docker (`GPU`/`CPU`) dan sakelar tema kompak.
  - Sakelar tema instan yang tersinkronisasi dengan preferensi sistem Windows dan tersimpan di `config.json` (di samping aplikasi, atau `%APPDATA%\ODM Studio\` bila folder aplikasi tidak bisa ditulis).

- **Manajemen Proyek & Struktur Folder Otomatis**
  - Pemilihan tanggal pengambilan foto via kalender bulanan (*Senin pertama*).
  - Format penamaan folder standar otomatis: `YYMM-DD_NamaProyek`.
  - Otomatis menyiapkan struktur folder `images/` (input foto udara) dan `qgis_files/` (analisis GIS).
  - Penyaringan daftar proyek berdasarkan status (`Semua`, `Selesai`, `Belum`) serta pembukaan langsung berkas KMZ di Google Earth.

- **Eksekusi ODM CLI Ringan & Antrean Batch (Single Container)**
  - Menjalankan container Docker `opendronemap/odm:gpu` (atau `opendronemap/odm:latest` otomatis di PC tanpa NVIDIA, serta opsi **Paksa CPU** di Pengaturan) secara langsung tanpa beban web server atau database perantara.
  - **Batch Queue Processing**: antrean pemrosesan multi-proyek secara berurutan di halaman Proses ODM (atur urutan, lewati/lanjut otomatis bila ada item gagal, serta auto-shutdown PC baru aktif setelah seluruh antrean selesai).
  - Pemeriksaan foto sebelum proses: jumlah minimum, GPS di EXIF, resolusi campur, foto rusak, dan kemungkinan duplikat.
  - Log lengkap tiap proses disimpan otomatis ke `odm_studio_log_<waktu>.txt` di folder proyek.
  - Pilihan preset siap pakai:
    - *Peta 2D Cepat* (Medium, DTM + DSM, KMZ, Skip 3D)
    - *Kualitas Maksimal* (High, SIFT 40k, 3D Mesh, KMZ)
    - *Dataset Masif* (+500 foto, Split Mode)
  - Mode kustom untuk mengatur kualitas fitur/point cloud (`LOW`, `MEDIUM`, `HIGH`, `ULTRA`) serta opsi DSM, DTM, KMZ, dan model 3D.

- **Pemantauan Tahap, ETA Estimator & Perangkat Keras Real-Time**
  - Indikator progres monotonik (0% hingga 100%) dengan 6 batang tahapan (`Foto`, `Fitur`, `SfM`, `Dense`, `DEM`, `Ortho`).
  - **ETA Estimator**: estimasi sisa waktu berbasis bobot tahap ODM, kalibrasi kecepatan antar-tahap agar hitung mundur berjalan mulus, dan riwayat lokal (`eta_history.json`).
  - Pemantauan metrik perangkat keras secara langsung selama pemrosesan: beban GPU NVIDIA, VRAM, RAM sistem, dan sisa kapasitas disk.
  - Panel log real-time (`LogView`) dengan pembersihan kode ANSI, filter level (`Semua`, `Peringatan`, `Error`), salin sesuai filter aktif ke papan klip, dan simpan ke berkas `.txt`.
  - Notifikasi Windows dan kedip taskbar saat proses selesai atau gagal ketika jendela aplikasi sedang tidak aktif.

- **Analisis Hasil (Pascapemrosesan)**
  - **Koordinat**: konversi ortofoto, DSM, DTM, dan point cloud ke DGN95 / TM-3, WGS 84 / UTM, atau kode EPSG lain. Zona yang sesuai lokasi proyek disarankan otomatis, dan aplikasi memperingatkan serta meminta konfirmasi bila zona yang dipilih tidak cocok.
  - **Kontur**: garis kontur dari DTM atau DSM dengan interval, garis indeks, dan penghalusan yang bisa diatur; ekspor ke DXF, SHP, GeoJSON, KML, dan GPKG.
  - **Titik Tinggi**: titik elevasi berjarak teratur dari DTM atau DSM; ekspor ke DXF dan CSV.
  - **Geoid EGM2008**: opsi mengubah tinggi elipsoid menjadi tinggi di atas geoid pada DSM, DTM, point cloud, kontur, dan titik tinggi.
  - **Ringkasan Kualitas**: jumlah foto terpakai, GSD, luas area, serta galat reproyeksi, GPS, dan GCP, dengan tombol pembuka laporan PDF dari ODM.
  - Berjalan di dalam image ODM yang sudah terpasang (ODM 3.5.x dan 3.6.x). Berkas asli ODM tidak diubah; hasilnya disimpan di `<proyek>/odm_studio/`.

- **Pemeriksaan Diagnostik Sistem & Wizard First-Run**
  - Wizard setup awal otomatis saat aplikasi pertama kali dijalankan bila folder workspace belum diatur.
  - Deteksi ketersediaan Docker Engine, akselerasi GPU NVIDIA (CUDA), image `opendronemap/odm:gpu`, dan ruang disk bebas (ambang aman >= 20 GB).

- **Penghentian Bersih (*Safe Stop*) & Auto-Shutdown Guard**
  - Penghentian container secara bertahap (`docker stop -t 15` diikuti `docker kill` bila melewati batas waktu).
  - Opsi matikan PC otomatis setelah pemrosesan (atau seluruh antrean batch) selesai 100% sukses dan konversi KMZ tuntas. Sakelar tetap dapat diubah saat proses berjalan, dilengkapi banner hitung mundur 60 detik dan tombol pembatalan (`shutdown /a`).

- **Kirim Laporan Bug / Benchmark (Anonim)**
  - Tombol **Kirim Laporan Bug** (layar gagal), **Kirim Benchmark** (layar selesai), dan **Kirim Laporan Bug / Benchmark** (halaman Kredit).
  - Sebelum dikirim, path lokal, nama pengguna, nama komputer, nama proyek, IP privat, dan email disamarkan. Pratinjau JSON tampil penuh dan bisa disalin; tidak ada yang terkirim tanpa menekan **Kirim Laporan**.
  - Isi laporan: versi aplikasi, ringkasan sistem (OS, CPU, RAM, VRAM, mode CPU/GPU), data benchmark (preset, jumlah foto, durasi, tahap terakhir), dan maksimal 150 baris log. Dikirim lewat HTTPS; endpoint bisa diganti via `report_relay_url` di `config.json` atau variabel `ODM_REPORT_RELAY_URL`.

- **Integrasi Server WebODM & Pembersih Memori WSL**
  - Kontrol peluncuran server lokal WebODM (`localhost:8000`) dengan deteksi jalur instalasi otomatis dan penampil log langsung.
  - Tombol pembersihan memori RAM satu klik melalui `wsl --shutdown`.

---

## Unduh & Mulai Cepat

ODM Studio Pro dirilis sebagai **satu berkas portable `ODM_Studio.exe`** (tanpa installer dan tanpa uninstaller):

1. Pastikan **Docker Desktop (WSL2)** sudah terpasang. Ikuti [Panduan Setup Docker](PANDUAN_SETUP_DOCKER.md) bila belum terpasang.
2. Unduh `ODM_Studio.exe` dari halaman **Releases** GitHub.
3. Simpan di folder tersendiri (mis. `D:\Aplikasi\ODM Studio\ODM_Studio.exe`) lalu jalankan.
4. *(Opsional)* Buat pintasan Desktop atau Start Menu lewat **Pengaturan → Pintasan Windows**.

Untuk berhenti memakai aplikasi, cukup hapus `ODM_Studio.exe` beserta pintasannya.

### Memakai Analisis Hasil

1. Selesaikan pemrosesan ODM. Untuk kontur permukaan tanah, aktifkan keluaran **DTM**.
2. Klik **Analisis Hasil** di layar selesai atau di sidebar, lalu pilih proyeknya.
3. Pilih alat **Koordinat**, **Kontur**, atau **Titik Tinggi**, atur sistem koordinat dan format keluaran, lalu klik **Jalankan**.
4. Klik **Buka Folder Hasil** untuk melihat berkasnya.

> **Catatan ketelitian**
> - Konversi WGS 84 ke DGN95 memakai parameter bawaan dengan ketelitian sekitar 1 m. Untuk ketelitian sentimeter, gunakan GCP dalam sistem koordinat tujuan.
> - Koreksi geoid EGM2008 butuh internet saat pertama kali dipakai di setiap proyek.
> - Jangan aktifkan koreksi geoid bila tinggi GCP proyek sudah di atas geoid (ortometrik).

---

## Arsitektur Proyek

Kode dibangun dengan pemisahan tanggung jawab (*Separation of Concerns*) antara modul logika murni dan lapisan antarmuka PySide6:

```text
ODM_Studio_App/
├── app_qt.py                 # Titik masuk utama aplikasi (PySide6), mendukung --demo & --screenshot
├── batch_queue.py            # Manajemen antrean pemrosesan multi-proyek (Batch Queue)
├── config.py                 # Konfigurasi portabel, pembacaan config.json, tema, & deteksi path
├── eta_estimator.py          # Estimator sisa waktu (ETA) berbasis bobot tahap & riwayat lokal
├── koordinat.py              # Daftar CRS Indonesia (TM-3/UTM), saran zona, & validasi EPSG
├── laporan_kualitas.py       # Pembacaan ringkasan stats.json, luas bounds GeoJSON, & report.pdf
├── log_parser.py             # Fungsi murni: pembersihan ANSI & kalkulasi progres tahapan log ODM
├── odm_engine.py             # Orkestrasi Docker CLI, runner proses streaming, & diagnostik sistem
├── photo_validator.py        # Validasi dataset foto sebelum proses (jumlah, EXIF GPS, resolusi, duplikat)
├── postproc.py               # Orkestrasi container pascapemrosesan & cek kemampuan image ODM
├── postproc_scripts/         # Skrip GDAL/NumPy/pyproj/PDAL di dalam container ODM
├── projects.py               # Manajemen folder proyek, status, & konverter KMZ Google Earth
├── report_sanitizer.py       # Sanitasi log/benchmark anonim & pengirim laporan HTTPS
├── system_monitor.py         # Pemantau metrik GPU/VRAM (nvidia-smi), RAM, & Disk di worker thread
├── ui/                       # Paket antarmuka pengguna PySide6
│   ├── main_window.py        # Jendela utama, sidebar navigasi, & sinkronisasi lintas halaman
│   ├── theme.py              # Token warna tema Gelap/Terang, kalkulasi kontras WCAG, & QSS
│   ├── widgets.py            # Komponen kustom (Card, StepBar, LogView, ToggleSwitch, dll.)
│   ├── icons.py              # Renderer ikon SVG garis 1.8px dinamis sesuai tema
│   ├── first_run_wizard.py   # Dialog setup awal workspace & pemeriksaan prasyarat sistem
│   ├── report_dialog.py      # Dialog pratinjau & kirim laporan bug/benchmark
│   └── pages/                # Halaman fitur utama
│       ├── projects_page.py  # Halaman daftar proyek & pembuatan proyek baru
│       ├── process_page.py   # Halaman eksekusi proses ODM (5 kondisi mesin status)
│       ├── analysis_page.py  # Halaman Analisis Hasil (Koordinat, Kontur, Titik Tinggi, & kualitas)
│       ├── webodm_page.py    # Halaman manajemen server WebODM & log real-time
│       ├── settings_page.py  # Halaman pengaturan direktori, diagnostik, tema, & pintasan
│       ├── colab_page.py     # Halaman info ODM Colab Studio & tautan ke halaman proyeknya
│       └── credits_page.py   # Halaman informasi pengembang & atribusi GPLv3 OpenDroneMap
├── shortcuts.py              # Pembuat pintasan Desktop/Start Menu untuk versi portable
├── version.py                # Satu sumber nomor versi aplikasi (dibaca UI & skrip build)
├── ODM_Studio.spec           # Spesifikasi build PyInstaller untuk executable (.exe)
├── build.bat                 # Skrip build versi portable (dist/ODM_Studio.exe)
├── run_dev.bat               # Skrip peluncur cepat mode pengembangan
├── run_demo.bat              # Skrip peluncur mode simulasi demo tanpa Docker
├── requirements.txt          # Dependensi runtime aplikasi
├── requirements-dev.txt      # Dependensi pengujian (pytest)
├── _legacy/                  # Arsip antarmuka terdahulu (odm_studio_v1.py, odm_studio_v2.py)
└── tests/                    # Rangkaian pengujian otomatis offscreen
```

---

## Menjalankan dari Kode Sumber

### 1. Prasyarat
- Windows 10/11 (64-bit)
- Python 3.10+
- [Docker Desktop](https://www.docker.com/products/docker-desktop/) dengan backend WSL2
- GPU NVIDIA (disarankan). Bila tidak ada, aplikasi otomatis memakai image CPU `opendronemap/odm:latest` (lebih lambat); dengan NVIDIA dipakai `opendronemap/odm:gpu`.
- [Git for Windows](https://git-scm.com/download/win), hanya bila memakai fitur WebODM (butuh `sh` untuk menjalankan `webodm.sh`)

### 2. Pemasangan Dependensi
```bash
pip install -r requirements.txt
pip install -r requirements-dev.txt
```

### 3. Menjalankan Aplikasi
```bash
python app_qt.py
```
Untuk menjalankan mode simulasi interaktif tanpa Docker:
```bash
python app_qt.py --demo
```

### 4. Menjalankan Pengujian Otomatis
```bash
set QT_QPA_PLATFORM=offscreen
python -m pytest -v
```

---

## Membangun Executable (.exe) Mandiri

ODM Studio dirilis **hanya sebagai satu berkas portable** `ODM_Studio.exe`, tanpa installer dan tanpa uninstaller. Untuk membangunnya, jalankan:

```bash
build.bat
```
atau langsung `pyinstaller ODM_Studio.spec --noconfirm`. Hasilnya ada di `dist/ODM_Studio.exe`.

Pakai berkas ini dengan cara menaruhnya di folder sendiri (mis. `D:\Aplikasi\ODM Studio\ODM_Studio.exe`) lalu membukanya. Pintasan Desktop dan Start Menu bisa dibuat dari **Pengaturan → Pintasan Windows**. Untuk berhenti memakai aplikasi, cukup hapus `ODM_Studio.exe` dan pintasannya.

---

## Roadmap

- [x] Modernisasi desain antarmuka pengguna berbasis PySide6 dengan dukungan tema Gelap dan Terang.
- [x] Rilis portable satu berkas `.exe` dengan tombol pembuat pintasan Desktop dan Start Menu (installer sengaja tidak dipakai).
- [x] Fitur antrean pemrosesan multi-proyek (*Batch Queue Processing*).
- [x] Estimasi sisa waktu pemrosesan (*ETA Estimator*).
- [x] Kirim laporan bug dan benchmark anonim dari dalam aplikasi.
- [x] Analisis Hasil pascapemrosesan (transformasi koordinat + EGM2008, garis kontur, titik tinggi, dan ringkasan kualitas).
- [x] Peringatan zona koordinat yang tidak cocok dengan lokasi proyek.

---

## Lisensi & Kredit

Hak Cipta © 2026 [Akut Wibowo](https://akutwibowo.com).

Proyek ini menggunakan mesin fotogrametri dari [OpenDroneMap](https://www.opendronemap.org/) dan antarmuka berbasis [PySide6 (Qt for Python)](https://wiki.qt.io/Qt_for_Python).
Didistribusikan di bawah ketentuan **GNU General Public License v3.0 (GPL-3.0)**.
Daftar komponen pihak ketiga dan lisensinya ada di [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Riwayat perubahan ada di [CHANGELOG.md](CHANGELOG.md), dan panduan kontribusi di [CONTRIBUTING.md](CONTRIBUTING.md).

ODM Studio Pro adalah proyek independen dan tidak berafiliasi dengan OpenDroneMap.
