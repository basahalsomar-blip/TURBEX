"""Virtualised cover grid: QListView + model + painted delegate (fast with thousands of games)."""
from __future__ import annotations

from PySide6.QtCore import QAbstractListModel, QModelIndex, QPoint, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractItemView, QListView, QStyle, QStyledItemDelegate, QStyleOptionViewItem

from app.i18n import is_rtl, tr
from integrations import catalog
from ui.widgets.covers import cover_cache, paint_fallback

GameRole = Qt.ItemDataRole.UserRole + 1


class GameListModel(QAbstractListModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.games = []
        self.running = set()

    def set_games(self, games):
        self.beginResetModel()
        self.games = list(games)
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.games)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or index.row() >= len(self.games):
            return None
        g = self.games[index.row()]
        if role == GameRole:
            return g
        if role == Qt.ItemDataRole.DisplayRole:
            return g.title
        if role == Qt.ItemDataRole.ToolTipRole:
            plats = ", ".join(catalog.display_name(s) for s in g.platforms)
            return f"{g.title}\n{plats} · {tr('installed') if g.installed else tr('not_installed')}"
        return None

    def refresh_game(self, game_id: int):
        for i, g in enumerate(self.games):
            if g.id == game_id:
                ix = self.index(i)
                self.dataChanged.emit(ix, ix)


class GameDelegate(QStyledItemDelegate):
    TEXT_H = 50

    def __init__(self, view, palette_fn, card_w=180):
        super().__init__(view)
        self.view = view
        self.palette_fn = palette_fn
        self.card_w = card_w
        cover_cache().ready.connect(lambda _p: view.viewport().update())

    def card_size(self) -> QSize:
        return QSize(self.card_w, int(self.card_w * 1.5) + self.TEXT_H)

    def sizeHint(self, option, index):
        return self.card_size()

    def card_rect(self, cell: QRect) -> QRect:
        s = self.card_size()
        x = cell.x() + (cell.width() - s.width()) // 2
        return QRect(x, cell.y() + (cell.height() - s.height()) // 2, s.width(), s.height())

    def play_rect(self, card: QRect) -> QRect:
        d = 46
        cov_h = int(self.card_w * 1.5)
        x = card.left() + 10 if is_rtl() else card.right() - d - 10
        return QRect(x, card.top() + cov_h - d - 10, d, d)

    def paint(self, p: QPainter, option: QStyleOptionViewItem, index):
        g = index.data(GameRole)
        if g is None:
            return
        pal = self.palette_fn()
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        card = self.card_rect(option.rect)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        selected = bool(option.state & QStyle.StateFlag.State_Selected) and self.view.hasFocus()
        cov = QRectF(card.x(), card.y(), card.width(), self.card_w * 1.5)
        if hover:
            cov = cov.adjusted(-3, -4, 3, 2)   # subtle lift
        radius = 12.0
        clip = QPainterPath()
        clip.addRoundedRect(cov, radius, radius)
        # cover
        pm = cover_cache().get(g.cover_path, QSize(int(cov.width() * 1.25), int(cov.height() * 1.25))) if g.cover_path else None
        if pm:
            p.setClipPath(clip)
            sw, sh = pm.width(), pm.height()
            scale = max(cov.width() / sw, cov.height() / sh)
            tw, th = sw * scale, sh * scale
            p.drawPixmap(QRectF(cov.x() - (tw - cov.width()) / 2, cov.y() - (th - cov.height()) / 2, tw, th),
                         pm, QRectF(0, 0, sw, sh))
            p.setClipping(False)
        else:
            paint_fallback(p, cov, g.title, radius, pal.qc("accent"))
        if not g.installed:
            p.fillPath(clip, QColor(0, 0, 0, 120))
        # border / glow
        if hover or selected:
            acc = pal.qc("accent")
            for i, a in enumerate((60, 110)):
                c = QColor(acc)
                c.setAlpha(a)
                p.setPen(QPen(c, 4 - i * 2))
                p.drawRoundedRect(cov.adjusted(-1 + i, -1 + i, 1 - i, 1 - i), radius + 1, radius + 1)
        else:
            p.setPen(QPen(QColor(255, 255, 255, 18), 1))
            p.drawPath(clip)
        # badges
        small = QFont(option.font)
        small.setPointSizeF(7.5)
        small.setBold(True)
        p.setFont(small)
        bx = cov.left() + 8
        by = cov.top() + 8
        if g.favorite:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 140))
            p.drawEllipse(QRectF(cov.right() - 30 if not is_rtl() else cov.left() + 8, by, 22, 22))
            p.setPen(QColor("#ffcc33"))
            p.drawText(QRectF(cov.right() - 30 if not is_rtl() else cov.left() + 8, by, 22, 22),
                       Qt.AlignmentFlag.AlignCenter, "★")
        running = g.id in getattr(self.view.model(), "running", set())
        label = tr("running") if running else (None if g.installed else tr("not_installed"))
        if label:
            fm = QFontMetrics(small)
            w = fm.horizontalAdvance(label) + 14
            r = QRectF(bx if not is_rtl() or g.favorite is False else bx, by, w, 20)
            if is_rtl():
                r.moveRight(cov.right() - 8 - (30 if g.favorite else 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#1f9d55") if running else QColor(0, 0, 0, 170))
            p.drawRoundedRect(r, 10, 10)
            p.setPen(QColor("#ffffff"))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, label)
        # hover play button
        if hover:
            pr = QRectF(self.play_rect(card))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(pal.qc("accent") if g.installed else QColor(0, 0, 0, 170))
            p.drawEllipse(pr)
            p.setBrush(QColor("#ffffff"))
            if g.installed:
                c = pr.center()
                tri = QPainterPath()
                tri.moveTo(c.x() - 6, c.y() - 9)
                tri.lineTo(c.x() + 10, c.y())
                tri.lineTo(c.x() - 6, c.y() + 9)
                tri.closeSubpath()
                p.drawPath(tri)
            else:
                p.setPen(QPen(QColor("#ffffff"), 2.4))
                c = pr.center()
                p.drawLine(int(c.x()), int(c.y() - 9), int(c.x()), int(c.y() + 6))
                p.drawLine(int(c.x() - 6), int(c.y()), int(c.x()), int(c.y() + 6))
                p.drawLine(int(c.x() + 6), int(c.y()), int(c.x()), int(c.y() + 6))
        # text
        tf = QFont(option.font)
        tf.setPointSizeF(9.6)
        tf.setWeight(QFont.Weight.DemiBold)
        p.setFont(tf)
        p.setPen(pal.qc("text"))
        tr_rect = QRect(card.x() + 2, int(card.y() + self.card_w * 1.5) + 8, card.width() - 4, 20)
        align = (Qt.AlignmentFlag.AlignRight if is_rtl() else Qt.AlignmentFlag.AlignLeft) | Qt.AlignmentFlag.AlignVCenter
        p.drawText(tr_rect, align, QFontMetrics(tf).elidedText(g.title, Qt.TextElideMode.ElideRight, tr_rect.width()))
        # platform dots + names
        sf = QFont(option.font)
        sf.setPointSizeF(8)
        p.setFont(sf)
        y = tr_rect.bottom() + 4
        names = " · ".join(dict.fromkeys(catalog.display_name(s) for s in g.platforms))
        dot_x = card.right() - 8 if is_rtl() else card.x() + 2
        p.setPen(Qt.PenStyle.NoPen)
        for i, s in enumerate(list(dict.fromkeys(g.platforms))[:3]):
            p.setBrush(QColor(catalog.color(s)))
            off = (-i * 9) if is_rtl() else (i * 9)
            p.drawEllipse(QRectF(dot_x + off, y + 5, 7, 7))
        n = min(3, len(set(g.platforms)))
        p.setPen(pal.qc("muted"))
        text_rect = QRect(card.x() + 2, y, card.width() - 4, 18)
        if is_rtl():
            text_rect.setRight(card.right() - 6 - n * 9)
        else:
            text_rect.setLeft(card.x() + 6 + n * 9)
        p.drawText(text_rect, align, QFontMetrics(sf).elidedText(names, Qt.TextElideMode.ElideRight, text_rect.width()))
        p.restore()


class GameGrid(QListView):
    """Signals carry game ids."""
    open_game = Signal(int)
    play_game = Signal(int)
    context_game = Signal(int, QPoint)

    def __init__(self, palette_fn, card_w=180, row=False, parent=None):
        super().__init__(parent)
        self.row = row
        self.model_ = GameListModel(self)
        self.setModel(self.model_)
        self.delegate = GameDelegate(self, palette_fn, card_w)
        self.setItemDelegate(self.delegate)
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setMovement(QListView.Movement.Static)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setUniformItemSizes(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setMouseTracking(True)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.verticalScrollBar().setSingleStep(24)
        self.horizontalScrollBar().setSingleStep(30)
        self.setFrameShape(QListView.Shape.NoFrame)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._ctx)
        self.viewport().setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        if row:
            self.setFlow(QListView.Flow.LeftToRight)
            self.setWrapping(False)
            self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            self.setFixedHeight(self.delegate.card_size().height() + 26)
        self._update_grid()

    def set_card_width(self, w: int):
        self.delegate.card_w = w
        if self.row:
            self.setFixedHeight(self.delegate.card_size().height() + 26)
        self._update_grid()

    def set_games(self, games):
        self.model_.set_games(games)

    def _update_grid(self):
        s = self.delegate.card_size()
        gap = 18
        if self.row:
            self.setGridSize(QSize(s.width() + gap, s.height() + 10))
            return
        # leave room for the vertical scrollbar, which QListView reserves while laying out
        sb = 0 if self.verticalScrollBar().isVisible() else self.verticalScrollBar().sizeHint().width()
        vw = max(1, self.viewport().width() - sb - 4)
        cols = max(1, (vw + gap) // (s.width() + gap))
        size = QSize(vw // cols, s.height() + gap)
        if size != self.gridSize():
            self.setGridSize(size)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._update_grid()
        QTimer.singleShot(0, self._update_grid)   # viewport width settles after scrollbars are laid out

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, self._update_grid)

    def wheelEvent(self, e):
        if self.row:
            e.ignore()   # let the page scroll vertically
            return
        super().wheelEvent(e)

    def _game_at(self, pos):
        ix = self.indexAt(pos)
        return ix.data(GameRole) if ix.isValid() else None, ix

    def mouseReleaseEvent(self, e):
        g, ix = self._game_at(e.position().toPoint())
        if g is not None and e.button() == Qt.MouseButton.LeftButton:
            card = self.delegate.card_rect(self.visualRect(ix))
            if self.delegate.play_rect(card).contains(e.position().toPoint()):
                self.play_game.emit(g.id)
            elif card.contains(e.position().toPoint()):
                self.open_game.emit(g.id)
        super().mouseReleaseEvent(e)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            ix = self.currentIndex()
            g = ix.data(GameRole) if ix.isValid() else None
            if g:
                if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
                    self.play_game.emit(g.id)
                else:
                    self.open_game.emit(g.id)
                return
        super().keyPressEvent(e)

    def _ctx(self, pos):
        g, _ = self._game_at(pos)
        if g is not None:
            self.context_game.emit(g.id, self.viewport().mapToGlobal(pos))

    def leaveEvent(self, e):
        self.viewport().update()
        super().leaveEvent(e)
