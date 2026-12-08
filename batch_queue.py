"""
Modul manajemen antrean pemrosesan multi-proyek (Batch Queue Processing).
Logika murni tanpa dependensi UI.
"""

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from odm_engine import PRESET_OPTIONS

STATUS_PENDING = "pending"
STATUS_RUNNING = "running"
STATUS_SUCCESS = "success"
STATUS_FAILED = "failed"
STATUS_STOPPED = "stopped"
STATUS_SKIPPED = "skipped"

FINISHED_STATUSES = {STATUS_SUCCESS, STATUS_FAILED, STATUS_STOPPED, STATUS_SKIPPED}

STATUS_LABELS: Dict[str, str] = {
    STATUS_PENDING: "Menunggu",
    STATUS_RUNNING: "Berjalan",
    STATUS_SUCCESS: "Selesai",
    STATUS_FAILED: "Gagal",
    STATUS_STOPPED: "Dihentikan",
    STATUS_SKIPPED: "Dilewati",
}


@dataclass
class QueueItem:
    """Satu entri proyek beserta konfigurasi ODM di dalam antrean batch."""

    item_id: str
    project_name: str
    mode: str = "preset"
    preset_name: Optional[str] = None
    custom_quality: str = "MEDIUM"
    check_dsm: bool = True
    check_dtm: bool = True
    check_kmz: bool = True
    check_skip3d: bool = True
    status: str = STATUS_PENDING
    duration_sec: int = 0
    error_message: str = ""

    def config_summary(self) -> str:
        """Ringkasan singkat preset atau konfigurasi kustom untuk baris antrean."""
        if self.mode == "preset":
            name = self.preset_name or next(iter(PRESET_OPTIONS.keys()), "Preset")
            return name.split(" (", 1)[0].strip()

        parts = [f"Kustom {self.custom_quality}"]
        flags = []
        if self.check_dsm:
            flags.append("DSM")
        if self.check_dtm:
            flags.append("DTM")
        if self.check_kmz:
            flags.append("KMZ")
        if self.check_skip3d:
            flags.append("Skip 3D")
        if flags:
            parts.append(", ".join(flags))
        return " · ".join(parts)

    def skip_3d(self) -> bool:
        """Menentukan apakah model 3D dilewati untuk estimasi ETA."""
        if self.mode == "preset":
            preset_key = self.preset_name or next(iter(PRESET_OPTIONS.keys()), "")
            return "--skip-3dmodel" in PRESET_OPTIONS.get(preset_key, "")
        return bool(self.check_skip3d)


class BatchQueue:
    """Orkestrator antrean pemrosesan ODM secara berurutan (sequential)."""

    def __init__(self) -> None:
        self.items: List[QueueItem] = []
        self.is_active: bool = False
        self.stop_requested: bool = False
        self._seq: int = 0
        self._current_id: Optional[str] = None
        self._run_total: int = 0
        self._run_done: int = 0

    def has_active_project(self, project_name: str) -> bool:
        """Cek apakah proyek sudah ada di antrean dengan status menunggu atau berjalan."""
        return any(
            item.project_name == project_name
            and item.status in (STATUS_PENDING, STATUS_RUNNING)
            for item in self.items
        )

    def add_item(
        self,
        project_name: str,
        mode: str = "preset",
        preset_name: Optional[str] = None,
        custom_quality: str = "MEDIUM",
        check_dsm: bool = True,
        check_dtm: bool = True,
        check_kmz: bool = True,
        check_skip3d: bool = True,
    ) -> Optional[QueueItem]:
        """Menambahkan proyek ke antrean. Mengembalikan None bila nama kosong atau sudah menunggu/berjalan."""
        clean_name = (project_name or "").strip()
        if not clean_name or self.has_active_project(clean_name):
            return None

        self._seq += 1
        resolved_preset = preset_name
        if mode == "preset" and not resolved_preset:
            resolved_preset = next(iter(PRESET_OPTIONS.keys()), None)

        item = QueueItem(
            item_id=f"q-{self._seq}",
            project_name=clean_name,
            mode=mode,
            preset_name=resolved_preset,
            custom_quality=custom_quality,
            check_dsm=check_dsm,
            check_dtm=check_dtm,
            check_kmz=check_kmz,
            check_skip3d=check_skip3d,
        )
        self.items.append(item)
        if self.is_active:
            self._run_total += 1
        return item

    def _find_index(self, item_id: str) -> int:
        for idx, item in enumerate(self.items):
            if item.item_id == item_id:
                return idx
        return -1

    def remove_item(self, item_id: str) -> bool:
        """Menghapus item dari antrean (tidak bisa menghapus item yang sedang berjalan)."""
        idx = self._find_index(item_id)
        if idx < 0 or self.items[idx].status == STATUS_RUNNING:
            return False
        was_pending = self.items[idx].status == STATUS_PENDING
        self.items.pop(idx)
        if self.is_active and was_pending and self._run_total > 0:
            self._run_total -= 1
        return True

    def move_up(self, item_id: str) -> bool:
        """Menggeser item berstatus menunggu satu posisi ke atas di antara sesama item menunggu."""
        idx = self._find_index(item_id)
        if idx <= 0 or self.items[idx].status != STATUS_PENDING:
            return False
        if self.items[idx - 1].status != STATUS_PENDING:
            return False
        self.items[idx - 1], self.items[idx] = self.items[idx], self.items[idx - 1]
        return True

    def move_down(self, item_id: str) -> bool:
        """Menggeser item berstatus menunggu satu posisi ke bawah di antara sesama item menunggu."""
        idx = self._find_index(item_id)
        if idx < 0 or idx >= len(self.items) - 1:
            return False
        if self.items[idx].status != STATUS_PENDING:
            return False
        if self.items[idx + 1].status != STATUS_PENDING:
            return False
        self.items[idx], self.items[idx + 1] = self.items[idx + 1], self.items[idx]
        return True

    def clear_finished(self) -> int:
        """Menghapus seluruh item yang sudah selesai/gagal/dihentikan/dilewati."""
        before = len(self.items)
        self.items = [i for i in self.items if i.status not in FINISHED_STATUSES]
        return before - len(self.items)

    def clear_all(self) -> int:
        """Menghapus semua item kecuali yang sedang berjalan."""
        before = len(self.items)
        self.items = [i for i in self.items if i.status == STATUS_RUNNING]
        removed = before - len(self.items)
        if not self.items:
            self.is_active = False
            self.stop_requested = False
            self._current_id = None
            self._run_total = 0
            self._run_done = 0
        elif self.is_active:
            self._run_total = self._run_done + 1
        return removed

    def pending_items(self) -> List[QueueItem]:
        return [i for i in self.items if i.status == STATUS_PENDING]

    def has_pending(self) -> bool:
        return any(i.status == STATUS_PENDING for i in self.items)

    def current_item(self) -> Optional[QueueItem]:
        if self._current_id is None:
            return None
        for item in self.items:
            if item.item_id == self._current_id:
                return item
        return None

    def current_position(self) -> Tuple[int, int]:
        """Mengembalikan (posisi_aktif_1_based, total_item_dalam_sesi_batch)."""
        if self._run_total <= 0:
            return (0, 0)
        pos = min(self._run_done + (1 if self._current_id else 0), self._run_total)
        return (pos, self._run_total)

    def _activate_next_pending(self) -> Optional[QueueItem]:
        for item in self.items:
            if item.status == STATUS_PENDING:
                item.status = STATUS_RUNNING
                self._current_id = item.item_id
                return item
        self._current_id = None
        self.is_active = False
        return None

    def start(self) -> Optional[QueueItem]:
        """Memulai sesi antrean batch dari item menunggu pertama."""
        if self.is_active:
            return None
        pending = self.pending_items()
        if not pending:
            return None
        self.is_active = True
        self.stop_requested = False
        self._run_total = len(pending)
        self._run_done = 0
        return self._activate_next_pending()

    def request_stop(self) -> None:
        """Menandai bahwa pengguna meminta penghentian seluruh antrean."""
        self.stop_requested = True

    def complete_current(
        self,
        exit_code: int,
        duration_sec: int = 0,
        user_stopped: bool = False,
        error_message: str = "",
    ) -> Optional[QueueItem]:
        """
        Menyelesaikan item yang sedang berjalan lalu mengembalikan item berikutnya.
        Jika proyek gagal (exit_code != 0) dan bukan dihentikan pengguna, antrean tetap
        melanjutkan ke proyek berikutnya.
        """
        cur = self.current_item()
        if cur is None:
            self.is_active = False
            return None

        cur.duration_sec = max(0, int(duration_sec))
        if user_stopped or self.stop_requested:
            cur.status = STATUS_STOPPED
            cur.error_message = error_message or "Dihentikan oleh pengguna."
            self.stop_requested = True
            self._current_id = None
            self.is_active = False
            return None

        self._run_done += 1
        if exit_code == 0:
            cur.status = STATUS_SUCCESS
            cur.error_message = ""
        else:
            cur.status = STATUS_FAILED
            cur.error_message = error_message or f"Exit code {exit_code}"

        return self._activate_next_pending()

    def skip_current(self, reason: str) -> Optional[QueueItem]:
        """Melewati item aktif (mis. validasi foto gagal) lalu lanjut ke item berikutnya."""
        cur = self.current_item()
        if cur is None:
            self.is_active = False
            return None

        cur.status = STATUS_SKIPPED
        cur.error_message = reason
        self._run_done += 1
        if self.stop_requested:
            self._current_id = None
            self.is_active = False
            return None
        return self._activate_next_pending()

    def summary(self) -> Dict[str, int]:
        counts = {
            "total": len(self.items),
            STATUS_PENDING: 0,
            STATUS_RUNNING: 0,
            STATUS_SUCCESS: 0,
            STATUS_FAILED: 0,
            STATUS_STOPPED: 0,
            STATUS_SKIPPED: 0,
        }
        for item in self.items:
            if item.status in counts:
                counts[item.status] += 1
        return counts

    def should_trigger_shutdown(self, shutdown_enabled: bool) -> bool:
        """Auto-shutdown hanya aktif setelah seluruh antrean tuntas tanpa stop manual dan minimal 1 sukses."""
        if not shutdown_enabled or self.is_active or self.stop_requested:
            return False
        s = self.summary()
        if s[STATUS_PENDING] > 0 or s[STATUS_RUNNING] > 0:
            return False
        return s[STATUS_SUCCESS] > 0

    def status_text(self) -> str:
        """Teks ringkasan singkat untuk header kartu antrean."""
        s = self.summary()
        if s["total"] == 0:
            return "Antrean kosong"
        parts = [f"{s['total']} proyek"]
        if s[STATUS_RUNNING]:
            parts.append(f"{s[STATUS_RUNNING]} berjalan")
        if s[STATUS_PENDING]:
            parts.append(f"{s[STATUS_PENDING]} menunggu")
        if s[STATUS_SUCCESS]:
            parts.append(f"{s[STATUS_SUCCESS]} selesai")
        if s[STATUS_FAILED]:
            parts.append(f"{s[STATUS_FAILED]} gagal")
        if s[STATUS_SKIPPED]:
            parts.append(f"{s[STATUS_SKIPPED]} dilewati")
        if s[STATUS_STOPPED]:
            parts.append(f"{s[STATUS_STOPPED]} dihentikan")
        return " · ".join(parts)
