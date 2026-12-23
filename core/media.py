"""Your game screenshots (Steam, Xbox Game Bar, Windows) and this week's free games on the Epic Games Store."""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import urllib.request
from pathlib import Path
from typing import Optional

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}
EPIC_API = ("https://store-site-backend-static-ipv4.ak.epicgames.com/freeGamesPromotions"
            "?locale={lang}&country=SA&allowCountries=SA")
UA = {"User-Agent": "TURBEX/1.0 (+free games list)"}


# ------------------------------------------------------------------------------------- screenshots
def _steam_root() -> Optional[Path]:
    if sys.platform != "win32":
        return None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            p = Path(winreg.QueryValueEx(k, "SteamPath")[0])
            return p if p.is_dir() else None
    except OSError:
        return None


def shot_dirs(home: Optional[Path] = None, steam: Optional[Path] = None) -> list:
    """[(source, folder)] that exist: Steam screenshots per game, Xbox Game Bar captures, Windows screenshots."""
    home = home or Path.home()
    out = []
    steam = steam if steam is not None else _steam_root()
    if steam:
        ud = steam / "userdata"
        if ud.is_dir():
            for user in ud.iterdir():
                remote = user / "760" / "remote"
                if remote.is_dir():
                    for app in remote.iterdir():
                        d = app / "screenshots"
                        if d.is_dir():
                            out.append(("steam", d))
    for src, rel in (("xbox", ("Videos", "Captures")), ("windows", ("Pictures", "Screenshots")),
                     ("windows", ("OneDrive", "Pictures", "Screenshots"))):
        d = home.joinpath(*rel)
        if d.is_dir():
            out.append((src, d))
    return out


def list_shots(dirs: list, limit: int = 150) -> list:
    """Newest first: [{"path", "source", "mtime"}]."""
    found = []
    for src, d in dirs:
        try:
            for e in os.scandir(d):
                if e.is_file() and Path(e.name).suffix.lower() in IMAGE_EXT:
                    found.append({"path": e.path, "source": src, "mtime": e.stat().st_mtime})
        except OSError:
            continue
    found.sort(key=lambda x: x["mtime"], reverse=True)
    return found[:limit]


# ------------------------------------------------------------------------------------- free games
def _iso(s: str) -> Optional[dt.datetime]:
    try:
        return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def parse_free_games(data: dict, now: Optional[dt.datetime] = None) -> list:
    """[{"title", "image", "url", "state": "now"|"soon", "start", "end"}] — free right now first, then upcoming."""
    now = now or dt.datetime.now(dt.timezone.utc)
    try:
        elements = data["data"]["Catalog"]["searchStore"]["elements"]
    except (KeyError, TypeError):
        return []
    out = []
    for el in elements or []:
        promos = el.get("promotions") or {}
        state = None
        start = end = None
        for kind, groups in (("now", promos.get("promotionalOffers") or []),
                             ("soon", promos.get("upcomingPromotionalOffers") or [])):
            for grp in groups:
                for off in grp.get("promotionalOffers") or []:
                    if (off.get("discountSetting") or {}).get("discountPercentage") != 0:
                        continue
                    s, e = _iso(off.get("startDate")), _iso(off.get("endDate"))
                    if kind == "now" and s and e and not (s <= now <= e):
                        continue
                    state, start, end = kind, s, e
                    break
                if state:
                    break
            if state:
                break
        if not state:
            continue
        imgs = {i.get("type"): i.get("url") for i in el.get("keyImages") or []}
        image = imgs.get("OfferImageWide") or imgs.get("DieselStoreFrontWide") or imgs.get("Thumbnail") or \
            next(iter(imgs.values()), "")
        slug = el.get("productSlug") or ""
        if not slug or slug == "[]":
            maps = (el.get("catalogNs") or {}).get("mappings") or el.get("offerMappings") or []
            slug = next((m.get("pageSlug") for m in maps if m.get("pageSlug")), "")
        url = f"https://store.epicgames.com/p/{slug}" if slug else "https://store.epicgames.com/free-games"
        out.append({"title": el.get("title") or "", "image": image or "", "url": url, "state": state,
                    "start": start, "end": end})
    out.sort(key=lambda g: (g["state"] != "now", g["start"] or now))
    return out


def fetch_free_games(lang: str = "en") -> list:
    url = EPIC_API.format(lang="ar" if lang == "ar" else "en-US")
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=15) as r:
        return parse_free_games(json.loads(r.read().decode("utf-8")))


def fetch_image(url: str) -> bytes:
    if not url.startswith("https://"):
        return b""
    req = urllib.request.Request(url + ("&" if "?" in url else "?") + "h=270&w=480&resize=1", headers=UA)
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.read(5 * 1024 * 1024)


def countdown(when: dt.datetime, now: Optional[dt.datetime] = None) -> str:
    """"2d 05:03:09" / "05:03:09" until `when` ("00:00:00" once passed)."""
    now = now or dt.datetime.now(dt.timezone.utc)
    secs = max(0, int((when - now).total_seconds()))
    d, rest = divmod(secs, 86400)
    h, rest = divmod(rest, 3600)
    m, s = divmod(rest, 60)
    return (f"{d}d " if d else "") + f"{h:02d}:{m:02d}:{s:02d}"


def shot_of_the_day(shots: list, day: Optional[dt.date] = None) -> Optional[dict]:
    """One of your screenshots, the same all day, a different one tomorrow."""
    if not shots:
        return None
    day = day or dt.date.today()
    ordered = sorted(shots, key=lambda s: s["path"])
    return ordered[day.toordinal() % len(ordered)]


def new_free_titles(games: list, seen: list) -> list:
    """Free-right-now titles you haven't been told about yet."""
    known = set(seen or [])
    return [g["title"] for g in games if g["state"] == "now" and g["title"] and g["title"] not in known]
