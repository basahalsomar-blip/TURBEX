"""Installed programs: list (Add/Remove Programs entries), updates (winget) and uninstall.

Listing reads the same registry entries as Settings > Apps. Updates use winget, Windows' own
package manager; uninstall starts the program's own uninstaller, exactly like Settings does.
"""
from __future__ import annotations

import logging
import re
import shlex
import subprocess
import sys
from dataclasses import dataclass
from typing import Optional

from core.registry import Registry, default_registry

log = logging.getLogger(__name__)
_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


@dataclass
class Program:
    key: str
    name: str
    version: str = ""
    publisher: str = ""
    installed: str = ""            # YYYY-MM-DD
    size_kb: int = 0
    uninstall: str = ""
    hive: str = ""
    update_id: str = ""            # winget id when an update is available
    update_to: str = ""


@dataclass
class Upgrade:
    name: str
    id: str
    version: str
    available: str
    source: str = ""


_KB = re.compile(r"\bKB\d{6,}\b")


def list_programs(registry: Optional[Registry] = None) -> list:
    reg = registry or default_registry()
    seen, out = set(), []
    for e in reg.uninstall_entries():
        name = str(e.get("DisplayName") or "").strip()
        if not name or int(e.get("SystemComponent") or 0) == 1 or e.get("ParentKeyName") or \
                str(e.get("ReleaseType") or "").lower() in ("update", "hotfix", "security update") or _KB.search(name):
            continue
        unins = str(e.get("UninstallString") or "").strip()
        if not unins:
            continue
        ver = str(e.get("DisplayVersion") or "").strip()
        sig = (name.lower(), ver)
        if sig in seen:
            continue
        seen.add(sig)
        date = str(e.get("InstallDate") or "")
        if re.fullmatch(r"\d{8}", date):
            date = f"{date[:4]}-{date[4:6]}-{date[6:]}"
        else:
            date = ""
        try:
            size = int(e.get("EstimatedSize") or 0)
        except (TypeError, ValueError):
            size = 0
        out.append(Program(key=str(e.get("_key", "")), name=name, version=ver,
                           publisher=str(e.get("Publisher") or "").strip(), installed=date, size_kb=size,
                           uninstall=unins, hive=str(e.get("_hive", ""))))
    out.sort(key=lambda p: p.name.lower())
    return out


# ------------------------------------------------------------------ winget
def _winget(args: list, timeout=180) -> subprocess.CompletedProcess:
    return subprocess.run(["winget"] + args + ["--accept-source-agreements", "--disable-interactivity"],
                          capture_output=True, text=True, encoding="utf-8", errors="replace",
                          creationflags=_NO_WINDOW, timeout=timeout)


def parse_table(text: str) -> list:
    """winget prints a fixed-width table: header, a line of dashes, rows. Column starts come from
    the header words, so this works whatever the Windows language is."""
    lines = [ln.rstrip("\r") for ln in text.splitlines()]
    for i in range(1, len(lines)):
        if re.fullmatch(r"-{10,}", lines[i].strip()):
            header = lines[i - 1]
            # winget's progress spinner can be glued to the header line
            header = header[max(header.rfind("\r"), 0):]
            starts = [m.start() for m in re.finditer(r"\S+", header)]
            if len(starts) < 4:
                return []
            rows = []
            for ln in lines[i + 1:]:
                if not ln.strip() or len(ln) < starts[-1]:
                    continue
                cells = [ln[a:b].strip() for a, b in zip(starts, starts[1:] + [len(ln)])]
                rows.append(cells)
            return rows
    return []


def check_updates() -> list:
    """Programs with a newer version in winget."""
    r = _winget(["upgrade", "--include-unknown"])
    out = []
    for c in parse_table(r.stdout or ""):
        if len(c) >= 4 and re.fullmatch(r"[\w.\-+]+", c[1]) and c[3]:
            out.append(Upgrade(name=c[0].rstrip("…").strip(), id=c[1], version=c[2], available=c[3],
                               source=c[4] if len(c) > 4 else ""))
    return [u for u in out if u.id and u.available]


def match_updates(programs: list, upgrades: list) -> None:
    """Attach winget updates to the installed programs they belong to (by name)."""
    for u in upgrades:
        un = re.sub(r"\s+", " ", u.name.lower()).strip()
        best = None
        for p in programs:
            pn = p.name.lower()
            if pn == un or pn.startswith(un) or un.startswith(pn):
                best = p
                break
        if best:
            best.update_id, best.update_to = u.id, u.available


def update(pkg_id: str) -> None:
    if not re.fullmatch(r"[\w.\-+]+", pkg_id):
        raise ValueError(pkg_id)
    r = _winget(["upgrade", "--id", pkg_id, "-e", "--silent", "--accept-package-agreements"], timeout=1800)
    if r.returncode != 0:
        lines = [ln.strip() for ln in (r.stdout or r.stderr or "").splitlines() if ln.strip()]
        raise RuntimeError(lines[-1] if lines else f"winget exit code {r.returncode}")


def update_all() -> None:
    r = _winget(["upgrade", "--all", "--include-unknown", "--silent", "--accept-package-agreements"], timeout=3600)
    if r.returncode != 0:
        lines = [ln.strip() for ln in (r.stdout or r.stderr or "").splitlines() if ln.strip()]
        raise RuntimeError(lines[-1] if lines else f"winget exit code {r.returncode}")


def winget_available() -> bool:
    try:
        return _winget(["--version"], timeout=20).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


# ------------------------------------------------------------------ uninstall
def split_command(cmd: str) -> tuple:
    """'"C:\\x\\unins000.exe" /S' -> ('C:\\x\\unins000.exe', '/S'); handles unquoted paths with spaces."""
    cmd = cmd.strip()
    if cmd.startswith('"'):
        end = cmd.find('"', 1)
        if end > 0:
            return cmd[1:end], cmd[end + 1:].strip()
    m = re.search(r"\.exe\b", cmd, re.I)
    if m:
        return cmd[:m.end()], cmd[m.end():].strip()
    parts = shlex.split(cmd, posix=False)
    return (parts[0], " ".join(parts[1:])) if parts else ("", "")


def uninstall(p: Program) -> None:
    """Start the program's own uninstaller (it shows its own window / UAC prompt)."""
    exe, args = split_command(p.uninstall)
    if not exe:
        raise RuntimeError("no uninstaller")
    if sys.platform != "win32":
        raise RuntimeError("Windows only")
    import ctypes
    # ShellExecute "open" honours the uninstaller's own elevation manifest (UAC prompt when needed)
    r = ctypes.windll.shell32.ShellExecuteW(None, "open", exe, args or None, None, 1)
    if int(r) <= 32:
        raise RuntimeError(f"could not start {exe} ({int(r)})")
