"""Games added by the user: standalone Windows games, emulators + ROMs, anything with an .exe."""
from __future__ import annotations

from core.models import LaunchPlan
from integrations.base import Integration


class ManualIntegration(Integration):
    """Not scanned: entries are created by the user (or confirmed from a folder scan)."""
    id = "manual"
    name = "Windows"
    color = "#9aa4b2"
    priority = 60

    def is_available(self, env):
        return True

    def discover(self, env):
        return []

    def launch_plan(self, src, settings, env) -> LaunchPlan:
        return self.direct_plan(src, settings)

    def store_target(self, src, title):
        return None


class EmulatorIntegration(ManualIntegration):
    """Same mechanics; separate id so emulated games can be filtered as their own platform."""
    id = "emulator"
    name = "Emulator"
    color = "#ff7ab6"
    priority = 65
