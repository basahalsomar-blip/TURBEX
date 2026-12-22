"""Xbox app / Microsoft Store PC games.

Games installed by the Xbox app live in "<drive>\\XboxGames\\<Game>\\Content" (the folder is defined
per drive by the hidden ".GamingRoot" file). Each has a MicrosoftGame.config and appxmanifest.xml.
They are packaged apps, so they are started through their Application User Model ID:
explorer.exe shell:AppsFolder\\<PackageFamilyName>!<AppId>  (the standard Windows activation path).
"""
from __future__ import annotations

import hashlib
import logging
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Optional

from core.models import DiscoveredGame, LaunchPlan
from integrations.base import Integration

log = logging.getLogger(__name__)
_ALPHABET = "0123456789abcdefghjkmnpqrstvwxyz"


def publisher_id(publisher: str) -> str:
    """Windows package publisher hash (the part after '_' in a PackageFamilyName)."""
    digest = hashlib.sha256(publisher.encode("utf-16-le")).digest()[:8]
    bits = "".join(f"{b:08b}" for b in digest) + "0"
    return "".join(_ALPHABET[int(bits[i:i + 5], 2)] for i in range(0, 65, 5))


def read_gaming_root(drive: str) -> Optional[Path]:
    f = Path(drive) / ".GamingRoot"
    try:
        data = f.read_bytes()
    except OSError:
        return None
    if len(data) < 10 or data[:4] != b"RGBX":
        return None
    rel = data[8:].decode("utf-16-le", errors="ignore").split("\x00")[0].strip("\\")
    return Path(drive) / rel if rel else None


def _strip(tag: str) -> str:
    return tag.split("}")[-1]


def parse_manifest(content: Path) -> Optional[dict]:
    info = {"name": None, "publisher": None, "app_id": None, "title": None, "store_id": None,
            "logo": None, "exe": None}
    cfg = content / "MicrosoftGame.config"
    if cfg.exists():
        try:
            root = ET.parse(cfg).getroot()
            for el in root.iter():
                t = _strip(el.tag)
                if t == "Identity":
                    info["name"] = el.get("Name")
                    info["publisher"] = el.get("Publisher")
                elif t == "Executable" and info["app_id"] is None:
                    info["app_id"] = el.get("Id")
                    info["exe"] = el.get("Name")
                elif t == "ShellVisuals":
                    info["title"] = el.get("DefaultDisplayName")
                    info["logo"] = el.get("Square480x480Logo") or el.get("Square150x150Logo") or el.get("StoreLogo")
                elif t == "StoreId" and el.text:
                    info["store_id"] = el.text.strip()
        except ET.ParseError as e:
            log.debug("bad MicrosoftGame.config %s: %s", cfg, e)
    man = content / "appxmanifest.xml"
    if man.exists():
        try:
            root = ET.parse(man).getroot()
            for el in root.iter():
                t = _strip(el.tag)
                if t == "Identity":
                    info["name"] = el.get("Name") or info["name"]
                    info["publisher"] = el.get("Publisher") or info["publisher"]
                elif t == "Application" and el.get("Id"):
                    info["app_id"] = el.get("Id")
                    info["exe"] = info["exe"] or el.get("Executable")
                elif t == "DisplayName" and el.text and not el.text.startswith("ms-resource") and not info["title"]:
                    info["title"] = el.text.strip()
        except ET.ParseError as e:
            log.debug("bad appxmanifest %s: %s", man, e)
    if not info["name"] or not info["publisher"] or not info["app_id"]:
        return None
    if not info["title"] or info["title"].startswith("ms-resource"):
        info["title"] = content.parent.name
    return info


class XboxIntegration(Integration):
    id = "xbox"
    name = "Xbox"
    color = "#107c10"
    priority = 25
    client_required = True
    store_search_url = "ms-windows-store://search/?query={q}"

    def game_roots(self, env) -> list:
        roots = []
        for d in env.drives:
            for r in (read_gaming_root(d), Path(d) / "XboxGames"):
                if r and r.is_dir() and r not in roots:
                    roots.append(r)
        return roots

    def is_available(self, env):
        return bool(self.game_roots(env))

    def discover(self, env):
        out = []
        for root in self.game_roots(env):
            for content in root.glob("*/Content"):
                info = parse_manifest(content)
                if not info:
                    continue
                pfn = f"{info['name']}_{publisher_id(info['publisher'])}"
                logo = None
                if info["logo"]:
                    lp = content / info["logo"]
                    logo = str(lp) if lp.exists() else None
                exe = str(content / info["exe"]) if info["exe"] else None
                out.append(DiscoveredGame(
                    source=self.id, source_id=pfn, title=info["title"], install_path=str(content),
                    executable=exe, installed=True, cover_local=logo,
                    extra={"aumid": f"{pfn}!{info['app_id']}", "store_id": info["store_id"]},
                ))
        return out

    def launch_plan(self, src, settings, env):
        aumid = src.extra.get("aumid")
        if settings.custom_exe:
            return self.direct_plan(src, settings)
        if not aumid:
            from integrations.base import IntegrationError
            raise IntegrationError("no_executable")
        return LaunchPlan(kind="exe", target="explorer.exe", args=[f"shell:AppsFolder\\{aumid}"],
                          track_dirs=[src.install_path] if src.install_path else [], client_name=self.name)

    def store_target(self, src, title):
        sid = src.extra.get("store_id")
        if sid:
            return f"ms-windows-store://pdp/?productid={sid}"
        return super().store_target(src, title)

    def uninstall_plan(self, src):
        return LaunchPlan(kind="uri", target="ms-settings:appsfeatures", note="open_client_library")
