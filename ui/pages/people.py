"""People page ("الأشخاص"): only the owner and honor holders see it.

Owner: ban from the whole app, unban, timeout, give / remove honor. Honor: timeout and lift timeouts.
Also the lock screen shown to a banned or timed-out person.
"""
from __future__ import annotations

import time

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu,
                               QMessageBox, QPushButton, QVBoxLayout, QWidget)

from app.i18n import tr
from core import moderation as mod
from ui.pages.chat import avatar_icon

STATE_COLOR = {"banned": "#ed4245", "timeout": "#faa61a"}


def until_text(until: float) -> str:
    if until == mod.FOREVER:
        return tr("pp_forever")
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(until))


def minutes_label(m: int) -> str:
    return {10: tr("pp_t_10m"), 60: tr("pp_t_1h"), 360: tr("pp_t_6h"), 1440: tr("pp_t_1d"),
            10080: tr("pp_t_1w")}.get(m, str(m))


class PeoplePage(QWidget):
    def __init__(self, ctl, manager, parent=None):
        super().__init__(parent)
        self.ctl, self.mgr = ctl, manager
        v = QVBoxLayout(self)
        v.setContentsMargins(32, 8, 32, 20)
        v.setSpacing(12)
        t = QLabel("👥  " + tr("pp_title"))
        t.setObjectName("H1")
        self.sub = QLabel()
        self.sub.setObjectName("Muted")
        self.sub.setWordWrap(True)
        v.addWidget(t)
        v.addWidget(self.sub)

        # owner sign-in (GitHub token, typed by the owner)
        self.owner_box = QFrame()
        self.owner_box.setObjectName("Card")
        ov = QVBoxLayout(self.owner_box)
        ov.setContentsMargins(18, 14, 18, 14)
        ot = QLabel("👑  " + tr("pp_owner_title"))
        ot.setObjectName("H2")
        od = QLabel(tr("pp_owner_desc"))
        od.setObjectName("Muted")
        od.setWordWrap(True)
        od.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        od.setOpenExternalLinks(True)
        ov.addWidget(ot)
        ov.addWidget(od)
        row = QHBoxLayout()
        self.token = QLineEdit()
        self.token.setEchoMode(QLineEdit.EchoMode.Password)
        self.token.setPlaceholderText("github_pat_…")
        row.addWidget(self.token, 1)
        self.token_btn = QPushButton(tr("pp_owner_btn"))
        self.token_btn.setObjectName("Primary")
        self.token_btn.clicked.connect(self._save_token)
        row.addWidget(self.token_btn)
        ov.addLayout(row)
        v.addWidget(self.owner_box)

        bar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("pp_search"))
        self.search.textChanged.connect(self.render)
        bar.addWidget(self.search, 1)
        ref = QPushButton("⟳  " + tr("pp_refresh"))
        ref.clicked.connect(self.mgr.refresh)
        bar.addWidget(ref)
        self.signout = QPushButton(tr("pp_owner_out"))
        self.signout.clicked.connect(self.mgr.forget_token)
        bar.addWidget(self.signout)
        v.addLayout(bar)

        self.list = QListWidget()
        self.list.setObjectName("ChatList")
        self.list.setIconSize(QSize(30, 30))
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        self.list.itemDoubleClicked.connect(lambda it: self._menu(None, it))
        v.addWidget(self.list, 1)
        self.hint = QLabel()
        self.hint.setObjectName("Small")
        self.hint.setWordWrap(True)
        v.addWidget(self.hint)

        self.mgr.changed.connect(self.render)
        self.mgr.failed.connect(self._failed)
        self.mgr.done.connect(self._done)
        self.render()

    def _failed(self, key):
        self._toast("⚠  " + tr(key), "error")

    def _done(self, key):
        self._toast("✓  " + tr(key), "success")

    def _toast(self, text, kind="info"):
        toast = getattr(self.ctl, "toast", None)
        if toast is not None:
            toast.emit(text, kind)

    def _save_token(self):
        if self.token.text().strip():
            self.mgr.set_token(self.token.text())
            self.token.clear()

    def render(self, *_):
        role = self.mgr.role
        owner = role == mod.OWNER
        signed = bool(self.mgr.token)
        self.owner_box.setVisible(not (owner and signed))
        self.signout.setVisible(signed)
        self.sub.setText(tr("pp_sub_owner") if owner else tr("pp_sub_honor") if role == mod.HONOR
                         else tr("pp_sub_none"))
        self.hint.setText(tr("pp_hint_owner") if owner else tr("pp_hint_honor") if role == mod.HONOR else "")
        self.list.clear()
        if role not in (mod.OWNER, mod.HONOR):
            return
        q = self.search.text().strip().lower()
        rows = [r for r in mod.people_rows(self.mgr.data) if not q or q in r["name"].lower() or q in r["id"]]
        if not rows:
            it = QListWidgetItem(tr("pp_empty"))
            it.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list.addItem(it)
        for r in rows:
            badge = "⭐ " if r["role"] == mod.HONOR else ""
            state = ""
            if r["state"] == "banned":
                state = "   ⛔ " + tr("pp_banned")
            elif r["state"] == "timeout":
                state = "   ⏱ " + tr("pp_timeout_until", t=until_text(r["until"]))
            it = QListWidgetItem(avatar_icon(r["name"], r["id"], 30), f"{badge}{r['name']}{state}")
            it.setData(Qt.ItemDataRole.UserRole, r)
            it.setToolTip(f"ID: {r['id']}")
            if r["state"] in STATE_COLOR:
                it.setForeground(QColor(STATE_COLOR[r["state"]]))
            elif r["role"] == mod.HONOR:
                it.setForeground(QColor("#c084fc"))
            self.list.addItem(it)

    def _menu(self, pos, item=None):
        it = item or self.list.itemAt(pos)
        r = it.data(Qt.ItemDataRole.UserRole) if it else None
        if not r:
            return
        owner = self.mgr.role == mod.OWNER
        tid, name = r["id"], r["name"]
        act = lambda a, m=None: self.mgr.act(a, tid, m, name)
        m = QMenu(self)
        if r["state"] == "banned":
            if owner:
                m.addAction("✅  " + tr("pp_unban")).triggered.connect(lambda: act("unban"))
        else:
            if r["state"] == "timeout":
                m.addAction("✅  " + tr("pp_untimeout")).triggered.connect(lambda: act("untimeout"))
            if owner or r["role"] != mod.HONOR:
                sub = m.addMenu("⏱  " + tr("pp_timeout"))
                for mins in mod.TIMEOUTS:
                    sub.addAction(minutes_label(mins)).triggered.connect(lambda _=False, mm=mins: act("timeout", mm))
            if owner:
                m.addSeparator()
                if r["role"] == mod.HONOR:
                    m.addAction("⭐  " + tr("pp_unhonor")).triggered.connect(lambda: act("unhonor"))
                else:
                    m.addAction("⭐  " + tr("pp_honor")).triggered.connect(lambda: act("honor"))
                m.addSeparator()
                m.addAction("⛔  " + tr("pp_ban")).triggered.connect(lambda: self._confirm_ban(tid, name))
        m.addSeparator()
        m.addAction("⧉  " + tr("pp_copy_id")).triggered.connect(lambda: QGuiApplication.clipboard().setText(tid))
        m.exec(self.list.mapToGlobal(pos) if pos is not None else self.list.cursor().pos())

    def _confirm_ban(self, tid, name):
        if QMessageBox.question(self, tr("pp_ban"), tr("pp_ban_q", name=name)) == QMessageBox.StandardButton.Yes:
            self.mgr.act("ban", tid, None, name)


class LockOverlay(QFrame):
    """Covers the whole window for a banned / timed-out person."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("LockOverlay")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        v = QVBoxLayout(self)
        v.addStretch(1)
        self.icon = QLabel()
        self.icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon.setStyleSheet("font-size: 56pt;")
        self.title = QLabel()
        self.title.setObjectName("H1")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.text = QLabel()
        self.text.setObjectName("Muted")
        self.text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.text.setWordWrap(True)
        for w in (self.icon, self.title, self.text):
            v.addWidget(w)
        v.addStretch(1)
        self.until = 0.0
        self.tick = QTimer(self)
        self.tick.setInterval(1000)
        self.tick.timeout.connect(self._tick)
        self.hide()

    def set_state(self, state: str, until: float):
        self.until = until
        if state == "ok":
            self.tick.stop()
            self.hide()
            return
        self.icon.setText("⛔" if state == "banned" else "⏱")
        self.title.setText(tr("pp_lock_banned") if state == "banned" else tr("pp_lock_timeout"))
        self._tick()
        if state == "timeout":
            self.tick.start()
        self.setGeometry(self.parentWidget().rect())
        self.show()
        self.raise_()

    def _tick(self):
        if self.until == mod.FOREVER:
            self.text.setText(tr("pp_lock_banned_d"))
            return
        left = max(0, int(self.until - time.time()))
        h, rem = divmod(left, 3600)
        mnt, s = divmod(rem, 60)
        self.text.setText(tr("pp_lock_timeout_d", left=f"{h:02d}:{mnt:02d}:{s:02d}", t=until_text(self.until)))
        if left <= 0:
            self.set_state("ok", 0)

    def resize_to_parent(self):
        if self.isVisible():
            self.setGeometry(self.parentWidget().rect())
            self.raise_()

    # the overlay swallows every click and key
    def mousePressEvent(self, e):
        e.accept()

    def keyPressEvent(self, e):
        e.accept()
