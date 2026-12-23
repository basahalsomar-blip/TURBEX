"""AppController: the bridge between the Qt UI and the core (DB, scanner, launcher, covers).

All slow work (scans, cover downloads, folder scans) runs on QThreadPool workers; results come
back through Qt signals so the UI thread never blocks.
"""
from __future__ import annotations

import logging
import os
import subprocess
import time
import traceback
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal, Slot
from PySide6.QtWidgets import QMessageBox, QWidget

from app import paths
from app.i18n import tr
from core.covers import CoverService
from core.env import ScanEnv
from core.models import Game, LaunchPlan
from core.search import SearchIndex
from database.db import Database
from integrations import catalog
from launcher.launcher import GameLauncher, LaunchError, execute_plan
from scanner.folder_scan import scan_folders
from scanner.scanner import LibraryScanner
from settings.app_settings import AppSettings
from gamestats.stats import fmt_duration
from ui.widgets.covers import cover_cache

log = logging.getLogger(__name__)


class _Signals(QObject):
    done = Signal(object)
    failed = Signal(str)
    progress = Signal(str, int, int)
    item = Signal(object)


class Worker(QRunnable):
    # Callers usually drop their reference right after pool.start(w). Without one here, Python
    # collects the Worker and its _Signals while it runs, and the queued done/failed signal is
    # silently lost (that left "Checking for updates…" stuck forever). Held until delivered.
    _live: set = set()

    def __init__(self, fn: Callable, *args, **kwargs):
        super().__init__()
        self.fn, self.args, self.kwargs = fn, args, kwargs
        self.s = _Signals()
        self.setAutoDelete(False)
        Worker._live.add(self)
        self.s.done.connect(self._release)
        self.s.failed.connect(self._release)

    def _release(self, *_):
        # runs on the UI thread; let the other slots of this emission run first
        QTimer.singleShot(0, lambda: Worker._live.discard(self))

    @Slot()
    def run(self):
        try:
            res = self.fn(*self.args, **self.kwargs)
        except Exception as e:
            if hasattr(e, "key"):   # expected, user-facing errors (UpdateError, LaunchError)
                log.warning("worker: %s %s", e.key, getattr(e, "detail", ""))
                self.s.failed.emit(tr(e.key, d=getattr(e, "detail", "")))
            else:
                log.error("worker failed: %s", traceback.format_exc())
                self.s.failed.emit(f"{type(e).__name__}: {e}")
        else:
            self.s.done.emit(res)


class AppController(QObject):
    library_changed = Signal()
    covers_changed = Signal(int)          # game id
    scan_progress = Signal(str, int, int)
    scan_state = Signal(bool)
    toast = Signal(str, str)              # message, kind: info|success|error
    running_changed = Signal(int, bool)
    window_action = Signal(str)           # minimize | tray | quit
    update_found = Signal(object, bool)   # core.updater.Release, manual check
    update_status = Signal(str, str)      # message, kind
    update_progress = Signal(int)         # percent
    session_finished = Signal(int, object)  # game id, seconds played
    _db_changed = Signal(str)
    _session_end = Signal(int, object)
    _session_start = Signal(int)

    def __init__(self, db: Database):
        super().__init__()
        self.db = db
        self.settings = AppSettings(db)
        self.env = ScanEnv.system()
        self.pool = QThreadPool.globalInstance()
        self.pool.setMaxThreadCount(max(4, self.pool.maxThreadCount()))
        self.games: list = []
        self.index = SearchIndex([])
        self.scanning = False
        self._covers_busy = False
        self._update_busy = False
        self.pending_release = None
        self.launcher = GameLauncher(db, self.env, on_session_end=lambda g, d: self._session_end.emit(g, d),
                                     on_session_start=lambda g: self._session_start.emit(g))
        self.launcher.recover()   # a crash must never leave the performance power plan switched on
        self._refresh_timer = QTimer(self, singleShot=True, interval=120)
        self._refresh_timer.timeout.connect(self.reload)
        self._db_changed.connect(self._on_db_changed)
        self._session_end.connect(self._on_session_end)
        self._session_start.connect(lambda gid: self.running_changed.emit(gid, True))
        db.on_change(lambda kind: self._db_changed.emit(kind))
        db.close_dangling_sessions()
        self.reload()

    # ------------------------------------------------------------------ data
    def _on_db_changed(self, kind: str):
        if kind in ("games", "sessions", "covers"):
            self._refresh_timer.start()

    def reload(self):
        self.games = self.db.list_games()
        self.index = SearchIndex(self.games)
        self.library_changed.emit()

    def game(self, game_id: int) -> Optional[Game]:
        for g in self.games:
            if g.id == game_id:
                return g
        return self.db.get_game(game_id)

    # ------------------------------------------------------------------ scanning
    def start_scan(self, silent: bool = False):
        if self.scanning:
            return
        self.scanning = True
        self.scan_state.emit(True)
        disabled = self.settings.get("disabled_integrations") or []

        def job(progress_signal):
            return LibraryScanner(self.db, self.env).scan(
                progress=lambda n, i, t: progress_signal.emit(n, i, t), disabled=disabled)

        w = Worker(lambda: None)
        w.fn = lambda: job(w.s.progress)
        w.s.progress.connect(self.scan_progress)
        w.s.done.connect(lambda rep: self._scan_done(rep, silent))
        w.s.failed.connect(self._scan_failed)
        self.pool.start(w)

    def _scan_done(self, report, silent):
        self.scanning = False
        self.scan_state.emit(False)
        self.reload()
        errs = [r.name for r in report.results if r.error]
        if not silent or (report.total_added and self.settings.get("notify_scan_done")):
            self.toast.emit(tr("scan_done", found=report.total_found, added=report.total_added), "success")
        if errs:
            self.toast.emit(tr("scan_errors", p=", ".join(errs)), "error")
        self.fetch_covers()

    def _scan_failed(self, msg):
        self.scanning = False
        self.scan_state.emit(False)
        self.toast.emit(tr("err_generic", d=msg), "error")

    def scan_user_folders(self, on_result: Callable):
        folders = self.settings.get("scan_folders") or []
        known = [s.install_path for g in self.db.list_games(include_hidden=True) for s in g.sources]
        w = Worker(scan_folders, folders, known)
        w.s.done.connect(on_result)
        w.s.failed.connect(lambda m: self.toast.emit(tr("err_generic", d=m), "error"))
        self.pool.start(w)

    # ------------------------------------------------------------------ covers
    def fetch_covers(self, only: Optional[list] = None):
        if self._covers_busy:
            return
        svc = CoverService(paths.covers_dir(), allow_network=bool(self.settings.get("covers_network")),
                           allow_title_search=bool(self.settings.get("covers_title_search")))
        attempts = {int(k): v for k, v in (self.db.get_setting("cover_attempts", {}) or {}).items()}
        recent = time.time() - 3 * 86400   # don't hit the network for the same game more than every 3 days
        todo = [g for g in self.db.list_games(include_hidden=True)
                if (only is None or g.id in only) and
                (not g.cover_path or not Path(g.cover_path).exists() or not g.hero_path) and
                (only is not None or attempts.get(g.id, 0) < recent)]
        if not todo:
            return
        self._covers_busy = True
        w = Worker(lambda: None)

        def job():
            now = int(time.time())
            for g in todo:
                attempts[g.id] = now
                try:
                    c, h = svc.resolve(g)
                    if c != g.cover_path or h != g.hero_path:
                        self.db.set_cover_auto(g.id, c, h)
                        w.s.item.emit(g.id)
                except Exception:
                    log.exception("cover for %s failed", g.title)
            self.db.set_setting("cover_attempts", {str(k): v for k, v in attempts.items()})
            return len(todo)
        w.fn = job
        w.s.item.connect(lambda gid: (cover_cache().invalidate(), self.covers_changed.emit(int(gid)),
                                      self._refresh_timer.start()))
        w.s.done.connect(lambda _: setattr(self, "_covers_busy", False))
        w.s.failed.connect(lambda _: setattr(self, "_covers_busy", False))
        self.pool.start(w)

    # ------------------------------------------------------------------ launching
    def play(self, game_id: int, parent: Optional[QWidget] = None):
        g = self.game(game_id)
        if not g:
            return
        if not g.installed:
            self.open_store(game_id)
            return
        try:
            try:
                plan = self.launcher.launch(g)
            except LaunchError as e:
                if e.key != "admin_confirm_required":
                    raise
                r = QMessageBox.question(parent, tr("confirm_admin_title"), tr("confirm_admin_body", t=g.title))
                if r != QMessageBox.StandardButton.Yes:
                    return
                plan = self.launcher.launch(g, admin_confirmed=True)
        except LaunchError as e:
            self.toast.emit(tr("err_" + e.key, d=e.detail), "error")
            return
        except Exception as e:
            log.exception("launch failed")
            self.toast.emit(tr("err_generic", d=str(e)), "error")
            return
        if plan.note == "open_client_only":
            self.toast.emit(tr("err_open_client_only", d=plan.client_name or ""), "info")
        elif plan.client_name and plan.kind == "uri":
            self.toast.emit(tr("launching_via", t=g.title, p=plan.client_name), "info")
        else:
            self.toast.emit(tr("launching", t=g.title), "info")
        if plan.boost:
            from ui.perf import profile_name
            from core.boost import effective_profile
            prof = effective_profile(self.settings.get, self.db.get_game_settings(game_id), g.title, g.categories)
            items = "، ".join(tr(k) for k in plan.boost) if self.settings.get("language") == "ar" \
                else ", ".join(tr(k) for k in plan.boost)
            self.toast.emit(tr("boost_toast", t=profile_name(prof), items=items), "success")
        self.running_changed.emit(game_id, True)
        act = self.settings.get("on_game_launch")
        if act in ("minimize", "tray"):
            QTimer.singleShot(1200, lambda: self.window_action.emit(act))

    def _on_session_end(self, game_id: int, duration):
        self.running_changed.emit(game_id, False)
        self.reload()
        self.session_finished.emit(game_id, duration)
        g = self.game(game_id)
        if duration and g and self.settings.get("notify_session_end"):
            from app.i18n import language
            self.toast.emit(tr("session_ended", t=g.title, d=fmt_duration(duration, language())), "success")

    def is_running(self, game_id: int) -> bool:
        return self.launcher.is_running(game_id)

    def open_store(self, game_id: int):
        g = self.game(game_id)
        target = self.launcher.install_target(g) if g and not g.installed else self.launcher.store_target(g) if g else None
        if not target:
            return
        self._open(target)

    def open_store_page(self, game_id: int):
        g = self.game(game_id)
        t = self.launcher.store_target(g) if g else None
        if t:
            self._open(t)

    def has_store(self, game: Game) -> bool:
        return bool(self.launcher.store_target(game))

    def _open(self, target: str):
        try:
            self.launcher.open_uri(target)
        except OSError as e:
            self.toast.emit(tr("err_generic", d=str(e)), "error")

    def uninstall_supported(self, game: Game) -> bool:
        return self.launcher.uninstall_plan(game) is not None

    def uninstall(self, game_id: int, parent=None):
        g = self.game(game_id)
        plan = self.launcher.uninstall_plan(g) if g else None
        if not plan:
            return
        src = next((s for s in g.sources if s.installed), g.primary_source)
        pname = catalog.display_name(src.source) if src else ""
        if plan.note == "open_client_library":
            self._open(plan.target)
            self.toast.emit(tr("err_open_client_library", d=pname), "info")
            return
        r = QMessageBox.question(parent, tr("confirm_uninstall_title"), tr("confirm_uninstall_body", p=pname, t=g.title))
        if r != QMessageBox.StandardButton.Yes:
            return
        try:
            execute_plan(plan)
        except (LaunchError, OSError) as e:
            self.toast.emit(tr("err_generic", d=getattr(e, "detail", str(e))), "error")
            return
        # rescan a little later so the status updates once the platform finished
        QTimer.singleShot(60_000, lambda: self.start_scan(silent=True))

    def open_folder(self, game_id: int):
        g = self.game(game_id)
        p = g.install_path if g else None
        if p and Path(p).exists():
            os.startfile(p)  # type: ignore[attr-defined]
        else:
            self.toast.emit(tr("err_path_missing"), "error")

    # ------------------------------------------------------------------ library edits
    def toggle_favorite(self, game_id: int):
        g = self.game(game_id)
        if g:
            self.db.update_game(game_id, favorite=not g.favorite)

    def remove_from_library(self, game_id: int, parent=None) -> bool:
        g = self.game(game_id)
        if not g:
            return False
        r = QMessageBox.question(parent, tr("confirm_remove_title"), tr("confirm_remove_body", t=g.title))
        if r != QMessageBox.StandardButton.Yes:
            return False
        self.db.remove_game(game_id)
        return True

    def add_manual(self, title, exe, args="", cover=None, kind="manual") -> int:
        gid = self.db.add_manual_game(title, exe, args, cover, source=kind)
        self.fetch_covers(only=[gid])
        return gid

    # ------------------------------------------------------------------ apps by the same developer
    def companion_path(self, c):
        from core.companions import find
        try:
            return find(c, self.env.registry, str(self.env.local_appdata))
        except Exception:
            log.exception("companion detection failed")
            return None

    def open_companion(self, c):
        """Start it when installed, otherwise open its official GitHub Releases page."""
        path = self.companion_path(c)
        try:
            # ShellExecute: Windows itself shows the UAC prompt if the app asks for admin rights
            execute_plan(LaunchPlan(kind="uri", target=path or c.page))
            if path:
                self.toast.emit(tr("companion_started", n=c.name), "info")
        except LaunchError as e:
            self.toast.emit(tr("err_" + e.key, d=e.detail), "error")
        except OSError as e:
            if getattr(e, "winerror", None) != 1223:      # 1223 = user said No to the UAC prompt
                self.toast.emit(tr("err_generic", d=str(e)), "error")

    # ------------------------------------------------------------------ game boost
    def set_boost_mode(self, game_id: int, mode: str):
        gs = self.db.get_game_settings(game_id)
        gs.boost_mode = mode
        self.db.save_game_settings(gs)
        self.boost_profile_changed(game_id)
        g = self.game(game_id)
        if g:
            from ui.perf import mode_label
            self.toast.emit(f"⚡ {g.title}: {mode_label(self, g, mode)}", "info")

    def boost_profile_changed(self, game_id: int):
        """Undo per-exe Windows tweaks the game's new profile no longer uses."""
        from core import boost
        g = self.game(game_id)
        gs = self.db.get_game_settings(game_id)
        opts = boost.resolve(self.settings.get, gs, g.title if g else "", g.categories if g else ())
        kinds = [k for k in ("gpu", "fso") if not (opts and getattr(opts, k))]
        if kinds and gs.boost_exes:
            self.launcher.tweaks.revert(gs.boost_exes, kinds)

    def undo_boost_changes(self) -> int:
        n = self.launcher.tweaks.revert()
        if not any(self.launcher.is_running(g.id) for g in self.games):
            self.launcher.power.restore()
        return n

    def power_boost_kind(self) -> str:
        from core import boost
        p = boost.Power()
        try:
            if p.best_scheme():
                return "scheme"
        except Exception:
            pass
        return "overlay" if p.get_overlay() is not None else "none"

    # ------------------------------------------------------------------ updates
    def update_repo(self) -> str:
        from app.version import GITHUB_REPO
        return (self.settings.get("update_repo") or "").strip() or GITHUB_REPO

    def check_updates(self, manual: bool = False):
        """Runs in a worker. Emits update_found(release) or update_status(text, kind)."""
        from core import updater
        if self._update_busy:
            return
        self._update_busy = True
        if manual:
            self.update_status.emit(tr("checking_updates"), "info")
        w = Worker(updater.check, self.update_repo())

        def done(rel):
            self._update_busy = False
            self.settings.set("last_update_check", int(time.time()))
            if rel is None:
                from app.version import __version__
                if manual:
                    self.update_status.emit(tr("up_to_date", v=__version__), "success")
                return
            if not manual and self.settings.get("skipped_version") == rel.version:
                return
            self.pending_release = rel
            self.update_found.emit(rel, manual)

        def failed(msg):
            self._update_busy = False
            if manual:
                self.update_status.emit(msg, "error")
        w.s.done.connect(done)
        w.s.failed.connect(failed)
        self.pool.start(w)

    def auto_check_updates(self):
        if not self.settings.get("auto_update_check"):
            return
        if time.time() - (self.settings.get("last_update_check") or 0) < 6 * 3600:
            return
        self.check_updates(manual=False)

    def install_update(self, rel):
        from core import updater
        if not updater.running_installed():
            self.update_status.emit(tr("update_dev_mode"), "error")
            return
        w = Worker(lambda: None)
        w.fn = lambda: updater.download(rel, progress=lambda d, t: w.s.progress.emit("", d, t))
        w.s.progress.connect(lambda _n, d, t: self.update_progress.emit(int(d * 100 / t) if t else 0))

        def done(path):
            self.update_status.emit(tr("update_verified"), "success")
            try:
                updater.install(path)
            except Exception as e:
                self.update_status.emit(tr("err_generic", d=str(e)), "error")
                return
            QTimer.singleShot(800, lambda: self.window_action.emit("quit"))
        w.s.done.connect(done)
        w.s.failed.connect(lambda m: self.update_status.emit(m, "error"))
        self.pool.start(w)

    def shutdown(self):
        self.launcher.stop_all()
