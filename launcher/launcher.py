"""Unified game launcher + play-session tracking.

Flow for Play:
  1. pick the source (preferred platform, else the installed one with best priority)
  2. validate: installed, folder present, client present when required
  3. ask the integration for a LaunchPlan (official URI or command line)
  4. start companion apps, then the plan (elevated only if the user enabled it and confirmed)
  5. a SessionTracker watches for processes running from the game's folder and records the
     real session length. If the game process is never seen, no time is recorded (never invented).
"""
from __future__ import annotations

import logging
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable, Optional

from core.env import ScanEnv
from core.models import Game, GameSettings, LaunchPlan, SourceRecord
from database.db import Database
from integrations import catalog
from integrations.base import IntegrationError

log = logging.getLogger(__name__)

MIN_SESSION_SECONDS = 10


class LaunchError(Exception):
    """key is an i18n message key; detail is extra context for the user."""

    def __init__(self, key: str, detail: str = ""):
        super().__init__(key)
        self.key = key
        self.detail = detail


def _norm(p: str) -> str:
    return os.path.normcase(os.path.abspath(p)).rstrip("\\/") + os.sep


def execute_plan(plan: LaunchPlan, admin: bool = False) -> Optional[int]:
    """Start a plan. Returns a PID when known."""
    if plan.kind == "uri":
        if sys.platform == "win32":
            os.startfile(plan.target)  # type: ignore[attr-defined]  # hands the URI to its registered app
        else:
            subprocess.Popen(["xdg-open", plan.target])
        return None
    if admin and sys.platform == "win32":
        import ctypes
        params = subprocess.list2cmdline(plan.args)
        rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", plan.target, params, plan.cwd, 1)
        if rc <= 32:
            raise LaunchError("admin_declined" if rc == 5 else "launch_failed", f"ShellExecute code {rc}")
        return None
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.CREATE_NEW_PROCESS_GROUP | 0x00000008  # DETACHED_PROCESS
    try:
        p = subprocess.Popen([plan.target] + list(plan.args), cwd=plan.cwd or None, creationflags=flags,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             close_fds=True)
    except FileNotFoundError:
        raise LaunchError("exe_missing", plan.target)
    except OSError as e:
        if getattr(e, "winerror", None) == 740:
            raise LaunchError("needs_admin", plan.target)
        raise LaunchError("launch_failed", str(e))
    return p.pid


class SessionTracker(threading.Thread):
    def __init__(self, db: Database, game_id: int, source: str, track_dirs: list, on_end: Callable,
                 close_after: Optional[list] = None, wait_timeout: float = 240, poll: float = 3.0,
                 on_start: Optional[Callable] = None, on_procs: Optional[Callable] = None):
        super().__init__(daemon=True, name=f"session-{game_id}")
        self.db, self.game_id, self.source = db, game_id, source
        self.dirs = [_norm(d) for d in track_dirs if d]
        self.on_end, self.on_start = on_end, on_start
        self.on_procs = on_procs
        self.close_after = close_after or []
        self.wait_timeout, self.poll = wait_timeout, poll
        self._halt = threading.Event()

    def stop(self):
        self._halt.set()

    def _running(self) -> bool:
        import psutil
        found = []
        for p in psutil.process_iter(["exe"]):
            exe = p.info.get("exe")
            if not exe:
                continue
            ne = os.path.normcase(exe)
            if any(ne.startswith(d) for d in self.dirs):
                found.append(p)
                if not self.on_procs:
                    return True
        if found and self.on_procs:
            try:
                self.on_procs(found)
            except Exception:
                log.exception("game boost failed")
        return bool(found)

    def run(self):
        duration = None
        try:
            if not self.dirs:
                log.info("game %s: no folder to watch; session length not recorded", self.game_id)
                return
            t0 = time.time()
            while not self._halt.is_set() and time.time() - t0 < self.wait_timeout:
                if self._running():
                    break
                self._halt.wait(2)
            else:
                log.info("game %s: process not detected within %ss; nothing recorded", self.game_id, self.wait_timeout)
                return
            if self._halt.is_set():
                return
            started = int(time.time())
            sid = self.db.start_session(self.game_id, self.source, started)
            if self.on_start:
                self.on_start(self.game_id)
            last_seen, misses = started, 0
            while not self._halt.is_set():
                if self._running():
                    last_seen, misses = int(time.time()), 0
                else:
                    misses += 1
                    if misses >= 3:
                        break
                self._halt.wait(self.poll)
            duration = self.db.end_session(sid, last_seen)
            if duration < MIN_SESSION_SECONDS:
                self.db.delete_session(sid)
                duration = None
            self._close_companions()
        except Exception:
            log.exception("session tracker failed")
        finally:
            try:
                self.on_end(self.game_id, duration)
            except Exception:
                log.exception("on_end callback failed")

    def _close_companions(self):
        if not self.close_after:
            return
        import psutil
        names = {n.lower() for n in self.close_after}
        for p in psutil.process_iter(["name"]):
            if (p.info.get("name") or "").lower() in names:
                try:
                    p.terminate()
                    log.info("closed %s after session (user setting)", p.info["name"])
                except psutil.Error as e:
                    log.warning("could not close %s: %s", p.info.get("name"), e)


class GameLauncher:
    def __init__(self, db: Database, env: Optional[ScanEnv] = None,
                 on_session_end: Optional[Callable] = None, on_session_start: Optional[Callable] = None,
                 reg=None, power=None):
        self.db = db
        self.env = env or ScanEnv.system()
        self.on_session_end = on_session_end or (lambda gid, dur: None)
        self.on_session_start = on_session_start
        self._trackers: dict = {}
        self._boosts: dict = {}
        from core import boost
        self.reg = reg or (boost.Reg() if sys.platform == "win32" else boost.FakeReg())
        self.tweaks = boost.ExeTweaks(self.reg, lambda: db.get_setting("boost_backup", {}),
                                      lambda b: db.set_setting("boost_backup", b))
        self.power = boost.PowerBoost(power or boost.Power(), self._setting, db.set_setting)

    def _setting(self, key):
        from settings.app_settings import DEFAULTS
        return self.db.get_setting(key, DEFAULTS.get(key))

    def recover(self) -> None:
        """At startup: undo a power plan left switched by a crash."""
        if not self._boosts:
            self.power.restore()

    def _boost_exes(self, game: Game, src: SourceRecord, settings: GameSettings, plan: LaunchPlan) -> list:
        from integrations.base import find_main_exe
        exes = list(settings.boost_exes)
        if settings.custom_exe:
            exes.append(settings.custom_exe)
        if plan.kind == "exe" and plan.target.lower().endswith(".exe"):
            exes.append(plan.target)
        if not exes and src.install_path:
            main = find_main_exe(src.install_path, game.title)
            if main:
                exes.append(main)
        return exes

    def _remember_exes(self, game_id: int, exes: list) -> None:
        gs = self.db.get_game_settings(game_id)
        merged = list(dict.fromkeys(gs.boost_exes + exes))[-10:]
        if merged != gs.boost_exes:
            gs.boost_exes = merged
            self.db.save_game_settings(gs)

    # -------------------------------------------------------------- source selection
    @staticmethod
    def pick_source(game: Game, settings: GameSettings) -> Optional[SourceRecord]:
        if settings.preferred_source:
            for s in game.sources:
                if s.source == settings.preferred_source and s.installed:
                    return s
        inst = sorted([s for s in game.sources if s.installed], key=lambda s: catalog.source_priority(s.source))
        return inst[0] if inst else None

    def prepare(self, game: Game) -> tuple:
        settings = self.db.get_game_settings(game.id)
        src = self.pick_source(game, settings)
        if src is None:
            raise LaunchError("not_installed")
        integ = catalog.get(src.source)
        if integ is None:
            raise LaunchError("integration_missing", src.source)
        if src.install_path and not Path(src.install_path).exists() and not settings.custom_exe:
            raise LaunchError("path_missing", src.install_path)
        if settings.custom_exe and not Path(settings.custom_exe).exists():
            raise LaunchError("exe_missing", settings.custom_exe)
        try:
            plan = integ.launch_plan(src, settings, self.env)
        except IntegrationError as e:
            raise LaunchError(str(e), integ.name)
        return src, settings, plan

    def is_running(self, game_id: int) -> bool:
        t = self._trackers.get(game_id)
        return bool(t and t.is_alive())

    def launch(self, game: Game, admin_confirmed: bool = False) -> LaunchPlan:
        if self.is_running(game.id):
            raise LaunchError("already_running")
        src, settings, plan = self.prepare(game)
        want_admin = settings.run_as_admin and plan.kind == "exe"
        if want_admin and not admin_confirmed:
            raise LaunchError("admin_confirm_required")
        for app in settings.companion_apps:
            if app and Path(app).exists():
                try:
                    execute_plan(LaunchPlan(kind="exe", target=app, cwd=str(Path(app).parent)))
                except LaunchError as e:
                    log.warning("companion app %s failed: %s", app, e.detail)
        from core import boost
        opts = boost.resolve(self._setting, settings, game.title, game.categories)
        session = None
        if opts:
            session = boost.BoostSession(opts, self.tweaks, self.power,
                                         lambda exes, gid=game.id: self._remember_exes(gid, exes))
            try:
                session.before_launch(self._boost_exes(game, src, settings, plan))
            except Exception:
                log.exception("game boost: before_launch failed")
            plan.boost = list(session.applied)
        log.info("launch game=%s source=%s plan=%s %s %s boost=%s", game.id, src.source, plan.kind, plan.target,
                 plan.args, plan.boost)
        try:
            execute_plan(plan, admin=want_admin)
        except Exception:
            if session:
                session.end()
            raise
        if session:
            self._boosts[game.id] = session
        tracker = SessionTracker(self.db, game.id, src.source, plan.track_dirs, self._ended,
                                 close_after=settings.close_after if settings.close_after_enabled else [],
                                 on_start=self.on_session_start,
                                 on_procs=session.on_processes if session else None)
        self._trackers[game.id] = tracker
        tracker.start()
        return plan

    def _ended(self, game_id, duration):
        self._trackers.pop(game_id, None)
        session = self._boosts.pop(game_id, None)
        if session:
            try:
                session.end()
            except Exception:
                log.exception("game boost: end failed")
        self.on_session_end(game_id, duration)

    def stop_all(self):
        trackers = list(self._trackers.values())
        for t in trackers:
            t.stop()
        for t in trackers:   # let them close their sessions with the real last-seen time
            t.join(timeout=2)

    # -------------------------------------------------------------- other actions
    def store_target(self, game: Game) -> Optional[str]:
        src = game.primary_source
        if not src:
            return None
        integ = catalog.get(src.source)
        return integ.store_target(src, game.title) if integ else None

    def install_target(self, game: Game) -> Optional[str]:
        for s in game.sources:
            integ = catalog.get(s.source)
            if integ:
                t = integ.install_target(s, game.title)
                if t:
                    return t
        return self.store_target(game)

    def uninstall_plan(self, game: Game) -> Optional[LaunchPlan]:
        src = next((s for s in game.sources if s.installed), None)
        if not src:
            return None
        integ = catalog.get(src.source)
        return integ.uninstall_plan(src) if integ else None

    def open_uri(self, target: str) -> None:
        execute_plan(LaunchPlan(kind="uri", target=target))
