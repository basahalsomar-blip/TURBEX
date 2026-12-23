"""Game Details page."""
from __future__ import annotations

import datetime as dt

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QPainter, QPainterPath
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy,
                               QVBoxLayout, QWidget)

from app.i18n import language, relative_time, tr
from gamestats import fun
from gamestats.stats import fmt_duration
from integrations import catalog
from ui.widgets.common import HeroBanner, platform_badge
from ui.widgets.covers import cover_cache, paint_fallback


class CoverView(QWidget):
    def __init__(self, palette_fn, w=200):
        super().__init__()
        self.palette_fn = palette_fn
        self.path, self.title = None, ""
        self.setFixedSize(w, int(w * 1.5))
        cover_cache().ready.connect(lambda p: self.update() if p == self.path else None)

    def set(self, path, title):
        self.path, self.title = path, title
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        clip = QPainterPath()
        clip.addRoundedRect(r, 14, 14)
        pm = cover_cache().get(self.path, QSize(int(r.width() * 1.5), int(r.height() * 1.5))) if self.path else None
        if pm:
            p.setClipPath(clip)
            s = max(r.width() / pm.width(), r.height() / pm.height())
            tw, th = pm.width() * s, pm.height() * s
            p.drawPixmap(QRectF(r.x() - (tw - r.width()) / 2, r.y() - (th - r.height()) / 2, tw, th), pm,
                         QRectF(0, 0, pm.width(), pm.height()))
        else:
            paint_fallback(p, r, self.title, 14, self.palette_fn().qc("accent"))


class DetailsPage(QScrollArea):
    back = Signal()

    def __init__(self, ctl, palette_fn, parent=None):
        super().__init__(parent)
        self.ctl, self.palette_fn = ctl, palette_fn
        self.game_id = None
        self.setWidgetResizable(True)
        body = QWidget()
        self.setWidget(body)
        v = QVBoxLayout(body)
        v.setContentsMargins(32, 8, 32, 32)
        v.setSpacing(20)

        top = QHBoxLayout()
        b = QPushButton("←  " + tr("back") if language() != "ar" else "→  " + tr("back"))
        b.setObjectName("Ghost")
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.clicked.connect(self.back)
        top.addWidget(b)
        top.addStretch(1)
        v.addLayout(top)

        self.hero = HeroBanner(palette_fn, 360)
        hl = QHBoxLayout()
        hl.setSpacing(28)
        self.cover = CoverView(palette_fn, 196)
        hl.addWidget(self.cover, 0, Qt.AlignmentFlag.AlignBottom)
        info = QVBoxLayout()
        info.addStretch(1)
        self.badges = QHBoxLayout()
        self.badges.setSpacing(6)
        info.addLayout(self.badges)
        from app.i18n import is_rtl
        side = Qt.AlignmentFlag.AlignAbsolute | (Qt.AlignmentFlag.AlignRight if is_rtl() else Qt.AlignmentFlag.AlignLeft)
        self.title = QLabel()
        self.title.setObjectName("HeroTitle")
        self.title.setWordWrap(True)
        self.title.setAlignment(side)
        info.addWidget(self.title)
        self.sub = QLabel()
        self.sub.setObjectName("HeroSub")
        self.sub.setAlignment(side)
        info.addWidget(self.sub)
        stars = QHBoxLayout()
        stars.setSpacing(2)
        self.stars = []
        for i in range(1, 6):
            s = QPushButton("☆")
            s.setObjectName("Star")
            s.setFixedSize(30, 30)
            s.setCursor(Qt.CursorShape.PointingHandCursor)
            s.setToolTip(tr("rate_n", n=i))
            s.clicked.connect(lambda _=False, n=i: self._rate(n))
            stars.addWidget(s)
            self.stars.append(s)
        self.rate_label = QLabel()
        self.rate_label.setObjectName("HeroSub")
        stars.addSpacing(8)
        stars.addWidget(self.rate_label)
        stars.addStretch(1)
        info.addLayout(stars)
        info.addSpacing(12)
        btns = QHBoxLayout()
        btns.setSpacing(10)
        self.play = QPushButton()
        self.play.setObjectName("Play")
        self.play.setCursor(Qt.CursorShape.PointingHandCursor)
        self.play.clicked.connect(self._primary)
        self.manage = QPushButton(tr("manage") + "  ▾")
        self.manage.setObjectName("Glass")
        self.manage.clicked.connect(self._manage)
        self.store = QPushButton(tr("store_page"))
        self.store.setObjectName("Glass")
        self.store.clicked.connect(lambda: self.ctl.open_store_page(self.game_id))
        self.uninstall = QPushButton(tr("uninstall"))
        self.uninstall.setObjectName("Glass")
        self.uninstall.clicked.connect(lambda: self.ctl.uninstall(self.game_id, self))
        self.fav = QPushButton("☆")
        self.fav.setObjectName("Glass")
        self.fav.setFixedWidth(46)
        self.fav.clicked.connect(lambda: self.ctl.toggle_favorite(self.game_id))
        self.perf = QPushButton()
        self.perf.setObjectName("Glass")
        self.perf.setCursor(Qt.CursorShape.PointingHandCursor)
        self.perf.clicked.connect(self._perf_menu)
        self.notes_btn = QPushButton("📝  " + tr("notes"))
        self.notes_btn.setObjectName("Glass")
        self.notes_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.notes_btn.clicked.connect(self._edit_notes)
        self.journey_btn = QPushButton()
        self.journey_btn.setObjectName("Journey")
        self.journey_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.journey_btn.setToolTip(tr("jr_tip"))
        self.journey_btn.clicked.connect(self._journey_menu)
        self.confetti = None
        for w in (self.play, self.manage, self.perf, self.store, self.uninstall, self.notes_btn, self.journey_btn, self.fav):
            btns.addWidget(w)
        btns.addStretch(1)
        info.addLayout(btns)
        hl.addLayout(info, 1)
        self.hero.content.addStretch(1)
        self.hero.content.addLayout(hl)
        v.addWidget(self.hero)

        cards = QHBoxLayout()
        cards.setSpacing(16)
        self.info_card = QFrame()
        self.info_card.setObjectName("Card")
        self.grid = QGridLayout(self.info_card)
        self.grid.setContentsMargins(22, 18, 22, 18)
        self.grid.setHorizontalSpacing(24)
        self.grid.setVerticalSpacing(12)
        cards.addWidget(self.info_card, 3)
        self.sess_card = QFrame()
        self.sess_card.setObjectName("Card")
        self.sess = QVBoxLayout(self.sess_card)
        self.sess.setContentsMargins(22, 18, 22, 18)
        cards.addWidget(self.sess_card, 2)
        v.addLayout(cards)
        # play diary
        self.diary_card = QFrame()
        self.diary_card.setObjectName("Card")
        dl = QVBoxLayout(self.diary_card)
        dl.setContentsMargins(22, 16, 22, 16)
        dl.setSpacing(8)
        dh = QHBoxLayout()
        self.diary_head = QLabel()
        self.diary_head.setObjectName("H2")
        dh.addWidget(self.diary_head)
        dh.addStretch(1)
        add = QPushButton("＋  " + tr("dy_add"))
        add.setObjectName("Ghost")
        add.setCursor(Qt.CursorShape.PointingHandCursor)
        add.clicked.connect(self._diary_add)
        dh.addWidget(add)
        dl.addLayout(dh)
        self.diary_rows = QVBoxLayout()
        self.diary_rows.setSpacing(6)
        dl.addLayout(self.diary_rows)
        v.addWidget(self.diary_card)
        self.notes = QLabel()
        self.notes.setWordWrap(True)
        self.notes.setObjectName("Muted")
        v.addWidget(self.notes)
        v.addStretch(1)
        ctl.library_changed.connect(lambda: self.game_id and self.show_game(self.game_id))
        ctl.covers_changed.connect(lambda gid: gid == self.game_id and self.show_game(gid))
        ctl.running_changed.connect(lambda gid, on: gid == self.game_id and self._update_play())

    def _update_perf(self):
        from core import boost
        from ui.perf import profile_name
        g = self.ctl.game(self.game_id)
        if g is None:
            return
        if not self.ctl.settings.get("boost_enabled"):
            self.perf.setText("⚡ " + tr("boost_off"))
            return
        gs = self.ctl.db.get_game_settings(g.id)
        prof = boost.effective_profile(self.ctl.settings.get, gs, g.title, g.categories)
        self.perf.setText("⚡ " + profile_name(prof))
        self.perf.setToolTip(tr("boost_desc_" + prof) if prof in ("gpu", "fps", "balanced", "custom", "off") else "")

    def _perf_menu(self):
        from PySide6.QtWidgets import QMenu
        from ui.perf import add_profile_menu
        holder = QMenu(self)
        sub = add_profile_menu(holder, self.ctl, self.game_id)
        sub.addSeparator()
        from ui.dialogs.dialogs import GameSettingsDialog
        sub.addAction(tr("game_settings"), lambda: GameSettingsDialog(self.ctl.db, self.ctl.game(self.game_id), self,
                                                                      self.ctl).exec())
        from PySide6.QtCore import QTimer
        sub.aboutToHide.connect(lambda: QTimer.singleShot(0, self._update_perf))
        sub.exec(self.perf.mapToGlobal(self.perf.rect().bottomLeft()))

    def show_game(self, game_id: int):
        g = self.ctl.game(game_id)
        if g is None:
            self.back.emit()
            return
        self.game_id = game_id
        lang = language()
        self.hero.set_image(g.hero_path or g.cover_path, g.title)
        self.cover.set(g.cover_path, g.title)
        while self.badges.count():
            it = self.badges.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for s in dict.fromkeys(g.platforms):
            self.badges.addWidget(platform_badge(s))
        self.badges.addStretch(1)
        self.title.setText(g.title)
        sub = tr("installed") if g.installed else tr("not_installed")
        if g.categories:
            sub += "   •   " + ", ".join(g.categories)
        self.sub.setText(sub)
        self.fav.setText("★" if g.favorite else "☆")
        self._show_rating()
        self._show_journey()
        self._show_diary()
        self.store.setVisible(self.ctl.has_store(g))
        self.uninstall.setVisible(g.installed and self.ctl.uninstall_supported(g))
        self._update_play()
        self._update_perf()

        while self.grid.count():
            it = self.grid.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        rows = []
        src = g.primary_source
        rows.append((tr("platform"), " · ".join(catalog.display_name(s.source) for s in g.sources)))
        rows.append((tr("status"), tr("installed") if g.installed else tr("not_installed")))
        rows.append((tr("path"), g.install_path or tr("not_available")))
        rows.append((tr("last_played"), relative_time(g.last_played) if g.last_played else tr("never")))
        rows.append((tr("tracked_time"), fmt_duration(g.tracked_seconds, lang) if g.tracked_seconds else tr("not_available")))
        for s in g.sources:
            if s.platform_playtime_min:
                rows.append((tr("platform_time", p=catalog.display_name(s.source)),
                             fmt_duration(s.platform_playtime_min * 60, lang)))
        rows.append((tr("launches"), str(g.launch_count)))
        if g.launch_count:
            rows.append((tr("avg_session"), fmt_duration(g.tracked_seconds / g.launch_count, lang)))
        for i, (k, val) in enumerate(rows):
            kl = QLabel(k)
            kl.setObjectName("Muted")
            vl = QLabel(val)
            vl.setWordWrap(True)
            vl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.grid.addWidget(kl, i, 0, Qt.AlignmentFlag.AlignTop)
            self.grid.addWidget(vl, i, 1)
        self.grid.setColumnStretch(1, 1)

        while self.sess.count():
            it = self.sess.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        h = QLabel(tr("recent_sessions"))
        h.setObjectName("H2")
        self.sess.addWidget(h)
        all_sessions = self.ctl.db.sessions(game_id=game_id)
        sessions = all_sessions[:8]
        facts = fun.game_facts(self.ctl.db.sessions(), game_id)
        md = fun.game_medals(g.tracked_seconds or 0)
        mrow = QHBoxLayout()
        mrow.setSpacing(8)
        ml = QLabel("🎖  " + (" ".join(md["have"]) if md["have"] else tr("medal_none")))
        ml.setObjectName("MedalRow")
        mrow.addWidget(ml)
        mrow.addStretch(1)
        if md["next"]:
            nl = QLabel(tr("medal_next", m=md["next"][0], h=md["next"][1], l=fmt_duration(md["left"], lang)))
            nl.setObjectName("Small")
            mrow.addWidget(nl)
        mw = QWidget()
        mw.setLayout(mrow)
        self.sess.addWidget(mw)
        if md["next"]:
            from PySide6.QtWidgets import QProgressBar
            mb = QProgressBar()
            mb.setObjectName("ChBar")
            mb.setTextVisible(False)
            mb.setFixedHeight(6)
            mb.setRange(0, 1000)
            mb.setValue(int(md["progress"] * 1000))
            self.sess.addWidget(mb)
        if facts["count"]:
            medal = {1: "🥇", 2: "🥈", 3: "🥉"}.get(facts["rank"], "🏅")
            chips = (
                (medal, tr("gf_rank", r=facts["rank"], n=facts["of"])),
                ("🎮", tr("gf_sessions", n=facts["count"])),
                ("⏱", tr("gf_avg", t=fmt_duration(facts["avg"], lang))),
                ("🏃", tr("gf_longest", t=fmt_duration(facts["longest"], lang))),
                ("📅", tr("gf_first", d=facts["first"].strftime("%Y-%m-%d"))),
            )
            fl = QGridLayout()
            fl.setSpacing(8)
            for i, (ic, txt) in enumerate(chips):
                c = QLabel(f"{ic}  {txt}")
                c.setObjectName("FactChip")
                fl.addWidget(c, i // 2, i % 2)
            fw = QWidget()
            fw.setLayout(fl)
            self.sess.addWidget(fw)
        if any(s.get("duration_s") for s in all_sessions):
            from ui.pages.stats import BarChart
            chart = BarChart(self.palette_fn)
            chart.setMinimumHeight(130)
            chart.setMaximumHeight(150)
            chart.set_data([(d.strftime("%d"), v) for d, v in fun.game_days(all_sessions, 14)])
            cap = QLabel(tr("last_14_days"))
            cap.setObjectName("Small")
            self.sess.addWidget(cap)
            self.sess.addWidget(chart)
        if not sessions:
            e = QLabel(tr("no_sessions"))
            e.setObjectName("Muted")
            e.setWordWrap(True)
            self.sess.addWidget(e)
        for s in sessions:
            row = QHBoxLayout()
            d = QLabel(dt.datetime.fromtimestamp(s["started_at"]).strftime("%Y-%m-%d  %H:%M"))
            d.setObjectName("Muted")
            row.addWidget(d)
            row.addStretch(1)
            row.addWidget(QLabel(fmt_duration(s["duration_s"], lang)))
            w = QWidget()
            w.setLayout(row)
            self.sess.addWidget(w)
        self.sess.addStretch(1)
        self.notes.setText("📝  " + g.notes if g.notes else "")
        self.notes.setVisible(bool(g.notes))
        self.verticalScrollBar().setValue(0)

    def _show_diary(self):
        from core import diary
        settings = getattr(self.ctl, "settings", None)
        entries = diary.for_game(settings, self.game_id, 12)
        mood = diary.game_mood(entries)
        self.diary_head.setText("📔  " + tr("dy_title") + (f"   ·   {tr('dy_avg')} {mood}" if mood else ""))
        while self.diary_rows.count():
            it = self.diary_rows.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        if not entries:
            e = QLabel(tr("dy_empty"))
            e.setObjectName("Muted")
            e.setWordWrap(True)
            self.diary_rows.addWidget(e)
            return
        lang = language()
        for en in entries:
            row = QFrame()
            row.setObjectName("DiaryRow")
            row.setProperty("mood", en["mood"])
            h = QHBoxLayout(row)
            h.setContentsMargins(12, 8, 8, 8)
            h.setSpacing(10)
            ic = QLabel(diary.ICONS[en["mood"]])
            ic.setObjectName("DiaryIcon")
            h.addWidget(ic)
            col = QVBoxLayout()
            col.setSpacing(2)
            meta = relative_time(en["ts"]) if en["ts"] else ""
            if en["duration"]:
                meta += f"  ·  {fmt_duration(en['duration'], lang)}"
            m = QLabel(f"{tr('dy_' + en['mood'])}  ·  {meta}")
            m.setObjectName("Small")
            col.addWidget(m)
            if en["note"]:
                n = QLabel(en["note"])
                n.setWordWrap(True)
                n.setObjectName("DiaryText")
                col.addWidget(n)
            h.addLayout(col, 1)
            x = QPushButton("✕")
            x.setObjectName("DiaryX")
            x.setFixedSize(26, 26)
            x.setToolTip(tr("dy_delete"))
            x.setCursor(Qt.CursorShape.PointingHandCursor)
            x.clicked.connect(lambda _=False, ts=en["ts"]: self._diary_delete(ts))
            h.addWidget(x, 0, Qt.AlignmentFlag.AlignTop)
            self.diary_rows.addWidget(row)

    def _diary_add(self):
        from ui.diary import SessionPrompt
        g = self.ctl.game(self.game_id)
        if g is None:
            return
        self._prompt = SessionPrompt(self.ctl, g.id, g.title, 0)
        self._prompt.saved.connect(lambda _g: self._show_diary())
        self._prompt.show_corner()

    def _diary_delete(self, ts):
        from core import diary
        diary.remove(getattr(self.ctl, "settings", None), self.game_id, ts)
        self._show_diary()

    def _show_journey(self):
        from core import journey
        e = journey.load(getattr(self.ctl, "settings", None)).get(self.game_id)
        if not e:
            self.journey_btn.setText("🗂  " + tr("jr_set"))
            self.journey_btn.setProperty("st", "")
        else:
            txt = f"{journey.ICONS[e['status']]}  {tr('jr_' + e['status'])}"
            if e.get("done"):
                txt += f"  ·  {e['done']}"
            self.journey_btn.setText(txt + "  ▾")
            self.journey_btn.setProperty("st", e["status"])
        self.journey_btn.style().unpolish(self.journey_btn)
        self.journey_btn.style().polish(self.journey_btn)

    def _journey_menu(self):
        from PySide6.QtWidgets import QMenu
        from core import journey
        settings = getattr(self.ctl, "settings", None)
        cur = journey.status_of(settings, self.game_id)
        m = QMenu(self)
        for s in journey.STATUSES:
            a = m.addAction(f"{journey.ICONS[s]}  {tr('jr_' + s)}")
            a.setCheckable(True)
            a.setChecked(s == cur)
            a.triggered.connect(lambda _=False, st=s: self._set_journey(st))
        if cur:
            m.addSeparator()
            m.addAction("✕  " + tr("jr_clear")).triggered.connect(lambda: self._set_journey(""))
        m.exec(self.journey_btn.mapToGlobal(self.journey_btn.rect().bottomLeft()))

    def _set_journey(self, status):
        from core import journey
        settings = getattr(self.ctl, "settings", None)
        before = journey.status_of(settings, self.game_id)
        journey.set_status(settings, self.game_id, status)
        self._show_journey()
        g = self.ctl.game(self.game_id)
        if status in journey.DONE and before not in journey.DONE:
            if self.confetti is None:
                from ui.pages.extras import Confetti
                self.confetti = Confetti(self.window())
            self.confetti.burst(140)
            sig = getattr(self.ctl, "toast", None)
            if sig is not None and g is not None:
                sig.emit(tr("jr_congrats", game=g.title), "success")
        sig = getattr(self.ctl, "journey_changed", None)
        if sig is not None:
            sig.emit()

    def _show_rating(self):
        n = fun.ratings(getattr(self.ctl, "settings", None)).get(self.game_id, 0)
        for i, s in enumerate(self.stars, 1):
            s.setText("★" if i <= n else "☆")
            s.setProperty("on", "true" if i <= n else "false")
            s.style().unpolish(s)
            s.style().polish(s)
        self.rate_label.setText(tr("rate_" + str(n)) if n else tr("rate_none"))

    def _rate(self, n):
        """Click a star to rate; click the same star again to remove the rating."""
        settings = getattr(self.ctl, "settings", None)
        cur = fun.ratings(settings).get(self.game_id, 0)
        fun.set_rating(settings, self.game_id, 0 if n == cur else n)
        self._show_rating()

    def _edit_notes(self):
        from PySide6.QtWidgets import QInputDialog
        g = self.ctl.game(self.game_id)
        if g is None:
            return
        text, ok = QInputDialog.getMultiLineText(self, tr("notes"), tr("notes_q", game=g.title), g.notes or "")
        if ok:
            self.ctl.db.update_game(self.game_id, notes=text.strip()[:4000])

    def _update_play(self):
        g = self.ctl.game(self.game_id) if self.game_id else None
        if not g:
            return
        if self.ctl.is_running(g.id):
            self.play.setText("●  " + tr("running"))
            self.play.setProperty("state", "running")
        elif g.installed:
            self.play.setText("▶  " + tr("play"))
            self.play.setProperty("state", "")
        else:
            has_install = bool(self.ctl.launcher.install_target(g))
            self.play.setText(tr("install") if any(s.source == "steam" for s in g.sources) else tr("open_store"))
            self.play.setProperty("state", "store")
            self.play.setEnabled(has_install)
        if g.installed:
            self.play.setEnabled(True)
        self.play.style().unpolish(self.play)
        self.play.style().polish(self.play)

    def _primary(self):
        if self.game_id:
            self.ctl.play(self.game_id, self)

    def _manage(self):
        from ui.game_menu import build_game_menu
        m = build_game_menu(self.ctl, self.game_id, self, include_play=False)
        m.exec(self.manage.mapToGlobal(self.manage.rect().bottomLeft()))
