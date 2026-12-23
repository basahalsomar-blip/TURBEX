"""Application bootstrap: logging, single instance, DB, plugins, theme, main window."""
from __future__ import annotations

import logging
import sys

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QFont, QIcon, QPainter, QPixmap
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

from app import paths
from app.i18n import set_language
from app.logging_setup import setup_logging

log = logging.getLogger("turbex")
INSTANCE_KEY = "TURBEX-single-instance-v1"


def app_icon() -> QIcon:
    icon = QIcon()
    svg = paths.asset("logo.svg")
    r = QSvgRenderer(str(svg))
    for s in (16, 24, 32, 48, 64, 128, 256):
        pm = QPixmap(s, s)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        r.render(p)
        p.end()
        icon.addPixmap(pm)
    return icon


_MUTEX = None


def windows_integration():
    """AppUserModelID (taskbar grouping, pinning, notifications match the Start menu shortcut) and a
    named mutex the installer uses to detect a running TURBEX before updating/uninstalling."""
    global _MUTEX
    if sys.platform != "win32":
        return
    import ctypes
    from app.version import APP_ID
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        _MUTEX = ctypes.windll.kernel32.CreateMutexW(None, False, "TURBEXRunningMutex")
    except Exception:
        log.debug("windows integration skipped", exc_info=True)


def installer_language():
    """Language picked in Setup.exe (written to HKCU\\Software\\TURBEX\\Language), used on first start."""
    if sys.platform != "win32":
        return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\TURBEX") as k:
            v, _ = winreg.QueryValueEx(k, "Language")
            return "ar" if str(v).lower().startswith("ar") else "en"
    except OSError:
        return None


class TurbexApp:
    def __init__(self, argv):
        self.argv = argv
        self.minimized = "--minimized" in argv
        setup_logging(debug="--debug" in argv)
        QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
        self.qapp = QApplication(argv)
        self.qapp.setApplicationName("TURBEX")
        self.qapp.setOrganizationName("TURBEX")
        self.qapp.setQuitOnLastWindowClosed(False)
        self.qapp.setFont(QFont("Segoe UI", 10))
        self.window = None
        self.server = None

    def _already_running(self) -> bool:
        if "--replace" in self.argv:
            # restarted as administrator: give the previous TURBEX time to quit
            import time
            for _ in range(50):
                probe = QLocalSocket()
                probe.connectToServer(INSTANCE_KEY)
                if not probe.waitForConnected(200):
                    break
                probe.disconnectFromServer()
                time.sleep(0.2)
        sock = QLocalSocket()
        sock.connectToServer(INSTANCE_KEY)
        if sock.waitForConnected(300):
            sock.write(b"show")
            sock.flush()
            sock.waitForBytesWritten(300)
            sock.disconnectFromServer()
            return True
        QLocalServer.removeServer(INSTANCE_KEY)
        self.server = QLocalServer()
        self.server.listen(INSTANCE_KEY)
        self.server.newConnection.connect(self._on_instance_ping)
        return False

    def _on_instance_ping(self):
        c = self.server.nextPendingConnection()
        if c:
            c.readyRead.connect(lambda: self.window and self.window.bring_to_front())

    def run(self) -> int:
        if self._already_running():
            log.info("TURBEX already running; asked it to come to the front")
            return 0
        from database.db import Database
        from integrations import catalog  # noqa: F401  (registers built-ins)
        from plugins.loader import load_trusted
        from ui.controller import AppController

        self.icon = app_icon()
        self.qapp.setWindowIcon(self.icon)
        windows_integration()
        self.db = Database(paths.db_path())
        if self.db.get_setting("language") is None:
            lang = installer_language()
            if lang:
                self.db.set_setting("language", lang)
        trusted = self.db.get_setting("trusted_plugins", {}) or {}
        for info in load_trusted(paths.plugins_dir(), trusted):
            log.info("plugin %s: %s %s", info.id or info.folder, info.status, info.message)
        self.ctl = AppController(self.db)
        self._build_window(show=not (self.minimized or self.ctl.settings.get("start_minimized")))
        if self.ctl.settings.get("scan_on_start") or not self.ctl.games:
            QTimer.singleShot(400, lambda: self.ctl.start_scan(silent=True))
        else:
            QTimer.singleShot(400, self.ctl.fetch_covers)
        if "--page=performance" in self.argv:      # relaunched as admin from the Performance page
            QTimer.singleShot(0, self.window.show_performance)
        QTimer.singleShot(6000, self.ctl.auto_check_updates)
        # TURBEX often stays in the tray for days: keep checking (the controller limits it to once per 6 h)
        self._update_timer = QTimer()
        self._update_timer.timeout.connect(self.ctl.auto_check_updates)
        self._update_timer.start(60 * 60 * 1000)
        snap = next((a.split("=", 1)[1] for a in self.argv if a.startswith("--snapshot=")), None)
        if snap:
            QTimer.singleShot(9000, lambda: self._snapshots(snap))
        return self.qapp.exec()

    def _snapshots(self, folder):
        """Developer aid: save a PNG of every page, then quit (python main.py --snapshot=<folder>)."""
        from pathlib import Path
        out = Path(folder)
        out.mkdir(parents=True, exist_ok=True)
        w = self.window
        pages = [("home", w.home), ("library", w.library), ("stats", w.stats), ("chat", w.chat),
                 ("protection", w.protection), ("specs", w.specs), ("programs", w.programs), ("gamers", w.gamers), ("build", w.build),
                 ("update", w.update_page), ("settings", w.settings_page)]
        if self.ctl.games:
            pages.append(("details", None))

        def shot(i=0):
            if i == len(pages) and self.ctl.games:      # per-game settings dialog with its performance box
                from ui.dialogs.dialogs import GameSettingsDialog
                d = GameSettingsDialog(self.ctl.db, self.ctl.games[0], w, self.ctl)
                d.show()
                QTimer.singleShot(800, lambda: (d.grab().save(str(out / "game_settings.png")), d.close(),
                                                shot(i + 1)))
                return
            if i >= len(pages):
                self.window.palette_popup.open()
                self.window.palette_popup.edit.setText("platform:steam")
                QTimer.singleShot(600, lambda: (w.grab().save(str(out / "palette.png")), w.quit_app()))
                return
            name, page = pages[i]
            if page is None:
                w.open_details(self.ctl.games[0].id)
            else:
                w.stack.setCurrentWidget(page)
            QTimer.singleShot(1500, lambda: (w.grab().save(str(out / f"{name}.png")), shot(i + 1)))
        shot()

    def _build_window(self, show=True):
        from ui.main_window import MainWindow
        set_language(self.ctl.settings.get("language"))
        self.qapp.setLayoutDirection(Qt.LayoutDirection.RightToLeft if self.ctl.settings.get("language") == "ar"
                                     else Qt.LayoutDirection.LeftToRight)
        old = self.window
        geo = old.saveGeometry() if old else None
        self.window = MainWindow(self.ctl, self.icon)
        self.window.rebuild_requested.connect(self._rebuild)
        if geo:
            self.window.restoreGeometry(geo)
        if old:
            if old.tray:
                old.tray.hide()
            old.really_quit = True
            old.hide()
            old.deleteLater()
        if show:
            self.window.show()

    def _rebuild(self):
        """Language/direction change: restart TURBEX so every widget is rebuilt cleanly in the new language."""
        from PySide6.QtCore import QProcess
        if getattr(sys, "frozen", False):
            prog, args = sys.executable, []
        else:
            prog, args = sys.executable, [str(paths.resource_root() / "main.py")]
        if self.server:
            self.server.close()
            QLocalServer.removeServer(INSTANCE_KEY)
        self.window.really_quit = True
        self.ctl.shutdown()
        if self.window.tray:
            self.window.tray.hide()
        QProcess.startDetached(prog, args)
        self.qapp.quit()


def main(argv=None) -> int:
    return TurbexApp(argv or sys.argv).run()
