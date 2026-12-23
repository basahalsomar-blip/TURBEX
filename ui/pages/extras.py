"""Fun pages in the sidebar: the Lucky wheel (spins to pick one of your games) and the Wishlist."""
from __future__ import annotations

import math
import os
import random

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, QSize, Qt, QTimer, QUrl, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QProgressBar, QPushButton, QScrollArea, QVBoxLayout, QWidget)

from app.i18n import tr
from core import wishlist
from ui.widgets.common import h_label

WHEEL_COLORS = ("#7c5cff", "#ff5c8a", "#22c55e", "#f59e0b", "#06b6d4", "#e5484d", "#a855f7", "#14b8a6",
                "#f97316", "#3b82f6", "#ec4899", "#84cc16")
MAX_SLICES = 12


def pick_slices(games, n: int = MAX_SLICES, rng=random) -> list:
    """Up to n installed games (id, title) for the wheel; random sample when there are more."""
    inst = [(g.id, g.title) for g in games if getattr(g, "installed", False)]
    return rng.sample(inst, n) if len(inst) > n else inst


def winner_index(angle: float, count: int) -> int:
    """Which slice is under the pointer (at the top) after the wheel turned `angle` degrees clockwise."""
    if count <= 0:
        return -1
    span = 360.0 / count
    at = (-angle) % 360.0           # slice start angles are measured clockwise from the top
    return int(at // span) % count


# ============================================================================== effects
class Confetti(QWidget):
    """Falling confetti over its parent for a couple of seconds. Clicks go through it."""
    COLORS = WHEEL_COLORS

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.parts: list = []
        self.frames = 0
        self.timer = QTimer(self)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self._step)
        self.hide()

    def burst(self, count: int = 140):
        p = self.parentWidget()
        self.setGeometry(0, 0, p.width(), p.height())
        w = max(1, self.width())
        self.parts = [[random.uniform(0, w), random.uniform(-self.height() * 0.6, -10),
                       random.uniform(-1.5, 1.5), random.uniform(2.0, 5.0), random.uniform(0, 360),
                       random.uniform(-8, 8), random.choice(self.COLORS), random.uniform(6, 11)]
                      for _ in range(count)]
        self.frames = 0
        self.show()
        self.raise_()
        self.timer.start()

    def _step(self):
        self.frames += 1
        for q in self.parts:
            q[0] += q[2]
            q[1] += q[3]
            q[3] += 0.04
            q[4] += q[5]
        if self.frames > 200:
            self.timer.stop()
            self.parts = []
            self.hide()
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        fade = max(0.0, min(1.0, (200 - self.frames) / 50))
        for x, y, _vx, _vy, rot, _vr, color, size in self.parts:
            c = QColor(color)
            c.setAlphaF(fade)
            p.save()
            p.translate(x, y)
            p.rotate(rot)
            p.fillRect(QRectF(-size / 2, -size / 4, size, size / 2), c)
            p.restore()


class RingClock(QWidget):
    """Big time text inside a ring that empties as the time runs out."""

    def __init__(self, palette_fn=None):
        super().__init__()
        self.palette_fn = palette_fn
        self.text = "00:00"
        self.frac = 1.0
        self.setMinimumSize(230, 230)

    def set(self, text: str, frac: float):
        self.text = text
        self.frac = max(0.0, min(1.0, frac))
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette_fn() if self.palette_fn else None
        side = min(self.width(), self.height()) - 20
        r = QRectF((self.width() - side) / 2, (self.height() - side) / 2, side, side)
        track = QColor(pal.surface2 if pal else "#262a35")
        acc = QColor(pal.accent if pal else "#7c5cff")
        p.setPen(QPen(track, 14, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(r, 0, 360 * 16)
        if self.frac > 0:
            col = acc if self.frac > 0.15 else QColor("#e5484d")
            p.setPen(QPen(col, 14, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(r, 90 * 16, int(-360 * 16 * self.frac))
        f = QFont(self.font())
        f.setPointSizeF(34 if len(self.text) <= 5 else 28)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(pal.text if pal else "#eef0f6"))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, self.text)


class Lightbox(QWidget):
    """Full-window picture viewer: ← → to move, Esc to close."""

    def __init__(self, parent, paths: list, index: int):
        super().__init__(parent.window())
        self.paths, self.i = paths, index
        self.setObjectName("Lightbox")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        v = QVBoxLayout(self)
        v.setContentsMargins(24, 16, 24, 16)
        top = QHBoxLayout()
        self.caption = QLabel()
        self.caption.setObjectName("LightCaption")
        top.addWidget(self.caption, 1)
        for text, fn, tip in (("⤢", self._external, tr("ss_open")), ("✕", self.close, tr("lb_close"))):
            b = QPushButton(text)
            b.setObjectName("IconBtn")
            b.setFixedSize(36, 36)
            b.setToolTip(tip)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(fn)
            top.addWidget(b)
        v.addLayout(top)
        row = QHBoxLayout()
        self.prev_btn = QPushButton("‹")
        self.next_btn = QPushButton("›")
        self.pic = QLabel()
        self.pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        from PySide6.QtWidgets import QSizePolicy
        self.pic.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        for b, step in ((self.prev_btn, -1), (self.next_btn, 1)):
            b.setObjectName("LightArrow")
            b.setFixedSize(54, 54)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, s=step: self.move_by(s))
        row.addWidget(self.prev_btn)
        row.addWidget(self.pic, 1)
        row.addWidget(self.next_btn)
        v.addLayout(row, 1)
        self.setGeometry(self.parentWidget().rect())
        self._load()
        self.show()
        self.raise_()
        self.setFocus()

    def move_by(self, step: int):
        if self.paths:
            self.i = (self.i + step) % len(self.paths)
            self._load()

    def _load(self):
        from PySide6.QtGui import QPixmap
        path = self.paths[self.i]
        self.full = QPixmap(path)
        self.caption.setText(f"{self.i + 1} / {len(self.paths)}   ·   {os.path.basename(path)}")
        self._fit()

    def _fit(self):
        if not self.full.isNull() and self.pic.width() > 10:
            self.pic.setPixmap(self.full.scaled(self.pic.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                                Qt.TransformationMode.SmoothTransformation))
        elif self.full.isNull():
            self.pic.setText("🖼")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def keyPressEvent(self, e):
        k = e.key()
        if k == Qt.Key.Key_Escape:
            self.close()
        elif k in (Qt.Key.Key_Right, Qt.Key.Key_Down, Qt.Key.Key_Space):
            self.move_by(1)
        elif k in (Qt.Key.Key_Left, Qt.Key.Key_Up):
            self.move_by(-1)
        else:
            super().keyPressEvent(e)

    def _external(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.paths[self.i]))

    def closeEvent(self, e):
        self.deleteLater()
        super().closeEvent(e)


class Wheel(QWidget):
    def __init__(self, palette_fn):
        super().__init__()
        self.palette_fn = palette_fn
        self.items: list = []
        self.angle = 0.0
        self.setMinimumSize(380, 380)

    def set_items(self, items):
        self.items = items
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette_fn()
        side = min(self.width(), self.height()) - 30
        cx, cy = self.width() / 2, self.height() / 2 + 10
        r = side / 2
        rect = QRectF(cx - r, cy - r, side, side)
        n = len(self.items)
        if n == 0:
            p.setPen(QPen(QColor(pal.border), 3))
            p.drawEllipse(rect)
        f = QFont(self.font())
        f.setPointSizeF(9 if n > 8 else 10)
        f.setBold(True)
        p.setFont(f)
        span = 360.0 / max(1, n)
        for i, (_gid, title) in enumerate(self.items):
            start = self.angle + i * span                   # clockwise from the top
            path = QPainterPath()
            path.moveTo(cx, cy)
            # Qt angles: counter-clockwise from 3 o'clock
            path.arcTo(rect, 90 - start, -span)
            path.closeSubpath()
            p.fillPath(path, QColor(WHEEL_COLORS[i % len(WHEEL_COLORS)]))
            p.setPen(QPen(QColor(pal.bg), 2))
            p.drawPath(path)
            mid = math.radians(start + span / 2)
            p.save()
            p.translate(cx + math.sin(mid) * r * 0.58, cy - math.cos(mid) * r * 0.58)
            p.rotate(start + span / 2 - 90)
            p.setPen(QColor("white"))
            text = p.fontMetrics().elidedText(title, Qt.TextElideMode.ElideRight, int(r * 0.7))
            p.drawText(QRectF(-r * 0.36, -12, r * 0.72, 24), Qt.AlignmentFlag.AlignCenter, text)
            p.restore()
        # hub
        p.setBrush(QColor(pal.surface))
        p.setPen(QPen(QColor(pal.accent), 4))
        p.drawEllipse(QPointF(cx, cy), 26, 26)
        p.setPen(QColor(pal.text))
        p.drawText(QRectF(cx - 26, cy - 26, 52, 52), Qt.AlignmentFlag.AlignCenter, "🎲")
        # pointer
        tip = QPolygonF([QPointF(cx - 14, cy - r - 16), QPointF(cx + 14, cy - r - 16), QPointF(cx, cy - r + 10)])
        p.setBrush(QColor(pal.text))
        p.setPen(QPen(QColor(pal.bg), 2))
        p.drawPolygon(tip)


class WheelPage(QScrollArea):
    open_game = Signal(int)

    def __init__(self, ctl, palette_fn, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        self.setWidget(body)
        v = QVBoxLayout(body)
        v.setContentsMargins(32, 8, 32, 24)
        v.setSpacing(12)
        v.addWidget(h_label("🎡  " + tr("wheel_title"), "H1"))
        sub = QLabel(tr("wheel_sub"))
        sub.setObjectName("Muted")
        sub.setWordWrap(True)
        v.addWidget(sub)
        self.wheel = Wheel(palette_fn)
        v.addWidget(self.wheel, 1, Qt.AlignmentFlag.AlignHCenter)
        self.result = QLabel()
        self.result.setObjectName("H2")
        self.result.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(self.result)
        row = QHBoxLayout()
        row.addStretch(1)
        self.spin_btn = QPushButton("🎡  " + tr("wheel_spin"))
        self.spin_btn.setObjectName("Primary")
        self.spin_btn.clicked.connect(self.spin)
        self.mode = QComboBox()
        for m in WHEEL_MODES:
            self.mode.addItem(tr("wheel_mode_" + m), m)
        saved = self.ctl.settings.get("wheel_mode") if self.ctl.settings is not None else None
        if saved in WHEEL_MODES:
            self.mode.setCurrentIndex(WHEEL_MODES.index(saved))
        self.mode.currentIndexChanged.connect(self._mode_changed)
        self.shuffle_btn = QPushButton("🔀  " + tr("wheel_shuffle"))
        self.shuffle_btn.clicked.connect(self.reload)
        self.play_btn = QPushButton("▶  " + tr("play"))
        self.play_btn.clicked.connect(self._play)
        self.info_btn = QPushButton("ℹ  " + tr("details"))
        self.info_btn.clicked.connect(lambda: self.picked and self.open_game.emit(self.picked))
        row.addWidget(self.mode)
        for b in (self.spin_btn, self.shuffle_btn, self.play_btn, self.info_btn):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        self.history = QLabel()
        self.history.setObjectName("Muted")
        self.history.setWordWrap(True)
        self.history.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(self.history)
        self.picked = None
        self.anim = QVariantAnimation(self)
        self.anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.anim.valueChanged.connect(self._turn)
        self.anim.finished.connect(self._landed)
        self.confetti = Confetti(self)
        self._show_buttons(False)

    def showEvent(self, e):
        super().showEvent(e)
        if not self.wheel.items:
            self.reload()

    def reload(self):
        self.wheel.set_items(pick_slices(wheel_pool(list(getattr(self.ctl, "games", []) or []),
                                                    self.mode.currentData() or "installed")))
        self._show_history()
        self.picked = None
        self._show_buttons(False)
        enough = len(self.wheel.items) >= 2
        self.spin_btn.setEnabled(enough)
        self.result.setText("" if enough else tr("wheel_need"))

    def _mode_changed(self):
        self.ctl.settings.set("wheel_mode", self.mode.currentData())
        self.reload()

    def spin(self):
        if len(self.wheel.items) < 2 or self.anim.state() == QVariantAnimation.State.Running:
            return
        self._show_buttons(False)
        self.result.setText("…")
        start = self.wheel.angle % 360
        self.anim.setStartValue(start)
        self.anim.setEndValue(start + 360 * random.randint(5, 8) + random.uniform(0, 360))
        self.anim.setDuration(4200)
        self.anim.start()

    def _turn(self, value):
        self.wheel.angle = float(value)
        self.wheel.update()

    def _landed(self):
        i = winner_index(self.wheel.angle, len(self.wheel.items))
        if i < 0:
            return
        gid, title = self.wheel.items[i]
        self.picked = gid
        self.result.setText("🎉  " + tr("wheel_result", name=title))
        self.confetti.burst()
        self._show_buttons(True)
        self._remember(title)

    def _history(self) -> list:
        import json
        try:
            h = json.loads(self.ctl.settings.get("wheel_history") or "[]")
        except (TypeError, ValueError):
            h = []
        return [str(x) for x in h if x][:6] if isinstance(h, list) else []

    def _remember(self, title):
        import json
        h = [title] + self._history()
        self.ctl.settings.set("wheel_history", json.dumps(h[:6], ensure_ascii=False))
        self._show_history()

    def _show_history(self):
        h = self._history()
        self.history.setText(("🕘  " + tr("wheel_history") + "   " + "   ·   ".join(h)) if h else "")

    def _show_buttons(self, on):
        self.play_btn.setVisible(on)
        self.info_btn.setVisible(on)

    def _play(self):
        if self.picked:
            self.ctl.play(self.picked, self)


class WishlistPage(QScrollArea):
    changed = Signal()

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        self.setWidget(body)
        v = QVBoxLayout(body)
        v.setContentsMargins(32, 8, 32, 24)
        v.setSpacing(12)
        v.addWidget(h_label("📝  " + tr("wish_title"), "H1"))
        sub = QLabel(tr("wish_sub"))
        sub.setObjectName("Muted")
        sub.setWordWrap(True)
        v.addWidget(sub)
        add = QFrame()
        add.setObjectName("Card")
        al = QHBoxLayout(add)
        al.setContentsMargins(14, 12, 14, 12)
        self.name = QLineEdit()
        self.name.setPlaceholderText(tr("wish_name_ph"))
        self.name.returnPressed.connect(self._add)
        self.prio = QComboBox()
        for p in wishlist.PRIORITIES:
            self.prio.addItem(tr("wish_prio_" + p), p)
        self.prio.setCurrentIndex(1)
        self.note = QLineEdit()
        self.note.setPlaceholderText(tr("wish_note_ph"))
        self.note.returnPressed.connect(self._add)
        ab = QPushButton("＋  " + tr("wish_add"))
        ab.setObjectName("Primary")
        ab.setCursor(Qt.CursorShape.PointingHandCursor)
        ab.clicked.connect(self._add)
        al.addWidget(self.name, 3)
        al.addWidget(self.prio)
        al.addWidget(self.note, 3)
        al.addWidget(ab)
        v.addWidget(add)
        crow = QHBoxLayout()
        self.count = QLabel()
        self.count.setObjectName("Muted")
        crow.addWidget(self.count, 1)
        share = QPushButton("⧉  " + tr("wish_share"))
        share.setCursor(Qt.CursorShape.PointingHandCursor)
        share.clicked.connect(self._share)
        crow.addWidget(share)
        v.addLayout(crow)
        self.list_box = QVBoxLayout()
        self.list_box.setSpacing(8)
        v.addLayout(self.list_box)
        v.addStretch(1)
        self.free_now: set = set()
        self.free_titles: list = []
        self.free_checked = False
        self.items = wishlist.load(ctl.settings)
        self._fill()

    def showEvent(self, e):
        super().showEvent(e)
        if not self.free_checked:
            self.free_checked = True
            from app.i18n import language
            from core import media
            _bg(media.fetch_free_games, language(), done=self._free_loaded)

    def _free_loaded(self, games):
        self.free_titles = [g["title"] for g in games if g["state"] == "now"]
        self._fill()

    def _save(self):
        wishlist.save(self.ctl.settings, self.items)
        self._fill()
        self.changed.emit()

    def _add(self):
        name = self.name.text().strip()
        if not name:
            return
        before = len(self.items)
        self.items = wishlist.add(self.items, name, self.prio.currentData(), self.note.text().strip())
        if len(self.items) == before:
            self.ctl.toast.emit(tr("wish_exists"), "info")
            return
        self.name.clear()
        self.note.clear()
        self._save()
        self.ctl.toast.emit(tr("wish_added", name=name), "success")

    def _fill(self):
        while self.list_box.count():
            it = self.list_box.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        items = wishlist.sorted_items(self.items)
        self.free_now = wishlist.free_matches(self.items, self.free_titles)
        got = sum(1 for i in items if i["done"])
        self.count.setText(tr("wish_count", n=len(items), got=got) if items else tr("wish_empty"))
        for it in items:
            self.list_box.addWidget(self._row(it))

    def _row(self, it) -> QWidget:
        row = QFrame()
        row.setObjectName("Card")
        h = QHBoxLayout(row)
        h.setContentsMargins(14, 10, 14, 10)
        h.setSpacing(10)
        icon = {"high": "🔥", "normal": "⭐", "low": "💤"}[it["priority"]]
        tv = QVBoxLayout()
        tv.setSpacing(2)
        t = QLabel(("✅  " if it["done"] else icon + "  ") + it["name"])
        t.setObjectName("H2")
        if it["done"]:
            f = t.font()
            f.setStrikeOut(True)
            t.setFont(f)
        tv.addWidget(t)
        if it["note"]:
            n = QLabel(it["note"])
            n.setObjectName("Muted")
            n.setWordWrap(True)
            tv.addWidget(n)
        if it["name"] in self.free_now:
            fb = QPushButton("🎁  " + tr("wish_free_now"))
            fb.setObjectName("FreeNowBtn")
            fb.setCursor(Qt.CursorShape.PointingHandCursor)
            fb.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://store.epicgames.com/free-games")))
            h.addLayout(tv, 1)
            h.addWidget(fb)
        else:
            h.addLayout(tv, 1)
        for store, label in (("steam", "Steam"), ("epic", "Epic"), ("xbox", "Xbox")):
            b = QPushButton(label)
            b.setToolTip(tr("wish_search", store=label))
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, s=store, nm=it["name"]:
                              QDesktopServices.openUrl(QUrl(wishlist.store_url(s, nm))))
            h.addWidget(b)
        done = QPushButton("↩" if it["done"] else "✓")
        done.setObjectName("IconBtn")
        done.setFixedSize(34, 34)
        done.setToolTip(tr("wish_undo") if it["done"] else tr("wish_got"))
        done.clicked.connect(lambda _=False, nm=it["name"]: self._toggle(nm))
        rm = QPushButton("🗑")
        rm.setObjectName("IconBtn")
        rm.setFixedSize(34, 34)
        rm.setToolTip(tr("wish_remove"))
        rm.clicked.connect(lambda _=False, nm=it["name"]: self._remove(nm))
        for b in (done, rm):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            h.addWidget(b)
        return row

    def _share(self):
        from PySide6.QtGui import QGuiApplication
        if not any(not i["done"] for i in self.items):
            self.ctl.toast.emit(tr("wish_empty"), "info")
            return
        QGuiApplication.clipboard().setText(wishlist.share_text(self.items, tr("wish_share_title")))
        self.ctl.toast.emit(tr("wish_shared"), "success")

    def _toggle(self, name):
        self.items = wishlist.toggle_done(self.items, name)
        self._save()

    def _remove(self, name):
        self.items = wishlist.remove(self.items, name)
        self._save()


# ============================================================================== weekly challenges
class ChallengesPage(QScrollArea):
    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        self.setWidget(body)
        v = QVBoxLayout(body)
        v.setContentsMargins(32, 8, 32, 24)
        v.setSpacing(12)
        self.confetti = Confetti(self)
        ch_head = QHBoxLayout()
        ch_head.addWidget(h_label("🎯  " + tr("wc_title"), "H1"))
        ch_head.addStretch(1)
        arena_btn = QPushButton("🎯  " + tr("arena_open"))
        arena_btn.setObjectName("Primary")
        arena_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        arena_btn.clicked.connect(lambda: __import__("ui.arena", fromlist=["open_arena"]).open_arena(self.ctl, self.window()))
        ch_head.addWidget(arena_btn)
        v.addLayout(ch_head)
        self.sub = QLabel()
        self.sub.setObjectName("Muted")
        self.sub.setWordWrap(True)
        v.addWidget(self.sub)
        self.total = QProgressBar()
        self.total.setObjectName("ChTotal")
        self.total.setTextVisible(False)
        self.total.setFixedHeight(10)
        v.addWidget(self.total)
        self.grid = QGridLayout()
        self.grid.setSpacing(12)
        v.addLayout(self.grid)
        v.addWidget(h_label("🗂  " + tr("wc_past")))
        self.past = QHBoxLayout()
        self.past.setSpacing(8)
        v.addLayout(self.past)
        v.addStretch(1)
        ctl.library_changed.connect(self.refresh)

    def showEvent(self, e):
        super().showEvent(e)
        self.refresh()

    def refresh(self):
        import datetime as dt
        from gamestats import fun
        try:
            sess = self.ctl.db.sessions()
        except Exception:
            sess = []
        items = fun.challenges(sess)
        done = sum(1 for _, val, t in items if val >= t)
        end = fun.week_start() + dt.timedelta(days=7)
        left = (end - dt.date.today()).days
        self.sub.setText(tr("wc_sub", done=done, n=len(items), d=left))
        self.total.setRange(0, len(items))
        self.total.setValue(done)
        if done == len(items) and self.isVisible():
            week = fun.week_start().isoformat()
            if self.ctl.settings.get("challenges_party") != week:
                self.ctl.settings.set("challenges_party", week)
                self.confetti.burst(200)
        while self.grid.count():
            it = self.grid.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for i, (key, val, target) in enumerate(items):
            self.grid.addWidget(self._card(key, val, target), i // 2, i % 2)
        while self.past.count():
            it = self.past.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for sunday, got, total in fun.past_weeks(sess, 6):
            medal = "🏆" if got == total else ("⭐" if got >= total // 2 else "▫")
            chip = QLabel(f"{medal}  {sunday.strftime('%m/%d')}\n{got}/{total}")
            chip.setObjectName("PastWeek")
            chip.setProperty("full", "true" if got == total else "false")
            chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.past.addWidget(chip, 1)

    def _card(self, key, val, target) -> QWidget:
        from gamestats.stats import fmt_duration
        from app.i18n import language
        ok = val >= target
        card = QFrame()
        card.setObjectName("ChCard")
        card.setProperty("done", "true" if ok else "false")
        h = QHBoxLayout(card)
        h.setContentsMargins(16, 14, 16, 14)
        h.setSpacing(14)
        icon = QLabel({"days": "📅", "variety": "🎲", "hours": "⏱", "marathon": "🏃", "comeback": "🔁",
                       "weekend": "🎉"}[key])
        icon.setObjectName("ChIcon")
        h.addWidget(icon)
        tv = QVBoxLayout()
        tv.setSpacing(4)
        t = QLabel(("✅  " if ok else "") + tr("wc_" + key))
        t.setObjectName("H2")
        d = QLabel(tr("wc_" + key + "_d"))
        d.setObjectName("Muted")
        d.setWordWrap(True)
        bar = QProgressBar()
        bar.setObjectName("ChBar")
        bar.setTextVisible(False)
        bar.setFixedHeight(6)
        bar.setRange(0, target)
        bar.setValue(val)
        if key == "hours":
            prog = f"{fmt_duration(val, language()) if val else '0'} / {fmt_duration(target, language())}"
        else:
            prog = f"{val} / {target}"
        p = QLabel(prog)
        p.setObjectName("Small")
        for w in (t, d, bar, p):
            tv.addWidget(w)
        h.addLayout(tv, 1)
        return card


# ============================================================================== break timer
class BreakTimerPage(QScrollArea):
    PRESETS = (30, 45, 60, 90, 120)

    def __init__(self, ctl, palette_fn=None, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        self.setWidget(body)
        v = QVBoxLayout(body)
        v.setContentsMargins(32, 8, 32, 24)
        v.setSpacing(12)
        v.addWidget(h_label("⏰  " + tr("bt_title"), "H1"))
        sub = QLabel(tr("bt_sub"))
        sub.setObjectName("Muted")
        sub.setWordWrap(True)
        v.addWidget(sub)
        card = QFrame()
        card.setObjectName("ScoreCard")
        cv = QVBoxLayout(card)
        cv.setContentsMargins(24, 22, 24, 22)
        cv.setSpacing(12)
        self.clock = RingClock(palette_fn)
        cv.addWidget(self.clock, 0, Qt.AlignmentFlag.AlignHCenter)
        self.state = QLabel(tr("bt_idle"))
        self.state.setObjectName("Muted")
        self.state.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cv.addWidget(self.state)
        presets = QHBoxLayout()
        presets.addStretch(1)
        self.minutes = int(self._get("break_minutes", 60) or 60)
        self.preset_btns = []
        for m in self.PRESETS:
            b = QPushButton(tr("bt_min", n=m))
            b.setCheckable(True)
            b.setChecked(m == self.minutes)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, m=m: self._set_minutes(m))
            self.preset_btns.append((m, b))
            presets.addWidget(b)
        presets.addStretch(1)
        cv.addLayout(presets)
        row = QHBoxLayout()
        row.addStretch(1)
        self.start_btn = QPushButton("▶  " + tr("bt_start"))
        self.start_btn.setObjectName("Primary")
        self.start_btn.clicked.connect(self.toggle)
        self.reset_btn = QPushButton("↺  " + tr("bt_reset"))
        self.reset_btn.clicked.connect(self.reset)
        for b in (self.start_btn, self.reset_btn):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            row.addWidget(b)
        row.addStretch(1)
        cv.addLayout(row)
        v.addWidget(card)
        # daily limit
        lim = QFrame()
        lim.setObjectName("Card")
        lml = QVBoxLayout(lim)
        lml.setContentsMargins(18, 14, 18, 14)
        lml.setSpacing(8)
        lh = QHBoxLayout()
        lh.addWidget(h_label("📏  " + tr("bt_limit")))
        lh.addStretch(1)
        self.limit_box = QComboBox()
        for hrs in (0, 1, 2, 3, 4, 5, 6):
            self.limit_box.addItem(tr("bt_limit_off") if hrs == 0 else tr("bt_limit_h", n=hrs), hrs)
        cur = int(self._get("daily_limit_h", 0) or 0)
        self.limit_box.setCurrentIndex(max(0, self.limit_box.findData(cur)))
        self.limit_box.currentIndexChanged.connect(self._limit_changed)
        lh.addWidget(self.limit_box)
        lml.addLayout(lh)
        self.limit_bar = QProgressBar()
        self.limit_bar.setObjectName("LiveBar")
        self.limit_bar.setTextVisible(False)
        self.limit_bar.setFixedHeight(10)
        self.limit_text = QLabel()
        self.limit_text.setObjectName("Muted")
        lml.addWidget(self.limit_bar)
        lml.addWidget(self.limit_text)
        v.addWidget(lim)

        self.auto = QCheckBox(tr("bt_auto"))
        self.auto.setChecked(bool(self._get("break_auto", False)))
        self.auto.toggled.connect(lambda on: self.ctl.settings.set("break_auto", bool(on)))
        v.addWidget(self.auto)
        tips = QLabel(tr("bt_tips"))
        tips.setObjectName("Notice")
        tips.setWordWrap(True)
        tips.setContentsMargins(16, 12, 16, 12)
        v.addWidget(tips)
        v.addStretch(1)
        self.left = self.minutes * 60
        self.running = False
        self.confetti = Confetti(self)
        self.tick = QTimer(self)
        self.tick.setInterval(1000)
        self.tick.timeout.connect(self._tick)
        self._show()
        sig = getattr(ctl, "running_changed", None)
        if sig is not None:
            sig.connect(self._game_running)

    def _get(self, key, default):
        try:
            val = self.ctl.settings.get(key)
        except Exception:
            val = None
        return default if val in (None, "") else val

    def showEvent(self, e):
        super().showEvent(e)
        self.refresh_limit()

    def _limit_changed(self):
        self.ctl.settings.set("daily_limit_h", int(self.limit_box.currentData() or 0))
        self.refresh_limit()

    def refresh_limit(self):
        from app.i18n import language
        from gamestats import fun
        from gamestats.stats import fmt_duration
        hrs = int(self.limit_box.currentData() or 0)
        try:
            today = fun.today_seconds(self.ctl.db.sessions(since=int(__import__("time").time()) - 2 * 86400))
        except Exception:
            today = 0
        played = fmt_duration(today, language()) if today else "0"
        self.limit_bar.setVisible(hrs > 0)
        if not hrs:
            self.limit_text.setText(tr("bt_limit_today", t=played))
            return
        pct = min(100, int(today * 100 / (hrs * 3600)))
        self.limit_bar.setValue(pct)
        self.limit_bar.setProperty("level", "high" if pct >= 100 else ("mid" if pct >= 75 else "low"))
        self.limit_bar.style().unpolish(self.limit_bar)
        self.limit_bar.style().polish(self.limit_bar)
        left = max(0, hrs * 3600 - today)
        self.limit_text.setText(tr("bt_limit_over", t=played) if not left else
                                tr("bt_limit_left", t=played, l=fmt_duration(left, language())))

    def _set_minutes(self, m):
        self.minutes = m
        self.ctl.settings.set("break_minutes", m)
        for mm, b in self.preset_btns:
            b.setChecked(mm == m)
        if not self.running:
            self.left = m * 60
            self._show()

    def _show(self):
        mm, ss = divmod(max(0, self.left), 60)
        hh, mm = divmod(mm, 60)
        self.clock.set(f"{hh}:{mm:02d}:{ss:02d}" if hh else f"{mm:02d}:{ss:02d}", self.left / max(1, self.minutes * 60))
        self.start_btn.setText(("⏸  " + tr("bt_pause")) if self.running else ("▶  " + tr("bt_start")))
        if self.running:
            self.state.setText(tr("bt_running"))

    def toggle(self):
        if self.running:
            self.running = False
            self.tick.stop()
            self.state.setText(tr("bt_paused"))
        else:
            if self.left <= 0:
                self.left = self.minutes * 60
            self.running = True
            self.tick.start()
        self._show()

    def reset(self):
        self.running = False
        self.tick.stop()
        self.left = self.minutes * 60
        self.state.setText(tr("bt_idle"))
        self._show()

    def _tick(self):
        self.left -= 1
        if self.left <= 0:
            self.left = 0
            self.running = False
            self.tick.stop()
            self._ring()
        self._show()

    def _ring(self):
        self.state.setText("☕  " + tr("bt_done"))
        self.confetti.burst(90)
        self.ctl.toast.emit("☕  " + tr("bt_done"), "info")
        try:
            from PySide6.QtWidgets import QApplication
            QApplication.beep()
            win = self.window()
            QApplication.alert(win, 0)
            tray = getattr(win, "tray", None)
            if tray is not None:
                tray.showMessage("TURBEX", tr("bt_done"))
        except Exception:
            pass

    def _game_running(self, _gid, running):
        if running and self.auto.isChecked() and not self.running:
            self.left = self.minutes * 60
            self.toggle()


def _bg(fn, *args, done=None, failed=None):
    from PySide6.QtCore import QThreadPool
    from ui.controller import Worker
    w = Worker(fn, *args)
    if done:
        w.s.done.connect(done)
    if failed:
        w.s.failed.connect(failed)
    QThreadPool.globalInstance().start(w)


def _thumbs(paths, w=320, h=180):
    """Scaled QImages for the paths (runs in a worker thread: QImage is safe off the UI thread)."""
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QImageReader
    out = []
    for p in paths:
        r = QImageReader(p)
        r.setAutoTransform(True)
        sz = r.size()
        if sz.isValid() and sz.width() > 0:
            r.setScaledSize(sz.scaled(QSize(w, h), Qt.AspectRatioMode.KeepAspectRatioByExpanding))
        img = r.read()
        out.append((p, img if not img.isNull() else None))
    return out


# ============================================================================== screenshots
class ScreenshotsPage(QWidget):
    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QListWidget
        self.ctl = ctl
        self.loaded = False
        self.shots: list = []
        v = QVBoxLayout(self)
        v.setContentsMargins(32, 8, 32, 24)
        v.setSpacing(12)
        head = QHBoxLayout()
        tl = QVBoxLayout()
        tl.addWidget(h_label("📸  " + tr("ss_title"), "H1"))
        sub = QLabel(tr("ss_sub"))
        sub.setObjectName("Muted")
        sub.setWordWrap(True)
        tl.addWidget(sub)
        head.addLayout(tl, 1)
        self.filter = QComboBox()
        for k in ("all", "steam", "xbox", "windows"):
            self.filter.addItem(tr("ss_src_" + k), k)
        self.filter.currentIndexChanged.connect(self._fill)
        head.addWidget(self.filter)
        rb = QPushButton("⟳  " + tr("ss_reload"))
        rb.clicked.connect(self.reload)
        head.addWidget(rb)
        v.addLayout(head)
        self.status = QLabel()
        self.status.setObjectName("Muted")
        v.addWidget(self.status)
        # screenshot of the day
        self.daily = QPushButton()
        self.daily.setObjectName("DailyShot")
        self.daily.setCursor(Qt.CursorShape.PointingHandCursor)
        self.daily.setFixedHeight(230)
        self.daily.setIconSize(QSize(900, 210))
        self.daily.hide()
        self.daily_path = None
        self.daily.clicked.connect(self._view_daily)
        v.addWidget(self.daily)
        self.grid = QListWidget()
        self.grid.setObjectName("ShotGrid")
        self.grid.setViewMode(QListWidget.ViewMode.IconMode)
        self.grid.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.grid.setMovement(QListWidget.Movement.Static)
        self.grid.setIconSize(QSize(256, 144))
        self.grid.setGridSize(QSize(272, 186))
        self.grid.setSpacing(8)
        self.grid.setWordWrap(True)
        self.grid.itemDoubleClicked.connect(self._view)
        self.grid.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.grid.customContextMenuRequested.connect(self._menu)
        v.addWidget(self.grid, 1)
        hint = QLabel(tr("ss_hint"))
        hint.setObjectName("Small")
        v.addWidget(hint)
        self.thumbs: dict = {}

    def showEvent(self, e):
        super().showEvent(e)
        if not self.loaded:
            self.reload()

    def reload(self):
        from core import media
        self.loaded = True
        self.status.setText(tr("ss_loading"))
        _bg(lambda: media.list_shots(media.shot_dirs()), done=self._listed,
            failed=lambda m: self.status.setText(str(m)))

    def _listed(self, shots):
        self.shots = shots
        self._fill()
        from core import media
        pick = media.shot_of_the_day(shots)
        self.daily_path = pick["path"] if pick else None
        if pick:
            _bg(_thumbs, [pick["path"]], 900, 210, done=self._got_daily)
        else:
            self.daily.hide()
        missing = [s["path"] for s in shots if s["path"] not in self.thumbs]
        if missing:
            _bg(_thumbs, missing, done=self._got_thumbs)

    def _got_thumbs(self, pairs):
        from PySide6.QtGui import QIcon, QPixmap
        for p, img in pairs:
            if img is not None:
                self.thumbs[p] = QIcon(QPixmap.fromImage(img))
        self._fill()

    def _fill(self):
        import datetime as dt
        from PySide6.QtWidgets import QListWidgetItem
        src = self.filter.currentData()
        shots = [s for s in self.shots if src == "all" or s["source"] == src]
        self.grid.clear()
        for s in shots:
            when = dt.datetime.fromtimestamp(s["mtime"]).strftime("%Y-%m-%d %H:%M")
            label = {"steam": "Steam", "xbox": "Xbox", "windows": "Windows"}[s["source"]] + "  ·  " + when
            it = QListWidgetItem(label)
            if s["path"] in self.thumbs:
                it.setIcon(self.thumbs[s["path"]])
            it.setData(Qt.ItemDataRole.UserRole, s["path"])
            it.setToolTip(s["path"])
            self.grid.addItem(it)
        self.status.setText(tr("ss_count", n=len(shots)) if shots else tr("ss_empty"))

    def _got_daily(self, pairs):
        from PySide6.QtGui import QIcon, QPixmap
        if not pairs or pairs[0][1] is None:
            return
        self.daily.setIcon(QIcon(QPixmap.fromImage(pairs[0][1])))
        self.daily.setText("   ⭐  " + tr("ss_daily"))
        self.daily.show()

    def _view_daily(self):
        if self.daily_path:
            paths = [s["path"] for s in self.shots]
            i = paths.index(self.daily_path) if self.daily_path in paths else 0
            self.lightbox = Lightbox(self, paths or [self.daily_path], i)

    def _view(self, it):
        paths = [self.grid.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.grid.count())]
        self.lightbox = Lightbox(self, paths, self.grid.row(it))

    def _open(self, it):
        QDesktopServices.openUrl(QUrl.fromLocalFile(it.data(Qt.ItemDataRole.UserRole)))

    def _menu(self, pos):
        from pathlib import Path
        from PySide6.QtGui import QGuiApplication, QImage
        from PySide6.QtWidgets import QMenu
        it = self.grid.itemAt(pos)
        if not it:
            return
        path = it.data(Qt.ItemDataRole.UserRole)
        m = QMenu(self)
        m.addAction("🔍  " + tr("lb_view"), lambda: self._view(it))
        m.addAction("🖼  " + tr("ss_open"), lambda: self._open(it))
        m.addAction("📁  " + tr("ss_folder"),
                    lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent))))
        m.addAction("⧉  " + tr("ss_copy"), lambda: (QGuiApplication.clipboard().setImage(QImage(path)),
                                                    self.ctl.toast.emit(tr("ss_copied"), "success")))
        m.exec(self.grid.viewport().mapToGlobal(pos))


# ============================================================================== free games
class FreeGamesPage(QScrollArea):
    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.loaded = False
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        self.setWidget(body)
        v = QVBoxLayout(body)
        v.setContentsMargins(32, 8, 32, 24)
        v.setSpacing(12)
        head = QHBoxLayout()
        tl = QVBoxLayout()
        tl.addWidget(h_label("🎁  " + tr("fg_title"), "H1"))
        sub = QLabel(tr("fg_sub"))
        sub.setObjectName("Muted")
        sub.setWordWrap(True)
        tl.addWidget(sub)
        head.addLayout(tl, 1)
        rb = QPushButton("⟳  " + tr("ss_reload"))
        rb.clicked.connect(self.reload)
        head.addWidget(rb)
        v.addLayout(head)
        self.status = QLabel()
        self.status.setObjectName("Muted")
        v.addWidget(self.status)
        self.grid = QGridLayout()
        self.grid.setSpacing(14)
        v.addLayout(self.grid)
        v.addStretch(1)
        self.images: dict = {}
        self.countdowns: list = []
        self.cd_timer = QTimer(self)
        self.cd_timer.setInterval(1000)
        self.cd_timer.timeout.connect(self._tick)
        self.cd_timer.start()

    def showEvent(self, e):
        super().showEvent(e)
        if not self.loaded:
            self.reload()

    def reload(self):
        from app.i18n import language
        from core import media
        self.loaded = True
        self.status.setText(tr("fg_loading"))
        _bg(media.fetch_free_games, language(), done=self.show_games,
            failed=lambda m: self.status.setText(tr("fg_failed")))

    def show_games(self, games):
        from core import media
        self.countdowns = []
        while self.grid.count():
            it = self.grid.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        self.status.setText(tr("fg_count", n=sum(1 for g in games if g["state"] == "now")) if games
                            else tr("fg_none"))
        for i, g in enumerate(games):
            self.grid.addWidget(self._card(g), i // 2, i % 2)
            if g["image"] and g["image"] not in self.images:
                _bg(media.fetch_image, g["image"], done=lambda data, u=g["image"]: self._got_image(u, data))

    def _card(self, g) -> QWidget:
        card = QFrame()
        card.setObjectName("FreeCard")
        cv = QVBoxLayout(card)
        cv.setContentsMargins(0, 0, 0, 14)
        cv.setSpacing(8)
        pic = QLabel()
        pic.setObjectName("FreePic")
        pic.setFixedHeight(190)
        from PySide6.QtWidgets import QSizePolicy
        pic.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pic.setProperty("img_url", g["image"])
        pic.setText("🎮")
        if g["image"] in self.images:
            self._set_pic(pic, self.images[g["image"]])
        cv.addWidget(pic)
        body = QVBoxLayout()
        body.setContentsMargins(16, 0, 16, 0)
        badge = QLabel(("🟢  " + tr("fg_now")) if g["state"] == "now" else ("⏳  " + tr("fg_soon")))
        badge.setObjectName("FreeBadge")
        badge.setProperty("now", "true" if g["state"] == "now" else "false")
        t = QLabel(g["title"])
        t.setObjectName("H2")
        t.setWordWrap(True)
        if g["state"] == "now" and g["end"]:
            when = tr("fg_until", d=g["end"].astimezone().strftime("%Y-%m-%d %H:%M"))
        elif g["start"]:
            when = tr("fg_from", d=g["start"].astimezone().strftime("%Y-%m-%d %H:%M"))
        else:
            when = ""
        w = QLabel(when)
        w.setObjectName("Muted")
        cd = QLabel()
        cd.setObjectName("FreeCountdown")
        if g["state"] == "now" and g["end"]:
            self.countdowns.append((cd, g["end"], "fg_ends_in"))
        elif g["start"]:
            self.countdowns.append((cd, g["start"], "fg_starts_in"))
        else:
            cd.hide()
        btn = QPushButton(("🎁  " + tr("fg_get")) if g["state"] == "now" else ("👀  " + tr("fg_view")))
        btn.setObjectName("Primary" if g["state"] == "now" else "")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(lambda _=False, u=g["url"]: QDesktopServices.openUrl(QUrl(u)))
        for x in (badge, t, w, cd):
            body.addWidget(x)
        body.addWidget(btn, 0, Qt.AlignmentFlag.AlignLeft)
        cv.addLayout(body)
        return card

    def _tick(self):
        import datetime as dt
        from core import media
        now = dt.datetime.now(dt.timezone.utc)
        for lab, when, key in list(self.countdowns):
            try:
                lab.setText("⏳  " + tr(key, t=media.countdown(when, now)))
            except RuntimeError:          # label deleted on refresh
                pass

    def _set_pic(self, pic, pm):
        pic.setPixmap(pm.scaled(pic.width() if pic.width() > 50 else 480, 190,
                                Qt.AspectRatioMode.KeepAspectRatio,
                                Qt.TransformationMode.SmoothTransformation))

    def _got_image(self, url, data):
        from PySide6.QtGui import QPixmap
        pm = QPixmap()
        if not data or not pm.loadFromData(data):
            return
        self.images[url] = pm
        for pic in self.findChildren(QLabel, "FreePic"):
            if pic.property("img_url") == url:
                self._set_pic(pic, pm)


WHEEL_MODES = ("installed", "favorites", "forgotten", "never")


def wheel_pool(games, mode: str) -> list:
    """Games that go on the wheel for a mode (installed games only)."""
    inst = [g for g in games if getattr(g, "installed", False) and not getattr(g, "hidden", False)]
    if mode == "favorites":
        return [g for g in inst if getattr(g, "favorite", False)]
    if mode == "never":
        return [g for g in inst if not getattr(g, "last_played", None)]
    if mode == "forgotten":
        from gamestats import fun
        return fun.forgotten(inst)[:MAX_SLICES]
    return inst
