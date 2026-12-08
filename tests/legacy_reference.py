"""
Modul acuan kode lama (golden reference) yang diekstrak langsung dari
logika perakitan perintah start_odm_cli() di odm_studio_v2.py (L1083-L1111).
Digunakan khusus oleh unit test untuk memverifikasi kesesuaian 100% tanpa mengubah kode.
"""

PRESET_OPTIONS = {
    "Peta 2D Cepat (Medium, Skip 3D, DTM+DSM, KMZ)": "--feature-quality medium --pc-quality medium --dsm --dtm --skip-3dmodel --orthophoto-resolution 0 --build-overview --orthophoto-kmz",
    "Kualitas Maksimal (High, SIFT 40k, Ada 3D, KMZ)": "--feature-type sift --min-num-features 40000 --feature-quality high --pc-quality high --dsm --orthophoto-resolution 0 --build-overview --orthophoto-kmz",
    "Dataset Masif (+500 foto, Split Mode, KMZ)": "--feature-quality medium --pc-quality medium --split 400 --split-overlap 150 --dsm --dtm --skip-3dmodel --orthophoto-resolution 0 --orthophoto-kmz",
}


def legacy_build_odm_command(
    workspace_dir: str,
    proj_name: str,
    mode: str = "preset",
    preset_name: str = None,
    custom_quality: str = "MEDIUM",
    check_dsm: bool = True,
    check_dtm: bool = True,
    check_kmz: bool = True,
    check_skip3d: bool = True,
) -> list[str]:
    """
    Logika perakitan perintah CLI lama dari odm_studio_v2.py:
    if mode == "preset":
        preset_name = self.combo_preset.get()
        flags = self.preset_options[preset_name]
    else:
        q = self.combo_custom_quality.get()
        if q == "HIGH":
            q_flags = "--feature-type sift --min-num-features 40000 --feature-quality high --pc-quality high"
        else:
            q_flags = "--feature-quality medium --pc-quality medium"

        out_flags = ["--orthophoto-resolution 0", "--build-overview"]
        if self.check_dsm.get(): out_flags.append("--dsm")
        if self.check_dtm.get(): out_flags.append("--dtm")
        if self.check_kmz.get(): out_flags.append("--orthophoto-kmz")
        if self.check_skip3d.get(): out_flags.append("--skip-3dmodel")
        flags = f"{q_flags} {' '.join(out_flags)}"

    workspace_docker = self.workspace_dir.replace("\\", "/")
    docker_cmd = [
        "docker", "run", "-i", "--rm",
        "-v", f"{workspace_docker}:/datasets",
        "--gpus", "all",
        "opendronemap/odm:gpu",
        "--project-path", "/datasets",
        proj_name
    ] + flags.split()
    """
    if mode == "preset":
        if not preset_name:
            preset_name = list(PRESET_OPTIONS.keys())[0]
        flags = PRESET_OPTIONS[preset_name]
    else:
        q = custom_quality
        if q == "HIGH":
            q_flags = "--feature-type sift --min-num-features 40000 --feature-quality high --pc-quality high"
        else:
            q_flags = "--feature-quality medium --pc-quality medium"

        out_flags = ["--orthophoto-resolution 0", "--build-overview"]
        if check_dsm:
            out_flags.append("--dsm")
        if check_dtm:
            out_flags.append("--dtm")
        if check_kmz:
            out_flags.append("--orthophoto-kmz")
        if check_skip3d:
            out_flags.append("--skip-3dmodel")
        flags = f"{q_flags} {' '.join(out_flags)}"

    workspace_docker = workspace_dir.replace("\\", "/")
    docker_cmd = [
        "docker", "run", "-i", "--rm",
        "-v", f"{workspace_docker}:/datasets",
        "--gpus", "all",
        "opendronemap/odm:gpu",
        "--project-path", "/datasets",
        proj_name
    ] + flags.split()
    return docker_cmd
