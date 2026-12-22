"""Riot Client: products are described in %ProgramData%\\Riot Games\\Metadata\\<product>.<patchline>\\
<product>.<patchline>.product_settings.yaml; the client path is in RiotClientInstalls.json.
Launch with the client's own switches: RiotClientServices.exe --launch-product=X --launch-patchline=Y
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from core.models import DiscoveredGame, LaunchPlan
from integrations.base import Integration, IntegrationError

NAMES = {"league_of_legends": "League of Legends", "valorant": "VALORANT", "bacon": "Legends of Runeterra",
         "lion": "2XKO", "riot_client": None}
_KV = re.compile(r'^\s*"?([A-Za-z0-9_]+)"?\s*:\s*"?(.*?)"?\s*$')


def _yaml_flat(text: str) -> dict:
    out = {}
    for line in text.splitlines():
        m = _KV.match(line)
        if m and m.group(2):
            out[m.group(1)] = m.group(2)
    return out


class RiotIntegration(Integration):
    id = "riot"
    name = "Riot Client"
    color = "#eb0029"
    priority = 40
    client_required = True
    store_search_url = None

    def _base(self, env) -> Path:
        return env.program_data / "Riot Games"

    def client_path(self, env):
        f = self._base(env) / "RiotClientInstalls.json"
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        for k in ("rc_default", "rc_live", "rc_beta"):
            p = data.get(k)
            if p and Path(p).exists():
                return p
        return None

    def is_available(self, env):
        return (self._base(env) / "Metadata").is_dir() or self.client_path(env) is not None

    def discover(self, env):
        meta = self._base(env) / "Metadata"
        out = []
        if not meta.is_dir():
            return out
        for d in meta.iterdir():
            if not d.is_dir() or "." not in d.name:
                continue
            product, patchline = d.name.split(".", 1)
            if NAMES.get(product, "") is None:
                continue  # the client itself
            f = d / f"{d.name}.product_settings.yaml"
            if not f.exists():
                continue
            kv = _yaml_flat(f.read_text(encoding="utf-8", errors="replace"))
            path = kv.get("product_install_full_path") or kv.get("product_install_root") or ""
            path = path.replace("/", "\\")
            out.append(DiscoveredGame(
                source=self.id, source_id=d.name, title=NAMES.get(product) or product.replace("_", " ").title(),
                install_path=path, installed=bool(path) and Path(path).is_dir(),
                extra={"product": product, "patchline": patchline},
            ))
        return out

    def launch_plan(self, src, settings, env):
        client = self.client_path(env)
        if not client:
            raise IntegrationError("client_missing")
        product = src.extra.get("product") or src.source_id.split(".")[0]
        patch = src.extra.get("patchline") or "live"
        return LaunchPlan(kind="exe", target=client, args=[f"--launch-product={product}", f"--launch-patchline={patch}"],
                          track_dirs=[src.install_path] if src.install_path else [], client_name=self.name)

    def store_target(self, src, title):
        return "https://www.riotgames.com/en/our-games"

    def uninstall_plan(self, src):
        return None  # Riot provides uninstall only from its own client / Windows Settings
