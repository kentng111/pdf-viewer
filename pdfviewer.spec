# PyInstaller 設定: build.bat から使う（フォルダ形式 = 起動が速い）
# -*- mode: python ; coding: utf-8 -*-

# 使わない Qt モジュールを除外してサイズを減らす
EXCLUDES = [
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtQml",
    "PySide6.QtQuick", "PySide6.QtMultimedia", "PySide6.Qt3DCore",
    "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtPdf",
    "tkinter", "unittest", "pytest",
]

from PyInstaller.utils.hooks import collect_data_files, collect_submodules
SIGN_MODULES = (collect_submodules("pyhanko") + collect_submodules("pyhanko_certvalidator")
                + collect_submodules("asn1crypto") + collect_submodules("oscrypto"))
SIGN_DATA = collect_data_files("pyhanko") + collect_data_files("pyhanko_certvalidator")

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=[],
    datas=[("vendor/tesseract/tessdata", "tessdata"),   # 文字認識（OCR）の言語データ
           ("assets/PdfThumb.dll", ".")] + SIGN_DATA,    # エクスプローラーのサムネイル（shellthumb\build.bat で作る）
    hiddenimports=SIGN_MODULES,
    excludes=EXCLUDES,
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="PDF1",
    icon="assets/app.ico",
    version="build/version_info.txt",  # build.bat が tools/make_version_info.py で作る
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="PDF1")
