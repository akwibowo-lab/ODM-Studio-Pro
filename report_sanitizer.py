"""
Modul sanitasi log/benchmark anonim dan pengirim laporan HTTPS untuk ODM Studio Pro.
Logika murni tanpa dependensi GUI (zero GUI dependencies).
"""

from datetime import datetime, timezone
import getpass
import json
import os
import platform
import re
import socket
from typing import Any, Dict, Iterable, List, Optional, Sequence
import urllib.error
import urllib.request

import config
from system_monitor import get_gpu_stats, get_ram_stats
from version import APP_NAME, __version__

VALID_REPORT_TYPES = ("bug", "benchmark")
DEFAULT_MAX_LOG_LINES = 150
MAX_LINE_LENGTH = 500
MAX_NOTE_LENGTH = 1000

# Segmen folder Windows boleh berisi spasi ("Akut Wibowo\\", "Drone Data\\") hanya bila diakhiri
# backslash; segmen yang diakhiri "/" tidak boleh berspasi agar teks biasa seperti tanggal
# "12/08/2026" setelah path tidak ikut tertelan. Segmen terakhir berhenti di spasi.
_WIN_DIR_SEGMENTS = r"(?:[^\\/:*?\"<>|\r\n]+\\|[^\s\\/:*?\"<>|]+/)*"
_WIN_LAST_SEGMENT = r"[^\s\\/:*?\"<>|';,)\]]*"
_RE_WIN_USER_DIR = re.compile(
    r"(?i)[A-Za-z]:[\\/]Users[\\/]" + _WIN_DIR_SEGMENTS + _WIN_LAST_SEGMENT
)
_RE_WIN_PATH = re.compile(r"[A-Za-z]:[\\/]" + _WIN_DIR_SEGMENTS + _WIN_LAST_SEGMENT)
_RE_POSIX_USER_DIR = re.compile(r"/(?:Users|home)/[^/\s\"';,)\]]+(?:/[^\s\"';,)\]]*)*")
_RE_POSIX_MNT_PATH = re.compile(r"/(?:mnt|media|datasets)/[^\s\"';,)\]]+")
_RE_PRIVATE_IP = re.compile(
    r"\b(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}"
    r"|192\.168\.\d{1,3}\.\d{1,3}"
    r"|172\.(?:1[6-9]|2\d|3[0-1])\.\d{1,3}\.\d{1,3})\b"
)
_RE_EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")


def _collect_identity_tokens(extra_tokens: Iterable[str] = ()) -> List[str]:
    """Mengumpulkan token identitas lokal (username, hostname, path workspace) untuk disamarkan."""
    candidates: List[str] = []
    for env_key in ("USERNAME", "USER", "LOGNAME", "COMPUTERNAME", "HOSTNAME"):
        val = os.environ.get(env_key, "").strip()
        if val:
            candidates.append(val)

    for fn in (getpass.getuser, socket.gethostname):
        try:
            val = fn().strip()
            if val:
                candidates.append(val)
        except Exception:
            pass

    for tok in extra_tokens:
        if tok and str(tok).strip():
            candidates.append(str(tok).strip())

    # Urutkan terpanjang dulu agar substring pendek tidak memotong token panjang
    unique = {c for c in candidates if len(c) >= 2}
    return sorted(unique, key=len, reverse=True)


def sanitize_text(
    text: str,
    project_names: Iterable[str] = (),
    extra_tokens: Iterable[str] = (),
) -> str:
    """
    Menyamarkan informasi sensitif dari teks log atau catatan:
    nama proyek, path lokal Windows/POSIX, username OS, hostname, IP lokal, dan email.
    """
    if not text:
        return ""

    result = str(text)

    # 1. Samarkan token tambahan yang berupa path (mis. folder workspace) secara utuh dulu,
    #    sebelum regex path memotongnya di spasi.
    identity_tokens = _collect_identity_tokens(extra_tokens)
    for token in identity_tokens:
        if "\\" in token or "/" in token:
            result = re.sub(re.escape(token), "<LOCAL_PATH>", result, flags=re.IGNORECASE)

    # 2. Samarkan nama proyek sebelum regex path memotongnya
    clean_projects = sorted(
        {str(p).strip() for p in project_names if p and len(str(p).strip()) >= 2},
        key=len,
        reverse=True,
    )
    for proj in clean_projects:
        result = re.sub(re.escape(proj), "<PROJECT>", result, flags=re.IGNORECASE)

    # 3. Samarkan email dan IP lokal sebelum token identitas, agar domain email tidak tertinggal
    result = _RE_EMAIL.sub("<EMAIL>", result)
    result = _RE_PRIVATE_IP.sub("<LOCAL_IP>", result)

    # 4. Samarkan path lokal Windows dan POSIX
    result = _RE_WIN_USER_DIR.sub("<USER_DIR>", result)
    result = _RE_WIN_PATH.sub("<LOCAL_PATH>", result)
    result = _RE_POSIX_USER_DIR.sub("<USER_DIR>", result)
    result = _RE_POSIX_MNT_PATH.sub("<LOCAL_PATH>", result)

    # 5. Samarkan token identitas lain (username, hostname)
    for token in identity_tokens:
        pattern = re.escape(token)
        # Token alfanumerik pendek dibatasi word-boundary agar tidak merusak kata teknis umum
        if token.isalnum() and len(token) < 6:
            pattern = rf"\b{pattern}\b"
        result = re.sub(pattern, "<REDACTED>", result, flags=re.IGNORECASE)

    return result


def extract_log_tail(
    log_lines: Sequence[str],
    project_names: Iterable[str] = (),
    extra_tokens: Iterable[str] = (),
    max_lines: int = DEFAULT_MAX_LOG_LINES,
) -> List[str]:
    """Mengambil ekor log (plus baris error awal bila ada) dalam bentuk tersanitasi."""
    if not log_lines or max_lines <= 0:
        return []

    lines = [str(line).rstrip("\r\n") for line in log_lines if str(line).strip()]
    if not lines:
        return []

    if len(lines) > max_lines:
        head_part = lines[:-max_lines]
        tail_part = lines[-max_lines:]
        early_errors = [
            ln for ln in head_part
            if any(marker in ln.lower() for marker in ("[error]", "error:", "traceback", "exception"))
        ][:20]
        selected = early_errors + (["... <TRUNCATED> ..."] if early_errors else []) + tail_part
    else:
        selected = lines

    sanitized: List[str] = []
    for line in selected:
        clean = sanitize_text(line, project_names=project_names, extra_tokens=extra_tokens)
        if len(clean) > MAX_LINE_LENGTH:
            clean = clean[:MAX_LINE_LENGTH] + " ...<TRUNCATED>"
        sanitized.append(clean)
    return sanitized


def collect_system_summary(
    system_stats: Optional[Dict[str, Any]] = None,
    gpu_available: Optional[bool] = None,
    force_cpu: bool = False,
) -> Dict[str, Any]:
    """Mengumpulkan ringkasan spesifikasi perangkat keras dan OS secara anonim."""
    ram_info = (system_stats or {}).get("ram") if system_stats else None
    if not isinstance(ram_info, dict):
        ram_info = get_ram_stats()

    gpu_info = (system_stats or {}).get("gpu") if system_stats else None
    if not isinstance(gpu_info, dict):
        gpu_info = get_gpu_stats() if gpu_available is not False else {"available": False}

    ram_total_mb = int(ram_info.get("ram_total_mb") or 0)
    vram_total_mb = int(gpu_info.get("vram_total_mb") or 0)
    has_gpu = bool(gpu_info.get("available")) if gpu_available is None else bool(gpu_available)

    return {
        "os": platform.system(),
        "os_release": platform.release(),
        "arch": platform.machine(),
        "python_version": platform.python_version(),
        "cpu_count": os.cpu_count() or 0,
        "ram_total_gb": round(ram_total_mb / 1024.0, 1) if ram_total_mb > 0 else 0.0,
        "gpu_available": has_gpu,
        "vram_total_gb": round(vram_total_mb / 1024.0, 1) if vram_total_mb > 0 else 0.0,
        "processing_mode": "cpu" if force_cpu else "auto",
    }


def build_report_payload(
    report_type: str = "bug",
    log_lines: Sequence[str] = (),
    benchmark_data: Optional[Dict[str, Any]] = None,
    user_note: str = "",
    project_names: Iterable[str] = (),
    extra_tokens: Iterable[str] = (),
    system_summary: Optional[Dict[str, Any]] = None,
    force_cpu: bool = False,
    max_log_lines: int = DEFAULT_MAX_LOG_LINES,
) -> Dict[str, Any]:
    """Menyusun payload JSON laporan bug / benchmark yang telah disanitasi."""
    if report_type not in VALID_REPORT_TYPES:
        raise ValueError(f"Jenis laporan tidak valid: {report_type}")

    bench = benchmark_data or {}
    clean_note = sanitize_text(
        user_note.strip(),
        project_names=project_names,
        extra_tokens=extra_tokens,
    )[:MAX_NOTE_LENGTH]

    last_stage = sanitize_text(
        str(bench.get("last_stage") or ""),
        project_names=project_names,
        extra_tokens=extra_tokens,
    )

    duration_val = bench.get("duration_sec")
    photo_val = bench.get("photo_count")
    exit_val = bench.get("exit_code")

    payload: Dict[str, Any] = {
        "schema_version": "1.0",
        "report_type": report_type,
        "app_name": APP_NAME,
        "app_version": __version__,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "system": system_summary or collect_system_summary(force_cpu=force_cpu),
        "benchmark": {
            "preset": str(bench.get("preset") or ""),
            "photo_count": int(photo_val) if photo_val is not None else 0,
            "duration_sec": round(float(duration_val), 1) if duration_val is not None else None,
            "exit_code": int(exit_val) if exit_val is not None else None,
            "last_stage": last_stage,
        },
        "user_note": clean_note,
        "log_tail": extract_log_tail(
            log_lines,
            project_names=project_names,
            extra_tokens=extra_tokens,
            max_lines=max_log_lines,
        ),
    }
    return payload


def send_report(
    payload: Dict[str, Any],
    endpoint_url: Optional[str] = None,
    timeout: float = 15.0,
) -> Dict[str, Any]:
    """
    Mengirim payload laporan JSON via HTTPS POST ke endpoint relay email.
    Mengembalikan dict hasil {'ok': True, 'status_code': int, 'response': str}.
    """
    url = (endpoint_url or config.get_report_relay_url()).strip()
    if not url.lower().startswith("https://"):
        raise ValueError("Endpoint relay laporan wajib menggunakan protokol HTTPS.")
    if ".example.invalid" in url.lower():
        raise ValueError(
            "Endpoint relay email belum dikonfigurasi. "
            "Atur 'report_relay_url' di config.json atau variabel ODM_REPORT_RELAY_URL."
        )

    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": f"ODM-Studio-Pro/{__version__}",
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = getattr(resp, "status", 200)
            resp_text = resp.read().decode("utf-8", errors="replace").strip()
            if 200 <= status < 300:
                return {"ok": True, "status_code": status, "response": resp_text}
            raise RuntimeError(f"Server relay mengembalikan status HTTP {status}.")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"Gagal mengirim laporan (HTTP {exc.code}): {detail or exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Gagal terhubung ke endpoint relay: {exc.reason}") from exc
