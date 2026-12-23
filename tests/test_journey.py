"""Game journey: statuses, finish dates, auto Playing on launch, board, library filter, UI."""
import datetime as dt
from types import SimpleNamespace

from app.i18n import S
from core import journey

D = dt.date(2026, 12, 23)


class FakeSettings(dict):
    def set(self, k, v):
        self[k] = v


def games():
    return [SimpleNamespace(id=i, title=t) for i, t in ((1, "Elden Ring"), (2, "Hades"), (3, "Celeste"), (4, "Doom"))]


def test_set_and_dates():
    s = FakeSettings()
    journey.set_status(s, 1, "playing", D - dt.timedelta(days=5))
    assert journey.status_of(s, 1) == "playing"
    journey.set_status(s, 1, "finished", D)
    e = journey.load(s)[1]
    assert e == {"status": "finished", "since": D.isoformat(), "done": D.isoformat()}
    journey.set_status(s, 1, "complete", D + dt.timedelta(days=9))       # keeps the first finish date
    assert journey.load(s)[1]["done"] == D.isoformat()
    journey.set_status(s, 1, "playing", D)                               # replaying clears it
    assert journey.load(s)[1]["done"] is None
    journey.set_status(s, 1, "")
    assert journey.status_of(s, 1) == "" and journey.load(s) == {}
    journey.set_status(s, 2, "nonsense")
    assert journey.load(s) == {}
    assert journey.load(FakeSettings(game_journey="bad")) == {} and journey.load(None) == {}
    assert journey.load(FakeSettings(game_journey='{"x": {"status": "want"}, "5": {"status": "??"}}')) == {}


def test_on_launch():
    s = FakeSettings()
    assert journey.on_launch(s, 1, D) is False                          # no status: untouched
    journey.set_status(s, 1, "want", D)
    assert journey.on_launch(s, 1, D) is True and journey.status_of(s, 1) == "playing"
    journey.set_status(s, 2, "finished", D)
    assert journey.on_launch(s, 2, D) is False and journey.status_of(s, 2) == "finished"


def test_board_and_filter():
    s = FakeSettings()
    journey.set_status(s, 1, "finished", D)
    journey.set_status(s, 2, "complete", dt.date(2025, 5, 1))
    journey.set_status(s, 3, "want", D)
    journey.set_status(s, 4, "playing", D)
    journey.set_status(s, 99, "want", D)                                 # removed game: ignored
    b = journey.board(s, games(), D)
    assert b["finished_year"] == 1 and b["done"] == 2 and b["todo"] == 2 and b["backlog_pct"] == 50
    assert b["columns"]["want"] == [(3, "Celeste")] and b["total"] == 4
    assert [g.id for g in journey.filter_games(s, games(), "done")] == [1, 2]
    assert [g.id for g in journey.filter_games(s, games(), "playing")] == [4]
    assert journey.board(FakeSettings(), games(), D)["backlog_pct"] == 0
    for st in journey.STATUSES:
        assert "jr_" + st in S and st in journey.ICONS
    for k in ("jr_board", "jr_summary", "jr_empty", "jr_congrats", "jr_set", "jr_done_filter"):
        assert k in S
