# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for portable art-free HoMM3QuestInstaller.exe (--onedir)."""

a = Analysis(
    ["run_installer.py"],
    pathex=["src"],
    binaries=[],
    datas=[
        ("projects/HoMM3BladeQuest.project.json", "projects"),
        ("projects/HoMM3AllFactions.project.json", "projects"),
    ],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineWidgets",
        "PySide6.QtWebEngineQuick",
        "PySide6.Qt3DCore",
        "PySide6.Qt3DRender",
        "PySide6.QtMultimedia",
        "PySide6.QtQuick",
        "PySide6.QtQml",
        "PySide6.QtCharts",
        "PySide6.QtSql",
        "PySide6.QtNetwork",
        "PySide6.QtPdf",
        "PySide6.QtTest",
        "tkinter",
    ],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="HoMM3QuestInstaller",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="HoMM3QuestInstaller",
)
