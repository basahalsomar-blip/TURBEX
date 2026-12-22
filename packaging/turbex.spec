# PyInstaller spec for TURBEX  (build:  pyinstaller packaging/turbex.spec)
from pathlib import Path

root = Path(SPECPATH).parent
icon = root / "assets" / "turbex.ico"

a = Analysis(
    [str(root / "main.py")],
    pathex=[str(root)],
    datas=[(str(root / "assets"), "assets")],
    hiddenimports=["PySide6.QtSvg", "PySide6.QtNetwork"],
    excludes=["tkinter", "pytest", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore",
              "PySide6.QtQuick", "PySide6.QtQml", "PySide6.QtMultimedia", "PySide6.QtPdf", "PySide6.QtCharts",
              "PySide6.QtDataVisualization", "PySide6.QtGraphs"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="TURBEX",
    icon=str(icon) if icon.exists() else None,
    console=False,
    version=str(root / "packaging" / "version_info.txt") if (root / "packaging" / "version_info.txt").exists() else None,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="TURBEX")
