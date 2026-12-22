"""Core data models shared across TURBEX modules."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class DiscoveredGame:
    """A game as reported by an integration during a scan (not yet in the DB)."""
    source: str
    source_id: str
    title: str
    install_path: Optional[str] = None
    executable: Optional[str] = None
    installed: bool = True
    platform_playtime_min: Optional[int] = None   # only when the platform really reports it
    platform_last_played: Optional[int] = None    # epoch seconds, platform-reported
    uninstall_cmd: Optional[str] = None
    cover_local: Optional[str] = None             # cover file already on disk (e.g. Steam cache)
    hero_local: Optional[str] = None
    extra: dict = field(default_factory=dict)


@dataclass
class SourceRecord:
    """One platform entry of a game stored in the DB (a game may have several)."""
    id: int
    game_id: int
    source: str
    source_id: str
    install_path: Optional[str]
    executable: Optional[str]
    installed: bool
    platform_playtime_min: Optional[int]
    platform_last_played: Optional[int]
    uninstall_cmd: Optional[str]
    cover_local: Optional[str]
    hero_local: Optional[str]
    extra: dict

    @classmethod
    def from_row(cls, r) -> "SourceRecord":
        return cls(
            id=r["id"], game_id=r["game_id"], source=r["source"], source_id=r["source_id"],
            install_path=r["install_path"], executable=r["executable"], installed=bool(r["installed"]),
            platform_playtime_min=r["platform_playtime_min"], platform_last_played=r["platform_last_played"],
            uninstall_cmd=r["uninstall_cmd"], cover_local=r["cover_local"], hero_local=r["hero_local"],
            extra=json.loads(r["extra_json"] or "{}"),
        )


@dataclass
class GameSettings:
    game_id: int
    launch_mode: str = "auto"            # auto | client | direct
    launch_args: str = ""
    custom_exe: str = ""
    preferred_source: str = ""
    run_as_admin: bool = False
    companion_apps: list = field(default_factory=list)   # list of exe paths started with the game
    close_after: list = field(default_factory=list)      # process names closed after the session
    close_after_enabled: bool = False
    # Game Boost profile (core/boost.py): auto | gpu | fps | balanced | custom | off
    boost_mode: str = "auto"
    boost_priority: Optional[str] = None    # custom only: "high" | "above_normal" | ""
    boost_power: Optional[bool] = None
    boost_gpu: Optional[bool] = None
    boost_fso: Optional[bool] = None
    boost_close_bg: Optional[bool] = None
    boost_exes: list = field(default_factory=list)   # game exes seen while playing (for GPU/FSO tweaks)


@dataclass
class Game:
    id: int
    title: str
    norm_key: str
    cover_path: Optional[str]
    hero_path: Optional[str]
    cover_user: bool
    favorite: bool
    hidden: bool
    notes: str
    added_at: int
    last_played: Optional[int]          # TURBEX-tracked or platform-reported, whichever is newer
    tracked_seconds: int = 0            # time TURBEX itself recorded
    launch_count: int = 0
    sources: list = field(default_factory=list)   # list[SourceRecord]
    categories: list = field(default_factory=list)  # list[str]

    @property
    def installed(self) -> bool:
        return any(s.installed for s in self.sources)

    @property
    def platforms(self) -> list:
        return [s.source for s in self.sources]

    @property
    def platform_playtime_min(self) -> Optional[int]:
        vals = [s.platform_playtime_min for s in self.sources if s.platform_playtime_min]
        return max(vals) if vals else None

    @property
    def primary_source(self) -> Optional[SourceRecord]:
        inst = [s for s in self.sources if s.installed]
        pool = inst or self.sources
        return pool[0] if pool else None

    @property
    def install_path(self) -> Optional[str]:
        s = self.primary_source
        return s.install_path if s else None


@dataclass
class LaunchPlan:
    """How to start something. Produced by an integration; executed by the launcher."""
    kind: str                       # "uri" | "exe"
    target: str                     # URI or path to executable
    args: list = field(default_factory=list)
    cwd: Optional[str] = None
    track_dirs: list = field(default_factory=list)   # folders whose processes count as "the game"
    client_name: Optional[str] = None                # platform client involved, for messages
    note: Optional[str] = None
    boost: list = field(default_factory=list)        # i18n keys of the Game Boost items applied


def dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False)
