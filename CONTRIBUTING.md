# Berkontribusi ke ODM Studio Pro

Terima kasih sudah mau membantu. Panduan singkat ini menjelaskan cara menyiapkan lingkungan dan mengirim perubahan.

## Menyiapkan lingkungan

1. Windows 10/11 dan Python 3.10 atau lebih baru.
2. Pasang dependensi:
   ```bash
   pip install -r requirements.txt -r requirements-dev.txt
   ```
3. Jalankan aplikasi tanpa Docker untuk mencoba UI:
   ```bash
   python app_qt.py --demo
   ```

## Tes

```bash
set QT_QPA_PLATFORM=offscreen
python -m pytest -v
```

- Tes tidak boleh memanggil Docker, `nvidia-smi`, `shutdown`, atau subprocess sungguhan. Pakai `unittest.mock.patch`.
- Tes Qt berjalan offscreen.
- Setiap perbaikan bug sebaiknya disertai tes regresi.

## Arsitektur singkat

- `odm_engine.py`, `log_parser.py`, `config.py`, `system_monitor.py`: logika tanpa UI. Jangan mengimpor PySide6 di sini.
- `ui/`: antarmuka PySide6. Pekerjaan berat (Docker, subprocess) dijalankan di thread kerja, lalu hasilnya dikirim ke UI lewat sinyal Qt.
- `docs/design/DESIGN.md`: token warna, tipografi, dan komponen UI.

## Mengirim perubahan

1. Buat branch dari `main`.
2. Satu perubahan logis per commit, pesan commit jelas (mis. `fix(engine): ...`, `feat(ui): ...`).
3. Pastikan `pytest` hijau, lalu buka pull request dan jelaskan cara mengujinya.
4. Perbarui `CHANGELOG.md` di bagian **Belum dirilis**.

## Melaporkan bug

Cara tercepat: tekan **Kirim Laporan Bug** di layar gagal halaman Proses ODM (atau tombol di halaman Kredit). Log dan info sistem disamarkan otomatis dan bisa diperiksa sebelum dikirim.

Bila melapor lewat GitHub Issues, sertakan versi Windows, model GPU, versi Docker Desktop, versi ODM Studio (halaman Kredit), dan berkas `odm_studio_log_*.txt` dari folder proyek. Periksa dulu berkas log itu: isinya memuat path lokal dan nama proyek.
