"""Library scanner: asks each integration for installed games and syncs them into the DB.

Only reads platform metadata (manifests, registry) and folders the user configured - never the
whole disk. Each integration runs isolated: one failing platform never stops the others.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

from core.env import ScanEnv
from database.db import Database
from integrations import catalog

log = logging.getLogger(__name__)


@dataclass
class PlatformResult:
    id: str
    name: str
    available: bool = False
    found: int = 0
    added: int = 0
    missing: int = 0
    error: Optional[str] = None
    seconds: float = 0.0


@dataclass
class ScanReport:
    results: list = field(default_factory=list)
    started: float = field(default_factory=time.time)
    finished: float = 0.0

    @property
    def total_found(self) -> int:
        return sum(r.found for r in self.results)

    @property
    def total_added(self) -> int:
        return sum(r.added for r in self.results)


class LibraryScanner:
    def __init__(self, db: Database, env: Optional[ScanEnv] = None):
        self.db = db
        self.env = env or ScanEnv.system()

    def scan(self, progress: Optional[Callable[[str, int, int], None]] = None,
             only: Optional[list] = None, disabled: Optional[list] = None) -> ScanReport:
        report = ScanReport()
        integrations = [i for i in catalog.scannable()
                        if (only is None or i.id in only) and i.id not in (disabled or [])]
        for n, integ in enumerate(integrations):
            if progress:
                progress(integ.name, n, len(integrations))
            res = PlatformResult(id=integ.id, name=integ.name)
            t0 = time.perf_counter()
            try:
                res.available = integ.is_available(self.env)
                if res.available:
                    games = integ.discover(self.env)
                    res.found = len(games)
                    stats = self.db.sync_source(integ.id, games, complete=True)
                    res.added, res.missing = stats["added"], stats["missing"]
            except Exception as e:
                log.exception("Integration %s failed", integ.id)
                res.error = f"{type(e).__name__}: {e}"
            res.seconds = time.perf_counter() - t0
            log.info("scan %-10s available=%s found=%d added=%d missing=%d err=%s (%.2fs)", integ.id,
                     res.available, res.found, res.added, res.missing, res.error, res.seconds)
            report.results.append(res)
        self.db.refresh_manual_status()
        if progress:
            progress("", len(integrations), len(integrations))
        report.finished = time.time()
        return report
