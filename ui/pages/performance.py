"""Performance page: category menu (All / Games / Performance / Network / Privacy / Windows) and
one card per tweak with its risk level, apply / undo, and admin / restart badges."""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QButtonGroup, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QMessageBox, QPushButton, QScrollArea, QVBoxLayout, QWidget)

from app.i18n import language, tr
from core import tweaks
from ui.widgets.common import StatTile, h_label

log = logging.getLogger(__name__)

CAT_ICONS = {"all": "◎", "games": "🎮", "performance": "⚡", "network": "🌐", "privacy": "🔒", "windows": "⊞"}


def _badge(text: str, kind: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("Pill")
    lab.setProperty("kind", kind)
    return lab


class TweakCard(QFrame):
    def __init__(self, page, t: tweaks.Tweak):
        super().__init__()
        self.page = page
        self.t = t
        self.applied = False
        self.setObjectName("TweakCard")
        lang = language()
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 16, 18, 16)
        v.setSpacing(8)
        top = QHBoxLayout()
        top.setSpacing(6)
        top.addWidget(_badge(tr(f"risk_{t.risk}"), t.risk))
        if t.admin:
            top.addWidget(_badge(tr("badge_admin"), "info"))
        if t.restart:
            top.addWidget(_badge(tr("badge_restart"), "info"))
        if t.action:
            top.addWidget(_badge(tr("badge_action"), "info"))
        top.addStretch(1)
        self.state = QLabel()
        self.state.setObjectName("TweakState")
        top.addWidget(self.state)
        v.addLayout(top)
        title = QLabel(t.title(lang))
        title.setObjectName("TweakTitle")
        title.setWordWrap(True)
        v.addWidget(title)
        desc = QLabel(t.desc(lang))
        desc.setObjectName("Muted")
        desc.setWordWrap(True)
        v.addWidget(desc, 1)
        self.btn = QPushButton()
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn.clicked.connect(lambda: page.toggle(self))
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.btn)
        v.addLayout(row)

    def refresh(self, engine: tweaks.Engine):
        if not engine.is_available(self.t):
            self.applied = False
            self.state.setText(tr("tw_unavailable"))
            self.state.setProperty("on", "false")
            self.btn.setText(tr("tw_apply"))
            self.btn.setEnabled(False)
        else:
            self.applied = engine.is_applied(self.t)
            self.btn.setEnabled(True)
            if self.t.action:
                self.state.setText("")
                self.btn.setText(tr("tw_run"))
                self.btn.setObjectName("Primary")
            elif self.applied:
                self.state.setText("● " + tr("tw_on"))
                self.state.setProperty("on", "true")
                self.btn.setText(tr("tw_undo"))
                self.btn.setObjectName("")
            else:
                self.state.setText("○ " + tr("tw_off"))
                self.state.setProperty("on", "false")
                self.btn.setText(tr("tw_apply"))
                self.btn.setObjectName("Primary")
        self.setProperty("applied", "true" if self.applied else "false")
        for w in (self, self.state, self.btn):
            w.style().unpolish(w)
            w.style().polish(w)


class PerformancePage(QScrollArea):
    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.engine = tweaks.Engine()
        self.cat = "all"
        self.risk = "any"
        self.setWidgetResizable(True)
        body = QWidget()
        self.setWidget(body)
        v = QVBoxLayout(body)
        v.setContentsMargins(32, 8, 32, 32)
        v.setSpacing(18)

        head = QHBoxLayout()
        tl = QVBoxLayout()
        tl.setSpacing(2)
        tl.addWidget(h_label(tr("perf_title"), "H1"))
        sub = QLabel(tr("perf_sub"))
        sub.setObjectName("Muted")
        sub.setWordWrap(True)
        tl.addWidget(sub)
        head.addLayout(tl, 1)
        v.addLayout(head)

        if not tweaks.is_admin():
            warn = QFrame()
            warn.setObjectName("Notice")
            wl = QHBoxLayout(warn)
            wl.setContentsMargins(16, 12, 16, 12)
            wt = QLabel("🛡  " + tr("perf_not_admin"))
            wt.setWordWrap(True)
            wl.addWidget(wt, 1)
            ab = QPushButton(tr("perf_run_admin"))
            ab.setCursor(Qt.CursorShape.PointingHandCursor)
            ab.clicked.connect(self._elevate)
            wl.addWidget(ab)
            v.addWidget(warn)

        tiles = QHBoxLayout()
        tiles.setSpacing(14)
        self.t_on = StatTile(tr("perf_applied"))
        self.t_avail = StatTile(tr("perf_available"))
        self.t_safe = StatTile(tr("perf_safe_left"))
        for t in (self.t_on, self.t_avail, self.t_safe):
            tiles.addWidget(t)
        v.addLayout(tiles)

        # category menu
        menu = QFrame()
        menu.setObjectName("CatBar")
        ml = QHBoxLayout(menu)
        ml.setContentsMargins(6, 6, 6, 6)
        ml.setSpacing(4)
        self.cats = QButtonGroup(self)
        for i, key in enumerate(("all",) + tweaks.CATEGORIES):
            b = QPushButton(f"{CAT_ICONS[key]}  {tr('cat_' + key)}")
            b.setObjectName("CatPill")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setChecked(key == "all")
            b.setProperty("cat", key)
            self.cats.addButton(b, i)
            ml.addWidget(b)
        ml.addStretch(1)
        self.cats.buttonClicked.connect(lambda b: self._set_cat(b.property("cat")))
        v.addWidget(menu)

        tools = QHBoxLayout()
        tools.setSpacing(10)
        tools.addWidget(QLabel(tr("perf_risk_filter")))
        self.risk_box = QComboBox()
        for key in ("any",) + tweaks.RISKS:
            self.risk_box.addItem(tr("risk_" + key), key)
        self.risk_box.currentIndexChanged.connect(lambda _: self._set_risk(self.risk_box.currentData()))
        tools.addWidget(self.risk_box)
        tools.addStretch(1)
        self.count = QLabel()
        self.count.setObjectName("Muted")
        tools.addWidget(self.count)
        self.apply_safe = QPushButton("✓  " + tr("perf_apply_safe"))
        self.apply_safe.setObjectName("Primary")
        self.apply_safe.setCursor(Qt.CursorShape.PointingHandCursor)
        self.apply_safe.clicked.connect(self._apply_safe)
        self.undo_all = QPushButton("↺  " + tr("perf_undo_all"))
        self.undo_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.undo_all.clicked.connect(self._undo_all)
        tools.addWidget(self.apply_safe)
        tools.addWidget(self.undo_all)
        v.addLayout(tools)

        legend = QLabel(tr("perf_legend"))
        legend.setObjectName("Small")
        legend.setWordWrap(True)
        v.addWidget(legend)

        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(14)
        v.addWidget(self.grid_host)
        v.addStretch(1)

        self.cards = [TweakCard(self, t) for t in tweaks.CATALOG]
        self._layout_cards()

    # ------------------------------------------------------------------ view
    def showEvent(self, e):
        super().showEvent(e)
        self.refresh()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._layout_cards()

    def _cols(self) -> int:
        w = self.viewport().width() - 64
        return 3 if w > 1150 else 2 if w > 700 else 1

    def _visible(self, c: TweakCard) -> bool:
        return (self.cat == "all" or c.t.category == self.cat) and (self.risk == "any" or c.t.risk == self.risk)

    def _layout_cards(self):
        if not hasattr(self, "cards"):
            return
        cols = self._cols()
        while self.grid.count():
            self.grid.takeAt(0)
        shown = [c for c in self.cards if self._visible(c)]
        for c in self.cards:
            c.setVisible(c in shown)
        for i, c in enumerate(shown):
            self.grid.addWidget(c, i // cols, i % cols)
        for k in range(3):
            self.grid.setColumnStretch(k, 1 if k < cols else 0)
        self.count.setText(tr("perf_count", n=len(shown)))

    def _set_cat(self, key):
        self.cat = key
        self._layout_cards()

    def _set_risk(self, key):
        self.risk = key or "any"
        self._layout_cards()

    def refresh(self):
        for c in self.cards:
            c.refresh(self.engine)
        toggles = [c for c in self.cards if not c.t.action]
        self.t_on.set(str(sum(1 for c in toggles if c.applied)))
        self.t_avail.set(str(len(toggles)))
        self.t_safe.set(str(sum(1 for c in toggles if not c.applied and c.t.risk == "low"
                                and self.engine.is_available(c.t) and (tweaks.is_admin() or not c.t.admin))))

    # ------------------------------------------------------------------ actions
    def _toast(self, text, kind="info"):
        self.ctl.toast.emit(text, kind)

    def _confirm_risky(self, t: tweaks.Tweak) -> bool:
        if t.risk == "low":
            return True
        msg = tr("perf_confirm", name=t.title(language()), risk=tr("risk_" + t.risk))
        return QMessageBox.question(self, tr("perf_title"), msg) == QMessageBox.StandardButton.Yes

    def _do(self, t: tweaks.Tweak, undo: bool) -> bool:
        try:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            (self.engine.revert if undo else self.engine.apply)(t)
            return True
        except tweaks.TweakError as e:
            log.warning("tweak %s failed: %s %s", t.id, e.code, e.detail)
            self._toast(tr("perf_err_admin") if e.code == "admin" else tr("perf_err_failed", d=e.detail), "error")
            return False
        finally:
            QApplication.restoreOverrideCursor()

    def toggle(self, card: TweakCard):
        t = card.t
        undo = card.applied and not t.action
        if not undo and not self._confirm_risky(t):
            return
        if self._do(t, undo):
            name = t.title(language())
            if t.action:
                self._toast(tr("perf_done_action", name=name), "success")
            elif undo:
                self._toast(tr("perf_done_undo", name=name), "success")
            else:
                self._toast(tr("perf_done_apply", name=name) + (" " + tr("perf_restart_hint") if t.restart else ""),
                            "success")
        self.refresh()

    def _apply_safe(self):
        todo = [c.t for c in self.cards if self._visible(c) and not c.t.action and not c.applied
                and c.t.risk == "low" and self.engine.is_available(c.t) and (tweaks.is_admin() or not c.t.admin)]
        if not todo:
            self._toast(tr("perf_nothing"))
            return
        if QMessageBox.question(self, tr("perf_title"), tr("perf_apply_safe_q", n=len(todo))) != \
                QMessageBox.StandardButton.Yes:
            return
        ok = sum(1 for t in todo if self._do(t, False))
        self._toast(tr("perf_applied_n", n=ok), "success")
        self.refresh()

    def _undo_all(self):
        todo = [c.t for c in self.cards if self._visible(c) and not c.t.action and c.applied]
        if not todo:
            self._toast(tr("perf_nothing"))
            return
        if QMessageBox.question(self, tr("perf_title"), tr("perf_undo_all_q", n=len(todo))) != \
                QMessageBox.StandardButton.Yes:
            return
        ok = sum(1 for t in todo if self._do(t, True))
        self._toast(tr("perf_undone_n", n=ok), "success")
        self.refresh()

    def _elevate(self):
        if tweaks.relaunch_as_admin():
            w = self.window()
            if hasattr(w, "quit_app"):
                w.quit_app()
        else:
            self._toast(tr("perf_err_elevate"), "error")
