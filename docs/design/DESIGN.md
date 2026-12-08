# DESIGN.md: spesifikasi UI ODM Studio Pro v2 (PySide6)

Sumber kebenaran desain. Gambar acuan ada di folder yang sama (`docs/design/`):
- `mockup-proses-berjalan-gelap.png`
- `mockup-proses-berjalan-terang.png`
- `mockup-proses-siap-gelap.png`
- `mockup-proyek-gelap.png`

Angka di bawah adalah acuan; bila berbeda dengan gambar, gambar yang menang. Nama preset kedua dan ketiga, daftar proyek contoh, dan semua angka sumber daya di gambar hanyalah contoh.

## Prinsip
Lega, informatif, minimalis. Tanpa border bertingkat; area dibedakan lewat warna latar (dan bayangan tipis di mode terang). Satu warna aksen. Kontrol tinggi, bukan gepeng.

## Token warna (satu sumber di `ui/theme.py`)
| Token | Gelap | Terang |
|---|---|---|
| bg | #0E1116 | #F4F5F8 |
| sidebar | #0A0D11 | #FFFFFF |
| surface | #161A21 | #FFFFFF |
| surface2 | #1D222B | #F1F3F6 |
| seg | #2A303B | #FFFFFF |
| teks | #E8EBF1 | #141922 |
| muted | #8D96A5 | #5A6473 |
| aksen | #5B9DFF | #2563EB |
| teks-di-aksen | #07101F | #FFFFFF |
| aksen-bg | rgba(91,157,255,.12) | rgba(37,99,235,.08) |
| ok | #3DD68C | #15803D |
| ok-bg | rgba(61,214,140,.13) | rgba(21,128,61,.10) |
| warn | #F5B94A | #A15A07 |
| danger | #FF7A7A | #C62828 |
| danger-bg | rgba(255,122,122,.12) | rgba(198,40,40,.08) |

Terang: kartu putih dengan bayangan `0 1px 2px rgba(20,25,34,.06), 0 4px 16px rgba(20,25,34,.04)`.
Kontras teks minimal 4.5:1 untuk pasangan teks/latar di kedua tema.

## Ukuran
- Radius: kartu 20, field dan kartu kecil 14, tombol nav 12, pill 999.
- Tinggi: field/dropdown 56, segmented 44 (wadah padding 4), tombol aksi 56-60, item sidebar 48, toggle 52x30, baris daftar proyek 80, baris checklist 56.
- Sidebar 248. Konten padding 40/48/32. Jarak antar kartu 28. Jarak elemen dalam kartu 24 (padding kartu 28-32).
- Jendela awal 1280x800 (acuan gambar 1280x960), minimum 1100x720.

## Tipografi
Inter bila tersedia, jika tidak "Segoe UI Variable"/"Segoe UI". Judul halaman 30/600; isi 15; label kecil 12 kapital, letter-spacing 0.8; angka persen besar 80/600; angka kartu 20/600; monospace untuk log dan nama folder (JetBrains Mono, fallback Consolas).

## Ikon
SVG garis 1.8 px, diwarnai sesuai tema. Tanpa emoji.

## Komponen
Card, NavButton (normal/aktif), SegmentedControl, ToggleSwitch (animasi geser singkat), StatusPill, PrimaryButton/SecondaryButton/DangerButton, SectionLabel, StatCard, StepBar (batang tahap), ProjectRow, LogView. Semua dapat difokus keyboard, dengan state hover/pressed/disabled yang jelas.

## Halaman
### Sidebar (semua halaman)
Logo + "ODM Studio Pro / by Akut Wibowo". Menu: Proyek, Proses ODM, WebODM, Pengaturan, Kredit & ODM. Bawah: kartu status Docker (titik hijau, "Docker siap", "GPU NVIDIA terdeteksi") dan sakelar tema Gelap/Terang (berlaku langsung, tersimpan, awalnya ikut tema Windows).

### Proses ODM, kondisi siap (idle)
Header: judul, "{proyek} · {n} foto", pill "Siap". Kartu kiri 400 px: dropdown proyek, segmented Preset/Kustom, tiga kartu pilihan preset (radio, judul + deskripsi), toggle "Matikan PC saat selesai" (hanya jika sukses, jeda 60 detik, ada tombol Batalkan selama hitung mundur). Kartu kanan: "Siap diproses", checklist kesiapan (Docker Engine, GPU NVIDIA, image opendronemap/odm:gpu, ruang disk dengan minimal 20 GB), tombol utama "Jalankan ODM" (aksen penuh) dan "Folder Hasil". Bawah: panel Log (kosong dengan teks petunjuk).

### Proses ODM, kondisi berjalan
Pill "Sedang berjalan" (ok). Kartu kanan: persen besar + nama tahap + "Tahap x dari 6" + sisa waktu + lama berjalan; enam batang tahap (Foto, Fitur, SfM, Dense, DEM, Ortho; selesai penuh, berjalan terisi sebagian, belum kosong); empat kartu sumber daya (GPU, VRAM, RAM, Disk) dengan batang tipis; tombol "Hentikan" (danger-bg) dan "Buka Folder Hasil". Log: filter Semua/Peringatan/Error, tombol Salin dan Simpan, baris bertimestamp dengan label level berwarna (INFO ok, WARNING warn, ERROR danger), kode ANSI dibersihkan, bisa diciutkan.
Progress hanya boleh naik.

### Proyek
Header: judul, "Workspace {path}", tombol "Ganti workspace". Kartu kiri (fleksibel): daftar proyek sebagai baris kartu (ikon folder, nama, "{n} foto · {tanggal}", status Selesai/Belum diproses/Gagal), filter Semua/Selesai/Belum, tombol "Buka di Proses ODM" dan "Buka Folder". Kartu kanan 400 px "Proyek baru": kalender bulanan (Senin pertama), kolom nama proyek, pratinjau nama folder langsung dengan format `YYMM-DD_Nama`, tombol "Buat proyek". Folder sistem (`__pycache__`, `_arsip_v1`, berawalan titik/garis bawah) tidak muncul di daftar.

### Belum dibuat mockup-nya (ikuti gaya yang sama)
Wizard prasyarat first-run (pilih workspace, cek sistem), dialog Kredit & ODM (GPLv3, opendronemap.org), halaman WebODM, halaman Pengaturan.