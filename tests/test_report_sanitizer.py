"""Unit test untuk modul report_sanitizer.py (zero GUI, mock network)."""

import io
import json
import os
import sys
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
import report_sanitizer


def test_sanitize_text_redacts_windows_paths_username_and_project(monkeypatch):
    monkeypatch.setenv("USERNAME", "surveyor01")
    monkeypatch.setattr(report_sanitizer.getpass, "getuser", lambda: "surveyor01")
    monkeypatch.setattr(report_sanitizer.socket, "gethostname", lambda: "WORKSTATION-01")

    raw = (
        r"User surveyor01 on WORKSTATION-01 opened C:\Users\surveyor01\Documents\notes.txt "
        r"and D:\Project_ODM\2612-07_DesaSukamaju\images\DJI_001.jpg from 192.168.1.25 "
        "contact surveyor@example.com"
    )
    cleaned = report_sanitizer.sanitize_text(
        raw,
        project_names=["2612-07_DesaSukamaju"],
        extra_tokens=[r"D:\Project_ODM"],
    )

    assert "surveyor01" not in cleaned
    assert "WORKSTATION-01" not in cleaned
    assert "2612-07_DesaSukamaju" not in cleaned
    assert r"C:\Users" not in cleaned
    assert r"D:\Project_ODM" not in cleaned
    assert "192.168.1.25" not in cleaned
    assert "surveyor@example.com" not in cleaned
    assert "<USER_DIR>" in cleaned
    assert "<LOCAL_PATH>" in cleaned
    assert "<LOCAL_IP>" in cleaned
    assert "<EMAIL>" in cleaned


def test_sanitize_text_redacts_posix_paths():
    raw = "Mounting /home/budi/drone_work/proj_a to /mnt/nas_survey/output"
    cleaned = report_sanitizer.sanitize_text(raw, project_names=["proj_a"])

    assert "/home/budi" not in cleaned
    assert "/mnt/nas_survey" not in cleaned
    assert "proj_a" not in cleaned
    assert "<USER_DIR>" in cleaned
    assert "<LOCAL_PATH>" in cleaned


def test_extract_log_tail_keeps_early_errors_and_tail():
    lines = [f"[INFO] step {i}" for i in range(200)]
    lines[5] = r"[ERROR] Failed reading C:\Users\tester\proj\img.jpg"

    tail = report_sanitizer.extract_log_tail(lines, max_lines=50)

    assert any("[ERROR]" in ln for ln in tail)
    assert any("<USER_DIR>" in ln for ln in tail)
    assert "... <TRUNCATED> ..." in tail
    assert "[INFO] step 199" in tail


def test_build_report_payload_structure_and_sanitization(monkeypatch):
    monkeypatch.setenv("USERNAME", "operator_drone")
    fake_sys = {
        "os": "Windows",
        "os_release": "11",
        "arch": "AMD64",
        "python_version": "3.13.0",
        "cpu_count": 16,
        "ram_total_gb": 32.0,
        "gpu_available": True,
        "vram_total_gb": 8.0,
        "processing_mode": "auto",
    }

    payload = report_sanitizer.build_report_payload(
        report_type="benchmark",
        log_lines=[r"[INFO] Running 2612-08_KebunSawit at D:\Project_ODM\2612-08_KebunSawit"],
        benchmark_data={
            "preset": "Balanced",
            "photo_count": 120,
            "duration_sec": 642.45,
            "exit_code": 0,
            "last_stage": "Ortho",
        },
        user_note="Berjalan lancar untuk operator_drone pada proyek 2612-08_KebunSawit",
        project_names=["2612-08_KebunSawit"],
        extra_tokens=[r"D:\Project_ODM"],
        system_summary=fake_sys,
    )

    assert payload["schema_version"] == "1.0"
    assert payload["report_type"] == "benchmark"
    assert payload["system"]["ram_total_gb"] == 32.0
    assert payload["benchmark"]["photo_count"] == 120
    assert payload["benchmark"]["duration_sec"] == 642.5
    assert "operator_drone" not in payload["user_note"]
    assert "2612-08_KebunSawit" not in payload["user_note"]
    assert all("2612-08_KebunSawit" not in ln for ln in payload["log_tail"])


def test_build_report_payload_rejects_invalid_type():
    with pytest.raises(ValueError):
        report_sanitizer.build_report_payload(report_type="unknown")


def test_send_report_validates_https_and_placeholder():
    with pytest.raises(ValueError, match="HTTPS"):
        report_sanitizer.send_report({"a": 1}, endpoint_url="http://relay.example.com/report")

    with pytest.raises(ValueError, match="belum dikonfigurasi"):
        report_sanitizer.send_report(
            {"a": 1},
            endpoint_url="https://relay.example.invalid/odm-studio/report",
        )

    assert config.REPORT_RELAY_URL.startswith("https://")
    assert ".example.invalid" not in config.REPORT_RELAY_URL


def test_send_report_posts_json_via_https():
    fake_resp = MagicMock()
    fake_resp.status = 200
    fake_resp.read.return_value = b'{"received": true}'
    fake_resp.__enter__.return_value = fake_resp
    fake_resp.__exit__.return_value = False

    captured = {}

    def _fake_urlopen(req, timeout=15.0):
        captured["url"] = req.full_url
        captured["method"] = req.get_method()
        captured["body"] = json.loads(req.data.decode("utf-8"))
        captured["headers"] = dict(req.header_items())
        return fake_resp

    with patch("report_sanitizer.urllib.request.urlopen", side_effect=_fake_urlopen):
        res = report_sanitizer.send_report(
            {"report_type": "bug", "user_note": "tes"},
            endpoint_url="https://relay.example.com/v1/report",
        )

    assert res["ok"] is True
    assert res["status_code"] == 200
    assert captured["url"] == "https://relay.example.com/v1/report"
    assert captured["method"] == "POST"
    assert captured["body"]["report_type"] == "bug"


def test_sanitize_text_redacts_windows_paths_with_spaces(monkeypatch):
    """Folder dengan spasi (nama pengguna, data drone) tidak boleh bocor sebagian."""
    monkeypatch.setenv("USERNAME", "akutw")
    raw = (
        r"Membuka C:\Users\Akut Wibowo\Documents\ODM\images "
        r"lalu D:\Drone Data\Sawah Utara\images\DJI_0001.JPG selesai"
    )
    clean = report_sanitizer.sanitize_text(raw)
    assert "Wibowo" not in clean
    assert "Drone Data" not in clean
    assert "Sawah Utara" not in clean
    assert "DJI_0001" not in clean
    assert clean.startswith("Membuka <USER_DIR> lalu <LOCAL_PATH> selesai")


def test_sanitize_text_redacts_workspace_token_before_path_regex():
    raw = r"docker run -v D:\ODM Workspace\proyek1:/datasets/code"
    clean = report_sanitizer.sanitize_text(
        raw, project_names=["proyek1"], extra_tokens=[r"D:\ODM Workspace"]
    )
    assert "Workspace" not in clean
    assert "proyek1" not in clean


def test_sanitize_text_redacts_email_fully_even_if_it_contains_username(monkeypatch):
    monkeypatch.setenv("USERNAME", "akutw")
    clean = report_sanitizer.sanitize_text("kontak akutw@gmail.com")
    assert clean == "kontak <EMAIL>"
    assert "gmail" not in clean


def test_sanitize_text_keeps_separate_windows_paths_apart():
    clean = report_sanitizer.sanitize_text(r"Salin C:\a ke D:\b, lalu cek jam 12:30:01")
    assert clean == "Salin <LOCAL_PATH> ke <LOCAL_PATH>, lalu cek jam 12:30:01"


def test_sanitize_text_does_not_swallow_prose_after_path():
    clean = report_sanitizer.sanitize_text(r"Opened C:\foo\bar\ then date 12/08/2026")
    assert clean == "Opened <LOCAL_PATH> then date 12/08/2026"
