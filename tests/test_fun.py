"""Streak, today's time, achievements and the random game pick."""
import datetime as dt
import random
import time
from types import SimpleNamespace

from app.i18n import S
from gamestats import fun

TODAY = dt.date(2026, 12, 23)


def sess(day, hour=20, dur=3600, gid=1):
    ts = int(time.mktime(dt.datetime.combine(day, dt.time(hour)).timetuple()))
    return {"started_at": ts, "duration_s": dur, "game_id": gid}


def game(gid, installed=True, hidden=False, last=None, secs=0, plats=("steam",)):
    return SimpleNamespace(id=gid, installed=installed, hidden=hidden, last_played=last, tracked_seconds=secs,
                           platforms=list(plats))


def test_streak_and_today():
    d = lambda n: TODAY - dt.timedelta(days=n)
    s = [sess(d(0)), sess(d(1)), sess(d(2)), sess(d(4)), sess(d(3), dur=0)]
    assert fun.streak(s, TODAY) == 3                     # day 3 had 0 seconds: breaks it
    assert fun.streak(s[1:], TODAY) == 2                 # not played today yet: streak kept from yesterday
    assert fun.streak([sess(d(3))], TODAY) == 0
    assert fun.best_streak([sess(d(n)) for n in (9, 8, 7, 6, 2, 1)]) == 4
    assert fun.today_seconds([sess(d(0), dur=600), sess(d(0), dur=60), sess(d(1))], TODAY) == 660


def test_achievements():
    games = [game(i, secs=11 * 3600 if i == 0 else 0, plats=("steam", "epic", "xbox")[i % 3:i % 3 + 1])
             for i in range(30)]
    s = [sess(TODAY, hour=1, dur=4 * 3600, gid=0)] + [sess(TODAY - dt.timedelta(days=n), gid=n) for n in range(1, 8)]
    got = {b.key: b.done for b in fun.achievements(games, s)}
    assert got["first"] and got["collector"] and not got["hoarder"] and got["explorer"]
    assert got["marathon"] and got["loyal"] and got["night_owl"] and not got["early_bird"]
    assert got["streak3"] and got["streak7"] and not got["variety"] and not got["veteran"]
    empty = fun.achievements([], [])
    assert not any(b.done for b in empty) and len(empty) == 12
    assert [b for b in empty if b.key == "collector"][0].progress == "0 / 25"
    for b in empty:
        assert "ach_" + b.key in S and "ach_" + b.key + "_d" in S


def test_pick_random():
    games = [game(1, last=100), game(2, installed=False), game(3, hidden=True), game(4, last=None)]
    rng = random.Random(1)
    picks = {fun.pick_random(games, rng).id for _ in range(50)}
    assert picks <= {1, 4} and picks == {1, 4}
    assert fun.pick_random(games, rng, exclude=1).id == 4
    assert fun.pick_random([game(1)], rng, exclude=1).id == 1     # only one game: still picked
    assert fun.pick_random([game(2, installed=False)], rng) is None


def test_badge_widget():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from ui.pages.stats import badge_widget
    w = badge_widget(fun.Badge("marathon", "⏱", False, "1.0 / 3.0 h"))
    assert w.property("done") == "false"
    w.deleteLater()


class Settings(dict):
    def set(self, k, v):
        self[k] = v


def test_ratings_saved_and_cleaned():
    s = Settings()
    assert fun.ratings(s) == {}
    fun.set_rating(s, 7, 5)
    fun.set_rating(s, 8, 2)
    assert fun.ratings(s) == {7: 5, 8: 2}
    fun.set_rating(s, 7, 0)
    assert fun.ratings(s) == {8: 2}
    s[fun.RATINGS_KEY] = '{"1": 9, "x": 3, "2": "4"}'
    assert fun.ratings(s) == {2: 4}
    s[fun.RATINGS_KEY] = "not json"
    assert fun.ratings(s) == {}
    assert fun.ratings(None) == {}


def test_game_days():
    d = fun.game_days([sess(TODAY, dur=600), sess(TODAY, dur=60), sess(TODAY - dt.timedelta(days=20))], 14, TODAY)
    assert len(d) == 14 and d[-1] == (TODAY, 660) and sum(v for _, v in d) == 660
    for k in ("sort_rating", "rate_none", "rate_5", "notes_q", "last_14_days"):
        assert k in S


def test_calendar_hours_and_weeks():
    weeks = fun.calendar([sess(TODAY, dur=4000), sess(TODAY - dt.timedelta(days=1), dur=100)], 16, TODAY)
    assert len(weeks) == 16 and all(len(w) == 7 for w in weeks)
    days = [d for w in weeks for d in w]
    assert days[0][0].weekday() == 6                                   # columns start on Sunday
    assert dict(days)[TODAY] == 4000 and dict(days)[TODAY - dt.timedelta(days=1)] == 100
    assert all(v == -1 for d, v in days if d > TODAY)                  # future days are blank
    assert [fun.level(s) for s in (0, 60, 2000, 5000, 20000)] == [0, 1, 2, 3, 4]
    hours = fun.hour_buckets([sess(TODAY, hour=23, dur=100), sess(TODAY, hour=2, dur=50), sess(TODAY, hour=9, dur=0)])
    assert hours[23] == 100 and hours[2] == 50 and sum(hours) == 150
    assert fun.favorite_time(hours) == "night" and fun.favorite_time([0] * 24) == ""
    w = fun.week_compare([sess(TODAY, dur=300), sess(TODAY - dt.timedelta(days=8), dur=100),
                          sess(TODAY - dt.timedelta(days=30), dur=999)], TODAY)
    assert w == (300, 100)
    for k in ("activity", "activity_days", "when_play", "fav_time_night", "week_up", "week_down", "no_play"):
        assert k in S


def test_activity_calendar_widget():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from themes.theme import make_palette
    from ui.pages.stats import ActivityCalendar
    pal = make_palette("dark", "")
    cal = ActivityCalendar(lambda: pal)
    cal.set_data(fun.calendar([sess(TODAY)], 4, TODAY))
    cal.resize(200, 140)
    cal.grab()                                                          # paints without errors
    assert cal._cell_at(cal._origin() + 2, 2) is not None
    cal.deleteLater()


def test_player_level():
    assert fun.player_level(0) == (1, 0.0)
    assert fun.player_level(3600)[0] == 1 and abs(fun.player_level(3600)[1] - 0.5) < 1e-9
    assert fun.player_level(2 * 3600) == (2, 0.0)
    assert fun.player_level(8 * 3600)[0] == 3
    assert fun.player_level(162 * 3600)[0] == 10
    for k in ("player_default", "player_level", "player_tip", "player_tip_n"):
        assert k in S


def test_weekly_challenges():
    sun = fun.week_start(TODAY)
    assert sun.weekday() == 6 and 0 <= (TODAY - sun).days < 7
    assert all(v == 0 for _, v, _ in fun.challenges([], TODAY))
    fri = sun + dt.timedelta(days=5)
    sat = sun + dt.timedelta(days=6)
    sessions = [sess(sun, dur=4000, gid=1), sess(sun + dt.timedelta(days=1), dur=3000, gid=2),
                sess(fri, dur=6000, gid=3), sess(sat, dur=6000, gid=1),
                sess(sun - dt.timedelta(days=40), dur=100, gid=3)]         # game 3 last played 40 days before
    got = {k: (v, t) for k, v, t in fun.challenges(sessions, sat)}
    assert got["days"] == (4, 4) and got["variety"] == (3, 3)
    assert got["hours"] == (5 * 3600, 5 * 3600)                             # capped at the target
    assert got["marathon"] == (1, 1) and got["comeback"] == (1, 1) and got["weekend"] == (2, 2)
    for k, _ in fun.CHALLENGES:
        assert "wc_" + k in S and "wc_" + k + "_d" in S


def test_game_facts_and_podium():
    d1, d2 = TODAY - dt.timedelta(days=3), TODAY
    sessions = [sess(d1, dur=600, gid=1), sess(d2, dur=1800, gid=1), sess(d2, dur=9000, gid=2),
                sess(d2, dur=0, gid=3), sess(d1, dur=60, gid=4)]
    f = fun.game_facts(sessions, 1)
    assert f["count"] == 2 and f["total"] == 2400 and f["avg"] == 1200 and f["longest"] == 1800
    assert f["first"] == d1 and f["last"] == d2 and f["rank"] == 2 and f["of"] == 3
    assert fun.game_facts(sessions, 3)["count"] == 0                      # zero-length sessions don't count
    assert fun.podium(sessions) == [(2, 9000), (1, 2400), (4, 60)]
    assert fun.podium([]) == []
    for k in ("gf_rank", "gf_sessions", "gf_avg", "gf_longest", "gf_first", "podium_title",
              "mini_challenges", "mini_free", "mini_wishlist", "mini_ch_val", "mini_wish_val"):
        assert k in S


def test_year_summary_and_past_weeks():
    y = TODAY.year
    sessions = [sess(dt.date(y, 3, 1), dur=3600, gid=1), sess(dt.date(y, 3, 2), dur=7200, gid=2),
                sess(dt.date(y, 3, 3), dur=600, gid=1), sess(dt.date(y, 7, 9), dur=900, gid=1),
                sess(dt.date(y - 1, 5, 5), dur=99999, gid=3)]
    s = fun.year_summary(sessions, y)
    assert s["total"] == 12300 and s["sessions"] == 4 and s["days"] == 4 and s["games"] == 2
    assert s["top_game"] == 2 and s["top_secs"] == 7200 and s["month"] == 3
    assert s["longest"] == 7200 and s["streak"] == 3
    assert fun.year_summary(sessions, y + 5) == {"total": 0}
    last_sun = fun.week_start(TODAY) - dt.timedelta(weeks=1)
    weeks = fun.past_weeks([sess(last_sun + dt.timedelta(days=d), dur=4000, gid=d) for d in range(4)], 3, TODAY)
    assert [w[0] for w in weeks] == [last_sun, last_sun - dt.timedelta(weeks=1), last_sun - dt.timedelta(weeks=2)]
    assert weeks[0][1] >= 3 and weeks[1][1] == 0                         # days, variety, hours, marathon
    # a later session must not count for an earlier week
    assert fun.challenges([sess(TODAY, dur=4000)], fun.week_start(TODAY) - dt.timedelta(days=1))[0][1] == 0
    for m in range(1, 13):
        assert f"month_{m}" in S
    for k in ("wr_title", "wr_top", "live_cpu", "live_free", "wheel_history", "wc_past"):
        assert k in S


def test_on_this_day():
    assert fun.on_this_day([], TODAY) is None
    year_ago = dt.date(TODAY.year - 1, TODAY.month, TODAY.day)
    month_ago = dt.date(TODAY.year, TODAY.month - 1, TODAY.day) if TODAY.month > 1 else dt.date(TODAY.year - 1, 12, TODAY.day)
    week_ago = TODAY - dt.timedelta(days=7)
    assert fun.on_this_day([sess(week_ago, gid=3)], TODAY) == ("week", 3)
    assert fun.on_this_day([sess(week_ago, gid=3), sess(month_ago, gid=2)], TODAY) == ("month", 2)
    assert fun.on_this_day([sess(month_ago, gid=2), sess(year_ago, gid=1, dur=10),
                            sess(year_ago, gid=5, dur=50)], TODAY) == ("year", 5)
    assert fun.on_this_day([sess(year_ago, gid=1, dur=0)], TODAY) is None
    assert fun.on_this_day([], dt.date(2026, 3, 31)) is None                 # Feb 31 doesn't exist: no crash
    for k in ("memory_year", "memory_month", "memory_week"):
        assert k in S


def test_forgotten_mission_medals_months():
    gs = [game(1, last=500), game(2, last=None), game(3, installed=False, last=1), game(4, last=100),
          game(5, hidden=True, last=1)]
    for g, t in zip(gs, ("B", "A", "C", "D", "E")):
        g.title = t
    assert [g.id for g in fun.forgotten(gs)] == [2, 4, 1]
    m = fun.daily_mission(gs, [sess(TODAY, dur=600, gid=g.id) for g in gs], TODAY)
    assert m["game_id"] in (1, 2, 4) and m["done_s"] == 600 and m["goal_s"] == 1200
    assert m == fun.daily_mission(gs, [sess(TODAY, dur=600, gid=g.id) for g in gs], TODAY)   # stable all day
    assert fun.daily_mission(gs, [sess(TODAY, dur=5000, gid=m["game_id"])], TODAY)["done_s"] == 1200
    assert fun.daily_mission([], [], TODAY) is None
    md = fun.game_medals(0)
    assert md["have"] == [] and md["next"] == ("🥉", 1) and md["progress"] == 0
    md = fun.game_medals(5 * 3600)
    assert md["have"] == ["🥉"] and md["next"] == ("🥈", 10) and abs(md["progress"] - 4 / 9) < 1e-9
    assert fun.game_medals(200 * 3600) == {"have": ["🥉", "🥈", "🥇", "💎"], "next": None, "progress": 1.0}
    months = fun.last_months([sess(TODAY, dur=100), sess(dt.date(TODAY.year, 1, 5), dur=50),
                              sess(dt.date(TODAY.year - 2, 1, 5), dur=999)], 12, TODAY)
    assert len(months) == 12 and months[-1] == (TODAY.month, TODAY.year, 100)
    assert (1, TODAY.year, 50) in months and sum(x[2] for x in months) == 150
    assert months[0][:2] == ((TODAY.month % 12) + 1, TODAY.year - (0 if TODAY.month == 12 else 1))
    for k in ("sort_forgotten", "mission_title", "mission_left", "mission_done", "medal_none", "medal_next",
              "months_title", "months_best"):
        assert k in S
