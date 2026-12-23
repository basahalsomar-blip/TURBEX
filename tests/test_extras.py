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
