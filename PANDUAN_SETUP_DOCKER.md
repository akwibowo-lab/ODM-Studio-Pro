# 🚁 Panduan Instalasi Prasyarat ODM Studio (Untuk Drone Mapper)

Panduan ini ditujukan bagi rekan-rekan surveyor / pilot drone yang baru pertama kali menggunakan **ODM Studio Portable** sebagai pengganti Agisoft Metashape.

---

## 1. Unduh & Pasang Docker Desktop (Gratis)
ODM Studio menggunakan container OpenDroneMap yang membutuhkan Docker untuk berjalan.
1. Unduh **Docker Desktop for Windows** dari situs resmi:
   👉 [https://www.docker.com/products/docker-desktop/](https://www.docker.com/products/docker-desktop/)
2. Jalankan file `Docker Desktop Installer.exe`.
3. **PENTING saat instalasi:** Pastikan opsi **"Use WSL 2 instead of Hyper-V (recommended)"** dalam keadaan **DICENTANG (Checked)**.
4. Klik **OK** dan tunggu proses pemasangan hingga selesai (restart PC jika diminta oleh Windows).

---

## 2. Pastikan Akselerasi GPU NVIDIA Aktif
Agar proses fotogrametri cepat seperti di Metashape, OpenDroneMap memanfaatkan kartu grafis NVIDIA (CUDA).
1. Pastikan driver kartu grafis NVIDIA Anda sudah versi terbaru:
   👉 Unduh dari GeForce Experience atau [NVIDIA Driver Download](https://www.nvidia.com/download/index.aspx).
2. Di Docker Desktop versi terbaru (WSL2), dukungan GPU NVIDIA sudah **otomatis aktif** tanpa perlu konfigurasi tambahan.

---

## 3. Menjalankan ODM Studio
1. Buka folder aplikasi, lalu klik ganda **`ODM_Studio.exe`**.
2. Pada pembukaan pertama, jendela **Setup Workspace** akan muncul:
   * Pilih drive/folder tempat Anda menyimpan foto drone (misal: `D:\Project_ODM` atau SSD eksternal).
   * Pastikan indikator status:
     - **Docker Desktop :** Terdeteksi Siap ✅
     - **Akselerasi GPU :** NVIDIA RTX/GTX Terdeteksi ✅
     - **Sisa Harddisk :** Minimal 20 GB Bebas ✅
3. Klik **"Simpan & Masuk ke Aplikasi"**.
4. Selesai! Anda siap memproses peta drone tanpa lisensi berbayar.
