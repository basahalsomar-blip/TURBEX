"""Ctrl+K quick search overlay."""
from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtWidgets import QFrame, QLabel, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from app.i18n import tr
from integrations import catalog


class CommandPalette(QWidget):
    open_game = Signal(int)
    play_game = Signal(int)

    def __init__(self, ctl, parent):
        super().__init__(parent)
        self.ctl = ctl
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet("CommandPalette { background: rgba(0,0,0,0.45); }")
        self.panel = QFrame(self)
        self.panel.setObjectName("Palette")
        v = QVBoxLayout(self.panel)
        v.setContentsMargins(6, 6, 6, 10)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText(tr("search_placeholder"))
        self.edit.textChanged.connect(self._search)
        self.edit.installEventFilter(self)
        v.addWidget(self.edit)
        self.list = QListWidget()
        self.list.itemActivated.connect(lambda it: self._go(it, False))
        v.addWidget(self.list)
        hint = QLabel(tr("palette_hint"))
        hint.setObjectName("Small")
        hint.setContentsMargins(14, 0, 14, 0)
        v.addWidget(hint)
        self.hide()

    def open(self):
        p = self.parentWidget()
        self.setGeometry(0, 0, p.width(), p.height())
        w = min(680, p.width() - 80)
        self.panel.setGeometry((p.width() - w) // 2, 90, w, min(520, p.height() - 140))
        self.show()
        self.raise_()
        self.edit.clear()
        self._search("")
        self.edit.setFocus()

    def mousePressEvent(self, e):
        if not self.panel.geometry().contains(e.position().toPoint()):
            self.hide()

    def _search(self, text):
        self.list.clear()
        games = self.ctl.index.search(text, limit=40) if text.strip() else \
            sorted(self.ctl.games, key=lambda g: g.last_played or 0, reverse=True)[:12]
        for g in games:
            plats = " · ".join(dict.fromkeys(catalog.display_name(s) for s in g.platforms))
            status = tr("installed") if g.installed else tr("not_installed")
            it = QListWidgetItem(f"{g.title}\n{plats}  —  {status}")
            it.setData(Qt.ItemDataRole.UserRole, g.id)
            self.list.addItem(it)
        if self.list.count():
            self.list.setCurrentRow(0)

    def _go(self, item, play):
        if not item:
            return
        gid = item.data(Qt.ItemDataRole.UserRole)
        self.hide()
        (self.play_game if play else self.open_game).emit(gid)

    def eventFilter(self, obj, e):
        if obj is self.edit and e.type() == QEvent.Type.KeyPress:
            k = e.key()
            if k == Qt.Key.Key_Escape:
                self.hide()
                return True
            if k in (Qt.Key.Key_Down, Qt.Key.Key_Up):
                r = self.list.currentRow() + (1 if k == Qt.Key.Key_Down else -1)
                self.list.setCurrentRow(max(0, min(self.list.count() - 1, r)))
                return True
            if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._go(self.list.currentItem(), bool(e.modifiers() & Qt.KeyboardModifier.ControlModifier))
                return True
        return super().eventFilter(obj, e)
