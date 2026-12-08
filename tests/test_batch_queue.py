"""
Pengujian unit murni untuk modul batch_queue (zero UI dependencies).
"""

import batch_queue
from batch_queue import (
    BatchQueue,
    STATUS_FAILED,
    STATUS_PENDING,
    STATUS_RUNNING,
    STATUS_SKIPPED,
    STATUS_STOPPED,
    STATUS_SUCCESS,
)
from odm_engine import PRESET_OPTIONS


def test_add_item_and_prevent_active_duplicates():
    q = BatchQueue()
    first = q.add_item("2601-10_BlokA")
    assert first is not None
    assert first.status == STATUS_PENDING
    assert first.preset_name == list(PRESET_OPTIONS.keys())[0]

    # Nama kosong atau duplikat yang masih menunggu ditolak
    assert q.add_item("") is None
    assert q.add_item("   ") is None
    assert q.add_item("2601-10_BlokA") is None
    assert len(q.items) == 1


def test_reorder_and_remove_pending_items():
    q = BatchQueue()
    a = q.add_item("Proyek_A")
    b = q.add_item("Proyek_B")
    c = q.add_item("Proyek_C")
    assert a and b and c

    assert q.move_up(a.item_id) is False
    assert q.move_down(c.item_id) is False

    assert q.move_up(c.item_id) is True
    assert [i.project_name for i in q.items] == ["Proyek_A", "Proyek_C", "Proyek_B"]

    assert q.move_down(a.item_id) is True
    assert [i.project_name for i in q.items] == ["Proyek_C", "Proyek_A", "Proyek_B"]

    assert q.remove_item(a.item_id) is True
    assert [i.project_name for i in q.items] == ["Proyek_C", "Proyek_B"]


def test_sequential_execution_continues_after_failure():
    q = BatchQueue()
    q.add_item("Proyek_1")
    q.add_item("Proyek_2")
    q.add_item("Proyek_3")

    cur = q.start()
    assert cur is not None and cur.project_name == "Proyek_1"
    assert cur.status == STATUS_RUNNING
    assert q.is_active is True
    assert q.current_position() == (1, 3)

    # Tidak boleh hapus item yang sedang berjalan
    assert q.remove_item(cur.item_id) is False

    # Proyek 1 gagal -> antrean tetap lanjut ke Proyek 2
    nxt = q.complete_current(exit_code=1, duration_sec=45, error_message="OOM")
    assert nxt is not None and nxt.project_name == "Proyek_2"
    assert q.items[0].status == STATUS_FAILED
    assert q.items[0].error_message == "OOM"
    assert q.current_position() == (2, 3)

    # Proyek 2 sukses -> lanjut ke Proyek 3
    nxt2 = q.complete_current(exit_code=0, duration_sec=120)
    assert nxt2 is not None and nxt2.project_name == "Proyek_3"
    assert q.items[1].status == STATUS_SUCCESS
    assert q.current_position() == (3, 3)

    # Proyek 3 sukses -> antrean selesai
    end = q.complete_current(exit_code=0, duration_sec=90)
    assert end is None
    assert q.is_active is False
    summary = q.summary()
    assert summary[STATUS_SUCCESS] == 2
    assert summary[STATUS_FAILED] == 1
    assert summary[STATUS_PENDING] == 0


def test_skip_current_moves_to_next():
    q = BatchQueue()
    q.add_item("Proyek_KurangFoto")
    q.add_item("Proyek_Valid")

    cur = q.start()
    assert cur is not None and cur.project_name == "Proyek_KurangFoto"

    nxt = q.skip_current("Hanya 2 foto, minimal 5 foto")
    assert nxt is not None and nxt.project_name == "Proyek_Valid"
    assert q.items[0].status == STATUS_SKIPPED
    assert "minimal 5" in q.items[0].error_message

    assert q.complete_current(exit_code=0, duration_sec=60) is None
    assert q.summary()[STATUS_SKIPPED] == 1
    assert q.summary()[STATUS_SUCCESS] == 1


def test_user_stop_halts_entire_queue_and_blocks_shutdown():
    q = BatchQueue()
    q.add_item("Proyek_1")
    q.add_item("Proyek_2")

    q.start()
    q.request_stop()
    nxt = q.complete_current(exit_code=-9, duration_sec=15, user_stopped=True)
    assert nxt is None
    assert q.is_active is False
    assert q.items[0].status == STATUS_STOPPED
    assert q.items[1].status == STATUS_PENDING
    assert q.should_trigger_shutdown(True) is False


def test_shutdown_guard_only_after_all_done_with_success():
    q = BatchQueue()
    q.add_item("Proyek_1")
    q.add_item("Proyek_2")

    q.start()
    # Masih berjalan -> belum boleh shutdown
    assert q.should_trigger_shutdown(True) is False

    # Item 1 selesai, item 2 masih jalan -> belum boleh shutdown
    q.complete_current(exit_code=0, duration_sec=30)
    assert q.should_trigger_shutdown(True) is False

    # Item 2 selesai -> boleh shutdown bila toggle aktif
    q.complete_current(exit_code=0, duration_sec=30)
    assert q.should_trigger_shutdown(False) is False
    assert q.should_trigger_shutdown(True) is True


def test_shutdown_guard_false_if_all_failed():
    q = BatchQueue()
    q.add_item("Proyek_Gagal")
    q.start()
    q.complete_current(exit_code=1, duration_sec=10)
    assert q.should_trigger_shutdown(True) is False


def test_readd_finished_project_and_clear_operations():
    q = BatchQueue()
    q.add_item("Proyek_Ulang")
    q.start()
    q.complete_current(exit_code=1, duration_sec=10)

    # Setelah selesai/gagal, proyek yang sama boleh ditambahkan lagi
    retry = q.add_item("Proyek_Ulang", mode="custom", custom_quality="HIGH", check_skip3d=False)
    assert retry is not None
    assert retry.skip_3d() is False
    assert "Kustom HIGH" in retry.config_summary()

    removed_finished = q.clear_finished()
    assert removed_finished == 1
    assert len(q.items) == 1
    assert q.items[0].status == STATUS_PENDING

    removed_all = q.clear_all()
    assert removed_all == 1
    assert len(q.items) == 0
    assert q.status_text() == "Antrean kosong"
