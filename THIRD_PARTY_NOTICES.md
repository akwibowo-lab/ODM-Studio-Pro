# Pemberitahuan Pihak Ketiga

ODM Studio Pro didistribusikan di bawah GPL-3.0 (lihat `LICENSE`). Berkas `.exe` hasil build membundel komponen berikut.

| Komponen | Lisensi | Sumber |
| --- | --- | --- |
| PySide6 / Qt for Python 6.12 | LGPL-3.0 | https://www.qt.io/qt-for-python |
| Qt 6 (pustaka bawaan PySide6) | LGPL-3.0 | https://www.qt.io/licensing |
| darkdetect 0.8 | BSD-3-Clause | https://github.com/albertosottile/darkdetect |
| PyInstaller bootloader 6.22 | GPL-2.0 dengan pengecualian bootloader | https://pyinstaller.org |
| Python 3 runtime | PSF License | https://www.python.org/psf/license |

Komponen LGPL dapat diganti pengguna: kode sumber ODM Studio Pro tersedia penuh, sehingga aplikasi bisa dibangun ulang dengan versi PySide6/Qt lain.

## Tidak dibundel, dijalankan terpisah

| Komponen | Lisensi | Catatan |
| --- | --- | --- |
| OpenDroneMap (`opendronemap/odm`) | AGPL-3.0 | Diunduh pengguna lewat `docker pull` dan dijalankan sebagai container terpisah |
| WebODM | AGPL-3.0 | Opsional, dipasang sendiri oleh pengguna |
| Docker Desktop | Lisensi Docker | Dipasang sendiri oleh pengguna |

ODM Studio Pro adalah proyek independen dan tidak berafiliasi dengan OpenDroneMap atau Docker, Inc.
