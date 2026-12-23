"""“How was it?” card shown after a game session, bottom corner of the screen. Pick a mood, maybe a line, done."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from app.i18n import language, tr
from core import diary
from gamestats.stats import fmt_duration

AUTO_CLOSE_MS = 90_000


class SessionPrompt(QWidget):
    saved = Signal(int)          # game id

    def __init__(self, ctl, game_id: int, title: str, duration: int):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint |
                         Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.ctl, self.game_id, self.duration = ctl, game_id, int(duration or 0)
        self.mood = ""
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        card = QFrame()
        card.setObjectName("DiaryCard")
        outer.addWidget(card)
        v = QVBoxLayout(card)
        v.setContentsMargins(20, 16, 20, 16)
        v.setSpacing(10)
        top = QHBoxLayout()
        t = QLabel("📔  " + tr("dy_q"))
        t.setObjectName("DiaryTitle")
        top.addWidget(t)
        top.addStretch(1)
        x = QPushButton("✕")
        x.setObjectName("DiaryX")
        x.setFixedSize(28, 28)
        x.setCursor(Qt.CursorShape.PointingHandCursor)
        x.clicked.connect(self.close)
        top.addWidget(x)
        v.addLayout(top)
        sub = QLabel(tr("dy_sub", game=title, d=fmt_duration(self.duration, language())) if self.duration
                     else tr("dy_sub_manual", game=title))
        sub.setObjectName("DiarySub")
        sub.setWordWrap(True)
        v.addWidget(sub)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.btns = {}
        for m in diary.MOODS:
            b = QPushButton(f"{diary.ICONS[m]}\n{tr('dy_' + m)}")
            b.setObjectName("DiaryMood")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, mm=m: self.pick(mm))
            self.btns[m] = b
            row.addWidget(b)
        v.addLayout(row)
        self.note = QLineEdit()
        self.note.setObjectName("DiaryNote")
        self.note.setMaxLength(280)
        self.note.setPlaceholderText(tr("dy_note_ph"))
        self.note.returnPressed.connect(self.save)
        v.addWidget(self.note)
        foot = QHBoxLayout()
        never = QPushButton(tr("dy_never"))
        never.setObjectName("Ghost")
        never.setCursor(Qt.CursorShape.PointingHandCursor)
        never.clicked.connect(self.turn_off)
        foot.addWidget(never)
        foot.addStretch(1)
        self.save_btn = QPushButton("✓  " + tr("dy_save"))
        self.save_btn.setObjectName("Primary")
        self.save_btn.setEnabled(False)
        self.save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_btn.clicked.connect(self.save)
        foot.addWidget(self.save_btn)
        v.addLayout(foot)
        self.setFixedWidth(400)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.close)
        self.timer.start(AUTO_CLOSE_MS)

    def pick(self, mood):
        self.mood = mood
        for m, b in self.btns.items():
            b.setChecked(m == mood)
        self.save_btn.setEnabled(True)
        self.timer.start(AUTO_CLOSE_MS)
        self.note.setFocus()

    def save(self):
        if not self.mood:
            return
        if diary.add(getattr(self.ctl, "settings", None), self.game_id, self.mood, self.note.text(), self.duration):
            sig = getattr(self.ctl, "toast", None)
            if sig is not None:
                sig.emit(tr("dy_saved"), "success")
            self.saved.emit(self.game_id)
        self.close()

    def turn_off(self):
        st = getattr(self.ctl, "settings", None)
        if st is not None:
            st.set("diary_prompt", "off")
        sig = getattr(self.ctl, "toast", None)
        if sig is not None:
            sig.emit(tr("dy_off"), "info")
        self.close()

    def show_corner(self):
        self.adjustSize()
        scr = QGuiApplication.primaryScreen()
        if scr is not None:
            a = scr.availableGeometry()
            self.move(a.right() - self.width() - 24, a.bottom() - self.height() - 24)
        self.show()
        self.raise_()


def ask(ctl, game_id: int, duration) -> SessionPrompt | None:
    """Show the prompt if it's wanted for this session."""
    if not diary.should_ask(getattr(ctl, "settings", None), duration):
        return None
    g = ctl.game(game_id)
    if g is None:
        return None
    w = SessionPrompt(ctl, game_id, g.title, int(duration))
    w.show_corner()
    return w
