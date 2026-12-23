"""Home dashboard."""
from __future__ import annotations

import datetime
import os

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QScrollArea, QSizePolicy,
                               QVBoxLayout, QWidget)

from app.i18n import is_rtl, language, relative_time, tr
from gamestats import fun
from gamestats.stats import fmt_duration
from integrations import catalog
from ui.widgets.common import HeroBanner, h_label
from ui.widgets.game_grid import GameGrid


TOOLS = (("chat", "💬", "#5865f2", "#8b5cf6"), ("protection", "🛡", "#22c55e", "#0ea5e9"),
         ("specs", "🖥", "#6366f1", "#a855f7"), ("programs", "▤", "#0ea5e9", "#6366f1"), ("gamers", "🎮", "#8b5cf6", "#ec4899"),
         ("build", "🧩", "#f59e0b", "#ec4899"),
         ("update", "⬆", "#ec4899", "#f97316"))

# live system meters: key, icon, colour
METERS = (("cpu", "⚙", "#0ea5e9"), ("ram", "▦", "#8b5cf6"), ("disk", "◫", "#f59e0b"))

# library stat cards: attribute, label key, icon, gradient
STATS = (("t_total", "stat_total", "🎮", "#8b5cf6", "#6366f1"),
         ("t_inst", "stat_installed", "✓", "#22c55e", "#14b8a6"),
         ("t_tracked", "stat_tracked", "⏱", "#0ea5e9", "#6366f1"),
         ("t_plat", "stat_platform", "🕹", "#f59e0b", "#ef4444"))


def rgba(hex_color: str, a: float) -> str:
    c = QColor(hex_color)
    return f"rgba({c.red()},{c.green()},{c.blue()},{a})"


def grad(c1: str, c2: str) -> str:
    return f"qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {c1}, stop:1 {c2})"


def icon_badge(icon: str, c1: str, c2: str, size: int = 42) -> QLabel:
    ic = QLabel(icon)
    ic.setFixedSize(size, size)
    ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
    ic.setStyleSheet(f"background: {grad(c1, c2)}; border-radius: {size // 3}px; font-size: {int(size * 0.38)}pt;"
                     "color: white;")
    return ic


def section_head(text: str) -> QHBoxLayout:
    """Section title with a small accent bar in front of it."""
    h = QHBoxLayout()
    h.setSpacing(10)
    bar = QFrame()
    bar.setObjectName("SectionBar")
    bar.setFixedSize(5, 22)
    h.addWidget(bar)
    h.addWidget(h_label(text))
    return h


class ToolCard(QPushButton):
    """Clickable quick-tool card: tinted gradient background, icon, title, description and an arrow."""

    def __init__(self, key, icon, c1, c2):
        super().__init__()
        self.setObjectName("ToolCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(132)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setStyleSheet(
            f"QPushButton#ToolCard {{ background: {grad(rgba(c1, 0.20), rgba(c2, 0.04))};"
            f" border: 1px solid {rgba(c1, 0.35)}; border-radius: 18px; }}"
            f"QPushButton#ToolCard:hover {{ background: {grad(rgba(c1, 0.34), rgba(c2, 0.12))}; border-color: {c1}; }}"
            f"QPushButton#ToolCard:pressed {{ background: {grad(rgba(c1, 0.45), rgba(c2, 0.2))}; }}")
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 14, 16, 14)
        v.setSpacing(6)
        top = QHBoxLayout()
        ic = icon_badge(icon, c1, c2, 44)
        arrow = QLabel("‹" if is_rtl() else "›")
        arrow.setStyleSheet(f"color: {c1}; font-size: 20pt; font-weight: 900; background: transparent;")
        top.addWidget(ic)
        top.addStretch(1)
        top.addWidget(arrow)
        t = QLabel(tr("home_tool_" + key))
        t.setObjectName("ToolTitle")
        d = QLabel(tr("home_tool_" + key + "_d"))
        d.setObjectName("Small")
        d.setWordWrap(True)
        for w in (ic, arrow, t, d):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        v.addLayout(top)
        v.addWidget(t)
        v.addWidget(d)
        v.addStretch(1)


class StatCard(QFrame):
    """Library number with a coloured icon badge."""

    def __init__(self, label: str, icon: str, c1: str, c2: str):
        super().__init__()
        self.setObjectName("StatCard")
        self.setStyleSheet(f"QFrame#StatCard {{ background: {grad(rgba(c1, 0.16), rgba(c2, 0.03))};"
                           f" border: 1px solid {rgba(c1, 0.30)}; border-radius: 18px; }}")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        h = QHBoxLayout(self)
        h.setContentsMargins(18, 16, 18, 16)
        h.setSpacing(14)
        h.addWidget(icon_badge(icon, c1, c2, 48))
        v = QVBoxLayout()
        v.setSpacing(0)
        self.value = QLabel("—")
        self.value.setObjectName("StatValue")
        self.label = QLabel(label)
        self.label.setObjectName("StatLabel")
        self.label.setWordWrap(True)
        v.addWidget(self.value)
        v.addWidget(self.label)
        h.addLayout(v, 1)

    def set(self, value: str):
        self.value.setText(value)


class LiveMeter(QFrame):
    """CPU / RAM / disk usage: icon, name, percentage and a thin bar that turns amber/red when high."""

    def __init__(self, key: str, icon: str, color: str):
        super().__init__()
        self.setObjectName("LiveMeter")
        self.color = color
        self.setFixedWidth(150)
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 10, 14, 12)
        v.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(icon_badge(icon, color, color, 26))
        name = QLabel(tr("chip_" + key))
        name.setObjectName("MeterName")
        top.addWidget(name)
        top.addStretch(1)
        self.val = QLabel("—")
        self.val.setObjectName("MeterValue")
        top.addWidget(self.val)
        v.addLayout(top)
        self.bar = QProgressBar()
        self.bar.setObjectName("MeterBar")
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        v.addWidget(self.bar)
        self.state = None
        self.set(0)

    def set(self, val: float):
        self.val.setText(f"{val:.0f}%")
        self.bar.setValue(int(val))
        state = "bad" if val >= 90 else ("warn" if val >= 70 else "ok")
        if state != self.state:
            self.state = state
            c = {"ok": self.color, "warn": "#f59e0b", "bad": "#ef4444"}[state]
            self.bar.setStyleSheet(f"QProgressBar {{ background: {rgba(c, 0.15)}; border: none; border-radius: 3px; }}"
                                   f"QProgressBar::chunk {{ background: {c}; border-radius: 3px; }}")
            self.val.setStyleSheet("" if state == "ok" else f"color: {c};")
            self.setProperty("state", state)
            self.style().unpolish(self)
            self.style().polish(self)


class HomePage(QScrollArea):
    open_game = Signal(int)
    see_all = Signal(str, str)   # sort key, status filter
    go = Signal(str)             # open a tool page: protection / specs / programs / update

    def __init__(self, ctl, palette_fn, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.palette_fn = palette_fn
        self.setWidgetResizable(True)
        body = QWidget()
        self.setWidget(body)
        self.v = QVBoxLayout(body)
        self.v.setContentsMargins(32, 8, 32, 32)
        self.v.setSpacing(22)

        # greeting + live system chips
        gh = QHBoxLayout()
        gv = QVBoxLayout()
        gv.setSpacing(2)
        self.greet = QLabel()
        self.greet.setObjectName("Greeting")
        self.greet_sub = QLabel()
        self.greet_sub.setObjectName("Muted")
        gv.addWidget(self.greet)
        gv.addWidget(self.greet_sub)
        gh.addLayout(gv, 1)
        gh.setSpacing(12)
        self.chips = {}
        for key, icon, color in METERS:
            m = LiveMeter(key, icon, color)
            gh.addWidget(m)
            self.chips[key] = m
        self.v.addLayout(gh)
        self._greet()
        self.live = QTimer(self)
        self.live.setInterval(2000)
        self.live.timeout.connect(self._tick)
        self._tick()

        # hero
        self.hero = HeroBanner(palette_fn, 320)
        hl = self.hero.content
        hl.addStretch(1)
        self.hero_kicker = QLabel()
        self.hero_kicker.setObjectName("HeroSub")
        self.hero_title = QLabel()
        self.hero_title.setObjectName("HeroTitle")
        self.hero_title.setWordWrap(True)
        self.hero_meta = QLabel()
        self.hero_meta.setObjectName("HeroSub")
        from app.i18n import is_rtl
        side = Qt.AlignmentFlag.AlignRight if is_rtl() else Qt.AlignmentFlag.AlignLeft
        for lab in (self.hero_kicker, self.hero_title, self.hero_meta):
            # absolute alignment so Latin game titles still sit on the reading side in Arabic
            lab.setAlignment(Qt.AlignmentFlag.AlignAbsolute | side | Qt.AlignmentFlag.AlignVCenter)
            hl.addWidget(lab)
        hl.addSpacing(10)
        br = QHBoxLayout()
        self.hero_play = QPushButton()
        self.hero_play.setObjectName("Play")
        self.hero_play.setCursor(Qt.CursorShape.PointingHandCursor)
        self.hero_play.clicked.connect(self._hero_primary)
        self.hero_details = QPushButton(tr("details"))
        self.hero_details.setObjectName("Glass")
        self.hero_details.setCursor(Qt.CursorShape.PointingHandCursor)
        self.hero_details.clicked.connect(lambda: self.hero_game and self.open_game.emit(self.hero_game))
        self.hero_add = QPushButton(tr("add_game"))
        self.hero_add.setObjectName("Glass")
        self.hero_random = QPushButton("🎲  " + tr("random_game"))
        self.hero_random.setObjectName("Glass")
        self.hero_random.setCursor(Qt.CursorShape.PointingHandCursor)
        self.hero_random.setToolTip(tr("random_game_tip"))
        self.hero_random.clicked.connect(self.random_game)
        self.random_pick = None
        br.addWidget(self.hero_play)
        br.addWidget(self.hero_details)
        br.addWidget(self.hero_random)
        br.addWidget(self.hero_add)
        br.addStretch(1)
        hl.addLayout(br)
        self.v.addWidget(self.hero)
        self.hero_game = None

        # stats
        tiles = QHBoxLayout()
        tiles.setSpacing(14)
        for attr, label, icon, c1, c2 in STATS:
            card = StatCard(tr(label), icon, c1, c2)
            setattr(self, attr, card)
            tiles.addWidget(card)
        self.v.addLayout(tiles)

        # quick tools
        tw = QVBoxLayout()
        tw.setSpacing(12)
        tw.addLayout(section_head(tr("home_tools")))
        tr_row = QHBoxLayout()
        tr_row.setSpacing(12)
        self.tool_cards = {}
        for key, icon, c1, c2 in TOOLS:
            card = ToolCard(key, icon, c1, c2)
            card.clicked.connect(lambda _=False, k=key: self.go.emit(k))
            tr_row.addWidget(card)
            self.tool_cards[key] = card
        tw.addLayout(tr_row)
        self.v.addLayout(tw)

        # mini cards: weekly challenges, free game of the week, wishlist (each opens its page)
        mini = QHBoxLayout()
        mini.setSpacing(12)
        self.mini = {}
        for key, icon in (("challenges", "🎯"), ("free", "🎁"), ("wishlist", "📝")):
            b = QPushButton()
            b.setObjectName("MiniCard")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self.go.emit(k))
            bl = QHBoxLayout(b)
            bl.setContentsMargins(14, 10, 14, 10)
            bl.setSpacing(12)
            ic = QLabel(icon)
            ic.setObjectName("MiniIcon")
            bl.addWidget(ic)
            col = QVBoxLayout()
            col.setSpacing(2)
            t = QLabel(tr("mini_" + key))
            t.setObjectName("MiniTitle")
            val = QLabel("…")
            val.setObjectName("MiniValue")
            val.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            bar = QProgressBar()
            bar.setObjectName("ChBar")
            bar.setTextVisible(False)
            bar.setFixedHeight(5)
            bar.setVisible(key == "challenges")
            for w in (t, val, bar):
                w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
                col.addWidget(w)
            ic.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            bl.addLayout(col, 1)
            mini.addWidget(b)
            self.mini[key] = (val, bar)
        self.v.addLayout(mini)
        self.memory = QPushButton()
        self.memory.setObjectName("MemoryBar")
        self.memory.setCursor(Qt.CursorShape.PointingHandCursor)
        self.memory.hide()
        self.memory_gid = None
        self.memory.clicked.connect(lambda: self.memory_gid and self.open_game.emit(self.memory_gid))
        self.v.addWidget(self.memory)
        # daily mission
        self.mission = QFrame()
        self.mission.setObjectName("Mission")
        ml = QHBoxLayout(self.mission)
        ml.setContentsMargins(16, 12, 16, 12)
        ml.setSpacing(14)
        mi = QLabel("🎯")
        mi.setObjectName("MiniIcon")
        ml.addWidget(mi)
        mc = QVBoxLayout()
        mc.setSpacing(4)
        self.mission_title = QLabel()
        self.mission_title.setObjectName("MiniValue")
        self.mission_title.setWordWrap(True)
        self.mission_bar = QProgressBar()
        self.mission_bar.setObjectName("ChBar")
        self.mission_bar.setTextVisible(False)
        self.mission_bar.setFixedHeight(6)
        self.mission_sub = QLabel()
        self.mission_sub.setObjectName("MiniTitle")
        for w in (self.mission_title, self.mission_bar, self.mission_sub):
            mc.addWidget(w)
        ml.addLayout(mc, 1)
        self.mission_play = QPushButton("▶  " + tr("play"))
        self.mission_play.setObjectName("Primary")
        self.mission_play.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mission_play.clicked.connect(lambda: self.mission_gid and self.ctl.play(self.mission_gid, self))
        ml.addWidget(self.mission_play)
        self.mission_gid = None
        self.mission.hide()
        self.v.addWidget(self.mission)
        self._build_picker(palette_fn)
        self.free_title = None

        self.rows = {}
        for key, title, sort, status in (("recent", "recently_played", "last", ""),
                                         ("most", "most_played", "playtime", ""),
                                         ("added", "recently_added", "added", ""),
                                         ("installed", "installed_games", "name", "installed")):
            wrap = QWidget()
            wl = QVBoxLayout(wrap)
            wl.setContentsMargins(0, 0, 0, 0)
            wl.setSpacing(8)
            head = section_head(tr(title))
            head.addStretch(1)
            more = QPushButton(tr("see_all"))
            more.setObjectName("Ghost")
            more.setCursor(Qt.CursorShape.PointingHandCursor)
            more.clicked.connect(lambda _=False, s=sort, st=status: self.see_all.emit(s, st))
            head.addWidget(more)
            wl.addLayout(head)
            grid = GameGrid(palette_fn, card_w=150, row=True)
            grid.open_game.connect(self.open_game)
            grid.play_game.connect(lambda gid: self.ctl.play(gid, self))
            grid.context_game.connect(self._ctx)
            wl.addWidget(grid)
            empty = QLabel()
            empty.setObjectName("Muted")
            wl.addWidget(empty)
            self.rows[key] = (wrap, grid, empty)
            self.v.addWidget(wrap)
        self._build_companions()
        self.v.addStretch(1)
        ctl.library_changed.connect(self.refresh)
        ctl.covers_changed.connect(lambda _gid: self.refresh_hero())
        ctl.running_changed.connect(self._running)
        self.refresh()

    # ------------------------------------------------------------ same developer
    def _build_companions(self):
        from PySide6.QtWidgets import QFrame
        from core.companions import COMPANIONS
        self.companion_rows = []
        for c in COMPANIONS:
            card = QFrame()
            card.setObjectName("Card")
            h = QHBoxLayout(card)
            h.setContentsMargins(20, 16, 20, 16)
            h.setSpacing(16)
            icon = QLabel()
            icon.setFixedSize(48, 48)
            h.addWidget(icon)
            text = QVBoxLayout()
            name = QLabel(f"{c.name}   ·   <span style='font-size:12px;opacity:.7'>{tr('same_dev')}</span>")
            name.setObjectName("H2")
            desc = QLabel(c.desc_ar if language() == "ar" else c.desc_en)
            desc.setObjectName("Muted")
            desc.setWordWrap(True)
            status = QLabel()
            status.setObjectName("Small")
            text.addWidget(name)
            text.addWidget(desc)
            text.addWidget(status)
            h.addLayout(text, 1)
            btn = QPushButton()
            btn.setObjectName("Primary")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, cc=c: (self.ctl.open_companion(cc), self.refresh_companions()))
            h.addWidget(btn)
            self.v.addWidget(card)
            self.companion_rows.append((c, icon, status, btn))
        self.refresh_companions()

    def refresh_companions(self):
        from PySide6.QtCore import QFileInfo, QSize
        from PySide6.QtWidgets import QFileIconProvider
        for c, icon, status, btn in self.companion_rows:
            path = self.ctl.companion_path(c)
            status.setText(tr("companion_installed") if path else tr("companion_not_installed"))
            btn.setText("▶  " + tr("companion_open") if path else "⬇  " + tr("companion_get"))
            if path:
                icon.setPixmap(QFileIconProvider().icon(QFileInfo(path)).pixmap(QSize(48, 48)))
            else:
                icon.setText("TM")
                icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
                icon.setStyleSheet("background:#2a2f3a;border-radius:12px;font-weight:800;")

    def showEvent(self, e):
        super().showEvent(e)
        self._greet()
        self.refresh_mini()
        self.refresh_picker()
        self.live.start()
        if hasattr(self, "companion_rows"):
            self.refresh_companions()     # picks up an install done while TURBEX was open

    # ------------------------------------------------------------ what should I play now?
    def _build_picker(self, palette_fn):
        from PySide6.QtWidgets import QButtonGroup
        from core import suggest
        self.pick_seed = 0
        st = getattr(self.ctl, "settings", None)
        self.pick_time = (st.get("pick_time") if st else None) or "mid"
        self.pick_mood = (st.get("pick_mood") if st else None) or "any"
        if self.pick_time not in suggest.TIMES:
            self.pick_time = "mid"
        if self.pick_mood not in suggest.MOODS:
            self.pick_mood = "any"
        card = QFrame()
        card.setObjectName("Picker")
        v = QVBoxLayout(card)
        v.setContentsMargins(22, 18, 22, 18)
        v.setSpacing(12)
        head = QHBoxLayout()
        t = QLabel("🌙  " + tr("pk_title"))
        t.setObjectName("PickerTitle")
        head.addWidget(t)
        head.addStretch(1)
        again = QPushButton("🎲  " + tr("pk_again"))
        again.setObjectName("Glass")
        again.setCursor(Qt.CursorShape.PointingHandCursor)
        again.clicked.connect(self._pick_again)
        head.addWidget(again)
        v.addLayout(head)
        sub = QLabel(tr("pk_sub"))
        sub.setObjectName("PickerSub")
        sub.setWordWrap(True)
        v.addWidget(sub)

        def chips(label, items, cur, fn):
            row = QHBoxLayout()
            row.setSpacing(8)
            lab = QLabel(label)
            lab.setObjectName("PickerLabel")
            lab.setMinimumWidth(90)
            row.addWidget(lab)
            grp = QButtonGroup(card)
            for key, text in items:
                b = QPushButton(text)
                b.setObjectName("PickChip")
                b.setCheckable(True)
                b.setChecked(key == cur)
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.clicked.connect(lambda _=False, k=key: fn(k))
                grp.addButton(b)
                row.addWidget(b)
            row.addStretch(1)
            v.addLayout(row)
            return grp

        self._pk_groups = (
            chips(tr("pk_time"), [("short", "⚡  " + tr("pk_short")), ("mid", "⏱  " + tr("pk_mid")),
                                  ("long", "🌙  " + tr("pk_long"))], self.pick_time, self._set_pick_time),
            chips(tr("pk_mood"), [("continue", "🔥  " + tr("pk_continue")), ("new", "🆕  " + tr("pk_new")),
                                  ("comfort", "😌  " + tr("pk_comfort")), ("any", "🎲  " + tr("pk_any"))],
                  self.pick_mood, self._set_pick_mood))
        self.pick_row = QHBoxLayout()
        self.pick_row.setSpacing(12)
        v.addLayout(self.pick_row)
        self.pick_empty = QLabel(tr("pk_empty"))
        self.pick_empty.setObjectName("PickerSub")
        self.pick_empty.setWordWrap(True)
        v.addWidget(self.pick_empty)
        self.pick_palette = palette_fn
        self.v.addWidget(card)

    def _set_pick_time(self, k):
        self.pick_time = k
        st = getattr(self.ctl, "settings", None)
        if st is not None:
            st.set("pick_time", k)
        self.refresh_picker()

    def _set_pick_mood(self, k):
        self.pick_mood = k
        st = getattr(self.ctl, "settings", None)
        if st is not None:
            st.set("pick_mood", k)
        self.refresh_picker()

    def _pick_again(self):
        self.pick_seed += 1
        self.refresh_picker()

    def refresh_picker(self):
        if not hasattr(self, "pick_row"):
            return
        from core import journey, suggest
        from ui.pages.details import CoverView
        st = getattr(self.ctl, "settings", None)
        try:
            sess = self.ctl.db.sessions(since=int(datetime.datetime.now().timestamp()) - 180 * 86400)
        except Exception:
            sess = []
        picks = suggest.suggest(list(self.ctl.games), sess, fun.ratings(st), journey.load(st), self.pick_time,
                                self.pick_mood, seed=self.pick_seed)
        while self.pick_row.count():
            it = self.pick_row.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        self.pick_empty.setVisible(not picks)
        for i, p in enumerate(picks):
            g = p["game"]
            box = QFrame()
            box.setObjectName("PickCard")
            box.setProperty("first", "true" if i == 0 else "false")
            h = QHBoxLayout(box)
            h.setContentsMargins(12, 12, 14, 12)
            h.setSpacing(12)
            cv = CoverView(self.pick_palette, 74)
            cv.set(g.cover_path, g.title)
            h.addWidget(cv, 0, Qt.AlignmentFlag.AlignTop)
            col = QVBoxLayout()
            col.setSpacing(4)
            if i == 0:
                best = QLabel("✨  " + tr("pk_best"))
                best.setObjectName("PickBest")
                col.addWidget(best)
            name = QLabel(g.title)
            name.setObjectName("PickName")
            name.setWordWrap(True)
            col.addWidget(name)
            for key, fmt in p["reasons"] or [("rs_try", {})]:
                r = QLabel("•  " + tr(key, **fmt))
                r.setObjectName("PickReason")
                r.setWordWrap(True)
                col.addWidget(r)
            col.addStretch(1)
            btns = QHBoxLayout()
            play = QPushButton("▶  " + tr("play"))
            play.setObjectName("Primary")
            play.clicked.connect(lambda _=False, gid=g.id: self.ctl.play(gid, self))
            info = QPushButton("ⓘ")
            info.setObjectName("Ghost")
            info.setFixedWidth(36)
            info.setToolTip(tr("pk_details"))
            info.clicked.connect(lambda _=False, gid=g.id: self.open_game.emit(gid))
            for b in (play, info):
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                btns.addWidget(b)
            btns.addStretch(1)
            col.addLayout(btns)
            h.addLayout(col, 1)
            self.pick_row.addWidget(box, 1)
        for _ in range(3 - len(picks)) if picks else ():
            self.pick_row.addStretch(1)

    def refresh_mini(self):
        from core import wishlist
        try:
            sess = self.ctl.db.sessions()
        except Exception:
            sess = []
        ms = fun.daily_mission(list(self.ctl.games), sess)
        mg = self.ctl.game(ms["game_id"]) if ms and hasattr(self.ctl, "game") else None
        self.mission.setVisible(mg is not None)
        if mg is not None:
            self.mission_gid = mg.id
            done = ms["done_s"] >= ms["goal_s"]
            self.mission_title.setText(("✅  " if done else "") + tr("mission_title", name=mg.title, m=ms["goal_s"] // 60))
            self.mission_bar.setRange(0, ms["goal_s"])
            self.mission_bar.setValue(ms["done_s"])
            self.mission_sub.setText(tr("mission_done") if done else tr("mission_left", m=(ms["goal_s"] - ms["done_s"] + 59) // 60))
            self.mission_play.setVisible(not done)
        mem = fun.on_this_day(sess)
        g = self.ctl.game(mem[1]) if mem and hasattr(self.ctl, "game") else None
        self.memory_gid = g.id if g else None
        self.memory.setVisible(g is not None)
        if g is not None:
            self.memory.setText("🕰  " + tr("memory_" + mem[0], name=g.title))
        ch = fun.challenges(sess)
        done = sum(1 for _, a, t in ch if a >= t)
        val, bar = self.mini["challenges"]
        val.setText(tr("mini_ch_val", done=done, n=len(ch)))
        bar.setRange(0, len(ch))
        bar.setValue(done)
        items = wishlist.load(self.ctl.settings)
        left = sum(1 for i in items if not i["done"])
        self.mini["wishlist"][0].setText(tr("mini_wish_val", n=left) if items else tr("mini_wish_empty"))
        if self.free_title is None:
            self.free_title = ""
            self.mini["free"][0].setText(tr("fg_loading"))
            from PySide6.QtCore import QThreadPool
            from core import media
            from ui.controller import Worker
            w = Worker(media.fetch_free_games, language())
            w.s.done.connect(self._free_loaded)
            w.s.failed.connect(lambda _m: self.mini["free"][0].setText(tr("mini_free_tap")))
            QThreadPool.globalInstance().start(w)

    def _free_loaded(self, games):
        now = [g["title"] for g in games if g["state"] == "now"]
        self.free_title = " · ".join(now)
        self.mini["free"][0].setText(self.free_title or tr("fg_none"))

    def hideEvent(self, e):
        super().hideEvent(e)
        self.live.stop()

    # ------------------------------------------------------------ greeting / live
    def _greet(self):
        now = datetime.datetime.now()
        part = "morning" if 5 <= now.hour < 12 else ("afternoon" if 12 <= now.hour < 17 else "evening")
        self.greet.setText(tr("greet_" + part))
        sub = tr("greet_sub", date=now.strftime("%Y-%m-%d"))
        db = getattr(self.ctl, "db", None)
        if db is not None:
            try:
                sess = db.sessions(since=int(now.timestamp()) - 400 * 86400)
            except Exception:
                sess = []
            days = fun.streak(sess)
            today = fun.today_seconds(sess)
            if days >= 2:
                sub += "   ·   🔥 " + tr("streak_days", n=days)
            if today:
                sub += "   ·   ⏱ " + tr("today_played", t=fmt_duration(today, language()))
            this_w, last_w = fun.week_compare(sess)
            if this_w and last_w:
                pct = round((this_w - last_w) * 100 / last_w)
                if pct:
                    sub += "   ·   " + (("📈 " + tr("week_up", p=pct)) if pct > 0 else ("📉 " + tr("week_down", p=-pct)))
        self.greet_sub.setText(sub)

    def _tick(self):
        try:
            import psutil
            cpu = psutil.cpu_percent(interval=None)
            ram = psutil.virtual_memory().percent
            disk = psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\" if os.name == "nt" else "/").percent
        except Exception:
            for c in self.chips.values():
                c.hide()
            return
        for key, val in (("cpu", cpu), ("ram", ram), ("disk", disk)):
            self.chips[key].set(val)

    def _ctx(self, gid, pos):
        from ui.game_menu import build_game_menu
        build_game_menu(self.ctl, gid, self, open_details=self.open_game.emit).exec(pos)

    def _running(self, gid, on):
        for _, grid, _ in self.rows.values():
            (grid.model_.running.add if on else grid.model_.running.discard)(gid)
            grid.viewport().update()
        self.refresh_hero()

    def refresh(self):
        games = self.ctl.games
        self._greet()
        self.refresh_picker()
        lang = language()
        self.t_total.set(str(len(games)))
        self.t_inst.set(str(sum(1 for g in games if g.installed)))
        tracked = sum(g.tracked_seconds for g in games)
        self.t_tracked.set(fmt_duration(tracked, lang) if tracked else "0")
        plat = sum(g.platform_playtime_min or 0 for g in games)
        self.t_plat.set(f"{plat // 60:,}" if plat else tr("not_available"))

        recent = sorted([g for g in games if g.last_played], key=lambda g: g.last_played, reverse=True)[:14]
        most = sorted([g for g in games if g.tracked_seconds or g.platform_playtime_min],
                      key=lambda g: (g.tracked_seconds, (g.platform_playtime_min or 0)), reverse=True)[:14]
        added = sorted(games, key=lambda g: g.added_at, reverse=True)[:14]
        inst = sorted([g for g in games if g.installed], key=lambda g: g.title.lower())[:20]
        for key, items in (("recent", recent), ("most", most), ("added", added), ("installed", inst)):
            wrap, grid, empty = self.rows[key]
            grid.set_games(items)
            grid.setVisible(bool(items))
            empty.setVisible(not items)
            empty.setText(tr("nothing_played") if key in ("recent", "most") else "")
            wrap.setVisible(bool(items) or (key in ("recent", "most") and bool(games)))
        self.refresh_hero()

    def refresh_hero(self):
        games = self.ctl.games
        recent = sorted([g for g in games if g.last_played and g.installed], key=lambda g: g.last_played, reverse=True)
        g = recent[0] if recent else None
        picked = next((x for x in games if x.id == self.random_pick), None) if self.random_pick else None
        if picked is not None:
            g = picked
        self.hero_random.setVisible(any(x.installed for x in games))
        if g is None and games:
            inst = sorted([x for x in games if x.installed], key=lambda x: x.added_at, reverse=True)
            g = inst[0] if inst else None
        self.hero_add.setVisible(not games)
        if not games:
            self.hero_game = None
            self.hero.set_image(None, "TURBEX")
            self.hero_kicker.setText(tr("tagline"))
            self.hero_title.setText(tr("empty_library_title"))
            self.hero_meta.setText(tr("empty_library_body"))
            self.hero_play.setText(tr("scan").upper())
            self.hero_play.setProperty("state", "")
            self.hero_details.hide()
            return
        self.hero_details.setVisible(g is not None)
        if g is None:
            self.hero_game = None
            self.hero.set_image(None, "TURBEX")
            self.hero_kicker.setText(tr("welcome"))
            self.hero_title.setText(tr("n_games", n=len(games)))
            self.hero_meta.setText("")
            self.hero_play.setText(tr("scan").upper())
            return
        self.hero_game = g.id
        self.hero.set_image(g.hero_path or g.cover_path, g.title)
        if picked is not None:
            self.hero_kicker.setText("🎲  " + tr("random_pick_kicker"))
        else:
            self.hero_kicker.setText(tr("continue_playing").upper() if g.last_played else tr("welcome"))
        self.hero_title.setText(g.title)
        plats = " · ".join(dict.fromkeys(catalog.display_name(s) for s in g.platforms))
        meta = plats
        if g.last_played:
            meta += "   •   " + tr("last_played_x", when=relative_time(g.last_played))
        if g.tracked_seconds:
            meta += "   •   " + fmt_duration(g.tracked_seconds, language())
        self.hero_meta.setText(meta)
        running = self.ctl.is_running(g.id)
        self.hero_play.setText("▶  " + (tr("running") if running else tr("play")))
        self.hero_play.setProperty("state", "running" if running else "")
        self.hero_play.style().unpolish(self.hero_play)
        self.hero_play.style().polish(self.hero_play)

    def random_game(self):
        """No idea what to play? Put a random installed game in the big banner."""
        g = fun.pick_random(self.ctl.games, exclude=self.hero_game)
        if g is None:
            return
        self.random_pick = g.id
        self.refresh_hero()

    def _hero_primary(self):
        if self.hero_game:
            self.ctl.play(self.hero_game, self)
        else:
            self.ctl.start_scan()
