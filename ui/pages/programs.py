"""Programs page: installed programs with search, updates through winget, and uninstall."""
from __future__ import annotations

from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtWidgets import (QButtonGroup, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from app.i18n import tr
from core import programs, sysinfo
from ui.widgets.common import StatTile, h_label


def _run(fn, *args, done=None, failed=None):
    from ui.controller import Worker
    w = Worker(fn, *args)
    if done:
        w.s.done.connect(done)
    if failed:
        w.s.failed.connect(failed)
    QThreadPool.globalInstance().start(w)


class ProgramsPage(QWidget):
    COLS = ("name", "version", "publisher", "size", "installed", "actions")

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.items: list = []
        self.upgrades: list = []
        self.loaded = False
        self.checking = False
        self.busy: set = set()          # winget ids being updated
        self.view = "all"
        v = QVBoxLayout(self)
        v.setContentsMargins(32, 8, 32, 24)
        v.setSpacing(14)

        head = QHBoxLayout()
        tl = QVBoxLayout()
        tl.setSpacing(2)
        tl.addWidget(h_label(tr("prog_title"), "H1"))
        sub = QLabel(tr("prog_sub"))
        sub.setObjectName("Muted")
        sub.setWordWrap(True)
        tl.addWidget(sub)
        head.addLayout(tl, 1)
        self.check_btn = QPushButton("⟳  " + tr("prog_check"))
        self.check_btn.clicked.connect(lambda: (self.reload(), self.check_updates()))
        self.all_btn = QPushButton("⬆  " + tr("prog_update_all"))
        self.all_btn.setObjectName("Primary")
        self.all_btn.clicked.connect(self._update_all)
        head.addWidget(self.check_btn)
        head.addWidget(self.all_btn)
        v.addLayout(head)

        tiles = QHBoxLayout()
        tiles.setSpacing(14)
        self.t_count = StatTile(tr("prog_installed"))
        self.t_upd = StatTile(tr("prog_updates"))
        self.t_size = StatTile(tr("prog_size"))
        for t in (self.t_count, self.t_upd, self.t_size):
            tiles.addWidget(t)
        v.addLayout(tiles)
        self.biggest = QLabel()
        self.biggest.setObjectName("Muted")
        self.biggest.setWordWrap(True)
        v.addWidget(self.biggest)
        su = QHBoxLayout()
        self.startup = QLabel(tr("su_loading"))
        self.startup.setObjectName("Muted")
        self.startup.setWordWrap(True)
        su.addWidget(self.startup, 1)
        sb = QPushButton("🚀  " + tr("su_manage"))
        sb.setCursor(Qt.CursorShape.PointingHandCursor)
        sb.clicked.connect(self._open_startup)
        su.addWidget(sb)
        v.addLayout(su)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.tabs = QButtonGroup(self)
        for i, key in enumerate(("all", "updates")):
            b = QPushButton(tr("prog_tab_" + key))
            b.setObjectName("CatPill")
            b.setCheckable(True)
            b.setChecked(i == 0)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setProperty("view", key)
            self.tabs.addButton(b, i)
            bar.addWidget(b)
        self.tabs.buttonClicked.connect(lambda b: self._set_view(b.property("view")))
        bar.addStretch(1)
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("prog_search"))
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(320)
        self.search.textChanged.connect(lambda _: self._fill())
        bar.addWidget(self.search)
        v.addLayout(bar)

        self.status = QLabel()
        self.status.setObjectName("Muted")
        v.addWidget(self.status)

        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels([tr("prog_col_" + c) for c in self.COLS])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.table.setShowGrid(False)
        self.table.setSortingEnabled(False)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for i in range(1, len(self.COLS)):
            hh.setSectionResizeMode(i, QHeaderView.ResizeMode.ResizeToContents)
        self.table.verticalHeader().setDefaultSectionSize(46)
        v.addWidget(self.table, 1)

    # ------------------------------------------------------------------ loading
    def showEvent(self, e):
        super().showEvent(e)
        if not self.loaded:
            self.loaded = True
            self.reload()
            from core import tune
            _run(tune.startup_items, done=self._startup_listed, failed=lambda m: self.startup.setText(""))
            self.check_updates()

    def _startup_listed(self, items):
        names = [i["name"] for i in items]
        if not names:
            self.startup.setText("🚀  " + tr("su_none"))
            return
        shown = "   ·   ".join(names[:8]) + ("   …" if len(names) > 8 else "")
        self.startup.setText("🚀  " + tr("su_count", n=len(names)) + "   " + shown)
        self.startup.setToolTip("\n".join(f"{i['name']}  ({i['exe']})" for i in items))

    def _open_startup(self):
        import subprocess
        import sys
        if sys.platform == "win32":
            try:
                subprocess.Popen(["taskmgr.exe", "/0", "/startup"], creationflags=0x08000000)
            except OSError:
                from PySide6.QtCore import QUrl
                from PySide6.QtGui import QDesktopServices
                QDesktopServices.openUrl(QUrl("ms-settings:startupapps"))

    def reload(self):
        self.status.setText(tr("prog_loading"))
        _run(programs.list_programs, done=self._listed, failed=lambda m: self.status.setText(str(m)))

    def _listed(self, items):
        self.items = items
        from core import pc_score
        top = pc_score.programs_summary(items)["biggest"]
        self.biggest.setText(("🐘  " + tr("prog_biggest") + "   " + "   ·   ".join(
            f"{n} ({sz / 1048576:.1f} GB)" if sz >= 1048576 else f"{n} ({sz // 1024} MB)" for n, sz in top)) if top else "")
        programs.match_updates(self.items, self.upgrades)
        self._fill()

    def check_updates(self):
        if self.checking:
            return
        self.checking = True
        self.check_btn.setEnabled(False)
        self.status.setText(tr("prog_checking"))
        _run(programs.check_updates, done=self._checked, failed=self._check_failed)

    def _checked(self, ups):
        self.checking = False
        self.check_btn.setEnabled(True)
        self.upgrades = ups
        for p in self.items:
            p.update_id = p.update_to = ""
        programs.match_updates(self.items, self.upgrades)
        self._fill()

    def _check_failed(self, msg):
        self.checking = False
        self.check_btn.setEnabled(True)
        self.status.setText(tr("prog_winget_missing") if "winget" in str(msg).lower() or "file" in str(msg).lower()
                            else tr("prog_check_failed", d=str(msg)[:160]))

    # ------------------------------------------------------------------ view
    def _set_view(self, key):
        self.view = key
        self._fill()

    def _rows(self):
        q = self.search.text().strip().lower()
        if self.view == "updates":
            rows = [("u", u) for u in self.upgrades]
        else:
            rows = [("p", p) for p in self.items]
        if q:
            rows = [r for r in rows if q in (r[1].name + " " + getattr(r[1], "publisher", "")).lower()]
        return rows

    def _fill(self):
        total_kb = sum(p.size_kb for p in self.items)
        self.t_count.set(str(len(self.items)))
        self.t_upd.set(str(len(self.upgrades)) if not self.checking else "…")
        self.t_size.set(sysinfo.fmt_bytes(total_kb * 1024) if total_kb else "—")
        self.all_btn.setEnabled(bool(self.upgrades) and not self.busy)
        rows = self._rows()
        if not self.checking:
            self.status.setText(tr("prog_shown", n=len(rows)))
        self.table.setRowCount(len(rows))
        for i, (kind, obj) in enumerate(rows):
            if kind == "p":
                vals = [obj.name, obj.version, obj.publisher,
                        sysinfo.fmt_bytes(obj.size_kb * 1024) if obj.size_kb else "", obj.installed]
            else:
                vals = [obj.name, f"{obj.version}  →  {obj.available}", obj.source, "", ""]
            for j, val in enumerate(vals):
                it = QTableWidgetItem(val)
                if j == 0:
                    it.setToolTip(val)
                self.table.setItem(i, j, it)
            self.table.setCellWidget(i, len(self.COLS) - 1, self._actions(kind, obj))

    def _actions(self, kind, obj) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(4, 4, 4, 4)
        h.setSpacing(6)
        uid = obj.update_id if kind == "p" else obj.id
        to = obj.update_to if kind == "p" else obj.available
        if uid:
            b = QPushButton(tr("prog_updating") if uid in self.busy else f"⬆ {to}")
            b.setObjectName("Primary")
            b.setEnabled(uid not in self.busy)
            b.setToolTip(tr("prog_update_to", v=to))
            b.clicked.connect(lambda _=False, i=uid, n=obj.name: self._update(i, n))
            h.addWidget(b)
        if kind == "p":
            d = QPushButton("🗑 " + tr("prog_uninstall"))
            d.setObjectName("Danger")
            d.clicked.connect(lambda _=False, p=obj: self._uninstall(p))
            h.addWidget(d)
        h.addStretch(1)
        return w

    # ------------------------------------------------------------------ actions
    def _update(self, pkg_id, name):
        self.busy.add(pkg_id)
        self._fill()
        self.ctl.toast.emit(tr("prog_update_started", name=name), "info")

        def done(_):
            self.busy.discard(pkg_id)
            self.upgrades = [u for u in self.upgrades if u.id != pkg_id]
            self.ctl.toast.emit(tr("prog_update_done", name=name), "success")
            self.reload()

        def failed(msg):
            self.busy.discard(pkg_id)
            self._fill()
            self.ctl.toast.emit(tr("prog_update_failed", name=name, d=str(msg)[:160]), "error")
        _run(programs.update, pkg_id, done=done, failed=failed)

    def _update_all(self):
        if QMessageBox.question(self, tr("prog_title"), tr("prog_update_all_q", n=len(self.upgrades))) != \
                QMessageBox.StandardButton.Yes:
            return
        ids = [u.id for u in self.upgrades]
        self.busy.update(ids)
        self._fill()
        self.ctl.toast.emit(tr("prog_update_all_started"), "info")

        def finish(ok, msg=""):
            self.busy.difference_update(ids)
            self.ctl.toast.emit(tr("prog_update_all_done") if ok else tr("prog_update_failed", name="", d=msg[:160]),
                                "success" if ok else "error")
            self.reload()
            self.check_updates()
        _run(programs.update_all, done=lambda _: finish(True), failed=lambda m: finish(False, str(m)))

    def _uninstall(self, p: programs.Program):
        if QMessageBox.question(self, tr("prog_uninstall"), tr("prog_uninstall_q", name=p.name)) != \
                QMessageBox.StandardButton.Yes:
            return
        try:
            programs.uninstall(p)
        except Exception as e:
            self.ctl.toast.emit(tr("prog_uninstall_failed", name=p.name, d=str(e)[:160]), "error")
            return
        self.ctl.toast.emit(tr("prog_uninstall_started", name=p.name), "info")
