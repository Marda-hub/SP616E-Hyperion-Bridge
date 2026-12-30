# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller specification for SP616E Bridge single-file Windows executable."""

from PyInstaller.utils.hooks import collect_data_files

ctk_datas = collect_data_files("customtkinter")

a = Analysis(
    ["src/run_bridge.py"],
    pathex=["src"],
    binaries=[],
    datas=[("assets/app.ico", "assets")] + ctk_datas,
    hiddenimports=["pystray._win32"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter.test",
        "unittest",
        "pydoc",
        "http",
        "xmlrpc",
        "ftplib",
        "smtplib",
        "telnetlib",
        "webbrowser",
        "PIL.ImageMath",
        "PIL._imagingmath",
    ],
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
    name="SP616EBridge",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="assets/app.ico",
)
