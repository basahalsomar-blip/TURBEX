"""Gamers page: gamer apps in Microsoft Store library style rows
(icon · name / publisher · category · installed date · Open / Get · ⋯ menu)."""
from __future__ import annotations

from PySide6.QtCore import QFileInfo, QSize, Qt, QThreadPool, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (QButtonGroup, QFileIconProvider, QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu,
                               QMessageBox, QPushButton, QScrollArea, QVBoxLayout, QWidget)

from app.i18n import tr
from core import gamer_apps, programs

ICONS = {"all": "▦", "installed": "✓", "launchers": "🎮", "performance": "⚡", "overlay": "◎", "streaming": "🎥",
         "chat": "💬", "tools": "🛠"}


def _run(fn, *args, done=None, failed=None):
    from ui.controller import Worker
    w = Worker(fn, *args)
    if done:
        w.s.done.connect(done)
    if failed:
        w.s.failed.connect(failed)
    QThreadPool.globalInstance().start(w)


def _fmt_date(iso: str) -> str:
    # 2026-12-13 -> 12/13/2026, like the Store library
    if len(iso) == 10 and iso[4] == "-":
        return f"{iso[5:7]}/{iso[8:10]}/{iso[:4]}"
    return iso


class AppRow(QFrame):
    def __init__(self, page, s: gamer_apps.AppState):
        super().__init__()
        self.page, self.s = page, s
        self.setObjectName("AppRow")
        h = QHBoxLayout(self)
        h.setContentsMargins(14, 10, 10, 10)
        h.setSpacing(16)

        icon = QLabel()
        icon.setFixedSize(44, 44)
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        path = gamer_apps.icon_path(s)
        if path:
            icon.setPixmap(QFileIconProvider().icon(QFileInfo(path)).pixmap(QSize(40, 40)))
        else:
            icon.setText(s.app.name[:1])
            icon.setStyleSheet(f"background:{s.app.color}; color:white; border-radius:10px; font-size:17pt;"
                               "font-weight:900;")
        h.addWidget(icon)

        nv = QVBoxLayout()
        nv.setSpacing(0)
        name = QLabel(s.app.name)
        name.setObjectName("AppName")
        pub = QLabel(s.app.publisher)
        pub.setObjectName("Small")
        nv.addWidget(name)
        nv.addWidget(pub)
        nw = QWidget()
        nw.setLayout(nv)
        nw.setMinimumWidth(230)
        h.addWidget(nw, 3)

        cat = QLabel(tr("gm_cat_" + s.app.category))
        cat.setMinimumWidth(110)
        h.addWidget(cat, 1)

        if s.installed and s.update_to:
            st = tr("gm_update_ready", v=s.update_to)
        elif s.installed and s.date:
            st = tr("gm_installed_on", d=_fmt_date(s.date))
        elif s.installed:
            st = tr("gm_installed")
        else:
            st = tr("gm_not_installed")
        status = QLabel(st)
        status.setObjectName("AppStatus")
        status.setProperty("state", "update" if s.update_to else ("on" if s.installed else "off"))
        status.setMinimumWidth(170)
        h.addWidget(status, 2)

        busy = s.app.id in page.busy
        if busy:
            self.btn = QPushButton(tr("gm_working"))
            self.btn.setEnabled(False)
        elif s.installed:
            self.btn = QPushButton(tr("gm_open"))
            self.btn.setEnabled(bool(s.app_id))
            self.btn.clicked.connect(lambda: page.open_app(s))
        else:
            self.btn = QPushButton(tr("gm_get"))
            self.btn.setObjectName("Primary")
            self.btn.clicked.connect(lambda: page.get_app(s.app))
        self.btn.setObjectName(self.btn.objectName() or "StoreBtn")
        self.btn.setFixedWidth(120)
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        h.addWidget(self.btn)

        more = QPushButton("⋯")
        more.setObjectName("MoreBtn")
        more.setFixedSize(36, 32)
        more.setCursor(Qt.CursorShape.PointingHandCursor)
        more.clicked.connect(lambda: self._menu(more))
        h.addWidget(more)

    def _menu(self, anchor):
        s, page = self.s, self.page
        m = QMenu(self)
        if s.installed and s.app.winget:
            a = m.addAction("⬆  " + (tr("gm_update_to", v=s.update_to) if s.update_to else tr("gm_update")))
            a.triggered.connect(lambda: page.update_app(s))
        if s.installed and s.program:
            m.addAction("🗑  " + tr("prog_uninstall")).triggered.connect(lambda: page.uninstall_app(s))
        if not s.installed:
            m.addAction("⬇  " + tr("gm_get")).triggered.connect(lambda: page.get_app(s.app))
        if s.app.url:
            m.addAction("↗  " + tr("gm_website")).triggered.connect(
                lambda: QDesktopServices.openUrl(QUrl(s.app.url)))
        m.addAction("⧉  " + tr("gm_copy_name")).triggered.connect(
            lambda: QGuiApplication.clipboard().setText(s.app.name))
        m.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))


class GamersPage(QScrollArea):
    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.states: list = []
        self.loaded = False
        self.loading = False
        self.busy: set = set()
        self.cat = "all"
        self.setWidgetResizable(True)
        body = QWidget()
        self.setWidget(body)
        v = QVBoxLayout(body)
        v.setContentsMargins(32, 8, 32, 32)
        v.setSpacing(14)

        head = QHBoxLayout()
        tl = QVBoxLayout()
        tl.setSpacing(2)
        t = QLabel(tr("gm_title"))
        t.setObjectName("H1")
        tl.addWidget(t)
        sub = QLabel(tr("gm_sub"))
        sub.setObjectName("Muted")
        sub.setWordWrap(True)
        tl.addWidget(sub)
        head.addLayout(tl, 1)
        self.reload_btn = QPushButton("⟳  " + tr("prog_check"))
        self.reload_btn.clicked.connect(self.load)
        arena_btn = QPushButton("🎯  " + tr("arena_open"))
        arena_btn.setObjectName("Primary")
        arena_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        arena_btn.clicked.connect(self._open_arena)
        head.addWidget(arena_btn)
        head.addWidget(self.reload_btn)
        v.addLayout(head)

        bar = QFrame()
        bar.setObjectName("CatBar")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(6, 6, 6, 6)
        bl.setSpacing(6)
        self.pills = QButtonGroup(self)
        self.pill = {}
        for i, key in enumerate(gamer_apps.CATEGORIES):
            b = QPushButton()
            b.setObjectName("CatPill")
            b.setCheckable(True)
            b.setChecked(i == 0)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self._set_cat(k))
            self.pills.addButton(b, i)
            self.pill[key] = b
            bl.addWidget(b)
        bl.addStretch(1)
        v.addWidget(bar)

        sr = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("gm_search"))
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(360)
        self.search.textChanged.connect(lambda _: self._fill())
        sr.addWidget(self.search)
        sr.addStretch(1)
        self.status = QLabel(tr("gm_loading"))
        self.status.setObjectName("Muted")
        sr.addWidget(self.status)
        v.addLayout(sr)

        self.list_host = QWidget()
        self.list = QVBoxLayout(self.list_host)
        self.list.setContentsMargins(0, 0, 0, 0)
        self.list.setSpacing(6)
        v.addWidget(self.list_host)
        v.addStretch(1)
        self._counts()

    # ------------------------------------------------------------------ data
    def _open_arena(self):
        from ui.arena import open_arena
        open_arena(self.ctl, self.window())

    def showEvent(self, e):
        super().showEvent(e)
        if not self.loaded:
            self.loaded = True
            self.load()

    def load(self):
        if self.loading:
            return
        self.loading = True
        self.reload_btn.setEnabled(False)
        self.status.setText(tr("gm_loading"))
        _run(gamer_apps.collect, done=self._loaded, failed=self._failed)

    def _failed(self, msg):
        self.loading = False
        self.reload_btn.setEnabled(True)
        self.status.setText(str(msg)[:200])

    def _loaded(self, states):
        self.loading = False
        self.reload_btn.setEnabled(True)
        self.set_states(states)

    def set_states(self, states):
        self.states = states
        self._counts()
        self._fill()

    def _counts(self):
        for key, b in self.pill.items():
            n = len(self._filter(key, ""))
            b.setText(f"{ICONS[key]}  {tr('gm_cat_' + key)}  {n}")

    def _filter(self, cat, q):
        rows = self.states or [gamer_apps.AppState(a) for a in gamer_apps.APPS]
        if cat == "installed":
            rows = [s for s in rows if s.installed]
        elif cat != "all":
            rows = [s for s in rows if s.app.category == cat]
        if q:
            rows = [s for s in rows if q in (s.app.name + " " + s.app.publisher).lower()]
        # installed first, then by name
        return sorted(rows, key=lambda s: (not s.installed, s.app.name.lower()))

    def _set_cat(self, key):
        self.cat = key
        self._fill()

    def _fill(self):
        while self.list.count():
            w = self.list.takeAt(0).widget()
            if w:
                w.deleteLater()
        rows = self._filter(self.cat, self.search.text().strip().lower())
        for s in rows:
            self.list.addWidget(AppRow(self, s))
        if not rows:
            e = QLabel(tr("gm_empty"))
            e.setObjectName("Muted")
            self.list.addWidget(e)
        if not self.loading:
            inst = sum(1 for s in self.states if s.installed)
            self.status.setText(tr("gm_summary", n=inst, total=len(gamer_apps.APPS)))

    # ------------------------------------------------------------------ actions
    def open_app(self, s):
        try:
            gamer_apps.launch(s)
            self.ctl.toast.emit(tr("gm_opening", name=s.app.name), "info")
        except Exception as e:
            self.ctl.toast.emit(tr("gm_failed", name=s.app.name, d=str(e)[:160]), "error")

    def get_app(self, app):
        if not app.winget:
            QDesktopServices.openUrl(QUrl(gamer_apps.store_uri(app)))
            self.ctl.toast.emit(tr("gm_store_opened", name=app.name), "info")
            return
        self._job(app, gamer_apps.install, app, start="gm_installing", ok="gm_install_done")

    def update_app(self, s):
        self._job(s.app, programs.update, s.app.winget, start="prog_update_started", ok="prog_update_done")

    def _job(self, app, fn, arg, start, ok):
        self.busy.add(app.id)
        self._fill()
        self.ctl.toast.emit(tr(start, name=app.name), "info")

        def done(_):
            self.busy.discard(app.id)
            self.ctl.toast.emit(tr(ok, name=app.name), "success")
            self.load()

        def failed(msg):
            self.busy.discard(app.id)
            self._fill()
            self.ctl.toast.emit(tr("gm_failed", name=app.name, d=str(msg)[:160]), "error")
        _run(fn, arg, done=done, failed=failed)

    def uninstall_app(self, s):
        if QMessageBox.question(self, tr("prog_uninstall"), tr("prog_uninstall_q", name=s.app.name)) != \
                QMessageBox.StandardButton.Yes:
            return
        try:
            programs.uninstall(s.program)
            self.ctl.toast.emit(tr("prog_uninstall_started", name=s.app.name), "info")
        except Exception as e:
            self.ctl.toast.emit(tr("prog_uninstall_failed", name=s.app.name, d=str(e)[:160]), "error")
