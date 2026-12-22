"""Cover art resolution.

Order: user-chosen file > image the platform already cached locally (Steam librarycache, Xbox logos)
> Steam's public CDN for Steam app ids > (optional, privacy setting) Steam store search by title.
Everything found is copied into TURBEX's own covers folder so it survives platform cache cleanups.
"""
from __future__ import annotations

import json
import logging
import shutil
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Optional

from core.models import Game
from core.textnorm import normalize_title
from integrations.steam import SteamIntegration

log = logging.getLogger(__name__)
UA = {"User-Agent": "TURBEX/1.0 (+game launcher cover fetcher)"}


def _download(url: str, dest: Path, timeout: float = 10) -> bool:
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            if r.status != 200:
                return False
            ctype = r.headers.get("Content-Type", "")
            if "image" not in ctype:
                return False
            data = r.read()
        if len(data) < 2048:
            return False
        tmp = dest.with_suffix(".part")
        tmp.write_bytes(data)
        tmp.replace(dest)
        return True
    except (urllib.error.URLError, OSError, ValueError) as e:
        log.debug("download failed %s: %s", url, e)
        return False


def steam_search_appid(title: str) -> Optional[str]:
    """Find a Steam app id for a title using the public store search endpoint (exact title match only)."""
    q = urllib.parse.quote(title)
    url = f"https://store.steampowered.com/api/storesearch/?term={q}&l=english&cc=US"
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=10) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
    except (urllib.error.URLError, OSError, ValueError):
        return None
    want = normalize_title(title)
    for item in data.get("items", [])[:5]:
        if normalize_title(item.get("name", "")) == want:
            return str(item.get("id"))
    return None


class CoverService:
    def __init__(self, covers_dir: Path, allow_network: bool = True, allow_title_search: bool = True):
        self.dir = covers_dir
        self.allow_network = allow_network
        self.allow_title_search = allow_title_search

    def cover_file(self, game_id: int, kind: str = "cover") -> Path:
        return self.dir / f"{game_id}_{kind}.jpg"

    def resolve(self, game: Game) -> tuple:
        """Returns (cover_path or None, hero_path or None). Blocking; run in a worker thread."""
        cover = None if not game.cover_user else game.cover_path
        hero = game.hero_path if game.hero_path and Path(game.hero_path).exists() else None
        dst_c, dst_h = self.cover_file(game.id), self.cover_file(game.id, "hero")
        if not cover and dst_c.exists():
            cover = str(dst_c)
        if not hero and dst_h.exists():
            hero = str(dst_h)
        # local platform caches
        for s in game.sources:
            if not cover and s.cover_local and Path(s.cover_local).exists():
                shutil.copyfile(s.cover_local, dst_c)
                cover = str(dst_c)
            if not hero and s.hero_local and Path(s.hero_local).exists():
                shutil.copyfile(s.hero_local, dst_h)
                hero = str(dst_h)
        if not self.allow_network or (cover and hero):
            return cover, hero
        appid = next((s.source_id for s in game.sources if s.source == "steam"), None)
        if appid is None and self.allow_title_search and not cover:
            appid = steam_search_appid(game.title)
        if appid:
            if not cover:
                for u in SteamIntegration.remote_cover_urls(appid):
                    if _download(u, dst_c):
                        cover = str(dst_c)
                        break
            if not hero:
                for u in SteamIntegration.remote_hero_urls(appid):
                    if _download(u, dst_h):
                        hero = str(dst_h)
                        break
            if not hero:
                # newer apps keep art under hashed paths: ask the store for the header image URL
                header = steam_header_url(appid)
                if header and _download(header, dst_h):
                    hero = str(dst_h)
        return cover, hero


def steam_header_url(appid: str) -> Optional[str]:
    url = f"https://store.steampowered.com/api/appdetails?appids={appid}&l=english"
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=10) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
        return (data.get(str(appid)) or {}).get("data", {}).get("header_image")
    except (urllib.error.URLError, OSError, ValueError, AttributeError):
        return None
