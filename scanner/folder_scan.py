"""Scan user-chosen folders for standalone games (DRM-free, portable, emulators...).

Each direct sub-folder of a chosen folder is treated as one candidate game; its main executable
is guessed. Results are *candidates* the user confirms - nothing is added silently, because an
arbitrary folder may contain tools that are not games.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from integrations.base import find_main_exe

log = logging.getLogger(__name__)
_SKIP_DIRS = {"steamapps", "steam", "epic games", "windowsapps", "common files", "microsoft", "windows",
              "xboxgames", "$recycle.bin", "system volume information", "redist", "_commonredist", "directx"}


@dataclass
class Candidate:
    title: str
    folder: str
    executable: str


def _pretty(name: str) -> str:
    name = re.sub(r"[_\.]+", " ", name)
    name = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name)
    return re.sub(r"\s+", " ", name).strip()


def scan_folders(folders: Iterable[str], known_paths: Iterable[str] = ()) -> list:
    known = {str(Path(p)).lower().rstrip("\\") for p in known_paths if p}
    out = []
    for f in folders:
        root = Path(f)
        if not root.is_dir():
            log.info("scan folder not available: %s", f)
            continue
        subs = [d for d in root.iterdir() if d.is_dir()] if not list(root.glob("*.exe")) else [root]
        for d in subs:
            if d.name.lower() in _SKIP_DIRS or d.name.startswith("."):
                continue
            if str(d).lower().rstrip("\\") in known:
                continue
            try:
                exe = find_main_exe(str(d), d.name)
            except OSError:
                continue
            if exe:
                out.append(Candidate(title=_pretty(d.name), folder=str(d), executable=exe))
    return out
