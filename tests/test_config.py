import os
from unittest.mock import patch
from config import (
    load_config,
    save_config,
    get_disk_free_gb,
    get_default_workspace,
    get_silent_kwargs,
    get_app_dir,
    find_webodm_path,
)


def test_get_app_dir():
    app_dir = get_app_dir()
    assert os.path.isdir(app_dir)


def test_get_disk_free_gb():
    free_gb = get_disk_free_gb("C:\\")
    assert isinstance(free_gb, float)
    assert free_gb >= 0.0


def test_get_default_workspace():
    ws = get_default_workspace()
    assert isinstance(ws, str)
    assert len(ws) > 0
    assert "Inprogress" not in ws

    with patch("os.path.exists", return_value=True):
        assert get_default_workspace() == r"D:\Project_ODM"

    with patch("os.path.exists", return_value=False):
        with patch.dict(os.environ, {"USERPROFILE": r"C:\Users\Demo"}):
            assert get_default_workspace() == os.path.join(r"C:\Users\Demo", "Project_ODM")


def test_app_qt_main_uses_get_app_dir_not_meipass():
    """app_qt.py harus memakai config.get_app_dir() agar tidak mengunci folder _MEI PyInstaller."""
    import inspect
    import app_qt

    src = inspect.getsource(app_qt.main)
    assert "config.get_app_dir()" in src
    assert "os.path.dirname(os.path.abspath(__file__))" not in src


def test_get_silent_kwargs():
    kwargs = get_silent_kwargs()
    assert isinstance(kwargs, dict)
    if os.name == "nt":
        assert "startupinfo" in kwargs
        assert "creationflags" in kwargs


def test_find_webodm_path_from_config(tmp_path):
    """Jalur dari config.json harus diprioritaskan utama bila ada."""
    fake_webodm = tmp_path / "MyCustomWebODM"
    fake_webodm.mkdir()
    config = {"webodm_path": str(fake_webodm)}

    found = find_webodm_path(config_dict=config)
    assert found == os.path.abspath(str(fake_webodm))


def test_find_webodm_path_fallback(tmp_path):
    """Bila config kosong, mencari di fallback kandidat."""
    fake_user_profile = tmp_path / "user"
    fake_webodm = fake_user_profile / "WebODM"
    fake_webodm.mkdir(parents=True)

    with patch.dict(os.environ, {"USERPROFILE": str(fake_user_profile), "LOCALAPPDATA": ""}):
        found = find_webodm_path(config_dict={})
        assert found == os.path.abspath(str(fake_webodm))


def test_find_webodm_path_not_found():
    """Bila tidak ada folder WebODM di kandidat mana pun, mengembalikan None."""
    with patch.dict(os.environ, {"USERPROFILE": "Z:\\NotExist1", "LOCALAPPDATA": "Z:\\NotExist2"}):
        with patch("os.path.exists", return_value=False):
            found = find_webodm_path(config_dict={})
            assert found is None
