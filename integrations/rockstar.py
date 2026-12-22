"""Rockstar Games Launcher: titles register under HKLM\\SOFTWARE\\WOW6432Node\\Rockstar Games\\<Title>
(InstallFolder) and in Add/Remove Programs with publisher "Rockstar Games".
Games are started with their own executable, which boots the Rockstar launcher for sign-in.
"""
from __future__ import annotations

from pathlib import Path

from core.models import DiscoveredGame, LaunchPlan
from integrations.base import Integration, IntegrationError, find_main_exe

KNOWN_EXES = {
    "grand theft auto v": ["PlayGTAV.exe", "GTA5_Enhanced.exe", "GTA5.exe"],
    "grand theft auto v enhanced": ["GTA5_Enhanced.exe", "PlayGTAV.exe"],
    "grand theft auto v legacy": ["PlayGTAV.exe"],
    "red dead redemption 2": ["RDR2.exe"],
    "red dead redemption": ["RDR.exe"],
    "l.a. noire": ["LANoire.exe"],
    "max payne 3": ["MaxPayne3.exe"],
    "grand theft auto iv": ["GTAIV.exe"],
    "bully: scholarship edition": ["Bully.exe"],
}
SKIP = ("rockstar games launcher", "rockstar games social club", "social club")
ROOT = r"SOFTWARE\WOW6432Node\Rockstar Games"


class RockstarIntegration(Integration):
    id = "rockstar"
    name = "Rockstar Games"
    color = "#fcaf17"
    priority = 45
    store_search_url = "https://store.rockstargames.com/search?q={q}"

    def client_path(self, env):
        d = env.registry.get("HKLM", ROOT + r"\Launcher", "InstallFolder")
        if d and (Path(d) / "Launcher.exe").exists():
            return str(Path(d) / "Launcher.exe")
        p = env.program_files / "Rockstar Games" / "Launcher" / "Launcher.exe"
        return str(p) if p.exists() else None

    def is_available(self, env):
        return self.client_path(env) is not None

    def _exe_for(self, title: str, folder: str):
        for name in KNOWN_EXES.get(title.lower(), []):
            p = Path(folder) / name
            if p.exists():
                return str(p)
        return find_main_exe(folder, title)

    def discover(self, env):
        found = {}
        for e in env.registry.uninstall_entries():
            if "rockstar games" not in (e.get("Publisher") or "").lower():
                continue
            name = (e.get("DisplayName") or "").strip()
            if not name or name.lower() in SKIP:
                continue
            loc = (e.get("InstallLocation") or "").strip('"').rstrip("\\")
            found[name.lower()] = (name, loc, e.get("UninstallString"))
        for sk in env.registry.subkeys("HKLM", ROOT):
            if sk.lower() in ("launcher", "social club") or sk.lower() in SKIP or "social club" in sk.lower():
                continue
            loc = env.registry.get("HKLM", ROOT + "\\" + sk, "InstallFolder")
            if loc and sk.lower() not in found:
                found[sk.lower()] = (sk, loc.rstrip("\\"), None)
        out, seen_dirs = [], set()
        for key, (name, loc, un) in found.items():
            if not loc or "social club" in key:
                continue
            nd = loc.lower().rstrip("\\")
            if nd in seen_dirs:
                continue  # same install registered twice (uninstall entry + legacy key)
            seen_dirs.add(nd)
            installed = Path(loc).is_dir()
            out.append(DiscoveredGame(
                source=self.id, source_id=key, title=name, install_path=loc,
                executable=self._exe_for(name, loc) if installed else None,
                installed=installed, uninstall_cmd=un))
        return out

    def launch_plan(self, src, settings, env):
        if src.executable or settings.custom_exe:
            plan = self.direct_plan(src, settings)
            plan.client_name = self.name
            return plan
        client = self.client_path(env)
        if not client:
            raise IntegrationError("no_executable")
        return LaunchPlan(kind="exe", target=client, client_name=self.name, note="open_client_only")
