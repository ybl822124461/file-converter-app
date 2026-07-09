# -*- mode: python ; coding: utf-8 -*-

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules


block_cipher = None

pypdfium2_datas = collect_data_files("pypdfium2")
pypdfium2_binaries = collect_dynamic_libs("pypdfium2")
pypdfium2_hiddenimports = collect_submodules("pypdfium2")

a = Analysis(
    ["desktop.py"],
    pathex=[],
    binaries=pypdfium2_binaries,
    datas=[
        ("app/static", "app/static"),
        *pypdfium2_datas,
    ],
    hiddenimports=[
        "app.main",
        "app.db",
        "app.previews",
        "app.converters.image",
        "app.converters.pdf",
        "app.converters.registry",
        "app.converters.types",
        *pypdfium2_hiddenimports,
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="FileConverter",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="FileConverter",
)
