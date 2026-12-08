"""Tes regresi untuk temuan audit pra-rilis (B1-B11). Semua subprocess di-mock."""

import subprocess
import threading
from unittest.mock import MagicMock, patch

import odm_engine
from odm_engine import (
    ODM_IMAGE_CPU,
    ODM_IMAGE_GPU,
    ODMProcessRunner,
    build_odm_command,
    check_docker_status,
    get_odm_image_name,
)


# B1: mode CPU
def test_build_odm_command_cpu_mode_has_no_gpus_flag():
    cmd = build_odm_command(r"D:\Data\Project_ODM", "2611-06_Uji", timestamp=1, use_gpu=False)
    assert "--gpus" not in cmd
    assert ODM_IMAGE_CPU in cmd
    assert ODM_IMAGE_GPU not in cmd
    # Image harus tepat sebelum argumen ODM
    assert cmd[cmd.index(ODM_IMAGE_CPU) + 1] == "--project-path"


def test_build_odm_command_gpu_mode_default_unchanged():
    cmd = build_odm_command(r"D:\Data\Project_ODM", "2611-06_Uji", timestamp=1)
    assert cmd[cmd.index("--gpus") + 1] == "all"
    assert ODM_IMAGE_GPU in cmd


def test_get_odm_image_name():
    assert get_odm_image_name(True) == "opendronemap/odm:gpu"
    assert get_odm_image_name(False) == "opendronemap/odm:latest"


# B2: docker tidak ada di PATH
def test_check_docker_status_docker_not_in_path():
    with patch("odm_engine.is_docker_installed", return_value=True), \
         patch("subprocess.run", side_effect=FileNotFoundError("docker")):
        res = check_docker_status()
    assert res["installed"] is True
    assert res["running"] is False
    assert "PATH" in res["message"]


def test_check_docker_status_timeout_reports_not_running():
    with patch("odm_engine.is_docker_installed", return_value=True), \
         patch("subprocess.run", side_effect=subprocess.TimeoutExpired("docker", 30)):
        res = check_docker_status()
    assert res["running"] is False


# B3: encoding log dan container yatim
class _BrokenStdout:
    def readline(self):
        raise UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")

    def close(self):
        pass


def _run_and_wait(runner, cmd, **callbacks):
    done = threading.Event()
    result = {}

    def _finish(code):
        result["code"] = code
        done.set()

    runner.start(cmd, on_finish=_finish, **callbacks)
    assert done.wait(5)
    return result["code"]


def test_runner_uses_utf8_with_replace():
    fake_proc = MagicMock()
    fake_proc.stdout.readline.side_effect = ["baris ok\n", ""]
    fake_proc.wait.return_value = 0
    with patch("subprocess.Popen", return_value=fake_proc) as mock_popen:
        code = _run_and_wait(ODMProcessRunner(), ["docker", "run", "--name", "odmstudio_x_1"])
    kwargs = mock_popen.call_args.kwargs
    assert kwargs["encoding"] == "utf-8"
    assert kwargs["errors"] == "replace"
    assert code == 0


def test_runner_kills_container_when_log_reading_fails():
    fake_proc = MagicMock()
    fake_proc.stdout = _BrokenStdout()
    fake_proc.poll.return_value = None  # proses masih jalan
    lines = []
    with patch("subprocess.Popen", return_value=fake_proc), \
         patch("subprocess.run") as mock_run:
        code = _run_and_wait(
            ODMProcessRunner(),
            ["docker", "run", "--name", "odmstudio_x_2"],
            on_line=lines.append,
        )
    assert code == -1
    mock_run.assert_called_once()
    assert mock_run.call_args[0][0] == ["docker", "kill", "odmstudio_x_2"]
    fake_proc.terminate.assert_called_once()
    assert any("[EXCEPTION]" in l for l in lines)


# B10: sh untuk WebODM
def test_start_webodm_reports_missing_sh(tmp_path):
    lines = []
    with patch("odm_engine.find_sh_executable", return_value=None), \
         patch("subprocess.run") as mock_run:
        code = odm_engine.start_webodm_process(str(tmp_path), str(tmp_path), on_line=lines.append)
    assert code == -1
    mock_run.assert_not_called()
    assert any("Git for Windows" in l for l in lines)


def test_start_webodm_uses_resolved_sh(tmp_path):
    with patch("odm_engine.find_sh_executable", return_value=r"C:\Git\bin\sh.exe"), \
         patch("subprocess.run") as mock_run:
        mock_run.return_value = subprocess.CompletedProcess(args=[], returncode=0, stdout="")
        odm_engine.start_webodm_process(str(tmp_path), str(tmp_path))
    assert mock_run.call_args[0][0][0] == r"C:\Git\bin\sh.exe"


# B11: config tidak bisa ditulis di folder aplikasi
def test_resolve_config_file_falls_back_to_appdata(tmp_path, monkeypatch):
    import config

    app_dir = tmp_path / "app"
    app_dir.mkdir()
    monkeypatch.setattr(config, "get_app_dir", lambda: str(app_dir))
    monkeypatch.setattr(config, "_is_dir_writable", lambda path: False)
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    assert config.resolve_config_file() == str(tmp_path / "roaming" / "ODM Studio" / "config.json")


def test_resolve_config_file_portable_when_writable(tmp_path, monkeypatch):
    import config

    monkeypatch.setattr(config, "get_app_dir", lambda: str(tmp_path))
    assert config.resolve_config_file() == str(tmp_path / "config.json")


def test_save_config_creates_folder_and_reports_failure(tmp_path, monkeypatch):
    import config

    target = tmp_path / "roaming" / "ODM Studio" / "config.json"
    monkeypatch.setattr(config, "CONFIG_FILE", str(target))
    assert config.save_config({"theme": "dark"}) is True
    assert target.is_file()

    monkeypatch.setattr(config, "CONFIG_FILE", str(tmp_path))  # folder, bukan berkas
    assert config.save_config({"theme": "dark"}) is False
