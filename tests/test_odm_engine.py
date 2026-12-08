import itertools
from unittest.mock import MagicMock, patch
import subprocess
from odm_engine import (
    build_odm_command,
    generate_container_name,
    ODMProcessRunner,
    PRESET_OPTIONS,
    check_disk_space,
    trigger_system_shutdown,
    cancel_system_shutdown,
    start_docker_desktop_background,
)
from tests.legacy_reference import legacy_build_odm_command


def strip_name_flag(cmd_list):
    """Menghilangkan argumen '--name' dan nilainya untuk perbandingan dengan kode lama."""
    res = []
    skip = False
    for item in cmd_list:
        if skip:
            skip = False
            continue
        if item == "--name":
            skip = True
            continue
        res.append(item)
    return res


def test_golden_build_odm_command_presets():
    """
    Verifikasi bahwa fungsi baru build_odm_command() menghasilkan
    perintah yang identik dengan kode acuan lama untuk semua preset,
    setelah flag baru '--name' diabaikan secara sadar.
    """
    workspace = r"D:\Project_ODM"
    project_name = "2611-06_KebunTeh_Petak1"

    for preset_name in PRESET_OPTIONS.keys():
        new_cmd = build_odm_command(
            workspace_dir=workspace,
            proj_name=project_name,
            mode="preset",
            preset_name=preset_name,
        )
        legacy_cmd = legacy_build_odm_command(
            workspace_dir=workspace,
            proj_name=project_name,
            mode="preset",
            preset_name=preset_name,
        )
        assert strip_name_flag(new_cmd) == legacy_cmd, f"Perbedaan ditemukan pada preset: {preset_name}"


def test_golden_build_odm_command_custom_all_combinations():
    """
    Uji golden komprehensif membandingkan fungsi baru dengan kode lama
    untuk SEMUA kombinasi opsi kustom (64 kombinasi):
    quality (MEDIUM, HIGH, LOW, ULTRA) x DSM x DTM x KMZ x Skip3D.
    Flag baru '--name' diabaikan secara sadar dalam pembandingan.
    """
    workspace = r"D:\Project_ODM"
    project_name = "2611-06_KebunTeh_Petak1"
    qualities = ["MEDIUM", "HIGH", "LOW", "ULTRA"]
    bool_flags = [True, False]

    combinations = itertools.product(
        qualities, bool_flags, bool_flags, bool_flags, bool_flags
    )

    tested_count = 0
    for q, dsm, dtm, kmz, skip3d in combinations:
        new_cmd = build_odm_command(
            workspace_dir=workspace,
            proj_name=project_name,
            mode="custom",
            custom_quality=q,
            check_dsm=dsm,
            check_dtm=dtm,
            check_kmz=kmz,
            check_skip3d=skip3d,
        )
        legacy_cmd = legacy_build_odm_command(
            workspace_dir=workspace,
            proj_name=project_name,
            mode="custom",
            custom_quality=q,
            check_dsm=dsm,
            check_dtm=dtm,
            check_kmz=kmz,
            check_skip3d=skip3d,
        )
        assert strip_name_flag(new_cmd) == legacy_cmd, (
            f"Perbedaan pada kombinasi: q={q}, dsm={dsm}, dtm={dtm}, "
            f"kmz={kmz}, skip3d={skip3d}"
        )
        tested_count += 1

    assert tested_count == 64


def test_build_odm_command_container_name():
    """Memverifikasi pembentukan nama container dan keberadaan argumen --name."""
    name1 = generate_container_name("2611-06 Kebun/Teh!", 1700000000)
    assert name1 == "odmstudio_2611-06_Kebun_Teh__1700000000"

    cmd = build_odm_command(
        workspace_dir=r"D:\Project_ODM",
        proj_name="Test_Project",
        mode="preset",
        timestamp=123456,
    )
    assert "--name" in cmd
    idx = cmd.index("--name")
    assert cmd[idx + 1] == "odmstudio_Test_Project_123456"


def test_command_structure_basics():
    """Memastikan struktur dasar argumen docker tetap sesuai standar."""
    cmd = build_odm_command(
        workspace_dir=r"D:\Project_ODM",
        proj_name="Test_Project",
        mode="preset",
    )
    assert cmd[0] == "docker"
    assert cmd[1] == "run"
    assert "-i" in cmd
    assert "--rm" in cmd
    assert "--name" in cmd
    assert "--gpus" in cmd
    assert "opendronemap/odm:gpu" in cmd
    assert "--project-path" in cmd
    assert "/datasets" in cmd
    assert "Test_Project" in cmd


def test_odm_runner_stop_clean():
    """Uji ODMProcessRunner.stop() memanggil docker stop dengan timeout 15 detik."""
    runner = ODMProcessRunner()
    runner.container_name = "odmstudio_test_123"
    runner._is_running = True
    runner.process = MagicMock()

    logged_messages = []
    with patch("subprocess.run") as mock_run:
        mock_run.return_value = subprocess.CompletedProcess(
            args=["docker", "stop", "-t", "15", "odmstudio_test_123"],
            returncode=0,
            stdout="odmstudio_test_123",
        )
        runner.stop(on_log=logged_messages.append)

        # Harus memanggil docker stop -t 15 odmstudio_test_123
        mock_run.assert_called_once()
        called_args = mock_run.call_args[0][0]
        assert called_args == ["docker", "stop", "-t", "15", "odmstudio_test_123"]
        assert runner.process is None
        assert runner.is_running() is False
        assert any("berhasil dihentikan" in m for m in logged_messages)


def test_odm_runner_stop_fallback_kill():
    """Uji ODMProcessRunner.stop() fallback ke docker kill jika docker stop gagal."""
    runner = ODMProcessRunner()
    runner.container_name = "odmstudio_test_456"
    runner._is_running = True
    runner.process = MagicMock()

    logged_messages = []
    with patch("subprocess.run") as mock_run:
        # Panggilan pertama docker stop returncode != 0
        mock_run.side_effect = [
            subprocess.CompletedProcess(args=[], returncode=1, stdout="error"),
            subprocess.CompletedProcess(args=[], returncode=0, stdout="killed"),
        ]
        runner.stop(on_log=logged_messages.append)

        assert mock_run.call_count == 2
        first_call = mock_run.call_args_list[0][0][0]
        second_call = mock_run.call_args_list[1][0][0]
        assert first_call == ["docker", "stop", "-t", "15", "odmstudio_test_456"]
        assert second_call == ["docker", "kill", "odmstudio_test_456"]
        assert any("Memaksa docker kill" in m for m in logged_messages)


def test_check_disk_space_thresholds():
    """Uji ambang batas ruang disk: >=20GB aman, 10-20GB peringatan, <10GB bahaya."""
    with patch("odm_engine.get_disk_free_gb") as mock_free:
        # Kasus >= 20 GB -> safe
        mock_free.return_value = 25.5
        info = check_disk_space("D:\\")
        assert info["status"] == "safe"
        assert info["color"] == "#22c55e"
        assert "Aman" in info["display_text"]

        mock_free.return_value = 20.0
        info = check_disk_space("D:\\")
        assert info["status"] == "safe"

        # Kasus 10.0 <= free < 20.0 -> warning
        mock_free.return_value = 19.9
        info = check_disk_space("D:\\")
        assert info["status"] == "warning"
        assert info["color"] == "#eab308"
        assert "Peringatan" in info["display_text"]

        mock_free.return_value = 10.0
        info = check_disk_space("D:\\")
        assert info["status"] == "warning"

        # Kasus < 10.0 GB -> danger
        mock_free.return_value = 9.9
        info = check_disk_space("D:\\")
        assert info["status"] == "danger"
        assert info["color"] == "#ef4444"
        assert "Kurang" in info["display_text"]


def test_trigger_system_shutdown_mocked():
    """Uji pemanggilan shutdown sistem (WAJIB DI-MOCK, dilarang menjalankan shutdown asli)."""
    with patch("subprocess.run") as mock_run:
        mock_run.return_value = subprocess.CompletedProcess(args=[], returncode=0)
        trigger_system_shutdown(timeout_seconds=60, message="Test Shutdown")

        mock_run.assert_called_once()
        cmd = mock_run.call_args[0][0]
        assert cmd[0] == "shutdown"
        assert "/s" in cmd
        assert "/t" in cmd
        assert "60" in cmd
        assert "/c" in cmd
        assert "Test Shutdown" in cmd


def test_cancel_system_shutdown_mocked():
    """Uji pembatalan shutdown sistem via shutdown /a (WAJIB DI-MOCK)."""
    with patch("subprocess.run") as mock_run:
        mock_run.return_value = subprocess.CompletedProcess(args=[], returncode=0)
        res = cancel_system_shutdown()

        mock_run.assert_called_once()
        cmd = mock_run.call_args[0][0]
        assert cmd == ["shutdown", "/a"]
        assert res is True


def test_start_docker_desktop_background():
    """Uji start_docker_desktop_background meluncurkan DOCKER_EXE langsung tanpa cmd.exe."""
    import os
    import odm_engine

    with patch("os.path.exists", return_value=True):
        with patch("subprocess.Popen") as mock_popen:
            res = start_docker_desktop_background()
            assert res is True
            mock_popen.assert_called_once()
            called_args = mock_popen.call_args[0][0]
            called_kwargs = mock_popen.call_args[1]
            assert called_args == [odm_engine.DOCKER_EXE]
            assert called_kwargs.get("close_fds") is True
            if os.name == "nt":
                assert called_kwargs["startupinfo"].wShowWindow == 7



