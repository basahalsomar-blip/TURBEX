"""GOG Galaxy: games register under HKLM\\SOFTWARE\\WOW6432Node\\GOG.com\\Games\\<id>.
Launch via the Galaxy client's documented /command=runGame switch, or the game exe directly
when Galaxy is not installed (GOG games are DRM-free).
"""
from __future__ import annotations

from pathlib import Path

from core.models import DiscoveredGame, LaunchPlan
from integrations.base import Integration, split_args

GAMES_KEY = r"SOFTWARE\WOW6432Node\GOG.com\Games"
CLIENT_KEY = r"SOFTWARE\WOW6432Node\GOG.com\GalaxyClient\paths"


class GogIntegration(Integration):
    id = "gog"
    name = "GOG Galaxy"
    color = "#a45cf0"
    priority = 30
    store_search_url = "https://www.gog.com/en/games?query={q}"

    def client_path(self, env):
        p = env.registry.get("HKLM", CLIENT_KEY, "client")
        if p and (Path(p) / "GalaxyClient.exe").exists():
            return str(Path(p) / "GalaxyClient.exe")
        return None

    def is_available(self, env):
        return bool(env.registry.subkeys("HKLM", GAMES_KEY)) or self.client_path(env) is not None

    def discover(self, env):
        out = []
        uninst = {e["_key"].lower(): e for e in env.registry.uninstall_entries()}
        for gid in env.registry.subkeys("HKLM", GAMES_KEY):
            v = env.registry.values("HKLM", GAMES_KEY + "\\" + gid)
            if not v or v.get("dependsOn"):
                continue  # DLC
            path = v.get("path") or ""
            exe = v.get("exe") or v.get("launchCommand") or None
            if exe and exe.startswith('"'):
                exe = exe.strip('"')
            u = uninst.get(f"{gid}_is1".lower())
            out.append(DiscoveredGame(
                source=self.id, source_id=str(v.get("gameID") or gid), title=v.get("gameName") or gid,
                install_path=path, executable=exe, installed=bool(path) and Path(path).is_dir(),
                uninstall_cmd=u.get("UninstallString") if u else None,
                extra={"launch_param": v.get("launchParam", ""), "working_dir": v.get("workingDir", "")},
            ))
        return out

    def launch_plan(self, src, settings, env):
        client = self.client_path(env)
        if client and settings.launch_mode != "direct" and not settings.custom_exe and not settings.launch_args.strip():
            return LaunchPlan(kind="exe", target=client,
                              args=["/command=runGame", f"/gameId={src.source_id}", f"/path={src.install_path}"],
                              track_dirs=[src.install_path] if src.install_path else [], client_name=self.name)
        plan = self.direct_plan(src, settings)
        if not settings.launch_args and src.extra.get("launch_param"):
            plan.args = split_args(src.extra["launch_param"])
        if src.extra.get("working_dir"):
            plan.cwd = src.extra["working_dir"]
        return plan

    def store_target(self, src, title):
        return f"goggalaxy://openGameView/{src.source_id}"
