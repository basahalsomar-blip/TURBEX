"""Updates from GitHub Releases.

* check():    GET https://api.github.com/repos/<owner>/<repo>/releases/latest (public API, no token)
              -> newer version?  + the Setup.exe asset + its .sha256 checksum asset
* download(): saves Setup.exe to %TEMP%, then verifies the SHA-256 published with the release.
              An installer whose checksum is missing or wrong is deleted and never run.
* install():  starts the installer in silent-update mode; it closes TURBEX, replaces the files
              and starts the new version.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from app.version import __version__

log = logging.getLogger(__name__)
API = "https://api.github.com/repos/{repo}/releases/latest"
HEADERS = {"User-Agent": f"TURBEX/{__version__} (update check)", "Accept": "application/vnd.github+json"}
_REPO_RE = re.compile(r"^[A-Za-z0-9_.\-]+/[A-Za-z0-9_.\-]+$")


class UpdateError(Exception):
    """key is an i18n message key."""

    def __init__(self, key: str, detail: str = ""):
        super().__init__(key)
        self.key, self.detail = key, detail


@dataclass
class Release:
    version: str
    tag: str
    name: str
    notes: str
    url: str                 # release page
    asset_name: str
    asset_url: str
    asset_size: int
    sha256_url: Optional[str]
    published: str


def parse_version(v: str) -> tuple:
    v = v.strip().lstrip("vV")
    main = re.split(r"[-+]", v, maxsplit=1)[0]
    parts = []
    for p in main.split("."):
        m = re.match(r"\d+", p)
        parts.append(int(m.group()) if m else 0)
    while len(parts) < 3:
        parts.append(0)
    pre = 0 if "-" in v else 1     # 1.2.0-beta < 1.2.0
    return tuple(parts[:3]) + (pre,)


def is_newer(remote: str, local: str = __version__) -> bool:
    return parse_version(remote) > parse_version(local)


def valid_repo(repo: str) -> bool:
    return bool(repo) and bool(_REPO_RE.match(repo.strip()))


def pick_asset(assets: list) -> Optional[dict]:
    exes = [a for a in assets if a.get("name", "").lower().endswith(".exe")]
    for a in exes:
        if "setup" in a["name"].lower():
            return a
    return exes[0] if exes else None


def parse_release(data: dict) -> Optional[Release]:
    if data.get("draft") or data.get("prerelease"):
        return None
    assets = data.get("assets") or []
    exe = pick_asset(assets)
    if not exe:
        return None
    sha = next((a for a in assets if a.get("name", "").lower() in
                (exe["name"].lower() + ".sha256", "sha256sums.txt", "checksums.txt")), None)
    tag = data.get("tag_name") or ""
    return Release(version=tag.lstrip("vV"), tag=tag, name=data.get("name") or tag, notes=data.get("body") or "",
                   url=data.get("html_url") or "", asset_name=exe["name"], asset_url=exe["browser_download_url"],
                   asset_size=int(exe.get("size") or 0), sha256_url=sha["browser_download_url"] if sha else None,
                   published=data.get("published_at") or "")


def _get(url: str, timeout: float = 15) -> bytes:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def check(repo: str, current: str = __version__) -> Optional[Release]:
    """Returns the newer Release, or None when up to date. Raises UpdateError."""
    if not valid_repo(repo):
        raise UpdateError("upd_err_repo", repo)
    try:
        data = json.loads(_get(API.format(repo=repo.strip())).decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise UpdateError("upd_err_no_release", repo)
        if e.code == 403:
            raise UpdateError("upd_err_rate", "")
        raise UpdateError("upd_err_network", f"HTTP {e.code}")
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise UpdateError("upd_err_network", str(e))
    rel = parse_release(data)
    if rel is None:
        raise UpdateError("upd_err_no_asset", data.get("tag_name", ""))
    log.info("update check: latest=%s current=%s", rel.version, current)
    return rel if is_newer(rel.version, current) else None


def notes_for(notes: str, lang: str) -> str:
    """Release notes may hold both languages:  <!-- en --> ... <!-- ar --> ...
    Returns the part for `lang` (the whole text when there are no markers)."""
    parts = re.split(r"<!--\s*(en|ar)\s*-->", notes or "")
    if len(parts) < 3:
        return (notes or "").strip()
    blocks = {parts[i]: parts[i + 1].strip() for i in range(1, len(parts) - 1, 2)}
    tail = parts[0].strip()
    body = blocks.get(lang) or blocks.get("en") or next(iter(blocks.values()))
    return "\n\n".join(x for x in (tail, body) if x)


def expected_sha256(text: str, asset_name: str) -> Optional[str]:
    """Accepts '<hex>', '<hex>  Setup.exe' or a multi-line checksums file."""
    for line in text.splitlines():
        m = re.match(r"^\s*([0-9a-fA-F]{64})\b\s*\*?(.*)$", line)
        if m and (not m.group(2).strip() or m.group(2).strip() == asset_name):
            return m.group(1).lower()
    return None


def download(rel: Release, progress: Optional[Callable[[int, int], None]] = None,
             dest_dir: Optional[Path] = None) -> Path:
    if not rel.sha256_url:
        raise UpdateError("upd_err_no_checksum", rel.asset_name)
    try:
        want = expected_sha256(_get(rel.sha256_url).decode("utf-8", "replace"), rel.asset_name)
    except (urllib.error.URLError, OSError) as e:
        raise UpdateError("upd_err_network", str(e))
    if not want:
        raise UpdateError("upd_err_no_checksum", rel.asset_name)
    folder = dest_dir or Path(tempfile.gettempdir()) / "TURBEX-update"
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / f"TURBEX-Setup-{rel.version}.exe"
    part = dest.with_suffix(".part")
    h = hashlib.sha256()
    try:
        req = urllib.request.Request(rel.asset_url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=30) as r, open(part, "wb") as fh:
            total = int(r.headers.get("Content-Length") or rel.asset_size or 0)
            done = 0
            while True:
                chunk = r.read(256 * 1024)
                if not chunk:
                    break
                fh.write(chunk)
                h.update(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
    except (urllib.error.URLError, OSError) as e:
        part.unlink(missing_ok=True)
        raise UpdateError("upd_err_network", str(e))
    if h.hexdigest().lower() != want:
        part.unlink(missing_ok=True)
        raise UpdateError("upd_err_checksum", rel.asset_name)
    part.replace(dest)
    return dest


def install(installer: Path) -> None:
    """Start the installer as a silent update. The caller must quit TURBEX right after."""
    if sys.platform != "win32":
        raise UpdateError("upd_err_platform")
    flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
    subprocess.Popen(install_command(installer), creationflags=flags, close_fds=True)


SETUP_ARGS = "/SILENT /SP- /NOCANCEL /CLOSEAPPLICATIONS /UPDATE=1"


def install_command(installer: Path) -> list:
    """PowerShell command that waits for TURBEX to exit (releasing its mutex), then starts Setup.

    (cmd.exe + `start ""` broke: Popen escapes the inner quotes as \\" which cmd does not
    understand, so Windows tried to open "\\\\".)"""
    path = str(installer).replace("'", "''")
    script = f"Start-Sleep -Seconds 3; Start-Process -FilePath '{path}' -ArgumentList '{SETUP_ARGS}'"
    return ["powershell.exe", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden",
            "-ExecutionPolicy", "Bypass", "-Command", script]


def running_installed() -> bool:
    """True when running the installed build (updates only make sense there)."""
    return bool(getattr(sys, "frozen", False))
