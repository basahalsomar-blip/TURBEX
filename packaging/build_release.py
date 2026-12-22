"""Build TURBEX.exe (PyInstaller) and Setup.exe (Inno Setup) + Setup.exe.sha256.

    python packaging/build_release.py [--dist DIR] [--work DIR] [--no-installer]

Used by build.ps1 locally and by .github/workflows/release.yml on GitHub.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.version import GITHUB_REPO, __version__  # noqa: E402

VERSION_INFO = """VSVersionInfo(
  ffi=FixedFileInfo(filevers=({v4}), prodvers=({v4}), mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'TURBEX'),
      StringStruct('FileDescription', 'TURBEX - Universal Gaming Launcher'),
      StringStruct('FileVersion', '{v}'),
      StringStruct('InternalName', 'TURBEX'),
      StringStruct('OriginalFilename', 'TURBEX.exe'),
      StringStruct('ProductName', 'TURBEX'),
      StringStruct('ProductVersion', '{v}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])]
)
"""


def find_iscc() -> str | None:
    for c in (shutil.which("iscc"),
              os.path.expandvars(r"%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"),
              os.path.expandvars(r"%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"),
              os.path.expandvars(r"%ProgramFiles%\Inno Setup 6\ISCC.exe")):
        if c and Path(c).exists():
            return c
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dist", default=str(ROOT / "dist"))
    ap.add_argument("--work", default=str(ROOT / "build"))
    ap.add_argument("--no-installer", action="store_true")
    a = ap.parse_args()
    dist, work = Path(a.dist), Path(a.work)
    v = __version__
    nums = [int(x) for x in v.split("-")[0].split(".")][:3] + [0]
    (ROOT / "packaging" / "version_info.txt").write_text(
        VERSION_INFO.format(v=v, v4=", ".join(map(str, nums[:4]))), encoding="utf-8")

    subprocess.check_call([sys.executable, str(ROOT / "packaging" / "make_icon.py")])
    subprocess.check_call([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN",
                           "--distpath", str(dist), "--workpath", str(work), str(ROOT / "packaging" / "turbex.spec")])
    print("built", dist / "TURBEX" / "TURBEX.exe")
    if a.no_installer:
        return
    iscc = find_iscc()
    if not iscc:
        sys.exit("Inno Setup 6 (ISCC.exe) not found - install it: winget install JRSoftware.InnoSetup")
    subprocess.check_call([iscc, "/Q", f"/DAppVersion={v}", f"/DRepo={GITHUB_REPO}",
                           f"/DSourceDir={dist / 'TURBEX'}", f"/DOutDir={dist}",
                           str(ROOT / "packaging" / "turbex.iss")])
    setup = dist / "Setup.exe"
    digest = hashlib.sha256(setup.read_bytes()).hexdigest()
    (dist / "Setup.exe.sha256").write_text(f"{digest}  Setup.exe\n", encoding="utf-8")
    print("built", setup, digest)


if __name__ == "__main__":
    main()
