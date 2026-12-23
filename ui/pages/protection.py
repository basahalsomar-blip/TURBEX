"""Protection page (like PC Manager): a protection score ring, Defender quick scan / update, and one
card per security check with a Fix button that opens the right Windows Security page."""
from __future__ import annotations

import subprocess
import sys

from PySide6.QtCore import QRectF, Qt, QThreadPool, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont, QPainter, QPen
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy,
                               QVBoxLayout, QWidget)

from app.i18n import tr
from core import security
from ui.widgets.common import h_label

COLORS = {"ok": "#22c55e", "warn": "#f59e0b", "bad": "#ef4444", "info": "#8d94a6"}
ICONS = {"antivirus": "🛡", "realtime": "⚡", "signatures": "⟳", "scan": "🔍", "tamper": "🔒", "firewall": "🧱",
         "uac": "👤", "windows_update": "⬆", "secure_boot": "🔐"}


def _open(target: str):
    if target == security.UAC_SETTINGS:
        if sys.platform == "win32":
            subprocess.Popen(["UserAccountControlSettings.exe"], creationflags=0x08000000)
        return
    QDesktopServices.openUrl(QUrl(target))


class ScoreRing(QWidget):
    """Circular protection score, animated while a scan or check runs."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(170, 170)
        self.value = 0
        self.level = "info"
        self.busy = False
        self.angle = 0
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)

    def set(self, value: int, level: str):
        self.value, self.level = value, level
        self.update()

    def set_busy(self, on: bool):
        self.busy = on
        self.timer.start(16) if on else self.timer.stop()
        self.update()

    def _tick(self):
        self.angle = (self.angle + 4) % 360
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(12, 12, self.width() - 24, self.height() - 24)
        track = QPen(QColor(127, 127, 127, 50), 12)
        track.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(track)
        p.drawEllipse(r)
        col = QColor(COLORS.get(self.level, COLORS["info"]))
        pen = QPen(col, 12)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        if self.busy:
            p.drawArc(r, int(-self.angle * 16), int(90 * 16))
        else:
            p.drawArc(r, 90 * 16, int(-360 * 16 * self.value / 100))
        p.setPen(self.palette().color(self.foregroundRole()))
        f = QFont(self.font())
        f.setPointSizeF(26)
        f.setWeight(QFont.Weight.Black)
        p.setFont(f)
        p.drawText(r.adjusted(0, -12, 0, -12), Qt.AlignmentFlag.AlignCenter, "…" if self.busy else str(self.value))
        f.setPointSizeF(8.5)
        f.setWeight(QFont.Weight.DemiBold)
        p.setFont(f)
        p.setPen(QColor(141, 148, 166))
        p.drawText(r.adjusted(0, 40, 0, 0), Qt.AlignmentFlag.AlignCenter, tr("sec_score"))


class CheckCard(QFrame):
    def __init__(self, page, c: security.Check):
        super().__init__()
        self.setObjectName("SecCard")
        self.setProperty("state", c.state)
        h = QHBoxLayout(self)
        h.setContentsMargins(16, 14, 16, 14)
        h.setSpacing(14)
        ic = QLabel(ICONS.get(c.id, "•"))
        ic.setObjectName("SecIcon")
        ic.setProperty("state", c.state)
        ic.setFixedSize(44, 44)
        ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        h.addWidget(ic)
        v = QVBoxLayout()
        v.setSpacing(2)
        top = QHBoxLayout()
        title = QLabel(tr(f"sec_{c.id}"))
        title.setObjectName("TweakTitle")
        top.addWidget(title)
        pill = QLabel(tr("sec_state_" + c.state))
        pill.setObjectName("Pill")
        pill.setProperty("kind", {"ok": "low", "warn": "medium", "bad": "high"}.get(c.state, "info"))
        top.addWidget(pill)
        top.addStretch(1)
        v.addLayout(top)
        key = f"sec_{c.id}_{c.state}" + ("_reboot" if c.detail.get("reboot") else "")
        detail = QLabel(tr(key, **{k: v for k, v in c.detail.items()}))
        detail.setObjectName("Muted")
        detail.setWordWrap(True)
        v.addWidget(detail)
        h.addLayout(v, 1)
        if c.fix:
            b = QPushButton(tr("sec_fix_" + c.fix) if c.fix in ("scan", "update_sig") else tr("sec_fix"))
            b.setObjectName("Primary" if c.state == "bad" else "")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, f=c.fix: page.fix(f))
            h.addWidget(b)


class ProtectionPage(QScrollArea):
    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.report = None
        self.loading = False
        self.task = None                 # "scan" | "update_sig"
        self.setWidgetResizable(True)
        body = QWidget()
        self.setWidget(body)
        v = QVBoxLayout(body)
        v.setContentsMargins(32, 8, 32, 32)
        v.setSpacing(18)

        hero = QFrame()
        hero.setObjectName("SecHero")
        hl = QHBoxLayout(hero)
        hl.setContentsMargins(28, 22, 28, 22)
        hl.setSpacing(28)
        self.ring = ScoreRing()
        hl.addWidget(self.ring)
        tv = QVBoxLayout()
        tv.setSpacing(6)
        tv.addStretch(1)
        self.title = QLabel(tr("sec_checking"))
        self.title.setObjectName("SecTitle")
        self.title.setWordWrap(True)
        self.sub = QLabel(tr("sec_sub"))
        self.sub.setObjectName("Muted")
        self.sub.setWordWrap(True)
        tv.addWidget(self.title)
        tv.addWidget(self.sub)
        btns = QHBoxLayout()
        btns.setSpacing(10)
        self.scan_btn = QPushButton("🔍  " + tr("sec_quick_scan"))
        self.scan_btn.setObjectName("Primary")
        self.scan_btn.clicked.connect(lambda: self.fix("scan"))
        self.sig_btn = QPushButton("⟳  " + tr("sec_update_sig"))
        self.sig_btn.clicked.connect(lambda: self.fix("update_sig"))
        self.recheck_btn = QPushButton("✓  " + tr("sec_recheck"))
        self.recheck_btn.clicked.connect(self.load)
        ws = QPushButton("🛡  " + tr("sec_open_ws"))
        ws.clicked.connect(lambda: _open(security.WS_HOME))
        for b in (self.scan_btn, self.sig_btn, self.recheck_btn, ws):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            btns.addWidget(b)
        btns.addStretch(1)
        tv.addSpacing(6)
        tv.addLayout(btns)
        tv.addStretch(1)
        hl.addLayout(tv, 1)
        v.addWidget(hero)

        self.task_label = QLabel()
        self.task_label.setObjectName("Notice")
        self.task_label.setContentsMargins(16, 10, 16, 10)
        self.task_label.setWordWrap(True)
        self.task_label.hide()
        v.addWidget(self.task_label)

        from core import pc_score
        tip = QFrame()
        tip.setObjectName("TipCard")
        th = QHBoxLayout(tip)
        th.setContentsMargins(18, 12, 18, 12)
        ti = QLabel("💡")
        ti.setObjectName("TipIcon")
        th.addWidget(ti)
        tt = QVBoxLayout()
        tt.setSpacing(2)
        tlab = QLabel(tr("sec_tip_title"))
        tlab.setObjectName("H2")
        self.tip_text = QLabel(tr("sec_tip_" + str(pc_score.tip_of_day())))
        self.tip_text.setObjectName("Muted")
        self.tip_text.setWordWrap(True)
        tt.addWidget(tlab)
        tt.addWidget(self.tip_text)
        th.addLayout(tt, 1)
        nxt = QPushButton("→")
        nxt.setObjectName("IconBtn")
        nxt.setFixedSize(34, 34)
        nxt.setToolTip(tr("sec_tip_next"))
        nxt.setCursor(Qt.CursorShape.PointingHandCursor)
        self.tip_n = pc_score.tip_of_day()
        nxt.clicked.connect(self._next_tip)
        th.addWidget(nxt)
        v.addWidget(tip)

        # gamer account safety checklist
        from PySide6.QtWidgets import QCheckBox, QProgressBar
        from core import tune
        acc = QFrame()
        acc.setObjectName("Card")
        al = QVBoxLayout(acc)
        al.setContentsMargins(20, 16, 20, 16)
        al.setSpacing(8)
        ah = QHBoxLayout()
        ah.addWidget(h_label("🔐  " + tr("acc_title")))
        ah.addStretch(1)
        self.acc_score = QLabel()
        self.acc_score.setObjectName("H2")
        ah.addWidget(self.acc_score)
        al.addLayout(ah)
        self.acc_bar = QProgressBar()
        self.acc_bar.setObjectName("LiveBar")
        self.acc_bar.setTextVisible(False)
        self.acc_bar.setFixedHeight(8)
        al.addWidget(self.acc_bar)
        ag = QGridLayout()
        ag.setSpacing(6)
        self.acc_done = tune.load_checks(getattr(ctl, "settings", None))
        for i, (key, url) in enumerate(tune.ACCOUNT_STEPS):
            row = QHBoxLayout()
            cb = QCheckBox(tr("acc_" + key))
            cb.setChecked(key in self.acc_done)
            cb.toggled.connect(lambda on, k=key: self._acc_toggle(k, on))
            row.addWidget(cb, 1)
            go = QPushButton("↗")
            go.setObjectName("IconBtn")
            go.setFixedSize(28, 28)
            go.setToolTip(tr("acc_open"))
            go.setCursor(Qt.CursorShape.PointingHandCursor)
            go.clicked.connect(lambda _=False, u=url: _open(u))
            row.addWidget(go)
            w = QWidget()
            w.setLayout(row)
            ag.addWidget(w, i // 2, i % 2)
        al.addLayout(ag)
        v.addWidget(acc)
        self._acc_show()

        v.addWidget(h_label(tr("sec_checks")))
        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(12)
        v.addWidget(self.grid_host)
        note = QLabel(tr("sec_note"))
        note.setObjectName("Small")
        note.setWordWrap(True)
        v.addWidget(note)
        v.addStretch(1)

    def _next_tip(self):
        from core import pc_score
        self.tip_n = self.tip_n % pc_score.TIPS + 1
        self.tip_text.setText(tr("sec_tip_" + str(self.tip_n)))

    def _acc_toggle(self, key, on):
        from core import tune
        (self.acc_done.add if on else self.acc_done.discard)(key)
        tune.save_checks(getattr(self.ctl, "settings", None), self.acc_done)
        self._acc_show()

    def _acc_show(self):
        from core import tune
        score = tune.account_score(self.acc_done)
        self.acc_score.setText(tr("acc_score", p=score))
        self.acc_bar.setValue(score)
        self.acc_bar.setProperty("level", "low" if score >= 80 else ("mid" if score >= 40 else "high"))
        self.acc_bar.style().unpolish(self.acc_bar)
        self.acc_bar.style().polish(self.acc_bar)

    # ------------------------------------------------------------------ loading
    def showEvent(self, e):
        super().showEvent(e)
        if self.report is None and not self.loading:
            self.load()

    def load(self):
        if self.loading:
            return
        from ui.controller import Worker
        self.loading = True
        self.ring.set_busy(True)
        self.recheck_btn.setEnabled(False)
        self.title.setText(tr("sec_checking"))
        w = Worker(security.collect)
        w.s.done.connect(self._loaded)
        w.s.failed.connect(self._failed)
        QThreadPool.globalInstance().start(w)

    def _failed(self, msg):
        self.loading = False
        self.ring.set_busy(self.task is not None)
        self.recheck_btn.setEnabled(True)
        self.title.setText(tr("sec_error"))
        self.sub.setText(str(msg)[:200])

    def _loaded(self, rep: security.Report):
        self.loading = False
        self.recheck_btn.setEnabled(True)
        self.ring.set_busy(self.task is not None)
        self.show_report(rep)

    def show_report(self, rep: security.Report):
        self.report = rep
        self.ring.set(rep.score, rep.level)
        self.title.setText(tr("sec_title_" + rep.level))
        self.title.setProperty("state", rep.level)
        self.title.style().unpolish(self.title)
        self.title.style().polish(self.title)
        issues = sum(1 for c in rep.checks if c.state in ("warn", "bad"))
        self.sub.setText(tr("sec_issues", n=issues) if issues else tr("sec_all_good"))
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w:
                w.deleteLater()
        order = {"bad": 0, "warn": 1, "info": 2, "ok": 3}
        cards = sorted(rep.checks, key=lambda c: order.get(c.state, 9))
        for i, c in enumerate(cards):
            self.grid.addWidget(CheckCard(self, c), i // 2, i % 2)
        self.grid.setColumnStretch(0, 1)
        self.grid.setColumnStretch(1, 1)

    # ------------------------------------------------------------------ actions
    def fix(self, what: str):
        if what in ("scan", "update_sig"):
            self._run_task(what)
        else:
            _open(what)

    def _run_task(self, what):
        if self.task:
            return
        from ui.controller import Worker
        self.task = what
        self.scan_btn.setEnabled(False)
        self.sig_btn.setEnabled(False)
        self.ring.set_busy(True)
        self.task_label.setText(("🔍  " if what == "scan" else "⟳  ") + tr("sec_running_" + what))
        self.task_label.show()
        w = Worker(security.quick_scan if what == "scan" else security.update_signatures)
        w.s.done.connect(lambda _: self._task_done(True, ""))
        w.s.failed.connect(lambda m: self._task_done(False, m))
        QThreadPool.globalInstance().start(w)

    def _task_done(self, ok, msg):
        what, self.task = self.task, None
        self.scan_btn.setEnabled(True)
        self.sig_btn.setEnabled(True)
        self.task_label.hide()
        self.ring.set_busy(self.loading)
        if ok:
            self.ctl.toast.emit(tr("sec_done_" + what), "success")
        else:
            self.ctl.toast.emit(tr("sec_failed", d=str(msg)[:160]), "error")
        self.load()
