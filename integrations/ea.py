"""EA app: EA games ship an __Installer\\installerdata.xml next to the game and register in
Add/Remove Programs with publisher "Electronic Arts". Games are started through their own
executable, which hands over to the EA app for sign-in/ownership (EA's normal behaviour).
"""
from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Optional

from core.models import DiscoveredGame, LaunchPlan
from integrations.base import Integration, find_main_exe

log = logging.getLogger(__name__)


def parse_installerdata(path: Path) -> dict:
    out = {"title": None, "content_ids": [], "exe_rel": None}
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, OSError) as e:
        log.debug("installerdata parse failed %s: %s", path, e)
        return out
    titles = {}
    for t in root.iter():
        tag = t.tag.split("}")[-1]
        if tag == "gameTitle" and t.text:
            titles[(t.get("locale") or "").lower()] = t.text.strip()
        elif tag == "contentID" and t.text:
            out["content_ids"].append(t.text.strip())
        elif tag == "filePath" and t.text and out["exe_rel"] is None:
            fp = re.sub(r"^\[[^\]]*\]", "", t.text.strip())
            if fp.lower().endswith(".exe"):
                out["exe_rel"] = fp.lstrip("\\/")
    out["title"] = titles.get("en_us") or (next(iter(titles.values())) if titles else None)
    return out


class EAIntegration(Integration):
    id = "ea"
    name = "EA app"
    color = "#ff4747"
    priority = 45
    store_search_url = "https://www.ea.com/search?q={q}"

    def client_path(self, env):
        for p in (env.program_files / "Electronic Arts" / "EA Desktop" / "EA Desktop" / "EADesktop.exe",):
            if p.exists():
                return str(p)
        v = env.registry.get("HKLM", r"SOFTWARE\Electronic Arts\EA Desktop", "DesktopAppPath")
        return v if v and Path(v).exists() else None

    def is_available(self, env):
        return self.client_path(env) is not None or any(self._is_ea(e) for e in env.registry.uninstall_entries())

    @staticmethod
    def _is_ea(e: dict) -> bool:
        pub = (e.get("Publisher") or "").lower()
        loc = e.get("InstallLocation") or ""
        name = (e.get("DisplayName") or "").lower()
        return ("electronic arts" in pub and loc and "ea app" not in name and "ea desktop" not in name
                and "origin" != name)

    def discover(self, env):
        out, seen = [], set()
        for e in env.registry.uninstall_entries():
            if not self._is_ea(e):
                continue
            loc = (e.get("InstallLocation") or "").strip('"').rstrip("\\")
            p = Path(loc)
            meta = parse_installerdata(p / "__Installer" / "installerdata.xml") if p.is_dir() else {}
            if p.is_dir() and not (p / "__Installer").is_dir():
                continue  # not an EA-app-managed game
            key = (meta.get("content_ids") or [e["_key"]])[0]
            if key in seen:
                continue
            seen.add(key)
            exe: Optional[str] = None
            if meta.get("exe_rel") and (p / meta["exe_rel"]).exists():
                exe = str(p / meta["exe_rel"])
            elif p.is_dir():
                exe = find_main_exe(loc, e.get("DisplayName") or "")
            out.append(DiscoveredGame(
                source=self.id, source_id=key, title=meta.get("title") or e.get("DisplayName") or p.name,
                install_path=loc, executable=exe, installed=p.is_dir(), uninstall_cmd=e.get("UninstallString"),
                extra={"content_ids": meta.get("content_ids", [])},
            ))
        return out

    def launch_plan(self, src, settings, env):
        if src.executable or settings.custom_exe:
            plan = self.direct_plan(src, settings)
            plan.client_name = self.name
            return plan
        ids = src.extra.get("content_ids") or []
        if ids:
            return LaunchPlan(kind="uri", target=f"origin2://game/launch?offerIds={ids[0]}&autoDownload=1",
                              track_dirs=[src.install_path] if src.install_path else [], client_name=self.name)
        from integrations.base import IntegrationError
        raise IntegrationError("no_executable")
