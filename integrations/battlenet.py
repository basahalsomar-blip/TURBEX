"""Battle.net: games register in Add/Remove Programs with an UninstallString that calls
"Battle.net Launcher.exe" / "Blizzard Uninstaller" with --uid=<product uid>.
Launch uses the client's own command line: Battle.net.exe --exec="launch <ProductCode>".
Only product codes known to be correct are mapped; for others the client is opened instead.
"""
from __future__ import annotations

import re
from pathlib import Path

from core.models import DiscoveredGame, LaunchPlan
from integrations.base import Integration, IntegrationError, find_main_exe

# uid (from --uid=) -> Battle.net launch product code
PRODUCT_CODES = {
    "prometheus": "Pro",      # Overwatch 2
    "wow": "WoW",             # World of Warcraft
    "wow_classic": "WoWC",    # WoW Classic
    "diablo3": "D3",          # Diablo III
    "fenris": "Fen",          # Diablo IV
    "osi": "OSI",             # Diablo II: Resurrected
    "hs_beta": "WTCG",        # Hearthstone
    "heroes": "Hero",         # Heroes of the Storm
    "s2": "S2",               # StarCraft II
    "s1": "S1",               # StarCraft Remastered
    "w3": "W3",               # Warcraft III Reforged
    "odin": "ODIN",           # Call of Duty: Modern Warfare (2019)
    "lazarus": "LAZR",        # Call of Duty: MW2 Campaign Remastered
    "viper": "VIPR",          # Call of Duty: Black Ops 4
    "zeus": "ZEUS",           # Call of Duty: Black Ops Cold War
    "fore": "FORE",           # Call of Duty: Vanguard
    "auks": "AUKS",           # Call of Duty (HQ)
    "anbs": "ANBS",           # Diablo Immortal
}
_UID = re.compile(r"--uid=([A-Za-z0-9_\-]+)")


class BattleNetIntegration(Integration):
    id = "battlenet"
    name = "Battle.net"
    color = "#148eff"
    priority = 35
    client_required = True
    store_search_url = "https://shop.battle.net/search?q={q}"

    def client_path(self, env):
        for base in (env.program_files_x86, env.program_files):
            p = base / "Battle.net" / "Battle.net.exe"
            if p.exists():
                return str(p)
        return None

    def is_available(self, env):
        return self.client_path(env) is not None

    def discover(self, env):
        out = []
        for e in env.registry.uninstall_entries():
            us = e.get("UninstallString") or ""
            if "battle.net" not in us.lower() and "blizzard" not in us.lower():
                continue
            m = _UID.search(us)
            if not m:
                continue
            uid = m.group(1).lower()
            if uid in ("battle.net", "bna", "agent"):
                continue
            loc = (e.get("InstallLocation") or "").strip('"').rstrip("\\")
            out.append(DiscoveredGame(
                source=self.id, source_id=uid, title=e.get("DisplayName") or uid, install_path=loc,
                executable=find_main_exe(loc, e.get("DisplayName") or "") if loc else None,
                installed=bool(loc) and Path(loc).is_dir(), uninstall_cmd=us,
                extra={"product_code": PRODUCT_CODES.get(uid)},
            ))
        return out

    def launch_plan(self, src, settings, env):
        if settings.launch_mode == "direct" or settings.custom_exe:
            return self.direct_plan(src, settings)
        client = self.client_path(env)
        if not client:
            raise IntegrationError("client_missing")
        code = src.extra.get("product_code") or PRODUCT_CODES.get(src.source_id)
        track = [src.install_path] if src.install_path else []
        if code:
            return LaunchPlan(kind="exe", target=client, args=[f"--exec=launch {code}"], track_dirs=track,
                              client_name=self.name)
        return LaunchPlan(kind="exe", target=client, track_dirs=track, client_name=self.name, note="open_client_only")
