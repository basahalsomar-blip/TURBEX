"""Steam: reads libraryfolders.vdf + appmanifest_*.acf (every library on every drive),
playtime/last-played from the signed-in user's localconfig.vdf, covers from Steam's local cache.
Launch uses the official steam:// protocol, or `steam.exe -applaunch` when launch arguments are set.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

from core import vdf
from core.env import ScanEnv
from core.models import DiscoveredGame, GameSettings, LaunchPlan, SourceRecord
from integrations.base import Integration, IntegrationError, split_args

log = logging.getLogger(__name__)

STEAMID64_BASE = 76561197960265728
# Runtime/tool packages that are not games.
NON_GAME_APPIDS = {"228980", "1070560", "1391110", "1628350", "1493710", "1826330", "2180100", "961940",
                   "1113280", "1245040", "1420170", "1580130", "2230260", "2348590", "3658110", "250820"}
NON_GAME_WORDS = ("steamworks common", "steam linux runtime", "proton ", "proton-", "steamvr",
                  "dedicated server", "redistributable", "sdk")


class SteamIntegration(Integration):
    id = "steam"
    name = "Steam"
    color = "#66c0f4"
    priority = 10
    store_search_url = "https://store.steampowered.com/search/?term={q}"

    def steam_root(self, env: ScanEnv) -> Optional[Path]:
        cands = [
            env.registry.get("HKCU", r"Software\Valve\Steam", "SteamPath"),
            env.registry.get("HKLM", r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
            env.registry.get("HKLM", r"SOFTWARE\Valve\Steam", "InstallPath"),
            str(env.program_files_x86 / "Steam"),
        ]
        for c in cands:
            if c and (Path(c) / "steamapps").is_dir():
                return Path(c)
        return None

    def client_path(self, env):
        root = self.steam_root(env)
        if root and (root / "steam.exe").exists():
            return str(root / "steam.exe")
        return None

    def is_available(self, env):
        return self.steam_root(env) is not None

    def library_paths(self, root: Path) -> list:
        libs = [root]
        lf = root / "steamapps" / "libraryfolders.vdf"
        if lf.exists():
            data = vdf.load_file(lf).iget("libraryfolders") or {}
            for _, v in data.items():
                p = v.iget("path") if isinstance(v, vdf.CaseDict) else v
                if isinstance(p, str) and p:
                    pp = Path(p)
                    if pp not in libs and pp.resolve() != root.resolve():
                        libs.append(pp)
        return libs

    def _user_apps(self, root: Path) -> dict:
        """appid -> {Playtime, LastPlayed} from the most recent signed-in user's localconfig.vdf."""
        userdata = root / "userdata"
        if not userdata.is_dir():
            return {}
        account = None
        lu = root / "config" / "loginusers.vdf"
        if lu.exists():
            try:
                users = vdf.load_file(lu).iget("users") or {}
                for sid, info in users.items():
                    if isinstance(info, vdf.CaseDict) and info.iget("MostRecent") == "1":
                        account = str(int(sid) - STEAMID64_BASE)
            except (ValueError, OSError):
                pass
        cfgs = []
        if account and (userdata / account / "config" / "localconfig.vdf").exists():
            cfgs = [userdata / account / "config" / "localconfig.vdf"]
        else:
            cfgs = sorted(userdata.glob("*/config/localconfig.vdf"), key=lambda p: p.stat().st_mtime, reverse=True)[:1]
        if not cfgs:
            return {}
        try:
            data = vdf.load_file(cfgs[0])
        except OSError:
            return {}
        apps = data.ipath("UserLocalConfigStore", "Software", "Valve", "Steam", "apps") or {}
        return apps

    def _cache_image(self, root: Path, appid: str, name: str) -> Optional[str]:
        cache = root / "appcache" / "librarycache"
        flat = cache / f"{appid}_{name}.jpg"
        if flat.exists():
            return str(flat)
        folder = cache / appid
        if folder.is_dir():
            direct = folder / f"{name}.jpg"
            if direct.exists():
                return str(direct)
            for p in folder.rglob(f"{name}*.jpg"):
                return str(p)
        return None

    def discover(self, env):
        root = self.steam_root(env)
        if not root:
            return []
        user_apps = self._user_apps(root)
        out, seen = [], set()
        for lib in self.library_paths(root):
            steamapps = lib / "steamapps"
            if not steamapps.is_dir():
                log.info("Steam library missing (drive disconnected?): %s", lib)
                continue
            for acf in steamapps.glob("appmanifest_*.acf"):
                try:
                    st = vdf.load_file(acf).iget("AppState")
                except OSError as e:
                    log.warning("Cannot read %s: %s", acf, e)
                    continue
                if not st:
                    continue
                appid = st.iget("appid")
                name = st.iget("name") or f"Steam app {appid}"
                if not appid or appid in seen or appid in NON_GAME_APPIDS:
                    continue
                if any(w in name.lower() for w in NON_GAME_WORDS):
                    continue
                seen.add(appid)
                installdir = st.iget("installdir") or ""
                path = steamapps / "common" / installdir
                flags = int(st.iget("StateFlags") or 0)
                installed = bool(flags & 4) and path.is_dir()
                ua = user_apps.iget(appid) if hasattr(user_apps, "iget") else None
                playtime = last = None
                if isinstance(ua, vdf.CaseDict):
                    try:
                        playtime = int(ua.iget("Playtime") or 0) or None
                        last = int(ua.iget("LastPlayed") or 0) or None
                    except ValueError:
                        pass
                if last is None:
                    try:
                        last = int(st.iget("LastPlayed") or 0) or None
                    except ValueError:
                        last = None
                out.append(DiscoveredGame(
                    source=self.id, source_id=appid, title=name, install_path=str(path), installed=installed,
                    platform_playtime_min=playtime, platform_last_played=last,
                    cover_local=self._cache_image(root, appid, "library_600x900"),
                    hero_local=self._cache_image(root, appid, "library_hero"),
                    extra={"library": str(lib), "size_on_disk": st.iget("SizeOnDisk")},
                ))
        return out

    def launch_plan(self, src: SourceRecord, settings: GameSettings, env: ScanEnv) -> LaunchPlan:
        track = [src.install_path] if src.install_path else []
        if settings.launch_mode == "direct" or settings.custom_exe:
            plan = self.direct_plan(src, settings)
            plan.client_name = self.name
            plan.note = "steam_direct"
            return plan
        if settings.launch_args.strip():
            exe = self.client_path(env)
            if not exe:
                raise IntegrationError("client_missing")
            return LaunchPlan(kind="exe", target=exe, args=["-applaunch", src.source_id] + split_args(settings.launch_args),
                              track_dirs=track, client_name=self.name)
        return LaunchPlan(kind="uri", target=f"steam://rungameid/{src.source_id}", track_dirs=track, client_name=self.name)

    def store_target(self, src, title):
        return f"steam://store/{src.source_id}"

    def install_target(self, src, title):
        return f"steam://install/{src.source_id}"

    def uninstall_plan(self, src):
        return LaunchPlan(kind="uri", target=f"steam://uninstall/{src.source_id}", client_name=self.name)

    @staticmethod
    def remote_cover_urls(appid: str) -> list:
        return [f"https://shared.steamstatic.com/store_item_assets/steam/apps/{appid}/library_600x900_2x.jpg",
                f"https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/library_600x900_2x.jpg",
                f"https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/library_600x900.jpg"]

    @staticmethod
    def remote_hero_urls(appid: str) -> list:
        return [f"https://shared.steamstatic.com/store_item_assets/steam/apps/{appid}/library_hero.jpg",
                f"https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/library_hero.jpg"]
