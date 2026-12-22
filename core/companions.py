"""Apps by the same developer shown inside TURBEX ("From the same developer").

TURBEX only detects them (Add/Remove Programs entry, then their default install folder) and
starts them. When one is not installed, TURBEX opens its official GitHub Releases page so the
user downloads it there.
"""
from __future__ import annotations

import os
import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from core.registry import Registry


@dataclass(frozen=True)
class Companion:
    id: str
    name: str
    repo: str
    exe_name: str
    uninstall_key: str
    default_rel: str            # folder under %LOCALAPPDATA%
    desc_en: str
    desc_ar: str

    @property
    def page(self) -> str:
        return f"https://github.com/{self.repo}/releases/latest"


COMPANIONS = [
    Companion(
        id="tweakermaker", name="Tweaker Maker", repo="tmesa-dev/TweakerMaker",
        exe_name="TweakerMaker.exe", uninstall_key="TweakerMaker", default_rel=r"Programs\TweakerMaker",
        desc_en="Scan and tune Windows safely: gaming, performance and privacy tweaks, each previewed and reversible.",
        desc_ar="افحص Windows وحسّنه بأمان: تويكات للألعاب والأداء والخصوصية، كل تغيير تراه قبل تطبيقه وتقدر تتراجع عنه.",
    ),
]


def _exe_from(value: str, exe_name: str) -> Optional[str]:
    """Pull an exe path out of DisplayIcon / UninstallString style values."""
    if not value:
        return None
    v = value.strip()
    try:
        first = shlex.split(v, posix=False)[0].strip('"')
    except ValueError:
        first = v.strip('"')
    first = first.split(",")[0].strip('"')
    if first.lower().endswith(exe_name.lower()):
        return first
    return None


def find(c: Companion, registry: Registry, local_appdata: Optional[str] = None) -> Optional[str]:
    """Path to the installed exe, or None."""
    for e in registry.uninstall_entries():
        if e.get("_key", "").lower() != c.uninstall_key.lower() and \
                str(e.get("DisplayName", "")).lower() != c.name.lower():
            continue
        cands = [_exe_from(str(e.get("DisplayIcon", "")), c.exe_name),
                 _exe_from(str(e.get("UninstallString", "")), c.exe_name)]
        loc = e.get("InstallLocation")
        if loc:
            cands.append(str(Path(str(loc)) / c.exe_name))
        for p in cands:
            if p and Path(p).is_file():
                return p
    base = local_appdata or os.environ.get("LOCALAPPDATA", "")
    if base:
        p = Path(base) / c.default_rel / c.exe_name
        if p.is_file():
            return str(p)
    return None
