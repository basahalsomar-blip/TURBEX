"""Statistics page: totals, period bar chart, per-game table."""
from __future__ import annotations

import datetime as dt

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath
from PySide6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QHeaderView, QLabel, QProgressBar, QPushButton,
                               QScrollArea,
                               QTableWidget, QTableWidgetItem, QToolTip, QVBoxLayout, QWidget)

from app.i18n import is_rtl, language, relative_time, tr
from gamestats import fun, stats
from ui.widgets.common import StatTile, h_label


class BarChart(QWidget):
    def __init__(self, palette_fn):
        super().__init__()
        self.palette_fn = palette_fn
        self.data = []   # [(label, seconds)]
        self.setMinimumHeight(240)
        self.setMouseTracking(True)
        self.hover = -1

    def set_data(self, data):
        self.data = data
        self.update()

    def _bars(self):
        n = max(1, len(self.data))
        left, right, top, bottom = 12, 12, 28, 30
        w = self.width() - left - right
        slot = w / n
        bw = min(46, slot * 0.62)
        return left, top, bottom, slot, bw

    def mouseMoveEvent(self, e):
        left, top, bottom, slot, bw = self._bars()
        i = int((e.position().x() - left) // slot)
        if is_rtl():
            i = len(self.data) - 1 - i
        self.hover = i if 0 <= i < len(self.data) else -1
        self.update()

    def leaveEvent(self, e):
        self.hover = -1
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette_fn()
        left, top, bottom, slot, bw = self._bars()
        h = self.height() - top - bottom
        mx = max([s for _, s in self.data] + [1])
        f = QFont(self.font())
        f.setPointSizeF(8)
        p.setFont(f)
        p.setPen(QColor(pal.border))
        for k in range(4):
            y = top + h * k / 3
            p.drawLine(left, int(y), self.width() - 12, int(y))
        for i, (label, secs) in enumerate(self.data):
            pos = (len(self.data) - 1 - i) if is_rtl() else i
            x = left + pos * slot + (slot - bw) / 2
            bh = max(3 if secs else 0, h * secs / mx)
            r = QRectF(x, top + h - bh, bw, bh)
            path = QPainterPath()
            path.addRoundedRect(r, 6, 6)
            c = pal.qc("accent")
            if i != self.hover:
                c.setAlpha(200)
            p.fillPath(path, c)
            p.setPen(pal.qc("muted"))
            p.drawText(QRectF(left + pos * slot, top + h + 6, slot, 20), Qt.AlignmentFlag.AlignCenter, label)
            if i == self.hover and secs:
                p.setPen(pal.qc("text"))
                p.drawText(QRectF(x - 30, r.top() - 22, bw + 60, 18), Qt.AlignmentFlag.AlignCenter,
                           stats.fmt_duration(secs, language()))


class ActivityCalendar(QWidget):
    """GitHub-style grid: one square per day for the last weeks, brighter = more play."""
    CELL, GAP = 15, 4

    def __init__(self, palette_fn):
        super().__init__()
        self.palette_fn = palette_fn
        self.weeks = []
        self.setMouseTracking(True)
        self.setMinimumHeight(7 * (self.CELL + self.GAP) + 4)

    def set_data(self, weeks):
        self.weeks = weeks
        step = self.CELL + self.GAP
        self.setMinimumWidth(len(weeks) * step)
        self.update()

    def _origin(self):
        step = self.CELL + self.GAP
        return max(0, (self.width() - len(self.weeks) * step) / 2)

    def _cell_at(self, x, y):
        step = self.CELL + self.GAP
        w = int((x - self._origin()) // step)
        if is_rtl():
            w = len(self.weeks) - 1 - w
        d = int(y // step)
        if 0 <= w < len(self.weeks) and 0 <= d < 7:
            return self.weeks[w][d]
        return None

    def mouseMoveEvent(self, e):
        c = self._cell_at(e.position().x(), e.position().y())
        if c and c[1] >= 0:
            secs = c[1]
            txt = c[0].strftime("%Y-%m-%d") + "  ·  " + (stats.fmt_duration(secs, language()) if secs else tr("no_play"))
            QToolTip.showText(e.globalPosition().toPoint(), txt, self)
        else:
            QToolTip.hideText()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette_fn()
        step = self.CELL + self.GAP
        ox = self._origin()
        for wi, week in enumerate(self.weeks):
            col = (len(self.weeks) - 1 - wi) if is_rtl() else wi
            for di, (_d, secs) in enumerate(week):
                if secs < 0:
                    continue
                lv = fun.level(secs)
                c = pal.qc("accent")
                if lv == 0:
                    c = pal.qc("border")
                else:
                    c.setAlpha((70, 120, 185, 255)[lv - 1])
                path = QPainterPath()
                path.addRoundedRect(QRectF(ox + col * step, di * step, self.CELL, self.CELL), 4, 4)
                p.fillPath(path, c)


class StatsPage(QScrollArea):
    open_game = Signal(int)

    def __init__(self, ctl, palette_fn, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.setWidgetResizable(True)
        body = QWidget()
        self.setWidget(body)
        v = QVBoxLayout(body)
        v.setContentsMargins(32, 8, 32, 32)
        v.setSpacing(18)
        th = QHBoxLayout()
        th.addWidget(h_label(tr("stats_title"), "H1"))
        th.addStretch(1)
        card_btn = QPushButton("🪪  " + tr("card_open"))
        card_btn.setObjectName("Primary")
        card_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        card_btn.clicked.connect(self.open_card)
        th.addWidget(card_btn)
        v.addLayout(th)
        note = QLabel(tr("stats_note"))
        note.setObjectName("Muted")
        note.setWordWrap(True)
        v.addWidget(note)
        tiles = QHBoxLayout()
        tiles.setSpacing(14)
        self.t_total = StatTile(tr("total_time"))
        self.t_sess = StatTile(tr("sessions"))
        self.t_avg = StatTile(tr("avg_session"))
        self.t_last = StatTile(tr("last_session"))
        self.t_plat = StatTile(tr("platform_reported"))
        for t in (self.t_total, self.t_sess, self.t_avg, self.t_last, self.t_plat):
            tiles.addWidget(t)
        v.addLayout(tiles)

        # achievements
        acard = QFrame()
        acard.setObjectName("Card")
        al = QVBoxLayout(acard)
        al.setContentsMargins(20, 16, 20, 16)
        ahead = QHBoxLayout()
        ahead.addWidget(h_label("🏆  " + tr("achievements")))
        ahead.addStretch(1)
        self.ach_count = QLabel()
        self.ach_count.setObjectName("Muted")
        ahead.addWidget(self.ach_count)
        al.addLayout(ahead)
        from PySide6.QtWidgets import QGridLayout
        self.ach_grid = QGridLayout()
        self.ach_grid.setSpacing(10)
        al.addLayout(self.ach_grid)
        v.addWidget(acard)

        # year in review
        self.wrapped = QFrame()
        self.wrapped.setObjectName("Wrapped")
        wl = QVBoxLayout(self.wrapped)
        wl.setContentsMargins(24, 20, 24, 20)
        wl.setSpacing(10)
        self.wrapped_title = QLabel()
        self.wrapped_title.setObjectName("WrappedTitle")
        wl.addWidget(self.wrapped_title)
        self.wrapped_grid = QGridLayout()
        self.wrapped_grid.setSpacing(10)
        wl.addLayout(self.wrapped_grid)
        v.addWidget(self.wrapped)

        # podium: your 3 most played games
        pcard = QFrame()
        pcard.setObjectName("Card")
        pcl = QVBoxLayout(pcard)
        pcl.setContentsMargins(20, 16, 20, 16)
        pcl.addWidget(h_label("🏆  " + tr("podium_title")))
        self.podium = QHBoxLayout()
        self.podium.setSpacing(12)
        pcl.addLayout(self.podium)
        v.addWidget(pcard)

        # game journey board
        jcard = QFrame()
        jcard.setObjectName("Card")
        jl = QVBoxLayout(jcard)
        jl.setContentsMargins(20, 16, 20, 16)
        jl.setSpacing(10)
        jh = QHBoxLayout()
        jh.addWidget(h_label("🗂  " + tr("jr_board")))
        jh.addStretch(1)
        self.jr_sum = QLabel()
        self.jr_sum.setObjectName("Muted")
        jh.addWidget(self.jr_sum)
        jl.addLayout(jh)
        self.jr_bar = QProgressBar()
        self.jr_bar.setObjectName("JourneyBar")
        self.jr_bar.setTextVisible(False)
        self.jr_bar.setFixedHeight(10)
        jl.addWidget(self.jr_bar)
        self.jr_cols = QHBoxLayout()
        self.jr_cols.setSpacing(10)
        jl.addLayout(self.jr_cols)
        self.jr_empty = QLabel(tr("jr_empty"))
        self.jr_empty.setObjectName("Muted")
        self.jr_empty.setWordWrap(True)
        jl.addWidget(self.jr_empty)
        v.addWidget(jcard)
        # play diary moods
        self.dy_card = QFrame()
        self.dy_card.setObjectName("Card")
        dyl = QVBoxLayout(self.dy_card)
        dyl.setContentsMargins(20, 16, 20, 16)
        dyl.setSpacing(10)
        dyl.addWidget(h_label("📔  " + tr("dy_stats")))
        self.dy_moods = QHBoxLayout()
        self.dy_moods.setSpacing(10)
        dyl.addLayout(self.dy_moods)
        self.dy_facts = QLabel()
        self.dy_facts.setObjectName("DiaryFacts")
        self.dy_facts.setWordWrap(True)
        dyl.addWidget(self.dy_facts)
        self.dy_latest = QVBoxLayout()
        self.dy_latest.setSpacing(4)
        dyl.addLayout(self.dy_latest)
        v.addWidget(self.dy_card)

        # last 12 months
        mcard = QFrame()
        mcard.setObjectName("Card")
        mcl = QVBoxLayout(mcard)
        mcl.setContentsMargins(20, 16, 20, 16)
        mhead = QHBoxLayout()
        mhead.addWidget(h_label("🗓  " + tr("months_title")))
        mhead.addStretch(1)
        self.months_best = QLabel()
        self.months_best.setObjectName("Muted")
        mhead.addWidget(self.months_best)
        mcl.addLayout(mhead)
        self.months = BarChart(palette_fn)
        self.months.setMinimumHeight(180)
        mcl.addWidget(self.months)
        v.addWidget(mcard)

        # activity calendar + when you play
        arow = QHBoxLayout()
        arow.setSpacing(16)
        ccard = QFrame()
        ccard.setObjectName("Card")
        ccl = QVBoxLayout(ccard)
        ccl.setContentsMargins(20, 16, 20, 16)
        chead = QHBoxLayout()
        chead.addWidget(h_label("📅  " + tr("activity")))
        chead.addStretch(1)
        self.act_days = QLabel()
        self.act_days.setObjectName("Muted")
        chead.addWidget(self.act_days)
        ccl.addLayout(chead)
        self.calendar = ActivityCalendar(palette_fn)
        ccl.addWidget(self.calendar)
        legend = QLabel(tr("activity_legend"))
        legend.setObjectName("Small")
        ccl.addWidget(legend)
        arow.addWidget(ccard, 3)
        hcard = QFrame()
        hcard.setObjectName("Card")
        hcl = QVBoxLayout(hcard)
        hcl.setContentsMargins(20, 16, 20, 16)
        hcl.addWidget(h_label("🕒  " + tr("when_play")))
        self.fav_time = QLabel()
        self.fav_time.setObjectName("Muted")
        hcl.addWidget(self.fav_time)
        self.hours = BarChart(palette_fn)
        self.hours.setMinimumHeight(160)
        hcl.addWidget(self.hours)
        arow.addWidget(hcard, 2)
        v.addLayout(arow)

        card = QFrame()
        card.setObjectName("Card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(20, 16, 20, 16)
        head = QHBoxLayout()
        self.period_title = h_label(tr("week"))
        head.addWidget(self.period_title)
        head.addStretch(1)
        self.period = QButtonGroup(self)
        for i, key in enumerate(("week", "month", "year")):
            b = QPushButton(tr(key))
            b.setCheckable(True)
            b.setObjectName("Ghost")
            b.setChecked(i == 0)
            self.period.addButton(b, i)
            head.addWidget(b)
        self.period.idClicked.connect(lambda _: self.refresh())
        cl.addLayout(head)
        self.chart = BarChart(palette_fn)
        cl.addWidget(self.chart)
        v.addWidget(card)

        tcard = QFrame()
        tcard.setObjectName("Card")
        tl = QVBoxLayout(tcard)
        tl.setContentsMargins(20, 16, 20, 16)
        tl.addWidget(h_label(tr("top_games")))
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels([tr("game"), tr("time"), tr("sessions"), tr("average"), tr("last_played")])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.setShowGrid(False)
        self.table.setMinimumHeight(260)
        tl.addWidget(self.table)
        self.empty = QLabel(tr("no_sessions"))
        self.empty.setObjectName("Muted")
        tl.addWidget(self.empty)
        v.addWidget(tcard)
        v.addStretch(1)
        ctl.library_changed.connect(self.refresh)

    def showEvent(self, e):
        super().showEvent(e)
        self.refresh()

    def refresh(self):
        if not self.isVisible():
            return
        lang = language()
        s = stats.summary(self.ctl.db)
        self.t_total.set(stats.fmt_duration(s.total_seconds, lang) if s.total_seconds else "0")
        self.t_sess.set(str(s.sessions))
        self.t_avg.set(stats.fmt_duration(s.avg_session, lang) if s.sessions else "—")
        if s.last_session:
            self.t_last.set(relative_time(s.last_session.get("ended_at") or s.last_session["started_at"]))
            self.t_last.label.setText(f'{tr("last_session")} · {s.last_session["title"]}')
        else:
            self.t_last.set("—")
        self.t_plat.set(stats.fmt_duration(s.platform_reported_minutes * 60, lang) if s.platform_reported_minutes
                        else tr("not_available"))
        pid = self.period.checkedId()
        self.period_title.setText(tr(("week", "month", "year")[max(0, pid)]))
        if pid == 2:
            data = [(d.strftime("%b") if lang != "ar" else str(d.month), v) for d, v in stats.monthly_buckets(self.ctl.db, 12)]
        elif pid == 1:
            data = [(d.strftime("%d"), v) for d, v in stats.daily_buckets(self.ctl.db, 30)]
        else:
            data = [(d.strftime("%a") if lang != "ar" else d.strftime("%d/%m"), v)
                    for d, v in stats.daily_buckets(self.ctl.db, 7)]
        self.chart.set_data(data)
        rows = s.per_game[:50]
        self.table.setRowCount(len(rows))
        for i, gs in enumerate(rows):
            vals = [gs.title, stats.fmt_duration(gs.seconds, lang), str(gs.launches),
                    stats.fmt_duration(gs.avg_seconds, lang), relative_time(gs.last_session)]
            for j, val in enumerate(vals):
                it = QTableWidgetItem(val)
                self.table.setItem(i, j, it)
        self.table.setVisible(bool(rows))
        self.empty.setVisible(not rows)
        self.refresh_badges()
        self.refresh_activity()

    def _fill_diary(self):
        from core import diary
        s = diary.summary(getattr(self.ctl, "settings", None), list(self.ctl.games))
        for lay in (self.dy_moods, self.dy_latest):
            while lay.count():
                it = lay.takeAt(0)
                if it.widget():
                    it.widget().deleteLater()
        if not s["total"]:
            self.dy_facts.setText(tr("dy_stats_empty"))
            return
        for m in diary.MOODS:
            n = s["counts"][m]
            box = QFrame()
            box.setObjectName("DiaryMoodBox")
            box.setProperty("mood", m)
            bl = QVBoxLayout(box)
            bl.setContentsMargins(12, 10, 12, 10)
            bl.setSpacing(2)
            for txt, name in ((diary.ICONS[m], "DiaryBig"), (str(n), "H2"),
                              (f"{tr('dy_' + m)} · {round(100 * n / s['total'])}%", "Small")):
                lab = QLabel(txt)
                lab.setObjectName(name)
                lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
                bl.addWidget(lab)
            self.dy_moods.addWidget(box, 1)
        facts = []
        if s["happiest"]:
            facts.append("😍  " + tr("dy_happiest", game=s["happiest"][0], p=s["happiest"][1]))
        if s["rage"]:
            facts.append("😤  " + tr("dy_rage_game", game=s["rage"][0], n=s["rage"][1]))
        if s["good_run"] >= 2:
            facts.append("🔥  " + tr("dy_run", n=s["good_run"]))
        self.dy_facts.setText("\n".join(facts))
        for title, e in s["latest"]:
            if not e["note"]:
                continue
            lab = QLabel(f"{diary.ICONS[e['mood']]}  {title}: “{e['note']}”")
            lab.setObjectName("DiaryQuote")
            lab.setWordWrap(True)
            self.dy_latest.addWidget(lab)

    def _fill_journey(self):
        from core import journey
        b = journey.board(getattr(self.ctl, "settings", None), list(self.ctl.games))
        while self.jr_cols.count():
            it = self.jr_cols.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        self.jr_empty.setVisible(not b["total"])
        self.jr_bar.setVisible(bool(b["done"] + b["todo"]))
        self.jr_bar.setValue(b["backlog_pct"])
        self.jr_sum.setText(tr("jr_summary", y=b["finished_year"], p=b["backlog_pct"]) if b["total"] else "")
        if not b["total"]:
            return
        for s in journey.STATUSES:
            items = b["columns"][s]
            col = QFrame()
            col.setObjectName("JourneyCol")
            col.setProperty("st", s)
            cl = QVBoxLayout(col)
            cl.setContentsMargins(12, 10, 12, 10)
            cl.setSpacing(4)
            hd = QLabel(f"{journey.ICONS[s]}  {tr('jr_' + s)}  ·  {len(items)}")
            hd.setObjectName("JourneyHead")
            cl.addWidget(hd)
            for gid, title in items[:6]:
                b2 = QPushButton(title)
                b2.setObjectName("JourneyItem")
                b2.setCursor(Qt.CursorShape.PointingHandCursor)
                b2.clicked.connect(lambda _=False, g=gid: self.open_game.emit(g))
                cl.addWidget(b2)
            if len(items) > 6:
                more = QLabel(tr("jr_more", n=len(items) - 6))
                more.setObjectName("Muted")
                cl.addWidget(more)
            cl.addStretch(1)
            self.jr_cols.addWidget(col, 1)

    def open_card(self):
        from ui.gamer_card import open_card
        open_card(self.ctl, self.window())

    def refresh_activity(self):
        try:
            sess = self.ctl.db.sessions(since=int(dt.datetime.now().timestamp()) - 400 * 86400)
        except Exception:
            sess = []
        weeks = fun.calendar(sess, 16)
        self.calendar.set_data(weeks)
        played = sum(1 for w in weeks for _, s in w if s > 0)
        self.act_days.setText(tr("activity_days", n=played))
        self._fill_podium(sess)
        self._fill_journey()
        self._fill_diary()
        self._fill_wrapped(sess)
        ms = fun.last_months(sess, 12)
        self.months.set_data([(tr("month_" + str(m)) if language() == "ar" else tr("month_" + str(m))[:3], secs)
                              for m, _y, secs in ms])
        best = max(ms, key=lambda x: x[2])
        self.months_best.setText(tr("months_best", m=tr("month_" + str(best[0])), t=stats.fmt_duration(best[2], language())) if best[2] else "")
        hours = fun.hour_buckets(sess)
        self.hours.set_data([(str(h) if h % 3 == 0 else "", v) for h, v in enumerate(hours)])
        fav = fun.favorite_time(hours)
        self.fav_time.setText(tr("fav_time_" + fav) if fav else tr("no_sessions"))

    def _fill_wrapped(self, sess):
        year = dt.date.today().year
        y = fun.year_summary(sess, year)
        self.wrapped.setVisible(bool(y["total"]))
        if not y["total"]:
            return
        self.wrapped_title.setText("🎆  " + tr("wr_title", y=year))
        while self.wrapped_grid.count():
            it = self.wrapped_grid.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        lang = language()
        g = self.ctl.game(y["top_game"]) if hasattr(self.ctl, "game") else None
        cells = (("⏱", stats.fmt_duration(y["total"], lang), tr("wr_total")),
                 ("🏆", g.title if g else "—", tr("wr_top", t=stats.fmt_duration(y["top_secs"], lang))),
                 ("📅", str(y["days"]), tr("wr_days")),
                 ("🎮", str(y["games"]), tr("wr_games")),
                 ("🔥", str(y["streak"]), tr("wr_streak")),
                 ("🏃", stats.fmt_duration(y["longest"], lang), tr("wr_longest")),
                 ("🗓", tr("month_" + str(y["month"])), tr("wr_month")),
                 ("🎬", str(y["sessions"]), tr("wr_sessions")))
        for i, (ic, big, small) in enumerate(cells):
            cell = QFrame()
            cell.setObjectName("WrappedCell")
            cl = QVBoxLayout(cell)
            cl.setContentsMargins(14, 10, 14, 10)
            cl.setSpacing(2)
            b = QLabel(f"{ic}  {big}")
            b.setObjectName("WrappedBig")
            b.setWordWrap(True)
            s = QLabel(small)
            s.setObjectName("WrappedSmall")
            s.setWordWrap(True)
            cl.addWidget(b)
            cl.addWidget(s)
            self.wrapped_grid.addWidget(cell, i // 4, i % 4)

    def _fill_podium(self, sess):
        while self.podium.count():
            it = self.podium.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        top = fun.podium(sess, 3)
        if not top:
            e = QLabel(tr("no_sessions"))
            e.setObjectName("Muted")
            self.podium.addWidget(e)
            return
        # 2nd | 1st | 3rd, the winner in the middle and tallest
        order = [1, 0, 2] if len(top) == 3 else list(range(len(top)))
        for i in order:
            gid, secs = top[i]
            g = self.ctl.game(gid) if hasattr(self.ctl, "game") else None
            box = QFrame()
            box.setObjectName("PodiumBox")
            box.setProperty("place", str(i + 1))
            bl = QVBoxLayout(box)
            bl.setContentsMargins(12, 14 if i else 8, 12, 14)
            bl.setSpacing(4)
            bl.addStretch(1)
            for txt, name in ((("🥇", "🥈", "🥉")[i], "PodiumMedal"), (g.title if g else "—", "H2"),
                              (stats.fmt_duration(secs, language()), "Muted")):
                lab = QLabel(txt)
                lab.setObjectName(name)
                lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
                lab.setWordWrap(True)
                bl.addWidget(lab)
            box.setMinimumHeight((170, 140, 120)[i])
            self.podium.addWidget(box, 1, Qt.AlignmentFlag.AlignBottom)

    def refresh_badges(self):
        try:
            sess = self.ctl.db.sessions()
        except Exception:
            sess = []
        badges = fun.achievements(self.ctl.games, sess)
        while self.ach_grid.count():
            w = self.ach_grid.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        for i, b in enumerate(badges):
            self.ach_grid.addWidget(badge_widget(b), i // 4, i % 4)
        self.ach_count.setText(tr("ach_count", n=sum(b.done for b in badges), total=len(badges)))


def badge_widget(b) -> QFrame:
    """One achievement: bright when unlocked, faded with progress when not."""
    f = QFrame()
    f.setObjectName("AchBadge")
    f.setProperty("done", "true" if b.done else "false")
    h = QHBoxLayout(f)
    h.setContentsMargins(12, 10, 12, 10)
    h.setSpacing(10)
    icon = QLabel(b.icon if b.done else "🔒")
    icon.setObjectName("BadgeIcon")
    h.addWidget(icon)
    tv = QVBoxLayout()
    tv.setSpacing(0)
    title = QLabel(tr("ach_" + b.key))
    title.setObjectName("BadgeTitle")
    desc = QLabel(tr("ach_" + b.key + "_d") + ("" if b.done or not b.progress else f"   ({b.progress})"))
    desc.setObjectName("Small")
    desc.setWordWrap(True)
    tv.addWidget(title)
    tv.addWidget(desc)
    h.addLayout(tv, 1)
    f.setToolTip(tr("ach_" + b.key + "_d"))
    return f
