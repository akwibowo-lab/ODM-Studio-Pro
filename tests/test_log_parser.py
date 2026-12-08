from log_parser import parse_stage_progress, strip_ansi, parse_ansi


def test_strip_ansi():
    raw = "\x1b[32m[INFO] OpenSfM Finished\x1b[0m"
    clean = strip_ansi(raw)
    assert clean == "[INFO] OpenSfM Finished"


def test_strip_ansi_no_codes():
    raw = "Normal text without codes"
    assert strip_ansi(raw) == raw


def test_parse_ansi():
    raw = "\x1b[32mSUCCESS\x1b[0m normal"
    segments = parse_ansi(raw)
    assert len(segments) >= 2
    assert segments[0][0] == "SUCCESS"
    assert segments[0][1] == "\x1b[32m"


def test_parse_stage_progress_all_stages():
    # 10% - Load foto
    res = parse_stage_progress("[INFO] Loading dataset from /datasets/images...")
    assert res == (0.10, "Pemeriksaan & Load Foto")

    res = parse_stage_progress("[DEBUG] Resizing image DJI_001.JPG")
    assert res == (0.10, "Pemeriksaan & Load Foto")

    # 20% - Ekstraksi fitur
    res = parse_stage_progress("[INFO] Extracting features with sift detector...")
    assert res == (0.20, "Ekstraksi Titik Fitur Foto")

    # 35% - Matching
    res = parse_stage_progress("[INFO] Matching 145 images...")
    assert res == (0.35, "Feature Matching")

    # 50% - SfM Reconstruction
    res = parse_stage_progress("2026-11-06 INFO: DJI_0356_D.JPG resection inliers: 1142 / 1453")
    assert res == (0.50, "Struktur dari Gerakan (SfM Reconstruction)")

    res = parse_stage_progress("[INFO] Running OpenSfM reconstruction...")
    assert res == (0.50, "Struktur dari Gerakan (SfM Reconstruction)")

    # 68% - Dense Point Cloud
    res = parse_stage_progress("Point visibility checks 38167729 (99.31%, 7m17s, ETA 3s)...")
    assert res == (0.68, "Penyusunan Dense Point Cloud")

    res = parse_stage_progress("Computing depthmap resolution for dense cloud...")
    assert res == (0.68, "Penyusunan Dense Point Cloud")

    res = parse_stage_progress("[INFO] Running OpenMVS dense point cloud generation...")
    assert res == (0.68, "Penyusunan Dense Point Cloud")

    # 80% - 3D Mesh
    res = parse_stage_progress("[INFO] Generating 3D mesh and texturing...")
    assert res == (0.80, "Generasi 3D Mesh")

    # 88% - DSM & DTM
    res = parse_stage_progress("[INFO] Creating DSM and DTM elevation models...")
    assert res == (0.88, "Generasi DSM & DTM Elevasi")

    # 95% - Orthophoto & KMZ
    res = parse_stage_progress("[INFO] Building orthophoto mosaic and overview...")
    assert res == (0.95, "Penyusunan Orthomosaic & KMZ")


def test_parse_stage_progress_unknown_line():
    assert parse_stage_progress("random debug message 12345") is None
    assert parse_stage_progress("") is None
    assert parse_stage_progress("docker container status ok") is None


def test_parse_stage_progress_ignore_command_lines():
    """Baris perintah awal tidak boleh memicu lonjakan ke 95% meskipun mengandung substring orthophoto-kmz."""
    cmd_line = "[COMMAND] docker run -i --rm --name odmstudio_test_123 -v D:/test:/datasets opendronemap/odm:gpu --orthophoto-kmz"
    assert parse_stage_progress(cmd_line) is None

    args_line = "args: ['--dsm', '--dtm', '--orthophoto-resolution', '0', '--orthophoto-kmz']"
    assert parse_stage_progress(args_line) is None


def test_parse_stage_progress_odm_official_stage_lines():
    """Menguji deteksi baris resmi '[INFO] running <stage> stage'."""
    assert parse_stage_progress("[INFO]    running dataset stage") == (0.10, "Pemeriksaan & Load Foto")
    assert parse_stage_progress("[INFO]    running opensfm stage") == (0.50, "Struktur dari Gerakan (SfM Reconstruction)")
    assert parse_stage_progress("[INFO]    running openmvs stage") == (0.68, "Penyusunan Dense Point Cloud")
    assert parse_stage_progress("[INFO]    running odm_meshing stage") == (0.80, "Generasi 3D Mesh")
    assert parse_stage_progress("[INFO]    running mve stage") == (0.88, "Generasi DSM & DTM Elevasi")
    assert parse_stage_progress("[INFO]    running odm_orthophoto stage") == (0.95, "Penyusunan Orthomosaic & KMZ")
    assert parse_stage_progress("[INFO]    running odm_report stage") == (0.98, "Pembuatan Laporan & Post-Processing")


def test_parse_stage_progress_ignores_odm_settings_dump():
    """Regresi dari log ODM asli: dump pengaturan di awal tidak boleh memicu persentase."""
    real_lines = [
        "\x1b[39m[INFO]    DTM is turned on, automatically turning on point cloud classification\x1b[0m",
        "\x1b[39m[INFO]    Initializing ODM 3.5.6 - Fri Nov 06 09:35:52  2026\x1b[0m",
        "\x1b[39m[INFO]    dem_resolution: 5\x1b[0m",
        "\x1b[39m[INFO]    dsm: True\x1b[0m",
        "\x1b[39m[INFO]    fast_orthophoto: False\x1b[0m",
        "\x1b[39m[INFO]    feature_type: dspsift\x1b[0m",
        "\x1b[39m[INFO]    orthophoto_kmz: True\x1b[0m",
        "\x1b[39m[INFO]    orthophoto_resolution: 0.0\x1b[0m",
    ]
    for line in real_lines:
        assert parse_stage_progress(line) is None, line


def test_parse_stage_progress_with_ansi_stage_line():
    line = '\x1b[39m[INFO]    running "/code/opensfm" extract_metadata\x1b[0m'
    assert parse_stage_progress("\x1b[39m[INFO]    running opensfm stage\x1b[0m") == (
        0.50, "Struktur dari Gerakan (SfM Reconstruction)"
    )
