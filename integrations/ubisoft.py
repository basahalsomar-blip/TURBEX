"""Ubisoft Connect: installs are listed under HKLM\\SOFTWARE\\WOW6432Node\\Ubisoft\\Launcher\\Installs\\<id>.
Launch via the official uplay://launch/<id>/0 protocol (Ubisoft Connect handles sign-in).
"""
from __future__ import annotations

from pathlib import Path

from core.models import DiscoveredGame, LaunchPlan
from integrations.base import Integration

INSTALLS = r"SOFTWARE\WOW6432Node\Ubisoft\Launcher\Installs"
LAUNCHER = r"SOFTWARE\WOW6432Node\Ubisoft\Launcher"


class UbisoftIntegration(Integration):
    id = "ubisoft"
    name = "Ubisoft Connect"
    color = "#0070ff"
    priority = 40
    client_required = True
    store_search_url = "https://store.ubisoft.com/search?q={q}"

    def client_path(self, env):
        d = env.registry.get("HKLM", LAUNCHER, "InstallDir")
        if d and (Path(d) / "UbisoftConnect.exe").exists():
            return str(Path(d) / "UbisoftConnect.exe")
        if d and (Path(d) / "upc.exe").exists():
            return str(Path(d) / "upc.exe")
        return None

    def is_available(self, env):
        return self.client_path(env) is not None or bool(env.registry.subkeys("HKLM", INSTALLS))

    def discover(self, env):
        uninst = {e["_key"].lower(): e for e in env.registry.uninstall_entries()}
        out = []
        for gid in env.registry.subkeys("HKLM", INSTALLS):
            v = env.registry.values("HKLM", INSTALLS + "\\" + gid)
            path = (v.get("InstallDir") or "").replace("/", "\\").rstrip("\\")
            if not path:
                continue
            u = uninst.get(f"uplay install {gid}".lower())
            title = (u or {}).get("DisplayName") or Path(path).name
            out.append(DiscoveredGame(source=self.id, source_id=str(gid), title=title, install_path=path,
                                      installed=Path(path).is_dir(),
                                      uninstall_cmd=(u or {}).get("UninstallString")))
        return out

    def launch_plan(self, src, settings, env):
        if settings.launch_mode == "direct" or settings.custom_exe:
            return self.direct_plan(src, settings)
        return LaunchPlan(kind="uri", target=f"uplay://launch/{src.source_id}/0",
                          track_dirs=[src.install_path] if src.install_path else [], client_name=self.name)
