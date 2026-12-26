"""
Modul konfigurasi dan lingkungan sistem untuk ODM Studio Pro.
Tidak bergantung pada library GUI apa pun (zero GUI dependencies).
"""

import os
import sys
import json
import shutil
import subprocess
import tempfile

# Flag Windows untuk 100% senyap tanpa jendela konsol hitam (CREATE_NO_WINDOW)
CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
DOCKER_DOWNLOAD_URL = "https://www.docker.com/products/docker-desktop/"
ODM_WEBSITE_URL = "https://www.opendronemap.org"
ODM_COLAB_STUDIO_URL = "https://akutwibowo.com/project/odm-colab-studio"
DOCKER_EXE = r"C:\Program Files\Docker\Docker\Docker Desktop.exe"
REPORT_RELAY_URL = "https://formspree.io/f/xrpkbala"


def find_webodm_path(config_dict: dict = None) -> str | None:
    """
    Mencari jalur instalasi WebODM dengan urutan prioritas:
    1. config.json (kunci 'webodm_path')
    2. %USERPROFILE%\\WebODM
    3. %LOCALAPPDATA%\\WebODM
    4. D:\\WebODM
    5. C:\\WebODM
    Mengembalikan path string absolut jika ditemukan, atau None jika tidak ada.
    """
    if config_dict is None:
        config_dict = load_config()

    configured = config_dict.get("webodm_path")
    if configured and os.path.exists(configured):
        return os.path.abspath(configured)

    candidates = []
    user_prof = os.environ.get("USERPROFILE")
    if user_prof:
        candidates.append(os.path.join(user_prof, "WebODM"))

    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        candidates.append(os.path.join(local_app, "WebODM"))

    candidates.extend([r"D:\WebODM", r"C:\WebODM"])

    for cand in candidates:
        if cand and os.path.exists(cand):
            return os.path.abspath(cand)

    return None


def get_silent_kwargs() -> dict:
    """Mengembalikan argumen subprocess agar 100% senyap di Windows."""
    kwargs = {}
    if sys.platform == "win32":
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = subprocess.SW_HIDE
        kwargs["startupinfo"] = startupinfo
        kwargs["creationflags"] = CREATE_NO_WINDOW
    return kwargs


def get_app_dir() -> str:
    """Mendapatkan direktori tempat executable / script berada (portable)."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def _is_dir_writable(path: str) -> bool:
    """Uji tulis sungguhan: os.access tidak andal untuk ACL folder Windows (mis. Program Files)."""
    try:
        with tempfile.TemporaryFile(dir=path):
            pass
        return True
    except OSError:
        return False


def resolve_config_file() -> str:
    """
    Lokasi config.json:
    1. Di samping aplikasi (mode portabel) bila berkasnya sudah ada atau foldernya bisa ditulis.
    2. Bila tidak, %APPDATA%\\ODM Studio\\config.json agar pengaturan tetap tersimpan.
    """
    app_dir = get_app_dir()
    portable_file = os.path.join(app_dir, "config.json")
    if os.path.exists(portable_file) or _is_dir_writable(app_dir):
        return portable_file
    appdata = os.environ.get("APPDATA")
    if appdata:
        return os.path.join(appdata, "ODM Studio", "config.json")
    return portable_file


CONFIG_FILE = resolve_config_file()


def load_config() -> dict:
    """Membaca preferensi dari config.json jika ada."""
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def save_config(data: dict) -> bool:
    """Menyimpan preferensi ke config.json. Mengembalikan False bila gagal ditulis."""
    try:
        os.makedirs(os.path.dirname(CONFIG_FILE) or ".", exist_ok=True)
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4)
        return True
    except OSError as e:
        print(f"Gagal menyimpan config ke {CONFIG_FILE}: {e}", file=sys.stderr)
        return False


def get_disk_free_gb(path: str) -> float:
    """Menghitung sisa ruang disk dalam satuan Gigabyte."""
    try:
        drive = os.path.splitdrive(os.path.abspath(path))[0] or path
        total, used, free = shutil.disk_usage(drive)
        return free / (1024**3)
    except Exception:
        return 0.0


def get_default_workspace() -> str:
    """Mendapatkan jalur default folder workspace data proyek (prioritas D:\\Project_ODM)."""
    if os.path.exists("D:\\"):
        return r"D:\Project_ODM"
    return os.path.join(os.environ.get("USERPROFILE", "C:"), "Project_ODM")


def get_system_theme() -> str:
    """
    Mendeteksi tema Windows (dark / light).
    Fallback ke 'dark' jika deteksi gagal.
    """
    if sys.platform == "win32":
        try:
            import winreg
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
            )
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            winreg.CloseKey(key)
            return "light" if value == 1 else "dark"
        except Exception:
            pass
    try:
        import darkdetect
        theme = darkdetect.theme()
        if theme:
            return theme.lower()
    except Exception:
        pass
    return "dark"


def get_theme(config_dict: dict = None) -> str:
    """
    Mendapatkan tema aktif dari konfigurasi.
    Jika belum ada kunci 'theme', default ke tema sistem Windows.
    Mengembalikan 'dark' atau 'light'.
    """
    if config_dict is None:
        config_dict = load_config()
    theme = config_dict.get("theme")
    if theme in ("dark", "light"):
        return theme
    return get_system_theme()


def set_theme(theme: str) -> None:
    """Menyimpan preferensi tema ('dark' / 'light') ke config.json."""
    if theme not in ("dark", "light"):
        raise ValueError(f"Tema tidak valid: {theme}. Gunakan 'dark' atau 'light'.")
    cfg = load_config()
    cfg["theme"] = theme
    save_config(cfg)



def get_force_cpu(config_dict: dict = None) -> bool:
    """True bila pengguna memilih 'Paksa CPU' (image CPU tanpa --gpus walau ada NVIDIA)."""
    if config_dict is None:
        config_dict = load_config()
    return config_dict.get("processing_mode") == "cpu"


def set_force_cpu(force_cpu: bool) -> bool:
    """Menyimpan pilihan mode pemrosesan ('auto' / 'cpu') ke config.json."""
    cfg = load_config()
    cfg["processing_mode"] = "cpu" if force_cpu else "auto"
    return save_config(cfg)


def get_report_relay_url(config_dict: dict = None) -> str:
    """Mengambil URL endpoint relay HTTPS untuk pengiriman laporan bug/benchmark."""
    env_url = os.environ.get("ODM_REPORT_RELAY_URL", "").strip()
    if env_url:
        return env_url
    if config_dict is None:
        config_dict = load_config()
    cfg_url = str(config_dict.get("report_relay_url") or "").strip()
    return cfg_url or REPORT_RELAY_URL
