"""Training arena: an aim trainer (30 s of shrinking targets) and a reaction test (wait for green, click).
Opened from the Challenges and Gamers pages. Records are kept in the settings."""
from __future__ import annotations

import math
import random

from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import (QButtonGroup, QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QStackedWidget,
                               QVBoxLayout, QWidget)

from app.i18n import tr
from core import aim

BG = "#0b0d14"
GRID = "#161a26"
RED = "#ff4d5e"
GREEN = "#22c55e"
ORANGE = "#f59e0b"


def _font(px, bold=True):
    f = QFont()
    f.setPixelSize(px)
    f.setBold(bold)
    return f


class AimArena(QWidget):
    finished = Signal(dict)

    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setMinimumSize(640, 420)
        self.round = None
        self.clock = QElapsedTimer()
        self.timer = QTimer(self)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self._frame)
        self.effects: list = []        # [kind, x, y, born, text]
        self.countdown = 0.0
        self.mouse = QPointF(-100, -100)
        self.running = False

    def start(self, difficulty: str):
        self.round = aim.AimRound(max(200, self.width()), max(200, self.height()), difficulty)
        self.effects = []
        self.countdown = 3.0
        self.running = True
        self.clock.start()
        self.timer.start()
        self.setFocus()

    def stop(self):
        self.timer.stop()
        self.running = False

    def t(self) -> float:
        """Seconds into the round (negative during the 3-2-1 countdown)."""
        return self.clock.elapsed() / 1000 - self.countdown

    def _frame(self):
        t = self.t()
        if t >= 0 and self.round:
            if t >= aim.ROUND_SECONDS:
                self.stop()
                self.round.update(aim.ROUND_SECONDS + 99)
                self.finished.emit(self.round.result())
                return
            self.round.update(t)
        self.effects = [e for e in self.effects if self.clock.elapsed() / 1000 - e[3] < 0.7]
        self.update()

    def mouseMoveEvent(self, e):
        self.mouse = e.position()
        self.update()

    def mousePressEvent(self, e):
        if not self.running or not self.round or self.t() < 0:
            return
        x, y = e.position().x(), e.position().y()
        now = self.clock.elapsed() / 1000
        pts, tg = self.round.click(x, y, self.t())
        if tg is not None:
            self.effects.append(["hit", tg.x, tg.y, now, f"+{pts}"])
        else:
            self.effects.append(["miss", x, y, now, ""])
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(BG))
        p.setPen(QPen(QColor(GRID), 1))
        for x in range(0, self.width(), 40):
            p.drawLine(x, 0, x, self.height())
        for y in range(0, self.height(), 40):
            p.drawLine(0, y, self.width(), y)
        if not self.round:
            return
        t = self.t()
        now = self.clock.elapsed() / 1000
        # targets
        for tg in self.round.targets:
            s = tg.size_at(max(0.0, t))
            if s <= 0:
                continue
            glow = QRadialGradient(QPointF(tg.x, tg.y), s * 1.8)
            g = QColor(RED)
            g.setAlpha(70)
            glow.setColorAt(0, g)
            g.setAlpha(0)
            glow.setColorAt(1, g)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(glow)
            p.drawEllipse(QPointF(tg.x, tg.y), s * 1.8, s * 1.8)
            for k, col in ((1.0, RED), (0.72, "#ffffff"), (0.45, RED), (0.18, "#ffffff")):
                p.setBrush(QColor(col))
                p.drawEllipse(QPointF(tg.x, tg.y), s * k, s * k)
        # effects
        for kind, x, y, born, text in self.effects:
            age = now - born
            a = max(0, int(255 * (1 - age / 0.7)))
            if kind == "hit":
                c = QColor(GREEN)
                c.setAlpha(a)
                p.setPen(QPen(c, 3))
                p.setBrush(Qt.BrushStyle.NoBrush)
                rad = 20 + age * 90
                p.drawEllipse(QPointF(x, y), rad, rad)
                p.setFont(_font(22))
                c2 = QColor("#ffffff")
                c2.setAlpha(a)
                p.setPen(c2)
                p.drawText(QRectF(x - 60, y - 50 - age * 60, 120, 30), Qt.AlignmentFlag.AlignCenter, text)
            else:
                c = QColor(RED)
                c.setAlpha(a)
                p.setPen(QPen(c, 3))
                p.drawLine(QPointF(x - 9, y - 9), QPointF(x + 9, y + 9))
                p.drawLine(QPointF(x - 9, y + 9), QPointF(x + 9, y - 9))
        # HUD
        r = self.round
        left = max(0.0, aim.ROUND_SECONDS - max(0.0, t))
        bar = QRectF(0, 0, self.width() * left / aim.ROUND_SECONDS, 6)
        p.fillRect(bar, QColor(GREEN if left > 10 else (ORANGE if left > 5 else RED)))
        p.setFont(_font(20))
        p.setPen(QColor("#ffffff"))
        p.drawText(QRectF(16, 14, 300, 30), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   f"⭐ {r.score:,}")
        p.drawText(QRectF(self.width() - 316, 14, 300, 30), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                   f"⏱ {left:0.1f}")
        p.setFont(_font(15, False))
        p.setPen(QColor(255, 255, 255, 170))
        mid = f"🎯 {r.hits}   ·   {round(r.accuracy() * 100)}%"
        if r.combo >= 3:
            mid += f"   ·   🔥 x{r.combo}"
        p.drawText(QRectF(0, 16, self.width(), 26), Qt.AlignmentFlag.AlignCenter, mid)
        # countdown
        if t < 0:
            n = math.ceil(-t)
            p.fillRect(self.rect(), QColor(0, 0, 0, 120))
            p.setFont(_font(120))
            p.setPen(QColor("#ffffff"))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, str(n))
        # crosshair
        if self.running and self.rect().contains(self.mouse.toPoint()):
            p.setPen(QPen(QColor(GREEN), 2))
            mx, my = self.mouse.x(), self.mouse.y()
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                p.drawLine(QPointF(mx + dx * 5, my + dy * 5), QPointF(mx + dx * 13, my + dy * 13))


class ReactionArena(QWidget):
    finished = Signal(list)

    def __init__(self):
        super().__init__()
        self.setMinimumSize(640, 420)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.rng = random.Random()
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._go)
        self.clock = QElapsedTimer()
        self.state = "idle"
        self.times: list = []
        self.last = 0

    def start(self):
        self.times = []
        self._wait()

    def stop(self):
        self.timer.stop()
        self.state = "idle"

    def _wait(self):
        self.state = "wait"
        self.timer.start(int(aim.reaction_delay(self.rng) * 1000))
        self.update()

    def _go(self):
        self.state = "go"
        self.clock.start()
        self.update()

    def mousePressEvent(self, e):
        if self.state == "wait":
            self.timer.stop()
            self.state = "early"
        elif self.state == "go":
            self.last = int(self.clock.elapsed())
            self.times.append(self.last)
            self.state = "show"
            if len(self.times) >= aim.REACTION_ROUNDS:
                self.state = "idle"
                self.finished.emit(list(self.times))
        elif self.state in ("early", "show"):
            self._wait()
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        color, big, small = {
            "wait": (RED, "…", tr("rx_wait")),
            "go": (GREEN, tr("rx_go"), ""),
            "early": (ORANGE, tr("rx_early"), tr("rx_again")),
            "show": ("#3b82f6", f"{self.last} ms", tr("rx_next")),
            "idle": (BG, "", ""),
        }[self.state]
        p.fillRect(self.rect(), QColor(color))
        p.setPen(QColor("#ffffff"))
        p.setFont(_font(72))
        p.drawText(QRectF(0, self.height() / 2 - 90, self.width(), 110), Qt.AlignmentFlag.AlignCenter, big)
        p.setFont(_font(20, False))
        p.drawText(QRectF(0, self.height() / 2 + 30, self.width(), 40), Qt.AlignmentFlag.AlignCenter, small)
        p.setFont(_font(16))
        p.drawText(QRectF(0, 16, self.width() - 20, 30), Qt.AlignmentFlag.AlignRight,
                   tr("rx_round", n=min(len(self.times) + (0 if self.state == "show" else 1), aim.REACTION_ROUNDS),
                      t=aim.REACTION_ROUNDS))


class ArenaDialog(QDialog):
    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.setWindowTitle(tr("arena_title"))
        self.resize(1040, 720)
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 14, 18, 14)
        v.setSpacing(10)
        self.stack = QStackedWidget()
        v.addWidget(self.stack, 1)
        self.difficulty = "normal"
        # ---- menu
        menu = QWidget()
        mv = QVBoxLayout(menu)
        mv.setSpacing(14)
        t = QLabel("🎯  " + tr("arena_title"))
        t.setObjectName("H1")
        mv.addWidget(t)
        s = QLabel(tr("arena_sub"))
        s.setObjectName("Muted")
        s.setWordWrap(True)
        mv.addWidget(s)
        cards = QHBoxLayout()
        cards.setSpacing(16)
        for key, icon, fn in (("aim", "🎯", self.start_aim), ("rx", "⚡", self.start_reaction)):
            c = QFrame()
            c.setObjectName("ArenaCard")
            cl = QVBoxLayout(c)
            cl.setContentsMargins(22, 20, 22, 20)
            cl.setSpacing(8)
            ic = QLabel(icon)
            ic.setObjectName("ArenaIcon")
            cl.addWidget(ic)
            h = QLabel(tr(f"arena_{key}"))
            h.setObjectName("H2")
            cl.addWidget(h)
            d = QLabel(tr(f"arena_{key}_d"))
            d.setObjectName("Muted")
            d.setWordWrap(True)
            cl.addWidget(d)
            rec = QLabel()
            rec.setObjectName("ArenaRecord")
            cl.addWidget(rec)
            setattr(self, f"rec_{key}", rec)
            cl.addStretch(1)
            if key == "aim":
                row = QHBoxLayout()
                self.diff_group = QButtonGroup(self)
                for dk in aim.DIFFICULTY:
                    b = QPushButton(tr("arena_" + dk))
                    b.setCheckable(True)
                    b.setChecked(dk == self.difficulty)
                    b.setCursor(Qt.CursorShape.PointingHandCursor)
                    b.clicked.connect(lambda _=False, k=dk: self._set_diff(k))
                    self.diff_group.addButton(b)
                    row.addWidget(b)
                cl.addLayout(row)
            go = QPushButton("▶  " + tr("arena_start"))
            go.setObjectName("Primary")
            go.setCursor(Qt.CursorShape.PointingHandCursor)
            go.clicked.connect(fn)
            cl.addWidget(go)
            cards.addWidget(c, 1)
        mv.addLayout(cards, 1)
        self.stack.addWidget(menu)
        # ---- play screens
        self.aim_view = AimArena()
        self.aim_view.finished.connect(self._aim_done)
        self.rx_view = ReactionArena()
        self.rx_view.finished.connect(self._rx_done)
        self.stack.addWidget(self.aim_view)
        self.stack.addWidget(self.rx_view)
        # ---- result
        res = QWidget()
        rv = QVBoxLayout(res)
        rv.setSpacing(10)
        rv.addStretch(1)
        self.res_emoji = QLabel()
        self.res_emoji.setObjectName("ArenaRankEmoji")
        self.res_rank = QLabel()
        self.res_rank.setObjectName("H1")
        self.res_lines = QLabel()
        self.res_lines.setObjectName("ArenaLines")
        self.res_record = QLabel()
        self.res_record.setObjectName("ArenaNewRecord")
        for w in (self.res_emoji, self.res_rank, self.res_lines, self.res_record):
            w.setAlignment(Qt.AlignmentFlag.AlignCenter)
            w.setWordWrap(True)
            rv.addWidget(w)
        rb = QHBoxLayout()
        rb.addStretch(1)
        self.again = QPushButton("↻  " + tr("arena_again"))
        self.again.setObjectName("Primary")
        back = QPushButton("←  " + tr("arena_menu"))
        back.clicked.connect(self.show_menu)
        for b in (self.again, back):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            rb.addWidget(b)
        rb.addStretch(1)
        rv.addLayout(rb)
        rv.addStretch(1)
        self.stack.addWidget(res)
        self.res_page = res
        self.again_fn = self.start_aim
        self.again.clicked.connect(lambda: self.again_fn())
        from ui.pages.extras import Confetti
        self.confetti = Confetti(self)
        self.show_menu()

    # ------------------------------------------------------------------ flow
    def _set_diff(self, k):
        self.difficulty = k

    def _records(self):
        return aim.load_records(getattr(self.ctl, "settings", None))

    def show_menu(self):
        self.aim_view.stop()
        self.rx_view.stop()
        rec = self._records()
        parts = [f"{tr('arena_' + d)}: {rec[f'aim_{d}']:,}" for d in aim.DIFFICULTY if rec.get(f"aim_{d}")]
        self.rec_aim.setText(("🏆  " + "   ·   ".join(parts)) if parts else tr("arena_no_record"))
        self.rec_rx.setText(("🏆  " + tr("arena_rx_best", ms=rec["reaction"])) if rec.get("reaction")
                            else tr("arena_no_record"))
        self.stack.setCurrentIndex(0)

    def start_aim(self):
        self.again_fn = self.start_aim
        self.stack.setCurrentWidget(self.aim_view)
        QTimer.singleShot(0, lambda: self.aim_view.start(self.difficulty))

    def start_reaction(self):
        self.again_fn = self.start_reaction
        self.stack.setCurrentWidget(self.rx_view)
        self.rx_view.start()

    def _aim_done(self, res: dict):
        key, emoji = res["rank"]
        new = aim.save_record(getattr(self.ctl, "settings", None), f"aim_{self.difficulty}", res["score"])
        self._show_result(emoji, tr("rank_" + key), tr("arena_aim_lines", score=f"{res['score']:,}", hits=res["hits"],
                                                       acc=res["accuracy"], ms=res["avg_ms"], combo=res["best_combo"]),
                          new)

    def _rx_done(self, times: list):
        s = aim.reaction_summary(times)
        key, emoji = s["rank"]
        new = aim.save_record(getattr(self.ctl, "settings", None), "reaction", s["avg"])
        self._show_result(emoji, tr("rank_" + key), tr("arena_rx_lines", avg=s["avg"], best=s["best"]), new)

    def _show_result(self, emoji, rank, lines, new):
        self.res_emoji.setText(emoji)
        self.res_rank.setText(tr("arena_rank", r=rank))
        self.res_lines.setText(lines)
        self.res_record.setText("🎉  " + tr("arena_new_record") if new else "")
        self.stack.setCurrentWidget(self.res_page)
        if new:
            self.confetti.burst(160)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape and self.stack.currentIndex() != 0:
            self.show_menu()
            return
        super().keyPressEvent(e)

    def closeEvent(self, e):
        self.aim_view.stop()
        self.rx_view.stop()
        super().closeEvent(e)


def open_arena(ctl, parent=None):
    dlg = ArenaDialog(ctl, parent)
    dlg.exec()
    return dlg
