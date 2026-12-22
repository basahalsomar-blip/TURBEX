"""Where TURBEX keeps its data. Set TURBEX_HOME to override (used by tests)."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def data_dir() -> Path:
    override = os.environ.get("TURBEX_HOME")
    base = Path(override) if override else Path(os.environ.get("APPDATA", Path.home())) / "TURBEX"
    base.mkdir(parents=True, exist_ok=True)
    return base


def sub(name: str) -> Path:
    p = data_dir() / name
    p.mkdir(parents=True, exist_ok=True)
    return p


def db_path() -> Path:
    return data_dir() / "turbex.db"


def covers_dir() -> Path:
    return sub("covers")


def logs_dir() -> Path:
    return sub("logs")


def plugins_dir() -> Path:
    return sub("plugins")


def backups_dir() -> Path:
    return sub("backups")


def resource_root() -> Path:
    """Folder that holds assets/ and themes/ (works for source runs and PyInstaller builds)."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent


def asset(name: str) -> Path:
    return resource_root() / "assets" / name
