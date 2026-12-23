"""Main window: sidebar navigation, top bar (search / scan / add), page stack, tray."""
from __future__ import annotations

import os
import sys

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QAction, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFrame, QHBoxLayout, QLabel, QLineEdit, QMainWindow,
                               QMenu, QProgressBar, QPushButton, QScrollArea, QStackedWidget, QSystemTrayIcon,
                               QVBoxLayout, QWidget)

from app import paths
from app.i18n import is_rtl, tr
from themes.theme import make_palette
from ui.command_palette import CommandPalette
from ui.dialogs.dialogs import AddGameDialog
from ui.pages.details import DetailsPage
from ui.pages.extras import (BreakTimerPage, ChallengesPage, FreeGamesPage, ScreenshotsPage, WheelPage,
                              WishlistPage)
from ui.pages.build import BuildPage
from ui.pages.chat import ChatPage
from ui.pages.gamers import GamersPage
from ui.pages.home import HomePage
from ui.pages.library import LibraryPage
from ui.pages.people import LockOverlay, PeoplePage
from ui.pages.performance import PerformancePage
from ui.pages.programs import ProgramsPage
from ui.pages.protection import ProtectionPage
from ui.pages.settings_page import SettingsPage
from ui.pages.specs import SpecsPage
from ui.pages.stats import StatsPage
from ui.pages.update_page import UpdatePage
from ui.widgets.common import ToastHost, fade_in
from ui.chat_net import my_identity
from ui.moderation_net import ModerationManager

WM_NCRBUTTONDOWN, WM_NCRBUTTONUP, HTCLOSE = 0x00A4, 0x00A5, 20


def dark_titlebar(win, dark=True):
    if sys.platform != "win32":
        return
    try:
        import ctypes
        hwnd = int(win.winId())
        val = ctypes.c_int(1 if dark else 0)
        for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (Win10 2004+/Win11), older Win10 builds
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val), ctypes.sizeof(val)) == 0:
                break
    except Exception:
        pass


class MainWindow(QMainWindow):
    rebuild_requested = Signal()

    def __init__(self, ctl, app_icon: QIcon):
        super().__init__()
        self.ctl = ctl
        self.app_icon = app_icon
        self.really_quit = False
        self.setWindowTitle("TURBEX")
        self.setWindowIcon(app_icon)
        self.setMinimumSize(980, 640)
        self.resize(1440, 900)
        self.palette_ = make_palette(ctl.settings.get("theme"), ctl.settings.get("accent"))
        pal_fn = lambda: self.palette_
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)

        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)

        # ---------------------------------------------------------------- sidebar
        side = QFrame()
        side.setObjectName("Sidebar")
        side.setProperty("rtl", "true" if is_rtl() else "false")
        side.setFixedWidth(236)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(14, 22, 14, 16)
        sv.setSpacing(4)
        brand = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(app_icon.pixmap(38, 38))
        brand.addWidget(logo)
        bt = QVBoxLayout()
        bt.setSpacing(0)
        name = QLabel("TURBEX")
        name.setObjectName("Brand")
        tag = QLabel(tr("tagline"))
        tag.setObjectName("Tagline")
        bt.addWidget(name)
        bt.addWidget(tag)
        brand.addLayout(bt)
        brand.addStretch(1)
        sv.addLayout(brand)
        sv.addSpacing(14)
        self.nav = QButtonGroup(self)
        self.nav_buttons = {}
        self.nav_counts = {}
        # button id == page index in the stack (see the page list below)
        NAV = {"nav_home": (0, "🏠"), "nav_library": (1, "📚"), "nav_stats": (2, "📊"), "nav_chat": (3, "💬"),
               "nav_protect": (4, "🛡"), "nav_specs": (5, "🖥"), "nav_programs": (6, "📦"), "nav_gamers": (7, "🎮"), "nav_build": (8, "🧩"), "nav_people": (13, "👥"), "nav_wheel": (14, "🎡"), "nav_wish": (15, "📝"), "nav_challenges": (16, "🎯"), "nav_break": (17, "⏰"), "nav_shots": (18, "📸"), "nav_free": (19, "🎁"),
               "nav_update": (9, "⬆")}
        self.PAGE = {"chat": 3, "protection": 4, "specs": 5, "programs": 6, "gamers": 7, "build": 8, "update": 9,
                     "settings": 10,
                     "performance": 11,     # hidden page: right-click the window's close (X) button
                     "people": 13, "wheel": 14, "wishlist": 15, "challenges": 16, "break": 17, "screenshots": 18, "free": 19}          # owner / honor only (Ctrl+Shift+O opens it for the owner's first sign-in)

        def nav_button(key):
            idx, icon = NAV[key]
            b = QPushButton(f"{icon}   {tr(key)}")
            b.setObjectName("Nav")
            b.setProperty("rtl", "true" if is_rtl() else "false")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            self.nav.addButton(b, idx)
            self.nav_buttons[key] = b
            # the count badge sits on the far side from the text (text is drawn on the left in both directions)
            bl = QHBoxLayout(b)
            bl.setContentsMargins(10, 0, 10, 0)
            cnt = QLabel()
            cnt.setObjectName("NavCount")
            cnt.setFixedHeight(20)
            cnt.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cnt.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            cnt.hide()
            if is_rtl():
                bl.addWidget(cnt, 0, Qt.AlignmentFlag.AlignVCenter)
                bl.addStretch(1)
            else:
                bl.addStretch(1)
                bl.addWidget(cnt, 0, Qt.AlignmentFlag.AlignVCenter)
            self.nav_counts[key] = cnt
            return b

        # nav + groups scroll together, so the groups are never squeezed out
        self.side_scroll = QScrollArea()
        self.side_scroll.setObjectName("SideScroll")
        self.side_scroll.setWidgetResizable(True)
        self.side_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.side_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        navw = QWidget()
        navw.setObjectName("SideScrollBody")
        nv = QVBoxLayout(navw)
        nv.setContentsMargins(0, 0, 0, 0)
        nv.setSpacing(4)
        for section, keys in (("nav_sec_play", ("nav_home", "nav_library", "nav_stats", "nav_wheel", "nav_wish", "nav_challenges", "nav_break", "nav_shots", "nav_free", "nav_chat")),
                              ("nav_sec_tools", ("nav_protect", "nav_specs", "nav_programs", "nav_gamers", "nav_build", "nav_people"))):
            lab = QLabel(tr(section))
            lab.setObjectName("SectionLabel")
            nv.addWidget(lab)
            for key in keys:
                nv.addWidget(nav_button(key))
            nv.addSpacing(6)
        self.nav.idClicked.connect(self._nav)
        lab = QLabel(tr("collections"))
        lab.setObjectName("SectionLabel")
        nv.addWidget(lab)
        cw = QWidget()
        self.coll_box = QVBoxLayout(cw)
        self.coll_box.setContentsMargins(0, 0, 0, 0)
        self.coll_box.setSpacing(1)
        nv.addWidget(cw)
        nv.addStretch(1)
        self.side_scroll.setWidget(navw)
        sv.addWidget(self.side_scroll, 1)
        self.scan_label = QLabel()
        self.scan_label.setObjectName("Small")
        self.scan_bar = QProgressBar()
        self.scan_bar.setFixedHeight(5)
        self.scan_label.hide()
        self.scan_bar.hide()
        sv.addWidget(self.scan_label)
        sv.addWidget(self.scan_bar)
        sep = QFrame()
        sep.setObjectName("SideSep")
        sep.setFixedHeight(1)
        sv.addSpacing(6)
        sv.addWidget(sep)
        sv.addSpacing(6)
        # player card: avatar, name, level from play time, XP bar, streak (click = Stats)
        self.player = QPushButton()
        self.player.setObjectName("PlayerCard")
        self.player.setCursor(Qt.CursorShape.PointingHandCursor)
        self.player.setToolTip(tr("player_tip"))
        self.player.clicked.connect(lambda: self._nav(2, set_button=True))
        self.player.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.player.customContextMenuRequested.connect(lambda _pos: self.stats.open_card())
        pl = QHBoxLayout(self.player)
        pl.setContentsMargins(10, 8, 10, 8)
        pl.setSpacing(10)
        self.player_avatar = QLabel()
        self.player_avatar.setFixedSize(36, 36)
        pl.addWidget(self.player_avatar)
        pv = QVBoxLayout()
        pv.setSpacing(3)
        self.player_name = QLabel()
        self.player_name.setObjectName("PlayerName")
        self.player_info = QLabel()
        self.player_info.setObjectName("PlayerInfo")
        self.player_xp = QProgressBar()
        self.player_xp.setObjectName("PlayerXP")
        self.player_xp.setFixedHeight(5)
        self.player_xp.setTextVisible(False)
        self.player_xp.setRange(0, 100)
        for w in (self.player_name, self.player_info, self.player_xp):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            pv.addWidget(w)
        self.player_avatar.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        pl.addLayout(pv, 1)
        sv.addWidget(self.player)
        sv.addSpacing(4)
        self.update_nav = nav_button("nav_update")
        sv.addWidget(self.update_nav)
        h.addWidget(side)

        # ---------------------------------------------------------------- content
        content = QWidget()
        cv = QVBoxLayout(content)
        cv.setContentsMargins(0, 18, 0, 0)
        cv.setSpacing(10)
        top = QHBoxLayout()
        top.setContentsMargins(32, 0, 32, 0)
        top.setSpacing(10)
        self.search = QLineEdit()
        self.search.setObjectName("Search")
        self.search.setPlaceholderText(tr("search_placeholder"))
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(560)
        self.search.textChanged.connect(self._search_changed)
        top.addWidget(self.search, 1)
        top.addStretch(0)
        self.scan_btn = QPushButton("⟳  " + tr("scan"))
        self.scan_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.scan_btn.clicked.connect(lambda: ctl.start_scan())
        add = QPushButton("+  " + tr("add_game"))
        add.setObjectName("Primary")
        add.setCursor(Qt.CursorShape.PointingHandCursor)
        add.clicked.connect(self.add_game)
        top.addWidget(self.scan_btn)
        top.addWidget(add)
        # language, theme, library folders… live behind this small gear (no sidebar entry)
        gear = QPushButton("⚙")
        gear.setObjectName("IconBtn")
        gear.setFixedSize(38, 38)
        gear.setToolTip(tr("nav_settings"))
        gear.setCursor(Qt.CursorShape.PointingHandCursor)
        gear.clicked.connect(lambda: self.go("settings"))
        top.addWidget(gear)
        cv.addLayout(top)

        # app-wide moderation lives on the controller, so it survives a window rebuild (language change)
        self.mod = getattr(ctl, "moderation", None)
        if self.mod is None:
            self.mod = ctl.moderation = ModerationManager(ctl, my_identity(ctl.settings), ctl)
            import os
            if "PYTEST_CURRENT_TEST" not in os.environ:
                self.mod.start()
        self.stack = QStackedWidget()
        self.home = HomePage(ctl, pal_fn)
        self.library = LibraryPage(ctl, pal_fn)
        self.stats = StatsPage(ctl, pal_fn)
        self.chat = ChatPage(ctl)
        self.protection = ProtectionPage(ctl)
        self.specs = SpecsPage(ctl)
        self.programs = ProgramsPage(ctl)
        self.gamers = GamersPage(ctl)
        self.build = BuildPage(ctl)
        self.update_page = UpdatePage(ctl)
        self.settings_page = SettingsPage(ctl)
        self.performance = PerformancePage(ctl)
        self.details = DetailsPage(ctl, pal_fn)
        self.people = PeoplePage(ctl, self.mod)
        self.wheel = WheelPage(ctl, pal_fn)
        self.wish = WishlistPage(ctl)
        self.challenges = ChallengesPage(ctl)
        self.break_timer = BreakTimerPage(ctl, pal_fn)
        self.shots = ScreenshotsPage(ctl)
        self.free = FreeGamesPage(ctl)
        # order == nav button ids / self.PAGE
        for p in (self.home, self.library, self.stats, self.chat, self.protection, self.specs, self.programs,
                  self.gamers, self.build, self.update_page, self.settings_page, self.performance, self.details,
                  self.people, self.wheel, self.wish, self.challenges, self.break_timer, self.shots, self.free):
            self.stack.addWidget(p)
        # owner announcement bar (hidden until there is one)
        self.news_bar = QFrame()
        self.news_bar.setObjectName("NewsBar")
        nb = QHBoxLayout(self.news_bar)
        nb.setContentsMargins(16, 10, 10, 10)
        self.news_text = QLabel()
        self.news_text.setObjectName("NewsText")
        self.news_text.setWordWrap(True)
        self.news_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        nb.addWidget(self.news_text, 1)
        close_news = QPushButton("✕")
        close_news.setObjectName("IconBtn")
        close_news.setFixedSize(30, 30)
        close_news.setCursor(Qt.CursorShape.PointingHandCursor)
        close_news.clicked.connect(self._dismiss_news)
        nb.addWidget(close_news)
        self.news_bar.hide()
        self.news_id = 0
        news_wrap = QHBoxLayout()
        news_wrap.setContentsMargins(32, 0, 32, 0)
        news_wrap.addWidget(self.news_bar)
        cv.addLayout(news_wrap)
        cv.addWidget(self.stack, 1)
        h.addWidget(content, 1)

        self.home.open_game.connect(self.open_details)
        self.home.see_all.connect(self._see_all)
        self.home.hero_add.clicked.connect(self.add_game)
        self.home.go.connect(self.go)
        ctl.update_found.connect(lambda _rel, _m: self.update_nav.setText(f"⬆   {tr('nav_update')}   ●"))
        self.library.open_game.connect(self.open_details)
        self.stats.open_game.connect(self.open_details)
        self.wheel.open_game.connect(self.open_details)
        self.wish.changed.connect(self.refresh_sidebar)
        self.details.back.connect(self.go_back)
        self.settings_page.appearance_changed.connect(self.apply_theme)
        self.settings_page.language_changed.connect(self.rebuild_requested)
        self.prev_index = 0

        self.palette_popup = CommandPalette(ctl, root)
        self.palette_popup.open_game.connect(self.open_details)
        self.palette_popup.play_game.connect(lambda gid: ctl.play(gid, self))
        self.toasts = ToastHost(root)
        self.lock = LockOverlay(root)
        self.mod.lock.connect(self._on_lock)
        self.mod.news.connect(self._show_news)
        self.mod.inbox.connect(self._show_inbox)
        self._inbox_boxes = []
        self.mod.changed.connect(self._people_visible)
        self._people_visible()
        if self.mod.state[0] != "ok":
            QTimer.singleShot(0, lambda: self._on_lock(*self.mod.state))
        QShortcut(QKeySequence("Ctrl+Shift+O"), self, lambda: self.go("people"))

        ctl.toast.connect(self.toast)
        ctl.scan_state.connect(self._scan_state)
        ctl.scan_progress.connect(self._scan_progress)
        ctl.library_changed.connect(self.refresh_collections)
        ctl.window_action.connect(self._window_action)
        ctl.running_changed.connect(lambda *_: self._update_tray_menu())
        ctl.running_changed.connect(self._journey_launch)
        ctl.session_finished.connect(self._ask_diary)
        ctl.update_found.connect(self._update_found)
        self._update_dlg = None

        QShortcut(QKeySequence("Ctrl+K"), self, self.palette_popup.open)
        QShortcut(QKeySequence("Ctrl+F"), self, lambda: (self.search.setFocus(), self.search.selectAll()))
        QShortcut(QKeySequence("F5"), self, lambda: ctl.start_scan())
        QShortcut(QKeySequence("Ctrl+N"), self, self.add_game)
        QShortcut(QKeySequence("Alt+Left"), self, self.go_back)
        QShortcut(QKeySequence("Escape"), self, self._escape)
        for i in range(9):
            QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self, lambda i=i: self._nav(i, set_button=True))

        self._setup_tray()
        self.apply_theme()
        self.refresh_collections()
        self.nav_buttons["nav_home"].setChecked(True)
        self.refresh_sidebar()
        ctl.library_changed.connect(self.refresh_sidebar)
        self._side_timer = QTimer(self)
        self._side_timer.timeout.connect(self.refresh_sidebar)
        self._side_timer.start(60_000)
        self._free_new: list = []
        if "PYTEST_CURRENT_TEST" not in os.environ:
            QTimer.singleShot(20_000, self._check_free_games)
            self._free_timer = QTimer(self)
            self._free_timer.timeout.connect(self._check_free_games)
            self._free_timer.start(6 * 3600 * 1000)

    # ------------------------------------------------------------------ new free games
    def _check_free_games(self):
        from PySide6.QtCore import QThreadPool
        from app.i18n import language
        from core import media
        from ui.controller import Worker
        w = Worker(media.fetch_free_games, language())
        w.s.done.connect(self._free_checked)
        QThreadPool.globalInstance().start(w)

    def _seen_free(self) -> list:
        import json
        try:
            v = json.loads(self.ctl.settings.get("free_seen") or "[]")
        except (TypeError, ValueError):
            v = []
        return v if isinstance(v, list) else []

    def _free_checked(self, games):
        from core import media
        self._free_new = media.new_free_titles(games, self._seen_free())
        if self._free_new and self.stack.currentIndex() != self.PAGE["free"]:
            self.ctl.toast.emit("🎁  " + tr("fg_new_toast", name=" · ".join(self._free_new)), "success")
            if self.tray and not self.isVisible():
                self.tray.showMessage("TURBEX", tr("fg_new_toast", name=" · ".join(self._free_new)))
        elif self._free_new:
            self._mark_free_seen()
        self._set_count("nav_free", len(self._free_new), hot=True)

    def _mark_free_seen(self):
        import json
        if not self._free_new:
            return
        seen = (self._seen_free() + self._free_new)[-60:]
        self.ctl.settings.set("free_seen", json.dumps(seen, ensure_ascii=False))
        self._free_new = []
        self._set_count("nav_free", 0)

    # ------------------------------------------------------------------ sidebar extras
    def refresh_sidebar(self):
        """Counters next to the nav buttons and the player card (level from all play time, streak)."""
        from gamestats import fun
        games = list(getattr(self.ctl, "games", []) or [])
        self._set_count("nav_library", len(games))
        try:
            ups = len(getattr(self.programs, "upgrades", []) or [])
        except Exception:
            ups = 0
        self._set_count("nav_programs", ups, hot=True)
        try:
            from core import wishlist
            self._set_count("nav_wish", sum(1 for i in wishlist.load(self.ctl.settings) if not i["done"]))
        except Exception:
            pass
        try:
            sess = self.ctl.db.sessions()
        except Exception:
            sess = []
        ch = fun.challenges(sess)
        self._set_count("nav_challenges", f"{sum(1 for _, a, t in ch if a >= t)}/{len(ch)}")
        total = sum(int(s.get("duration_s") or 0) for s in sess)
        lvl, prog = fun.player_level(total)
        streak = fun.streak(sess) if sess else 0
        name = (self.ctl.settings.get("chat_name") or "").strip() or tr("player_default")
        self.player_name.setText(name)
        info = tr("player_level", n=lvl)
        if streak:
            info += f"  ·  🔥 {streak}"
        self.player_info.setText(info)
        self.player_xp.setValue(int(prog * 100))
        self.player.setToolTip(tr("player_tip_n", n=lvl + 1, p=int(prog * 100)))
        try:
            from PySide6.QtGui import QPixmap
            from ui.pages.chat import avatar_color, avatar_image
            from ui.chat_net import my_identity
            img = avatar_image(name, avatar_color(my_identity(self.ctl.settings)), 72)
            pm = QPixmap.fromImage(img)
            pm.setDevicePixelRatio(2)
            self.player_avatar.setPixmap(pm)
        except Exception:
            self.player_avatar.setText("🎮")

    def _set_count(self, key, n, hot=False):
        lab = self.nav_counts.get(key)
        if lab is None:
            return
        lab.setText(str(n))
        lab.setProperty("hot", "true" if hot else "false")
        lab.style().unpolish(lab)
        lab.style().polish(lab)
        lab.setVisible(bool(n))

    # ------------------------------------------------------------------ theme
    def apply_theme(self):
        self.palette_ = make_palette(self.ctl.settings.get("theme"), self.ctl.settings.get("accent"))
        from themes.theme import stylesheet
        QApplication.instance().setStyleSheet(stylesheet(self.palette_))
        dark_titlebar(self, self.palette_.dark)
        for w in (self.home, self.library, self.details, self.stats):
            w.update()
            w.viewport().update() if hasattr(w, "viewport") else None
        self.library.grid.viewport().update()

    # ------------------------------------------------------------------ navigation
    def _nav(self, idx, set_button=False):
        if set_button:
            self.nav.button(idx).setChecked(True)
        self.stack.setCurrentIndex(idx)
        if idx == self.PAGE.get("free"):
            self._mark_free_seen()
        fade_in(self.stack.currentWidget())
        for b in self.coll_buttons():
            b.setChecked(False)
        if idx == 1 and not set_button:
            self.library.set_view(status="")

    def show_performance(self):
        if self.isMinimized():
            self.showNormal()
        self.go("performance")

    def nativeEvent(self, event_type, message):
        """Secret: a right-click on the title bar's close (X) button opens the hidden Performance page."""
        if sys.platform == "win32" and event_type == b"windows_generic_MSG":
            try:
                import ctypes.wintypes
                msg = ctypes.wintypes.MSG.from_address(int(message))
                if msg.message in (WM_NCRBUTTONDOWN, WM_NCRBUTTONUP) and msg.wParam == HTCLOSE:
                    if msg.message == WM_NCRBUTTONUP:
                        QTimer.singleShot(0, self.show_performance)
                    return True, 0          # swallow it: no system menu
            except Exception:
                pass
        return super().nativeEvent(event_type, message)

    def go(self, key):
        idx = self.PAGE[key]
        b = self.nav.button(idx)
        if b is not None:
            b.setChecked(True)
        else:                                   # settings: no sidebar button
            checked = self.nav.checkedButton()
            if checked is not None:
                self.nav.setExclusive(False)
                checked.setChecked(False)
                self.nav.setExclusive(True)
        self._nav(idx)

    def _ask_diary(self, gid, duration):
        """After a session of 10 min or more: “how was it?” in the screen corner."""
        if "PYTEST_CURRENT_TEST" in os.environ:
            return
        from ui.diary import ask
        self._diary_prompt = ask(self.ctl, gid, duration)
        if self._diary_prompt is not None:
            self._diary_prompt.saved.connect(lambda g: self.details.game_id == g and self.details.show_game(g))

    def _journey_launch(self, gid, on):
        """Starting a game you wanted to play moves it to Playing in your game journey."""
        if on:
            from core import journey
            if journey.on_launch(self.ctl.settings, gid) and self.details.game_id == gid:
                self.details._show_journey()

    def open_details(self, game_id):
        if self.stack.currentWidget() is not self.details:
            self.prev_index = self.stack.currentIndex()
        self.details.show_game(game_id)
        self.stack.setCurrentWidget(self.details)
        fade_in(self.details)

    def go_back(self):
        if self.stack.currentWidget() is self.details:
            self.stack.setCurrentIndex(self.prev_index)
            fade_in(self.stack.currentWidget())

    def _escape(self):
        if self.palette_popup.isVisible():
            self.palette_popup.hide()
        elif self.stack.currentWidget() is self.details:
            self.go_back()
        elif self.search.text():
            self.search.clear()

    def _see_all(self, sort, status):
        self.nav_buttons["nav_library"].setChecked(True)
        self.stack.setCurrentWidget(self.library)
        self.library.set_view(sort, status)
        fade_in(self.library)

    def _search_changed(self, text):
        self.library.set_query(text)
        if text and self.stack.currentWidget() is not self.library:
            self.nav_buttons["nav_library"].setChecked(True)
            self.stack.setCurrentWidget(self.library)

    def coll_buttons(self):
        return [self.coll_box.itemAt(i).widget() for i in range(self.coll_box.count())
                if isinstance(self.coll_box.itemAt(i).widget(), QPushButton)]

    def refresh_collections(self):
        while self.coll_box.count():
            it = self.coll_box.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        counts = {}
        for g in self.ctl.games:
            for c in g.categories:
                counts[c] = counts.get(c, 0) + 1
        fav = sum(1 for g in self.ctl.games if g.favorite)
        items = [("⭐  " + tr("favorites"), None, fav)]
        for c in self.ctl.db.list_categories():
            icon = "📁" if c["kind"] == "collection" else "🏷"
            items.append((f"{icon}  {c['name']}", c["name"], counts.get(c["name"], 0)))
        for label, name, n in items:
            b = QPushButton(f"{label}   {n}" if n else label)
            b.setObjectName("Coll")
            b.setProperty("rtl", "true" if is_rtl() else "false")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, nm=name, btn=b: self._open_collection(nm, btn))
            if name:
                b.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                b.customContextMenuRequested.connect(lambda pos, nm=name, btn=b: self._coll_menu(nm, btn, pos))
            self.coll_box.addWidget(b)
        nb = QPushButton("+  " + tr("new_collection"))
        nb.setObjectName("Coll")
        nb.setProperty("rtl", "true" if is_rtl() else "false")
        nb.clicked.connect(self._new_collection)
        self.coll_box.addWidget(nb)
        self.coll_box.addStretch(1)

    def _open_collection(self, name, btn):
        for b in self.coll_buttons():
            b.setChecked(b is btn)
        self.nav.setExclusive(False)
        for b in self.nav.buttons():
            b.setChecked(False)
        self.nav.setExclusive(True)
        self.stack.setCurrentWidget(self.library)
        if name is None:
            self.library.show_favorites()
        else:
            self.library.set_category(name)
        fade_in(self.library)

    def _new_collection(self):
        from PySide6.QtWidgets import QInputDialog
        name, ok = QInputDialog.getText(self, tr("new_collection"), tr("name"))
        if ok and name.strip():
            self.ctl.db.create_category(name.strip(), "collection")

    def _coll_menu(self, name, btn, pos):
        from PySide6.QtWidgets import QInputDialog, QMessageBox
        cat = next((c for c in self.ctl.db.list_categories() if c["name"] == name), None)
        if not cat:
            return
        m = QMenu(self)

        def rename():
            n, ok = QInputDialog.getText(self, tr("rename"), tr("name"), text=name)
            if ok and n.strip():
                self.ctl.db.rename_category(cat["id"], n)

        def delete():
            if QMessageBox.question(self, tr("delete"), f"{tr('delete')} “{name}”?") == QMessageBox.StandardButton.Yes:
                self.ctl.db.delete_category(cat["id"])
        m.addAction(tr("rename"), rename)
        m.addAction(tr("delete"), delete)
        m.exec(btn.mapToGlobal(pos))

    # ------------------------------------------------------------------ actions
    def add_game(self):
        dlg = AddGameDialog(self)
        if dlg.exec():
            v = dlg.values()
            gid = self.ctl.add_manual(v["title"], v["exe"], v["args"], None, v["kind"])
            if v["cover"]:
                from ui.dialogs.dialogs import import_cover
                self.ctl.db.update_game(gid, cover_path=import_cover(v["cover"], gid), cover_user=True)
            self.open_details(gid)

    def toast(self, text, kind="info"):
        self.toasts.show(text, kind)
        if not self.isVisible() and self.tray and self.ctl.settings.get("notify_session_end"):
            self.tray.showMessage("TURBEX", text, self.app_icon, 4000)

    # ---------------------------------------------------------------- updates
    def _update_found(self, rel, manual):
        """New version on GitHub: popup with what's new (or a tray notification while hidden)."""
        if self.isVisible() and not self.isMinimized():
            self.show_update_dialog()
        elif self.tray:
            self.tray.showMessage(tr("update_available", v=rel.version), tr("update_tray", v=rel.version),
                                  self.app_icon, 10000)
            self.toasts.show(tr("update_available", v=rel.version), "info")
        else:
            self.show_update_dialog()

    def show_update_dialog(self):
        rel = self.ctl.pending_release
        if rel is None or self._update_dlg is not None:
            return
        from ui.dialogs.update_dialog import UpdateDialog
        if not self.isVisible() or self.isMinimized():
            self.showNormal()
            self.activateWindow()
        self._update_dlg = UpdateDialog(self.ctl, rel, self)
        self._update_dlg.finished.connect(lambda *_: setattr(self, "_update_dlg", None))
        self._update_dlg.open()

    def _scan_state(self, on):
        self.scan_btn.setEnabled(not on)
        self.scan_label.setVisible(on)
        self.scan_bar.setVisible(on)

    def _scan_progress(self, name, i, total):
        self.scan_bar.setMaximum(max(1, total))
        self.scan_bar.setValue(i)
        self.scan_label.setText(tr("scanning", name=name) if name else "")

    def _window_action(self, act):
        if act == "minimize":
            self.showMinimized()
        elif act == "tray" and self.tray:
            self.hide()
        elif act == "quit":       # installer is taking over (update)
            self.quit_app()

    # ------------------------------------------------------------------ tray
    def _setup_tray(self):
        self.tray = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(self.app_icon, self)
        self.tray.setToolTip("TURBEX")
        self.tray.activated.connect(lambda r: self.bring_to_front() if r in (
            QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick) else None)
        self.tray.messageClicked.connect(self.show_update_dialog)
        self.ctl.update_found.connect(lambda *_: self._update_tray_menu())
        self.tray_menu = QMenu()
        self.tray.setContextMenu(self.tray_menu)
        self._update_tray_menu()
        self.ctl.library_changed.connect(self._update_tray_menu)
        self.tray.show()

    def _update_tray_menu(self):
        if not self.tray:
            return
        m = self.tray_menu
        m.clear()
        m.addAction(tr("tray_open"), self.bring_to_front)
        if self.ctl.pending_release:
            m.addAction("⬆ " + tr("update_available", v=self.ctl.pending_release.version), self.show_update_dialog)
        m.addSeparator()
        recent = sorted([g for g in self.ctl.games if g.installed and g.last_played],
                        key=lambda g: g.last_played, reverse=True)[:6]
        if recent:
            sec = m.addAction(tr("tray_recent"))
            sec.setEnabled(False)
            for g in recent:
                prefix = "● " if self.ctl.is_running(g.id) else "▶ "
                m.addAction(prefix + g.title, lambda gid=g.id: self.ctl.play(gid, None))
            m.addSeparator()
        m.addAction(tr("tray_quit"), self.quit_app)

    def bring_to_front(self):
        self.showNormal() if self.isMinimized() else self.show()
        self.raise_()
        self.activateWindow()

    def quit_app(self):
        self.really_quit = True
        self.close()

    def closeEvent(self, e):
        if not self.really_quit and self.tray and self.ctl.settings.get("minimize_to_tray"):
            e.ignore()
            self.hide()
            return
        self.ctl.shutdown()
        if self.tray:
            self.tray.hide()
        e.accept()
        QApplication.instance().quit()

    def _on_lock(self, state, until):
        self.lock.set_reason(self.mod.reason if state != "ok" else "")
        self.lock.set_state(state, until)

    def _show_news(self, news_id, text):
        self.news_id = news_id
        self.news_text.setText("📢  " + text)
        self.news_bar.show()

    def _show_inbox(self, items):
        """Private messages and warnings from the owner / honor holders."""
        from PySide6.QtWidgets import QMessageBox
        for m in items:
            warn = m["kind"] == "warn"
            badge = {"owner": "👑 ", "honor": "⭐ "}.get(m["from_role"], "")
            box = QMessageBox(QMessageBox.Icon.Warning if warn else QMessageBox.Icon.Information,
                              tr("pp_inbox_warn") if warn else tr("pp_inbox_msg"),
                              f"{badge}{m['from']}:\n\n{m['text']}", QMessageBox.StandardButton.Ok, self)
            box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
            box.finished.connect(lambda _r, b=box: self._inbox_boxes.remove(b) if b in self._inbox_boxes else None)
            self._inbox_boxes.append(box)
            box.show()

    def _dismiss_news(self):
        self.mod.dismiss_news(self.news_id)
        self.news_bar.hide()

    def _people_visible(self):
        """Only the owner and honor holders see the People page in the sidebar."""
        b = self.nav_buttons.get("nav_people")
        if b is not None:
            b.setVisible(self.mod.can_see())

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.lock.resize_to_parent()
        if self.palette_popup.isVisible():
            self.palette_popup.open()
        self.toasts.layout()

    def showEvent(self, e):
        super().showEvent(e)
        dark_titlebar(self, self.palette_.dark)
