"""Home dashboard."""
from __future__ import annotations

import datetime
import os

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from app.i18n import language, relative_time, tr
from gamestats.stats import fmt_duration
from integrations import catalog
from ui.widgets.common import HeroBanner, StatTile, h_label, platform_badge
from ui.widgets.game_grid import GameGrid


TOOLS = (("performance", "⚡", "#f59e0b", "#ef4444"), ("protection", "🛡", "#22c55e", "#0ea5e9"),
         ("specs", "🖥", "#6366f1", "#a855f7"), ("programs", "▤", "#0ea5e9", "#6366f1"), ("gamers", "🎮", "#8b5cf6", "#ec4899"),
         ("update", "⬆", "#ec4899", "#f97316"))


class ToolCard(QPushButton):
    """Clickable quick-tool card: gradient icon, title, one-line description."""

    def __init__(self, key, icon, c1, c2):
        super().__init__()
        self.setObjectName("ToolCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(118)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 14, 16, 14)
        v.setSpacing(6)
        ic = QLabel(icon)
        ic.setFixedSize(42, 42)
        ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ic.setStyleSheet(f"background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {c1}, stop:1 {c2});"
                         "border-radius: 12px; font-size: 16pt; color: white;")
        t = QLabel(tr("home_tool_" + key))
        t.setObjectName("ToolTitle")
        d = QLabel(tr("home_tool_" + key + "_d"))
        d.setObjectName("Small")
        d.setWordWrap(True)
        for w in (ic, t, d):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            v.addWidget(w)
        v.addStretch(1)


class HomePage(QScrollArea):
    open_game = Signal(int)
    see_all = Signal(str, str)   # sort key, status filter
    go = Signal(str)             # open a tool page: performance / protection / specs / programs / update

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
        self.chips = {}
        for key in ("cpu", "ram", "disk"):
            c = QLabel()
            c.setObjectName("LiveChip")
            c.setAlignment(Qt.AlignmentFlag.AlignCenter)
            gh.addWidget(c)
            self.chips[key] = c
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
        br.addWidget(self.hero_play)
        br.addWidget(self.hero_details)
        br.addWidget(self.hero_add)
        br.addStretch(1)
        hl.addLayout(br)
        self.v.addWidget(self.hero)
        self.hero_game = None

        # stats
        tiles = QHBoxLayout()
        tiles.setSpacing(14)
        self.t_total = StatTile(tr("stat_total"))
        self.t_inst = StatTile(tr("stat_installed"))
        self.t_tracked = StatTile(tr("stat_tracked"))
        self.t_plat = StatTile(tr("stat_platform"))
        for t in (self.t_total, self.t_inst, self.t_tracked, self.t_plat):
            tiles.addWidget(t)
        self.v.addLayout(tiles)

        # quick tools
        tw = QVBoxLayout()
        tw.setSpacing(10)
        tw.addWidget(h_label(tr("home_tools")))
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

        self.rows = {}
        for key, title, sort, status in (("recent", "recently_played", "last", ""),
                                         ("most", "most_played", "playtime", ""),
                                         ("added", "recently_added", "added", ""),
                                         ("installed", "installed_games", "name", "installed")):
            wrap = QWidget()
            wl = QVBoxLayout(wrap)
            wl.setContentsMargins(0, 0, 0, 0)
            wl.setSpacing(8)
            head = QHBoxLayout()
            head.addWidget(h_label(tr(title)))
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
        self.live.start()
        if hasattr(self, "companion_rows"):
            self.refresh_companions()     # picks up an install done while TURBEX was open

    def hideEvent(self, e):
        super().hideEvent(e)
        self.live.stop()

    # ------------------------------------------------------------ greeting / live
    def _greet(self):
        now = datetime.datetime.now()
        part = "morning" if 5 <= now.hour < 12 else ("afternoon" if 12 <= now.hour < 17 else "evening")
        self.greet.setText(tr("greet_" + part))
        self.greet_sub.setText(tr("greet_sub", date=now.strftime("%Y-%m-%d")))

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
            c = self.chips[key]
            state = "bad" if val >= 90 else ("warn" if val >= 70 else "ok")
            c.setText(f"{tr('chip_' + key)}\n{val:.0f}%")
            if c.property("state") != state:
                c.setProperty("state", state)
                c.style().unpolish(c)
                c.style().polish(c)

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

    def _hero_primary(self):
        if self.hero_game:
            self.ctl.play(self.hero_game, self)
        else:
            self.ctl.start_scan()
