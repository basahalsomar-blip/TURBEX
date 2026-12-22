"""Small reusable widgets: stat tiles, hero banner, toasts, badges, page fade."""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath
from PySide6.QtWidgets import (QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout,
                               QWidget)

from app.i18n import is_rtl
from integrations import catalog
from ui.widgets.covers import cover_cache, title_colors


class StatTile(QFrame):
    def __init__(self, label: str, value: str = "—", parent=None):
        super().__init__(parent)
        self.setObjectName("StatTile")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(2)
        self.value = QLabel(value)
        self.value.setObjectName("StatValue")
        self.label = QLabel(label)
        self.label.setObjectName("StatLabel")
        self.label.setWordWrap(True)
        lay.addWidget(self.value)
        lay.addWidget(self.label)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set(self, value: str):
        self.value.setText(value)


def platform_badge(source: str) -> QLabel:
    lab = QLabel(catalog.display_name(source))
    lab.setObjectName("Badge")
    c = QColor(catalog.color(source))
    lab.setStyleSheet(f"background: rgba({c.red()},{c.green()},{c.blue()},0.18); color: {c.lighter(130).name()};")
    return lab


def h_label(text: str, name: str = "H2") -> QLabel:
    lab = QLabel(text)
    lab.setObjectName(name)
    return lab


class HeroBanner(QWidget):
    """Wide image (game hero art or blurred-looking cover) with a dark gradient for overlaid content."""

    def __init__(self, palette_fn, height=300, parent=None):
        super().__init__(parent)
        self.palette_fn = palette_fn
        self.image_path = None
        self.fallback_title = ""
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        cover_cache().ready.connect(lambda p: self.update() if p == self.image_path else None)
        self.content = QVBoxLayout(self)
        self.content.setContentsMargins(36, 30, 36, 30)

    def set_image(self, path, title=""):
        self.image_path = path
        self.fallback_title = title
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(r, 20, 20)
        p.setClipPath(clip)
        pm = cover_cache().get(self.image_path, QSize(1600, 600)) if self.image_path else None
        if pm:
            sw, sh = pm.width(), pm.height()
            s = max(r.width() / sw, r.height() / sh)
            tw, th = sw * s, sh * s
            p.drawPixmap(QRectF((r.width() - tw) / 2, (r.height() - th) * 0.35, tw, th), pm, QRectF(0, 0, sw, sh))
        else:
            c1, c2 = title_colors(self.fallback_title or "TURBEX")
            acc = self.palette_fn().qc("accent")
            g = QLinearGradient(r.topLeft(), r.bottomRight())
            g.setColorAt(0, acc.darker(170))
            g.setColorAt(0.6, c2)
            g.setColorAt(1, c1.darker(150))
            p.fillRect(r, g)
        shade = QLinearGradient(r.topRight() if is_rtl() else r.topLeft(), r.topLeft() if is_rtl() else r.topRight())
        shade.setColorAt(0, QColor(0, 0, 0, 215))
        shade.setColorAt(0.55, QColor(0, 0, 0, 120))
        shade.setColorAt(1, QColor(0, 0, 0, 20))
        p.fillRect(r, shade)
        bottom = QLinearGradient(r.bottomLeft(), r.topLeft())
        bottom.setColorAt(0, QColor(0, 0, 0, 150))
        bottom.setColorAt(0.5, QColor(0, 0, 0, 0))
        p.fillRect(r, bottom)
        p.setClipping(False)
        p.setPen(QColor(255, 255, 255, 22))
        p.drawPath(clip)


class Toast(QLabel):
    COLORS = {"info": None, "success": "#1f9d55", "error": "#e5484d"}

    def __init__(self, parent, text, kind="info"):
        super().__init__(text, parent)
        self.setObjectName("Toast")
        self.setWordWrap(True)
        self.setMaximumWidth(460)
        c = self.COLORS.get(kind)
        if c:
            self.setStyleSheet(f"#Toast {{ border-left: 4px solid {c}; }}" if not is_rtl()
                               else f"#Toast {{ border-right: 4px solid {c}; }}")
        self.adjustSize()
        eff = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(eff)
        self.anim = QPropertyAnimation(eff, b"opacity", self)
        self.anim.setDuration(220)
        self.anim.setStartValue(0.0)
        self.anim.setEndValue(1.0)
        self.anim.start()
        QTimer.singleShot(4200 if kind != "error" else 7000, self._fade)

    def _fade(self):
        eff = self.graphicsEffect()
        a = QPropertyAnimation(eff, b"opacity", self)
        a.setDuration(300)
        a.setStartValue(1.0)
        a.setEndValue(0.0)
        a.finished.connect(self.deleteLater)
        a.start()
        self._a = a


class ToastHost:
    """Stacks toasts at the bottom corner of a widget."""

    def __init__(self, host: QWidget):
        self.host = host
        self.toasts = []

    def show(self, text, kind="info"):
        t = Toast(self.host, text, kind)
        t.destroyed.connect(lambda *_: self._remove(t))
        self.toasts.append(t)
        t.show()
        t.raise_()
        self.layout()

    def _remove(self, t):
        if t in self.toasts:
            self.toasts.remove(t)
        self.layout()

    def layout(self):
        y = self.host.height() - 24
        for t in reversed(self.toasts):
            try:
                t.adjustSize()
                y -= t.height()
                x = 24 if is_rtl() else self.host.width() - t.width() - 24
                t.move(x, y)
                y -= 10
            except RuntimeError:
                pass


def fade_in(w: QWidget, ms=180):
    eff = QGraphicsOpacityEffect(w)
    w.setGraphicsEffect(eff)
    a = QPropertyAnimation(eff, b"opacity", w)
    a.setDuration(ms)
    a.setStartValue(0.0)
    a.setEndValue(1.0)
    a.setEasingCurve(QEasingCurve.Type.OutCubic)
    a.finished.connect(lambda: w.setGraphicsEffect(None))
    a.start()
    w._fade_anim = a


def hline() -> QFrame:
    f = QFrame()
    f.setFixedHeight(1)
    f.setStyleSheet("background: rgba(127,127,127,0.18);")
    return f


def row(*widgets, spacing=10, stretch_end=True) -> QHBoxLayout:
    lay = QHBoxLayout()
    lay.setSpacing(spacing)
    for w in widgets:
        if isinstance(w, int):
            lay.addSpacing(w)
        elif w is None:
            lay.addStretch(1)
        else:
            lay.addWidget(w)
    if stretch_end:
        lay.addStretch(1)
    return lay
