"""Plugin loader with integrity + trust checks.

A plugin is a folder in %APPDATA%\\TURBEX\\plugins\\<folder>\\ containing:

    plugin.json   {"id": "itch", "name": "itch.io", "version": "1.0.0", "author": "...",
                   "entry": "plugin.py", "class": "ItchIntegration", "sha256": "<hex of entry file>"}
    plugin.py     defines a subclass of integrations.base.Integration

Before any plugin code runs:
  1. the manifest must be valid and its id must not clash with a built-in integration;
  2. the SHA-256 of the entry file must equal the manifest's "sha256" (detects tampering/corruption);
  3. the user must have explicitly trusted that exact hash in Settings > Plugins.
     If the file changes later, the hash no longer matches the trusted one and the plugin is blocked.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from integrations import catalog
from integrations.base import Integration

log = logging.getLogger(__name__)
_ID = re.compile(r"^[a-z0-9_\-]{2,32}$")


@dataclass
class PluginInfo:
    folder: str
    id: str = ""
    name: str = ""
    version: str = ""
    author: str = ""
    sha256: str = ""
    status: str = "unknown"   # loaded | untrusted | invalid | hash_mismatch | error
    message: str = ""
    manifest: dict = field(default_factory=dict)


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def inspect_plugin(folder: Path) -> PluginInfo:
    info = PluginInfo(folder=str(folder))
    mf = folder / "plugin.json"
    try:
        m = json.loads(mf.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        info.status, info.message = "invalid", f"plugin.json: {e}"
        return info
    info.manifest = m
    info.id, info.name = str(m.get("id", "")), str(m.get("name", ""))
    info.version, info.author = str(m.get("version", "")), str(m.get("author", ""))
    entry = m.get("entry", "")
    if not _ID.match(info.id) or not info.name or not entry or not m.get("class") or not m.get("sha256"):
        info.status, info.message = "invalid", "manifest is missing id/name/entry/class/sha256"
        return info
    if info.id in catalog.BUILTIN_IDS:
        info.status, info.message = "invalid", "id clashes with a built-in integration"
        return info
    ep = (folder / entry).resolve()
    if folder.resolve() not in ep.parents or not ep.is_file():
        info.status, info.message = "invalid", "entry file must be inside the plugin folder"
        return info
    actual = file_sha256(ep)
    info.sha256 = actual
    if actual.lower() != str(m["sha256"]).lower():
        info.status, info.message = "hash_mismatch", "entry file does not match the manifest checksum"
        return info
    info.status = "untrusted"
    return info


def discover_plugins(plugins_dir: Path) -> list:
    if not plugins_dir.is_dir():
        return []
    return [inspect_plugin(d) for d in sorted(plugins_dir.iterdir()) if d.is_dir()]


def load_trusted(plugins_dir: Path, trusted: dict) -> list:
    """trusted: {plugin_id: sha256} approved by the user. Returns PluginInfo for every plugin found."""
    results = []
    for info in discover_plugins(plugins_dir):
        if info.status != "untrusted":
            results.append(info)
            continue
        if trusted.get(info.id, "").lower() != info.sha256.lower():
            info.message = "not trusted yet" if info.id not in trusted else "changed since you trusted it"
            results.append(info)
            continue
        try:
            obj = _instantiate(Path(info.folder), info.manifest)
            catalog.register(obj)
            info.status, info.message = "loaded", ""
        except Exception as e:  # plugin bugs must not take TURBEX down
            log.exception("plugin %s failed", info.id)
            info.status, info.message = "error", str(e)
        results.append(info)
    return results


def _instantiate(folder: Path, m: dict) -> Integration:
    spec = importlib.util.spec_from_file_location(f"turbex_plugin_{m['id']}", folder / m["entry"])
    if spec is None or spec.loader is None:
        raise ImportError("cannot load entry")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    cls = getattr(mod, m["class"], None)
    if not isinstance(cls, type) or not issubclass(cls, Integration):
        raise TypeError("class is not an Integration")
    obj = cls()
    if obj.id != m["id"]:
        raise ValueError("Integration.id must equal manifest id")
    return obj
