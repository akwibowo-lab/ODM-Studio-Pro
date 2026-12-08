import os
import sys
import subprocess
import threading
import time
from datetime import datetime
import webbrowser
import customtkinter as ctk
from tkinter import messagebox

# Konfigurasi Tema
ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")

BASE_PATH = r"D:\Project_ODM"
BASE_PATH_DOCKER = "D:/Project_ODM"
WEBODM_PATH = os.path.join(os.environ.get("USERPROFILE", r"C:\Users\Default"), "WebODM")
DOCKER_EXE = r"C:\Program Files\Docker\Docker\Docker Desktop.exe"


class ODMStudioApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("ODM Studio Pro - by JDB Aerial")
        self.geometry("980x740")
        self.minsize(880, 650)

        self.current_process = None
        self.docker_ready = False
        self.webodm_running = False

        self.setup_ui()
        self.check_docker_async()
        self.refresh_project_list()

    def setup_ui(self):
        # Header Bar
        header = ctk.CTkFrame(self, corner_radius=10, fg_color="#1e222d")
        header.pack(fill="x", padx=15, pady=(15, 10))

        title_label = ctk.CTkLabel(
            header,
            text="🚁 ODM STUDIO PRO",
            font=ctk.CTkFont(size=22, weight="bold"),
            text_color="#38bdf8",
        )
        title_label.pack(side="left", padx=15, pady=10)

        subtitle = ctk.CTkLabel(
            header,
            text="All-in-One Automated Photogrammetry Manager (JDB Aerial)",
            font=ctk.CTkFont(size=13),
            text_color="#94a3b8",
        )
        subtitle.pack(side="left", padx=5, pady=10)

        # Status Docker Pill
        self.docker_status_badge = ctk.CTkLabel(
            header,
            text="Memeriksa Docker...",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#ffffff",
            fg_color="#475569",
            corner_radius=8,
            padx=12,
            pady=4,
        )
        self.docker_status_badge.pack(side="right", padx=15, pady=10)

        # Tabview Utama
        self.tabview = ctk.CTkTabview(self, corner_radius=10)
        self.tabview.pack(fill="both", expand=True, padx=15, pady=5)

        self.tab_project = self.tabview.add("📁 Buat Project Baru")
        self.tab_runner = self.tabview.add("⚙️ ODM Processing (CLI)")
        self.tab_webodm = self.tabview.add("🌐 WebODM Server")

        self.setup_tab_project()
        self.setup_tab_runner()
        self.setup_tab_webodm()

        # Log Console di bagian bawah
        self.setup_log_console()

    # ==========================================
    # TAB 1: BUAT PROJECT BARU
    # ==========================================
    def setup_tab_project(self):
        tab = self.tab_project
        frame = ctk.CTkFrame(tab, fg_color="#181c24", corner_radius=10)
        frame.pack(fill="both", expand=True, padx=15, pady=15)

        lbl = ctk.CTkLabel(
            frame,
            text="Inisialisasi Folder Project Fotogrametri",
            font=ctk.CTkFont(size=16, weight="bold"),
        )
        lbl.pack(anchor="w", padx=20, pady=(20, 5))

        desc = ctk.CTkLabel(
            frame,
            text=f"Folder akan dibuat di: {BASE_PATH}\nSecara otomatis membuat subfolder 'images' dan 'qgis_files'.",
            text_color="#94a3b8",
            justify="left",
        )
        desc.pack(anchor="w", padx=20, pady=(0, 20))

        # Input Form
        form = ctk.CTkFrame(frame, fg_color="transparent")
        form.pack(fill="x", padx=20)

        today_str = datetime.now().strftime("%y%m-%d")

        ctk.CTkLabel(form, text="Tanggal Pengambilan (YYMM-DD):", font=ctk.CTkFont(weight="bold")).grid(
            row=0, column=0, sticky="w", pady=8
        )
        self.entry_date = ctk.CTkEntry(form, width=280)
        self.entry_date.insert(0, today_str)
        self.entry_date.grid(row=0, column=1, sticky="w", padx=15, pady=8)

        ctk.CTkLabel(form, text="Nama Project:", font=ctk.CTkFont(weight="bold")).grid(
            row=1, column=0, sticky="w", pady=8
        )
        self.entry_name = ctk.CTkEntry(form, width=280, placeholder_text="Contoh: Tambang_BlokA atau Latihan")
        self.entry_name.grid(row=1, column=1, sticky="w", padx=15, pady=8)

        btn_box = ctk.CTkFrame(frame, fg_color="transparent")
        btn_box.pack(anchor="w", padx=20, pady=25)

        self.btn_create_proj = ctk.CTkButton(
            btn_box,
            text="✨ Buat Project & Buka Folder",
            font=ctk.CTkFont(size=14, weight="bold"),
            fg_color="#059669",
            hover_color="#047857",
            height=38,
            command=self.create_project,
        )
        self.btn_create_proj.pack(side="left", padx=(0, 10))

        self.btn_open_base = ctk.CTkButton(
            btn_box,
            text="📂 Buka Root Project ODM",
            fg_color="#334155",
            hover_color="#475569",
            height=38,
            command=lambda: os.startfile(BASE_PATH),
        )
        self.btn_open_base.pack(side="left")

    def create_project(self):
        date_str = self.entry_date.get().strip()
        proj_name = self.entry_name.get().strip()

        if not proj_name:
            messagebox.showwarning("Peringatan", "Nama project tidak boleh kosong!")
            return

        final_name = f"{date_str}_{proj_name}" if date_str else proj_name
        full_path = os.path.join(BASE_PATH, final_name)

        if os.path.exists(full_path):
            messagebox.showerror("Folder Sudah Ada", f"Folder '{final_name}' sudah ada di {BASE_PATH}!")
            return

        try:
            os.makedirs(os.path.join(full_path, "images"), exist_ok=True)
            os.makedirs(os.path.join(full_path, "qgis_files"), exist_ok=True)
            self.log(f"[SUCCESS] Folder project berhasil dibuat: {final_name}")
            os.startfile(full_path)
            self.refresh_project_list()
            messagebox.showinfo("Berhasil", f"Project '{final_name}' sukses dibuat!\nSilakan masukkan foto ke folder 'images'.")
            self.entry_name.delete(0, "end")
        except Exception as e:
            messagebox.showerror("Error", f"Gagal membuat folder: {e}")

    # ==========================================
    # TAB 2: ODM CLI RUNNER
    # ==========================================
    def setup_tab_runner(self):
        tab = self.tab_runner
        frame = ctk.CTkFrame(tab, fg_color="#181c24", corner_radius=10)
        frame.pack(fill="both", expand=True, padx=15, pady=15)

        # Baris Pemilihan Project
        proj_row = ctk.CTkFrame(frame, fg_color="transparent")
        proj_row.pack(fill="x", padx=20, pady=(15, 10))

        ctk.CTkLabel(proj_row, text="Pilih Project:", font=ctk.CTkFont(size=14, weight="bold")).pack(side="left", padx=(0, 10))
        self.combo_projects = ctk.CTkComboBox(proj_row, width=320, values=[], command=self.on_project_selected)
        self.combo_projects.pack(side="left", padx=(0, 10))

        self.btn_refresh_proj = ctk.CTkButton(
            proj_row, text="🔄 Refresh", width=90, fg_color="#334155", hover_color="#475569", command=self.refresh_project_list
        )
        self.btn_refresh_proj.pack(side="left", padx=(0, 15))

        self.lbl_image_status = ctk.CTkLabel(proj_row, text="Status Foto: -", font=ctk.CTkFont(size=13, weight="bold"))
        self.lbl_image_status.pack(side="left")

        # Pilihan Mode (Preset vs Custom)
        mode_box = ctk.CTkFrame(frame, fg_color="#1e2330", corner_radius=8)
        mode_box.pack(fill="x", padx=20, pady=10)

        ctk.CTkLabel(mode_box, text="PILIHAN MODE EKSEKUSI:", font=ctk.CTkFont(size=13, weight="bold"), text_color="#38bdf8").pack(
            anchor="w", padx=15, pady=(10, 5)
        )

        self.exec_mode_var = ctk.StringVar(value="preset")
        radio_box = ctk.CTkFrame(mode_box, fg_color="transparent")
        radio_box.pack(anchor="w", padx=15, pady=(0, 10))

        self.radio_preset = ctk.CTkRadioButton(
            radio_box, text="Gunakan Quick Preset (Rekomendasi)", variable=self.exec_mode_var, value="preset", command=self.toggle_mode
        )
        self.radio_preset.pack(side="left", padx=(0, 20))

        self.radio_custom = ctk.CTkRadioButton(
            radio_box, text="Atur Parameter Kustom Manual", variable=self.exec_mode_var, value="custom", command=self.toggle_mode
        )
        self.radio_custom.pack(side="left")

        # Container Frame Preset
        self.frame_preset = ctk.CTkFrame(mode_box, fg_color="transparent")
        self.frame_preset.pack(fill="x", padx=15, pady=(0, 15))

        ctk.CTkLabel(self.frame_preset, text="Pilih Profil Preset:").pack(side="left", padx=(0, 10))
        self.preset_options = {
            "Peta 2D Cepat (Medium, Skip 3D, DTM+DSM, KMZ)": "--feature-quality medium --pc-quality medium --dsm --dtm --skip-3dmodel --orthophoto-resolution 0 --build-overview --orthophoto-kmz",
            "Kualitas Maksimal (High, SIFT 40k, Ada 3D, KMZ)": "--feature-type sift --min-num-features 40000 --feature-quality high --pc-quality high --dsm --orthophoto-resolution 0 --build-overview --orthophoto-kmz",
            "Dataset Masif (+500 foto, Split Mode, KMZ)": "--feature-quality medium --pc-quality medium --split 400 --split-overlap 150 --dsm --dtm --skip-3dmodel --orthophoto-resolution 0 --orthophoto-kmz",
        }
        self.combo_preset = ctk.CTkComboBox(self.frame_preset, width=480, values=list(self.preset_options.keys()))
        self.combo_preset.set(list(self.preset_options.keys())[0])
        self.combo_preset.pack(side="left")

        # Container Frame Custom
        self.frame_custom = ctk.CTkFrame(mode_box, fg_color="transparent")

        custom_row1 = ctk.CTkFrame(self.frame_custom, fg_color="transparent")
        custom_row1.pack(anchor="w", pady=4)
        ctk.CTkLabel(custom_row1, text="Kualitas Detail:").pack(side="left", padx=(0, 10))
        self.combo_custom_quality = ctk.CTkComboBox(custom_row1, width=140, values=["MEDIUM", "HIGH"])
        self.combo_custom_quality.set("MEDIUM")
        self.combo_custom_quality.pack(side="left")

        custom_row2 = ctk.CTkFrame(self.frame_custom, fg_color="transparent")
        custom_row2.pack(anchor="w", pady=6)
        self.check_dsm = ctk.CTkCheckBox(custom_row2, text="Buat DSM")
        self.check_dsm.select()
        self.check_dsm.pack(side="left", padx=(0, 15))

        self.check_dtm = ctk.CTkCheckBox(custom_row2, text="Buat DTM (Kontur)")
        self.check_dtm.select()
        self.check_dtm.pack(side="left", padx=(0, 15))

        self.check_kmz = ctk.CTkCheckBox(custom_row2, text="Buat KMZ (Google Earth)")
        self.check_kmz.select()
        self.check_kmz.pack(side="left", padx=(0, 15))

        self.check_skip3d = ctk.CTkCheckBox(custom_row2, text="Skip 3D Model (.obj)")
        self.check_skip3d.select()
        self.check_skip3d.pack(side="left")

        # Tombol Eksekusi
        action_bar = ctk.CTkFrame(frame, fg_color="transparent")
        action_bar.pack(anchor="w", padx=20, pady=15)

        self.btn_run_odm = ctk.CTkButton(
            action_bar,
            text="▶️ JALANKAN ODM GPU PROCESSING",
            font=ctk.CTkFont(size=14, weight="bold"),
            fg_color="#0284c7",
            hover_color="#0369a1",
            height=40,
            command=self.start_odm_cli,
        )
        self.btn_run_odm.pack(side="left", padx=(0, 15))

        self.btn_stop_odm = ctk.CTkButton(
            action_bar,
            text="⏹️ Hentikan Proses",
            font=ctk.CTkFont(size=13, weight="bold"),
            fg_color="#b91c1c",
            hover_color="#991b1b",
            height=40,
            state="disabled",
            command=self.stop_current_process,
        )
        self.btn_stop_odm.pack(side="left")

    def toggle_mode(self):
        mode = self.exec_mode_var.get()
        if mode == "preset":
            self.frame_custom.pack_forget()
            self.frame_preset.pack(fill="x", padx=15, pady=(0, 15))
        else:
            self.frame_preset.pack_forget()
            self.frame_custom.pack(fill="x", padx=15, pady=(0, 15))

    def refresh_project_list(self):
        if not os.path.exists(BASE_PATH):
            os.makedirs(BASE_PATH, exist_ok=True)

        folders = [
            f for f in os.listdir(BASE_PATH)
            if os.path.isdir(os.path.join(BASE_PATH, f))
        ]
        folders.sort(reverse=True)

        if hasattr(self, "combo_projects"):
            self.combo_projects.configure(values=folders)
            if folders:
                self.combo_projects.set(folders[0])
                self.on_project_selected(folders[0])
            else:
                self.combo_projects.set("")
                self.lbl_image_status.configure(text="Belum ada folder project", text_color="#ef4444")

    def on_project_selected(self, project_name):
        if not project_name:
            return
        img_dir = os.path.join(BASE_PATH, project_name, "images")
        if not os.path.exists(img_dir):
            self.lbl_image_status.configure(text="⚠️ Folder 'images' tidak ada!", text_color="#ef4444")
            return

        valid_exts = {".jpg", ".jpeg", ".tif", ".tiff", ".png"}
        images = [f for f in os.listdir(img_dir) if os.path.splitext(f.lower())[1] in valid_exts]
        count = len(images)

        if count == 0:
            self.lbl_image_status.configure(text="⚠️ 0 Foto (Folder Kosong)", text_color="#ef4444")
        else:
            self.lbl_image_status.configure(text=f"✅ {count} Foto Terdeteksi", text_color="#22c55e")

    # ==========================================
    # TAB 3: WEBODM SERVER
    # ==========================================
    def setup_tab_webodm(self):
        tab = self.tab_webodm
        frame = ctk.CTkFrame(tab, fg_color="#181c24", corner_radius=10)
        frame.pack(fill="both", expand=True, padx=15, pady=15)

        lbl = ctk.CTkLabel(
            frame,
            text="WebODM Graphical User Interface Server",
            font=ctk.CTkFont(size=16, weight="bold"),
        )
        lbl.pack(anchor="w", padx=20, pady=(20, 5))

        desc = ctk.CTkLabel(
            frame,
            text=f"Aplikasi WebODM di: {WEBODM_PATH}\nTerhubung langsung ke penyimpanan data di: {BASE_PATH}",
            text_color="#94a3b8",
            justify="left",
        )
        desc.pack(anchor="w", padx=20, pady=(0, 25))

        btn_box = ctk.CTkFrame(frame, fg_color="transparent")
        btn_box.pack(anchor="w", padx=20, pady=10)

        self.btn_start_webodm = ctk.CTkButton(
            btn_box,
            text="🚀 Start WebODM (GPU Mode) & Buka Browser",
            font=ctk.CTkFont(size=14, weight="bold"),
            fg_color="#059669",
            hover_color="#047857",
            height=44,
            command=self.start_webodm,
        )
        self.btn_start_webodm.pack(side="left", padx=(0, 15))

        self.btn_stop_webodm = ctk.CTkButton(
            btn_box,
            text="🛑 Stop WebODM & Bebaskan RAM (WSL Shutdown)",
            font=ctk.CTkFont(size=14, weight="bold"),
            fg_color="#dc2626",
            hover_color="#b91c1c",
            height=44,
            command=self.stop_webodm,
        )
        self.btn_stop_webodm.pack(side="left")

        # Info Box
        info = ctk.CTkFrame(frame, fg_color="#1e2330", corner_radius=8)
        info.pack(fill="x", padx=20, pady=(30, 15))
        ctk.CTkLabel(
            info,
            text="💡 Tips Performa:\n"
                 "• Menekan tombol 'Stop WebODM' otomatis mematikan WSL (wsl --shutdown).\n"
                 "• Ini akan langsung membersihkan memori RAM besar yang ditahan oleh proses vmmem Windows.",
            font=ctk.CTkFont(size=12),
            text_color="#38bdf8",
            justify="left",
        ).pack(anchor="w", padx=15, pady=12)

    # ==========================================
    # LOG CONSOLE
    # ==========================================
    def setup_log_console(self):
        log_frame = ctk.CTkFrame(self, fg_color="#111827", corner_radius=10)
        log_frame.pack(fill="both", expand=True, padx=15, pady=(5, 15))

        header = ctk.CTkFrame(log_frame, fg_color="transparent")
        header.pack(fill="x", padx=12, pady=(8, 4))

        ctk.CTkLabel(
            header, text="💻 TERMINAL MONITOR & LOG", font=ctk.CTkFont(size=12, weight="bold"), text_color="#cbd5e1"
        ).pack(side="left")

        btn_clear = ctk.CTkButton(
            header, text="Bersihkan Log", width=100, height=26, fg_color="#334155", hover_color="#475569", command=self.clear_log
        )
        btn_clear.pack(side="right")

        self.txt_log = ctk.CTkTextbox(
            log_frame,
            fg_color="#030712",
            text_color="#22c55e",
            font=ctk.CTkFont(family="Consolas", size=11),
            corner_radius=6,
        )
        self.txt_log.pack(fill="both", expand=True, padx=12, pady=(0, 10))

    def log(self, text):
        def _append():
            self.txt_log.insert("end", text + "\n")
            self.txt_log.see("end")
        self.after(0, _append)

    def clear_log(self):
        self.txt_log.delete("1.0", "end")

    # ==========================================
    # DOCKER CONTROLLER & PRE-FLIGHT
    # ==========================================
    def check_docker_async(self):
        threading.Thread(target=self._check_docker_worker, daemon=True).start()

    def _check_docker_worker(self):
        self.log("[SYSTEM] Memeriksa status Docker...")
        res = subprocess.run(["docker", "info"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if res.returncode == 0:
            self.docker_ready = True
            self.after(0, lambda: self.docker_status_badge.configure(text="🟢 Docker Siap", fg_color="#059669"))
            self.log("[SYSTEM] Docker Engine aktif & siap digunakan.")
            self._check_odm_image()
        else:
            self.after(0, lambda: self.docker_status_badge.configure(text="🟡 Menyalakan Docker...", fg_color="#d97706"))
            self.log("[SYSTEM] Docker belum aktif. Mencoba menyalakan Docker Desktop otomatis...")
            if os.path.exists(DOCKER_EXE):
                subprocess.Popen([DOCKER_EXE])
                for i in range(12):
                    time.sleep(5)
                    check = subprocess.run(["docker", "info"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    if check.returncode == 0:
                        self.docker_ready = True
                        self.after(0, lambda: self.docker_status_badge.configure(text="🟢 Docker Siap", fg_color="#059669"))
                        self.log("[SYSTEM] Docker Desktop berhasil tersambung!")
                        self._check_odm_image()
                        return
            self.after(0, lambda: self.docker_status_badge.configure(text="🔴 Docker Mati", fg_color="#dc2626"))
            self.log("[ERROR] Docker Desktop gagal merespon. Silakan buka Docker Desktop secara manual.")

    def _check_odm_image(self):
        check = subprocess.run(["docker", "image", "inspect", "opendronemap/odm:gpu"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if check.returncode == 0:
            self.log("[SYSTEM] Docker Image 'opendronemap/odm:gpu' sudah siap.")
        else:
            self.log("[WARNING] Image 'opendronemap/odm:gpu' belum terunduh. Akan di-pull saat pertama kali dijalankan.")

    # ==========================================
    # RUNNER ODM CLI
    # ==========================================
    def start_odm_cli(self):
        if self.current_process is not None:
            messagebox.showwarning("Sedang Berjalan", "Sebuah proses masih aktif!")
            return

        proj_name = self.combo_projects.get()
        if not proj_name:
            messagebox.showwarning("Peringatan", "Pilih project terlebih dahulu!")
            return

        img_dir = os.path.join(BASE_PATH, proj_name, "images")
        if not os.path.exists(img_dir) or len(os.listdir(img_dir)) == 0:
            messagebox.showerror("Aset Kosong", f"Tidak ada foto di dalam folder {img_dir}!")
            return

        mode = self.exec_mode_var.get()
        if mode == "preset":
            preset_name = self.combo_preset.get()
            flags = self.preset_options[preset_name]
        else:
            q = self.combo_custom_quality.get()
            if q == "HIGH":
                q_flags = "--feature-type sift --min-num-features 40000 --feature-quality high --pc-quality high"
            else:
                q_flags = "--feature-quality medium --pc-quality medium"

            out_flags = ["--orthophoto-resolution 0", "--build-overview"]
            if self.check_dsm.get(): out_flags.append("--dsm")
            if self.check_dtm.get(): out_flags.append("--dtm")
            if self.check_kmz.get(): out_flags.append("--orthophoto-kmz")
            if self.check_skip3d.get(): out_flags.append("--skip-3dmodel")
            flags = f"{q_flags} {' '.join(out_flags)}"

        docker_cmd = [
            "docker", "run", "-i", "--rm",
            "-v", f"{BASE_PATH_DOCKER}:/datasets",
            "--gpus", "all",
            "opendronemap/odm:gpu",
            "--project-path", "/datasets",
            proj_name
        ] + flags.split()

        self.btn_run_odm.configure(state="disabled")
        self.btn_stop_odm.configure(state="normal")

        threading.Thread(target=self._run_process_stream, args=(docker_cmd, f"ODM Processing ({proj_name})"), daemon=True).start()

    def _run_process_stream(self, cmd_list, task_name):
        self.log(f"\n=======================================================")
        self.log(f"[START] Memulai: {task_name}")
        self.log(f"[COMMAND] {' '.join(cmd_list)}")
        self.log("=======================================================\n")

        try:
            self.current_process = subprocess.Popen(
                cmd_list,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                universal_newlines=True
            )

            for line in iter(self.current_process.stdout.readline, ''):
                clean_line = line.strip()
                if clean_line:
                    self.log(clean_line)

            self.current_process.stdout.close()
            ret = self.current_process.wait()

            if ret == 0:
                self.log(f"\n[SELESAI] {task_name} Berhasil Sempurna! (Exit code: 0)")
                self.after(0, lambda: messagebox.showinfo("Selesai", f"{task_name} telah berhasil selesai!"))
            else:
                self.log(f"\n[ERROR] {task_name} Berhenti dengan status code: {ret}")
        except Exception as e:
            self.log(f"\n[EXCEPTION] Terjadi kesalahan: {e}")
        finally:
            self.current_process = None
            self.after(0, lambda: self.btn_run_odm.configure(state="normal"))
            self.after(0, lambda: self.btn_stop_odm.configure(state="disabled"))

    def stop_current_process(self):
        if self.current_process:
            if messagebox.askyesno("Konfirmasi", "Apakah Anda yakin ingin membatalkan/menghentikan proses yang sedang berjalan?"):
                self.log("[USER] Menghentikan proses secara paksa...")
                self.current_process.terminate()
                self.current_process = None
                self.btn_run_odm.configure(state="normal")
                self.btn_stop_odm.configure(state="disabled")

    # ==========================================
    # WEBODM LAUNCHER & STOPPER
    # ==========================================
    def start_webodm(self):
        def _worker():
            self.log("\n[WEBODM] Menyiapkan server WebODM dengan GPU...")
            sh_script = os.path.join(WEBODM_PATH, "webodm.sh")
            if not os.path.exists(sh_script):
                self.log(f"[ERROR] webodm.sh tidak ditemukan di {WEBODM_PATH}")
                return

            cmd = ["sh", "webodm.sh", "start", "--gpu", "--data", BASE_PATH]
            self.log(f"[WEBODM] Eksekusi: {' '.join(cmd)}")
            try:
                proc = subprocess.run(cmd, cwd=WEBODM_PATH, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                for line in proc.stdout.splitlines():
                    if line.strip(): self.log(f"[WebODM] {line}")

                self.log("[WEBODM] Server WebODM telah aktif! Membuka browser dalam 5 detik...")
                time.sleep(5)
                webbrowser.open("http://localhost:8000")
                self.webodm_running = True
            except Exception as e:
                self.log(f"[WEBODM ERROR] Gagal memulai WebODM: {e}")

        threading.Thread(target=_worker, daemon=True).start()

    def stop_webodm(self):
        def _worker():
            self.log("\n[WEBODM] Mematikan server WebODM...")
            cmd = ["sh", "webodm.sh", "stop"]
            try:
                proc = subprocess.run(cmd, cwd=WEBODM_PATH, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                for line in proc.stdout.splitlines():
                    if line.strip(): self.log(f"[WebODM] {line}")
            except Exception as e:
                self.log(f"[ERROR] Gagal mematikan WebODM: {e}")

            self.log("[SYSTEM] Mematikan WSL (wsl --shutdown) untuk membersihkan vmmem RAM...")
            try:
                subprocess.run(["wsl", "--shutdown"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                self.log("[SYSTEM] RAM Anda berhasil dibebaskan sepenuhnya!")
                self.after(0, lambda: messagebox.showinfo("RAM Bebas", "WebODM dan WSL telah dimatikan.\nRAM sistem Anda kembali lega sepenuhnya!"))
            except Exception as e:
                self.log(f"[ERROR] Gagal mematikan WSL: {e}")

        threading.Thread(target=_worker, daemon=True).start()


if __name__ == "__main__":
    app = ODMStudioApp()
    app.mainloop()
