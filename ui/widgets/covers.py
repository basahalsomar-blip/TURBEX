"""Asynchronous, cached cover image loading + the generated fallback cover."""
from __future__ import annotations

import hashlib

from PySide6.QtCore import QObject, QRectF, QRunnable, QSize, Qt, QThreadPool, Signal
from PySide6.QtGui import QColor, QFont, QImage, QImageReader, QLinearGradient, QPainter, QPainterPath, QPixmap


class _Sig(QObject):
    loaded = Signal(str, QImage)


class _Load(QRunnable):
    def __init__(self, path: str, size: QSize, key: str, sig: _Sig):
        super().__init__()
        self.path, self.size, self.key, self.sig = path, size, key, sig

    def run(self):
        r = QImageReader(self.path)
        r.setAutoTransform(True)
        src = r.size()
        if src.isValid() and src.width() > 0:
            scaled = src.scaled(self.size, Qt.AspectRatioMode.KeepAspectRatioByExpanding)
            r.setScaledSize(scaled)
        img = r.read()
        self.sig.loaded.emit(self.key, img)


class CoverCache(QObject):
    """get(path, size) returns a QPixmap or None (then loads it and emits `ready`)."""
    ready = Signal(str)

    def __init__(self):
        super().__init__()
        self._cache: dict = {}
        self._pending = set()
        self._sig = _Sig()
        self._sig.loaded.connect(self._done)
        self._pool = QThreadPool()
        self._pool.setMaxThreadCount(3)

    def key(self, path: str, size: QSize) -> str:
        return f"{path}|{size.width()}x{size.height()}"

    def get(self, path: str, size: QSize):
        if not path:
            return None
        k = self.key(path, size)
        pm = self._cache.get(k)
        if pm is not None:
            return pm if not pm.isNull() else None
        if k not in self._pending:
            self._pending.add(k)
            self._pool.start(_Load(path, size, k, self._sig))
        return None

    def invalidate(self, path: str = None):
        if path is None:
            self._cache.clear()
        else:
            for k in [k for k in self._cache if k.startswith(path + "|")]:
                del self._cache[k]

    def _done(self, key: str, img: QImage):
        self._pending.discard(key)
        self._cache[key] = QPixmap.fromImage(img) if not img.isNull() else QPixmap()
        if len(self._cache) > 1500:
            for k in list(self._cache)[:300]:
                del self._cache[k]
        self.ready.emit(key.split("|")[0])


_CACHE = None


def cover_cache() -> CoverCache:
    global _CACHE
    if _CACHE is None:
        _CACHE = CoverCache()
    return _CACHE


def title_colors(title: str) -> tuple:
    h = int(hashlib.md5(title.encode("utf-8")).hexdigest()[:6], 16)
    hue = h % 360
    return QColor.fromHsv(hue, 150, 120), QColor.fromHsv((hue + 40) % 360, 190, 45)


def paint_fallback(p: QPainter, rect: QRectF, title: str, radius: float, accent: QColor):
    """Generated cover for games without art: gradient + initials. Clearly not real artwork."""
    c1, c2 = title_colors(title)
    g = QLinearGradient(rect.topLeft(), rect.bottomRight())
    g.setColorAt(0, c1)
    g.setColorAt(1, c2)
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    p.fillPath(path, g)
    words = [w for w in title.replace(":", " ").split() if w[:1].isalnum()]
    initials = "".join(w[0] for w in words[:2]).upper() or "?"
    f = QFont(p.font())
    f.setPointSizeF(max(10, rect.width() / 5.5))
    f.setWeight(QFont.Weight.Black)
    p.setFont(f)
    p.setPen(QColor(255, 255, 255, 220))
    p.drawText(rect.adjusted(8, 0, -8, -rect.height() * 0.18), Qt.AlignmentFlag.AlignCenter, initials)
    f.setPointSizeF(max(7.5, rect.width() / 18))
    f.setWeight(QFont.Weight.DemiBold)
    p.setFont(f)
    p.setPen(QColor(255, 255, 255, 200))
    p.drawText(rect.adjusted(10, rect.height() * 0.62, -10, -8),
               Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap, title)
