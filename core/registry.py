"""Read-only access to the Windows registry, behind an interface tests can fake."""
from __future__ import annotations

import logging
import sys
from typing import Any, Optional

log = logging.getLogger(__name__)

UNINSTALL_PATHS = [
    ("HKLM", r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    ("HKLM", r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
    ("HKCU", r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
]


class Registry:
    """Interface. All methods return None/[]/{} when a key does not exist."""

    def get(self, hive: str, path: str, name: str) -> Optional[Any]:
        return self.values(hive, path).get(name)

    def values(self, hive: str, path: str) -> dict:
        raise NotImplementedError

    def subkeys(self, hive: str, path: str) -> list:
        raise NotImplementedError

    def uninstall_entries(self) -> list:
        """All Add/Remove Programs entries, each a dict with '_key' and '_hive' added."""
        out = []
        for hive, base in UNINSTALL_PATHS:
            for sk in self.subkeys(hive, base):
                vals = self.values(hive, base + "\\" + sk)
                if vals:
                    vals = dict(vals)
                    vals["_key"] = sk
                    vals["_hive"] = hive
                    out.append(vals)
        return out


class WinRegistry(Registry):
    def __init__(self):
        import winreg  # noqa: only on Windows
        self._w = winreg
        self._hives = {"HKLM": winreg.HKEY_LOCAL_MACHINE, "HKCU": winreg.HKEY_CURRENT_USER,
                       "HKCR": winreg.HKEY_CLASSES_ROOT}

    def _open(self, hive, path):
        w = self._w
        try:
            return w.OpenKey(self._hives[hive], path, 0, w.KEY_READ | w.KEY_WOW64_64KEY)
        except OSError:
            return None

    def values(self, hive, path):
        k = self._open(hive, path)
        if k is None:
            return {}
        out = {}
        try:
            i = 0
            while True:
                try:
                    name, val, _ = self._w.EnumValue(k, i)
                except OSError:
                    break
                out[name] = val
                i += 1
        finally:
            k.Close()
        return out

    def subkeys(self, hive, path):
        k = self._open(hive, path)
        if k is None:
            return []
        out = []
        try:
            i = 0
            while True:
                try:
                    out.append(self._w.EnumKey(k, i))
                except OSError:
                    break
                i += 1
        finally:
            k.Close()
        return out


class FakeRegistry(Registry):
    """In-memory registry for tests: {("HKLM", r"path\\to\\key"): {"Value": data}}."""

    def __init__(self, data: Optional[dict] = None):
        self.data = {(h, p.lower()): v for (h, p), v in (data or {}).items()}

    def values(self, hive, path):
        return dict(self.data.get((hive, path.lower()), {}))

    def subkeys(self, hive, path):
        prefix = path.lower().rstrip("\\") + "\\"
        seen, out = set(), []
        for (h, p), _ in self.data.items():
            if h == hive and p.startswith(prefix):
                part = p[len(prefix):].split("\\")[0]
                if part not in seen:
                    seen.add(part)
                    # recover original casing is not needed for tests
                    out.append(part)
        return out


def default_registry() -> Registry:
    if sys.platform == "win32":
        return WinRegistry()
    return FakeRegistry()
