"""The set of integrations TURBEX knows about (built-in + trusted plugins)."""
from __future__ import annotations

from typing import Optional

from integrations.base import Integration
from integrations.battlenet import BattleNetIntegration
from integrations.ea import EAIntegration
from integrations.epic import EpicIntegration
from integrations.gog import GogIntegration
from integrations.manual import EmulatorIntegration, ManualIntegration
from integrations.riot import RiotIntegration
from integrations.rockstar import RockstarIntegration
from integrations.steam import SteamIntegration
from integrations.ubisoft import UbisoftIntegration
from integrations.xbox import XboxIntegration

_BUILTIN = [SteamIntegration(), EpicIntegration(), XboxIntegration(), GogIntegration(), BattleNetIntegration(),
            UbisoftIntegration(), RiotIntegration(), EAIntegration(), RockstarIntegration(),
            ManualIntegration(), EmulatorIntegration()]
_REGISTRY: dict = {i.id: i for i in _BUILTIN}
BUILTIN_IDS = frozenset(_REGISTRY)


def all_integrations() -> list:
    return list(_REGISTRY.values())


def scannable() -> list:
    return [i for i in _REGISTRY.values() if i.id not in ("manual", "emulator")]


def get(source_id: str) -> Optional[Integration]:
    return _REGISTRY.get(source_id)


def register(integration: Integration) -> None:
    if integration.id in BUILTIN_IDS:
        raise ValueError(f"plugin id '{integration.id}' clashes with a built-in integration")
    _REGISTRY[integration.id] = integration


def unregister(source_id: str) -> None:
    if source_id not in BUILTIN_IDS:
        _REGISTRY.pop(source_id, None)


def source_priority(source_id: str) -> int:
    i = _REGISTRY.get(source_id)
    return i.priority if i else 99


def display_name(source_id: str) -> str:
    i = _REGISTRY.get(source_id)
    return i.name if i else source_id


def color(source_id: str) -> str:
    i = _REGISTRY.get(source_id)
    return i.color if i else "#888888"
