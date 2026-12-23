"""People page ("الأشخاص"): only the owner and honor holders see it.

Everyone who opens TURBEX 1.14+ checks in and shows up here with their version and last time seen.
Owner: ban from the whole app, unban, timeout, give / remove honor. Honor: timeout and lift timeouts.
Also the lock screen shown to a banned or timed-out person.
"""
from __future__ import annotations

import time

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import (QComboBox, QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMenu, QMessageBox, QPushButton, QVBoxLayout, QWidget)

from app.i18n import tr
from app.version import __version__
from core import moderation as mod
from ui.pages.chat import avatar_icon

STATE_COLOR = {"banned": "#ed4245", "timeout": "#faa61a"}
SETUP_URL = "https://github.com/basahalsomar-blip/TURBEX/releases/latest/download/Setup.exe"


def until_text(until: float) -> str:
    if until == mod.FOREVER:
        return tr("pp_forever")
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(until))


def minutes_label(m: int) -> str:
    return {10: tr("pp_t_10m"), 60: tr("pp_t_1h"), 360: tr("pp_t_6h"), 1440: tr("pp_t_1d"),
            10080: tr("pp_t_1w")}.get(m, str(m))


def seen_text(seen: float) -> str:
    unit, n = mod.ago(seen)
    return tr("pp_seen_" + unit, n=n)


def _ver(v: str):
    try:
        return tuple(int(x) for x in v.split("."))
    except ValueError:
        return ()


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

        bar = QHBoxLayout()
        self.count = QLabel()
        self.count.setObjectName("H2")
        bar.addWidget(self.count)
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("pp_search"))
        self.search.textChanged.connect(self.render)
        bar.addWidget(self.search, 1)
        self.filter = QComboBox()
        for k in mod.FILTERS:
            self.filter.addItem(tr("pp_f_" + k), k)
        self.filter.currentIndexChanged.connect(self.render)
        bar.addWidget(self.filter)
        ref = QPushButton("⟳  " + tr("pp_refresh"))
        ref.clicked.connect(self.mgr.refresh)
        bar.addWidget(ref)
        self.announce_btn = QPushButton("📢  " + tr("pp_announce"))
        self.announce_btn.setObjectName("Primary")
        self.announce_btn.clicked.connect(self._announce)
        bar.addWidget(self.announce_btn)
        self.minver_btn = QPushButton("⬆  " + tr("pp_min_version"))
        self.minver_btn.clicked.connect(self._min_version)
        bar.addWidget(self.minver_btn)
        v.addLayout(bar)
        self.stats = QLabel()
        self.stats.setObjectName("Muted")
        self.stats.setWordWrap(True)
        v.addWidget(self.stats)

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

    def showEvent(self, e):
        super().showEvent(e)
        self.mgr.refresh()

    def render(self, *_):
        role = self.mgr.role
        self.sub.setText(tr("pp_sub_owner") if role == mod.OWNER else tr("pp_sub_honor") if role == mod.HONOR
                         else tr("pp_sub_none"))
        self.hint.setText(tr("pp_hint"))
        self.announce_btn.setVisible(role == mod.OWNER)
        self.minver_btn.setVisible(role == mod.OWNER)
        self.list.clear()
        if role not in (mod.OWNER, mod.HONOR):
            self.count.setText("")
            self.stats.setText("")
            return
        rows = self.mgr.rows
        online = sum(1 for r in rows if mod.is_online(r))
        self.count.setText(tr("pp_count", n=len(rows)) + "   ·   🟢 " + tr("pp_online", n=online))
        st = mod.stats(rows)
        vers = "   ".join(f"v{v}: {n}" for v, n in st["versions"])
        minv = ("   ·   ⬆ " + tr("pp_min_is", v=self.mgr.min_version)) if self.mgr.min_version else ""
        self.stats.setText(f"🆕 {tr('pp_new_today', n=st['new_today'])}   ·   📊 {vers}{minv}")
        rows = mod.filter_rows(rows, self.filter.currentData() or "all", __version__)
        q = self.search.text().strip().lower()
        rows = [r for r in rows if not q or q in r["name"].lower() or q in r["id"]]
        if not rows:
            it = QListWidgetItem(tr("pp_empty"))
            it.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list.addItem(it)
        latest = _ver(__version__)
        for r in rows:
            badge = "👑 " if r["role"] == mod.OWNER else "⭐ " if r["role"] == mod.HONOR else ""
            you = "  " + tr("ch_you") if r["id"] == self.mgr.my_id else ""
            old = "  ⚠" if r["version"] and _ver(r["version"]) < latest else ""
            state = ""
            if r["state"] == "banned":
                state = "   ⛔ " + tr("pp_banned")
            elif r["state"] == "timeout":
                state = "   ⏱ " + tr("pp_timeout_until", t=until_text(r["until"]))
            text = (f"{badge}{r['name']}{you}{state}\n"
                    f"v{r['version'] or '?'}{old}   ·   {seen_text(r['seen'])}")
            it = QListWidgetItem(avatar_icon(r["name"], r["id"], 30), text)
            it.setData(Qt.ItemDataRole.UserRole, r)
            tip = f"ID: {r['id']}"
            if r.get("reason"):
                tip += "\n" + tr("pp_reason_is", r=r["reason"])
            it.setToolTip(tip)
            if r["state"] in STATE_COLOR:
                it.setForeground(QColor(STATE_COLOR[r["state"]]))
            elif r["role"] == mod.OWNER:
                it.setForeground(QColor("#f0b232"))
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
        act = lambda a, m=None: self._act(a, tid, m, name)
        m = QMenu(self)
        target_staff = r["role"] in (mod.OWNER, mod.HONOR)
        if tid != self.mgr.my_id:
            m.addAction("✉  " + tr("pp_msg")).triggered.connect(lambda: self._message(tid, name, "msg"))
            if r["role"] != mod.OWNER:
                m.addAction("⚠  " + tr("pp_warn")).triggered.connect(lambda: self._message(tid, name, "warn"))
            m.addSeparator()
        if tid != self.mgr.my_id and r["role"] != mod.OWNER and (owner or not target_staff):
            if r["state"] == "banned":
                if owner:
                    m.addAction("✅  " + tr("pp_unban")).triggered.connect(lambda: act("unban"))
            else:
                if r["state"] == "timeout":
                    m.addAction("✅  " + tr("pp_untimeout")).triggered.connect(lambda: act("untimeout"))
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

    def _act(self, action, tid, minutes, name):
        """Ban and timeout ask for an optional reason, shown on the person's lock screen."""
        reason = ""
        if action in ("ban", "timeout"):
            reason, ok = QInputDialog.getText(self, tr("pp_reason_title"), tr("pp_reason_q", name=name))
            if not ok:
                return
        self.mgr.act(action, tid, minutes, name, reason)

    def _message(self, tid, name, kind):
        text, ok = QInputDialog.getMultiLineText(self, tr("pp_" + kind), tr("pp_msg_q", name=name))
        if ok and text.strip():
            self.mgr.send_message(tid, text.strip(), kind)

    def _min_version(self):
        text, ok = QInputDialog.getText(self, tr("pp_min_version"), tr("pp_min_version_q"),
                                        QLineEdit.EchoMode.Normal, self.mgr.min_version or __version__)
        if ok:
            self.mgr.set_min_version(text.strip())

    def _announce(self):
        text, ok = QInputDialog.getMultiLineText(self, tr("pp_announce"), tr("pp_announce_q"))
        if ok:
            self.mgr.announce(text.strip()[:300])

    def _confirm_ban(self, tid, name):
        if QMessageBox.question(self, tr("pp_ban"), tr("pp_ban_q", name=name)) == QMessageBox.StandardButton.Yes:
            self._act("ban", tid, None, name)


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
        self.why = QLabel()
        self.why.setObjectName("LockReason")
        self.why.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.why.setWordWrap(True)
        self.why.hide()
        self.get_update = QPushButton("⬇  " + tr("pp_update_btn"))
        self.get_update.setObjectName("Primary")
        self.get_update.setCursor(Qt.CursorShape.PointingHandCursor)
        self.get_update.clicked.connect(self._download)
        self.get_update.hide()
        for w in (self.icon, self.title, self.text, self.why):
            v.addWidget(w)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.get_update)
        row.addStretch(1)
        v.addLayout(row)
        v.addStretch(1)
        self.until = 0.0
        self.tick = QTimer(self)
        self.tick.setInterval(1000)
        self.tick.timeout.connect(self._tick)
        self.hide()

    def set_reason(self, reason: str):
        self.why.setText(tr("pp_reason_is", r=reason) if reason else "")
        self.why.setVisible(bool(reason))

    def set_state(self, state: str, until: float):
        self.until = until
        if state == "ok":
            self.tick.stop()
            self.hide()
            return
        self.state = state
        self.get_update.setVisible(state == "update")
        self.icon.setText({"banned": "⛔", "update": "⬆"}.get(state, "⏱"))
        self.title.setText({"banned": tr("pp_lock_banned"), "update": tr("pp_lock_update")}.get(state, tr("pp_lock_timeout")))
        self._tick()
        if state == "timeout":
            self.tick.start()
        self.setGeometry(self.parentWidget().rect())
        self.show()
        self.raise_()

    def _download(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl(SETUP_URL))

    def _tick(self):
        if getattr(self, "state", "") == "update":
            self.text.setText(tr("pp_lock_update_d", v=__version__))
            return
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
