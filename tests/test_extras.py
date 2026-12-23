"""Lucky wheel and wishlist."""
import random
from types import SimpleNamespace

from app.i18n import S
from core import wishlist


class FakeSettings(dict):
    def set(self, k, v):
        self[k] = v


def test_wishlist_add_remove_sort_and_save():
    items = wishlist.add([], "Elden Ring", "high", "on sale", now=10)
    items = wishlist.add(items, "elden ring", now=11)               # duplicate (case-insensitive) ignored
    items = wishlist.add(items, "Hades", "low", now=12)
    items = wishlist.add(items, "Celeste", now=13)
    items = wishlist.add(items, "   ", now=14)                       # empty ignored
    assert [i["name"] for i in items] == ["Elden Ring", "Hades", "Celeste"]
    assert [i["name"] for i in wishlist.sorted_items(items)] == ["Elden Ring", "Celeste", "Hades"]
    items = wishlist.toggle_done(items, "elden ring")
    assert wishlist.sorted_items(items)[-1]["name"] == "Elden Ring"   # got ones go last
    items = wishlist.remove(items, "HADES")
    assert [i["name"] for i in items] == ["Elden Ring", "Celeste"]
    s = FakeSettings()
    wishlist.save(s, items)
    assert wishlist.load(s) == items
    assert wishlist.load(FakeSettings(wishlist="not json")) == []
    assert wishlist.load(FakeSettings(wishlist='[{"name": "X", "priority": "weird"}, {"name": ""}]'))[0]["priority"] == "normal"
    assert wishlist.store_url("steam", "Elden Ring") == "https://store.steampowered.com/search/?term=Elden%20Ring"


def test_wheel_slices_and_winner():
    from ui.pages.extras import pick_slices, winner_index
    games = [SimpleNamespace(id=i, title=f"G{i}", installed=i % 2 == 0) for i in range(40)]
    sl = pick_slices(games, 12, random.Random(1))
    assert len(sl) == 12 and all(gid % 2 == 0 for gid, _ in sl)
    assert pick_slices(games[:4]) == [(0, "G0"), (2, "G2")]
    assert winner_index(0, 4) == 0
    assert winner_index(-91, 4) == 1        # turned back 91°: slice 1 (90°-180°) is under the pointer
    assert winner_index(90, 4) == 3         # turned 90° clockwise: the last slice comes to the top
    assert winner_index(360 * 5 + 1, 4) == 3
    assert winner_index(10, 0) == -1


def test_pages_build():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from PySide6.QtCore import QObject, Signal
    from themes.theme import make_palette
    from ui.pages.extras import WheelPage, WishlistPage

    class Ctl(QObject):
        toast = Signal(str, str)

    ctl = Ctl()
    ctl.settings = FakeSettings()
    ctl.games = [SimpleNamespace(id=i, title=f"Game {i}", installed=True) for i in range(5)]
    pal = make_palette("dark", "#7c5cff")
    w = WheelPage(ctl, lambda: pal)
    w.reload()
    assert len(w.wheel.items) == 5 and w.spin_btn.isEnabled()
    w.wheel.resize(400, 400)
    w.wheel.grab()
    w.wheel.angle = 0
    w._landed()
    assert w.picked == w.wheel.items[0][0]
    wl = WishlistPage(ctl)
    wl.name.setText("Hades")
    wl._add()
    assert [i["name"] for i in wishlist.load(ctl.settings)] == ["Hades"]
    wl._toggle("Hades")
    assert wishlist.load(ctl.settings)[0]["done"]
    for k in ("nav_wheel", "nav_wish", "wheel_result", "wish_count", "wish_prio_high", "wish_search"):
        assert k in S


def test_challenges_and_timer_pages():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from PySide6.QtCore import QObject, Signal
    from ui.pages.extras import BreakTimerPage, ChallengesPage

    class Ctl(QObject):
        toast = Signal(str, str)
        library_changed = Signal()
        running_changed = Signal(int, bool)

    ctl = Ctl()
    ctl.settings = FakeSettings()
    ctl.db = SimpleNamespace(sessions=lambda **k: [])
    ch = ChallengesPage(ctl)
    ch.refresh()
    assert ch.grid.count() == 6
    t = BreakTimerPage(ctl)
    t._set_minutes(30)
    assert t.left == 1800 and ctl.settings["break_minutes"] == 30
    t.toggle()
    assert t.running
    t.left = 1
    t._tick()
    assert not t.running and t.left == 0
    t.reset()
    assert t.left == 1800
    t.auto.setChecked(True)
    ctl.running_changed.emit(5, True)
    assert t.running and ctl.settings["break_auto"] is True
    t.reset()
    for k in ("nav_challenges", "nav_break", "bt_done", "bt_auto", "wc_sub"):
        assert k in S


def test_free_matches_and_countdown():
    import datetime as dt
    from core import media
    items = wishlist.add([], "Hades", now=1)
    items = wishlist.add(items, "Fortune-Seller", now=2)
    items = wishlist.add(items, "GTA", now=3)
    items = wishlist.toggle_done(items, "GTA")
    assert wishlist.free_matches(items, ["Fortune Seller", "Hades II Deluxe", "GTA V"]) == {"Hades", "Fortune-Seller"}
    assert wishlist.free_matches(items, []) == set()
    now = dt.datetime(2026, 12, 23, 12, 0, tzinfo=dt.timezone.utc)
    assert media.countdown(now + dt.timedelta(hours=5, minutes=3, seconds=9), now) == "05:03:09"
    assert media.countdown(now + dt.timedelta(days=2, seconds=61), now) == "2d 00:01:01"
    assert media.countdown(now - dt.timedelta(hours=1), now) == "00:00:00"


def test_effects_paint(tmp_path):
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtWidgets import QApplication, QWidget
    QApplication.instance() or QApplication([])
    from ui.pages.extras import Confetti, Lightbox, RingClock
    host = QWidget()
    host.resize(400, 300)
    c = Confetti(host)
    c.burst(30)
    assert len(c.parts) == 30 and c.isVisible() is False or c.parts
    for _ in range(5):
        c._step()
    c.grab()
    c.frames = 999
    c._step()
    assert c.parts == []
    r = RingClock()
    r.set("12:00", 0.5)
    r.resize(240, 240)
    r.grab()
    paths = []
    for i in range(3):
        img = QImage(40, 30, QImage.Format.Format_RGB32)
        img.fill(QColor("#7c5cff"))
        p = str(tmp_path / f"s{i}.png")
        img.save(p)
        paths.append(p)
    lb = Lightbox(host, paths, 0)
    lb.move_by(1)
    assert lb.i == 1
    lb.move_by(-2)
    assert lb.i == 2
    assert "3 / 3" in lb.caption.text()
    lb.close()
    for k in ("lb_view", "lb_close", "fg_ends_in", "fg_starts_in", "wish_free_now"):
        assert k in S


def test_wheel_history_and_past_weeks_ui():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from PySide6.QtCore import QObject, Signal
    from themes.theme import make_palette
    from ui.pages.extras import ChallengesPage, WheelPage

    class Ctl(QObject):
        toast = Signal(str, str)
        library_changed = Signal()

    ctl = Ctl()
    ctl.settings = FakeSettings()
    ctl.games = [SimpleNamespace(id=i, title=f"Game {i}", installed=True) for i in range(3)]
    ctl.db = SimpleNamespace(sessions=lambda **k: [])
    pal = make_palette("dark", "#7c5cff")
    w = WheelPage(ctl, lambda: pal)
    w.reload()
    for i in range(8):
        w._remember(f"G{i}")
    assert w._history()[0] == "G7" and len(w._history()) == 6
    assert "G7" in w.history.text()
    ch = ChallengesPage(ctl)
    ch.refresh()
    assert ch.past.count() == 6


def test_share_free_seen_and_daily_shot():
    import datetime as dt
    from core import media
    items = wishlist.add([], "Hades", "low", now=1)
    items = wishlist.add(items, "Elden Ring", "high", "sale", now=2)
    items = wishlist.add(items, "GTA", now=3)
    items = wishlist.toggle_done(items, "GTA")
    txt = wishlist.share_text(items, "My list")
    assert txt.splitlines() == ["🎮 My list", "🔥 Elden Ring — sale", "💤 Hades"]
    games = [{"title": "A", "state": "now"}, {"title": "B", "state": "soon"}, {"title": "C", "state": "now"}]
    assert media.new_free_titles(games, ["A"]) == ["C"]
    assert media.new_free_titles(games, []) == ["A", "C"]
    shots = [{"path": p} for p in ("c.png", "a.png", "b.png")]
    d = dt.date(2026, 12, 23)
    pick = media.shot_of_the_day(shots, d)
    assert pick == media.shot_of_the_day(list(reversed(shots)), d)          # same all day, whatever the order
    assert pick != media.shot_of_the_day(shots, d + dt.timedelta(days=1))
    assert media.shot_of_the_day([]) is None


def test_daily_limit_ui():
    import time
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from PySide6.QtCore import QObject, Signal
    from ui.pages.extras import BreakTimerPage

    class Ctl(QObject):
        toast = Signal(str, str)
        running_changed = Signal(int, bool)

    ctl = Ctl()
    ctl.settings = FakeSettings()
    now = int(time.time())
    ctl.db = SimpleNamespace(sessions=lambda **k: [{"started_at": now - 60, "duration_s": 3 * 3600, "game_id": 1}])
    t = BreakTimerPage(ctl)
    t.limit_box.setCurrentIndex(t.limit_box.findData(2))
    assert ctl.settings["daily_limit_h"] == 2
    assert t.limit_bar.value() == 100
    t.limit_box.setCurrentIndex(t.limit_box.findData(0))
    assert not t.limit_bar.isVisibleTo(t)
    for k in ("bt_limit", "bt_limit_left", "bt_limit_over", "wish_share", "fg_new_toast", "ss_daily"):
        assert k in S
