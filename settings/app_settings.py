"""Typed access to TURBEX's own settings (stored in the SQLite settings table)."""
from __future__ import annotations

import logging
import sys
from pathlib import Path

from database.db import Database

log = logging.getLogger(__name__)

DEFAULTS = {
    "language": "en",             # en | ar
    "theme": "dark",              # dark | midnight | light
    "accent": "#7c5cff",
    "scan_folders": [],
    "scan_on_start": True,
    "disabled_integrations": [],
    "start_with_windows": False,
    "minimize_to_tray": True,     # closing the window keeps TURBEX in the tray
    "start_minimized": False,
    "on_game_launch": "minimize",  # nothing | minimize | tray
    "notify_session_end": True,
    "notify_scan_done": True,
    "covers_network": True,       # download covers from Steam's public CDN
    "covers_title_search": True,  # look up non-Steam titles on Steam store search (sends titles to Steam)
    "trusted_plugins": {},
    "card_size": 180,
    "auto_update_check": True,
    "update_repo": "",            # empty -> app.version.GITHUB_REPO
    "last_update_check": 0,
    "skipped_version": "",
    # Game Boost (core/boost.py)
    "boost_enabled": True,          # master switch
    "boost_default_profile": "balanced",   # games with no known need ("auto" and no suggestion)
    "boost_bg_apps": [],            # process names closed by the "fps" profile while playing
    "boost_reopen_bg": True,
    "boost_backup": {},
    "boost_power_restore": None,
}

ACCENTS = ["#7c5cff", "#00d1ff", "#ff3d71", "#00e096", "#ffaa00", "#ff6b35", "#e040fb", "#4d7cff"]


class AppSettings:
    def __init__(self, db: Database):
        self.db = db

    def get(self, key):
        return self.db.get_setting(key, DEFAULTS.get(key))

    def set(self, key, value):
        self.db.set_setting(key, value)
        if key == "start_with_windows":
            set_autostart(bool(value))

    def reset(self):
        self.db.clear_settings()
        set_autostart(False)


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _launch_command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --minimized'
    exe = Path(sys.executable)
    pyw = exe.with_name("pythonw.exe")
    main = Path(__file__).resolve().parent.parent / "main.py"
    return f'"{pyw if pyw.exists() else exe}" "{main}" --minimized'


def set_autostart(enabled: bool) -> bool:
    if sys.platform != "win32":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if enabled:
                winreg.SetValueEx(k, "TURBEX", 0, winreg.REG_SZ, _launch_command())
            else:
                try:
                    winreg.DeleteValue(k, "TURBEX")
                except FileNotFoundError:
                    pass
        return True
    except OSError as e:
        log.error("autostart change failed: %s", e)
        return False
