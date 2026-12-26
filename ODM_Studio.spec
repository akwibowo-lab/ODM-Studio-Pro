# -*- mode: python ; coding: utf-8 -*-

datas = [
    ('assets', 'assets'),
    ('postproc_scripts/*.py', 'postproc_scripts'),
]
binaries = []
hiddenimports = [
    'config',
    'version',
    'log_parser',
    'odm_engine',
    'postproc',
    'koordinat',
    'laporan_kualitas',
    'batch_queue',
    'shortcuts',
    'photo_validator',
    'eta_estimator',
    'projects',
    'system_monitor',
    'report_sanitizer',
    'ui',
    'ui.main_window',
    'ui.theme',
    'ui.widgets',
    'ui.icons',
    'ui.first_run_wizard',
    'ui.report_dialog',
    'ui.pages',
    'ui.pages.projects_page',
    'ui.pages.process_page',
    'ui.pages.analysis_page',
    'ui.pages.webodm_page',
    'ui.pages.settings_page',
    'ui.pages.colab_page',
    'ui.pages.credits_page',
    'PySide6.QtSvg',
]


a = Analysis(
    ['app_qt.py'],
    pathex=['.'],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['customtkinter', 'tkinter'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='ODM_Studio',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='assets/logo.ico',
)
