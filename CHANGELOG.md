# Catatan Perubahan

Format mengikuti [Keep a Changelog](https://keepachangelog.com/id-ID/1.1.0/). Versi mengikuti `version.py`.

## [Belum dirilis]

## [2.4.2] - 2026-12-26

### Ditambahkan
- **Menu ODM Colab Studio**: halaman info di sidebar, di antara Pengaturan dan Kredit, tentang aplikasi pendamping untuk mengolah foto di Google Colab tanpa PC ber-GPU, dengan tombol ke halaman proyeknya.

## [2.4.1] - 2026-12-25

### Ditambahkan
- **Peringatan ketidakcocokan zona koordinat**: fungsi `periksa_zona()` di `koordinat.py` serta peringatan inline di bawah pemilih CRS halaman Analisis Hasil saat zona UTM atau TM-3 yang dipilih tidak sesuai dengan lokasi proyek (dengan toleransi 0,5 derajat di tepi zona dan khatulistiwa), lengkap dengan konfirmasi sebelum menjalankan proses.

### Diperbaiki
- **Guliran roda mouse pada dropdown dan kotak angka**: `NoWheelComboBox` dan `NoWheelSpinBox` mencegah roda mouse mengubah pilihan proyek, CRS, interval, atau nilai angka secara diam-diam saat menggulir halaman Analisis Hasil dan Proses ODM, sementara daftar dropdown terbuka dan navigasi keyboard tetap berfungsi normal.

### Diubah
- **Tanda centang kotak pilihan**: `CheckBox` di halaman Analisis Hasil kini menampilkan indikator aksen solid dengan tanda centang vektor antialias yang mengikuti tema gelap/terang, serta lebar fokus mengikuti isi label tanpa melebar selebar kolom grid.

## [2.4.0] - 2026-12-24

### Ditambahkan
- **Menu Analisis Hasil**: halaman pascapemrosesan baru di sidebar serta tombol **Analisis Hasil** pada layar selesai Proses ODM untuk mengolah hasil proyek ODM yang telah selesai, tanpa dependensi Windows tambahan (seluruh pemrosesan geospasial berjalan di dalam container image ODM).
- **Transformasi Sistem Koordinat & Geoid EGM2008**: reproyeksi `ortho`, `dsm`, `dtm`, dan `pointcloud` ke daftar CRS Indonesia (DGN95 TM-3 dan WGS 84 UTM dengan saran zona otomatis dari `coords.txt`) atau kode EPSG kustom, ditambah opsi konversi tinggi ke geoid EGM2008.
- **Pembuatan Garis Kontur**: ekstraksi garis kontur 3D dari DTM/DSM dengan pengaturan interval, indeks tiap N garis, penghalusan DEM (`Tidak`, `Sedang`, `Kuat`), pilihan CRS & EGM2008, dan ekspor ke DXF, SHP, GeoJSON, KML, serta GPKG.
- **Ekstraksi Titik Tinggi**: pengambilan sampel elevasi grid teratur dari DTM/DSM dengan pengaturan jarak titik, jumlah desimal, pilihan CRS & EGM2008, serta ekspor ke DXF dan CSV.
- **Ringkasan Laporan Kualitas**: pembacaan metrik dari `odm_report/stats.json` dan luas area dari `odm_georeferenced_model.bounds.geojson`, daftar berkas keluaran terbaru di `<proyek>/odm_studio/`, serta tombol buka `report.pdf` dan folder hasil.
- **Dukungan Image ODM 3.5.x & 3.6.x**: skrip pascapemrosesan mendukung tata letak image ODM 3.5.x maupun 3.6.x (pixi) serta fallback otomatis antara image GPU dan CPU.

### Diperbaiki
- Gaya global `QCheckBox`, `QRadioButton`, dan `QSpinBox` di `ui/theme.py` mengikuti token tema gelap/terang tanpa mewarisi warna aksen sistem Windows.

## [2.3.1] - 2026-12-08

### Diperbaiki
- **Privasi laporan**: `report_sanitizer` kini menyamarkan path Windows yang mengandung spasi secara utuh (mis. `C:\Users\Nama Lengkap\...`, `D:\Drone Data\...`). Sebelumnya hanya bagian sebelum spasi pertama yang disamarkan sehingga sisa nama pengguna, folder, dan nama file ikut terkirim. Teks biasa yang mengandung `/` (mis. tanggal `12/08/2026`) setelah path tidak lagi ikut disamarkan.
- Folder workspace disamarkan sebagai satu kesatuan sebelum regex path, dan email disamarkan sebelum nama pengguna sehingga domain email tidak lagi tertinggal (`<REDACTED>@gmail.com`).

## [2.3.0] - 2026-12-08

### Ditambahkan
- **Kirim Laporan Bug / Benchmark**: tombol di halaman Kredit, tombol **Kirim Laporan Bug** di layar gagal, dan **Kirim Benchmark** di layar selesai halaman Proses ODM. Dialog menampilkan pratinjau JSON lengkap sebelum dikirim, bisa disalin, dan dikirim lewat HTTPS ke relay email (Formspree).
- `report_sanitizer.py`: menyamarkan path Windows/POSIX, nama pengguna, nama komputer, nama proyek, alamat IP privat, dan email dari log serta catatan pengguna. Isi laporan: versi aplikasi, ringkasan sistem (OS, jumlah CPU, total RAM/VRAM, mode CPU/GPU), data benchmark (preset, jumlah foto, durasi, kode keluar, tahap terakhir), dan maksimal 150 baris log.
- Endpoint relay dapat diganti lewat `report_relay_url` di `config.json` atau variabel lingkungan `ODM_REPORT_RELAY_URL`; hanya URL `https://` yang diterima.

### Diperbaiki
- Tombol laporan duplikat dan teks terpotong horizontal di halaman Kredit.
- `report_sanitizer` dan `ui.report_dialog` ditambahkan ke `hiddenimports` PyInstaller agar fitur laporan ikut terbundel di `ODM_Studio.exe`.

## [2.2.4] - 2026-12-08

### Diperbaiki
- Kurva bobot tahap ETA Full 3D (`_WORK_ANCHORS_FULL_3D`) dikalibrasi ulang menggunakan benchmark nyata preset High 110 foto (`2612-07_Test4-High`, total `3559s`).

### Dokumentasi
- Memperbarui `README.md` untuk mencakup fitur v2.1–v2.2 (Batch Queue, ETA Estimator, validasi foto, mode CPU otomatis & Paksa CPU, log proyek penuh, dan sidebar collapsible) serta memperbarui struktur arsitektur dan roadmap.

## [2.2.3] - 2026-12-07

### Diperbaiki
- Menetapkan `SetCurrentProcessExplicitAppUserModelID` sebelum `QApplication` di Windows agar ikon aplikasi di taskbar Windows 10/11 selalu tampil konsisten (tidak jatuh ke ikon generik).
- Memperkuat `load_app_icon()` untuk memeriksa `availableSizes()` pada `logo.ico` dan menyediakan fallback multi-ukuran (`16–128 px`) dari `logo.png`/SVG.

## [2.2.2] - 2026-12-07

### Diperbaiki
- Sakelar **Matikan PC saat selesai (sukses)** kini tetap dapat diaktifkan atau dibatalkan saat proses ODM sedang berjalan (tidak lagi terkunci bersama opsi preset/kualitas).

## [2.2.1] - 2026-12-07

### Diperbaiki
- Logo aplikasi di header sidebar kini menjadi tombol langsung untuk menyembunyikan/menampilkan sidebar (dengan efek hover dan tooltip `"Klik untuk sembunyikan sidebar"` / `"Klik untuk tampilkan sidebar"`), sehingga judul `ODM Studio Pro` kembali lega dan logo tetap tampil saat sidebar tertutup.
- Kartu status Docker pada mode sidebar ciut (`72 px`) dirapikan menjadi badge terpusat berisi ikon vektor Docker berwarna sesuai status (hijau/kuning/merah) dan label **`GPU`** / **`CPU`**.

## [2.2.0] - 2026-12-07

### Ditambahkan
- **Sidebar Collapsible**: tombol ciutkan/buka di header sidebar (`248 px` ↔ `72 px` rail ikon) untuk memberi tambahan ruang konten `+176 px` pada jendela non-fullscreen, lengkap dengan tooltip, nama aksesibilitas, indikator status Docker ringkas, dan tombol sakelar tema kompak.

### Diperbaiki
- Kartu kanan, Antrean Batch, dan panel Log di halaman **Proses ODM** tidak lagi terpotong secara horizontal pada ukuran jendela default `1280×800`: `wordWrap` aktif di semua status, scrollbar horizontal dinonaktifkan, kartu kiri dirampingkan ke `360 px`, tombol layar Selesai disusun 2 baris (`Buka KMZ`, lalu `Folder Hasil` & `Jalankan Ulang`), dan 4 kartu sumber daya (`GPU / VRAM / RAM / DISK`) memakai Grid 2×2.
- Kurva bobot tahap ETA (`_WORK_ANCHORS_SKIP_3D`) disempurnakan menggunakan rata-rata 3 benchmark nyata (256, 191, dan 181 foto).

## [2.1.4] - 2026-12-07

### Diperbaiki
- Baris log `DEBUG:` OpenSfM (termasuk `Matches: FAILED` pada pasangan foto tanpa overlap) kini diklasifikasikan sebagai `[INFO]`, tidak lagi membanjiri tab `Error`.
- Tombol **Salin** di panel Log kini hanya menyalin baris yang sesuai dengan filter aktif (`Semua` / `Peringatan` / `Error`) dan menampilkan umpan balik hijau sementara (`Tersalin`).
- Gaya tombol **Ciutkan** / **Buka** di panel Log disamakan (border & padding) dengan tombol **Salin** dan **Simpan**.
- Kurva bobot tahap ETA di `eta_estimator.py` dikalibrasi ulang menggunakan rata-rata 2 benchmark penuh (191 & 256 foto).

## [2.1.3] - 2026-12-07

### Diperbaiki
- Tombol **Nyalakan Docker Desktop** (di Pengaturan dan Wizard Setup) kini meluncurkan `Docker Desktop.exe` secara langsung dengan `STARTUPINFO` (`SW_SHOWMINNOACTIVE`) dan `DETACHED_PROCESS`, bukan lewat `cmd.exe /c start` yang gagal akibat quote-escaping pada jalur berspasi (`Program Files`).

## [2.1.2] - 2026-12-06

### Diperbaiki
- Peringatan PyInstaller `Failed to remove temporary directory: ...\_MEI...` saat menutup `ODM_Studio.exe` diatasi: direktori kerja awal (`os.chdir`) kini mengarah ke `config.get_app_dir()` (lokasi executable), bukan ke folder ekstraksi sementara `_MEIPASS`.
- Estimasi sisa waktu (ETA) tidak lagi mentok di `Sisa < 1m (perkiraan)` saat tahap `opensfm` baru dimulai: ambang kalibrasi awal dinaikkan menjadi 45 detik, bobot kurva tahap dikalibrasi ulang berdasarkan benchmark nyata 256 foto, dan label berubah menjadi `Menyesuaikan estimasi...` bila durasi melampaui perkiraan sebelum tahap akhir (`< 95%`).
- Jalur default & placeholder workspace dan WebODM diseragamkan ke `D:\Project_ODM` (fallback `%USERPROFILE%\Project_ODM` bila drive `D:` tidak ada) dan `D:\WebODM`, tanpa jejak jalur lokal pribadi.
- Layar kegagalan menampilkan tips pengecualian Antivirus/Windows Defender bila terdeteksi `PermissionError` / `Errno 13` pada mount Docker Windows.

## [2.1.1] - 2026-12-06

### Ditambahkan
- Tombol **Muat ulang** di halaman Proyek untuk mendeteksi folder proyek baru tanpa pindah tab, sekaligus menyinkronkan dropdown di halaman Proses ODM.
- Indikator **Proyek aktif** di kartu progres kanan halaman Proses ODM agar proyek yang sedang diproses terlihat jelas (termasuk posisi antrean batch).

### Diperbaiki
- Susunan tombol aksi bawah halaman Proyek diubah menjadi 2 baris (`Buka di Proses ODM`, lalu `Ke Antrean` & `Buka Folder`) agar teks tidak terpotong pada ukuran jendela default `1280×800`.
- Proyek yang sedang aktif diproses kini berstatus **Berjalan** di halaman Proyek (tidak lagi keliru tampil sebagai **Gagal**).
- Dropdown **Pilih Proyek Drone** di halaman Proses ODM otomatis disegarkan saat pindah tab atau memulai item batch dari folder baru.
- `closeEvent` menghentikan timer latar belakang (`docker_timer`, `elapsed_timer`, `monitor_worker`) dan menutup file log secara bersih untuk mencegah peringatan penghapusan folder sementara PyInstaller (`_MEI...`).
- Placeholder nama proyek, data mode demo, dan contoh path workspace diganti ke contoh generik (`SurveiLahan_BlokA`, `D:\Project_ODM`).

## [2.1.0] - 2026-12-06

### Ditambahkan
- **Batch Queue Processing**: antrean pemrosesan multi-proyek secara berurutan di halaman Proses ODM (tambah dari halaman Proyek atau Proses ODM, atur urutan naik/turun, hapus, lanjut otomatis bila 1 proyek gagal atau gagal validasi foto, serta auto-shutdown PC baru aktif setelah seluruh antrean selesai).
- Estimasi sisa waktu pemrosesan (**ETA Estimator**) berbasis bobot tahap ODM, kalibrasi kecepatan per tahap agar countdown mundur mulus, dan riwayat lokal (`eta_history.json`).
- Pemeriksaan foto sebelum proses: jumlah minimum, GPS di EXIF, resolusi campur, foto rusak, dan kemungkinan duplikat. Jumlah foto terlalu sedikit menghentikan proses; masalah lain meminta konfirmasi.
- Mode CPU otomatis: PC tanpa GPU NVIDIA memakai image `opendronemap/odm:latest` tanpa `--gpus all`.
- Opsi **Paksa CPU** di Pengaturan, untuk VRAM terbatas atau GPU di Docker yang bermasalah.
- Log lengkap tiap proses disimpan ke `odm_studio_log_<waktu>.txt` di folder proyek.
- Nomor versi tampil di halaman Kredit; satu sumber versi di `version.py`.
- CI GitHub Actions menjalankan pytest di Windows.
- Notifikasi Windows dan kedip taskbar saat proses ODM selesai atau gagal ketika jendela tidak sedang dilihat.
- Tombol **Buat Shortcut di Desktop** dan **Tambah ke Start Menu** di Pengaturan.

### Dihapus
- Installer Windows (Inno Setup dan wizard PySide6) beserta uninstaller-nya. ODM Studio kini hanya dirilis sebagai `ODM_Studio.exe` portable; `build_installer.bat` diganti `build.bat`. Alasan: uninstaller wizard lama (dibuat sebelum perbaikan 12 Nov 2026) bisa menghapus seluruh isi folder tujuan, termasuk root drive. Versi portable tidak punya uninstaller sama sekali.

### Diperbaiki
- Cek Docker tidak macet bila perintah `docker` tidak ada di PATH.
- Log ODM dibaca sebagai UTF-8; bila pembacaan gagal, container dihentikan agar tidak berjalan tanpa pengawasan.
- Tombol Hentikan tidak lagi memproses status selesai dua kali.
- Nama proyek dengan `&` atau `<` tidak lagi merusak KMZ Google Earth.
- Konversi KMZ berjalan di latar belakang; auto-shutdown menunggu KMZ selesai.
- Menutup aplikasi saat proses berjalan tidak lagi membekukan jendela.
- Tombol WebODM memberi pesan jelas bila Git for Windows (`sh`) tidak terpasang.
- `config.json` pindah ke `%APPDATA%\ODM Studio\` bila folder aplikasi tidak bisa ditulis.
- Badge GPU di sidebar kini sinkron dengan opsi **Paksa CPU**, dan pembuatan shortcut berjalan di thread worker agar UI tidak membeku.
- Kontras warna tema, fokus keyboard, dan kursor interaktif di antrean Batch Queue diperbaiki agar aksesibilitas lebih konsisten.

## [2.0.0] - 2026-11-12

### Ditambahkan
- Antarmuka baru PySide6 dengan tema gelap/terang, halaman Proyek, Proses, WebODM, Pengaturan, dan Kredit.
- Wizard setup awal dan pemeriksaan prasyarat (Docker, GPU, image ODM, disk).
- Konversi KMZ SuperOverlay ODM ke KMZ standar Google Earth.
- Installer Windows (Inno Setup) dengan fallback installer PySide6.
