"""Gamers page: a catalog of apps gamers use, which of them are installed, and open / get / update them.

Installed apps are found through the Start menu (Get-StartApps, covers normal programs and Microsoft Store
apps) and the installed-programs list. Opening uses the Start menu AppID (shell:AppsFolder), so Store apps
like Crosshair V2 open the same way as normal programs.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from typing import Optional

from core import programs

_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


@dataclass(frozen=True)
class GamerApp:
    id: str
    name: str
    publisher: str
    category: str              # launchers | performance | overlay | streaming | chat | tools
    color: str
    match: str                 # regex matched against Start menu / installed program names
    winget: str = ""           # winget package id (install / update)
    store: str = ""            # Microsoft Store search text when the app is only in the Store
    url: str = ""


APPS = (
    GamerApp("crosshair", "Crosshair V2", "CenterPoint Gaming", "overlay", "#0ea5e9", r"^crosshair v2",
             store="Crosshair V2", url="https://centerpointgaming.com"),
    GamerApp("steam", "Steam", "Valve", "launchers", "#1b2838", r"^steam$", "Valve.Steam",
             url="https://store.steampowered.com"),
    GamerApp("epic", "Epic Games Launcher", "Epic Games", "launchers", "#2a2a2a", r"^epic games launcher",
             "EpicGames.EpicGamesLauncher", url="https://store.epicgames.com"),
    GamerApp("ea", "EA app", "Electronic Arts", "launchers", "#ff4747", r"^ea( app|$| desktop)",
             "ElectronicArts.EADesktop", url="https://www.ea.com/ea-app"),
    GamerApp("ubisoft", "Ubisoft Connect", "Ubisoft", "launchers", "#0070ff", r"^ubisoft connect",
             "Ubisoft.Connect", url="https://ubisoftconnect.com"),
    GamerApp("battlenet", "Battle.net", "Blizzard Entertainment", "launchers", "#148eff", r"^battle\.net",
             "Blizzard.BattleNet", url="https://battle.net"),
    GamerApp("nvidia", "NVIDIA App", "NVIDIA", "performance", "#76b900", r"^nvidia app",
             "Nvidia.NVIDIAApp", url="https://www.nvidia.com/en-us/software/nvidia-app/"),
    GamerApp("afterburner", "MSI Afterburner", "MSI", "performance", "#d1001f", r"^msi afterburner",
             "Guru3D.Afterburner", url="https://www.msi.com/Landing/afterburner"),
    GamerApp("rtss", "RivaTuner Statistics Server", "Guru3D", "overlay", "#6b7280", r"^rivatuner",
             "Guru3D.RTSS", url="https://www.guru3d.com/download/rtss-rivatuner-statistics-server-download/"),
    GamerApp("discord", "Discord", "Discord Inc.", "chat", "#5865f2", r"^discord$", "Discord.Discord",
             url="https://discord.com"),
    GamerApp("obs", "OBS Studio", "OBS Project", "streaming", "#302e31", r"^obs studio", "OBSProject.OBSStudio",
             url="https://obsproject.com"),
    GamerApp("medal", "Medal", "Medal B.V.", "streaming", "#f5b400", r"^medal", "Medal.TV",
             url="https://medal.tv"),
    GamerApp("parsec", "Parsec", "Parsec Cloud", "streaming", "#5b3fd6", r"^parsec", "Parsec.Parsec",
             url="https://parsec.app"),
    GamerApp("gpuz", "GPU-Z", "TechPowerUp", "tools", "#b91c1c", r"^(techpowerup )?gpu-z", "TechPowerUp.GPU-Z",
             url="https://www.techpowerup.com/gpuz/"),
    GamerApp("cpuz", "CPU-Z", "CPUID", "tools", "#4338ca", r"^cpu-z", "CPUID.CPU-Z",
             url="https://www.cpuid.com/softwares/cpu-z.html"),
    GamerApp("hwinfo", "HWiNFO", "Martin Malik", "tools", "#0f766e", r"^hwinfo", "REALiX.HWiNFO",
             url="https://www.hwinfo.com"),
)
CATEGORIES = ("all", "installed", "launchers", "performance", "overlay", "streaming", "chat", "tools")


@dataclass
class AppState:
    app: GamerApp
    installed: bool = False
    app_id: str = ""            # Start menu AppID used to open it
    date: str = ""              # install date (YYYY-MM-DD) when known
    version: str = ""
    program: Optional[programs.Program] = None
    update_to: str = ""
    extra: dict = field(default_factory=dict)


_PS = "Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress"


def start_apps() -> list:
    if sys.platform != "win32":
        return []
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS], capture_output=True,
                       text=True, encoding="utf-8", errors="replace", creationflags=_NO_WINDOW, timeout=60)
    out = (r.stdout or "").strip()
    if not out:
        return []
    data = json.loads(out)
    data = data if isinstance(data, list) else [data]
    return [{"name": str(d.get("Name") or ""), "app_id": str(d.get("AppID") or "")} for d in data]


def detect(starts: list, progs: list) -> list:
    out = []
    for a in APPS:
        rx = re.compile(a.match, re.I)
        s = AppState(a)
        hit = next((x for x in starts if rx.search(x["name"].strip())), None)
        prog = next((p for p in progs if rx.search(p.name.strip())), None)
        if hit:
            s.installed, s.app_id = True, hit["app_id"]
        if prog:
            s.installed = True
            s.program, s.date, s.version = prog, prog.installed, prog.version
        out.append(s)
    return out


def collect() -> list:
    """Worker entry: detect installed apps and which ones winget can update."""
    states = detect(start_apps(), programs.list_programs())
    try:
        ups = programs.check_updates()
    except Exception:
        ups = []
    by_id = {u.id.lower(): u for u in ups}
    for s in states:
        u = by_id.get(s.app.winget.lower()) if s.app.winget else None
        if u and s.installed:
            s.update_to = u.available
    return states


def icon_path(s: AppState) -> str:
    """A file to take the icon from, when one is known."""
    if s.app_id and os.path.isabs(s.app_id) and s.app_id.lower().endswith(".exe") and os.path.isfile(s.app_id):
        return s.app_id
    if s.program and s.program.uninstall:
        exe, _ = programs.split_command(s.program.uninstall)
        folder = os.path.dirname(exe)
        for name in (s.app.name + ".exe", s.app.name.replace(" ", "") + ".exe"):
            p = os.path.join(folder, name)
            if os.path.isfile(p):
                return p
    return ""


def launch(s: AppState) -> None:
    if not s.app_id:
        raise RuntimeError("no Start menu entry")
    if os.path.isabs(s.app_id) and os.path.isfile(s.app_id):
        os.startfile(s.app_id)
        return
    subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + s.app_id], creationflags=_NO_WINDOW)


def install(app: GamerApp) -> None:
    """Install with winget (silent). Store-only apps are opened in the Microsoft Store instead (see store_uri)."""
    if not app.winget or not re.fullmatch(r"[\w.\-+]+", app.winget):
        raise ValueError(app.id)
    r = subprocess.run(["winget", "install", "--id", app.winget, "-e", "--silent", "--accept-package-agreements",
                        "--accept-source-agreements", "--disable-interactivity"], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", creationflags=_NO_WINDOW, timeout=1800)
    if r.returncode != 0:
        lines = [ln.strip() for ln in (r.stdout or r.stderr or "").splitlines() if ln.strip()]
        raise RuntimeError(lines[-1] if lines else f"winget exit code {r.returncode}")


def store_uri(app: GamerApp) -> str:
    from urllib.parse import quote
    return "ms-windows-store://search/?query=" + quote(app.store or app.name)
