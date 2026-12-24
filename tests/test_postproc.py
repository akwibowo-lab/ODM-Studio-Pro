"""
Pengujian unit untuk fondasi pascapemrosesan (postproc.py dan postproc_scripts/).
Seluruh pengujian berjalan tanpa memanggil Docker atau subprocess sungguhan.
"""

import ast
import builtins
import importlib.util
import io
import json
import os
import signal
import subprocess
import sys
import types
from unittest.mock import MagicMock, patch

import pytest

import odm_engine
from postproc import (
    CONTAINER_PRELUDE,
    KNOWN_SCRIPTS,
    POSTPROC_DIR,
    SCRIPTS_SUBDIR,
    PostprocError,
    build_job_command,
    ensure_output_dir,
    generate_post_container_name,
    install_scripts,
    is_image_capable,
    list_result_files,
    parse_check_output,
)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "postproc_scripts")


def _load_script_module(filename: str, module_name: str):
    """Memuat berkas skrip di postproc_scripts/ tanpa bergantung pada __init__.py."""
    path = os.path.join(SCRIPTS_DIR, filename)
    spec = importlib.util.spec_from_file_location(module_name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_postproc_constants_and_no_gui_imports():
    """Memastikan konstanta dasar sesuai dan postproc.py bebas impor PySide6/ui."""
    assert POSTPROC_DIR == "odm_studio"
    assert SCRIPTS_SUBDIR == ".scripts"
    assert "cek.py" in KNOWN_SCRIPTS
    assert "koordinat.py" in KNOWN_SCRIPTS
    assert issubclass(PostprocError, ValueError)

    with open(os.path.join(REPO_ROOT, "postproc.py"), "r", encoding="utf-8") as f:
        tree = ast.parse(f.read(), filename="postproc.py")

    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])

    assert "PySide6" not in imported
    assert "ui" not in imported


def test_container_prelude_covers_both_odm_layouts():
    """Memastikan CONTAINER_PRELUDE menangani layout ODM >= 3.6 (pixi) dan ODM 3.5.x."""
    assert "/code/scripts/docker-entrypoint.sh" in CONTAINER_PRELUDE
    assert 'exec bash /code/scripts/docker-entrypoint.sh "$@"' in CONTAINER_PRELUDE
    assert "$PATH:/code/SuperBuild/install/bin" in CONTAINER_PRELUDE
    assert 'exec "$@"' in CONTAINER_PRELUDE
    # Pastikan SuperBuild ditambahkan di AKHIR PATH, bukan di depan
    assert "/code/SuperBuild/install/bin:$PATH" not in CONTAINER_PRELUDE


def test_generate_post_container_name_matches_odm_cleaning():
    """Nama container pascapemrosesan harus memakai aturan pembersihan yang sama dengan odm_engine."""
    raw_name = "2611-06 Kebun/Teh! (Blok #1)"
    ts = 1700000000
    base = odm_engine.generate_container_name(raw_name, ts)
    post = generate_post_container_name(raw_name, ts)

    assert base == "odmstudio_2611-06_Kebun_Teh___Blok__1__1700000000"
    assert post == "odmstudio_post_2611-06_Kebun_Teh___Blok__1__1700000000"
    assert post == base.replace("odmstudio_", "odmstudio_post_", 1)

    with patch("postproc.time.time", return_value=1700001234.9):
        auto_name = generate_post_container_name("Proyek_A")
    assert auto_name == "odmstudio_post_Proyek_A_1700001234"


def test_build_job_command_exact_order_and_no_gpus():
    """Memverifikasi urutan lengkap argumen Docker, tanpa --gpus, dan JSON ensure_ascii."""
    params = {"interval": 0.5, "label": "Ketinggian 10°"}
    cmd = build_job_command(
        workspace_dir=r"D:\Project_ODM\Area 1",
        proj_name="2612-24_KebunTeh",
        script_name="cek.py",
        params=params,
        image="opendronemap/odm:latest",
        timestamp=1700000000,
    )

    assert "--gpus" not in cmd
    assert cmd[:19] == [
        "docker",
        "run",
        "-i",
        "--rm",
        "--name",
        "odmstudio_post_2612-24_KebunTeh_1700000000",
        "-v",
        "D:/Project_ODM/Area 1:/datasets",
        "-e",
        "PYTHONUNBUFFERED=1",
        "-e",
        "PYTHONIOENCODING=utf-8",
        "--entrypoint",
        "bash",
        "opendronemap/odm:latest",
        "-c",
        CONTAINER_PRELUDE,
        "odmstudio",
        "python3",
    ]
    assert cmd[19] == "/datasets/2612-24_KebunTeh/odm_studio/.scripts/cek.py"
    assert len(cmd) == 21
    # ensure_ascii=True menghasilkan string murni ASCII
    assert cmd[20].isascii()
    assert "\\u00b0" in cmd[20]
    parsed = json.loads(cmd[20])
    assert parsed == {
        "interval": 0.5,
        "label": "Ketinggian 10°",
        "proyek": "/datasets/2612-24_KebunTeh",
    }

    # Custom container_name menimpa nama otomatis
    cmd_custom = build_job_command(
        workspace_dir=r"D:\Project_ODM",
        proj_name="Proyek_B",
        script_name="cek.py",
        params={},
        image="opendronemap/odm:gpu",
        container_name="kustom_post_1",
    )
    assert cmd_custom[5] == "kustom_post_1"
    assert "--gpus" not in cmd_custom


def test_build_job_command_does_not_mutate_params():
    """Dict params milik pemanggil tidak boleh diubah oleh build_job_command."""
    original = {"a": 1, "b": "uji"}
    snapshot = dict(original)

    cmd = build_job_command(
        workspace_dir=r"D:\Project_ODM",
        proj_name="Proyek_A",
        script_name="cek.py",
        params=original,
        image="opendronemap/odm:latest",
        timestamp=123,
    )

    assert original == snapshot
    assert "proyek" not in original
    assert json.loads(cmd[-1])["proyek"] == "/datasets/Proyek_A"


def test_build_job_command_special_chars_single_argv():
    """Spasi, tanda kutip, dan $() pada nama proyek tetap menjadi satu elemen argv."""
    tricky_name = 'Proyek "Utama" \'A\' $(whoami)'
    cmd = build_job_command(
        workspace_dir=r"D:\Project_ODM",
        proj_name=tricky_name,
        script_name="cek.py",
        params={"opsi": "nilai"},
        image="opendronemap/odm:latest",
        timestamp=999,
    )

    assert len(cmd) == 21
    assert cmd[19] == f"/datasets/{tricky_name}/odm_studio/.scripts/cek.py"
    parsed = json.loads(cmd[20])
    assert parsed["proyek"] == f"/datasets/{tricky_name}"


@pytest.mark.parametrize(
    "bad_name",
    ["", "   ", ".", "..", "../rahasia", "sub/proyek", r"sub\proyek", "C:proyek", "a:b"],
)
def test_validation_rejects_traversal_and_invalid_names(tmp_path, bad_name):
    """Path traversal dan nama folder tidak valid harus ditolak dengan PostprocError."""
    with pytest.raises(PostprocError):
        build_job_command(
            workspace_dir=str(tmp_path),
            proj_name=bad_name,
            script_name="cek.py",
            params={},
            image="opendronemap/odm:latest",
        )

    with pytest.raises(PostprocError):
        ensure_output_dir(str(tmp_path), bad_name, "kontur")

    valid_proj = tmp_path / "Proyek_Valid"
    valid_proj.mkdir(exist_ok=True)
    with pytest.raises(PostprocError):
        ensure_output_dir(str(tmp_path), "Proyek_Valid", bad_name)

    with pytest.raises(PostprocError):
        install_scripts(str(tmp_path), bad_name)

    with pytest.raises(PostprocError):
        list_result_files(str(tmp_path), bad_name)


@pytest.mark.parametrize("bad_script", ["", "tidak_ada.py", "../cek.py", "cek.sh"])
def test_build_job_command_rejects_unknown_script(bad_script):
    """Skrip di luar KNOWN_SCRIPTS harus melempar PostprocError."""
    with pytest.raises(PostprocError):
        build_job_command(
            workspace_dir=r"D:\Project_ODM",
            proj_name="Proyek_Valid",
            script_name=bad_script,
            params={},
            image="opendronemap/odm:latest",
        )


def test_ensure_output_dir_creates_and_requires_existing_project(tmp_path):
    """ensure_output_dir membuat <proj>/odm_studio/<kind> dan gagal bila folder proyek belum ada."""
    with pytest.raises(PostprocError):
        ensure_output_dir(str(tmp_path), "Belum_Ada", "kontur")

    proj_dir = tmp_path / "Proyek_1"
    proj_dir.mkdir()
    out = ensure_output_dir(str(tmp_path), "Proyek_1", "kontur")

    expected = os.path.abspath(str(proj_dir / POSTPROC_DIR / "kontur"))
    assert out == expected
    assert os.path.isdir(out)


def test_install_scripts_copies_and_overwrites(tmp_path):
    """install_scripts menyalin semua .py bawaan dan menimpa salinan lama."""
    proj_dir = tmp_path / "Proyek_Salin"
    proj_dir.mkdir()

    stale_dir = proj_dir / POSTPROC_DIR / SCRIPTS_SUBDIR
    stale_dir.mkdir(parents=True)
    stale_cek = stale_dir / "cek.py"
    stale_cek.write_text("# versi lama\n", encoding="utf-8")

    dst = install_scripts(str(tmp_path), "Proyek_Salin")
    assert dst == os.path.abspath(str(stale_dir))

    for nama in ("umum.py", "cek.py", "koordinat.py"):
        dst_file = os.path.join(dst, nama)
        src_file = os.path.join(SCRIPTS_DIR, nama)
        assert os.path.isfile(dst_file)
        with open(dst_file, "r", encoding="utf-8") as f_dst:
            with open(src_file, "r", encoding="utf-8") as f_src:
                assert f_dst.read() == f_src.read()


def test_install_scripts_missing_project_raises(tmp_path):
    """install_scripts harus melempar PostprocError bila folder proyek tidak ada."""
    with pytest.raises(PostprocError):
        install_scripts(str(tmp_path), "Tidak_Ada")


def test_install_scripts_frozen_meipass(tmp_path, monkeypatch):
    """Mode beku PyInstaller mengambil folder postproc_scripts dari sys._MEIPASS."""
    fake_meipass = tmp_path / "bundle_meipass"
    bundled_scripts = fake_meipass / "postproc_scripts"
    bundled_scripts.mkdir(parents=True)
    (bundled_scripts / "cek.py").write_text("# dari meipass\n", encoding="utf-8")
    (bundled_scripts / "catatan.txt").write_text("abaikan\n", encoding="utf-8")

    workspace = tmp_path / "ws"
    (workspace / "Proyek_Beku").mkdir(parents=True)

    monkeypatch.setattr(sys, "_MEIPASS", str(fake_meipass), raising=False)
    dst = install_scripts(str(workspace), "Proyek_Beku")

    assert os.path.isfile(os.path.join(dst, "cek.py"))
    with open(os.path.join(dst, "cek.py"), "r", encoding="utf-8") as f:
        assert f.read() == "# dari meipass\n"
    assert not os.path.exists(os.path.join(dst, "catatan.txt"))


def test_list_result_files_order_and_zero_byte_handling(tmp_path):
    """list_result_files menjaga urutan kunci dan menganggap berkas 0 byte sebagai None."""
    proj_dir = tmp_path / "Proyek_Hasil"
    proj_dir.mkdir()

    # Buat sebagian berkas berisi dan sebagian 0 byte
    (proj_dir / "odm_orthophoto").mkdir()
    ortho = proj_dir / "odm_orthophoto" / "odm_orthophoto.tif"
    ortho.write_bytes(b"TIFDATA")

    (proj_dir / "odm_dem").mkdir()
    dsm_zero = proj_dir / "odm_dem" / "dsm.tif"
    dsm_zero.write_bytes(b"")  # 0 byte harus dianggap None
    dtm = proj_dir / "odm_dem" / "dtm.tif"
    dtm.write_bytes(b"DTMDATA")

    (proj_dir / "odm_georeferencing").mkdir()
    pc = proj_dir / "odm_georeferencing" / "odm_georeferenced_model.laz"
    pc.write_bytes(b"LAZ")

    (proj_dir / "odm_report").mkdir()
    stats = proj_dir / "odm_report" / "stats.json"
    stats.write_text("{}", encoding="utf-8")
    # report.pdf sengaja tidak dibuat

    res = list_result_files(str(tmp_path), "Proyek_Hasil")

    assert list(res.keys()) == [
        "ortho",
        "dsm",
        "dtm",
        "pointcloud",
        "laporan",
        "statistik",
    ]
    assert res["ortho"] == os.path.abspath(str(ortho))
    assert res["dsm"] is None
    assert res["dtm"] == os.path.abspath(str(dtm))
    assert res["pointcloud"] == os.path.abspath(str(pc))
    assert res["laporan"] is None
    assert res["statistik"] == os.path.abspath(str(stats))


def test_parse_check_output_and_is_image_capable():
    """Memverifikasi pembacaan baris ODMSTUDIO_CEK dan evaluasi kemampuan image."""
    lines = [
        "Menyiapkan lingkungan...",
        'ODMSTUDIO_CEK {"gdal": "3.4.1", "numpy": "1.23.5", "pyproj": "3.3.1", "pdal": null}',
        "Selesai.",
    ]
    info = parse_check_output(lines)
    assert info == {
        "gdal": "3.4.1",
        "numpy": "1.23.5",
        "pyproj": "3.3.1",
        "pdal": None,
    }
    assert is_image_capable(info) is True

    # Tidak ada baris penanda
    assert parse_check_output(["hanya log biasa"]) == {}
    assert parse_check_output([]) == {}

    # JSON rusak atau bukan objek dict
    assert parse_check_output(["ODMSTUDIO_CEK {rusak"]) == {}
    assert parse_check_output(["ODMSTUDIO_CEK [1, 2, 3]"]) == {}
    assert parse_check_output(["ODMSTUDIO_CEK null"]) == {}

    # is_image_capable membutuhkan gdal, numpy, dan pyproj bernilai truthy
    assert is_image_capable({}) is False
    assert is_image_capable({"gdal": "3.11", "numpy": "2.3", "pyproj": None}) is False
    assert is_image_capable({"gdal": "", "numpy": "2.3", "pyproj": "3.7"}) is False
    assert is_image_capable({"gdal": "3.11", "numpy": None, "pyproj": "3.7"}) is False


def test_umum_baca_params_info_galat(monkeypatch, capsys):
    """Menguji baca_params, info, dan galat pada postproc_scripts/umum.py."""
    umum = _load_script_module("umum.py", "postproc_test_umum")

    monkeypatch.setattr(sys, "argv", ["skrip.py", '{"proyek": "/datasets/A", "n": 2}'])
    assert umum.baca_params() == {"proyek": "/datasets/A", "n": 2}

    umum.info("Halo ODM")
    assert "Halo ODM" in capsys.readouterr().out

    with pytest.raises(SystemExit) as exc_info:
        umum.galat("Terjadi kesalahan")
    assert exc_info.value.code == 1
    assert "[ERROR] Terjadi kesalahan" in capsys.readouterr().out

    # Argumen kurang -> galat
    monkeypatch.setattr(sys, "argv", ["skrip.py"])
    with pytest.raises(SystemExit) as exc_missing:
        umum.baca_params()
    assert exc_missing.value.code == 1


def test_umum_baca_params_installs_sigterm_handler(monkeypatch):
    """baca_params() memasang penangan SIGTERM yang menghentikan proses anak dan keluar 143."""
    umum = _load_script_module("umum.py", "postproc_test_umum_sigterm")

    terdaftar = {}

    def _palsu_signal(sig, handler):
        terdaftar[sig] = handler
        return None

    monkeypatch.setattr(umum.signal, "signal", _palsu_signal)
    monkeypatch.setattr(sys, "argv", ["skrip.py", '{"proyek": "/datasets/A"}'])
    assert umum.baca_params() == {"proyek": "/datasets/A"}

    assert signal.SIGTERM in terdaftar
    handler = terdaftar[signal.SIGTERM]

    # Saat ada proses anak aktif -> terminate() dipanggil dan keluar dengan kode 143
    mock_proc = MagicMock()
    umum._PROSES_AKTIF = mock_proc
    try:
        with pytest.raises(SystemExit) as exc_info:
            handler(signal.SIGTERM, None)
        assert exc_info.value.code == 143
        mock_proc.terminate.assert_called_once()
    finally:
        umum._PROSES_AKTIF = None

    # Saat tidak ada proses anak aktif -> tetap keluar dengan kode 143
    with pytest.raises(SystemExit) as exc_idle:
        handler(signal.SIGTERM, None)
    assert exc_idle.value.code == 143


def test_umum_jalankan_kills_and_reaps_child_on_exception():
    """jalankan() wajib memanggil kill() dan wait() pada proses anak saat pengecualian apa pun terjadi."""
    umum = _load_script_module("umum.py", "postproc_test_umum_kill")

    for exc_to_raise in (SystemExit(143), RuntimeError("gangguan baca")):
        bad_stream = MagicMock()
        bad_stream.read1.side_effect = exc_to_raise

        mock_proc = MagicMock()
        mock_proc.stdout = bad_stream

        with patch.object(umum.subprocess, "Popen", return_value=mock_proc):
            with pytest.raises(type(exc_to_raise)):
                umum.jalankan(["gdalwarp", "in.tif", "out.tif"])

        mock_proc.kill.assert_called_once()
        mock_proc.wait.assert_called_once()
        assert umum._PROSES_AKTIF is None


def test_umum_hasil_sementara_cleans_all_stale_tmp_dirs(tmp_path):
    """hasil_sementara menghapus seluruh folder sisa .tmp_* di awal, bukan hanya miliknya."""
    umum = _load_script_module("umum.py", "postproc_test_umum_stale")
    out_dir = tmp_path / "keluaran"
    out_dir.mkdir()

    stale_1 = out_dir / ".tmp_1"
    stale_1.mkdir()
    (stale_1 / "sisa1.tif").write_text("rusak", encoding="utf-8")

    stale_2 = out_dir / ".tmp_99999"
    stale_2.mkdir()
    (stale_2 / "sisa2.tif").write_text("rusak", encoding="utf-8")

    folder_normal = out_dir / "simpan"
    folder_normal.mkdir()
    berkas_normal = out_dir / "tetap.txt"
    berkas_normal.write_text("aman", encoding="utf-8")

    with umum.hasil_sementara(str(out_dir)) as tmp_dir:
        assert not stale_1.exists()
        assert not stale_2.exists()
        assert os.path.isdir(tmp_dir)
        assert folder_normal.is_dir()
        assert berkas_normal.is_file()
        with open(os.path.join(tmp_dir, "baru.txt"), "w", encoding="utf-8") as f:
            f.write("ok")

    assert not stale_1.exists()
    assert not stale_2.exists()
    assert (out_dir / "baru.txt").read_text(encoding="utf-8") == "ok"
    assert berkas_normal.read_text(encoding="utf-8") == "aman"


def test_umum_jalankan_streams_cr_and_handles_failure(capsys):
    """Menguji jalankan() menangani progres \\r tanpa shell dan berhenti pada exit nonzero."""
    umum = _load_script_module("umum.py", "postproc_test_umum_run")

    mock_proc_ok = MagicMock()
    mock_proc_ok.stdout = io.BytesIO(b"mulai\r\n10%\r50%\r100%\r\nselesai\n")
    mock_proc_ok.wait.return_value = 0

    with patch.object(umum.subprocess, "Popen", return_value=mock_proc_ok) as mock_popen:
        umum.jalankan(["gdalwarp", "-t_srs", "EPSG:4326", "in.tif", "out.tif"])
        mock_popen.assert_called_once()
        assert mock_popen.call_args[0][0] == [
            "gdalwarp",
            "-t_srs",
            "EPSG:4326",
            "in.tif",
            "out.tif",
        ]
        assert mock_popen.call_args[1]["shell"] is False
        assert mock_popen.call_args[1]["stderr"] == subprocess.STDOUT

    out_lines = capsys.readouterr().out.strip().splitlines()
    assert out_lines == ["mulai", "10%", "50%", "100%", "selesai"]

    mock_proc_fail = MagicMock()
    mock_proc_fail.stdout = io.BytesIO(b"baris gagal\n")
    mock_proc_fail.wait.return_value = 2

    with patch.object(umum.subprocess, "Popen", return_value=mock_proc_fail):
        with pytest.raises(SystemExit) as exc_info:
            umum.jalankan(["gdal_contour", "bad.tif"])
    assert exc_info.value.code == 1
    captured = capsys.readouterr().out
    assert "baris gagal" in captured
    assert "[ERROR]" in captured


def test_umum_hasil_sementara_success_and_failure(tmp_path):
    """hasil_sementara memindahkan hasil saat sukses, tidak memindahkan saat gagal/SystemExit, dan selalu bersih."""
    umum = _load_script_module("umum.py", "postproc_test_umum_tmp")
    out_dir = tmp_path / "keluaran"
    out_dir.mkdir()
    existing = out_dir / "hasil.txt"
    existing.write_text("lama", encoding="utf-8")

    # Kasus 1: sukses -> berkas dipindahkan & menimpa yang lama, folder .tmp_<pid> dihapus
    expected_tmp_name = f".tmp_{os.getpid()}"
    with umum.hasil_sementara(str(out_dir)) as tmp_dir:
        assert os.path.basename(tmp_dir) == expected_tmp_name
        assert os.path.dirname(tmp_dir) == str(out_dir)
        assert os.path.isdir(tmp_dir)
        with open(os.path.join(tmp_dir, "hasil.txt"), "w", encoding="utf-8") as f:
            f.write("baru")
        with open(os.path.join(tmp_dir, "tambahan.txt"), "w", encoding="utf-8") as f:
            f.write("ekstra")

    assert not os.path.exists(os.path.join(str(out_dir), expected_tmp_name))
    assert existing.read_text(encoding="utf-8") == "baru"
    assert (out_dir / "tambahan.txt").read_text(encoding="utf-8") == "ekstra"

    # Kasus 2: gagal dengan Exception biasa -> tidak ada perubahan & .tmp_<pid> dihapus
    with pytest.raises(RuntimeError):
        with umum.hasil_sementara(str(out_dir)) as tmp_dir:
            with open(os.path.join(tmp_dir, "hasil.txt"), "w", encoding="utf-8") as f:
                f.write("rusak")
            with open(os.path.join(tmp_dir, "batal.txt"), "w", encoding="utf-8") as f:
                f.write("tidak boleh pindah")
            raise RuntimeError("simulasi gagal")

    assert not os.path.exists(os.path.join(str(out_dir), expected_tmp_name))
    assert existing.read_text(encoding="utf-8") == "baru"
    assert not (out_dir / "batal.txt").exists()

    # Kasus 3: gagal dengan SystemExit (mis. galat()) -> tidak ada perubahan & .tmp_<pid> dihapus
    with pytest.raises(SystemExit) as exc_info:
        with umum.hasil_sementara(str(out_dir)) as tmp_dir:
            with open(os.path.join(tmp_dir, "hasil.txt"), "w", encoding="utf-8") as f:
                f.write("sebagian")
            umum.galat("keluar paksa")

    assert exc_info.value.code == 1
    assert not os.path.exists(os.path.join(str(out_dir), expected_tmp_name))
    assert existing.read_text(encoding="utf-8") == "baru"


def test_cek_script_outputs_versions_and_handles_missing(monkeypatch, capsys):
    """cek.py mencetak satu baris ODMSTUDIO_CEK valid baik saat paket lengkap maupun kosong."""
    cek = _load_script_module("cek.py", "postproc_test_cek")

    # Skenario semua paket tersedia
    fake_gdal = types.ModuleType("osgeo.gdal")
    fake_gdal.__version__ = "3.11.0"
    fake_osgeo = types.ModuleType("osgeo")
    fake_osgeo.gdal = fake_gdal
    fake_numpy = types.ModuleType("numpy")
    fake_numpy.__version__ = "2.3.1"
    fake_pyproj = types.ModuleType("pyproj")
    fake_pyproj.__version__ = "3.7.0"

    monkeypatch.setitem(sys.modules, "osgeo", fake_osgeo)
    monkeypatch.setitem(sys.modules, "osgeo.gdal", fake_gdal)
    monkeypatch.setitem(sys.modules, "numpy", fake_numpy)
    monkeypatch.setitem(sys.modules, "pyproj", fake_pyproj)

    fake_pdal = subprocess.CompletedProcess(
        args=["pdal", "--version"],
        returncode=0,
        stdout="---\npdal 2.8.0 (git-version: Release)\n---\n",
    )
    with patch.object(cek.subprocess, "run", return_value=fake_pdal):
        cek.main()

    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 1
    parsed = parse_check_output(lines)
    assert parsed == {
        "gdal": "3.11.0",
        "numpy": "2.3.1",
        "pyproj": "3.7.0",
        "pdal": "2.8.0",
    }
    assert is_image_capable(parsed) is True

    # Skenario semua paket hilang -> tetap selesai (kode 0) dengan nilai null
    for mod_name in ("osgeo", "osgeo.gdal", "numpy", "pyproj"):
        monkeypatch.delitem(sys.modules, mod_name, raising=False)

    real_import = builtins.__import__

    def _blocked_import(name, *args, **kwargs):
        if name in ("osgeo", "numpy", "pyproj") or name.startswith("osgeo."):
            raise ImportError(f"Modul {name} tidak ada")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _blocked_import)
    with patch.object(cek.subprocess, "run", side_effect=FileNotFoundError("pdal")):
        cek.main()

    lines_missing = capsys.readouterr().out.strip().splitlines()
    assert len(lines_missing) == 1
    parsed_missing = parse_check_output(lines_missing)
    assert parsed_missing == {
        "gdal": None,
        "numpy": None,
        "pyproj": None,
        "pdal": None,
    }
    assert is_image_capable(parsed_missing) is False


def test_postproc_scripts_compile_and_python38_compatible():
    """Semua berkas .py di postproc_scripts/ harus valid di Python 3.8 dan bebas tipe X | Y."""
    py_files = sorted(
        f for f in os.listdir(SCRIPTS_DIR) if f.endswith(".py")
    )
    assert "umum.py" in py_files
    assert "cek.py" in py_files

    for filename in py_files:
        path = os.path.join(SCRIPTS_DIR, filename)
        with open(path, "r", encoding="utf-8") as f:
            source = f.read()

        # Harus valid menurut tata bahasa Python 3.8
        tree = ast.parse(source, filename=path, feature_version=(3, 8))
        compile(source, path, "exec")

        # Pastikan tidak ada anotasi tipe X | Y (PEP 604) yang gagal saat runtime di Python 3.8
        for node in ast.walk(tree):
            annotations = []
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.returns is not None:
                    annotations.append(node.returns)
                for arg in (
                    node.args.posonlyargs
                    + node.args.args
                    + node.args.kwonlyargs
                ):
                    if arg.annotation is not None:
                        annotations.append(arg.annotation)
                if node.args.vararg and node.args.vararg.annotation is not None:
                    annotations.append(node.args.vararg.annotation)
                if node.args.kwarg and node.args.kwarg.annotation is not None:
                    annotations.append(node.args.kwarg.annotation)
            elif isinstance(node, ast.AnnAssign) and node.annotation is not None:
                annotations.append(node.annotation)

            for ann in annotations:
                for sub in ast.walk(ann):
                    assert not (
                        isinstance(sub, ast.BinOp) and isinstance(sub.op, ast.BitOr)
                    ), f"Anotasi X | Y ditemukan di {filename}"


def test_spec_bundles_postproc_scripts():
    """ODM_Studio.spec harus membundel postproc_scripts/*.py ke folder postproc_scripts."""
    spec_path = os.path.join(REPO_ROOT, "ODM_Studio.spec")
    with open(spec_path, "r", encoding="utf-8") as f:
        content = f.read()
    assert "('postproc_scripts/*.py', 'postproc_scripts')" in content
