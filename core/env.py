"""Environment passed to integrations: registry, well-known folders, drives.

Integrations never touch os.environ or winreg directly, so each one can be tested in isolation.
"""
from __future__ import annotations

import os
import string
import sys
from dataclasses import dataclass, field
from pathlib import Path

from core.registry import Registry, default_registry


def _drives() -> list:
    if sys.platform != "win32":
        return []
    import ctypes
    mask = ctypes.windll.kernel32.GetLogicalDrives()
    out = []
    for i, letter in enumerate(string.ascii_uppercase):
        if mask & (1 << i):
            root = f"{letter}:\\"
            # 3 = fixed disk, 2 = removable (external HDD/SSD often reports one of these)
            t = ctypes.windll.kernel32.GetDriveTypeW(root)
            if t in (2, 3):
                out.append(root)
    return out


@dataclass
class ScanEnv:
    registry: Registry
    program_data: Path
    program_files: Path
    program_files_x86: Path
    appdata: Path
    local_appdata: Path
    drives: list = field(default_factory=list)

    @classmethod
    def system(cls) -> "ScanEnv":
        e = os.environ
        return cls(
            registry=default_registry(),
            program_data=Path(e.get("ProgramData", r"C:\ProgramData")),
            program_files=Path(e.get("ProgramFiles", r"C:\Program Files")),
            program_files_x86=Path(e.get("ProgramFiles(x86)", r"C:\Program Files (x86)")),
            appdata=Path(e.get("APPDATA", str(Path.home()))),
            local_appdata=Path(e.get("LOCALAPPDATA", str(Path.home()))),
            drives=_drives(),
        )
