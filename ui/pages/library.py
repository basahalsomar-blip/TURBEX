"""Universal Library: grid + filters + sort."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QSlider, QStackedLayout, QVBoxLayout, QWidget

from app.i18n import tr
from core.search import SearchIndex
from integrations import catalog
from ui.widgets.game_grid import GameGrid


class LibraryPage(QWidget):
    open_game = Signal(int)

    def __init__(self, ctl, palette_fn, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.query = ""
        v = QVBoxLayout(self)
        v.setContentsMargins(32, 8, 20, 0)
        v.setSpacing(14)
        bar = QHBoxLayout()
        bar.setSpacing(10)
        self.title = QLabel(tr("nav_library"))
        self.title.setObjectName("H1")
        bar.addWidget(self.title)
        self.count = QLabel()
        self.count.setObjectName("Muted")
        bar.addWidget(self.count)
        bar.addStretch(1)
        self.platform = QComboBox()
        self.status = QComboBox()
        for label, val in ((tr("all_status"), ""), (tr("installed"), "installed"), (tr("not_installed"), "missing"),
                           (tr("favorites"), "fav"), (tr("hidden_games"), "hidden"),
                           ("🎯  " + tr("jr_want"), "j_want"), ("🎮  " + tr("jr_playing"), "j_playing"),
                           ("✅  " + tr("jr_done_filter"), "j_done"), ("💤  " + tr("jr_dropped"), "j_dropped")):
            self.status.addItem(label, val)
        self.category = QComboBox()
        self.sort = QComboBox()
        for label, val in ((tr("sort_name"), "name"), (tr("sort_last"), "last"), (tr("sort_playtime"), "playtime"),
                           (tr("sort_added"), "added"), (tr("sort_rating"), "rating"), (tr("sort_forgotten"), "forgotten")):
            self.sort.addItem(label, val)
        self.size = QSlider(Qt.Orientation.Horizontal)
        self.size.setRange(120, 260)
        self.size.setFixedWidth(110)
        self.size.setValue(int(ctl.settings.get("card_size") or 180))
        self.size.setToolTip(tr("card_size"))
        for w in (self.platform, self.status, self.category, self.sort):
            w.setMinimumWidth(130)
            w.currentIndexChanged.connect(self.apply)
            bar.addWidget(w)
        bar.addWidget(self.size)
        rnd = QPushButton("🎲")
        rnd.setObjectName("IconBtn")
        rnd.setFixedSize(38, 38)
        rnd.setToolTip(tr("random_game_tip"))
        rnd.setCursor(Qt.CursorShape.PointingHandCursor)
        rnd.clicked.connect(self.random_game)
        bar.addWidget(rnd)
        v.addLayout(bar)

        self.stack = QStackedLayout()
        self.grid = GameGrid(palette_fn, card_w=self.size.value())
        self.grid.open_game.connect(self.open_game)
        self.grid.play_game.connect(lambda gid: ctl.play(gid, self))
        self.grid.context_game.connect(self._ctx)
        self.empty = QLabel(tr("no_results"))
        self.empty.setObjectName("Muted")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.stack.addWidget(self.grid)
        self.stack.addWidget(self.empty)
        v.addLayout(self.stack, 1)
        self.size.valueChanged.connect(self._resize_cards)
        self.size.sliderReleased.connect(lambda: ctl.settings.set("card_size", self.size.value()))
        ctl.library_changed.connect(self.refresh_filters)
        ctl.covers_changed.connect(self.grid.model_.refresh_game)
        ctl.running_changed.connect(self._running)
        self.refresh_filters()

    def random_game(self):
        """Open a random installed game (ones not played lately are more likely)."""
        from gamestats import fun
        g = fun.pick_random(self.ctl.games)
        if g is None:
            self.ctl.toast.emit(tr("random_none"), "info")
            return
        self.open_game.emit(g.id)

    def _running(self, gid, on):
        (self.grid.model_.running.add if on else self.grid.model_.running.discard)(gid)
        self.grid.model_.refresh_game(gid)

    def _resize_cards(self, w):
        self.grid.set_card_width(w)

    def _ctx(self, gid, pos):
        from ui.game_menu import build_game_menu
        build_game_menu(self.ctl, gid, self, open_details=self.open_game.emit).exec(pos)

    def refresh_filters(self):
        def refill(combo, items):
            cur = combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            for label, val in items:
                combo.addItem(label, val)
            i = combo.findData(cur)
            combo.setCurrentIndex(max(0, i))
            combo.blockSignals(False)
        plats = sorted({s.source for g in self.ctl.games for s in g.sources}, key=catalog.source_priority)
        refill(self.platform, [(tr("all_platforms"), "")] + [(catalog.display_name(p), p) for p in plats])
        cats = self.ctl.db.list_categories()
        refill(self.category, [(tr("all_categories"), "")] +
               [(("📁 " if c["kind"] == "collection" else "") + c["name"], c["name"]) for c in cats])
        self.apply()

    def set_query(self, text: str):
        self.query = text
        self.apply()

    def set_category(self, name: str):
        i = self.category.findData(name)
        self.category.setCurrentIndex(max(0, i))
        self.status.setCurrentIndex(0)

    def set_view(self, sort: str = "", status: str = ""):
        if sort:
            self.sort.setCurrentIndex(max(0, self.sort.findData(sort)))
        self.status.setCurrentIndex(max(0, self.status.findData(status)))
        self.category.setCurrentIndex(0)

    def show_favorites(self):
        self.category.setCurrentIndex(0)
        self.status.setCurrentIndex(self.status.findData("fav"))

    def apply(self):
        status = self.status.currentData()
        if status == "hidden":
            pool = [g for g in self.ctl.db.list_games(include_hidden=True) if g.hidden]
            games = SearchIndex(pool).search(self.query) if self.query else pool
        else:
            games = self.ctl.index.search(self.query) if self.query else list(self.ctl.games)
        plat = self.platform.currentData()
        cat = self.category.currentData()
        if plat:
            games = [g for g in games if plat in g.platforms]
        if status == "installed":
            games = [g for g in games if g.installed]
        elif status == "missing":
            games = [g for g in games if not g.installed]
        elif status == "fav":
            games = [g for g in games if g.favorite]
        elif status and status.startswith("j_"):
            from core import journey
            games = journey.filter_games(self.ctl.settings, games, status[2:])
        if cat:
            games = [g for g in games if cat in g.categories]
        sort = self.sort.currentData()
        if sort == "name" and not self.query:
            games.sort(key=lambda g: g.title.lower())
        elif sort == "last":
            games.sort(key=lambda g: g.last_played or 0, reverse=True)
        elif sort == "playtime":
            games.sort(key=lambda g: (g.tracked_seconds, g.platform_playtime_min or 0), reverse=True)
        elif sort == "added":
            games.sort(key=lambda g: g.added_at, reverse=True)
        elif sort == "rating":
            from gamestats import fun
            r = fun.ratings(self.ctl.settings)
            games.sort(key=lambda g: (r.get(g.id, 0), g.tracked_seconds), reverse=True)
        elif sort == "forgotten":
            from gamestats import fun
            games = fun.forgotten(games)
        self.grid.set_games(games)
        self.count.setText(tr("n_games", n=len(games)))
        self.stack.setCurrentIndex(0 if games else 1)
