# ODM Studio Pro

![ODM Studio Pro](docs/screenshots/banner.webp)

[![Release](https://img.shields.io/github/v/release/akwibowo-lab/ODM-Studio-Pro)](https://github.com/akwibowo-lab/ODM-Studio-Pro/releases)
[![Tests](https://github.com/akwibowo-lab/ODM-Studio-Pro/actions/workflows/tests.yml/badge.svg)](https://github.com/akwibowo-lab/ODM-Studio-Pro/actions/workflows/tests.yml)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE)
![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11-lightgrey)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)

[Bahasa Indonesia](README.md) | **English**

> **Portable & Lightweight Photogrammetry Suite for OpenDroneMap**  
> *Developed by [Akut Wibowo](https://akutwibowo.com)*

ODM Studio Pro is a PySide6 desktop application built for drone surveyors, UAV pilots, and GIS practitioners. It streamlines aerial photogrammetry workflows powered by **OpenDroneMap (ODM)** without terminal boilerplate or the memory overhead of running a full WebODM web server stack.

From aerial photos, the app produces orthophotos, DSM, DTM, point clouds, 3D models, and KMZ files. The **Analisis Hasil** (Results Analysis) page then converts those outputs to Indonesian coordinate systems, turns them into contours and spot heights for CAD/GIS, and summarizes their quality, with no extra software.

> The app interface is currently in Indonesian. This README gives the original button labels where they matter.

---

## Screenshots

![ODM Processing — Dark Mode](docs/screenshots/proses-berjalan-gelap.png)

| Project Manager (Dark Mode) | ODM Processing (Light Mode) |
| --- | --- |
| ![Projects — Dark Mode](docs/screenshots/proyek-gelap.png) | ![ODM Processing — Light Mode](docs/screenshots/proses-berjalan-terang.png) |

| WebODM Integration | Settings & Diagnostics |
| --- | --- |
| ![WebODM — Dark Mode](docs/screenshots/webodm-gelap.png) | ![Settings — Dark Mode](docs/screenshots/pengaturan-gelap.png) |

**Results Analysis: coordinates, contours, spot heights, and quality summary**

![Results Analysis — Dark Mode](docs/screenshots/analisis-gelap.png)

---

## Key Features

- **Modern Dual-Theme UI (Dark & Light) & Collapsible Sidebar**
  - PySide6 interface with WCAG AA contrast ratios (>= 4.5:1).
  - Collapsible sidebar (`248 px` <-> `72 px` icon rail) toggled via the app logo, with a compact Docker status badge (`GPU`/`CPU`) and theme switch.
  - Instant theme switching synced with Windows system preference and persisted to `config.json` (next to the executable, or `%APPDATA%\ODM Studio\` if the folder is read-only).

- **Project Management & Automatic Folder Structure**
  - Capture-date picker with a monthly calendar (*Monday-first*).
  - Standardized folder naming: `YYMM-DD_ProjectName`.
  - Automatically scaffolds `images/` (drone photo input) and `qgis_files/` (GIS outputs).
  - Filter projects by status (`All`, `Completed`, `Pending`) and open generated Google Earth KMZ files directly.

- **Lightweight Single-Container ODM CLI & Batch Queue**
  - Runs `opendronemap/odm:gpu` (or falls back automatically to `opendronemap/odm:latest` on non-NVIDIA systems, plus a **Force CPU** option in Settings) directly without web server or database overhead.
  - **Batch Queue Processing**: queue multiple projects sequentially (reorder, skip/continue automatically on failure, and defer auto-shutdown until the entire queue finishes).
  - Pre-flight photo validation: minimum image count, EXIF GPS tags, mixed resolutions, corrupted files, and possible duplicates.
  - Full run logs are saved automatically to `odm_studio_log_<timestamp>.txt` inside each project folder.
  - Built-in presets:
    - *Fast 2D Map* (Medium, DTM + DSM, KMZ, Skip 3D)
    - *Maximum Quality* (High, SIFT 40k, 3D Mesh, KMZ)
    - *Massive Dataset* (500+ photos, Split Mode)
  - Custom mode for feature/point-cloud quality (`LOW`, `MEDIUM`, `HIGH`, `ULTRA`) and DSM, DTM, KMZ, and 3D mesh toggles.

- **Stage Monitoring, ETA Estimator & Live Hardware Metrics**
  - Monotonic progress indicator (0%–100%) with 6 stage bars (`Photos`, `Features`, `SfM`, `Dense`, `DEM`, `Ortho`).
  - **ETA Estimator**: remaining-time estimation calibrated by ODM stage weights, live speed calibration, and local history (`eta_history.json`).
  - Real-time hardware telemetry during processing: NVIDIA GPU load, VRAM, system RAM, and free disk space.
  - Live log viewer (`LogView`) with ANSI stripping, level filters (`All`, `Warnings`, `Errors`), filtered clipboard copy, and `.txt` export.
  - Windows taskbar flash and toast notification when processing finishes or fails in the background.

- **Results Analysis (Post-Processing)**
  - **Coordinates** (*Koordinat*): converts the orthophoto, DSM, DTM, and point cloud to DGN95 / TM-3, WGS 84 / UTM, or any other EPSG code. The zone matching the project location is suggested automatically, and the app warns and asks for confirmation when the selected zone does not match.
  - **Contours** (*Kontur*): contour lines from the DTM or DSM with adjustable interval, index lines, and smoothing; exports to DXF, SHP, GeoJSON, KML, and GPKG.
  - **Spot heights** (*Titik Tinggi*): regularly spaced elevation points from the DTM or DSM; exports to DXF and CSV.
  - **EGM2008 geoid**: optional conversion of ellipsoidal heights to heights above the geoid for the DSM, DTM, point cloud, contours, and spot heights.
  - **Quality summary** (*Ringkasan Kualitas*): photos used, GSD, covered area, and reprojection, GPS, and GCP errors, with a button that opens the ODM PDF report.
  - Runs inside the ODM image you already have (ODM 3.5.x and 3.6.x). Original ODM files are left unchanged; outputs are saved under `<project>/odm_studio/`.

- **System Diagnostics & First-Run Wizard**
  - Automatic first-run setup wizard when no workspace folder is configured.
  - Checks Docker Engine, NVIDIA GPU (CUDA) support, `opendronemap/odm:gpu` image availability, and free disk space (>= 20 GB recommended).

- **Safe Stop & Auto-Shutdown Guard**
  - Graceful container termination (`docker stop -t 15` followed by `docker kill` on timeout).
  - Optional PC auto-shutdown after 100% successful completion and KMZ conversion (toggleable even while running), protected by a 60-second countdown banner and cancel button (`shutdown /a`).

- **Anonymous Bug / Benchmark Reporting**
  - Available from the Failure screen (**Kirim Laporan Bug**), Completion screen (**Kirim Benchmark**), and Credits page.
  - Automatically redacts local paths, usernames, hostnames, project names, private IPs, and emails. Displays the full JSON preview with a copy button; nothing is sent until you explicitly click Send.
  - Sends app version, system summary (OS, CPU count, RAM/VRAM, CPU/GPU mode), benchmark metrics (preset, photo count, duration, last stage), and up to 150 log lines over HTTPS. The relay endpoint can be overridden via `report_relay_url` in `config.json` or the `ODM_REPORT_RELAY_URL` environment variable.

- **WebODM Server Integration & WSL Memory Cleanup**
  - Launch and monitor a local WebODM server (`localhost:8000`) with automatic path detection and live log output.
  - One-click RAM cleanup via `wsl --shutdown`.

---

## Download & Quick Start

ODM Studio Pro is distributed as a **single portable `ODM_Studio.exe`** (no installer, no uninstaller):

1. Install **Docker Desktop (WSL2)**. See [PANDUAN_SETUP_DOCKER.md](PANDUAN_SETUP_DOCKER.md) for setup steps.
2. Download `ODM_Studio.exe` from the GitHub **Releases** page.
3. Place it in its own folder (e.g. `D:\Apps\ODM Studio\ODM_Studio.exe`) and run it.
4. *(Optional)* Create Desktop or Start Menu shortcuts from **Settings → Windows Shortcuts**.

To uninstall, simply delete `ODM_Studio.exe` and any shortcuts you created.

### Using Results Analysis

1. Finish an ODM run. For bare-earth contours, enable the **DTM** output.
2. Click **Analisis Hasil** on the completion screen or in the sidebar, then select the project.
3. Pick a tool, **Koordinat** (Coordinates), **Kontur** (Contours), or **Titik Tinggi** (Spot Heights), set the coordinate system and output formats, then click **Jalankan** (Run).
4. Click **Buka Folder Hasil** (Open Results Folder) to see the files.

> **Accuracy notes**
> - WGS 84 to DGN95 conversion uses built-in parameters with roughly 1 m accuracy. For centimeter-level accuracy, use GCPs in the target coordinate system.
> - EGM2008 geoid correction needs internet the first time it is used in each project.
> - Do not enable geoid correction when the project's GCP heights are already above the geoid (orthometric).

---

## Project Architecture

Built with clean separation of concerns between pure-Python logic modules and the PySide6 UI layer:

```text
ODM_Studio_App/
├── app_qt.py                 # Main PySide6 entrypoint (supports --demo & --screenshot)
├── batch_queue.py            # Sequential multi-project batch queue manager
├── config.py                 # Portable config, config.json I/O, theme, & path detection
├── eta_estimator.py          # Stage-weighted ETA estimator & local history
├── koordinat.py              # Indonesian CRS catalog (TM-3/UTM), zone suggestion, & EPSG validation
├── laporan_kualitas.py       # Quality summary parser for stats.json, bounds GeoJSON, & report.pdf
├── log_parser.py             # Pure functions: ANSI stripping & ODM stage progress parser
├── odm_engine.py             # Docker CLI orchestration, streaming runner, & diagnostics
├── photo_validator.py        # Pre-flight dataset validation (count, EXIF GPS, resolution, duplicates)
├── postproc.py               # Post-processing Docker orchestration & ODM image capability check
├── postproc_scripts/         # In-container GDAL/NumPy/pyproj/PDAL scripts
├── projects.py               # Project folder management, status, & Google Earth KMZ converter
├── report_sanitizer.py       # Anonymous log/benchmark sanitizer & HTTPS report sender
├── system_monitor.py         # Background GPU/VRAM (nvidia-smi), RAM, & Disk monitor
├── ui/                       # PySide6 UI package
│   ├── main_window.py        # Main window, collapsible sidebar, & cross-page sync
│   ├── theme.py              # Dark/Light theme tokens, WCAG contrast checks, & QSS
│   ├── widgets.py            # Custom widgets (Card, StepBar, LogView, ToggleSwitch, etc.)
│   ├── icons.py              # Dynamic theme-aware 1.8px stroke SVG icon renderer
│   ├── first_run_wizard.py   # First-run workspace setup & system prerequisite check dialog
│   ├── report_dialog.py      # Bug/benchmark report preview & submission dialog
│   └── pages/                # Feature pages
│       ├── projects_page.py  # Project list & new project creation
│       ├── process_page.py   # ODM processing page (5-state machine)
│       ├── analysis_page.py  # Results Analysis page (Coordinates, Contours, Spot Heights, & quality)
│       ├── webodm_page.py    # WebODM server manager & live logs
│       ├── settings_page.py  # Directory settings, diagnostics, theme, & shortcuts
│       ├── colab_page.py     # ODM Colab Studio info page & project link
│       └── credits_page.py   # Developer info & OpenDroneMap GPLv3 attribution
├── shortcuts.py              # Desktop/Start Menu shortcut generator for portable builds
├── version.py                # Single source of truth for app version
├── ODM_Studio.spec           # PyInstaller spec for standalone executable (.exe)
├── build.bat                 # Portable executable build script (dist/ODM_Studio.exe)
├── run_dev.bat               # Quick development launcher
├── run_demo.bat              # Interactive demo launcher (no Docker required)
├── requirements.txt          # Runtime dependencies
├── requirements-dev.txt      # Development/test dependencies (pytest)
├── _legacy/                  # Archived legacy UIs (odm_studio_v1.py, odm_studio_v2.py)
└── tests/                    # Automated offscreen test suite
```

---

## Running from Source

### 1. Prerequisites
- Windows 10/11 (64-bit)
- Python 3.10+
- [Docker Desktop](https://www.docker.com/products/docker-desktop/) with WSL2 backend
- NVIDIA GPU (recommended). Without an NVIDIA GPU, the app automatically uses the CPU image `opendronemap/odm:latest`; with NVIDIA, it uses `opendronemap/odm:gpu`.
- [Git for Windows](https://git-scm.com/download/win) — only required if using WebODM (`sh` is needed to run `webodm.sh`).

### 2. Install Dependencies
```bash
pip install -r requirements.txt
pip install -r requirements-dev.txt
```

### 3. Run the App
```bash
python app_qt.py
```
To run in interactive demo mode without Docker:
```bash
python app_qt.py --demo
```

### 4. Run Automated Tests
```bash
set QT_QPA_PLATFORM=offscreen
python -m pytest -v
```

---

## Building the Standalone Executable (.exe)

ODM Studio Pro is released **only as a single portable `ODM_Studio.exe`**. To build it locally:

```bash
build.bat
```
or directly via `pyinstaller ODM_Studio.spec --noconfirm`. Output is written to `dist/ODM_Studio.exe`.

---

## Roadmap

- [x] Modern PySide6 UI with Dark and Light themes.
- [x] Portable single-file `.exe` release with Desktop and Start Menu shortcut creation.
- [x] Multi-project Batch Queue Processing.
- [x] Stage-calibrated ETA Estimator.
- [x] Anonymous in-app bug and benchmark reporting.
- [x] Results Analysis post-processing (CRS reprojection + EGM2008, contours, spot heights, and quality summary).
- [x] Warning when the selected coordinate zone does not match the project location.

---

## License & Credits

Copyright © 2026 [Akut Wibowo](https://akutwibowo.com).

This project uses the [OpenDroneMap](https://www.opendronemap.org/) photogrammetry engine and [PySide6 (Qt for Python)](https://wiki.qt.io/Qt_for_Python).  
Distributed under the **GNU General Public License v3.0 (GPL-3.0)**.  
See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for bundled third-party components, [CHANGELOG.md](CHANGELOG.md) for release history, and [CONTRIBUTING.md](CONTRIBUTING.md) for contribution guidelines.

ODM Studio Pro is an independent project and is not affiliated with OpenDroneMap.
