"""Integration module contract.

Every platform (built-in or plugin) implements `Integration`. An integration:
  * detects whether its client is installed            -> is_available()
  * discovers installed games from local metadata      -> discover()
  * knows the official way to launch a game            -> launch_plan()
  * knows the store / install / uninstall entry points -> store_target(), uninstall_plan()

Integrations only read local files and the registry, and use URI schemes or command lines the
platform documents or ships for that purpose. They never handle credentials or bypass DRM.
"""
from __future__ import annotations

import os
import shlex
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional
from urllib.parse import quote

from core.env import ScanEnv
from core.models import DiscoveredGame, GameSettings, LaunchPlan, SourceRecord


class IntegrationError(Exception):
    """Raised with a user-readable message when a launch/operation cannot be performed."""


class Integration(ABC):
    id: str = ""
    name: str = ""
    color: str = "#888888"     # brand-ish badge colour
    priority: int = 50         # lower = preferred when a game exists on several platforms
    client_required: bool = False   # True when games can only be started through the client
    store_search_url: Optional[str] = None   # e.g. "https://store.example.com/search?q={q}"

    # -- detection --------------------------------------------------------------------
    @abstractmethod
    def is_available(self, env: ScanEnv) -> bool:
        """True when the platform client (or its game metadata) is present on this PC."""

    @abstractmethod
    def discover(self, env: ScanEnv) -> list:
        """Return DiscoveredGame entries for games installed through this platform."""

    def client_path(self, env: ScanEnv) -> Optional[str]:
        return None

    # -- actions ----------------------------------------------------------------------
    @abstractmethod
    def launch_plan(self, src: SourceRecord, settings: GameSettings, env: ScanEnv) -> LaunchPlan:
        ...

    def store_target(self, src: SourceRecord, title: str) -> Optional[str]:
        """URI/URL for the game's store page (or a store search when there is no direct link)."""
        if self.store_search_url:
            return self.store_search_url.format(q=quote(title))
        return None

    def install_target(self, src: SourceRecord, title: str) -> Optional[str]:
        """URI that starts installation in the platform client, if the platform offers one."""
        return None

    def uninstall_plan(self, src: SourceRecord) -> Optional[LaunchPlan]:
        """Run the platform's own uninstaller. None when no safe method is known."""
        if src.uninstall_cmd:
            return command_line_plan(src.uninstall_cmd)
        return None

    # -- helpers ----------------------------------------------------------------------
    def direct_plan(self, src: SourceRecord, settings: GameSettings) -> LaunchPlan:
        exe = settings.custom_exe or src.executable
        if not exe:
            raise IntegrationError("no_executable")
        if not Path(exe).exists():
            raise IntegrationError("exe_missing")
        return LaunchPlan(kind="exe", target=exe, args=split_args(settings.launch_args),
                          cwd=str(Path(exe).parent), track_dirs=_dirs(src.install_path, str(Path(exe).parent)))


def split_args(s: str) -> list:
    """Split a Windows-style argument string. Backslashes are kept literally (paths), and the
    quotes that group a token are removed - subprocess re-quotes each argument as needed."""
    if not s or not s.strip():
        return []
    if os.name == "nt":
        return _win_argv(s)
    try:
        toks = shlex.split(s, posix=False)
    except ValueError:
        toks = s.split()
    out = []
    for t in toks:
        if len(t) >= 2 and t[0] == t[-1] and t[0] in "\"'":
            t = t[1:-1]
        elif '="' in t and t.endswith('"'):   # --opt="a b"  ->  --opt=a b
            t = t.replace('="', "=", 1)[:-1]
        out.append(t)
    return out


def _win_argv(s: str) -> list:
    """Split exactly like Windows does (CommandLineToArgvW), so list2cmdline round-trips."""
    import ctypes
    from ctypes import wintypes
    f = ctypes.windll.shell32.CommandLineToArgvW
    f.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)]
    f.restype = ctypes.POINTER(wintypes.LPWSTR)
    n = ctypes.c_int()
    # a dummy program name first: argv[0] has special parsing rules
    argv = f("x " + s, ctypes.byref(n))
    if not argv:
        return s.split()
    try:
        return [argv[i] for i in range(1, n.value)]
    finally:
        ctypes.windll.kernel32.LocalFree(argv)


def _dirs(*paths) -> list:
    out = []
    for p in paths:
        if p and p not in out:
            out.append(p)
    return out


def command_line_plan(cmd: str) -> LaunchPlan:
    """Turn a registry command line (e.g. UninstallString) into an exe plan."""
    cmd = cmd.strip()
    if cmd.startswith('"'):
        end = cmd.find('"', 1)
        exe, rest = cmd[1:end], cmd[end + 1:]
    else:
        low = cmd.lower()
        idx = low.find(".exe")
        if idx == -1:
            exe, rest = cmd, ""
        else:
            exe, rest = cmd[: idx + 4], cmd[idx + 4:]
    return LaunchPlan(kind="exe", target=os.path.expandvars(exe), args=split_args(rest.strip()),
                      cwd=str(Path(exe).parent) if Path(exe).parent.exists() else None)


def find_main_exe(folder: str, hint: str = "") -> Optional[str]:
    """Best-effort guess of a game's main executable inside its folder (2 levels deep)."""
    root = Path(folder)
    if not root.is_dir():
        return None
    bad = ("unins", "setup", "install", "redist", "vcredist", "dxsetup", "crash", "report", "helper",
           "update", "patch", "config", "launcherpatcher", "easyanticheat", "be_service", "battleye",
           "dotnet", "ue4prereq", "cleanup", "touchup", "activation", "cefprocess", "webhelper")
    cands = []
    for depth_glob in ("*.exe", "*/*.exe", "*/*/*.exe"):
        for p in root.glob(depth_glob):
            n = p.name.lower()
            if any(b in n for b in bad):
                continue
            try:
                size = p.stat().st_size
            except OSError:
                continue
            score = size
            stem = n[:-4]
            h = hint.lower().replace(" ", "")
            if h and (stem.replace(" ", "") in h or h in stem.replace(" ", "")):
                score *= 4
            if "shipping" in n or "win64" in str(p).lower():
                score *= 2
            cands.append((score, str(p)))
        if cands:
            break
    if not cands:
        return None
    cands.sort(reverse=True)
    return cands[0][1]
