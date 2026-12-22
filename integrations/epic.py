"""Epic Games: reads the launcher's install manifests (*.item JSON).
Launch uses the official com.epicgames.launcher://apps/... protocol so the Epic launcher handles
sign-in and ownership checks. Epic does not store playtime locally, so none is reported.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Optional

from core.models import DiscoveredGame, LaunchPlan
from integrations.base import Integration, IntegrationError

log = logging.getLogger(__name__)


class EpicIntegration(Integration):
    id = "epic"
    name = "Epic Games"
    color = "#e6e6e6"
    priority = 20
    client_required = True
    store_search_url = "https://store.epicgames.com/browse?q={q}"

    def manifests_dir(self, env) -> Optional[Path]:
        data = env.registry.get("HKLM", r"SOFTWARE\WOW6432Node\Epic Games\EpicGamesLauncher", "AppDataPath")
        cands = []
        if data:
            cands.append(Path(data) / "Manifests")
        cands.append(env.program_data / "Epic" / "EpicGamesLauncher" / "Data" / "Manifests")
        for c in cands:
            if c.is_dir():
                return c
        return None

    def client_path(self, env):
        for p in (env.program_files_x86 / "Epic Games" / "Launcher" / "Portal" / "Binaries" / "Win64" / "EpicGamesLauncher.exe",
                  env.program_files_x86 / "Epic Games" / "Launcher" / "Portal" / "Binaries" / "Win32" / "EpicGamesLauncher.exe",
                  env.program_files / "Epic Games" / "Launcher" / "Portal" / "Binaries" / "Win64" / "EpicGamesLauncher.exe"):
            if p.exists():
                return str(p)
        return None

    def is_available(self, env):
        return self.manifests_dir(env) is not None or self.client_path(env) is not None

    def discover(self, env):
        mdir = self.manifests_dir(env)
        if not mdir:
            return []
        out = []
        for item in mdir.glob("*.item"):
            try:
                m = json.loads(item.read_text(encoding="utf-8", errors="replace"))
            except (OSError, ValueError) as e:
                log.warning("Bad Epic manifest %s: %s", item, e)
                continue
            if m.get("bIsIncompleteInstall"):
                continue
            cats = [c.lower() for c in m.get("AppCategories", []) or []]
            if cats and "games" not in cats:
                continue  # engines, plugins, tools
            app = m.get("AppName")
            main = m.get("MainGameAppName") or app
            if not app or main != app:
                continue  # DLC
            loc = m.get("InstallLocation") or ""
            exe_rel = m.get("LaunchExecutable") or ""
            exe = str(Path(loc) / exe_rel) if loc and exe_rel else None
            out.append(DiscoveredGame(
                source=self.id, source_id=app, title=m.get("DisplayName") or app, install_path=loc,
                executable=exe, installed=bool(loc) and Path(loc).is_dir(),
                extra={"namespace": m.get("CatalogNamespace", ""), "catalog_item": m.get("CatalogItemId", ""),
                       "launch_command": m.get("LaunchCommand", "")},
            ))
        return out

    def launch_plan(self, src, settings, env):
        if settings.launch_mode == "direct" or settings.custom_exe:
            plan = self.direct_plan(src, settings)
            plan.note = "epic_direct"
            return plan
        ns = src.extra.get("namespace")
        item = src.extra.get("catalog_item")
        if ns and item:
            ident = f"{ns}%3A{item}%3A{src.source_id}"
        else:
            ident = src.source_id
        if settings.launch_args.strip():
            log.info("Epic: launch arguments are only applied in direct mode; launcher ignores them")
        return LaunchPlan(kind="uri", target=f"com.epicgames.launcher://apps/{ident}?action=launch&silent=true",
                          track_dirs=[src.install_path] if src.install_path else [], client_name=self.name)

    def uninstall_plan(self, src):
        # Epic offers no documented uninstall protocol; the user uninstalls from the Epic library.
        return LaunchPlan(kind="uri", target="com.epicgames.launcher://store/library", client_name=self.name,
                          note="open_client_library")
