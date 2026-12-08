"""
ODM Studio Pro - Portable Photogrammetry Suite (by Akut Wibowo)
Modul Presentasi Antarmuka Pengguna (UI Layer).
Murni menangani widget, tata letak, dan interaksi pengguna.
Logika Docker, konfigurasi, dan parser didelegasikan ke modul terpisah.
"""

import os
import sys
import calendar
import time
from datetime import datetime
import webbrowser
import customtkinter as ctk
from tkinter import messagebox, filedialog

from config import (
    DOCKER_DOWNLOAD_URL,
    ODM_WEBSITE_URL,
    find_webodm_path,
    load_config,
    save_config,
    get_default_workspace,
)
from log_parser import strip_ansi, parse_ansi
from odm_engine import (
    PRESET_OPTIONS,
    is_docker_installed,
    check_docker_status,
    start_docker_desktop_background,
    check_odm_image,
    check_gpu_info,
    check_disk_space,
    build_odm_command,
    ODMProcessRunner,
    trigger_system_shutdown,
    cancel_system_shutdown,
    start_webodm_process,
    stop_webodm_process,
    shutdown_wsl,
)

# Konfigurasi Tema Antarmuka
ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")


# =========================================================================
# MODAL POPUP: KREDIT & TENTANG ODM (OPEN SOURCE RECOGNITION)
# =========================================================================
class AboutCreditsDialog(ctk.CTkToplevel):
    def __init__(self, parent):
        super().__init__(parent)
        self.title("Kredit & Lisensi Terbuka")
        self.geometry("520x420")
        self.resizable(False, False)
        self.grab_set()
        self.setup_ui()

    def setup_ui(self):
        container = ctk.CTkFrame(self, fg_color="#181c24", corner_radius=10)
        container.pack(fill="both", expand=True, padx=15, pady=15)

        lbl_head = ctk.CTkLabel(
            container, text="🚁 ODM Studio Pro", font=ctk.CTkFont(size=18, weight="bold"), text_color="#38bdf8"
        )
        lbl_head.pack(anchor="w", padx=20, pady=(15, 2))

        lbl_by = ctk.CTkLabel(
            container, text="Dibuat & Dikembangkan oleh: Akut Wibowo", font=ctk.CTkFont(size=13, weight="bold"), text_color="#f8fafc"
        )
        lbl_by.pack(anchor="w", padx=20, pady=(0, 15))

        box = ctk.CTkFrame(container, fg_color="#1e2330", corner_radius=8)
        box.pack(fill="both", expand=True, padx=20, pady=(0, 15))

        credit_text = (
            "PENGHARGAAN & KREDIT RESMI:\n\n"
            "• Engine Fotogrametri: OpenDroneMap (ODM)\n"
            "  Dikembangkan secara luar biasa oleh Komunitas Pengembang OpenDroneMap internasional.\n"
            "  Situs Resmi: https://www.opendronemap.org\n\n"
            "• Lisensi Engine: GNU General Public License v3 (GPLv3)\n"
            "  Open source sepenuhnya dan gratis digunakan oleh praktisi pemetaan drone dunia.\n\n"
            "• Tujuan Software ini:\n"
            "  Menyediakan antarmuka portable, sederhana, dan terotomasi untuk rekan-rekan surveyor "
            "  agar dapat menghasilkan Orthomosaic, DSM/DTM, dan KMZ berkualitas tinggi tanpa "
            "  ketergantungan software berbayar."
        )

        lbl_cred = ctk.CTkLabel(
            box, text=credit_text, font=ctk.CTkFont(size=11), text_color="#cbd5e1", justify="left", wraplength=440
        )
        lbl_cred.pack(anchor="w", padx=15, pady=12)

        btn_box = ctk.CTkFrame(container, fg_color="transparent")
        btn_box.pack(fill="x", padx=20, pady=(0, 10))

        btn_web = ctk.CTkButton(
            btn_box, text="🌐 Kunjungi OpenDroneMap.org", fg_color="#0284c7", hover_color="#0369a1",
            command=lambda: webbrowser.open(ODM_WEBSITE_URL)
        )
        btn_web.pack(side="left")

        btn_close = ctk.CTkButton(
            btn_box, text="Tutup", width=90, fg_color="#475569", hover_color="#64748b", command=self.destroy
        )
        btn_close.pack(side="right")


# =========================================================================
# MODAL POPUP: DATE PICKER KALENDER VISUAL
# =========================================================================
class DatePickerDialog(ctk.CTkToplevel):
    def __init__(self, parent, on_date_selected):
        super().__init__(parent)
        self.on_date_selected = on_date_selected

        self.title("Pilih Tanggal Pengambilan")
        self.geometry("360x380")
        self.resizable(False, False)
        self.grab_set()

        today = datetime.now()
        self.current_year = today.year
        self.current_month = today.month

        self.setup_ui()
        self.render_calendar()

    def setup_ui(self):
        container = ctk.CTkFrame(self, fg_color="#181c24", corner_radius=10)
        container.pack(fill="both", expand=True, padx=12, pady=12)

        nav_frame = ctk.CTkFrame(container, fg_color="transparent")
        nav_frame.pack(fill="x", padx=10, pady=(10, 8))

        btn_prev = ctk.CTkButton(
            nav_frame, text="◀", width=36, height=28, fg_color="#334155", hover_color="#475569", command=self.prev_month
        )
        btn_prev.pack(side="left")

        self.lbl_month_year = ctk.CTkLabel(
            nav_frame, text="", font=ctk.CTkFont(size=14, weight="bold"), text_color="#38bdf8"
        )
        self.lbl_month_year.pack(side="left", expand=True)

        btn_next = ctk.CTkButton(
            nav_frame, text="▶", width=36, height=28, fg_color="#334155", hover_color="#475569", command=self.next_month
        )
        btn_next.pack(side="right")

        days_header = ctk.CTkFrame(container, fg_color="transparent")
        days_header.pack(fill="x", padx=10, pady=(2, 4))
        day_names = ["Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min"]
        for d in day_names:
            lbl_d = ctk.CTkLabel(days_header, text=d, width=42, font=ctk.CTkFont(size=11, weight="bold"), text_color="#94a3b8")
            lbl_d.pack(side="left", padx=2)

        self.grid_frame = ctk.CTkFrame(container, fg_color="transparent")
        self.grid_frame.pack(fill="both", expand=True, padx=10, pady=2)

        footer = ctk.CTkFrame(container, fg_color="transparent")
        footer.pack(fill="x", padx=10, pady=(6, 10))

        btn_today = ctk.CTkButton(
            footer, text="📍 Hari Ini", width=120, height=28, fg_color="#0284c7", hover_color="#0369a1", command=self.select_today
        )
        btn_today.pack(side="left", padx=5)

        btn_cancel = ctk.CTkButton(
            footer, text="Batal", width=80, height=28, fg_color="#475569", hover_color="#64748b", command=self.destroy
        )
        btn_cancel.pack(side="right", padx=5)

    def render_calendar(self):
        for widget in self.grid_frame.winfo_children():
            widget.destroy()

        month_name = calendar.month_name[self.current_month]
        self.lbl_month_year.configure(text=f"{month_name} {self.current_year}")

        cal = calendar.monthcalendar(self.current_year, self.current_month)
        today = datetime.now()

        for r_idx, week in enumerate(cal):
            row_f = ctk.CTkFrame(self.grid_frame, fg_color="transparent")
            row_f.pack(fill="x", pady=1)
            for day in week:
                if day == 0:
                    lbl_empty = ctk.CTkLabel(row_f, text="", width=42, height=28)
                    lbl_empty.pack(side="left", padx=2)
                else:
                    is_today = (day == today.day and self.current_month == today.month and self.current_year == today.year)
                    fg = "#059669" if is_today else "#1e293b"
                    txt_color = "#ffffff" if is_today else "#cbd5e1"
                    btn = ctk.CTkButton(
                        row_f,
                        text=str(day),
                        width=42,
                        height=28,
                        fg_color=fg,
                        text_color=txt_color,
                        hover_color="#0284c7",
                        command=lambda d=day: self.on_day_clicked(d),
                    )
                    btn.pack(side="left", padx=2)

    def prev_month(self):
        self.current_month -= 1
        if self.current_month < 1:
            self.current_month = 12
            self.current_year -= 1
        self.render_calendar()

    def next_month(self):
        self.current_month += 1
        if self.current_month > 12:
            self.current_month = 1
            self.current_year += 1
        self.render_calendar()

    def select_today(self):
        today = datetime.now()
        self.on_day_clicked(today.day, today.month, today.year)

    def on_day_clicked(self, day, month=None, year=None):
        m = month or self.current_month
        y = year or self.current_year
        formatted = f"{str(y)[-2:]}{m:02d}-{day:02d}"
        if self.on_date_selected:
            self.on_date_selected(formatted)
        self.destroy()


# =========================================================================
# JENDELA SETUP WIZARD & PREREQUISITES CHECKLIST
# =========================================================================
class WorkspaceSetupDialog(ctk.CTkToplevel):
    def __init__(self, parent, on_saved_callback, is_first_run=False):
        super().__init__(parent)
        self.parent = parent
        self.on_saved_callback = on_saved_callback
        self.is_first_run = is_first_run

        self.title("Setup & Pemeriksaan Sistem - ODM Studio")
        self.geometry("700x560")
        self.resizable(False, False)
        self.grab_set()

        self.setup_ui()
        self.update_diagnostics()

    def setup_ui(self):
        container = ctk.CTkFrame(self, fg_color="#181c24", corner_radius=12)
        container.pack(fill="both", expand=True, padx=20, pady=20)

        header_text = "🚁 Setup Awal ODM Studio - by Akut Wibowo" if self.is_first_run else "⚙️ Pengaturan & Prasyarat Sistem"
        lbl_head = ctk.CTkLabel(
            container, text=header_text, font=ctk.CTkFont(size=18, weight="bold"), text_color="#38bdf8"
        )
        lbl_head.pack(anchor="w", padx=20, pady=(15, 4))

        lbl_sub = ctk.CTkLabel(
            container,
            text="Pastikan lingkungan komputer memenuhi prasyarat sebelum memulai pemrosesan peta drone.",
            font=ctk.CTkFont(size=12),
            text_color="#94a3b8",
            justify="left",
        )
        lbl_sub.pack(anchor="w", padx=20, pady=(0, 15))

        box_path = ctk.CTkFrame(container, fg_color="#1e2330", corner_radius=8)
        box_path.pack(fill="x", padx=20, pady=6)

        ctk.CTkLabel(box_path, text="1. Lokasi Folder Workspace (Proyek Drone):", font=ctk.CTkFont(weight="bold")).pack(
            anchor="w", padx=15, pady=(10, 4)
        )

        row_input = ctk.CTkFrame(box_path, fg_color="transparent")
        row_input.pack(fill="x", padx=15, pady=(0, 12))

        cfg = load_config()
        default_path = cfg.get("workspace_dir", get_default_workspace())

        self.entry_path = ctk.CTkEntry(row_input, width=460)
        self.entry_path.insert(0, default_path)
        self.entry_path.pack(side="left", padx=(0, 10))

        btn_browse = ctk.CTkButton(
            row_input, text="📂 Browse...", width=90, fg_color="#334155", hover_color="#475569", command=self.browse_folder
        )
        btn_browse.pack(side="left")

        diag_box = ctk.CTkFrame(container, fg_color="#1e2330", corner_radius=8)
        diag_box.pack(fill="x", padx=20, pady=6)

        ctk.CTkLabel(diag_box, text="2. Status Prasyarat Sistem (Prerequisites):", font=ctk.CTkFont(weight="bold"), text_color="#cbd5e1").pack(
            anchor="w", padx=15, pady=(10, 8)
        )

        row_docker = ctk.CTkFrame(diag_box, fg_color="transparent")
        row_docker.pack(fill="x", padx=15, pady=3)
        self.lbl_docker = ctk.CTkLabel(row_docker, text="• Docker Desktop  : Memeriksa...", font=ctk.CTkFont(size=12))
        self.lbl_docker.pack(side="left")
        self.btn_download_docker = ctk.CTkButton(
            row_docker, text="🌐 Download Docker", width=130, height=24, fg_color="#0284c7", hover_color="#0369a1",
            command=lambda: webbrowser.open(DOCKER_DOWNLOAD_URL)
        )
        self.btn_download_docker.pack(side="right")
        self.btn_download_docker.pack_forget()

        row_gpu = ctk.CTkFrame(diag_box, fg_color="transparent")
        row_gpu.pack(fill="x", padx=15, pady=3)
        self.lbl_gpu = ctk.CTkLabel(row_gpu, text="• Akselerasi GPU : Memeriksa...", font=ctk.CTkFont(size=12))
        self.lbl_gpu.pack(side="left")

        row_image = ctk.CTkFrame(diag_box, fg_color="transparent")
        row_image.pack(fill="x", padx=15, pady=3)
        self.lbl_image = ctk.CTkLabel(row_image, text="• Image ODM GPU   : Memeriksa...", font=ctk.CTkFont(size=12))
        self.lbl_image.pack(side="left")

        row_disk = ctk.CTkFrame(diag_box, fg_color="transparent")
        row_disk.pack(fill="x", padx=15, pady=(3, 10))
        self.lbl_disk = ctk.CTkLabel(row_disk, text="• Sisa Harddisk   : Memeriksa...", font=ctk.CTkFont(size=12))
        self.lbl_disk.pack(side="left")

        btn_box = ctk.CTkFrame(container, fg_color="transparent")
        btn_box.pack(pady=15)

        self.btn_save = ctk.CTkButton(
            btn_box,
            text="🚀 Simpan & Masuk ke Aplikasi",
            font=ctk.CTkFont(size=14, weight="bold"),
            fg_color="#059669",
            hover_color="#047857",
            height=40,
            width=260,
            command=self.save_and_close,
        )
        self.btn_save.pack()

    def browse_folder(self):
        selected = filedialog.askdirectory(initialdir=self.entry_path.get(), title="Pilih Folder Workspace Proyek")
        if selected:
            self.entry_path.delete(0, "end")
            self.entry_path.insert(0, os.path.normpath(selected))
            self.update_diagnostics()

    def update_diagnostics(self):
        path = self.entry_path.get().strip()
        disk_info = check_disk_space(path)
        self.lbl_disk.configure(text=disk_info["display_text"], text_color=disk_info["color"])

        def _check_async():
            d_info = check_docker_status()
            if not d_info["installed"]:
                self.after(0, lambda: self.lbl_docker.configure(text="• Docker Desktop  : Belum Terpasang di PC ❌", text_color="#ef4444"))
                self.after(0, lambda: self.btn_download_docker.pack(side="right"))
            elif d_info["running"]:
                self.after(0, lambda: self.lbl_docker.configure(text="• Docker Desktop  : Terpasang & Mesin Siap ✅", text_color="#22c55e"))
                self.after(0, lambda: self.btn_download_docker.pack_forget())
            else:
                self.after(0, lambda: self.lbl_docker.configure(text="• Docker Desktop  : Terpasang (Akan dinyalakan otomatis) 🟡", text_color="#eab308"))
                self.after(0, lambda: self.btn_download_docker.pack_forget())

            gpu_info = check_gpu_info()
            self.after(0, lambda: self.lbl_gpu.configure(text=gpu_info["display_text"], text_color=gpu_info["color"]))

            img_ok = check_odm_image()
            if img_ok:
                self.after(0, lambda: self.lbl_image.configure(text="• Image ODM GPU   : Sudah Terunduh di Sistem ✅", text_color="#22c55e"))
            else:
                self.after(0, lambda: self.lbl_image.configure(text="• Image ODM GPU   : Belum Terunduh (Akan di-pull otomatis) ⚠️", text_color="#eab308"))

        import threading
        threading.Thread(target=_check_async, daemon=True).start()

    def save_and_close(self):
        target = self.entry_path.get().strip()
        if not target:
            messagebox.showwarning("Peringatan", "Folder workspace tidak boleh kosong!")
            return

        os.makedirs(target, exist_ok=True)
        cfg = load_config()
        cfg["workspace_dir"] = target
        save_config(cfg)

        if self.on_saved_callback:
            self.on_saved_callback(target)
        self.destroy()


# =========================================================================
# APLIKASI UTAMA (ODM STUDIO PRO - BY AKUT WIBOWO)
# =========================================================================
class ODMStudioApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("ODM Studio Pro - by Akut Wibowo")
        self.geometry("1020x800")
        self.minsize(920, 720)

        self.runner = ODMProcessRunner()
        self.docker_ready = False
        self.webodm_running = False
        self._max_progress = 0.0
        self._shutdown_timer_id = None
        self.shutdown_countdown_sec = 0

        cfg = load_config()
        self.workspace_dir = cfg.get("workspace_dir", "")

        self.setup_ui()

        if not self.workspace_dir or not os.path.exists(self.workspace_dir):
            self.after(200, lambda: WorkspaceSetupDialog(self, self.on_workspace_updated, is_first_run=True))
        else:
            self.refresh_project_list()

        self.check_docker_async()

    def on_workspace_updated(self, new_workspace):
        self.workspace_dir = new_workspace
        self.lbl_workspace_path.configure(text=f"Workspace: {self.workspace_dir}")
        self.refresh_project_list()
        self.log(f"[CONFIG] Folder workspace aktif: {self.workspace_dir}")

    def setup_ui(self):
        header = ctk.CTkFrame(self, corner_radius=10, fg_color="#1e222d")
        header.pack(fill="x", padx=15, pady=(15, 8))

        title_box = ctk.CTkFrame(header, fg_color="transparent")
        title_box.pack(side="left", padx=15, pady=8)

        ctk.CTkLabel(
            title_box,
            text="🚁 ODM STUDIO PRO",
            font=ctk.CTkFont(size=20, weight="bold"),
            text_color="#38bdf8",
        ).pack(anchor="w")

        ctk.CTkLabel(
            title_box,
            text="by Akut Wibowo • Powered by OpenDroneMap",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#f8fafc",
        ).pack(anchor="w")

        self.lbl_workspace_path = ctk.CTkLabel(
            title_box,
            text=f"Workspace: {self.workspace_dir or 'Belum disetel'}",
            font=ctk.CTkFont(size=11),
            text_color="#94a3b8",
        )
        self.lbl_workspace_path.pack(anchor="w")

        right_box = ctk.CTkFrame(header, fg_color="transparent")
        right_box.pack(side="right", padx=15, pady=8)

        btn_credits = ctk.CTkButton(
            right_box,
            text="ℹ️ Kredit & ODM",
            width=110,
            height=28,
            fg_color="#0284c7",
            hover_color="#0369a1",
            command=lambda: AboutCreditsDialog(self),
        )
        btn_credits.pack(side="right", padx=(8, 0))

        btn_chg_ws = ctk.CTkButton(
            right_box,
            text="⚙️ Prasyarat & Folder",
            width=140,
            height=28,
            fg_color="#334155",
            hover_color="#475569",
            command=lambda: WorkspaceSetupDialog(self, self.on_workspace_updated, is_first_run=False),
        )
        btn_chg_ws.pack(side="right", padx=(8, 0))

        self.docker_status_badge = ctk.CTkLabel(
            right_box,
            text="Memeriksa Docker...",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#ffffff",
            fg_color="#475569",
            corner_radius=8,
            padx=12,
            pady=4,
        )
        self.docker_status_badge.pack(side="right")

        self.tabview = ctk.CTkTabview(self, corner_radius=10)
        self.tabview.pack(fill="both", expand=True, padx=15, pady=5)

        self.tab_project = self.tabview.add("📁 Buat Project Baru")
        self.tab_runner = self.tabview.add("⚙️ ODM Processing (CLI)")
        self.tab_webodm = self.tabview.add("🌐 WebODM Server")

        self.setup_tab_project()
        self.setup_tab_runner()
        self.setup_tab_webodm()

        self.setup_log_console()

    # ==========================================
    # TAB 1: BUAT PROJECT BARU DENGAN DATE PICKER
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
        lbl.pack(anchor="w", padx=20, pady=(15, 4))

        desc = ctk.CTkLabel(
            frame,
            text="Otomatis menyiapkan struktur folder standar: 'images' (foto drone) dan 'qgis_files' (analisis GIS).\n"
                 "Gunakan Date Picker untuk memilih tanggal pengambilan foto tanpa perlu ketik manual.",
            text_color="#94a3b8",
            justify="left",
        )
        desc.pack(anchor="w", padx=20, pady=(0, 15))

        form = ctk.CTkFrame(frame, fg_color="transparent")
        form.pack(fill="x", padx=20)

        ctk.CTkLabel(form, text="Tanggal Pengambilan:", font=ctk.CTkFont(weight="bold")).grid(
            row=0, column=0, sticky="w", pady=8
        )
        date_box = ctk.CTkFrame(form, fg_color="transparent")
        date_box.grid(row=0, column=1, sticky="w", padx=15, pady=8)

        today_str = datetime.now().strftime("%y%m-%d")
        self.entry_date = ctk.CTkEntry(date_box, width=160, font=ctk.CTkFont(weight="bold"))
        self.entry_date.insert(0, today_str)
        self.entry_date.pack(side="left", padx=(0, 10))

        btn_pick_date = ctk.CTkButton(
            date_box,
            text="📅 Pilih Tanggal",
            width=120,
            fg_color="#0284c7",
            hover_color="#0369a1",
            command=self.open_date_picker,
        )
        btn_pick_date.pack(side="left")

        ctk.CTkLabel(form, text="Nama Project:", font=ctk.CTkFont(weight="bold")).grid(
            row=1, column=0, sticky="w", pady=8
        )
        self.entry_name = ctk.CTkEntry(form, width=380, placeholder_text="Contoh: KebunTeh_Petak1 atau BlokA")
        self.entry_name.grid(row=1, column=1, sticky="w", padx=15, pady=8)
        self.entry_name.bind("<KeyRelease>", lambda event: self.update_folder_preview())

        preview_box = ctk.CTkFrame(frame, fg_color="#1e2330", corner_radius=8)
        preview_box.pack(fill="x", padx=20, pady=12)

        self.lbl_folder_preview = ctk.CTkLabel(
            preview_box,
            text=f"📁 Pratinjau Nama Folder: {today_str}_(Nama_Project)",
            font=ctk.CTkFont(family="Consolas", size=13, weight="bold"),
            text_color="#38bdf8",
        )
        self.lbl_folder_preview.pack(anchor="w", padx=15, pady=10)

        btn_box = ctk.CTkFrame(frame, fg_color="transparent")
        btn_box.pack(anchor="w", padx=20, pady=15)

        self.btn_create_proj = ctk.CTkButton(
            btn_box,
            text="✨ Buat Project & Buka Folder",
            font=ctk.CTkFont(size=14, weight="bold"),
            fg_color="#059669",
            hover_color="#047857",
            height=40,
            command=self.create_project,
        )
        self.btn_create_proj.pack(side="left", padx=(0, 10))

        self.btn_open_base = ctk.CTkButton(
            btn_box,
            text="📂 Buka Root Workspace",
            fg_color="#334155",
            hover_color="#475569",
            height=40,
            command=self.open_workspace_in_explorer,
        )
        self.btn_open_base.pack(side="left")

    def open_date_picker(self):
        DatePickerDialog(self, self.on_date_selected)

    def on_date_selected(self, formatted_date):
        self.entry_date.delete(0, "end")
        self.entry_date.insert(0, formatted_date)
        self.update_folder_preview()

    def update_folder_preview(self):
        d = self.entry_date.get().strip()
        n = self.entry_name.get().strip()
        if not n:
            n = "(Nama_Project)"
        final = f"{d}_{n}" if d else n
        self.lbl_folder_preview.configure(text=f"📁 Pratinjau Nama Folder: {final}")

    def open_workspace_in_explorer(self):
        if self.workspace_dir and os.path.exists(self.workspace_dir):
            os.startfile(self.workspace_dir)
        else:
            messagebox.showwarning("Peringatan", "Folder workspace belum disetel!")

    def create_project(self):
        if not self.workspace_dir:
            messagebox.showwarning("Peringatan", "Atur folder workspace terlebih dahulu!")
            return

        date_str = self.entry_date.get().strip()
        proj_name = self.entry_name.get().strip()

        if not proj_name:
            messagebox.showwarning("Peringatan", "Nama project tidak boleh kosong!")
            return

        final_name = f"{date_str}_{proj_name}" if date_str else proj_name
        full_path = os.path.join(self.workspace_dir, final_name)

        if os.path.exists(full_path):
            messagebox.showerror("Folder Sudah Ada", f"Folder '{final_name}' sudah ada di workspace!")
            return

        try:
            os.makedirs(os.path.join(full_path, "images"), exist_ok=True)
            os.makedirs(os.path.join(full_path, "qgis_files"), exist_ok=True)
            self.log(f"[SUCCESS] Folder project berhasil dibuat: {final_name}")
            os.startfile(full_path)
            self.refresh_project_list()
            messagebox.showinfo("Berhasil", f"Project '{final_name}' sukses dibuat!\nSilakan masukkan foto Anda ke folder 'images'.")
            self.entry_name.delete(0, "end")
            self.update_folder_preview()
        except Exception as e:
            messagebox.showerror("Error", f"Gagal membuat folder: {e}")

    # ==========================================
    # TAB 2: ODM CLI RUNNER & AUTO-SHUTDOWN
    # ==========================================
    def setup_tab_runner(self):
        tab = self.tab_runner
        frame = ctk.CTkFrame(tab, fg_color="#181c24", corner_radius=10)
        frame.pack(fill="both", expand=True, padx=15, pady=15)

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

        mode_box = ctk.CTkFrame(frame, fg_color="#1e2330", corner_radius=8)
        mode_box.pack(fill="x", padx=20, pady=10)

        ctk.CTkLabel(mode_box, text="PILIHAN PROFIL PROCESSING:", font=ctk.CTkFont(size=13, weight="bold"), text_color="#38bdf8").pack(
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

        # Container Preset
        self.frame_preset = ctk.CTkFrame(mode_box, fg_color="transparent")
        self.frame_preset.pack(fill="x", padx=15, pady=(0, 15))

        ctk.CTkLabel(self.frame_preset, text="Preset:").pack(side="left", padx=(0, 10))
        self.preset_options = PRESET_OPTIONS
        self.combo_preset = ctk.CTkComboBox(self.frame_preset, width=480, values=list(self.preset_options.keys()))
        self.combo_preset.set(list(self.preset_options.keys())[0])
        self.combo_preset.pack(side="left")

        # Container Custom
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

        # FITUR: OPSI AUTO SHUTDOWN SAAT SELESAI
        opt_box = ctk.CTkFrame(frame, fg_color="transparent")
        opt_box.pack(fill="x", padx=20, pady=(4, 10))

        self.check_auto_shutdown = ctk.CTkCheckBox(
            opt_box,
            text="🌙 Matikan PC Otomatis Saat Selesai (Fitur Tinggal Tidur)",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#f59e0b",
        )
        self.check_auto_shutdown.pack(side="left")

        # Action Buttons
        action_bar = ctk.CTkFrame(frame, fg_color="transparent")
        action_bar.pack(anchor="w", padx=20, pady=10)

        self.btn_run_odm = ctk.CTkButton(
            action_bar,
            text="▶️ JALANKAN ODM GPU PROCESSING",
            font=ctk.CTkFont(size=14, weight="bold"),
            fg_color="#0284c7",
            hover_color="#0369a1",
            height=40,
            command=self.start_odm_cli,
        )
        self.btn_run_odm.pack(side="left", padx=(0, 12))

        self.btn_stop_odm = ctk.CTkButton(
            action_bar,
            text="⏹️ Hentikan",
            font=ctk.CTkFont(size=13, weight="bold"),
            fg_color="#b91c1c",
            hover_color="#991b1b",
            height=40,
            state="disabled",
            command=self.stop_current_process,
        )
        self.btn_stop_odm.pack(side="left", padx=(0, 12))

        self.btn_open_result = ctk.CTkButton(
            action_bar,
            text="📂 Buka Folder Hasil",
            font=ctk.CTkFont(size=13, weight="bold"),
            fg_color="#334155",
            hover_color="#475569",
            height=40,
            command=self.open_current_project_folder,
        )
        self.btn_open_result.pack(side="left")

    def open_current_project_folder(self):
        proj = self.combo_projects.get()
        if proj and self.workspace_dir:
            p = os.path.join(self.workspace_dir, proj)
            if os.path.exists(p):
                os.startfile(p)

    def toggle_mode(self):
        mode = self.exec_mode_var.get()
        if mode == "preset":
            self.frame_custom.pack_forget()
            self.frame_preset.pack(fill="x", padx=15, pady=(0, 15))
        else:
            self.frame_preset.pack_forget()
            self.frame_custom.pack(fill="x", padx=15, pady=(0, 15))

    # ==========================================
    # FILTER EXCLUDE SISTEM & __pycache__
    # ==========================================
    def refresh_project_list(self):
        if not self.workspace_dir or not os.path.exists(self.workspace_dir):
            return

        ignored_names = {
            "__pycache__", "build", "dist", "_archive_bat", "_legacy_bat",
            "qgis_files", "images", "assets", "docs", "logs"
        }

        folders = [
            f for f in os.listdir(self.workspace_dir)
            if os.path.isdir(os.path.join(self.workspace_dir, f))
            and not f.startswith((".", "_"))
            and f not in ignored_names
        ]
        folders.sort(reverse=True)

        if hasattr(self, "combo_projects"):
            self.combo_projects.configure(values=folders)
            if folders:
                self.combo_projects.set(folders[0])
                self.on_project_selected(folders[0])
            else:
                self.combo_projects.set("")
                self.lbl_image_status.configure(text="Belum ada project di folder ini", text_color="#ef4444")

    def on_project_selected(self, project_name):
        if not project_name or not self.workspace_dir:
            return
        img_dir = os.path.join(self.workspace_dir, project_name, "images")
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

        current_webodm = find_webodm_path() or "(Belum diatur - Pilih saat memulai)"
        self.lbl_webodm_desc = ctk.CTkLabel(
            frame,
            text=f"Aplikasi WebODM di: {current_webodm}\nTerhubung ke Workspace: {self.workspace_dir}",
            text_color="#94a3b8",
            justify="left",
        )
        self.lbl_webodm_desc.pack(anchor="w", padx=20, pady=(0, 25))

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

        info = ctk.CTkFrame(frame, fg_color="#1e2330", corner_radius=8)
        info.pack(fill="x", padx=20, pady=(30, 15))
        ctk.CTkLabel(
            info,
            text="💡 Tips Praktisi Drone:\n"
                 "• Jika Anda hanya membutuhkan Orthophoto, DSM, dan KMZ untuk QGIS, cukup gunakan Tab 2 (CLI Runner).\n"
                 "• Gunakan WebODM jika ingin melakukan pengukuran volume/kontur langsung di Google Chrome.",
            font=ctk.CTkFont(size=12),
            text_color="#38bdf8",
            justify="left",
        ).pack(anchor="w", padx=15, pady=12)

    # ==========================================
    # LOG CONSOLE & VISUAL PROGRESS BAR
    # ==========================================
    def setup_log_console(self):
        log_frame = ctk.CTkFrame(self, fg_color="#111827", corner_radius=10)
        log_frame.pack(fill="both", expand=True, padx=15, pady=(5, 15))

        prog_row = ctk.CTkFrame(log_frame, fg_color="transparent")
        prog_row.pack(fill="x", padx=12, pady=(8, 4))

        self.lbl_stage = ctk.CTkLabel(
            prog_row, text="Status: Siap", font=ctk.CTkFont(size=12, weight="bold"), text_color="#38bdf8"
        )
        self.lbl_stage.pack(side="left")

        btn_clear = ctk.CTkButton(
            prog_row, text="Bersihkan Log", width=100, height=24, fg_color="#334155", hover_color="#475569", command=self.clear_log
        )
        btn_clear.pack(side="right")

        self.prog_bar = ctk.CTkProgressBar(log_frame, height=8, corner_radius=4)
        self.prog_bar.pack(fill="x", padx=12, pady=(0, 8))
        self.prog_bar.set(0)

        # Banner hitung mundur auto-shutdown (disembunyikan saat normal)
        self.shutdown_banner = ctk.CTkFrame(log_frame, fg_color="#7f1d1d", corner_radius=8)

        self.lbl_shutdown_countdown = ctk.CTkLabel(
            self.shutdown_banner,
            text="",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#fef2f2",
        )
        self.lbl_shutdown_countdown.pack(side="left", padx=15, pady=8)

        self.btn_cancel_shutdown = ctk.CTkButton(
            self.shutdown_banner,
            text="⛔ Batalkan Shutdown",
            fg_color="#dc2626",
            hover_color="#b91c1c",
            font=ctk.CTkFont(weight="bold"),
            height=28,
            command=self.cancel_auto_shutdown,
        )
        self.btn_cancel_shutdown.pack(side="right", padx=(5, 12), pady=8)

        self.btn_open_shutdown_folder = ctk.CTkButton(
            self.shutdown_banner,
            text="📂 Buka Folder Hasil",
            fg_color="#334155",
            hover_color="#475569",
            height=28,
            command=self.open_current_project_folder,
        )
        self.btn_open_shutdown_folder.pack(side="right", padx=5, pady=8)

        self.txt_log = ctk.CTkTextbox(
            log_frame,
            fg_color="#030712",
            text_color="#22c55e",
            font=ctk.CTkFont(family="Consolas", size=11),
            corner_radius=6,
        )
        self.txt_log.pack(fill="both", expand=True, padx=12, pady=(0, 10))
        self.txt_log.tag_config("error", foreground="#ef4444")
        self.txt_log.tag_config("warning", foreground="#eab308")
        self.txt_log.tag_config("cyan", foreground="#38bdf8")
        self.txt_log.tag_config("green", foreground="#22c55e")

    def log(self, text):
        clean_text = strip_ansi(str(text))
        def _append():
            tag = None
            upper = clean_text.upper()
            if any(k in upper for k in ["[ERROR]", "ERROR:", "FAIL", "FAILED", "CRITICAL"]):
                tag = "error"
            elif any(k in upper for k in ["[WARNING]", "[WARN]", "WARNING:"]):
                tag = "warning"
            elif any(k in upper for k in ["[INFO]", "[SYSTEM]", "[START]", "[SELESAI]"]):
                tag = "cyan"

            if tag:
                self.txt_log.insert("end", clean_text + "\n", tag)
            else:
                self.txt_log.insert("end", clean_text + "\n")
            self.txt_log.see("end")
        self.after(0, _append)

    def set_progress(self, val, stage_text, force=False):
        def _update():
            if force:
                self._max_progress = val
                self.prog_bar.set(val)
                self.lbl_stage.configure(text=f"Status: {stage_text}" if val in (0.0, 1.0) else f"Proses: {stage_text} ({int(val*100)}%)")
                return

            if val < self._max_progress:
                # Monotonik: abaikan baris yang mundur (persen maupun teks tahap)
                return

            self._max_progress = val
            self.prog_bar.set(val)
            self.lbl_stage.configure(text=f"Proses: {stage_text} ({int(val*100)}%)")
        self.after(0, _update)

    def clear_log(self):
        self.cancel_auto_shutdown()
        self.txt_log.delete("1.0", "end")
        self._max_progress = 0.0
        self.prog_bar.set(0)
        self.lbl_stage.configure(text="Status: Siap")

    def start_auto_shutdown_countdown(self, seconds: int = 60):
        self.shutdown_countdown_sec = seconds
        self.shutdown_banner.pack(fill="x", padx=12, pady=(0, 8), before=self.txt_log)
        self.lbl_shutdown_countdown.configure(
            text=f"⚠️ FITUR TINGGAL TIDUR AKTIF: PC akan mati otomatis dalam {self.shutdown_countdown_sec} detik..."
        )
        trigger_system_shutdown(timeout_seconds=seconds)
        self._tick_shutdown()

    def _tick_shutdown(self):
        if self.shutdown_countdown_sec > 0:
            self.lbl_shutdown_countdown.configure(
                text=f"⚠️ FITUR TINGGAL TIDUR AKTIF: PC akan mati otomatis dalam {self.shutdown_countdown_sec} detik..."
            )
            self.shutdown_countdown_sec -= 1
            self._shutdown_timer_id = self.after(1000, self._tick_shutdown)
        else:
            self.lbl_shutdown_countdown.configure(text="⚠️ Mematikan komputer sekarang...")

    def cancel_auto_shutdown(self):
        if self._shutdown_timer_id:
            try:
                self.after_cancel(self._shutdown_timer_id)
            except Exception:
                pass
            self._shutdown_timer_id = None
        if hasattr(self, "shutdown_banner") and self.shutdown_banner.winfo_ismapped():
            self.shutdown_banner.pack_forget()
            cancel_system_shutdown()
            self.log("[SYSTEM] Auto-shutdown berhasil DIBATALKAN oleh pengguna.")

    # ==========================================
    # DOCKER CONTROLLER ASINKRON
    # ==========================================
    def check_docker_async(self):
        import threading

        def _worker():
            d_info = check_docker_status()
            if not d_info["installed"]:
                self.after(0, lambda: self.docker_status_badge.configure(text="❌ Docker Belum Ada", fg_color="#dc2626"))
                self.log("[PREREQUISITE ERROR] Docker Desktop belum terpasang di komputer ini.")
                return

            self.log("[SYSTEM] Memeriksa status Docker Engine...")
            if d_info["running"]:
                self.docker_ready = True
                self.after(0, lambda: self.docker_status_badge.configure(text="🟢 Docker Siap", fg_color="#059669"))
                self.log("[SYSTEM] Docker Engine aktif & siap.")
                self._check_odm_image_log()
            else:
                self.after(0, lambda: self.docker_status_badge.configure(text="🟡 Menyalakan Docker...", fg_color="#d97706"))
                self.log("[SYSTEM] Docker belum aktif. Menyalakan Docker Desktop di background...")
                started = start_docker_desktop_background()
                if started:
                    for _ in range(15):
                        time.sleep(4)
                        check = check_docker_status()
                        if check["running"]:
                            self.docker_ready = True
                            self.after(0, lambda: self.docker_status_badge.configure(text="🟢 Docker Siap", fg_color="#059669"))
                            self.log("[SYSTEM] Docker Desktop terhubung & siap.")
                            self._check_odm_image_log()
                            return
                self.after(0, lambda: self.docker_status_badge.configure(text="🔴 Docker Mati", fg_color="#dc2626"))
                self.log("[ERROR] Docker Desktop gagal merespon. Silakan periksa Docker.")

        threading.Thread(target=_worker, daemon=True).start()

    def _check_odm_image_log(self):
        if check_odm_image():
            self.log("[SYSTEM] Image 'opendronemap/odm:gpu' sudah siap di PC.")
        else:
            self.log("[WARNING] Image 'opendronemap/odm:gpu' belum terunduh.")

    # ==========================================
    # RUNNER ODM CLI & AUTO-SHUTDOWN
    # ==========================================
    def start_odm_cli(self):
        if not is_docker_installed():
            if messagebox.askyesno("Docker Belum Terpasang", "Docker Desktop belum terpasang di komputer ini.\nApakah Anda ingin membuka link download resmi Docker Desktop sekarang?"):
                webbrowser.open(DOCKER_DOWNLOAD_URL)
            return

        if self.runner.is_running():
            messagebox.showwarning("Sedang Berjalan", "Sebuah proses fotogrametri masih aktif!")
            return

        proj_name = self.combo_projects.get()
        if not proj_name:
            messagebox.showwarning("Peringatan", "Pilih project terlebih dahulu!")
            return

        img_dir = os.path.join(self.workspace_dir, proj_name, "images")
        if not os.path.exists(img_dir) or len(os.listdir(img_dir)) == 0:
            messagebox.showerror("Aset Kosong", f"Tidak ada foto di dalam folder {img_dir}!")
            return

        mode = self.exec_mode_var.get()
        preset_name = self.combo_preset.get()
        q = self.combo_custom_quality.get()

        docker_cmd = build_odm_command(
            workspace_dir=self.workspace_dir,
            proj_name=proj_name,
            mode=mode,
            preset_name=preset_name if mode == "preset" else None,
            custom_quality=q if mode != "preset" else "MEDIUM",
            check_dsm=bool(self.check_dsm.get()),
            check_dtm=bool(self.check_dtm.get()),
            check_kmz=bool(self.check_kmz.get()),
            check_skip3d=bool(self.check_skip3d.get()),
        )

        should_shutdown = bool(self.check_auto_shutdown.get())

        self.btn_run_odm.configure(state="disabled")
        self.btn_stop_odm.configure(state="normal")
        self._max_progress = 0.05
        self.prog_bar.set(0.05)
        self.lbl_stage.configure(text="Status: Memulai Container Docker...")

        self.log(f"\n=======================================================")
        self.log(f"[START] Memulai Processing: {proj_name}")
        self.log(f"[COMMAND] {' '.join(docker_cmd)}")
        self.log("=======================================================\n")

        # Callbacks di-marshal dengan aman ke UI thread via self.after
        def on_line(line_text):
            self.after(0, lambda t=line_text: self.log(t))

        def on_progress(val, stage_name):
            self.after(0, lambda v=val, s=stage_name: self.set_progress(v, s))

        def on_finish(ret):
            self.after(0, lambda r=ret: self._on_odm_finish(r, proj_name, should_shutdown))

        self.runner.start(
            cmd_list=docker_cmd,
            on_line=on_line,
            on_progress=on_progress,
            on_finish=on_finish,
        )

    def _on_odm_finish(self, ret, proj_name, should_shutdown):
        self.btn_run_odm.configure(state="normal")
        self.btn_stop_odm.configure(state="disabled")

        if ret == 0:
            self.set_progress(1.0, "Selesai 100%!", force=True)
            self.log(f"\n[SELESAI] Pemrosesan {proj_name} Berhasil Sempurna!")

            if should_shutdown:
                self.log("\n[SYSTEM] Fitur Tinggal Tidur Aktif! Memulai hitung mundur auto-shutdown 60 detik.")
                self.start_auto_shutdown_countdown(60)
            else:
                messagebox.showinfo("Selesai!", f"Pemrosesan project '{proj_name}' telah rampung!\nFile Orthophoto, DSM, dan KMZ telah siap.")
        else:
            if should_shutdown:
                self.log(f"\n[SYSTEM] Auto-shutdown DIBATALKAN karena proses berakhir dengan error / dibatalkan (exit code: {ret}).")
            self.log(f"\n[SELESAI DENGAN CATATAN] Exit code: {ret}")

    def stop_current_process(self):
        if self.runner.is_running():
            if messagebox.askyesno("Konfirmasi", "Batalkan proses yang sedang berjalan?"):
                self.log("[USER] Menghentikan proses secara paksa...")
                self.cancel_auto_shutdown()
                self.runner.stop(on_log=lambda msg: self.after(0, lambda m=msg: self.log(m)))
                self.btn_run_odm.configure(state="normal")
                self.btn_stop_odm.configure(state="disabled")
                self.set_progress(0.0, "Dibatalkan Pengguna", force=True)

    # ==========================================
    # WEBODM LAUNCHER & STOPPER
    # ==========================================
    def start_webodm(self):
        if not is_docker_installed():
            messagebox.showerror("Error", "Docker Desktop belum terpasang!")
            return

        webodm_dir = find_webodm_path()
        if not webodm_dir or not os.path.exists(webodm_dir):
            messagebox.showinfo(
                "Pilih Folder WebODM",
                "Lokasi WebODM belum ditemukan di komputer Anda.\n"
                "Silakan pilih folder tempat instalasi WebODM (folder yang berisi berkas webodm.sh)."
            )
            chosen = filedialog.askdirectory(title="Pilih Folder WebODM")
            if not chosen:
                self.log("[WEBODM] Batal: Folder WebODM tidak dipilih.")
                return
            webodm_dir = os.path.abspath(chosen)
            cfg = load_config()
            cfg["webodm_path"] = webodm_dir
            save_config(cfg)
            self.log(f"[WEBODM] Jalur WebODM disimpan ke config.json: {webodm_dir}")
            if hasattr(self, "lbl_webodm_desc"):
                self.lbl_webodm_desc.configure(
                    text=f"Aplikasi WebODM di: {webodm_dir}\nTerhubung ke Workspace: {self.workspace_dir}"
                )

        sh_script = os.path.join(webodm_dir, "webodm.sh")
        if not os.path.exists(sh_script):
            self.log(f"[ERROR] webodm.sh tidak ditemukan di {webodm_dir}")
            messagebox.showerror("Error", f"Berkas 'webodm.sh' tidak ditemukan di:\n{webodm_dir}")
            return

        import threading

        def _worker():
            self.log(f"\n[WEBODM] Menyiapkan server WebODM di {webodm_dir} dengan GPU...")
            ret = start_webodm_process(
                webodm_path=webodm_dir,
                workspace_dir=self.workspace_dir,
                on_line=lambda line: self.after(0, lambda l=line: self.log(f"[WebODM] {l}")),
            )
            if ret == 0 or ret is not None:
                self.log("[WEBODM] Server WebODM aktif! Membuka browser...")
                time.sleep(5)
                webbrowser.open("http://localhost:8000")
                self.webodm_running = True

        threading.Thread(target=_worker, daemon=True).start()

    def stop_webodm(self):
        webodm_dir = find_webodm_path()
        if not webodm_dir or not os.path.exists(webodm_dir):
            self.log("[WEBODM ERROR] Jalur WebODM tidak ditemukan.")
            messagebox.showwarning("Peringatan", "Jalur WebODM tidak ditemukan.")
            return

        import threading

        def _worker():
            self.log(f"\n[WEBODM] Menghentikan WebODM di {webodm_dir}...")
            stop_webodm_process(
                webodm_path=webodm_dir,
                on_line=lambda line: self.after(0, lambda l=line: self.log(f"[WebODM] {l}")),
            )

            self.log("[SYSTEM] Membersihkan memori RAM via WSL Shutdown...")
            shutdown_wsl()
            self.log("[SYSTEM] RAM Anda berhasil dibebaskan sepenuhnya!")
            self.after(0, lambda: messagebox.showinfo("RAM Bebas", "WebODM dan WSL telah dimatikan.\nRAM sistem kembali lega sepenuhnya!"))

        threading.Thread(target=_worker, daemon=True).start()


if __name__ == "__main__":
    app = ODMStudioApp()
    app.mainloop()
